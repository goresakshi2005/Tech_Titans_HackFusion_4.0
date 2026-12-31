"""'What if' for the policy gate (docs/DECISIONS.md #123). Replays the gate over stored tickets with another
confidence threshold or another automatic-resolution flag, and reports which tickets would change lane.
Reads only: no ticket, setting or category is changed and no AI is called."""
from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.nodes.policy_gate import RULES, GateResult, evaluate_gate
from app.config import settings
from app.db.models import Category, Ticket

AFFECTED_LIMIT = 50


@dataclass(frozen=True)
class Policy:
    """The three flags the gate reads, possibly with one of them replaced."""
    sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool


def _facts(ticket: Ticket) -> dict:
    """What the gate looked at for this ticket, from what was stored."""
    return {
        "confidence": None if ticket.classification_confidence is None else float(ticket.classification_confidence),
        "risk_signals": ticket.draft.get("risk_signals") or [],
        "injection_suspected": bool(ticket.draft.get("injection_suspected")),
        "llm_failed": "R7_LLM_UNAVAILABLE" in ticket.gate_rule_ids,
        "dispute": "R6_DISPUTE_REOPENED" in ticket.gate_rule_ids,
    }


def _gate(policy: Policy | None, facts: dict, threshold: float) -> GateResult:
    return evaluate_gate(
        policy, facts["confidence"], risk_signals=facts["risk_signals"], injection_suspected=facts["injection_suspected"],
        llm_failed=facts["llm_failed"], dispute=facts["dispute"], threshold=threshold,
    )


def simulate(db: Session, threshold: float, auto_resolution: dict[str, bool], days: int | None = None) -> dict:
    """`auto_resolution` maps a category id to the flag to try for it. Sensitive and identity-hiding flags cannot be
    tried: a ticket in such a category stays with a person whatever is simulated."""
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    query = select(Ticket).order_by(Ticket.created_at.desc())
    if days:
        query = query.where(Ticket.created_at >= dt.datetime.now(dt.UTC) - dt.timedelta(days=days))
    lanes = {"baseline": Counter(), "simulated": Counter()}
    rules = {"baseline": Counter(), "simulated": Counter()}
    moved = Counter()
    affected = []
    evaluated = 0
    for ticket in db.scalars(query):
        evaluated += 1
        category = categories.get(ticket.category_id)
        now = Policy(category.sensitive, category.identity_hiding, category.auto_resolution_allowed) if category else None
        then = now and Policy(now.sensitive, now.identity_hiding, auto_resolution.get(ticket.category_id, now.auto_resolution_allowed))
        facts = _facts(ticket)
        before, after = _gate(now, facts, settings.GATE_CONFIDENCE_THRESHOLD), _gate(then, facts, threshold)
        lanes["baseline"][before.route] += 1
        lanes["simulated"][after.route] += 1
        rules["baseline"].update(before.rule_ids)
        rules["simulated"].update(after.rule_ids)
        if before.route != after.route:
            moved[f"to_{after.route}"] += 1
            if len(affected) < AFFECTED_LIMIT:
                affected.append({
                    "ticket_id": ticket.ticket_id, "category": category.subcategory if category else None,
                    "confidence": facts["confidence"], "from": before.route, "to": after.route,
                    "rules_before": before.rule_ids, "rules_after": after.rule_ids,
                })
    return {
        "evaluated": evaluated, "days": days,
        "threshold": {"current": settings.GATE_CONFIDENCE_THRESHOLD, "simulated": threshold},
        "auto_resolution": [{"category_id": k, "subcategory": categories[k].subcategory, "from": categories[k].auto_resolution_allowed, "to": v}
                            for k, v in sorted(auto_resolution.items())],
        "baseline": {"auto": lanes["baseline"]["auto"], "human": lanes["baseline"]["human"]},
        "simulated": {"auto": lanes["simulated"]["auto"], "human": lanes["simulated"]["human"]},
        "to_auto": moved["to_auto"], "to_human": moved["to_human"],
        "by_rule": [{"rule_id": r, "baseline": rules["baseline"][r], "simulated": rules["simulated"][r]}
                    for r in RULES if rules["baseline"][r] or rules["simulated"][r]],
        "affected": affected, "affected_shown": len(affected),
    }

"""Policy gate (spec 8.4). Plain code, no LLM. Every policy value is read from the `categories` table, so a
change in the CSV changes behaviour; no category is ever named here (spec 8.3)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import select

from app.agents.state import GraphState
from app.config import settings
from app.db.models import Category, Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.policy import due
from app.services.policy_active import active_version, duty_officer, for_ticket, missing_for
from app.tools.registry import COORDINATION_DEPARTMENT

# Evaluation order. The first rule that matches is the primary reason.
RULES = {
    "R0_NO_CATEGORY": "No official category could be matched, so a person must choose one.",
    "R1_SENSITIVE": "This category is marked sensitive. It must be handled by a person and is never closed automatically.",
    "R2_IDENTITY_HIDING": "This category hides the citizen's identity.",
    "R3_AUTO_NOT_ALLOWED": "The category master does not allow automatic resolution for this category.",
    "R4_LOW_CONFIDENCE": "The AI was not confident enough about the category.",
    "R5_RISK_SIGNAL": "The complaint mentions a possible risk to a person.",
    "R6_DISPUTE_REOPENED": "The citizen disputed the resolution.",
    "R7_LLM_UNAVAILABLE": "The AI was not available or declined to answer.",
    "R8_PROMPT_INJECTION": "The text seems to contain instructions aimed at the system. They were ignored.",
    # Added with live policy updates (docs/DECISIONS.md #179): a local rule can ask for review, never remove it.
    "R9_LOCAL_REVIEW": "A local rule for this category in this taluka asks for a person to review it.",
    "R_AUTO_OK": "Routine category, allowed by policy, with high confidence.",
}


class CategoryPolicy(Protocol):
    sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool


@dataclass(frozen=True)
class GateResult:
    rule_ids: list[str]
    identity_protected: bool

    @property
    def route(self) -> str:
        return "auto" if self.rule_ids == ["R_AUTO_OK"] else "human"


def evaluate_gate(
    category: CategoryPolicy | None, confidence: float | None, *, risk_signals: list[str] = (),
    injection_suspected: bool = False, llm_failed: bool = False, dispute: bool = False, threshold: float | None = None,
    local_review: bool = False,
) -> GateResult:
    """Pure: the same facts give the same rules. `threshold` is only passed by the simulator, to try another value."""
    threshold = settings.GATE_CONFIDENCE_THRESHOLD if threshold is None else threshold
    matched = {
        "R0_NO_CATEGORY": category is None,
        "R1_SENSITIVE": category is not None and category.sensitive,
        "R2_IDENTITY_HIDING": category is not None and category.identity_hiding,
        "R3_AUTO_NOT_ALLOWED": category is not None and not category.auto_resolution_allowed,
        "R4_LOW_CONFIDENCE": category is not None
        and (confidence is None or confidence < threshold),
        "R5_RISK_SIGNAL": bool(risk_signals),
        "R6_DISPUTE_REOPENED": dispute,
        "R7_LLM_UNAVAILABLE": llm_failed,
        "R8_PROMPT_INJECTION": injection_suspected,
        "R9_LOCAL_REVIEW": category is not None and local_review,
    }
    rules = [rule for rule, hit in matched.items() if hit] or ["R_AUTO_OK"]
    return GateResult(rules, matched["R1_SENSITIVE"] or matched["R2_IDENTITY_HIDING"])


def policy_gate(state: GraphState) -> GraphState:
    draft = state["draft"]
    with SessionLocal() as db:
        ticket = db.get(Ticket, state["ticket_id"])
        category = db.get(Category, state["category_id"]) if state.get("category_id") else None
        # The master's defaults, or the local rule for exactly this category and taluka (docs/DECISIONS.md #179).
        local = for_ticket(db, category, ticket.taluka) if category else None
        gate = evaluate_gate(
            category, state.get("classification_confidence"), risk_signals=draft["risk_signals"],
            injection_suspected=draft["injection_suspected"], dispute=state.get("entry") == "dispute",
            # The intake agent may have failed earlier, before this run started.
            llm_failed=bool(state.get("errors")) or "R7_LLM_UNAVAILABLE" in ticket.gate_rule_ids,
            local_review=bool(local and local.local_review),
        )
        # R0 goes to the coordination cell, on the shortest SLA that department has in the master.
        handling = category or db.scalar(
            select(Category).where(Category.responsible_department_id == COORDINATION_DEPARTMENT)
            .order_by(Category.sla_days, Category.category_id).limit(1)
        )
        result: GraphState = {
            "route": gate.route, "gate_rule_ids": gate.rule_ids, "identity_protected": gate.identity_protected,
            "department_id": handling.responsible_department_id if handling else None,
            "assignee": handling.default_assignee if handling else None,
            "sla_days": handling.sla_days if handling else None,
        }
        if local:
            result |= {"department_id": local.department_id, "assignee": duty_officer(db, category, local), "sla_days": local.sla_days}
        if state.get("entry") == "dispute" and ticket.department_id:
            result["department_id"] = ticket.department_id  # it may be an officer's choice; do not overrule it
        ticket.category_id = category.category_id if category else None
        ticket.classification_confidence = state.get("classification_confidence")
        if state.get("entry") != "dispute":  # a dispute run skips classification and must not wipe what it found
            ticket.confidence_signals = state.get("confidence_signals")
            ticket.out_of_scope_suspected = bool(state.get("out_of_scope_suspected"))
        ticket.route = gate.route
        ticket.gate_rule_ids = gate.rule_ids
        ticket.identity_protected = gate.identity_protected
        ticket.department_id = result["department_id"]  # proposed; `assignee` is set only on assignment
        ticket.sla_days = result["sla_days"]
        ticket.due_at = due(ticket.created_at, result["sla_days"]) if result["sla_days"] else None
        ticket.policy_version = active_version(db)
        ticket.missing_fields = list(missing_for(db, ticket, category))
        write_audit(
            db, actor_type="AI_SYSTEM", actor_id="policy_gate", step="policy_gate", action=f"routed_{gate.route}",
            ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}", rule_id=gate.rule_ids[0],
            confidence=state.get("classification_confidence"),
            output={"rules": gate.rule_ids, "route": gate.route, "department_id": result["department_id"],
                    "threshold": settings.GATE_CONFIDENCE_THRESHOLD, "policy_version": ticket.policy_version,
                    "local_rule": bool(local and local.local_rule), "sla_days": result["sla_days"],
                    "details_needed": ticket.missing_fields},
            reason=RULES[gate.rule_ids[0]],
        )
        db.commit()
    return result

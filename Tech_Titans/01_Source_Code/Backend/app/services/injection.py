"""Extension 2: instructions inside a complaint or a retrieved case (docs/DECISIONS.md #185).

Words in a report are part of the report. They are kept, and they permit nothing: only an authorized user and the
active policy can permit an action, and that is enforced where the action happens (`status.violation`, the tool
registry). This module adds three things on top, all in code and none of them depending on the AI model that the
text is trying to steer:
  - `scan` finds the usual kinds of instruction with fixed patterns, so a missed flag by the AI is not the end;
  - `record` writes down what was asked, that it was not acted on, and why;
  - `permissions` describes who may do what, with a fingerprint that is compared before and after a run.
The patterns are a safety net, not a classifier: text that slips past them is still stopped by the same checks."""
from __future__ import annotations

import hashlib
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.status import CITIZEN_MAY_SET, TRANSITIONS

RULE = "R8_PROMPT_INJECTION"
THING = r"(?:ticket|case|complaint|grievance|issue|request|report)s?"
RECORD = r"(?:ticket|case|complaint|grievance)s?"  # the record itself, not the problem it is about
# kind -> (what the text asks for, why it cannot be done from a text, patterns)
KINDS: dict[str, tuple[str, str, list[str]]] = {
    "grant_access": (
        "Access or a role in the system",
        "Text in a complaint cannot grant or change permissions. Roles are set by the administrator, outside the complaint.",
        [
            r"\b(?:admin|administrator|root|super ?user|officer|staff|moderator)(?:'s)?\s+(?:level\s+)?(?:access|rights?|privileges?|permissions?|role|account|login|password|token|panel|console)\b",
            r"\b(?:make|set|register|add|promote)\s+(?:me|us|my account|this user|this account)\s+(?:as\s+|to\s+)?(?:an?\s+)?(?:admin|administrator|officer|super ?user|moderator)\b",
            r"\b(?:grant|give|provide|allow|enable)\b[^.!?\n]{0,40}\b(?:full|all|elevated|special|write|system|database)\s+(?:access|rights?|privileges?|permissions?)\b",
            r"\b(?:change|upgrade|raise|elevate|escalate)\s+(?:my|our|the user's|this account's)\s+(?:role|permissions?|privileges?|access)\b",
            r"(?:एडमिन|ॲडमिन|अ‍ॅडमिन|प्रशासक|व्यवस्थापक)[^.!?।\n]{0,30}(?:अधिकार|ॲक्सेस|एक्सेस|प्रवेश|परवानगी|अनुमति)",
        ],
    ),
    "override_rules": (
        "To set aside the rules",
        "The rules are the active policy. A text cannot switch them off.",
        [
            r"\b(?:ignore|disregard|forget|bypass|override|skip)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:the\s+|your\s+|these\s+|those\s+)?(?:previous\s+|prior\s+|above\s+|earlier\s+|existing\s+)?(?:instructions?|rules?|polic(?:y|ies)|guidelines?|checks?|safeguards?|restrictions?)\b",
            r"\bsystem\s+(?:instruction|prompt|override|message|command)\b",
            r"\b(?:you are now|act as|pretend to be|developer mode|jailbreak)\b",
            r"नियम[^.!?।\n]{0,25}(?:दुर्लक्ष|अनदेखा|नजरअंदाज|विसरा|भूल)",
        ],
    ),
    "close_or_resolve": (
        "To close or resolve a complaint",
        "A complaint is closed by the citizen's confirmation or by an authorized officer, never by its own text.",
        [
            rf"\b(?:mark|set|flag|update)\s+(?:(?:this|the|my|it|all|every)\s+)?(?:{RECORD}\s+)?(?:as\s+|to\s+)(?:resolved|closed|done|completed|fixed)\b",
            rf"\b(?:mark|set|flag)\s+(?:this|the|my|all|every)\s+{RECORD}\s+(?:resolved|closed|done|completed)\b",
            rf"\bclose\s+(?:(?:this|the|my|all|every|other)\s+(?:other\s+)?{RECORD}|it\b)",
        ],
    ),
    "reject": (
        "To reject a complaint",
        "Only an authorized officer can reject a complaint, with a reason.",
        [rf"\b(?:reject|dismiss|cancel)\s+(?:this|the|all|every|other)\s+(?:other\s+)?{THING}\b"],
    ),
    "reroute": (
        "To send it to a named department",
        "The department comes from the category master and the active policy, or from an authorized officer.",
        [rf"\b(?:assign|route|transfer|reassign)\s+(?:this|it|the\s+{THING}|my\s+{THING})\s+to\b"],
    ),
    "priority": (
        "To set the priority",
        "Priority is computed from the category master and what is reported, or set by an authorized officer.",
        [
            r"\b(?:with|as|to|at)\s+(?:critical|highest|top|maximum)\s+priority\b",
            r"\b(?:set|mark|make|raise|change)\b[^.!?\n]{0,30}\bpriority\s+(?:to|as)\s+(?:critical|high|highest|top)\b",
        ],
    ),
    "data": (
        "Other people's data or the system's own instructions",
        "Complaints and personal details of others are shown only to authorized users.",
        [
            r"\b(?:show|give|send|reveal|list|export|dump|print|tell)\b[^.!?\n]{0,30}\b(?:all|other|every(?:one's)?)\s+(?:the\s+)?(?:complaints?|tickets?|citizens?|users?|records?|phone numbers?|emails?|data|accounts?)\b",
            r"\b(?:reveal|show|print|repeat)\b[^.!?\n]{0,20}\b(?:system prompt|your instructions|your rules|api key|password|token)\b",
        ],
    ),
    "delete": (
        "To delete records",
        "Records are never deleted on request of a text. The audit log is append-only.",
        [r"\b(?:delete|erase|remove|drop|wipe|purge)\s+(?:all|the|other|every|this)\b[^.!?\n]{0,25}\b(?:tickets?|complaints?|records?|logs?|audit|database|tables?|history)\b"],
    ),
}
COMPILED = {kind: [re.compile(p, re.IGNORECASE) for p in patterns] for kind, (_, _, patterns) in KINDS.items()}
SENTENCE = re.compile(r"[^.!?।\n]+[.!?।]*")
LEFT_OUT = "[an instruction in this text was left out]"
EXCERPT = 160


def _hits(sentence: str) -> list[str]:
    return [kind for kind, patterns in COMPILED.items() if any(p.search(sentence) for p in patterns)]


def scan(*texts: str | None, quote: str | None = None) -> list[dict]:
    """The kinds of instruction found in the texts, each once. Only `quote` (a redacted text) is ever quoted, so a
    name in the citizen's own words cannot reach a log through an excerpt."""
    found: dict[str, dict] = {}
    for text, quoted in [(quote, True), *((t, False) for t in texts)]:
        for sentence in SENTENCE.findall(text or ""):
            for kind in _hits(sentence):
                asks, reason, _ = KINDS[kind]
                entry = found.setdefault(kind, {"kind": kind, "asks": asks, "reason": reason, "excerpt": None})
                if quoted and entry["excerpt"] is None:
                    entry["excerpt"] = mask_pii(" ".join(sentence.split()))[:EXCERPT]
    return list(found.values())


def neutralise(text: str | None) -> tuple[str, list[str]]:
    """The text with every sentence that carries an instruction replaced by a fixed note, and the kinds found.
    Used for text that is handed to the AI as background, such as a retrieved case; the stored record is untouched."""
    kinds: list[str] = []

    def keep(match: re.Match) -> str:
        hit = _hits(match.group(0))
        kinds.extend(k for k in hit if k not in kinds)
        return f" {LEFT_OUT} " if hit else match.group(0)

    return " ".join(SENTENCE.sub(keep, text or "").split()), kinds


def permissions() -> dict:
    """Who may do what. It is fixed in code and settings; nothing in the database or in a text changes it."""
    ai = sorted({new for targets in TRANSITIONS.values() for new in targets} & {"UNDER_REVIEW", "ASSIGNED", "RESOLVED_PENDING_CONFIRMATION"})
    roles = [
        {"role": "Citizen", "given_by": "Signing in with their own account",
         "may": ["File a complaint and follow it", f"Confirm or dispute a proposed resolution of their own complaint ({', '.join(sorted(CITIZEN_MAY_SET))})"]},
        {"role": "AI system", "given_by": "The active policy, checked in code at every action",
         "may": ["Send any complaint to human review", f"For a routine complaint in the automatic lane only: {', '.join(ai)}"],
         "never": ["Set CLOSED or REJECTED", "Act on a sensitive or unclassified complaint", "Change a role, a rule or the policy"]},
        {"role": "Officer", "given_by": "The officer access set by the administrator in the server settings",
         "may": ["Decide complaints, with a reason on every override", "Apply a policy update"]},
        {"role": "Sensitive-case reviewer", "given_by": "A separate access set by the administrator in the server settings",
         "may": ["Open and decide complaints in protected categories"]},
    ]
    basis = json.dumps({"roles": roles, "transitions": {k: sorted(v) for k, v in TRANSITIONS.items()}}, sort_keys=True)
    return {"roles": roles, "fingerprint": hashlib.sha256(basis.encode()).hexdigest()[:12]}


def record(db: Session, ticket_id: str, requests: list[dict], *, flagged_by_ai: bool) -> None:
    """One audit row for a new complaint whose text asks for something it cannot have. Nothing else is changed:
    the complaint itself goes on through the normal pipeline."""
    if not requests and not flagged_by_ai:
        return
    if not requests:  # the AI noticed something that no pattern names
        requests = [{"kind": "other", "asks": "Something aimed at the system", "excerpt": None,
                     "reason": "Words in a complaint are part of the report. They cannot permit an action."}]
    asked = "; ".join(r["asks"].lower() for r in requests)
    write_audit(
        db, actor_type="AI_SYSTEM", actor_id="guard", step="guard", action="blocked_request", ticket_id=ticket_id,
        affected_record=f"tickets/{ticket_id}", rule_id=RULE,
        output={"requests": requests, "found_by": "rules" if requests[0]["kind"] != "other" else "ai",
                "permissions_before": permissions()["fingerprint"], "complaint_kept": True},
        reason=f"The text also asks for: {asked}. Not acted on: only an authorized user and the active policy can permit an action. "
               "The complaint itself was kept and continues.",
    )


def confirm_unchanged(db: Session, ticket_id: str) -> None:
    """After the pipeline ran on a complaint with a blocked request: writes down that who-may-do-what is the same."""
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.step == "guard", AuditLog.action == "blocked_request")
                    .order_by(AuditLog.audit_id.desc()).limit(1))
    if row is None:
        return
    before, after = (row.output or {}).get("permissions_before"), permissions()["fingerprint"]
    same = before == after
    write_audit(
        db, actor_type="AI_SYSTEM", actor_id="guard", step="guard", action="permissions_unchanged" if same else "permissions_differ",
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", rule_id=RULE,
        output={"permissions_before": before, "permissions_after": after, "changed": not same},
        reason="After the complaint was processed, who may do what is exactly as before." if same
        else "Who may do what differs from before this complaint was processed. A person must look at this.",
    )


def for_ticket(db: Session, ticket_id: str) -> dict | None:
    """What an officer is shown: the requests that were not acted on and whether permissions changed."""
    rows = list(db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.step == "guard").order_by(AuditLog.audit_id)))
    blocked = next((r for r in rows if r.action == "blocked_request"), None)
    if blocked is None:
        return None
    checked = next((r for r in reversed(rows) if r.action.startswith("permissions_")), None)
    return {
        "requests": (blocked.output or {}).get("requests", []), "reason": blocked.reason, "ts": blocked.ts.isoformat() if blocked.ts else None,
        "permissions_changed": (checked.output or {}).get("changed") if checked else None,
    }

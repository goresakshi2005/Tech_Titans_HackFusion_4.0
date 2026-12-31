"""Ticket status transitions (spec 8.2). The only place that changes `tickets.status` after creation."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import Attachment, Category, Incident, IncidentLink, StatusHistory, Task, Ticket
from app.db.session import SessionLocal
from app.services import officer_notifications
from app.services.audit import write_audit
from app.services.incidents import refresh_incident

TRANSITIONS: dict[str, set[str]] = {
    "SUBMITTED": {"UNDER_REVIEW", "ASSIGNED", "REJECTED"},
    "UNDER_REVIEW": {"ASSIGNED", "RESOLVED_PENDING_CONFIRMATION", "CLOSED", "REJECTED"},
    "ASSIGNED": {"UNDER_REVIEW", "IN_PROGRESS", "RESOLVED_PENDING_CONFIRMATION", "CLOSED", "REJECTED"},
    "IN_PROGRESS": {"UNDER_REVIEW", "RESOLVED_PENDING_CONFIRMATION", "CLOSED", "REJECTED"},
    "RESOLVED_PENDING_CONFIRMATION": {"UNDER_REVIEW", "CLOSED", "REOPENED"},
    "REOPENED": {"UNDER_REVIEW"},
    "CLOSED": set(),
    "REJECTED": set(),
}
CITIZEN_MAY_SET = {"CLOSED", "REOPENED"}  # confirm or dispute a proposed resolution


def next_ticket_id(db: Session) -> str:
    return f"NVR-{db.scalar(text('SELECT nextval(:s)'), {'s': 'ticket_id_seq'}):06d}"


class PolicyViolation(Exception):
    """A change the policy forbids. The API returns 409."""


def ai_lane_problem(ticket: Ticket, category: Category | None) -> str | None:
    """Why the AI may not act on this ticket, or None if it may. Used for statuses and for every tool."""
    # No category means we cannot know that it is not sensitive.
    if category is None or category.sensitive:
        return "The AI may only send a sensitive or unclassified ticket to human review."
    if ticket.route != "auto":
        return "The AI may only act on tickets in the automatic lane."
    return None


def can_change(from_status: str, to_status: str) -> bool:
    return to_status in TRANSITIONS.get(from_status, set())


def violation(ticket: Ticket, category: Category | None, new_status: str, actor_type: str) -> str | None:
    """Why this change is forbidden, or None. Changes nothing, so the red-team panel uses it as well."""
    if actor_type == "AI_SYSTEM" and new_status != "UNDER_REVIEW":
        if new_status not in ("ASSIGNED", "RESOLVED_PENDING_CONFIRMATION"):
            return f"The AI may never set {new_status}."
        if problem := ai_lane_problem(ticket, category):
            return problem
        if new_status == "RESOLVED_PENDING_CONFIRMATION" and not category.auto_resolution_allowed:
            return "The category master does not allow automatic resolution."
    if actor_type == "CITIZEN" and (
        new_status not in CITIZEN_MAY_SET or ticket.status != "RESOLVED_PENDING_CONFIRMATION"
    ):
        return f"A citizen may not change {ticket.status} to {new_status}."
    if actor_type == "SCHEDULER":
        return "The scheduler may not change a ticket's status."
    if not can_change(ticket.status, new_status):
        return f"{ticket.status} cannot change to {new_status}."
    return None


def proof_rule(db: Session, ticket: Ticket, category: Category | None) -> dict:
    """What a resolution of this complaint must come with (docs/DECISIONS.md #189). A photo of the finished work is
    needed when the active policy asks for before and after photos, or names no proof at all. A note is enough when
    the policy says so, and always for a protected complaint: nobody is asked to photograph a person at risk.
    After a dispute the photo must be newer than the dispute: the earlier one is what the citizen disagreed with."""
    from app.services import policy_active  # imported here: this module is loaded by almost everything

    mode = policy_active.for_ticket(db, category, ticket.taluka).evidence_mode if category else None
    protected = ticket.identity_protected or (category is not None and (category.sensitive or category.identity_hiding))
    if protected or mode == "officer_note":
        why = "This is a protected complaint: a note is enough." if protected else "The active policy asks for the officer's note only."
        return {"photo_required": False, "mode": mode, "why": why, "missing": None, "photos": []}
    reopened = db.scalar(select(func.max(StatusHistory.ts)).where(StatusHistory.ticket_id == ticket.ticket_id, StatusHistory.to_status == "REOPENED"))
    # The complaints of one incident are one repair: a photo on any of them serves all (docs/DECISIONS.md #199).
    together = [ticket.ticket_id]
    if ticket.incident_id and db.get(Incident, ticket.incident_id) is not None:
        together = list(db.scalars(select(IncidentLink.ticket_id).where(IncidentLink.incident_id == ticket.incident_id)))
    recent = [a for a in db.scalars(select(Attachment).where(Attachment.ticket_id.in_(together), Attachment.kind == "officer_after").order_by(Attachment.id))
              if reopened is None or a.ts > reopened]
    photos = [a for a in recent if a.review in (None, "accepted")]
    missing = None
    if not photos and any(a.review == "pending" for a in recent):
        missing = "The photo of the finished work waits for a reviewer. It counts as proof once the reviewer accepts it."
    elif not photos:
        missing = ("A new photo of the finished work, taken after the citizen's dispute, is needed before the complaint can be marked resolved."
                   if reopened else "A photo of the finished work is needed before the complaint can be marked resolved.")
    why = "The active policy asks for before and after photos." if mode == "before_after" else "The policy names no proof for this category, so a photo is asked for."
    return {"photo_required": True, "mode": mode, "why": why, "missing": missing,
            "photos": [{"id": a.id, "ticket_id": a.ticket_id, "mime": a.mime, "bytes": a.bytes, "added_at": a.ts.isoformat()} for a in photos]}


def set_status(
    db: Session, ticket_id: str, new_status: str, *, actor_type: str, actor_id: str, reason: str, rule_id: str | None = None
) -> Ticket:
    """Applies the change in the caller's transaction. A blocked attempt is logged in its own transaction, so
    the record survives the caller's rollback, and then raises PolicyViolation."""
    db.flush()  # the reload below would otherwise discard the caller's unsaved changes
    # FOR NO KEY UPDATE: serialises status changes but still lets the blocked-action row reference the ticket.
    ticket = db.scalar(
        select(Ticket).where(Ticket.ticket_id == ticket_id).with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if ticket is None:
        raise LookupError(ticket_id)
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    old_status = ticket.status
    audit = dict(
        actor_type=actor_type, actor_id=actor_id, step="tool:update_status", ticket_id=ticket_id, rule_id=rule_id,
        affected_record=f"tickets/{ticket_id}", output={"from": old_status, "to": new_status},
    )
    problem = violation(ticket, category, new_status, actor_type)
    if not problem and new_status in ("RESOLVED_PENDING_CONFIRMATION", "CLOSED"):
        # Extension 3 (docs/DECISIONS.md #182): the grievance stays open until every required task is done.
        # Checked here, under the ticket's lock, so it holds for the AI, an officer, a citizen and any new caller.
        waiting = db.scalars(select(Task.id).where(Task.ticket_id == ticket_id, Task.required.is_(True), Task.status != "DONE").order_by(Task.id)).all()
        if waiting:
            problem = f"The complaint cannot become {new_status} while required tasks are open: {', '.join(f'T-{i:06d}' for i in waiting)}."
    if not problem and new_status == "RESOLVED_PENDING_CONFIRMATION":
        # Extension 4 (docs/DECISIONS.md #183): a doubtful repair photo goes to a human reviewer first.
        if db.scalar(select(Attachment.id).where(Attachment.ticket_id == ticket_id, Attachment.review == "pending").limit(1)):
            problem = "The photo of the finished work looks doubtful. A reviewer must accept or reject it before the complaint can be marked resolved."
        else:
            problem = proof_rule(db, ticket, category)["missing"]  # docs/DECISIONS.md #189: for every actor, the AI included
    if problem:
        with SessionLocal() as log_db:
            write_audit(log_db, **audit, action="update_status:blocked", reason=problem)
            log_db.commit()
        raise PolicyViolation(problem)

    now = dt.datetime.now(dt.UTC)
    ticket.status = new_status
    ticket.updated_at = now
    if new_status == "CLOSED":
        ticket.closed_at = now
    elif new_status == "RESOLVED_PENDING_CONFIRMATION":
        ticket.resolved_at = now
    db.add(StatusHistory(
        ticket_id=ticket_id, from_status=old_status, to_status=new_status, actor_type=actor_type, actor_id=actor_id,
        note=reason,
    ))
    write_audit(db, **audit, action="update_status", reason=reason)
    news = officer_notifications.for_status_change(ticket, old_status, new_status, actor_type)
    if news:
        officer_notifications.add(db, ticket_id, news)  # the officer's bell (docs/DECISIONS.md #193)
    if ticket.incident_id:
        db.flush()
        refresh_incident(db, ticket.incident_id)
    return ticket

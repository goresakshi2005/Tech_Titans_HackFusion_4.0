"""Confirmation reminders (docs/DECISIONS.md #111). A resolution the citizen has not answered gets one reminder
after CONFIRM_REMINDER_DAYS. After twice that an officer may close it. The scheduler itself never closes anything."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Escalation, Notification, Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.notifications import add_notifications

WAITING = "RESOLVED_PENDING_CONFIRMATION"


def days_waiting(ticket: Ticket, now: dt.datetime) -> float | None:
    """Days since the resolution was proposed, or None when the ticket is not waiting for the citizen."""
    if ticket.status != WAITING or ticket.resolved_at is None:
        return None
    return (now - ticket.resolved_at).total_seconds() / 86400


def can_close_unconfirmed(ticket: Ticket, now: dt.datetime) -> bool:
    """True once the citizen was reminded and twice the reminder time has passed with no answer."""
    waited = days_waiting(ticket, now)
    return waited is not None and ticket.confirm_reminded_at is not None and waited >= 2 * settings.CONFIRM_REMINDER_DAYS


def awaiting_confirmation(db: Session, now: dt.datetime) -> list[Ticket]:
    """Tickets an officer may now close, longest wait first."""
    rows = db.scalars(select(Ticket).where(Ticket.status == WAITING).order_by(Ticket.resolved_at))
    return [t for t in rows if can_close_unconfirmed(t, now)]


URGENT = ("HIGH", "CRITICAL")
OPEN = ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED")


def flag_silence(db: Session, ticket: Ticket, about: str, reason: str) -> bool:
    """An urgent complaint whose citizen does not answer is put in front of a person: one alert row, level unchanged.
    Silence is never read as an answer, so nothing else about the ticket changes (docs/DECISIONS.md #181)."""
    if ticket.priority_label not in URGENT:
        return False
    key = f"no_reply:{about}"
    if db.scalar(select(Escalation.id).where(Escalation.ticket_id == ticket.ticket_id, Escalation.trigger_key == key)):
        return False
    db.add(Escalation(ticket_id=ticket.ticket_id, kind="no_reply", reason=reason, level=ticket.escalation_level, trigger_key=key))
    return True


def _asked_at(db: Session, ticket: Ticket) -> dt.datetime:
    """When the citizen was last asked for more details: the message that said so, else the filing."""
    asked = db.scalar(select(func.max(Notification.ts)).where(
        Notification.ticket_id == ticket.ticket_id, Notification.template_id == "MORE_DETAILS_NEEDED"))
    return asked or ticket.created_at


def remind_unanswered(now: dt.datetime | None = None) -> list[str]:
    """One reminder per complaint whose extra questions wait for the citizen. An urgent one is flagged for an officer
    at the same time. The complaint goes on being handled either way."""
    now = now or dt.datetime.now(dt.UTC)
    before = now - dt.timedelta(hours=settings.QUESTION_REMINDER_HOURS)
    done = []
    with SessionLocal() as db:
        waiting = db.scalars(
            select(Ticket).where(Ticket.status.in_(OPEN), func.cardinality(Ticket.missing_fields) > 0, Ticket.questions_reminded_at.is_(None))
            .order_by(Ticket.ticket_id).with_for_update(skip_locked=True)
        ).all()
        for ticket in waiting:
            if _asked_at(db, ticket) > before:
                continue
            channels = add_notifications(db, ticket, "DETAILS_REMINDER")
            ticket.questions_reminded_at = now
            flagged = flag_silence(db, ticket, "questions", "The citizen has not answered the extra questions. A person should try to reach them.")
            write_audit(
                db, actor_type="SCHEDULER", actor_id="reminders", step="sla", action="details_reminder",
                ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}",
                output={"template_id": "DETAILS_REMINDER", "channels": channels, "open_questions": len(ticket.missing_fields),
                        "flagged_for_officer": flagged},
                reason=f"No answer {settings.QUESTION_REMINDER_HOURS} hours after the citizen was asked for more details, so they were reminded once."
                + (" The complaint is urgent, so it was flagged for an officer." if flagged else ""),
            )
            done.append(ticket.ticket_id)
        db.commit()
    return done


def send_reminders(now: dt.datetime | None = None) -> list[str]:
    """One reminder per proposed resolution. The row lock makes two runs at once send it only once."""
    now = now or dt.datetime.now(dt.UTC)
    before = now - dt.timedelta(days=settings.CONFIRM_REMINDER_DAYS)
    with SessionLocal() as db:
        due = db.scalars(
            select(Ticket).where(Ticket.status == WAITING, Ticket.resolved_at <= before, Ticket.confirm_reminded_at.is_(None))
            .order_by(Ticket.ticket_id).with_for_update(skip_locked=True)
        ).all()
        for ticket in due:
            channels = add_notifications(db, ticket, "CONFIRM_REMINDER")
            ticket.confirm_reminded_at = now
            flagged = flag_silence(db, ticket, f"confirm:{ticket.resolved_at.isoformat()}",
                                   "The citizen has not said whether the fix worked. A person should try to reach them.")
            write_audit(
                db, actor_type="SCHEDULER", actor_id="reminders", step="sla", action="confirm_reminder",
                ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}",
                output={"template_id": "CONFIRM_REMINDER", "channels": channels, "days_waiting": round(days_waiting(ticket, now), 1),
                        "flagged_for_officer": flagged},
                reason=f"No answer {settings.CONFIRM_REMINDER_DAYS} days after the resolution was proposed, so the citizen was reminded once."
                + (" The complaint is urgent, so it was flagged for an officer." if flagged else ""),
            )
        db.commit()
        return [t.ticket_id for t in due]

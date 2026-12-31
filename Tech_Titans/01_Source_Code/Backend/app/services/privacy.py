"""Consent and erasure (docs/DECISIONS.md #137, #138). Erasing removes what identifies the citizen and their own
words. The tickets, their redacted descriptions and every audit row stay, so the record of what was decided and
why survives."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Attachment, Citizen, Dispute, IntakeSession, ResolutionFeedback, Ticket
from app.services.attachments import CITIZEN_KINDS
from app.services.audit import write_audit

ERASED = "[Erased at the citizen's request]"
OWN_WORDS = ("description_original", "confirmation_summary")


def give_consent(citizen: Citizen) -> None:
    """Records the version of the notice the citizen was shown. Kept when already given for this version."""
    if citizen.consent_version != settings.consent_version:
        citizen.consent_at, citizen.consent_version = dt.datetime.now(dt.UTC), settings.consent_version


def _scrub(draft: dict | None, redacted: str | None) -> dict | None:
    if not draft:
        return draft
    return draft | {k: ERASED for k in OWN_WORDS if k in draft} | ({"description_en": redacted or ERASED} if "description_en" in draft else {})


def erase(db: Session, citizen: Citizen) -> dict:
    """Commits. Safe to call again: a second call finds nothing left and changes nothing."""
    if citizen.erased_at is not None:
        return {"erased_at": citizen.erased_at.isoformat(), "already": True}
    tickets = db.scalars(select(Ticket).where(Ticket.citizen_id == citizen.citizen_id)).all()
    photos = 0
    for ticket in tickets:
        ticket.raw_input = ERASED
        ticket.description_en = ticket.description_redacted  # the English text held the names; the redacted one does not
        ticket.draft = _scrub(ticket.draft, ticket.description_redacted)
        ticket.transcript_corrected = None
        ticket.lat = ticket.lon = None
        for dispute in db.scalars(select(Dispute).where(Dispute.ticket_id == ticket.ticket_id)):
            dispute.reason_text = ERASED
        # The rating stays as a number; the citizen's words about it go (docs/DECISIONS.md #200).
        for feedback in db.scalars(select(ResolutionFeedback).where(ResolutionFeedback.ticket_id == ticket.ticket_id, ResolutionFeedback.reason_text.is_not(None))):
            feedback.reason_text = ERASED
        # The citizen's own photos can show a face or a house. The office's photos of its work stay.
        for photo in db.scalars(select(Attachment).where(Attachment.ticket_id == ticket.ticket_id, Attachment.kind.in_(CITIZEN_KINDS))):
            (Path(settings.UPLOAD_DIR) / Path(photo.file_name).name).unlink(missing_ok=True)
            db.delete(photo)
            photos += 1
    sessions = db.scalars(select(IntakeSession).where(IntakeSession.citizen_id == citizen.citizen_id)).all()
    now = dt.datetime.now(dt.UTC)
    for session in sessions:
        session.turns = [{"role": "citizen", "text": ERASED, "ts": now.isoformat()}]
        session.draft = _scrub(session.draft, (session.draft or {}).get("description_redacted"))
    citizen.display_name = citizen.phone = citizen.email = None
    citizen.erased_at = now
    counts = {"tickets": len(tickets), "sessions": len(sessions), "photos": photos}
    write_audit(
        db, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), step="citizen:erase", action="erased_personal_data",
        affected_record=f"citizens/{citizen.citizen_id}", output=counts,
        reason="The citizen asked for their personal data to be erased. Tickets, redacted descriptions and audit rows are kept.",
    )
    db.commit()
    return {"erased_at": now.isoformat(), "already": False, **counts}

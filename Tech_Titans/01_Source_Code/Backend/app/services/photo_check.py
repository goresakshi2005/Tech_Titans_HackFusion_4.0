"""The AI's opinion on a ticket's before and after photos (docs/DECISIONS.md #154). It is advice shown beside the
photos. It never changes a status, a route or anything else on the ticket: this module writes audit rows and nothing
more. Photos of a protected or unclassified complaint are never sent. Off unless PHOTO_CHECK_ENABLED is set."""
from __future__ import annotations

import io
import logging
from functools import lru_cache
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.schemas import PhotoCheck
from app.config import settings
from app.db.models import Attachment, AuditLog, Category, Ticket
from app.db.session import SessionLocal
from app.observability import flush, trace
from app.services import attachments
from app.services.aggregates import is_protected
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.llm import LLMUnavailable, call_structured, usage_field

log = logging.getLogger(__name__)

AGENT = "Photo Check Agent"
STEP = "photo_check"
MAX_SIDE = 768  # pixels sent to the AI: enough to see a repair, a fraction of the stored photo
NOTE_MAX = 200
SAID = {"looks_fixed": "the work looks done", "not_fixed": "the problem still looks present", "cannot_tell": "it could not tell"}


@lru_cache(maxsize=1)
def _prompt() -> str:
    return (Path(__file__).resolve().parents[1] / "agents" / "prompts" / "photo_check.md").read_text(encoding="utf-8")


def _pair(db: Session, ticket_id: str) -> tuple[Attachment, Attachment] | None:
    """The newest photo from the citizen and the newest from the office, if the ticket has both."""
    def newest(kind: str) -> Attachment | None:
        return db.scalar(select(Attachment).where(Attachment.ticket_id == ticket_id, Attachment.kind == kind).order_by(Attachment.id.desc()).limit(1))
    before, after = newest("citizen_before"), newest("officer_after")
    return (before, after) if before and after else None


def why_not(db: Session, ticket: Ticket) -> str | None:
    """Why this ticket's photos may not be checked, or None when they may."""
    if not settings.PHOTO_CHECK_ENABLED:
        return "off"
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    if ticket.identity_protected or category is None or is_protected(category):
        return "protected"  # also a ticket with no category yet: it might be sensitive
    return None if _pair(db, ticket.ticket_id) else "needs_both_photos"


def _small(db: Session, photo: Attachment) -> tuple[bytes, str] | None:
    found = attachments.read(db, photo.ticket_id, photo.id)
    if found is None:
        return None
    picture = Image.open(io.BytesIO(found[0])).convert("RGB")
    picture.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=80)
    return out.getvalue(), "image/jpeg"


def latest(db: Session, ticket: Ticket) -> dict | None:
    """The stored opinion, only while it is about the ticket's current pair of photos and may still be shown."""
    if why_not(db, ticket) is not None:
        return None
    before, after = _pair(db, ticket.ticket_id)
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket.ticket_id, AuditLog.step == STEP, AuditLog.action == "photo_checked")
                    .order_by(AuditLog.audit_id.desc()).limit(1))
    if row is None or (row.output or {}).get("photos") != [before.id, after.id]:
        return None
    return {k: row.output[k] for k in ("verdict", "same_place", "confidence", "note")} | {"checked_at": row.ts.isoformat(), "advice_only": True}


def check(ticket_id: str, *, again: bool = False) -> dict:
    """Runs the comparison once for the current pair of photos. Safe as a background task: it opens its own session,
    never raises, and leaves the ticket itself untouched. Returns {"checked": bool, "reason": ...}."""
    with SessionLocal() as db:
        ticket = db.get(Ticket, ticket_id)
        if ticket is None:
            return {"checked": False, "reason": "not_found"}
        if reason := why_not(db, ticket):
            return {"checked": False, "reason": reason}
        if not again and latest(db, ticket) is not None:
            return {"checked": False, "reason": "already_checked"}
        before, after = _pair(db, ticket_id)
        pictures = [_small(db, before), _small(db, after)]
        if None in pictures:
            return {"checked": False, "reason": "photo_missing"}
        kind = db.get(Category, ticket.category_id).subcategory
        where = dict(ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}")
        user = f"kind of complaint: {kind}\nThe first photo is from the citizen (before). The second is from the department (after)."
        shown = {"kind_of_complaint": kind, "photos": "two photos, not shown in the trace"}
        with trace(f"{ticket_id}:photo:{after.id}", AGENT, session_id=ticket_id, trace_id=ticket.langfuse_trace_id, input=shown) as root:
            root.update(metadata={"agent": AGENT, "step": STEP, "role": "Compares the before and after photos. Advice only; it changes nothing.",
                                  "decides_with": "AI model, then a confidence rule in code",
                                  "received_from": "Citizen and department (photos)", "hands_to": "Officer and citizen (advice)"})
            try:
                answer = call_structured(_prompt(), user, PhotoCheck, max_tokens=512, name="photo_check_agent", images=pictures,
                                         trace_view=lambda a: {"input": shown, "output": a.model_dump(exclude={"note"})})
            except LLMUnavailable as exc:
                if exc.code != "no_api_key":  # no key is a normal way to run the system
                    write_audit(db, actor_type="AI_SYSTEM", actor_id="photo_check_agent", step=STEP, action="photo_check_failed",
                                rule_id="R7_LLM_UNAVAILABLE", output={"photos": [before.id, after.id]},
                                reason=f"The AI was not available ({exc.code}), so no opinion on the photos is shown. Nothing else changed.", **where)
                    db.commit()
                root.update(output={"checked": False, "reason": exc.code})
                flush()
                return {"checked": False, "reason": "ai_unavailable"}
            opinion = answer.output
            # A weak opinion, or one about two different places, is shown as "cannot tell".
            verdict = opinion.verdict if opinion.confidence >= settings.PHOTO_CHECK_MIN_CONFIDENCE and opinion.same_place != "no" else "cannot_tell"
            note = mask_pii(" ".join(opinion.note.split()))[:NOTE_MAX]
            write_audit(
                db, actor_type="AI_SYSTEM", actor_id="photo_check_agent", step=STEP, action="photo_checked", model=answer.model,
                confidence=opinion.confidence,
                output={"verdict": verdict, "model_verdict": opinion.verdict, "same_place": opinion.same_place, "confidence": opinion.confidence,
                        "note": note, "photos": [before.id, after.id], **usage_field(answer.usage)},
                reason=f"Compared the before and after photos: {SAID[verdict]}. This is advice for the officer and the citizen; the status was not changed.",
                **where,
            )
            db.commit()
            root.update(output={"verdict": verdict, "same_place": opinion.same_place, "confidence": opinion.confidence, "status_changed": False})
        flush()
        return {"checked": True, "reason": None}


def check_quietly(ticket_id: str) -> None:
    """For BackgroundTasks after an upload: a failure here must never be seen as a failed upload."""
    try:
        check(ticket_id)
    except Exception:  # noqa: BLE001
        log.warning("photo check of %s failed", ticket_id, exc_info=True)

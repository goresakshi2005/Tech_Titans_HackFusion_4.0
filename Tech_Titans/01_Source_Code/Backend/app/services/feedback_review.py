"""The AI reads a citizen's "not fixed" answer and suggests what the officer could do (docs/DECISIONS.md #200).
Advice only: it never changes the complaint's status, department or lane. R6 sends a disputed complaint to an
officer, and the officer confirms with one click. The topic of a protected complaint is never sent to the AI. When
the AI is off or its answer fails the check, a fixed suggestion made from the rating and the photo is used."""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.nodes.intake import DEVANAGARI
from app.agents.schemas import FeedbackReview
from app.db.models import Attachment, Category, ResolutionFeedback, Ticket
from app.db.session import SessionLocal
from app.services.aggregates import is_protected
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.llm import LLMUnavailable, call_structured, usage_field
from app.services.why_card import LANGUAGES

log = logging.getLogger(__name__)

PROMPT = Path(__file__).resolve().parents[1] / "agents" / "prompts" / "feedback_review.md"
REASON_MAX, NOTE_MAX = 300, 600
SUGGESTIONS = {"work_again": "work again", "close_with_note": "close with a note"}
KINDS = {
    "work_not_done": "the work is not done", "partly_done": "the work is partly done", "slow": "it was slow",
    "staff_behaviour": "it is about staff behaviour", "different_problem": "it is a different problem", "unclear": "it is unclear",
}


@lru_cache(maxsize=1)
def _prompt() -> str:
    return PROMPT.read_text(encoding="utf-8")


def _fixed(rating: int, photo: bool, disputes: int) -> dict:
    """With no AI: a citizen who says "not fixed" gets the benefit of the doubt."""
    kind = "work_not_done" if rating <= 2 or photo else "unclear"
    why = "a low rating" if rating <= 2 else "a photo was sent" if photo else "the citizen says it is not fixed"
    return {"kind": kind, "suggestion": "work_again", "reason": _twice(f"Suggested from the facts only ({why}); the AI did not read the words.", disputes),
            "note": None, "ai_generated": False}


def _twice(reason: str, disputes: int) -> str:
    return reason + (f" Disputed {disputes} times: please look closely." if disputes > 1 else "")


def review(ticket_id: str) -> dict | None:
    """Writes the suggestion on the newest "not fixed" answer. Returns it, or None when there is nothing to advise on.
    Never raises: a failure here leaves the complaint with the officer, exactly where the dispute put it."""
    try:
        with SessionLocal() as db:
            return _review(db, ticket_id)
    except Exception:  # noqa: BLE001
        log.exception("feedback review of %s failed", ticket_id)
        return None


def _review(db: Session, ticket_id: str) -> dict | None:
    ticket = db.get(Ticket, ticket_id)
    feedback = db.scalar(select(ResolutionFeedback).where(ResolutionFeedback.ticket_id == ticket_id, ResolutionFeedback.fixed.is_(False))
                         .order_by(ResolutionFeedback.id.desc()).limit(1))
    if ticket is None or feedback is None or feedback.review is not None:
        return None
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    if ticket.identity_protected or category is None or is_protected(category):
        return None  # the officer decides alone; nothing about it goes to the AI
    photo = bool(db.scalar(select(func.count()).select_from(Attachment).where(
        Attachment.ticket_id == ticket_id, Attachment.kind == "citizen_dispute", Attachment.dispute_number == ticket.dispute_count)))
    disputes, rating = ticket.dispute_count, feedback.rating
    where = dict(ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}")
    result = _fixed(rating, photo, disputes)
    user = "\n".join([
        f"category: {category.subcategory}",
        f"what the office said it did: {mask_pii(ticket.resolution_text or 'not recorded')}",
        f"citizen's rating: {rating} of 5",
        f"citizen's words: {mask_pii(feedback.reason_text or '')}",
        f"photo sent with the answer: {'yes' if photo else 'no'}",
        f"times this complaint was disputed: {disputes}",
    ])
    model, usage, refused = None, {}, False
    try:
        answer = call_structured(
            _prompt().replace("{language}", LANGUAGES[ticket.language]), user, FeedbackReview, max_tokens=1024,
            name="feedback_review_agent", trace_view=lambda d: {"input": user, "output": d.model_dump()},
        )
        out, model, usage = answer.output, answer.model, usage_field(answer.usage)
        reason, note = mask_pii(out.reason.strip()), mask_pii(out.note.strip())
        ok = (0 < len(reason) <= REASON_MAX and 0 < len(note) <= NOTE_MAX and not DEVANAGARI.search(reason)
              and bool(DEVANAGARI.search(note)) == (ticket.language != "en"))
        if ok:
            result = {"kind": out.kind, "suggestion": out.suggestion, "reason": _twice(reason, disputes), "note": note, "ai_generated": True}
        else:
            refused = True
    except LLMUnavailable as exc:
        if exc.code != "no_api_key":  # no key is a normal way to run the system
            write_audit(db, actor_type="AI_SYSTEM", actor_id="feedback_review_agent", step="feedback_review", action="feedback_review_failed",
                        rule_id="R7_LLM_UNAVAILABLE", reason=f"The AI was not available ({exc.code}), so the fixed suggestion was used.", **where)
    feedback.review = result
    # The audit row holds the labels and the numbers, never the citizen's words or the AI's sentences.
    write_audit(
        db, actor_type="AI_SYSTEM", actor_id="feedback_review_agent", step="feedback_review",
        action="suggest_refused" if refused else "suggested", model=model,
        output={"kind": result["kind"], "suggestion": result["suggestion"], "rating": rating, "photo": photo, "disputes": disputes,
                "ai_generated": result["ai_generated"], **usage},
        reason=(f"Suggested to the officer: {SUGGESTIONS[result['suggestion']]}, because {KINDS[result['kind']]}. "
                "Advice only: nothing was changed and the officer decides."
                + (" The AI answer did not pass the checks, so the fixed suggestion was used." if refused else "")), **where,
    )
    db.commit()
    return result

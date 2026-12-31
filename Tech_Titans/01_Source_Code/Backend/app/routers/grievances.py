"""Citizen's view of their own tickets (spec 11.3)."""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import run_dispute
from app.db.models import Category, Citizen, Department, Dispute, Incident, Notification, ResolutionFeedback, StatusHistory, Ticket
from app.db.session import get_db
from app.routers.intake import current_citizen
from app.config import settings
from app.services import gps_photo, attachments, photo_check
from app.services.aggregates import is_protected
from app.services import feedback_review
from app.services.audit import write_audit
from app.services import policy_active
from app.services.policy import answer_problem
from app.services.priority import raise_label
from app.services.progress import pipeline_progress
from app.services.status import set_status
from app.services.why_card import why_card
from app.tools.registry import Actor, raise_escalation, safely_notify, update_status

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/grievances", tags=["grievances"])


def _own_ticket(db: Session, ticket_id: str, citizen: Citizen) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.citizen_id != citizen.citizen_id:
        raise HTTPException(404, "ticket not found")  # same answer either way: do not reveal that it exists
    return ticket


def _brief(ticket: Ticket) -> dict:
    t = ticket.as_dict()
    return {
        **{k: t[k] for k in ("ticket_id", "status", "created_at", "language", "taluka", "locality")},
        "description": ticket.draft["description_original"],
    }


def _office_contact(db: Session, ticket: Ticket) -> dict | None:
    """Another way to reach the office, offered once the citizen has said the fix did not work and until the complaint
    is finished (docs/DECISIONS.md #191). The email is the department's demo address from the data; the phone is a
    made-up helpline. A protected complaint gets the helpline only, so nobody is pointed at its department."""
    if ticket.dispute_count == 0 or ticket.status in ("CLOSED", "REJECTED"):
        return None
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    hidden = ticket.identity_protected or is_protected(category)
    department = db.get(Department, ticket.department_id) if ticket.department_id and not hidden else None
    return {
        "department": department and department.department_name, "email": department and department.contact_email_demo,
        "phone": settings.HELPLINE_PHONE_DEMO, "quote": ticket.ticket_id, "demo": True,
    }


@router.get("")
def list_own(
    citizen_id: uuid.UUID | None = None, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)
) -> list[dict]:
    if citizen_id and citizen_id != citizen.citizen_id:
        raise HTTPException(403, "you can only list your own complaints")
    rows = db.scalars(select(Ticket).where(Ticket.citizen_id == citizen.citizen_id).order_by(Ticket.created_at.desc()))
    return [_brief(t) for t in rows]


@router.get("/{ticket_id}")
def get_own(ticket_id: str, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    ticket = _own_ticket(db, ticket_id, citizen)
    history = db.scalars(select(StatusHistory).where(StatusHistory.ticket_id == ticket_id).order_by(StatusHistory.id)).all()
    sent = db.scalars(select(Notification).where(Notification.ticket_id == ticket_id).order_by(Notification.id))
    # Only a real assignment is shown, and never the department of a protected ticket.
    department = db.get(Department, ticket.department_id) if ticket.assignee and not ticket.identity_protected else None
    incident = db.get(Incident, ticket.incident_id) if ticket.incident_id else None
    proposed = next((h for h in reversed(history) if h.to_status == "RESOLVED_PENDING_CONFIRMATION"), None)
    rejected = next((h for h in history if h.to_status == "REJECTED"), None)
    closed = next((h for h in reversed(history) if h.to_status == "CLOSED"), None)
    return {
        **_brief(ticket),
        "department": department and department.department_name,
        "sla_days": ticket.sla_days if ticket.assignee else None,
        "identity_protected": ticket.identity_protected,
        "resolution_text": ticket.resolution_text,
        "resolution_by": proposed and proposed.actor_type,
        "rejection_reason": rejected and rejected.note,
        # An officer closed it after reading the citizen's "not fixed" answer: the note says why (docs/DECISIONS.md #200).
        "closing_note": closed.note if ticket.status == "CLOSED" and closed and closed.actor_type == "HUMAN_OFFICER" and closed.from_status == "UNDER_REVIEW" else None,
        "status_history": [{"status": h.to_status, "ts": h.ts.isoformat(), "actor_type": h.actor_type} for h in history],
        "notifications": [
            {"channel": n.channel, "message": n.message, "ts": n.ts.isoformat(), "delivered": n.delivered} for n in sent
        ],
        # A count only, and never for a ticket that is or might be sensitive.
        "incident_summary": {"ticket_count": incident.ticket_count}
        if incident and incident.ticket_count > 1 and not ticket.identity_protected else None,
        # Said only while the ticket has no category: an officer may since have found the right one.
        "out_of_scope_suspected": ticket.out_of_scope_suspected and ticket.category_id is None,
        "photos": attachments.listed(db, ticket_id, for_citizen=True),
        "can_add_photo": ticket.status not in ("CLOSED", "REJECTED"),
        # The AI's opinion on the photos, as a verdict only. Advice: the citizen still decides whether it is fixed.
        "photo_check": (lambda c: c and {"verdict": c["verdict"], "advice_only": True})(photo_check.latest(db, ticket)),
        "photos_go_to_ai": photo_check.why_not(db, ticket) in (None, "needs_both_photos"),
        "location_shared": ticket.lat is not None,
        # Their own position, back to the citizen who shared it, for the map on the tracker (docs/DECISIONS.md #198).
        "location": {"lat": float(ticket.lat), "lon": float(ticket.lon),
                     "accuracy_m": float(ticket.location_accuracy_m) if ticket.location_accuracy_m is not None else None}
        if ticket.lat is not None and ticket.lon is not None else None,
        "can_explain": ticket.status != "SUBMITTED",  # GET .../why; before that the routing is not decided
        # Extra questions the active policy asks for this kind of complaint (docs/DECISIONS.md #179). Only the ones
        # still open are listed, and never for a finished complaint.
        "questions": policy_active.questions(db, ticket, db.get(Category, ticket.category_id) if ticket.category_id else None)
        if ticket.status not in ("CLOSED", "REJECTED") else [],
        "due_at": ticket.due_at.isoformat() if ticket.assignee and ticket.due_at else None,
        "office_contact": _office_contact(db, ticket),
    }


class AnswersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, str | int | bool | float] = Field(max_length=20)


@router.post("/{ticket_id}/answers")
def answer_questions(
    ticket_id: str, body: AnswersIn, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)
) -> dict:
    """The citizen answers the extra questions on the complaint they already filed. Nothing else about it changes:
    the same number, the same history. The answers themselves are not written to the audit log."""
    ticket = _own_ticket(db, ticket_id, citizen)
    if ticket.status in ("CLOSED", "REJECTED"):
        raise HTTPException(409, "this complaint is finished")
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    defs = policy_active.field_defs(db)
    asked = policy_active.for_ticket(db, category, ticket.taluka).required_fields if category else []
    given = {k: (v.strip() if isinstance(v, str) else v) for k, v in body.answers.items()}
    if unknown := sorted(set(given) - set(asked)):
        raise HTTPException(422, f"not asked for this complaint: {', '.join(unknown)}")
    if wrong := sorted(k for k, v in given.items() if answer_problem(defs[k], given) or (isinstance(v, str) and len(v) > 200)):
        raise HTTPException(422, f"please check your answer to: {', '.join(wrong)}")
    ticket.answers = {**(ticket.answers or {}), **given}
    ticket.missing_fields = list(policy_active.missing_for(db, ticket, category))
    write_audit(
        db, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), step="citizen:answers", action="details_answered",
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}",
        output={"answered": sorted(given), "still_needed": ticket.missing_fields},
        reason=f"The citizen answered {len(given)} extra question(s). {len(ticket.missing_fields)} still open.",
    )
    db.commit()
    return {"ticket_id": ticket_id, "still_needed": ticket.missing_fields}


@router.get("/{ticket_id}/progress")
def progress(ticket_id: str, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    """The pipeline steps for the citizen's own ticket, polled while it is being processed."""
    return pipeline_progress(db, _own_ticket(db, ticket_id, citizen), full=False)


LOW_RATING = 2  # at or under this, the citizen says why (docs/DECISIONS.md #200)


class ConfirmIn(BaseModel):
    """How satisfied the citizen is with the work. The app always sends a rating; older links may not."""
    model_config = ConfigDict(str_strip_whitespace=True)
    rating: int | None = Field(default=None, ge=1, le=5)
    reason_text: str | None = Field(default=None, max_length=2000)


def _feedback(db: Session, ticket_id: str, citizen: Citizen, *, fixed: bool, rating: int | None, reason: str | None) -> None:
    """Keeps the rating and the citizen's words, and an audit row with the numbers only: never the words."""
    if rating is None:
        return
    db.add(ResolutionFeedback(ticket_id=ticket_id, fixed=fixed, rating=rating, reason_text=reason or None))
    write_audit(
        db, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), step="citizen:feedback", action="rated_resolution",
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", output={"rating": rating, "fixed": fixed, "gave_reason": bool(reason)},
        reason=f"The citizen rated the resolution {rating} of 5 and says the problem is {'fixed' if fixed else 'not fixed'}.",
    )


@router.post("/{ticket_id}/confirm")
def confirm_resolution(
    ticket_id: str, body: ConfirmIn | None = None, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)
) -> dict:
    _own_ticket(db, ticket_id, citizen)
    body = body or ConfirmIn()
    if body.rating is not None and body.rating <= LOW_RATING and len(body.reason_text or "") < 3:
        raise HTTPException(422, "Please say why the rating is low.")
    actor = Actor("CITIZEN", str(citizen.citizen_id))
    db.rollback()  # the tools use their own transactions
    result = update_status(ticket_id, "CLOSED", actor, "The citizen confirmed that the problem is resolved.")
    _feedback(db, ticket_id, citizen, fixed=True, rating=body.rating, reason=body.reason_text)
    db.commit()
    safely_notify(ticket_id, "TICKET_CLOSED", Actor("AI_SYSTEM", "notifier"))
    return {"ticket_id": ticket_id, **result}


class DisputeIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    reason_text: str = Field(min_length=3, max_length=2000)
    rating: int | None = Field(default=None, ge=1, le=5)


@router.post("/{ticket_id}/dispute")
def dispute_resolution(
    ticket_id: str, body: DisputeIn, background: BackgroundTasks, citizen: Citizen = Depends(current_citizen),
    db: Session = Depends(get_db),
) -> dict:
    """The fix did not work: reopen and send it to an officer (spec 8.2, R6)."""
    _own_ticket(db, ticket_id, citizen)
    ticket = set_status(
        db, ticket_id, "REOPENED", actor_type="CITIZEN", actor_id=str(citizen.citizen_id),
        reason="The citizen disputed the resolution.", rule_id="R6_DISPUTE_REOPENED",
    )
    ticket.dispute_count += 1
    # The old assignment is over. `resolution_text` stays, so the officer can see what was disputed.
    ticket.route, ticket.assignee, ticket.resolved_at = "human", None, None
    ticket.priority_label = raise_label(ticket.priority_label, 1)
    db.add(Dispute(ticket_id=ticket_id, reason_text=body.reason_text))
    _feedback(db, ticket_id, citizen, fixed=False, rating=body.rating, reason=body.reason_text)
    write_audit(
        db, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), step="citizen:dispute", action="disputed_resolution",
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", rule_id="R6_DISPUTE_REOPENED",
        output={"dispute_number": ticket.dispute_count}, reason="The citizen says the problem is not fixed.",
    )
    number = ticket.dispute_count
    db.commit()
    # A dispute moves the complaint up one level, once per dispute (docs/DECISIONS.md #180). If that fails the dispute
    # itself stands: the complaint is reopened and with an officer.
    actor = Actor("CITIZEN", str(citizen.citizen_id))
    try:
        raise_escalation(ticket_id, "dispute", None, "The citizen says the problem is not fixed.", actor,
                         rule_id="R6_DISPUTE_REOPENED", trigger_key=f"dispute:{number}")
    except Exception as exc:  # noqa: BLE001
        log.warning("escalation after the dispute of %s failed: %s", ticket_id, type(exc).__name__)
    background.add_task(run_dispute, ticket_id)
    background.add_task(feedback_review.review, ticket_id)  # advice for the officer; changes nothing (docs/DECISIONS.md #200)
    return {"ticket_id": ticket_id, "status": "REOPENED"}


@router.get("/{ticket_id}/why")
def why(ticket_id: str, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    ticket = _own_ticket(db, ticket_id, citizen)
    if ticket.status == "SUBMITTED":
        raise HTTPException(409, "the complaint is still being processed")
    return why_card(db, ticket)


@router.post("/photo-check")
async def check_photo(file: UploadFile = File(...), citizen: Citizen = Depends(current_citizen)) -> dict:
    """Says whether a photo file will be accepted as a GPS photo, before the complaint it belongs to is filed
    (docs/DECISIONS.md #198). Nothing is stored. The position goes back to the phone that sent the photo, so the
    page can fill in the place of the problem."""
    content = await file.read(settings.UPLOAD_MAX_BYTES + 1)
    try:
        attachments.clean(content)
        position = gps_photo.position_of(content, lat=None, lon=None, accuracy_m=None, live=False)
    except gps_photo.Refused as exc:
        raise HTTPException(422, str(exc)) from exc
    except attachments.BadPhoto as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    if position is None:
        return {"position_source": None, "lat": None, "lon": None, "taken_at": None}
    return {"position_source": position.source, "lat": position.lat, "lon": position.lon, "taken_at": position.taken_at.isoformat()}


@router.post("/{ticket_id}/attachments", status_code=201)
async def add_photo(
    ticket_id: str, background: BackgroundTasks, file: UploadFile = File(...), lat: float | None = Form(default=None), lon: float | None = Form(default=None), accuracy_m: float | None = Form(default=None),
    live: bool = Form(default=False), citizen: Citizen = Depends(current_citizen),
    db: Session = Depends(get_db),
) -> dict:
    """A photo of the problem, from the citizen. JPEG, PNG or WebP. Only a GPS photo is accepted (docs/DECISIONS.md
    #198): one taken in the page (`live`, with `lat`, `lon` and `accuracy_m` read at that moment), or a file that
    carries its own position and a recent time. A refusal is 422 with `no_location`, `no_time`, `too_old` or
    `bad_time` at the start of the message."""
    ticket = _own_ticket(db, ticket_id, citizen)
    if ticket.status in ("CLOSED", "REJECTED"):
        raise HTTPException(409, "the complaint is finished")
    content = await file.read(settings.UPLOAD_MAX_BYTES + 1)
    try:
        position = gps_photo.position_of(content, lat=lat, lon=lon, accuracy_m=accuracy_m, live=live, required=not attachments.known_protected(db, ticket))
        row = attachments.add(db, ticket, "citizen_before", content, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), position=position)
    except gps_photo.Refused as exc:
        raise HTTPException(422, str(exc)) from exc
    except attachments.BadPhoto as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    if photo_check.why_not(db, ticket) is None:
        background.add_task(photo_check.check_quietly, ticket_id)
    return {"id": row.id, "kind": row.kind, "mime": row.mime, "bytes": row.bytes, "position_source": row.position_source}


@router.post("/{ticket_id}/dispute/photo", status_code=201)
async def add_dispute_photo(
    ticket_id: str, file: UploadFile = File(...), lat: float | None = Form(default=None), lon: float | None = Form(default=None), accuracy_m: float | None = Form(default=None),
    live: bool = Form(default=False), citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db),
) -> dict:
    """A photo that shows the problem is still there, sent with a dispute (docs/DECISIONS.md #188). The dispute never
    waits for it: the complaint is already reopened, and the photo is added to the same complaint."""
    ticket = _own_ticket(db, ticket_id, citizen)
    if ticket.dispute_count == 0:
        raise HTTPException(409, "this complaint has no dispute")
    if ticket.status in ("CLOSED", "REJECTED", "RESOLVED_PENDING_CONFIRMATION"):
        raise HTTPException(409, "the dispute is over; dispute the new resolution first")
    content = await file.read(settings.UPLOAD_MAX_BYTES + 1)
    try:
        position = gps_photo.position_of(content, lat=lat, lon=lon, accuracy_m=accuracy_m, live=live, required=not attachments.known_protected(db, ticket))
        row = attachments.add(db, ticket, "citizen_dispute", content, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), dispute_number=ticket.dispute_count, position=position)
    except gps_photo.Refused as exc:
        raise HTTPException(422, str(exc)) from exc
    except attachments.BadPhoto as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return {"id": row.id, "kind": row.kind, "mime": row.mime, "bytes": row.bytes, "dispute_number": row.dispute_number, "position_source": row.position_source}


@router.get("/{ticket_id}/attachments/{attachment_id}")
def photo(ticket_id: str, attachment_id: int, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> Response:
    _own_ticket(db, ticket_id, citizen)
    found = attachments.read(db, ticket_id, attachment_id, for_citizen=True)
    if found is None:
        raise HTTPException(404, "photo not found")
    return Response(found[0], media_type=found[1], headers={"Cache-Control": "private, max-age=3600"})

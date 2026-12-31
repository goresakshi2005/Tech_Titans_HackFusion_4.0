"""Citizen registration and intake chat, typed or spoken (spec 11.2, 15)."""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.agents.graph import run_ticket
from app.agents.nodes.intake import NOT_REDACTED, citizen_text, intake_normalise, match_taluka
from app.agents.trace_view import AGENTS, CITIZEN, handoff
from app.agents.schemas import IntakeDraft, Language, StoredDraft, Urgency
from app.config import settings
from app.services import injection, privacy
from app.db.models import AuditLog, Citizen, History, IntakeSession, StatusHistory, Ticket
from app.db.session import get_db
from app.observability import trace, trace_id_for
from app.services import stt
from app.services.llm import usage_field
from app.services.ratelimit import check as check_rate
from app.services.audit import write_audit
from app.services.duplicates import find_candidates
from app.services.embeddings import embed_text
from app.services.places import known_localities
from app.services.priority import priority
from app.services.status import next_ticket_id
from app.tools import webhooks

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["intake"])

# Draft fields that may go to the audit log. Free text in the citizen's words never does.
AUDIT_FIELDS = {
    "language", "category_guess", "taluka", "urgency", "affected_scope", "sentiment", "risk_signals",
    "injection_suspected", "missing_fields", "needs_clarification",
}


class CitizenIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=200)
    preferred_language: Language = "en"
    consent: bool = False  # the citizen was shown the privacy notice


class SessionIn(BaseModel):
    language: Language | None = None


class MessageIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000)
    input_mode: Literal["text", "voice"] = "text"  # "voice" when the citizen sends a transcript they checked
    # Made by the citizen's device, one per message. The same message sent again after a lost connection is answered
    # from what was stored, and counts once (docs/DECISIONS.md #181).
    client_message_id: str | None = Field(default=None, min_length=8, max_length=64)


class DraftEdits(BaseModel):
    """The description is not editable here: changing it must go back through the intake agent as a message,
    otherwise the English and redacted versions would no longer match it."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category_guess: str | None = Field(default=None, max_length=200)
    taluka: str | None = None
    locality: str | None = Field(default=None, max_length=200)
    urgency: Urgency | None = None
    language: Language | None = None


class Location(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, lt=100_000)


class ConfirmIn(BaseModel):
    draft_edits: DraftEdits | None = None
    location: Location | None = None  # only when the citizen pressed "use my location"


def current_citizen(x_citizen_id: uuid.UUID = Header(), db: Session = Depends(get_db)) -> Citizen:
    citizen = db.get(Citizen, x_citizen_id)
    if citizen is None:
        raise HTTPException(401, "unknown citizen id")
    return citizen


def _session(db: Session, session_id: uuid.UUID, citizen: Citizen) -> IntakeSession:
    row = db.scalar(select(IntakeSession).where(IntakeSession.session_id == session_id).with_for_update())
    if row is None or row.citizen_id != citizen.citizen_id:
        raise HTTPException(404, "intake session not found")
    return row


def _talukas(db: Session) -> list[str]:
    return list(db.scalars(select(History.broad_location_taluka).distinct().order_by(History.broad_location_taluka)))


def _turn(role: str, message: str) -> dict:
    return {"role": role, "text": message, "ts": dt.datetime.now(dt.UTC).isoformat()}


@router.post("/citizens", status_code=201)
def create_citizen(body: CitizenIn, request: Request, db: Session = Depends(get_db)) -> dict:
    check_rate(f"citizens:{request.client.host if request.client else 'unknown'}", settings.RATE_LIMIT_CITIZENS_PER_HOUR, 3600)
    citizen = Citizen(citizen_id=uuid.uuid4(), **body.model_dump(exclude={"consent"}))
    if body.consent:
        privacy.give_consent(citizen)
    db.add(citizen)
    db.commit()
    return {"citizen_id": str(citizen.citizen_id), "consent_version": citizen.consent_version}


def _self(citizen_id: uuid.UUID, citizen: Citizen) -> Citizen:
    if citizen_id != citizen.citizen_id:
        raise HTTPException(403, "you can only do this for yourself")
    return citizen


@router.get("/consent")
def consent_notice() -> dict:
    """Which version of the privacy notice is current. The text itself is in the app, in three languages."""
    return {"version": settings.consent_version, "photo_check": settings.PHOTO_CHECK_ENABLED}


@router.post("/citizens/{citizen_id}/consent")
def consent(citizen_id: uuid.UUID, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    privacy.give_consent(_self(citizen_id, citizen))
    db.commit()
    return {"consent_version": citizen.consent_version, "consent_at": citizen.consent_at.isoformat()}


@router.post("/citizens/{citizen_id}/erase")
def erase(citizen_id: uuid.UUID, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    """Removes the citizen's name, phone, e-mail, own words, photos and position. Their complaints stay open and
    are still handled; the id keeps working, so they can still follow and confirm them."""
    return privacy.erase(db, _self(citizen_id, citizen))


class EmailIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    # One @, something on both sides, a dot in the domain, no spaces. Whether it exists is found out by sending.
    email: str | None = Field(default=None, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email_state(citizen: Citizen) -> dict:
    """Shown back to the citizen: the address with its name part hidden, and whether this server really sends."""
    name, _, domain = (citizen.email or "").partition("@")
    return {
        "email": f"{name[:1]}•••@{domain}" if citizen.email else None,
        "delivery": "real" if settings.SMTP_ENABLED or webhooks.notify_url() else "simulated",
    }


@router.get("/citizens/{citizen_id}/email")
def email_for_updates(citizen_id: uuid.UUID, citizen: Citizen = Depends(current_citizen)) -> dict:
    """Whether the citizen gets status updates by e-mail. The address is never returned in full."""
    return _email_state(_self(citizen_id, citizen))


@router.post("/citizens/{citizen_id}/email")
def set_email_for_updates(
    citizen_id: uuid.UUID, body: EmailIn, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)
) -> dict:
    """Sets, changes or (with `null`) removes the address for status updates (docs/DECISIONS.md #168). Updates about
    sensitive or not yet classified complaints are never e-mailed, whatever is set here."""
    _self(citizen_id, citizen)
    if citizen.erased_at is not None:
        raise HTTPException(409, "personal data was erased for this id")
    check_rate(f"email:{citizen.citizen_id}", 10, 3600)
    citizen.email = body.email or None
    write_audit(  # the address itself is never written here
        db, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), step="citizen:email",
        action="email_set" if citizen.email else "email_removed", affected_record=f"citizens/{citizen.citizen_id}",
        reason="The citizen asked for status updates by e-mail." if citizen.email else "The citizen stopped status updates by e-mail.",
    )
    db.commit()
    return _email_state(citizen)


def _reply(db: Session, draft: StoredDraft, transcript: str) -> dict:
    """What the citizen's screen needs after a message. Built from the stored draft, so it can be given again."""
    return {
        "transcript": transcript,
        "needs_transcript_check": False,
        "draft": draft.intake_draft().model_dump(),
        "needs_clarification": draft.needs_clarification,
        "clarifying_question": draft.clarifying_question,
        "similar_open_count": len(_similar(db, draft)),
        "llm_unavailable": draft.llm_unavailable,
    }


@router.get("/intake/sessions/unfinished")
def unfinished_session(citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    """The citizen's newest report that was started and never submitted, so it can be taken up again later, on this
    device or another. Their own words go back to them only. Nothing here files anything."""
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=settings.DRAFT_KEEP_DAYS)
    rows = db.scalars(
        select(IntakeSession).where(IntakeSession.citizen_id == citizen.citizen_id, IntakeSession.discarded_at.is_(None),
                                    IntakeSession.created_at >= since, IntakeSession.draft.is_not(None))
        .order_by(IntakeSession.created_at.desc()).limit(10)
    )
    row = next((r for r in rows if r.turns and not r.draft.get("ticket_id")), None)
    if row is None:
        return {"session": None}
    draft = StoredDraft(**row.draft)
    last = next((t["text"] for t in reversed(row.turns) if t["role"] == "citizen"), "")
    return {"session": {
        "session_id": str(row.session_id), "talukas": _talukas(db), "saved_at": (row.updated_at or row.created_at).isoformat(),
        "turns": [{"role": t["role"], "text": t["text"]} for t in row.turns],
        "reply": _reply(db, draft, last),
    }}


@router.post("/intake/{session_id}/discard")
def discard_session(session_id: uuid.UUID, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    """The citizen does not want to go on with this report. A submitted one cannot be discarded here."""
    row = _session(db, session_id, citizen)
    if row.draft and row.draft.get("ticket_id"):
        raise HTTPException(409, "this complaint is already submitted")
    row.discarded_at = row.discarded_at or dt.datetime.now(dt.UTC)
    db.commit()
    return {"discarded": True}


@router.post("/intake/sessions", status_code=201)
def create_session(body: SessionIn, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    row = IntakeSession(session_id=uuid.uuid4(), citizen_id=citizen.citizen_id, language=body.language, turns=[])
    db.add(row)
    db.commit()
    return {"session_id": str(row.session_id), "talukas": _talukas(db)}


def _similar(db: Session, draft: StoredDraft) -> list[dict]:
    """Open complaints that look like this draft. There is no category yet, so every ticket that is or might be
    sensitive is left out, and a draft with risk signals gets no comparison at all. Only a hint: never blocks filing."""
    if draft.llm_unavailable or draft.needs_clarification or draft.risk_signals:
        return []
    try:
        vector = embed_text(draft.description_en)
    except Exception as exc:  # noqa: BLE001
        log.warning("similar-complaints check skipped: %s", type(exc).__name__)
        return []
    found = find_candidates(
        db, vector, taluka=draft.taluka, locality=draft.locality, at=dt.datetime.now(dt.UTC), public_only=True
    )
    return [
        {"ticket_id": c.ticket.ticket_id, "locality": c.ticket.locality, "created_at": c.ticket.created_at.isoformat(),
         "status": c.ticket.status}
        for c in found if c.matches
    ]


@router.get("/intake/{session_id}/similar")
def similar(session_id: uuid.UUID, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> list[dict]:
    row = _session(db, session_id, citizen)
    return _similar(db, StoredDraft(**row.draft)) if row.draft else []


async def message_input(request: Request) -> MessageIn | bytes:
    """JSON `{text}` or multipart `audio`: one endpoint takes both (spec 11.2)."""
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        try:
            return MessageIn.model_validate_json(await request.body())
        except ValidationError as exc:
            raise RequestValidationError(exc.errors(include_input=False, include_context=False)) from exc
    async with request.form(max_files=1, max_fields=1, max_part_size=stt.MAX_BYTES) as form:
        upload = form.get("audio")
        if not isinstance(upload, UploadFile):
            raise HTTPException(422, "send the recording as the file field 'audio'")
        audio = await upload.read(stt.MAX_BYTES + 1)
    if len(audio) > stt.MAX_BYTES:
        raise HTTPException(413, "the recording is too large")
    return audio


def _hear(audio: bytes, session_id: uuid.UUID, db: Session) -> stt.Transcript:
    audit = dict(actor_type="AI_SYSTEM", actor_id="speech_to_text", step="intake", affected_record=f"intake_sessions/{session_id}",
                 trace_id=trace_id_for(str(session_id)))
    try:
        heard = stt.transcribe(audio, keyterms=sorted({*_talukas(db), *known_localities(db)}))
    except stt.BadAudio as exc:
        raise HTTPException(422, str(exc)) from exc
    except stt.STTUnavailable as exc:
        write_audit(db, **audit, action="transcription_failed", reason=f"Speech to text was not available ({exc.code}).")
        db.commit()
        raise HTTPException(503, "voice is not available right now, please type") from exc
    write_audit(db, **audit, action="transcribed", model=heard.model, confidence=heard.confidence,
                output={"needs_check": heard.needs_check}, reason="Turned the recording into text.")
    db.commit()
    return heard


MESSAGE_BODY = {"requestBody": {"required": True, "content": {
    "application/json": {"schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}},
    "multipart/form-data": {"schema": {"type": "object", "required": ["audio"], "properties": {
        "audio": {"type": "string", "format": "binary", "description": "webm, ogg, mp4 or wav, at most 30 seconds"}}}},
}}}


@router.post("/intake/{session_id}/message", openapi_extra=MESSAGE_BODY)
def post_message(
    session_id: uuid.UUID, message: MessageIn | bytes = Depends(message_input), citizen: Citizen = Depends(current_citizen),
    db: Session = Depends(get_db),
) -> dict:
    check_rate(f"messages:{citizen.citizen_id}", settings.RATE_LIMIT_MESSAGES_PER_MINUTE, 60)  # before any AI call is paid for
    if isinstance(message, bytes):
        row = db.get(IntakeSession, session_id)  # checked before paying for a transcription
        if row is None or row.citizen_id != citizen.citizen_id:
            raise HTTPException(404, "intake session not found")
        heard = _hear(message, session_id, db)
        if heard.needs_check:
            # "Did I hear this right?" The citizen corrects it and sends it as text; nothing is recorded yet.
            return {"transcript": heard.text, "needs_transcript_check": True}
        body = MessageIn(text=heard.text, input_mode="voice")
    else:
        body = message
    # The row lock also serialises two quick messages, so neither turn is lost.
    row = _session(db, session_id, citizen)
    if row.draft and row.draft.get("ticket_id"):
        raise HTTPException(409, "this complaint is already submitted")
    if body.client_message_id and body.client_message_id == row.last_message_id and row.draft:
        # The same message again: the first answer was lost on the way. No second turn, no second AI call.
        return _reply(db, StoredDraft(**row.draft), body.text)

    turns = [*row.turns, _turn("citizen", body.text) | {"mode": body.input_mode}]
    with trace(str(session_id), AGENTS["intake"].name, input={"message_number": sum(t["role"] == "citizen" for t in turns)}) as span:
        span.update(metadata=handoff("intake", CITIZEN, f"{CITIZEN} (confirms the draft), then {AGENTS['classify'].name}"))
        result = intake_normalise(turns, _talukas(db), row.language, (citizen.display_name,), known_localities(db))
        span.update(output={"needs_clarification": result.draft.needs_clarification, "error": result.error})
    draft = result.draft
    reply = draft.clarifying_question if draft.needs_clarification else draft.confirmation_summary
    row.turns = [*turns, _turn("assistant", reply)]
    row.draft = draft.model_dump()
    row.last_message_id, row.updated_at = body.client_message_id, dt.datetime.now(dt.UTC)

    if result.error:
        outcome = {
            "action": "intake_failed", "rule_id": "R7_LLM_UNAVAILABLE",
            "reason": f"AI intake was not available ({result.error}); the complaint will go to a human officer.",
        }
    elif draft.needs_clarification:
        outcome = {"action": "asked_clarification", "reason": f"Missing details: {', '.join(draft.missing_fields)}."}
    else:
        outcome = {"action": "drafted", "reason": "Structured the complaint into a draft for the citizen to confirm."}
    write_audit(
        db, actor_type="AI_SYSTEM", actor_id="intake_agent", step="intake",
        model=result.model or settings.llm_model, input_summary=draft.description_redacted,
        output=draft.model_dump(include=AUDIT_FIELDS) | usage_field(result.usage), affected_record=f"intake_sessions/{session_id}",
        trace_id=trace_id_for(str(session_id)), **outcome,
    )
    db.commit()
    return _reply(db, draft, body.text)


def _apply_edits(draft: StoredDraft, edits: DraftEdits | None, talukas: list[str]) -> list[str]:
    """Returns the names of the fields the citizen changed."""
    if edits is None:
        return []
    changes = edits.model_dump(exclude_unset=True)
    if changes.get("taluka"):
        changes["taluka"] = match_taluka(changes["taluka"], talukas)
        if changes["taluka"] is None:
            raise HTTPException(422, "unknown taluka")
    changed = []
    for field, value in changes.items():
        if field in ("taluka", "locality"):
            value = value or None
        elif value is None:
            continue
        if getattr(draft, field) != value:
            setattr(draft, field, value)
            changed.append(field)
    return changed


@router.post("/intake/{session_id}/confirm", status_code=201)
def confirm(
    session_id: uuid.UUID, body: ConfirmIn, background: BackgroundTasks,
    citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db),
) -> dict:
    row = _session(db, session_id, citizen)
    if not row.draft:
        raise HTTPException(409, "there is no draft to confirm yet")
    draft = StoredDraft(**row.draft)
    if draft.ticket_id:  # double tap on Confirm: return the same ticket, never file twice
        return {"ticket_id": draft.ticket_id, "status": db.get(Ticket, draft.ticket_id).status}
    if draft.needs_clarification:
        raise HTTPException(409, "the draft still needs details before it can be submitted")
    check_rate(f"tickets:{citizen.citizen_id}", settings.RATE_LIMIT_TICKETS_PER_DAY, 86400)

    edited = _apply_edits(draft, body.draft_edits, _talukas(db))
    ticket_id = next_ticket_id(db)
    final: IntakeDraft = draft.intake_draft()
    # Safe starting point: unclassified and waiting for a human until the graph has run the policy gate.
    rules = ["R0_NO_CATEGORY"] + (["R7_LLM_UNAVAILABLE"] if draft.llm_unavailable else [])
    score, label = priority(None, final.urgency, final.affected_scope)
    db.add(Ticket(
        ticket_id=ticket_id, citizen_id=citizen.citizen_id, language=final.language,
        input_mode="voice" if any(t.get("mode") == "voice" for t in row.turns) else "text",
        raw_input=citizen_text(row.turns), description_en=final.description_en,
        description_redacted=final.description_redacted, draft=final.model_dump(), category_id=None,
        route="human", gate_rule_ids=rules, status="SUBMITTED", priority_label=label, priority_score=score,
        sentiment=final.sentiment, urgency=final.urgency, taluka=final.taluka, locality=final.locality,
        # The exact position, as the citizen chose to share it (docs/DECISIONS.md #198, which replaces the rounding
        # of #132). It is shown to officers only, and to a sensitive reviewer only when the complaint is protected.
        lat=round(body.location.lat, 6) if body.location else None, lon=round(body.location.lon, 6) if body.location else None,
        location_accuracy_m=round(body.location.accuracy_m, 1) if body.location and body.location.accuracy_m is not None else None,
    ))
    db.flush()
    db.add(StatusHistory(
        ticket_id=ticket_id, from_status=None, to_status="SUBMITTED", actor_type="CITIZEN",
        actor_id=str(citizen.citizen_id), note="Draft confirmed by citizen",
    ))
    write_audit(
        db, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), step="citizen:confirm", action="confirmed_draft",
        ticket_id=ticket_id, output={"edited_fields": edited, "location_shared": body.location is not None}, affected_record=f"tickets/{ticket_id}",
        reason="Citizen confirmed the draft" + (f" after editing {', '.join(edited)}." if edited else "."),
    )
    # Extension 2 (docs/DECISIONS.md #185): what the text asks for beyond the complaint is written down as not acted on.
    quote = None if final.description_redacted == NOT_REDACTED else final.description_redacted
    injection.record(db, ticket_id, injection.scan(citizen_text(row.turns), final.description_en, quote=quote), flagged_by_ai=final.injection_suspected)
    # The intake rows were written before the ticket existed; attach them so its timeline is complete.
    db.execute(update(AuditLog).where(
        AuditLog.affected_record == f"intake_sessions/{session_id}", AuditLog.ticket_id.is_(None)
    ).values(ticket_id=ticket_id))
    draft.ticket_id = ticket_id
    row.draft = draft.model_dump()
    db.commit()
    background.add_task(run_ticket, ticket_id, str(session_id))
    return {"ticket_id": ticket_id, "status": "SUBMITTED"}

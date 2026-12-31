"""Officer review queue and actions (spec 11.4)."""
from __future__ import annotations

import datetime as dt
import secrets
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.agents.nodes.intake import NOT_REDACTED
from app.agents.nodes.policy_gate import RULES
from app.config import settings
from app.db.models import (
    Attachment, AuditLog, Category, Citizen, Department, Dispute, Escalation, History, Incident, Notification, ResolutionFeedback, StatusHistory, Ticket, WebhookDelivery, WorkOrder,
)
from app.db.session import get_db
from app.services import attachments, evidence, gps_photo, injection, photo_check, policy_active, together
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.incidents import display_id, unlink
from app.services.priority import LEVELS, terms
from app.services.progress import pipeline_progress
from app.services.reminders import can_close_unconfirmed
from app.services.tasks import for_ticket as task_list
from app.services.sla_predictor import risk_label
from app.services.status import PolicyViolation, can_change, proof_rule
from app.services.officer_help import draft_reply
from app.tools.registry import (
    ESCALATABLE, MAX_LEVEL, Actor, level_name, owner_name, propose_resolution, raise_escalation, run_assignment, safely_notify,
    shared_work_order, update_status,
)


def require_officer(authorization: str = Header(default="")) -> str:
    """Returns the officer's role. Demo auth: two shared tokens (spec 11, 8.8)."""
    given = authorization.encode()
    for role, token in (("officer", settings.OFFICER_API_TOKEN), ("sensitive_reviewer", settings.SENSITIVE_REVIEWER_TOKEN)):
        if token and secrets.compare_digest(given, f"Bearer {token}".encode()):
            return role
    raise HTTPException(401, "officer token required")


router = APIRouter(prefix="/api/review", tags=["review"], dependencies=[Depends(require_officer)])


def _evidence(db: Session, ticket_ids: list[str]) -> dict[str, AuditLog]:
    """The latest case-memory row per ticket: the audit log is where the evidence is kept."""
    rows = db.scalars(select(AuditLog).where(AuditLog.ticket_id.in_(ticket_ids), AuditLog.step == "case_memory").order_by(AuditLog.audit_id))
    return {row.ticket_id: row for row in rows}


def _cases(db: Session, row: AuditLog | None) -> list[dict]:
    if row is None or not row.retrieved_case_ids:
        return []
    found = {h.grievance_id: h for h in db.scalars(select(History).where(History.grievance_id.in_(row.retrieved_case_ids)))}
    similarity = (row.output or {}).get("similarity", {})
    planted = (row.output or {}).get("instructions_in_cases", {})
    return [
        {
            "grievance_id": i, "category_id": h.category_id, "subcategory": h.subcategory, "complaint_text": h.complaint_text,
            "status": h.status, "resolution_text": h.resolution_text or None, "citizen_feedback": h.citizen_feedback or None,
            "duration_days": (h.resolution_date - h.submission_date).days if h.resolution_date else None,
            "similarity": similarity.get(i), "contains_instruction": i in planted,
        }
        for i in row.retrieved_case_ids if (h := found.get(i))
    ]


def _classification(db: Session, ticket_id: str) -> dict | None:
    """Why this category, and what else was considered."""
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.step == "classify")
                    .order_by(AuditLog.audit_id.desc()).limit(1))
    if row is None:
        return None
    others = (row.output or {}).get("alternatives", [])
    names = {c.category_id: c.subcategory for c in db.scalars(
        select(Category).where(Category.category_id.in_([a["category_id"] for a in others])))}
    suggested = (row.output or {}).get("suggested_category")
    hinted = db.get(Category, suggested["category_id"]) if suggested else None
    return {
        # Set only when the AI could not classify: what similar past cases were filed under. A hint for the officer.
        "suggested_category": hinted and {
            "category_id": hinted.category_id, "subcategory": hinted.subcategory, "department_id": hinted.responsible_department_id,
            "department": hinted.responsible_department, "sensitive": hinted.sensitive or hinted.identity_hiding,
            "votes": suggested["votes"], "of": suggested["of"],
        },
        "rationale": row.reason, "model": row.model, "by": row.actor_type,
        "alternatives": [a | {"subcategory": names.get(a["category_id"])} for a in others],
        "nearest_departments": (row.output or {}).get("nearest_departments") or [],
    }


def _packet(
    ticket: Ticket, category: Category | None, department: Department | None, incident: Incident | None,
    evidence: AuditLog | None,
) -> dict:
    t = ticket.as_dict()
    return {
        **{k: t[k] for k in (
            "ticket_id", "created_at", "status", "language", "priority_label", "priority_score", "sentiment", "urgency",
            "taluka", "locality", "route", "gate_rule_ids", "identity_protected", "repeat_of", "out_of_scope_suspected",
            "confidence_signals",
        )},
        "category": category and {"id": category.category_id, "name": category.category, "subcategory": category.subcategory},
        # Proposed by the category master; `assignee` stays empty until the ticket is actually assigned.
        "department": department and {"id": department.department_id, "name": department.department_name},
        "assignee": t["assignee"],
        "confidence": t["classification_confidence"],
        "gate_reason_text": " ".join(RULES.get(r, r) for r in ticket.gate_rule_ids)
        + (" An officer is handling it." if ticket.route == "human" and ticket.gate_rule_ids == ["R_AUTO_OK"] else ""),
        "summary": ticket.description_redacted,
        "evidence_summary": (evidence.output or {}).get("evidence") if evidence else None,
        "retrieved_case_ids": evidence.retrieved_case_ids if evidence else [],
        "incident": incident and {
            "id": display_id(incident.incident_id), "count": incident.ticket_count, "confirmed": incident.confirmed_by_officer,
            # Duplicates move together, except protected ones (docs/DECISIONS.md #194, #199).
            "shares_actions": bool(incident.ticket_count > 1 and not ticket.identity_protected
                                   and category is not None and not (category.sensitive or category.identity_hiding)),
            "title": incident.title,
        },
        "sla": {
            "days": t["sla_days"], "due_at": t["due_at"], "risk_score": t["sla_risk_score"],
            "risk_label": None if t["sla_risk_score"] is None else risk_label(t["sla_risk_score"]),
            "escalation_level": t["escalation_level"], "escalation_level_name": level_name(t["escalation_level"]),
            # The time the present level has, and whether the last level ran out too (docs/DECISIONS.md #180).
            "level_due_at": t["level_due_at"], "intervention_at": t["intervention_at"],
        },
        "input_mode": t["input_mode"],
        "trace_url": t["langfuse_trace_url"],
        # Live policy (docs/DECISIONS.md #179): the version this ticket was last checked against, and what is still asked.
        "policy_version": t["policy_version"],
        "details_needed": list(ticket.missing_fields or []),
    }


SENTIMENTS = ("calm", "frustrated", "angry", "distressed")  # least to most upset, as the intake schema lists them


def _tickets():
    return (
        select(Ticket, Category, Department, Incident)
        .outerjoin(Category, Category.category_id == Ticket.category_id)
        .outerjoin(Department, Department.department_id == Ticket.department_id)
        .outerjoin(Incident, Incident.incident_id == Ticket.incident_id)
    )


@router.get("/queue")
def queue(
    status: str | None = None, department_id: str | None = None, priority: str | None = None,
    route: Literal["auto", "human"] | None = None, sort: Literal["priority", "oldest", "newest", "distress"] = "priority",
    sentiment: Literal["calm", "frustrated", "angry", "distressed"] | None = None, db: Session = Depends(get_db),
) -> list[dict]:
    """Every open ticket in both lanes, so nothing is hidden from officers. Pass `status` to see finished ones."""
    stmt = _tickets()
    stmt = stmt.where(Ticket.status == status) if status else stmt.where(Ticket.status.not_in(("CLOSED", "REJECTED")))
    if department_id:
        stmt = stmt.where(Ticket.department_id == department_id)
    if priority:
        stmt = stmt.where(Ticket.priority_label == priority)
    if route:
        stmt = stmt.where(Ticket.route == route)
    if sentiment:
        stmt = stmt.where(Ticket.sentiment == sentiment)
    mood = case({name: i for i, name in enumerate(SENTIMENTS)}, value=Ticket.sentiment, else_=-1)
    rank = case({label: i for i, label in enumerate(LEVELS)}, value=Ticket.priority_label, else_=-1)
    order = {
        "priority": (rank.desc(), Ticket.priority_score.desc(), Ticket.created_at),
        "oldest": (Ticket.created_at,),
        "newest": (Ticket.created_at.desc(),),
        "distress": (mood.desc(), rank.desc(), Ticket.priority_score.desc(), Ticket.created_at),
    }[sort]
    rows = db.execute(stmt.order_by(*order, Ticket.ticket_id)).all()
    evidence = _evidence(db, [row[0].ticket_id for row in rows])
    return [_packet(*row, evidence.get(row[0].ticket_id)) for row in rows]


@router.get("/{ticket_id}")
def detail(ticket_id: str, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    row = db.execute(_tickets().where(Ticket.ticket_id == ticket_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "ticket not found")
    ticket: Ticket = row[0]
    evidence = _evidence(db, [ticket_id]).get(ticket_id)
    person = db.get(Citizen, ticket.citizen_id) if ticket.citizen_id else None
    # Contact details are shown only once the category is known not to require identity hiding.
    if ticket.identity_protected:
        citizen: dict | str = "protected (identity-hiding category)"
    elif ticket.category_id is None:
        citizen = "hidden (no category yet, so it may be sensitive)"
    else:
        citizen = {k: getattr(person, k, None) for k in ("display_name", "phone", "email")}
    history = db.scalars(select(StatusHistory).where(StatusHistory.ticket_id == ticket_id).order_by(StatusHistory.id))
    audit = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id).order_by(AuditLog.audit_id))
    sent = db.scalars(select(Notification).where(Notification.ticket_id == ticket_id).order_by(Notification.id))
    disputes = db.scalars(select(Dispute).where(Dispute.ticket_id == ticket_id).order_by(Dispute.id)).all()
    names = (person.display_name,) if person else ()
    raised = db.scalars(select(Escalation).where(Escalation.ticket_id == ticket_id).order_by(Escalation.id)).all()
    deliveries = db.scalars(select(WebhookDelivery).where(WebhookDelivery.ticket_id == ticket_id).order_by(WebhookDelivery.id))
    return {
        **_packet(*row, evidence),
        "retrieved_cases": _cases(db, evidence),
        "blocked_requests": injection.for_ticket(db, ticket_id),
        "classification": _classification(db, ticket_id),
        "priority_terms": terms(
            row[1].default_priority if row[1] else None, ticket.urgency, ticket.draft["affected_scope"],
            row[3].ticket_count if row[3] else 0,
        ),
        "citizen": citizen,
        "can_reveal_contact": role == "sensitive_reviewer" and isinstance(citizen, str) and person is not None,
        "original_text": None if ticket.identity_protected else ticket.raw_input,
        "transcript_corrected": None if ticket.identity_protected else ticket.transcript_corrected,
        # A citizen's photo and position can identify them, so for a protected ticket only the reviewer sees them.
        "photos": [p for p in attachments.listed(db, ticket_id) if p["kind"] == "officer_after" or _may_see_private(ticket, role)],
        "photo_check": photo_check.latest(db, ticket),
        "photo_check_possible": photo_check.why_not(db, ticket) is None,
        "location": {"lat": float(ticket.lat), "lon": float(ticket.lon),
                     "accuracy_m": float(ticket.location_accuracy_m) if ticket.location_accuracy_m is not None else None}
        if ticket.lat is not None and _may_see_private(ticket, role) else None,
        "location_shared": ticket.lat is not None,
        "escalation_ladder": _ladder(db, ticket, raised),
        "rules": [{"id": r, "meaning": RULES.get(r, r)} for r in ticket.gate_rule_ids],
        "policy": _policy(db, ticket, row[1]),
        "status_history": [h.as_dict() for h in history],
        "audit": [a.as_dict() for a in audit],
        "notifications": [n.as_dict() for n in sent],
        "webhooks": [
            # The callback URL holds the signature, so it stays out of the browser.
            w.as_dict() | {"payload": {k: v for k, v in w.payload.items() if k != "callback_url"}} for w in deliveries
        ],
        "escalations": [e.as_dict() for e in raised],
        "work_orders": [
            {"id": w.id, "number": f"WO-{w.id:06d}", "department_id": w.department_id, "status": w.status, "note": w.note,
             "created_at": w.created_at.isoformat(), "updated_at": w.updated_at.isoformat()}
            for w in (db.scalars(select(WorkOrder).where(WorkOrder.ticket_id == ticket_id).order_by(WorkOrder.id)).all()
                      # One work order for the whole incident (docs/DECISIONS.md #199): a later complaint shows the one it joined.
                      or [o for o in [shared_work_order(db, ticket, ticket.department_id, open_only=False)] if o])
        ],
        "citizen_erased": bool(ticket.citizen_id and (owner := db.get(Citizen, ticket.citizen_id)) and owner.erased_at),
        # The citizen's own words, with contact details masked.
        "disputes": [{"reason": mask_pii(d.reason_text, names), "ts": d.ts.isoformat()} for d in disputes],
        # What the citizen answered to each resolution: fixed or not, 1 to 5, and why (docs/DECISIONS.md #200).
        "feedback": [{"fixed": f.fixed, "rating": f.rating, "reason": mask_pii(f.reason_text, names) if f.reason_text else None, "ts": f.ts.isoformat(),
                      "review": f.review}
                     for f in db.scalars(select(ResolutionFeedback).where(ResolutionFeedback.ticket_id == ticket_id).order_by(ResolutionFeedback.id))],
        "needs_summary": ticket.description_redacted == NOT_REDACTED,
        "resolution_text": ticket.resolution_text,
        "progress": pipeline_progress(db, ticket, full=True),
        "can_close_unconfirmed": can_close_unconfirmed(ticket, dt.datetime.now(dt.UTC)),
        # Linked tasks of this grievance: owner, deadline, status, what each waits for, hand-offs (docs/DECISIONS.md #182).
        "tasks": task_list(db, ticket_id),
        "handoff_loop_limit": settings.HANDOFF_LOOP_LIMIT,
        "resolution_proof": proof_rule(db, ticket, db.get(Category, ticket.category_id) if ticket.category_id else None),
        # What the citizen has been asked and not yet answered, and whether the one reminder has gone out
        # (docs/DECISIONS.md #181). Silence changes nothing by itself.
        "awaiting_citizen": (
            {"about": "confirmation", "reminded": ticket.confirm_reminded_at is not None, "remind_after_hours": 24 * settings.CONFIRM_REMINDER_DAYS}
            if ticket.status == "RESOLVED_PENDING_CONFIRMATION" else
            {"about": "details", "reminded": ticket.questions_reminded_at is not None, "remind_after_hours": settings.QUESTION_REMINDER_HOURS}
            if ticket.missing_fields and ticket.status not in ("CLOSED", "REJECTED") else None
        ),
        "demo_mode": settings.DEMO_MODE,
    }


def _ladder(db: Session, ticket: Ticket, raised: list[Escalation]) -> list[dict]:
    """Every level with its owner, when the complaint reached it and the deadline it had there. Level 0 is the duty
    officer, whose deadline is the complaint's own. Deadlines of earlier levels come from the rows, so none is lost."""
    steps = [{"level": 0, "name": settings.ESCALATION_DUTY_NAME, "owner": owner_name(db, ticket, 0),
              "reached_at": ticket.created_at.isoformat(), "deadline": ticket.due_at and ticket.due_at.isoformat()}]
    for level in range(1, MAX_LEVEL + 1):
        row = next((e for e in raised if e.level == level and e.kind not in ("recurrence", "intervention", "no_reply", "handoff_loop", "evidence_review")), None)
        deadline = (row and row.next_deadline) or (ticket.level_due_at if level == ticket.escalation_level else None)
        steps.append({"level": level, "name": level_name(level), "owner": (row and row.owner) or owner_name(db, ticket, level),
                      "reached_at": row and row.ts.isoformat(), "deadline": deadline and deadline.isoformat()})
    return steps


def _policy(db: Session, ticket: Ticket, category: Category | None) -> dict | None:
    """What the active policy says about this ticket, and the citizen's answers to its extra questions."""
    if category is None:
        return None
    now = policy_active.for_ticket(db, category, ticket.taluka)
    return {
        "version": ticket.policy_version, "active_version": policy_active.active_version(db), "local_rule": now.local_rule,
        "evidence_mode": now.evidence_mode, "escalation_hours": list(now.escalation_hours),
        "questions": policy_active.questions(db, ticket, category),
        "answers": [a | {"value": mask_pii(a["value"]) if isinstance(a["value"], str) else a["value"]}
                    for a in policy_active.answered(db, ticket, category)],
    }


def _may_see_private(ticket: Ticket, role: str) -> bool:
    return not ticket.identity_protected or role == "sensitive_reviewer"


@router.post("/{ticket_id}/attachments", status_code=201)
async def add_photo(
    ticket_id: str, background: BackgroundTasks, file: UploadFile = File(...), lat: float | None = Form(default=None), lon: float | None = Form(default=None), accuracy_m: float | None = Form(default=None),
    live: bool = Form(default=False), role: str = Depends(require_officer), db: Session = Depends(get_db),
) -> dict:
    """A photo of the finished work, from the officer. Shown to the citizen beside their own. Only a GPS photo is
    accepted, as for the citizen (docs/DECISIONS.md #198)."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    content = await file.read(settings.UPLOAD_MAX_BYTES + 1)
    try:
        position = gps_photo.position_of(content, lat=lat, lon=lon, accuracy_m=accuracy_m, live=live,
                                           required=not attachments.known_protected(db, ticket), not_before=ticket.created_at)
        row = attachments.add(db, ticket, "officer_after", content, actor_type="HUMAN_OFFICER", actor_id=role, position=position)
    except gps_photo.Refused as exc:
        raise HTTPException(422, str(exc)) from exc
    except attachments.BadPhoto as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    if photo_check.why_not(db, ticket) is None:
        background.add_task(photo_check.check_quietly, ticket_id)
    return {"id": row.id, "kind": row.kind, "mime": row.mime, "bytes": row.bytes, "evidence": row.evidence, "review": row.review, "position_source": row.position_source}


@router.post("/{ticket_id}/location/map")
def location_on_map(ticket_id: str, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """The position the citizen shared for the complaint, for the map an officer opens with a button
    (docs/DECISIONS.md #198). Each opening is written to the audit log, without the position."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    if ticket.lat is None or ticket.lon is None:
        raise HTTPException(409, "no position was shared for this complaint")
    if not _may_see_private(ticket, role):
        raise HTTPException(403, "only a sensitive reviewer may see the position of a protected complaint")
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id=role, step="officer:location_map", action="opened_location_map", ticket_id=ticket_id,
        affected_record=f"tickets/{ticket_id}", output={"accuracy_known": ticket.location_accuracy_m is not None},
        reason="An officer opened the map of the position the citizen shared.",
    )
    db.commit()
    return {"lat": float(ticket.lat), "lon": float(ticket.lon),
            "accuracy_m": float(ticket.location_accuracy_m) if ticket.location_accuracy_m is not None else None,
            "place": ", ".join(p for p in (ticket.locality, ticket.taluka) if p) or None}


@router.post("/{ticket_id}/attachments/{attachment_id}/map")
def photo_on_map(ticket_id: str, attachment_id: int, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """Where a GPS photo was taken, next to the place the citizen reported, for the map an officer opens with a
    button (docs/DECISIONS.md #198). Each opening is written to the audit log, without the position."""
    ticket, photo = db.get(Ticket, ticket_id), db.get(Attachment, attachment_id)
    if ticket is None or photo is None or photo.ticket_id != ticket_id:
        raise HTTPException(404, "photo not found")
    if photo.lat is None or photo.lon is None:
        raise HTTPException(409, "this photo has no position")
    if attachments.protected(db, ticket) and role != "sensitive_reviewer":
        raise HTTPException(403, "only a sensitive reviewer may see where a photo of a protected complaint was taken")
    reported = {"lat": float(ticket.lat), "lon": float(ticket.lon)} if ticket.lat is not None and ticket.lon is not None else None
    away = round(evidence._metres(reported["lat"], reported["lon"], float(photo.lat), float(photo.lon))) if reported else None
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id=role, step="officer:photo_map", action="opened_photo_map", ticket_id=ticket_id,
        affected_record=f"tickets/{ticket_id}", output={"attachment_id": attachment_id, "kind": photo.kind, "position_source": photo.position_source},
        reason="An officer opened the map of where a photo was taken.",
    )
    db.commit()
    return {
        "photo": {"lat": float(photo.lat), "lon": float(photo.lon), "accuracy_m": float(photo.accuracy_m) if photo.accuracy_m is not None else None,
                  "source": photo.position_source, "taken_at": photo.taken_at.isoformat() if photo.taken_at else None},
        "reported": reported, "distance_m": away, "place": ", ".join(p for p in (ticket.locality, ticket.taluka) if p) or None,
    }


class EvidenceReviewIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    decision: Literal["accept", "reject"]
    note: str = Field(min_length=3, max_length=500)


@router.post("/{ticket_id}/attachments/{attachment_id}/review")
def review_evidence(ticket_id: str, attachment_id: int, body: EvidenceReviewIn, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """A person's decision on a repair photo the evidence check found doubtful (docs/DECISIONS.md #183). Accepting it
    lets the complaint be resolved; rejecting it keeps the photo away from the citizen. Either way the reason is kept."""
    ticket = db.scalar(select(Ticket).where(Ticket.ticket_id == ticket_id).with_for_update(key_share=True))
    photo = db.get(Attachment, attachment_id)
    if ticket is None or photo is None or photo.ticket_id != ticket_id or photo.kind != "officer_after":
        raise HTTPException(404, "photo not found")
    if photo.review != "pending":
        raise PolicyViolation("This photo is not waiting for a review.")
    evidence.decide(db, ticket, photo, body.decision == "accept", body.note, role)
    db.commit()
    return {"id": photo.id, "review": photo.review}


@router.post("/{ticket_id}/photo-check")
def check_photos(ticket_id: str, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """Asks the AI again for its opinion on the newest before and after photos. Advice only: the ticket is not changed."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    if reason := photo_check.why_not(db, ticket):
        raise HTTPException(409, {"off": "the photo check is switched off", "protected": "photos of this complaint are never sent to the AI",
                                  "needs_both_photos": "the complaint needs a photo from the citizen and one from the office"}[reason])
    result = photo_check.check(ticket_id, again=True)
    db.expire_all()
    return result | {"photo_check": photo_check.latest(db, ticket)}


@router.get("/{ticket_id}/attachments/{attachment_id}")
def photo(ticket_id: str, attachment_id: int, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> Response:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    allowed = {p["id"] for p in attachments.listed(db, ticket_id) if p["kind"] == "officer_after" or _may_see_private(ticket, role)}
    found = attachments.read(db, ticket_id, attachment_id) if attachment_id in allowed else None
    if found is None:
        raise HTTPException(404, "photo not found")
    return Response(found[0], media_type=found[1], headers={"Cache-Control": "private, max-age=3600"})


class DraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    instruction: str = Field(min_length=3, max_length=500)


@router.post("/{ticket_id}/draft-reply", dependencies=[Depends(require_officer)])
def draft(ticket_id: str, body: DraftIn, db: Session = Depends(get_db)) -> dict:
    """A resolution note for the officer to edit. It changes nothing: only `resolve` sends a text to the citizen."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    return draft_reply(db, ticket, body.instruction)


@router.post("/{ticket_id}/reveal-contact")
def reveal_contact(ticket_id: str, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """Contact details of a protected ticket (spec 8.8). Every use is logged, without the details themselves."""
    if role != "sensitive_reviewer":
        raise HTTPException(403, "only a sensitive reviewer may see protected contact details")
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id=role, step="officer:reveal_contact", action="revealed_contact",
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", reason="A sensitive reviewer opened the contact details.",
    )
    db.commit()  # logged before anything is shown
    person = db.get(Citizen, ticket.citizen_id) if ticket.citizen_id else None
    return {k: getattr(person, k, None) for k in ("display_name", "phone", "email")}


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal[
        "approve_assignment", "override_department", "resolve", "reject", "add_note", "set_priority", "escalate",
        "confirm_incident", "unlink_incident", "close_unconfirmed", "correct_transcript", "acknowledge_escalations",
        "close_after_feedback",
    ]
    transcript: str | None = Field(default=None, max_length=4000)
    department_id: str | None = None
    resolution_text: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None


def _need(value: str | None, message: str) -> str:
    if not value:
        raise HTTPException(422, message)
    return value


@router.post("/{ticket_id}/action")
def act(
    ticket_id: str, body: ActionIn, role: str = Depends(require_officer), db: Session = Depends(get_db)
) -> dict:
    """Everything is validated before the first change. The tools then use their own transactions, so this one is
    ended first with a rollback."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    actor = Actor("HUMAN_OFFICER", role)
    status, old_priority, old_department = ticket.status, ticket.priority_label, ticket.department_id
    no_summary = ticket.description_redacted == NOT_REDACTED
    old_transcript = ticket.transcript_corrected
    warning = None
    output: dict | None = None

    if body.action == "approve_assignment":
        department_id = _need(body.department_id or old_department, "choose a department first")
        if db.get(Department, department_id) is None:
            raise HTTPException(422, "unknown department")
        if no_summary:
            _need(body.note, "write a short summary for the department: the AI could not prepare one")
        if not can_change(status, "ASSIGNED"):
            raise PolicyViolation(f"{status} cannot change to ASSIGNED.")
        db.rollback()
        result = run_assignment(
            ticket_id, department_id, actor, "An officer approved the assignment.",
            summary=body.note if no_summary else None,
        )
        reason, output = "Approved the assignment.", {"department_id": department_id, "actions": result["actions"]}
        if not result["ok"]:
            reason = f"Approved the assignment, but the step {result['failed']} failed."
            warning = f"The step {result['failed']} failed. The ticket is back in review and you can try again."

    elif body.action == "override_department":
        department = db.get(Department, _need(body.department_id, "choose a department"))
        if department is None:
            raise HTTPException(422, "unknown department")
        if status not in ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED"):
            raise PolicyViolation(f"The department cannot be changed while the ticket is {status}.")
        reason = f"Changed the proposed department to {department.department_name}."
        output = {"from": old_department, "to": body.department_id}
        db.rollback()
        if status != "UNDER_REVIEW":
            update_status(ticket_id, "UNDER_REVIEW", actor, "An officer changed the department.")
        ticket = db.get(Ticket, ticket_id)
        ticket.department_id, ticket.assignee, ticket.route = body.department_id, None, "human"

    elif body.action == "resolve":
        text = _need(body.resolution_text, "describe the resolution")
        proof = proof_rule(db, ticket, db.get(Category, ticket.category_id) if ticket.category_id else None)
        db.rollback()
        propose_resolution(ticket_id, text, actor)  # refuses without the photo the policy asks for (docs/DECISIONS.md #189)
        reason = "Proposed a resolution to the citizen."
        # The proof on record with this resolution: who, from which status, and which photos (references, never the pictures).
        output = {"from": status, "to": "RESOLVED_PENDING_CONFIRMATION", "photo_required": proof["photo_required"],
                  "photos": proof["photos"], "note_characters": len(text)}

    elif body.action == "close_unconfirmed":
        note = _need(body.note, "write a note")
        if not can_close_unconfirmed(ticket, dt.datetime.now(dt.UTC)):
            raise PolicyViolation(
                "An officer may close an unconfirmed resolution only after the citizen was reminded and "
                f"{2 * settings.CONFIRM_REMINDER_DAYS} days have passed with no answer."
            )
        db.rollback()
        update_status(ticket_id, "CLOSED", actor, note)
        safely_notify(ticket_id, "TICKET_CLOSED_NO_REPLY", Actor("AI_SYSTEM", "notifier"))
        reason = "Closed: the citizen did not answer the proposed resolution or the reminder."

    elif body.action == "close_after_feedback":
        # The citizen said "not fixed" and an officer, having read why, closes with a note to them. Only a person
        # does this: the AI may suggest it and never does it (spec 8.2, docs/DECISIONS.md #200).
        note = _need(body.note, "write a note to the citizen")
        if ticket.dispute_count < 1 or status not in ("REOPENED", "UNDER_REVIEW"):
            raise PolicyViolation("Only a complaint that the citizen disputed, and that is back with an officer, can be closed with a note.")
        db.rollback()
        if status == "REOPENED":
            update_status(ticket_id, "UNDER_REVIEW", actor, "An officer took up the disputed complaint.")
        update_status(ticket_id, "CLOSED", actor, note)
        safely_notify(ticket_id, "TICKET_CLOSED_AFTER_REVIEW", Actor("AI_SYSTEM", "notifier"))
        reason, output = "Closed with a note to the citizen, after reading why they were not satisfied.", {"from": status, "note_characters": len(note)}

    elif body.action == "reject":
        note = _need(body.note, "give the citizen a reason")
        db.rollback()
        update_status(ticket_id, "REJECTED", actor, note)
        reason = "Rejected the complaint."

    elif body.action == "escalate":
        note = _need(body.note, "give a reason")
        db.rollback()
        result = raise_escalation(ticket_id, "officer", None, note, actor)
        reason, output = f"Escalated to level {result['level']}.", result

    elif body.action == "set_priority":
        new = _need(body.priority, "choose a priority")
        if status in ("CLOSED", "REJECTED"):
            raise PolicyViolation(f"The priority cannot be changed while the ticket is {status}.")
        ticket.priority_label = new
        reason, output = f"Changed the priority from {old_priority} to {new}.", {"from": old_priority, "to": new}

    elif body.action == "correct_transcript":
        text = _need(body.transcript, "write the corrected text")
        if ticket.input_mode != "voice":
            raise HTTPException(409, "only a spoken complaint has a transcript to correct")
        if ticket.identity_protected:
            raise PolicyViolation("The original words of a protected complaint are not shown here, so they cannot be corrected here.")
        # The recording's own transcript stays in raw_input. The category is not decided again (docs/DECISIONS.md #129).
        ticket.transcript_corrected = text
        reason, output = "Saved a corrected transcript. The original is kept.", {"characters": len(text), "replaced_earlier": old_transcript is not None}

    elif body.action in ("confirm_incident", "unlink_incident"):
        if ticket.incident_id is None:
            raise HTTPException(409, "the ticket is not part of an incident")
        incident = db.get(Incident, ticket.incident_id)
        output = {"incident": display_id(incident.incident_id)}
        if body.action == "confirm_incident":
            incident.confirmed_by_officer = True
            reason = "Confirmed that these tickets are about the same problem."
        else:
            unlink(db, ticket)
            reason = "Removed the ticket from the incident: it is a different problem."

    elif body.action == "acknowledge_escalations":
        # "I have seen this": the alerts stop asking for attention. The level, the deadline and the next rise are
        # untouched, so acknowledging can never hide a late ticket (docs/DECISIONS.md #171).
        unseen = db.scalars(select(Escalation).where(Escalation.ticket_id == ticket_id, Escalation.acknowledged.is_(False))).all()
        if not unseen:
            raise HTTPException(409, "there is no alert left to acknowledge")
        for alert in unseen:
            alert.acknowledged = True
        output = {"acknowledged": len(unseen), "kinds": sorted({a.kind for a in unseen}), "level": ticket.escalation_level}
        reason = (f"Acknowledged {len(unseen)} alert{'s' if len(unseen) != 1 else ''}: an officer has seen "
                  f"{'them' if len(unseen) != 1 else 'it'}. The escalation level and the deadline are unchanged.")

    else:
        reason = _need(body.note, "write a note")

    write_audit(
        db, actor_type=actor.type, actor_id=actor.id, step=f"officer:{body.action}", action=body.action,
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", output=output, reason=reason,
    )
    db.commit()
    db.expire_all()
    ticket = db.get(Ticket, ticket_id)
    also = _spread(db, ticket, body, actor) if body.action in SHARED_ACTIONS and warning is None else None
    return {"ticket_id": ticket_id, "status": db.get(Ticket, ticket_id).status, "warning": warning, "also_applied": also}


# What an officer does to one complaint of an incident is done to the others too (docs/DECISIONS.md #194, #199).
# Not shared: notes, and anything about one person's own words or answer. A rejection is shared since #199: the
# screen says how many complaints it reaches before the officer presses the button.
SHARED_ACTIONS = ("approve_assignment", "override_department", "resolve", "escalate", "set_priority", "reject", "close_unconfirmed")
OPEN_STATUSES = ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED")


def _share_one(db: Session, other: Ticket, first: Ticket, body: ActionIn, actor: Actor) -> str | None:
    """Does the action on one duplicate. Returns why it was left out, or None when it was done."""
    status, other_id = other.status, other.ticket_id
    if body.action == "approve_assignment":
        if not can_change(status, "ASSIGNED"):
            return f"it is {status}"
        if other.description_redacted == NOT_REDACTED:
            return "it has no summary yet: approve it by itself"
        db.rollback()
        result = run_assignment(other_id, first.department_id, actor, "An officer approved the assignment for the whole incident.")
        return None if result["ok"] else f"the step {result['failed']} failed"
    if body.action == "override_department":
        if status not in OPEN_STATUSES:
            return f"it is {status}"
        db.rollback()
        if status != "UNDER_REVIEW":
            update_status(other_id, "UNDER_REVIEW", actor, "An officer changed the department for the whole incident.")
        row = db.get(Ticket, other_id)
        row.department_id, row.assignee, row.route = body.department_id, None, "human"
        return None
    if body.action == "resolve":
        if status not in ("ASSIGNED", "IN_PROGRESS"):
            return {"RESOLVED_PENDING_CONFIRMATION": "already resolved, waiting for the citizen", "CLOSED": "already closed",
                    "REJECTED": "rejected"}.get(status, "still waiting for an officer's decision")
        db.rollback()
        propose_resolution(other_id, body.resolution_text, actor)
        return None
    if body.action == "escalate":
        if status not in ESCALATABLE:
            return f"it is {status}"
        db.rollback()
        return "it was already raised" if raise_escalation(other_id, "officer", None, body.note, actor).get("skipped") else None
    if body.action == "reject":
        if not can_change(status, "REJECTED"):
            return f"it is {status}"
        db.rollback()
        update_status(other_id, "REJECTED", actor, body.note)
        return None
    if body.action == "close_unconfirmed":
        # Each citizen's silence is their own: only a complaint whose own citizen was reminded and did not answer.
        if not can_close_unconfirmed(other, dt.datetime.now(dt.UTC)):
            return "its citizen has not been reminded long enough, or has answered"
        db.rollback()
        update_status(other_id, "CLOSED", actor, body.note)
        safely_notify(other_id, "TICKET_CLOSED_NO_REPLY", Actor("AI_SYSTEM", "notifier"))
        return None
    if status in ("CLOSED", "REJECTED"):  # set_priority
        return f"it is {status}"
    other.priority_label = body.priority
    return None


def _spread(db: Session, first: Ticket, body: ActionIn, actor: Actor) -> dict | None:
    name, rest = together.others(db, first)
    if not rest:
        return None
    applied, skipped = [], []
    for other_id in [t.ticket_id for t in rest]:
        db.rollback()
        other = db.get(Ticket, other_id)
        try:
            why = _share_one(db, other, first, body, actor)
        except PolicyViolation as exc:  # for example open tasks, or the last escalation level
            why = str(exc)
        if why:
            db.rollback()
            skipped.append({"ticket_id": other_id, "why": why})
            continue
        write_audit(
            db, actor_type=actor.type, actor_id=actor.id, step=f"officer:{body.action}", action=body.action, ticket_id=other_id,
            affected_record=f"tickets/{other_id}", output={"incident": name, "together_with": first.ticket_id},
            reason=f"Done together with {first.ticket_id}: both are part of incident {name}, one problem.",
        )
        db.commit()
        applied.append(other_id)
    return {"incident": name, "applied": applied, "skipped": skipped}

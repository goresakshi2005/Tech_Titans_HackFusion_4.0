"""Incident groups for officers (spec 11.5)."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, Incident, IncidentLink, Ticket
from app.db.session import get_db
from app.routers.review import require_officer
from app.services.incidents import display_id
from app.services.audit import write_audit
from app.services.officer_help import BRIEF_MIN_TICKETS, NotEnough, incident_brief, latest_briefs
from app.services.status import PolicyViolation
from app.tools.registry import Actor, propose_resolution

router = APIRouter(prefix="/api/incidents", tags=["incidents"], dependencies=[Depends(require_officer)])

# "Resolve all" touches only tickets a department is already working on. One still waiting for an officer has not
# been looked at by a person yet, and a shared answer must not be that first look (docs/DECISIONS.md #172).
WORK_GIVEN = ("ASSIGNED", "IN_PROGRESS")


def why_not_together(ticket: Ticket) -> str | None:
    """Why this ticket is left out of a shared resolution, or None if it takes part."""
    if ticket.identity_protected:
        return "protected: handled one by one"
    if ticket.status not in WORK_GIVEN:
        return {"RESOLVED_PENDING_CONFIRMATION": "already resolved, waiting for the citizen", "CLOSED": "already closed",
                "REJECTED": "rejected"}.get(ticket.status, "still waiting for an officer's decision")
    return None


@router.get("")
def list_incidents(status: Literal["OPEN", "RESOLVED"] | None = None, db: Session = Depends(get_db)) -> list[dict]:
    """Largest first. Every ticket is listed with its own status."""
    stmt = select(Incident, Category).join(Category, Category.category_id == Incident.category_id).where(Incident.ticket_count > 0)
    if status:
        stmt = stmt.where(Incident.status == status)
    stmt = stmt.order_by(Incident.ticket_count.desc(), Incident.last_seen_at.desc())
    members: dict = {}
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    for link, ticket in db.execute(
        select(IncidentLink, Ticket).join(Ticket, Ticket.ticket_id == IncidentLink.ticket_id).order_by(Ticket.created_at)
    ):
        members.setdefault(link.incident_id, []).append({
            "ticket_id": ticket.ticket_id, "status": ticket.status, "priority_label": ticket.priority_label,
            "similarity": float(link.similarity) if link.similarity is not None else None,
            "summary": ticket.description_redacted, "created_at": ticket.created_at.isoformat(),
            "resolves_together": why_not_together(ticket) is None,
            # For the one-row view of an incident: who has it and how it stands against its deadline.
            "department": departments.get(ticket.department_id), "due_at": ticket.due_at.isoformat() if ticket.due_at else None,
            "intervention": ticket.intervention_at is not None,
        })
    briefs = latest_briefs(db)
    return [
        {
            **incident.as_dict(), "display_id": display_id(incident.incident_id), "category": category.subcategory,
            "sensitive": category.sensitive, "tickets": members.get(incident.incident_id, []),
            "brief": briefs.get(str(incident.incident_id)),
            "can_brief": incident.ticket_count >= BRIEF_MIN_TICKETS and not (category.sensitive or category.identity_hiding),
        }
        for incident, category in db.execute(stmt)
    ]


@router.post("/{incident_id}/brief")
def brief(incident_id: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    """One AI call over the incident's redacted reports: a likely cause and a next step, as a suggestion. With the AI
    off, the same facts as a fixed text."""
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(404, "incident not found")
    try:
        return incident_brief(db, incident)
    except NotEnough as exc:
        raise HTTPException(409, str(exc)) from exc


class ResolveAllIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    resolution_text: str = Field(min_length=1, max_length=2000)


@router.post("/{incident_id}/resolve")
def resolve_all(incident_id: uuid.UUID, body: ResolveAllIn, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """One resolution for every ticket of the incident that a department is working on. Each goes through the same
    step as "Propose resolution" on a single ticket: it waits for its own citizen, who confirms or disputes. Nothing
    is closed here. Refused for a sensitive category."""
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(404, "incident not found")
    category = db.get(Category, incident.category_id)
    if category.sensitive or category.identity_hiding:
        raise HTTPException(409, "sensitive complaints are resolved one by one")
    members = db.scalars(
        select(Ticket).join(IncidentLink, IncidentLink.ticket_id == Ticket.ticket_id)
        .where(IncidentLink.incident_id == incident_id).order_by(Ticket.created_at, Ticket.ticket_id)
    ).all()
    skipped = [{"ticket_id": t.ticket_id, "why": why} for t in members if (why := why_not_together(t))]
    chosen = [t.ticket_id for t in members if why_not_together(t) is None]
    if not chosen:
        raise HTTPException(409, "no ticket of this incident is with a department right now")
    name = display_id(incident.incident_id)
    db.rollback()  # the tool uses its own transactions
    actor, resolved = Actor("HUMAN_OFFICER", role), []
    for ticket_id in chosen:
        try:
            propose_resolution(ticket_id, body.resolution_text, actor)
        except PolicyViolation as exc:  # it changed while this ran, for example the citizen's own ticket was closed
            skipped.append({"ticket_id": ticket_id, "why": str(exc)})
            continue
        resolved.append(ticket_id)
        write_audit(
            db, actor_type=actor.type, actor_id=actor.id, step="officer:resolve", action="resolve", ticket_id=ticket_id,
            affected_record=f"tickets/{ticket_id}", output={"incident": name, "resolved_together": len(chosen)},
            reason=f"Proposed a resolution to the citizen, together with the other tickets of incident {name}.",
        )
        db.commit()
    return {"incident": name, "resolved": resolved, "skipped": skipped}

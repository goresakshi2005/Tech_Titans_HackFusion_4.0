"""Duplicates move together (docs/DECISIONS.md #194, #199). Complaints of one incident share what an officer or the
department does to one of them. What a citizen answers stays their own.

Since #199 the grouping no longer waits for an officer to confirm it: the same problem is one piece of work from
the moment it is grouped, and an officer who sees a wrong match takes that complaint out of the group. One limit
stays: never a protected complaint or a sensitive category, which are handled one by one."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Incident, Ticket
from app.services.incidents import display_id


def others(db: Session, ticket: Ticket) -> tuple[str | None, list[Ticket]]:
    """The incident's name and the other complaints that share this one's actions, oldest first. Empty when the
    complaint stands alone or is protected."""
    if ticket.incident_id is None or ticket.identity_protected:
        return None, []
    incident = db.get(Incident, ticket.incident_id)
    if incident is None:
        return None, []
    category = db.get(Category, incident.category_id)
    if category is None or category.sensitive or category.identity_hiding:
        return None, []
    rows = db.scalars(
        select(Ticket).where(Ticket.incident_id == ticket.incident_id, Ticket.ticket_id != ticket.ticket_id, Ticket.identity_protected.is_(False))
        .order_by(Ticket.created_at, Ticket.ticket_id)
    ).all()
    return display_id(incident.incident_id), list(rows)

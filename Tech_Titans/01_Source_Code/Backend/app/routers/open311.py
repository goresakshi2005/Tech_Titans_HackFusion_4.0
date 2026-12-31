"""Read-only Open311 GeoReport v2 (docs/DECISIONS.md #139): the service list and service requests, in the field
names other civic software already reads. No login, so it shows less than an officer sees: no free text, no
contact fields, no position, and nothing at all for a complaint that is or might be sensitive."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, StatusHistory, Ticket
from app.db.session import get_db
from app.services.aggregates import is_protected

router = APIRouter(prefix="/open311/v2", tags=["open311"])

CLOSED = ("CLOSED", "REJECTED")
MAX_REQUESTS = 1000  # GeoReport v2: the first 1000 when no range is given
DEFAULT_DAYS = 90


def _listed(db: Session) -> dict[str, Category]:
    return {c.category_id: c for c in db.scalars(select(Category).order_by(Category.category_id)) if not is_protected(c)}


@router.get("/services.json")
def services(db: Session = Depends(get_db)) -> list[dict]:
    return [
        {"service_code": c.category_id, "service_name": c.subcategory, "description": c.subcategory, "metadata": False,
         "type": "realtime", "keywords": "", "group": c.category}
        for c in _listed(db).values()
    ]


def _request(ticket: Ticket, category: Category, department: Department | None, updated: dt.datetime | None) -> dict:
    assigned = department is not None and ticket.assignee is not None
    return {
        "service_request_id": ticket.ticket_id,
        "status": "closed" if ticket.status in CLOSED else "open",
        "status_notes": ticket.status,
        "service_name": category.subcategory,
        "service_code": category.category_id,
        "description": category.subcategory,  # the citizen's words are not published, redacted or not
        "agency_responsible": department.department_name if assigned else None,
        "service_notice": None,
        "requested_datetime": ticket.created_at.isoformat(),
        "updated_datetime": (updated or ticket.created_at).isoformat(),
        "expected_datetime": ticket.due_at.isoformat() if ticket.due_at and assigned else None,
        "address": ", ".join(p for p in (ticket.locality, ticket.taluka) if p) or None,
        "address_id": None, "zipcode": None, "lat": None, "long": None, "media_url": None,
    }


def _rows(db: Session, query, listed: dict[str, Category]) -> list[dict]:
    tickets = db.scalars(query).all()
    departments = {d.department_id: d for d in db.scalars(select(Department))}
    ids = [t.ticket_id for t in tickets]
    updated = dict(db.execute(select(StatusHistory.ticket_id, func.max(StatusHistory.ts)).where(StatusHistory.ticket_id.in_(ids)).group_by(StatusHistory.ticket_id)).all()) if ids else {}
    return [_request(t, listed[t.category_id], departments.get(t.department_id), updated.get(t.ticket_id)) for t in tickets]


def _public(listed: dict[str, Category]):
    """Only a complaint with a category known not to be sensitive. An unclassified one might still turn out to be."""
    return select(Ticket).where(Ticket.category_id.in_(list(listed)), Ticket.identity_protected.is_(False))


@router.get("/requests.json")
def requests(
    service_request_id: str | None = Query(default=None, description="One id or several, separated by commas"),
    service_code: str | None = None, status: str | None = Query(default=None, pattern="^(open|closed)$"),
    start_date: dt.datetime | None = None, end_date: dt.datetime | None = None, db: Session = Depends(get_db),
) -> list[dict]:
    listed = _listed(db)
    query = _public(listed)
    if service_request_id:
        query = query.where(Ticket.ticket_id.in_([i.strip() for i in service_request_id.split(",") if i.strip()]))
    else:
        if start_date is None and end_date is None:
            start_date = dt.datetime.now(dt.UTC) - dt.timedelta(days=DEFAULT_DAYS)
        if start_date:
            query = query.where(Ticket.created_at >= start_date)
        if end_date:
            query = query.where(Ticket.created_at <= end_date)
    if service_code:
        query = query.where(Ticket.category_id == service_code)
    if status:
        query = query.where(Ticket.status.in_(CLOSED) if status == "closed" else Ticket.status.not_in(CLOSED))
    return _rows(db, query.order_by(Ticket.created_at.desc()).limit(MAX_REQUESTS), listed)


@router.get("/requests/{service_request_id}.json")
def request(service_request_id: str, db: Session = Depends(get_db)) -> list[dict]:
    listed = _listed(db)
    rows = _rows(db, _public(listed).where(Ticket.ticket_id == service_request_id), listed)
    if not rows:
        raise HTTPException(404, "service request not found")  # the same answer for a hidden one and a missing one
    return rows

"""Work orders as the departments see them (docs/DECISIONS.md #140). Officers only."""
from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, Incident, Ticket, WorkOrder
from app.db.session import get_db
from app.routers.review import require_officer
from app.services.aggregates import is_protected
from app.services.incidents import display_id
from app.tools.registry import WORK_ORDER_STATUSES

router = APIRouter(prefix="/api/work-orders", tags=["work orders"], dependencies=[Depends(require_officer)])


def work_order_dict(order: WorkOrder) -> dict:
    return {"id": order.id, "number": f"WO-{order.id:06d}", "department_id": order.department_id, "status": order.status,
            "note": order.note, "created_at": order.created_at.isoformat(), "updated_at": order.updated_at.isoformat()}


@router.get("")
def list_work_orders(
    department_id: str | None = None, status: str | None = Query(default=None, pattern="^(ISSUED|ACCEPTED|IN_PROGRESS|DONE)$"),
    db: Session = Depends(get_db),
) -> dict:
    query = select(WorkOrder, Ticket, Category).join(Ticket, Ticket.ticket_id == WorkOrder.ticket_id).outerjoin(Category, Category.category_id == Ticket.category_id)
    rows = db.execute(query.order_by(WorkOrder.id.desc()).limit(500)).all()
    names = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    # One row for one problem (docs/DECISIONS.md #199). Orders issued for several complaints of one incident before
    # they shared a work order are shown as one: the one that has got furthest, and of those the oldest.
    incidents = {i.incident_id: i for i in db.scalars(select(Incident).where(Incident.ticket_count > 1))}

    def problem(order: WorkOrder, ticket: Ticket, category: Category | None):
        shared = ticket.incident_id in incidents and not ticket.identity_protected and not is_protected(category)
        return (ticket.incident_id, order.department_id) if shared and ticket.department_id == order.department_id else None

    best: dict = {}
    for row in rows:
        key = problem(*row)
        if key is not None:
            rank = (WORK_ORDER_STATUSES.index(row[0].status), -row[0].id)
            if key not in best or rank > best[key][0]:
                best[key] = (rank, row[0].id)
    rows = [row for row in rows if (key := problem(*row)) is None or best[key][1] == row[0].id]
    per_department: dict[str, Counter] = {}
    for order, _, _ in rows:
        per_department.setdefault(order.department_id, Counter())[order.status] += 1
    shown = [r for r in rows if (not department_id or r[0].department_id == department_id) and (not status or r[0].status == status)]
    return {
        "statuses": list(WORK_ORDER_STATUSES),
        "departments": sorted(
            ({"department_id": d, "department": names.get(d, d), "total": sum(c.values()), **{s: c.get(s, 0) for s in WORK_ORDER_STATUSES}}
             for d, c in per_department.items()), key=lambda d: -d["total"]),
        "work_orders": [
            work_order_dict(order) | {
                "ticket_id": ticket.ticket_id, "ticket_status": ticket.status, "department": names.get(order.department_id, order.department_id),
                # A department list is read by many people, so a protected complaint shows no type and no place.
                "subcategory": None if ticket.identity_protected or is_protected(category) else category and category.subcategory,
                "place": None if ticket.identity_protected or is_protected(category) else ", ".join(p for p in (ticket.locality, ticket.taluka) if p) or None,
                "priority": ticket.priority_label, "due_at": ticket.due_at.isoformat() if ticket.due_at else None,
                # No longer the open order for its ticket: the ticket moved to another department.
                "current": ticket.department_id == order.department_id,
                # The incident this order serves, and how many complaints it has: the officer's reference for the row.
                "incident": {"id": display_id(ticket.incident_id), "count": incidents[ticket.incident_id].ticket_count}
                if problem(order, ticket, category) is not None else None,
            }
            for order, ticket, category in shown
        ],
    }

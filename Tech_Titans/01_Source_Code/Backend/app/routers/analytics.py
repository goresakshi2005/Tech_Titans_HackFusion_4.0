"""Analytics, the hotspot heat grid and the overview for officers (docs/DECISIONS.md #115). Read-only counts.
Sensitive and identity-hiding categories appear in totals and by department, never by category or place."""
from __future__ import annotations

import datetime as dt
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, Escalation, History, Incident, ResolutionFeedback, Task, Ticket
from app.db.session import get_db
from app.routers.insights import open_insights
from app.routers.review import require_officer
from app.services.aggregates import PROTECTED, UNCLASSIFIED, is_open, is_protected, local_day, median_days, rates, share
from app.services.incidents import display_id
from app.services.officer_help import latest_briefing
from app.services.reminders import awaiting_confirmation
from app.services.sla_predictor import assess_open_tickets
from app.services.tasks import state as task_state

router = APIRouter(prefix="/api/analytics", tags=["analytics"], dependencies=[Depends(require_officer)])

WAITING_FOR_OFFICER = ("SUBMITTED", "UNDER_REVIEW", "REOPENED")


SATISFACTION_DAYS = 30  # the Dashboard's figure looks back this far


def satisfaction(db: Session, since: dt.datetime, department_id: str | None = None) -> dict:
    """How citizens rated resolutions (docs/DECISIONS.md #200). Counts and averages only: never a citizen's words,
    and no line per complaint. A department is the one the complaint is with now."""
    query = (select(ResolutionFeedback.rating, ResolutionFeedback.fixed, Ticket.department_id)
             .join(Ticket, Ticket.ticket_id == ResolutionFeedback.ticket_id).where(ResolutionFeedback.ts >= since))
    if department_id:
        query = query.where(Ticket.department_id == department_id)
    rows = db.execute(query).all()
    names = {d.department_id: d.department_name for d in db.scalars(select(Department))}

    def figures(part: list) -> dict:
        ratings = [r.rating for r in part]
        return {
            "rated": len(part), "average": round(sum(ratings) / len(ratings), 1) if ratings else None,
            "not_fixed": sum(not r.fixed for r in part), "not_fixed_share": share(sum(not r.fixed for r in part), len(part)),
            "low": sum(r.rating <= 2 for r in part),
        }

    by_department: dict = defaultdict(list)
    for r in rows:
        by_department[r.department_id].append(r)
    return {
        **figures(rows), "since": since.isoformat(),
        "by_rating": [{"rating": n, "count": sum(r.rating == n for r in rows)} for n in range(1, 6)],
        "by_department": sorted(({"department_id": key, "name": names.get(key, "No department yet"), **figures(part)}
                                 for key, part in by_department.items()), key=lambda d: (d["average"], d["name"])),
    }


@router.get("")
def summary(
    days: int = Query(30, ge=1, le=365), department_id: str | None = None, db: Session = Depends(get_db)
) -> dict:
    now = dt.datetime.now(dt.UTC)
    since = now - dt.timedelta(days=days)
    query = select(Ticket).where(Ticket.created_at >= since)
    if department_id:
        query = query.where(Ticket.department_id == department_id)
    tickets = db.scalars(query).all()
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}

    first = local_day(since)
    volume = {first + dt.timedelta(days=i): {"auto": 0, "human": 0} for i in range((local_day(now) - first).days + 1)}
    by_category: Counter = Counter()
    by_department: dict = defaultdict(lambda: {"received": 0, "open": 0, "overdue": 0, "ages": []})
    by_assignee: Counter = Counter()
    for t in tickets:
        volume[local_day(t.created_at)]["auto" if t.route == "auto" else "human"] += 1
        category = categories.get(t.category_id)
        by_category[None if category is None else PROTECTED if is_protected(category) else t.category_id] += 1
        d = by_department[t.department_id]
        d["received"] += 1
        if is_open(t):
            d["open"] += 1
            d["overdue"] += bool(t.due_at and t.due_at < now)
            d["ages"].append(now - t.created_at)
            if t.assignee:
                by_assignee[t.assignee] += 1

    def category_name(key: str | None) -> str:
        return UNCLASSIFIED if key is None else key if key == PROTECTED else categories[key].subcategory

    r = rates(tickets)
    return {
        "range": {"days": days, "since": since.isoformat(), "until": now.isoformat(), "department_id": department_id},
        "totals": {
            "received": len(tickets), "open": sum(is_open(t) for t in tickets),
            "closed": sum(t.status == "CLOSED" for t in tickets), "rejected": sum(t.status == "REJECTED" for t in tickets),
        },
        "rates": {
            "median_resolve_days": r["median_resolve_days"], "closed_n": r["closed_n"],
            "sla_compliance": share(r["sla_on_time"], r["sla_n"]), "sla_n": r["sla_n"],
            "ai_lane_share": share(r["auto_lane"], r["decided_n"]), "decided_n": r["decided_n"],
            "reopen_rate": share(r["reopened"], r["reached_fix_n"]), "reached_fix_n": r["reached_fix_n"],
        },
        "volume": [{"day": day.isoformat(), **counts} for day, counts in sorted(volume.items())],
        "by_category": [
            {"category_id": key if key in categories else None, "name": category_name(key), "count": n}
            for key, n in sorted(by_category.items(), key=lambda kv: (-kv[1], category_name(kv[0])))
        ],
        "by_department": sorted((
            {"department_id": key, "name": departments.get(key, "No department yet"), "received": d["received"], "open": d["open"],
             "overdue": d["overdue"], "breach_share": share(d["overdue"], d["open"]), "median_age_days": median_days(d["ages"])}
            for key, d in by_department.items()
        ), key=lambda d: (-d["received"], d["name"])),
        "by_assignee": [{"assignee": a, "open": n} for a, n in by_assignee.most_common()],
        "satisfaction": satisfaction(db, since, department_id),
    }


@router.get("/heatgrid")
def heat_grid(days: int | None = Query(None, ge=1, le=365), db: Session = Depends(get_db)) -> dict:
    """Open complaints by taluka and category, optionally only those filed in the last `days` days. The data has
    place names and no coordinates: the web app shows this as a grid and, shaded by taluka, on an outline map
    (docs/DECISIONS.md #152). Protected categories are counted in `left_out` only."""
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days) if days else None
    cells: dict = defaultdict(lambda: {"count": 0, "ticket_ids": [], "incidents": set()})
    left_out = {"protected": 0, "no_place_or_category": 0}
    known = {t.lower(): t for t in db.scalars(select(History.broad_location_taluka).distinct())}
    for t in db.scalars(select(Ticket).order_by(Ticket.created_at.desc())):
        if not is_open(t) or (since is not None and t.created_at < since):
            continue
        category = categories.get(t.category_id)
        if category is None or not t.taluka:
            left_out["no_place_or_category"] += 1
        elif is_protected(category):
            left_out["protected"] += 1
        else:
            taluka = known.setdefault(t.taluka.lower(), t.taluka)  # one row per taluka, however it was typed
            c = cells[(taluka, t.category_id)]
            c["count"] += 1
            if len(c["ticket_ids"]) < 10:
                c["ticket_ids"].append(t.ticket_id)
            if t.incident_id:
                c["incidents"].add(display_id(t.incident_id))
    totals: Counter = Counter()
    for (_, category_id), c in cells.items():
        totals[category_id] += c["count"]
    return {
        "talukas": sorted(known.values()),
        "categories": [{"category_id": k, "name": categories[k].subcategory, "open": n,
                        "department_id": categories[k].responsible_department_id,
                        "department": departments.get(categories[k].responsible_department_id)} for k, n in totals.most_common()],
        "cells": [{"taluka": taluka, "category_id": category_id, "count": c["count"], "ticket_ids": c["ticket_ids"],
                   "incidents": sorted(c["incidents"])} for (taluka, category_id), c in sorted(cells.items())],
        "max": max((c["count"] for c in cells.values()), default=0),
        "left_out": left_out,
    }


@router.get("/overview")
def overview(db: Session = Depends(get_db)) -> dict:
    """The officer's first page: where things stand now."""
    now = dt.datetime.now(dt.UTC)
    names = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    assessed = assess_open_tickets(db, now)
    today = local_day(now)
    tickets = db.scalars(select(Ticket)).all()
    # Complaints of one incident are one problem (docs/DECISIONS.md #199): the officer's numbers count problems, and
    # a list shows an incident once, by its worst complaint.
    incidents = {i.incident_id: i for i in db.scalars(select(Incident).where(Incident.ticket_count > 1))}

    def problems(rows) -> int:
        return len({t.incident_id if t.incident_id in incidents else t.ticket_id for t in rows})

    at_risk, seen = [], set()
    for t, r in sorted(assessed, key=lambda pair: (-pair[1].overdue, -pair[1].score)):
        key = t.incident_id if t.incident_id in incidents else t.ticket_id
        if key in seen:
            continue
        seen.add(key)
        at_risk.append((t, r))
        if len(at_risk) == 5:
            break
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    day_ago = now - dt.timedelta(days=1)

    def kind(t: Ticket) -> str | None:
        """The kind of problem, for a list row. A protected category is not named in a list."""
        c = categories.get(t.category_id)
        return None if c is None or is_protected(c) else c.subcategory

    week = {today - dt.timedelta(days=i): {"filed": 0, "resolved": 0} for i in range(6, -1, -1)}
    for t in tickets:
        if (day := local_day(t.created_at)) in week:
            week[day]["filed"] += 1
        if t.resolved_at and (day := local_day(t.resolved_at)) in week:
            week[day]["resolved"] += 1
    return {
        "briefing": latest_briefing(db),
        # What joined each count in the last 24 hours. Earlier counts are not stored, so this is what is new, not a
        # difference between two days (docs/DECISIONS.md #202).
        "since_yesterday": {
            "waiting_for_officer": problems(t for t in tickets if t.route == "human" and t.status in WAITING_FOR_OFFICER and t.created_at >= day_ago),
            "overdue": problems(t for t, r in assessed if r.overdue and t.due_at and day_ago <= t.due_at <= now),
        },
        "week": [{"day": day.isoformat(), **counts} for day, counts in week.items()],
        "problems": {
            "open": problems(t for t in tickets if is_open(t)),
            "waiting_for_officer": problems(t for t in tickets if t.route == "human" and t.status in WAITING_FOR_OFFICER),
            "high_risk": problems(t for t, r in assessed if r.label == "HIGH"),
            "overdue": problems(t for t, r in assessed if r.overdue),
        },
        "satisfaction": {k: v for k, v in satisfaction(db, now - dt.timedelta(days=SATISFACTION_DAYS)).items()
                         if k in ("rated", "average", "not_fixed", "not_fixed_share")} | {"days": SATISFACTION_DAYS},
        "tiles": {
            "new_today": sum(local_day(t.created_at) == today for t in tickets),
            "auto_routed_today": sum(local_day(t.created_at) == today and t.route == "auto" for t in tickets),
            "open": sum(is_open(t) for t in tickets),
            "waiting_for_officer": sum(t.route == "human" and t.status in WAITING_FOR_OFFICER for t in tickets),
            "high_risk": sum(r.label == "HIGH" for _, r in assessed),
            "overdue": sum(r.overdue for _, r in assessed),
            "awaiting_confirmation": len(awaiting_confirmation(db, now)),
            "resolved_today": week[today]["resolved"],
        },
        "at_risk": [
            {"ticket_id": t.ticket_id, "department": names.get(t.department_id), "status": t.status, "risk_score": r.score,
             "risk_label": r.label, "sla_used": r.elapsed, "overdue": r.overdue, "escalation_level": t.escalation_level,
             "category": kind(t), "place": ", ".join(x for x in (t.locality, t.taluka) if x) or None,
             "due_at": t.due_at and t.due_at.isoformat(),
             "incident": {"id": display_id(t.incident_id), "count": incidents[t.incident_id].ticket_count} if t.incident_id in incidents else None}
            for t, r in at_risk
        ],
        "insights": open_insights(db, limit=10),
        # Urgent complaints whose citizen has not answered a reminder, until an officer has seen the alert
        # (docs/DECISIONS.md #181). The reason says what was not answered; it names nobody.
        "silent": [
            {"ticket_id": e.ticket_id, "status": t.status, "priority": t.priority_label, "reason": e.reason, "since": e.ts.isoformat()}
            for e, t in db.execute(
                select(Escalation, Ticket).join(Ticket, Ticket.ticket_id == Escalation.ticket_id)
                .where(Escalation.kind == "no_reply", Escalation.acknowledged.is_(False), Ticket.status.not_in(("CLOSED", "REJECTED")))
                .order_by(Escalation.ts)
            )
        ],
    }


@router.get("/departments")
def departments(db: Session = Depends(get_db)) -> dict:
    """One row per department of the master: its complaints and its linked tasks, as counts (docs/DECISIONS.md #187).
    A complaint is counted under the department it is with or proposed for; a task under the department that owns it.
    Counts only, so protected complaints are included and nothing about them is shown."""
    now = dt.datetime.now(dt.UTC)
    today = local_day(now)
    rows = {d.department_id: {
        "department_id": d.department_id, "department": d.department_name, "open": 0, "new_today": 0, "waiting_for_officer": 0,
        "assigned": 0, "in_progress": 0, "awaiting_confirmation": 0, "overdue": 0, "escalated": 0, "completed": 0,
        "tasks": {"ready": 0, "in_progress": 0, "waiting": 0, "overdue": 0, "done": 0},
    } for d in db.scalars(select(Department).order_by(Department.department_name))}
    tickets = db.scalars(select(Ticket).where(Ticket.department_id.is_not(None))).all()
    overdue = {t.ticket_id for t, r in assess_open_tickets(db, now) if r.overdue}
    open_ids = set()
    for t in tickets:
        row = rows.get(t.department_id)
        if row is None:
            continue
        row["new_today"] += local_day(t.created_at) == today
        row["completed"] += t.status == "CLOSED"
        if not is_open(t):
            continue
        open_ids.add(t.ticket_id)
        row["open"] += 1
        row["waiting_for_officer"] += t.route == "human" and t.status in WAITING_FOR_OFFICER
        row["assigned"] += t.status == "ASSIGNED"
        row["in_progress"] += t.status == "IN_PROGRESS"
        row["awaiting_confirmation"] += t.status == "RESOLVED_PENDING_CONFIRMATION"
        row["overdue"] += t.ticket_id in overdue
        row["escalated"] += t.escalation_level > 0 or t.intervention_at is not None
    tasks = db.scalars(select(Task)).all()
    by_id = {t.id: t for t in tasks}
    for task in tasks:
        row = rows.get(task.department_id)
        if row is None or (task.status != "DONE" and task.ticket_id not in open_ids):
            continue
        current = task_state(task, by_id)
        row["tasks"][current.lower()] += 1
        row["tasks"]["overdue"] += current != "DONE" and task.due_at is not None and task.due_at < now
    listed = sorted(rows.values(), key=lambda r: (-r["overdue"], -r["open"], r["department"]))
    keys = ("open", "new_today", "waiting_for_officer", "assigned", "in_progress", "awaiting_confirmation", "overdue", "escalated", "completed")
    return {"departments": listed, "total": {k: sum(r[k] for r in listed) for k in keys}, "as_of": now.isoformat()}

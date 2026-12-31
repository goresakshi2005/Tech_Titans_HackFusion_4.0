"""Linked tasks under a grievance and their hand-offs (docs/DECISIONS.md #182). Officers only."""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Department, Ticket
from app.db.session import SessionLocal, get_db
from app.routers.review import require_officer
from app.services import tasks
from app.tools.registry import Actor, ToolError, _deliver

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/tasks", tags=["tasks"])


class TaskIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    ticket_id: str
    title: str = Field(min_length=3, max_length=200)
    department_id: str
    days: int = Field(ge=1, le=365)
    depends_on: list[int] = Field(default_factory=list, max_length=tasks.MAX_TASKS)
    required: bool = True


class ActionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    note: str | None = Field(default=None, max_length=1000)
    department_id: str | None = None


def _send(ticket_id: str, notices: list[dict], officer: str) -> None:
    """After the change is saved. A notice that cannot be delivered never undoes the change; the attempt is kept in
    webhook_deliveries either way."""
    for notice in notices:
        try:
            with SessionLocal() as other:
                department = other.get(Department, notice["department_id"])
                other.expunge(department)
            _deliver(ticket_id, "task", department, notice["payload"], Actor("HUMAN_OFFICER", officer))
        except ToolError as exc:
            log.warning("task notice for %s not delivered: %s", ticket_id, exc)


def _result(db: Session, ticket_id: str) -> dict:
    listed = tasks.for_ticket(db, ticket_id)
    return {"ticket_id": ticket_id, "tasks": listed, "open_required": [t["number"] for t in listed if t["required"] and t["status"] != "DONE"]}


@router.get("")
def list_tasks(ticket_id: str, _: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    if db.get(Ticket, ticket_id) is None:
        raise HTTPException(404, "ticket not found")
    return _result(db, ticket_id)


@router.post("", status_code=201)
def create_task(body: TaskIn, officer: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    ticket = db.scalar(select(Ticket).where(Ticket.ticket_id == body.ticket_id).with_for_update(key_share=True))
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    try:
        _, notices = tasks.create(
            db, ticket, title=body.title, department_id=body.department_id, days=body.days, depends_on=body.depends_on,
            required=body.required, officer=officer,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    _send(body.ticket_id, notices, officer)
    return _result(db, body.ticket_id)


@router.post("/{task_id}/{action}")
def act_on_task(
    task_id: int, action: Literal["start", "progress", "complete", "transfer", "decide"], body: ActionIn,
    officer: str = Depends(require_officer), db: Session = Depends(get_db),
) -> dict:
    """`start`, `progress` (needs a note) and `complete` are the owning department's report. `transfer` hands the task
    to `department_id` with a reason in `note`. `decide` is the senior officer's choice after a stopped loop."""
    if action in ("progress", "transfer", "decide") and not body.note:
        raise HTTPException(422, "a note is required")
    if action in ("transfer", "decide") and not body.department_id:
        raise HTTPException(422, "department_id is required")
    try:
        if action == "start":
            task, notices = tasks.start(db, task_id)
        elif action == "progress":
            task, notices = tasks.progress(db, task_id, body.note)
        elif action == "complete":
            task, notices = tasks.complete(db, task_id, body.note)
        elif action == "transfer":
            task, notices = tasks.transfer(db, task_id, body.department_id, body.note)
        else:
            task, notices = tasks.decide(db, task_id, body.department_id, body.note, officer)
    except LookupError as exc:
        raise HTTPException(404, "task not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    ticket_id = task.ticket_id
    db.commit()
    _send(ticket_id, notices, officer)
    return _result(db, ticket_id)

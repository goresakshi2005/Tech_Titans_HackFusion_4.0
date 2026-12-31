"""Extension 3: linked tasks under one grievance, and hand-off loops (docs/DECISIONS.md #182).

One complaint can need several departments. Each piece of work is a task with an owner, a time allowed and a
status; a task may wait for others of the same grievance. A hand-off moves a task to another department. When a
task would come back to a department that already had it, with no progress in between, the hand-offs stop and
the coordination cell's senior officer becomes responsible. The grievance cannot be resolved or closed while a
required task is open: app/services/status.py enforces that for every actor."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, Department, Escalation, Task, TaskTransfer, Ticket
from app.services.aggregates import is_protected
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.status import PolicyViolation

MAX_TASKS = 20
NO_NEW_TASKS = ("RESOLVED_PENDING_CONFIRMATION", "CLOSED", "REJECTED")
COORDINATION_DEPARTMENT = "D020"  # spec 8.4 and 8.7; the same cell app/tools/registry.py names


def number(task_id: int) -> str:
    return f"T-{task_id:06d}"


def blockers(task: Task, by_id: dict[int, Task]) -> list[Task]:
    """The tasks this one still waits for."""
    return [by_id[i] for i in task.depends_on if i in by_id and by_id[i].status != "DONE"]


def state(task: Task, by_id: dict[int, Task]) -> str:
    """WAITING | READY | IN_PROGRESS | DONE. Waiting is never stored, so it cannot go stale."""
    if task.status != "OPEN":
        return task.status
    return "WAITING" if blockers(task, by_id) else "READY"


def of_ticket(db: Session, ticket_id: str) -> list[Task]:
    return list(db.scalars(select(Task).where(Task.ticket_id == ticket_id).order_by(Task.id)))


def open_required(db: Session, ticket_id: str) -> list[Task]:
    return [t for t in of_ticket(db, ticket_id) if t.required and t.status != "DONE"]


def senior_owner(db: Session) -> str:
    """Who takes a task whose hand-offs were stopped: a role in the coordination cell, never a person."""
    cell = db.get(Department, COORDINATION_DEPARTMENT)
    return f"{cell.department_name if cell else COORDINATION_DEPARTMENT} - {settings.ESCALATION_LEVEL_NAMES[-1]}"


def for_ticket(db: Session, ticket_id: str, now: dt.datetime | None = None) -> list[dict]:
    """The tasks as an officer sees them, with what each waits for and its hand-off history."""
    now = now or dt.datetime.now(dt.UTC)
    tasks = of_ticket(db, ticket_id)
    if not tasks:
        return []
    by_id = {t.id: t for t in tasks}
    names = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    moves: dict[int, list[TaskTransfer]] = {}
    for m in db.scalars(select(TaskTransfer).where(TaskTransfer.task_id.in_(by_id)).order_by(TaskTransfer.id)):
        moves.setdefault(m.task_id, []).append(m)
    iso = lambda v: v.isoformat() if v else None  # noqa: E731
    out = []
    for t in tasks:
        current = state(t, by_id)
        out.append({
            "id": t.id, "number": number(t.id), "title": t.title, "required": t.required, "status": current,
            "department": {"id": t.department_id, "name": names.get(t.department_id, t.department_id)},
            "owner": senior_owner(db) if t.stopped_at else names.get(t.department_id, t.department_id),
            "depends_on": [{"id": i, "number": number(i), "title": by_id[i].title, "done": by_id[i].status == "DONE"} for i in t.depends_on if i in by_id],
            "waiting_for": [number(b.id) for b in blockers(t, by_id)],
            "days": t.days, "ready_at": iso(t.ready_at), "due_at": iso(t.due_at),
            "overdue": bool(t.due_at and t.status != "DONE" and t.due_at < now),
            "note": t.note, "stopped_at": iso(t.stopped_at), "completed_at": iso(t.completed_at), "created_at": iso(t.created_at),
            "transfers": [
                {"from": names.get(m.from_department_id, m.from_department_id), "to": names.get(m.to_department_id, m.to_department_id),
                 "reason": m.reason, "outcome": m.outcome, "ts": iso(m.ts)}
                for m in moves.get(t.id, [])
            ],
            "can": {
                "start": current == "READY", "progress": current in ("READY", "IN_PROGRESS"), "complete": current in ("READY", "IN_PROGRESS"),
                "transfer": current in ("WAITING", "READY", "IN_PROGRESS") and t.stopped_at is None,
                "decide": current != "DONE" and t.stopped_at is not None,
            },
        })
    return out


def _audit(db: Session, ticket_id: str, actor_id: str, action: str, reason: str, output: dict) -> None:
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id=actor_id, step="tasks", action=action, ticket_id=ticket_id,
        affected_record=f"tasks/{output['task']}", output=output, reason=reason,
    )


def _notice(db: Session, ticket: Ticket, task: Task, event: str, **more: object) -> dict | None:
    """What the owning department is sent. Nothing about the citizen or the complaint's words is in it, and a
    protected complaint sends nothing at all."""
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    department = db.get(Department, task.department_id)
    if ticket.identity_protected or is_protected(category) or department is None:
        return None
    return {
        "department_id": department.department_id,
        "payload": {
            "event": event, "mock_webhook_id": department.mock_webhook_id, "department_id": department.department_id,
            "department_name": department.department_name, "ticket_id": ticket.ticket_id, "task": number(task.id), "title": task.title,
            "days": task.days, "due_at": task.due_at.isoformat() if task.due_at else None, **more,
            "note": "Synthetic demo task notice. No real department is contacted.",
        },
    }


def _progressed(db: Session, task: Task, now: dt.datetime) -> None:
    """Real work was done. The mark is the newest hand-off so far: hand-offs up to it no longer count towards a
    loop. An id is compared, not a time, because the database's clock and the server's need not agree."""
    task.progress_at = task.updated_at = now
    task.progress_mark = db.scalar(select(func.max(TaskTransfer.id)).where(TaskTransfer.task_id == task.id)) or 0


def _make_ready(task: Task, now: dt.datetime) -> None:
    task.ready_at = now
    task.due_at = now + dt.timedelta(days=task.days)


def create(
    db: Session, ticket: Ticket, *, title: str, department_id: str, days: int, depends_on: list[int], required: bool, officer: str,
) -> tuple[Task, list[dict]]:
    if ticket.status in NO_NEW_TASKS:
        raise PolicyViolation(f"Tasks cannot be added while the complaint is {ticket.status}.")
    existing = of_ticket(db, ticket.ticket_id)
    if len(existing) >= MAX_TASKS:
        raise PolicyViolation(f"A complaint can have at most {MAX_TASKS} tasks.")
    if db.get(Department, department_id) is None:
        raise ValueError("unknown department")
    by_id = {t.id: t for t in existing}
    wanted = list(dict.fromkeys(depends_on))
    if any(i not in by_id for i in wanted):
        raise ValueError("a task can only wait for other tasks of the same complaint")
    now = dt.datetime.now(dt.UTC)
    task = Task(ticket_id=ticket.ticket_id, title=mask_pii(title), department_id=department_id, days=days, depends_on=wanted, required=required)
    if not blockers(task, by_id):
        _make_ready(task, now)
    db.add(task)
    db.flush()
    waits = [number(i) for i in wanted if by_id[i].status != "DONE"]
    _audit(
        db, ticket.ticket_id, officer, "task_created",
        f"Task {number(task.id)} created for {department_id}: {task.title}. " + (f"It waits for {', '.join(waits)}." if waits else "It can start now."),
        {"task": number(task.id), "department_id": department_id, "days": days, "waits_for": waits, "required": required},
    )
    notice = _notice(db, ticket, task, "task.created", can_start=not waits, waits_for=waits)
    return task, [notice] if notice else []


def _task(db: Session, task_id: int) -> tuple[Task, Ticket, dict[int, Task]]:
    task = db.get(Task, task_id)
    if task is None:
        raise LookupError(task_id)
    # The ticket's row lock puts every change to its tasks in a line.
    ticket = db.scalar(select(Ticket).where(Ticket.ticket_id == task.ticket_id).with_for_update(key_share=True))
    db.refresh(task)
    return task, ticket, {t.id: t for t in of_ticket(db, task.ticket_id)}


def _refuse_if_waiting(task: Task, by_id: dict[int, Task]) -> None:
    if task.status == "DONE":
        raise PolicyViolation(f"Task {number(task.id)} is already done.")
    if waiting := blockers(task, by_id):
        raise PolicyViolation(f"Task {number(task.id)} must wait for {', '.join(number(b.id) for b in waiting)}.")


def start(db: Session, task_id: int) -> tuple[Task, list[dict]]:
    task, ticket, by_id = _task(db, task_id)
    _refuse_if_waiting(task, by_id)
    now = dt.datetime.now(dt.UTC)
    if task.status == "OPEN":
        task.status = "IN_PROGRESS"
        _progressed(db, task, now)
        _audit(db, ticket.ticket_id, f"department:{task.department_id}", "task_started", f"Task {number(task.id)} was started.", {"task": number(task.id)})
    return task, []


def progress(db: Session, task_id: int, note: str) -> tuple[Task, list[dict]]:
    """Real progress on the work. It is what separates an honest hand-off from sending a task back unchanged."""
    task, ticket, by_id = _task(db, task_id)
    _refuse_if_waiting(task, by_id)
    now = dt.datetime.now(dt.UTC)
    task.note = mask_pii(note)
    _progressed(db, task, now)
    _audit(db, ticket.ticket_id, f"department:{task.department_id}", "task_progress", f"Progress on task {number(task.id)}: {task.note}", {"task": number(task.id)})
    return task, []


def complete(db: Session, task_id: int, note: str | None) -> tuple[Task, list[dict]]:
    task, ticket, by_id = _task(db, task_id)
    _refuse_if_waiting(task, by_id)
    now = dt.datetime.now(dt.UTC)
    task.status, task.completed_at = "DONE", now
    _progressed(db, task, now)
    if note:
        task.note = mask_pii(note)
    notices = []
    freed = []
    for other in by_id.values():
        if other.status == "OPEN" and task.id in other.depends_on and not blockers(other, by_id):
            _make_ready(other, now)
            freed.append(number(other.id))
            if notice := _notice(db, ticket, other, "task.can_start", can_start=True, waits_for=[]):
                notices.append(notice)
    left = [number(t.id) for t in by_id.values() if t.required and t.status != "DONE"]
    reason = f"Task {number(task.id)} is done." + (f" Now free to start: {', '.join(freed)}." if freed else "")
    reason += f" Still open: {', '.join(left)}." if left else " Every required task is done, so the complaint may now be resolved."
    _audit(db, ticket.ticket_id, f"department:{task.department_id}", "task_completed", reason, {"task": number(task.id), "freed": freed, "open_required": left})
    return task, notices


def _held_without_progress(db: Session, task: Task) -> tuple[list[str], int]:
    """Departments that already had this task since its last progress or its last senior decision, oldest first, and
    how many of those moves were a return to a department that already had it."""
    held: list[str] = []
    returns = 0
    for move in db.scalars(select(TaskTransfer).where(TaskTransfer.task_id == task.id).order_by(TaskTransfer.id)):
        if move.outcome == "decided" or move.id <= task.progress_mark:
            held, returns = [], 0
        elif move.outcome == "moved":
            returns += move.to_department_id in held
            held.append(move.from_department_id)
    return held, returns


def transfer(db: Session, task_id: int, to_department_id: str, reason: str) -> tuple[Task, list[dict]]:
    """Hands the task to another department. Coming back to a department that already had it, with no progress in
    between, is a return. At the `HANDOFF_LOOP_LIMIT`-th return it is a loop: the move is not made, the hand-offs
    stop and the coordination cell takes the task."""
    task, ticket, _ = _task(db, task_id)
    if task.status == "DONE":
        raise PolicyViolation(f"Task {number(task.id)} is already done.")
    if task.stopped_at:
        raise PolicyViolation(f"The hand-offs of task {number(task.id)} were stopped. Only the senior officer's decision can move it now.")
    target = db.get(Department, to_department_id)
    if target is None:
        raise ValueError("unknown department")
    if to_department_id == task.department_id:
        raise ValueError("the task is already with that department")
    now = dt.datetime.now(dt.UTC)
    sender = task.department_id
    held, returns = _held_without_progress(db, task)
    reason = mask_pii(reason)
    if to_department_id not in held or returns + 1 < settings.HANDOFF_LOOP_LIMIT:
        db.add(TaskTransfer(task_id=task.id, from_department_id=sender, to_department_id=to_department_id, reason=reason, outcome="moved"))
        task.department_id, task.updated_at = to_department_id, now
        _audit(
            db, ticket.ticket_id, f"department:{sender}", "task_handed_off",
            f"Task {number(task.id)} handed from {sender} to {to_department_id}: {reason}", {"task": number(task.id), "from": sender, "to": to_department_id},
        )
        notice = _notice(db, ticket, task, "task.handed_off", handed_from=sender, reason=reason)
        return task, [notice] if notice else []

    move = TaskTransfer(task_id=task.id, from_department_id=sender, to_department_id=to_department_id, reason=reason, outcome="stopped")
    db.add(move)
    db.flush()
    path = " → ".join([*held, sender, to_department_id])
    owner = senior_owner(db)
    if db.get(Department, COORDINATION_DEPARTMENT) is not None:
        task.department_id = COORDINATION_DEPARTMENT
    task.stopped_at, task.updated_at = now, now
    why = f"Task {number(task.id)} ({task.title}) went {path} with no progress. The hand-offs are stopped; {owner} is now responsible."
    db.add(Escalation(
        ticket_id=ticket.ticket_id, kind="handoff_loop", reason=why, level=ticket.escalation_level, owner=owner,
        trigger_key=f"handoff:{task.id}:{move.id}",
    ))
    _audit(
        db, ticket.ticket_id, f"department:{sender}", "task_handoff_stopped", why,
        {"task": number(task.id), "path": [*held, sender, to_department_id], "owner": owner, "department_id": task.department_id,
         "returns_allowed": settings.HANDOFF_LOOP_LIMIT - 1},
    )
    notice = _notice(db, ticket, task, "task.handoff_stopped", owner=owner, path=[*held, sender, to_department_id], reason=why)
    return task, [notice] if notice else []


def decide(db: Session, task_id: int, department_id: str, reason: str, officer: str) -> tuple[Task, list[dict]]:
    """The senior officer's decision after a stopped loop: this department does the task."""
    task, ticket, _ = _task(db, task_id)
    if task.status == "DONE" or task.stopped_at is None:
        raise PolicyViolation(f"Task {number(task.id)} has no stopped hand-off to decide.")
    if db.get(Department, department_id) is None:
        raise ValueError("unknown department")
    now = dt.datetime.now(dt.UTC)
    reason = mask_pii(reason)
    db.add(TaskTransfer(task_id=task.id, from_department_id=task.department_id, to_department_id=department_id, reason=reason, outcome="decided"))
    task.department_id, task.stopped_at, task.updated_at = department_id, None, now
    _audit(
        db, ticket.ticket_id, officer, "task_owner_decided",
        f"The senior officer decided: task {number(task.id)} is done by {department_id}. {reason}", {"task": number(task.id), "department_id": department_id},
    )
    notice = _notice(db, ticket, task, "task.assigned_by_senior_officer", reason=reason)
    return task, [notice] if notice else []

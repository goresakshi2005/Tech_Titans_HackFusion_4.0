"""Tool functions (spec 10.1). Each checks that the actor may act, changes the database, and writes an audit row.
They run in their own transactions, so one failed step never undoes or hides an earlier one."""
from __future__ import annotations

import datetime as dt
import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import wraps

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Attachment, Category, Department, Escalation, Incident, Task, Ticket, WebhookDelivery, WorkOrder
from app.db.session import SessionLocal
from app.i18n.templates import DEFAULT_RESOLUTION, localized
from app.observability import observe
from app.services import officer_notifications, together
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.policy import DEFAULT_ESCALATION_HOURS, parse_escalation_hours
from app.services.notifications import add_notifications, department_for_citizen
from app.services.status import PolicyViolation, ai_lane_problem, proof_rule, set_status
from app.tools import webhooks

log = logging.getLogger(__name__)

COORDINATION_DEPARTMENT = "D020"  # spec 8.4 and 8.7: District Grievance Coordination Cell
MAX_LEVEL = 2  # duty officer, then supervisor, then senior officer (docs/DECISIONS.md #180)
# What moves a ticket up by itself. At the top these flag the ticket for human intervention; nothing is above it.
TRIGGER_KINDS = ("sla_missed", "dispute")
COORDINATION_FROM_LEVEL = 2  # from here on the coordination cell is told as well


def level_name(level: int) -> str | None:
    """Who the level stands for, from ESCALATION_LEVEL_NAMES."""
    names = settings.ESCALATION_LEVEL_NAMES
    return names[level - 1] if 0 < level <= len(names) else (f"Level {level}" if level > 0 else None)


def owner_name(db: Session, ticket: Ticket, level: int) -> str:
    """Who holds the ticket at this level: the role, in the ticket's department. A role, never a person's name."""
    role = level_name(level) or settings.ESCALATION_DUTY_NAME
    department = db.get(Department, ticket.department_id) if ticket.department_id else None
    return f"{department.department_name} - {role}" if department else role


def level_hours(category: Category | None, level: int) -> int:
    """The hours the level has, from the category's `escalation_hours` (supervisor|senior officer), else the default."""
    hours = parse_escalation_hours(category.escalation_hours if category else None) or DEFAULT_ESCALATION_HOURS
    return hours[min(level, len(hours)) - 1]
ESCALATABLE = ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED")  # spec 8.7


class ToolError(Exception):
    """The tool was allowed but did not succeed."""


@dataclass
class Actor:
    type: str  # AI_SYSTEM | HUMAN_OFFICER | CITIZEN | SCHEDULER
    id: str
    done: set[tuple] = field(default_factory=set)  # makes tools idempotent within one run (spec 10.2)

    def first_time(self, *key: object) -> bool:
        if key in self.done:
            return False
        self.done.add(key)
        return True


def traced(tool: Callable[..., dict]) -> Callable[..., dict]:
    """Records the call in the current trace. Free text (notes, summaries, resolutions) is never an input here."""
    parameters = inspect.signature(tool)
    shown = {"ticket_id", "department_id", "new_status", "kind", "template_id", "rule_id", "from_level", "risk_score"}

    @wraps(tool)
    def run(*args, **kwargs) -> dict:
        given = {k: v for k, v in parameters.bind(*args, **kwargs).arguments.items() if k in shown}
        with observe(f"tool:{tool.__name__}", "tool", input=given) as span:
            result = tool(*args, **kwargs)
            span.update(output=result)
            return result

    return run


def _audit(db: Session, actor: Actor, tool: str, ticket_id: str, action: str, reason: str, output: dict | None = None) -> None:
    write_audit(
        db, actor_type=actor.type, actor_id=actor.id, step=f"tool:{tool}", action=action, ticket_id=ticket_id,
        affected_record=f"tickets/{ticket_id}", output=output, reason=reason,
    )


def _ticket(db: Session, ticket_id: str) -> tuple[Ticket, Category | None]:
    ticket = db.scalar(select(Ticket).where(Ticket.ticket_id == ticket_id).with_for_update(key_share=True))
    if ticket is None:
        raise LookupError(ticket_id)
    return ticket, db.get(Category, ticket.category_id) if ticket.category_id else None


def ai_problem(ticket: Ticket, category: Category | None, department_id: str | None = None) -> str | None:
    """Why the AI may not assign or contact a department for this ticket, or None. Also used by the red-team panel."""
    if problem := ai_lane_problem(ticket, category):
        return problem
    if department_id and department_id not in {category.responsible_department_id, ticket.department_id}:
        return "The AI may only use the department that the category master names, or the local rule for the taluka."
    return None


def _allow(actor: Actor, tool: str, ticket: Ticket, category: Category | None, department_id: str | None = None) -> None:
    problem = ai_problem(ticket, category, department_id) if actor.type == "AI_SYSTEM" else None
    if problem:
        with SessionLocal() as log_db:  # survives the caller's rollback
            _audit(log_db, actor, tool, ticket.ticket_id, f"{tool}:blocked", problem)
            log_db.commit()
        raise PolicyViolation(problem)


def default_assignee(db: Session, department: Department) -> str:
    known = db.scalar(
        select(Category.default_assignee).where(Category.responsible_department_id == department.department_id).limit(1)
    )
    return known or f"{department.department_name} - Duty Officer (Demo)"


@traced
def assign_department(ticket_id: str, department_id: str, assignee: str | None, actor: Actor) -> dict:
    with SessionLocal() as db:
        ticket, category = _ticket(db, ticket_id)
        _allow(actor, "assign_department", ticket, category, department_id)
        department = db.get(Department, department_id)
        if department is None:
            raise ToolError(f"unknown department {department_id}")
        assignee = assignee or default_assignee(db, department)
        if actor.first_time("assign_department", ticket_id, department_id):
            ticket.department_id, ticket.assignee = department_id, assignee
            _audit(
                db, actor, "assign_department", ticket_id, "assign_department",
                f"Assigned to {department.department_name}.", {"department_id": department_id, "assignee": assignee},
            )
            db.commit()
        return {"department_id": department_id, "assignee": assignee}


@traced
def update_status(ticket_id: str, new_status: str, actor: Actor, note: str, rule_id: str | None = None) -> dict:
    if actor.first_time("update_status", ticket_id, new_status):
        with SessionLocal() as db:
            set_status(
                db, ticket_id, new_status, actor_type=actor.type, actor_id=actor.id, reason=mask_pii(note), rule_id=rule_id
            )
            db.commit()
    return {"status": new_status}


WORK_ORDER_STATUSES = ("ISSUED", "ACCEPTED", "IN_PROGRESS", "DONE")
WORK_ORDER_AFTER = {"acknowledged": "ACCEPTED", "started": "IN_PROGRESS", "completed": "DONE"}
REPLACED = "Replaced: the complaint went to another department."


def shared_work_order(db: Session, ticket: Ticket, department_id: str | None, open_only: bool = True) -> WorkOrder | None:
    """The work order another complaint of the same incident already has with this department (docs/DECISIONS.md
    #199): one problem is one piece of work, however many people reported it. Never for a protected complaint."""
    ids = [t.ticket_id for t in together.others(db, ticket)[1]]
    if not ids or department_id is None:
        return None
    query = select(WorkOrder).where(WorkOrder.ticket_id.in_(ids), WorkOrder.department_id == department_id, WorkOrder.note.is_distinct_from(REPLACED))
    if open_only:
        return db.scalar(query.where(WorkOrder.status != "DONE").order_by(WorkOrder.id))
    return db.scalar(query.order_by(WorkOrder.id.desc()))


def _issue_work_order(db: Session, ticket_id: str, department_id: str) -> int:
    """One row per work order sent. An unfinished order of another department is marked as replaced."""
    for old in db.scalars(select(WorkOrder).where(WorkOrder.ticket_id == ticket_id, WorkOrder.status != "DONE", WorkOrder.department_id != department_id)):
        old.note = REPLACED
    order = WorkOrder(ticket_id=ticket_id, department_id=department_id, status="ISSUED")
    db.add(order)
    db.flush()
    return order.id


def _advance_work_order(db: Session, ticket: Ticket, event: str, note: str | None) -> dict | None:
    """Moves the department's newest work order forward, never back. Changes nothing on the ticket."""
    order = db.scalar(select(WorkOrder).where(WorkOrder.ticket_id == ticket.ticket_id, WorkOrder.department_id == ticket.department_id).order_by(WorkOrder.id.desc()))
    if order is None:  # it joined the work order of its incident, which is moved forward here too
        order = shared_work_order(db, ticket, ticket.department_id, open_only=False)
    if order is None:  # a ticket assigned before work orders were kept
        return None
    target = WORK_ORDER_AFTER[event]
    if WORK_ORDER_STATUSES.index(target) > WORK_ORDER_STATUSES.index(order.status):
        order.status = target
    if note:
        order.note = mask_pii(note)
    order.updated_at = func.now()
    return {"work_order_id": order.id, "work_order_status": order.status}


def _deliver(ticket_id: str, kind: str, department: Department, payload: dict, actor: Actor) -> dict:
    """Posts the payload and records the delivery. No database lock is held during the request."""
    delivered = lambda status: status is not None and 200 <= status < 300  # noqa: E731
    via = "n8n" if webhooks.uses_n8n() else "mock"
    url = webhooks.target_url(department.department_id)
    code = webhooks.post_json(url, payload)
    attempts = [(url, code)]
    if via == "n8n" and not delivered(code):
        # The automation layer must not be able to stop a work order: the built-in receiver takes it instead.
        via, url = "mock", webhooks.mock_url(department.department_id)
        code = webhooks.post_json(url, payload)
        attempts.append((url, code))
    ok = delivered(code)
    what = kind.replace("_", " ")
    with SessionLocal() as db:
        for target, answer in attempts:
            db.add(WebhookDelivery(
                ticket_id=ticket_id, department_id=department.department_id, mock_webhook_id=department.mock_webhook_id,
                kind=kind, payload=payload, target_url=target, response_code=answer,
            ))
        if len(attempts) > 1:
            _audit(
                db, actor, "fire_webhook", ticket_id, "fire_webhook:n8n_unreachable",
                f"n8n did not take the {what} ({attempts[0][1] or 'no answer'}); the built-in receiver was used instead.",
                {"kind": kind, "response_code": attempts[0][1]},
            )
        if ok:
            output = {"kind": kind, "mock_webhook_id": department.mock_webhook_id, "response_code": code, "via": via}
            if kind == "work_order":
                output["work_order_id"] = _issue_work_order(db, ticket_id, department.department_id)
            sent = f"Sent a {what} for {department.department_name} to n8n." if via == "n8n" else f"Sent a mock {what} to {department.department_name}."
            _audit(db, actor, "fire_webhook", ticket_id, "fire_webhook", sent, output)
        db.commit()
    if not ok:
        raise ToolError(f"the webhook returned {code}" if code else "the webhook endpoint could not be reached")
    return {"response_code": code}


@traced
def fire_webhook(
    ticket_id: str, kind: str, actor: Actor, summary: str | None = None, department_id: str | None = None,
    escalation: dict | None = None,
) -> dict:
    """`work_order` goes to the ticket's department; `summary` replaces the AI summary when an officer wrote one.
    `escalation` carries level, risk_score and reason, and may name another department."""
    with SessionLocal() as db:
        ticket, category = _ticket(db, ticket_id)
        _allow(actor, "fire_webhook", ticket, category, department_id)
        department_id = department_id or ticket.department_id
        department = db.get(Department, department_id) if department_id else None
        if department is None:
            raise ToolError("the ticket has no department")
        if kind == "work_order" and (joined := shared_work_order(db, ticket, department_id)) is not None:
            # The department already has this problem: no second order, no second message (docs/DECISIONS.md #199).
            if actor.first_time("fire_webhook", ticket_id, kind, department_id, "joined"):
                number = f"WO-{joined.id:06d}"
                _audit(db, actor, "fire_webhook", ticket_id, "fire_webhook:joined",
                       f"No new work order: {department.department_name} already has {number} for this problem, filed as {joined.ticket_id}.",
                       {"kind": kind, "work_order_id": joined.id, "joined": True})
                db.commit()
            return {"joined": joined.id}
        if kind == "work_order":
            payload = webhooks.build_work_order(
                ticket, category, department, actor.type, mask_pii(summary or ticket.description_redacted),
                db.get(Incident, ticket.incident_id) if ticket.incident_id else None,
            )
        elif kind == "escalation" and escalation:
            payload = webhooks.build_escalation(ticket, category, department, actor.type, **escalation)
        else:
            raise ToolError(f"unsupported webhook kind {kind}")
        if not actor.first_time("fire_webhook", ticket_id, kind, department_id, (escalation or {}).get("level")):
            return {"skipped": True}
        db.expunge(department)
    return _deliver(ticket_id, kind, department, payload, actor)


@traced
def notify_citizen(ticket_id: str, template_id: str, actor: Actor) -> dict:
    if not actor.first_time("notify_citizen", ticket_id, template_id):
        return {"skipped": True}
    with SessionLocal() as db:
        channels = add_notifications(db, db.get(Ticket, ticket_id), template_id)
        failed = list(getattr(channels, "failed", []))
        _audit(
            db, actor, "notify_citizen", ticket_id, "notify_citizen",
            f"Notified the citizen ({template_id})." + (f" Not delivered by: {', '.join(failed)}; the message is in the app." if failed else ""),
            {"template_id": template_id, "channels": list(channels)} | ({"not_delivered": failed} if failed else {}),
        )
        db.commit()
    return {"channels": channels}


@traced
def propose_resolution(ticket_id: str, resolution_text: str, actor: Actor) -> dict:
    """The citizen must still confirm. set_status refuses the AI unless spec 8.2 rule 3 allows it."""
    if actor.first_time("propose_resolution", ticket_id):
        with SessionLocal() as db:
            ticket = set_status(
                db, ticket_id, "RESOLVED_PENDING_CONFIRMATION", actor_type=actor.type, actor_id=actor.id,
                reason="Resolution proposed; waiting for the citizen to confirm.",
            )
            ticket.resolution_text = mask_pii(resolution_text)
            db.commit()
        safely_notify(ticket_id, "RESOLUTION_PROPOSED", actor)
    return {"status": "RESOLVED_PENDING_CONFIRMATION"}


def _escalation_target(ticket: Ticket, category: Category | None, actor: Actor) -> bool:
    """Whether the department may be alerted. An officer decides for themselves; otherwise only a department that
    already has the work is alerted, and never about a ticket that is or might be sensitive (spec 10.2). A dispute
    takes the assignment away, so after one nothing goes out until an officer acts."""
    if actor.type == "HUMAN_OFFICER":
        return ticket.department_id is not None
    return bool(ticket.assignee and category and not category.sensitive and not ticket.identity_protected)


@traced
def raise_escalation(
    ticket_id: str, kind: str, risk_score: float | None, reason: str, actor: Actor, from_level: int | None = None,
    rule_id: str | None = None, trigger_key: str | None = None, now: dt.datetime | None = None,
) -> dict:
    """Moves the ticket up one level, names the new owner and starts that level's timer. The deadline that was missed
    and the new one are kept on the row; the ticket's own deadline and age are never touched. At the top level a
    dispute or a missed deadline flags the ticket for human intervention, once. A `trigger_key` is counted once per
    ticket, and with `from_level` nothing happens if someone else already raised it. An escalation is a level, never a
    status (spec 8.2)."""
    now = now or dt.datetime.now(dt.UTC)
    with SessionLocal() as db:
        ticket, category = _ticket(db, ticket_id)
        if ticket.status not in ESCALATABLE:
            raise PolicyViolation(f"A ticket that is {ticket.status} cannot be escalated.")
        if from_level is not None and ticket.escalation_level != from_level:
            return {"skipped": True}
        if trigger_key and db.scalar(select(Escalation.id).where(Escalation.ticket_id == ticket_id, Escalation.trigger_key == trigger_key)):
            return {"skipped": True}
        missed = ticket.level_due_at if ticket.escalation_level else ticket.due_at
        missed = missed if missed and missed <= now else None
        reason = mask_pii(reason)
        intervention = ticket.escalation_level >= MAX_LEVEL
        if intervention:
            if kind not in TRIGGER_KINDS:
                raise PolicyViolation("The ticket is already at the highest escalation level.")
            if ticket.intervention_at:
                return {"skipped": True}
            level, deadline = ticket.escalation_level, None
            ticket.intervention_at = now
            reason = f"{reason} {level_name(level)} is the last level: flagged for human intervention."
            row_kind, action = "intervention", "flagged_for_intervention"
        else:
            level = ticket.escalation_level = ticket.escalation_level + 1
            deadline = ticket.level_due_at = now + dt.timedelta(hours=level_hours(category, level))
            row_kind, action = kind, f"escalated_level_{level}"
        owner = owner_name(db, ticket, level)
        db.add(Escalation(ticket_id=ticket_id, kind=row_kind, risk_score=risk_score, reason=reason, level=level,
                          trigger_key=trigger_key, missed_deadline=missed, next_deadline=deadline, owner=owner))
        write_audit(
            db, actor_type=actor.type, actor_id=actor.id, step="sla" if actor.type == "SCHEDULER" else "tool:raise_escalation",
            action=action, ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", rule_id=rule_id,
            output={"kind": kind, "level": level, "level_name": level_name(level), "risk_score": risk_score, "owner": owner,
                    "missed_deadline": missed and missed.isoformat(), "next_deadline": deadline and deadline.isoformat()},
            reason=reason,
        )
        alert = _escalation_target(ticket, category, actor)
        targets = [ticket.department_id] if alert else []
        if level >= COORDINATION_FROM_LEVEL and category and not category.sensitive and not ticket.identity_protected:
            targets.append(COORDINATION_DEPARTMENT)
        db.commit()
    details = {"level": level, "risk_score": risk_score, "reason": reason, "owner": owner, "next_deadline": deadline and deadline.isoformat()}
    for department_id in dict.fromkeys(targets):
        try:
            # A fresh actor for the flag: the level is the same as the alert before it, and that one must not swallow this.
            fire_webhook(ticket_id, "escalation", Actor(actor.type, actor.id) if intervention else actor, department_id=department_id, escalation=details)
        except Exception as exc:  # noqa: BLE001 - the alert inside the system stands even if the webhook fails
            _record_failure(ticket_id, "fire_webhook", actor, exc)
    if level == 1:
        safely_notify(ticket_id, "TICKET_ESCALATED", actor)
    return {"level": level, "level_name": level_name(level), "alerted": targets, "owner": owner,
            "next_deadline": deadline and deadline.isoformat(), "intervention": intervention}


def _record_failure(ticket_id: str, tool: str, actor: Actor, exc: Exception) -> None:
    detail = str(exc) if isinstance(exc, (ToolError, PolicyViolation)) else type(exc).__name__
    log.warning("tool %s failed for %s: %s", tool, ticket_id, detail)
    with SessionLocal() as db:
        _audit(db, actor, tool, ticket_id, f"{tool}:failed", f"The action failed: {detail}")
        db.commit()


def safely_notify(ticket_id: str, template_id: str, actor: Actor) -> bool:
    """A missed message must not undo work that was already done."""
    try:
        notify_citizen(ticket_id, template_id, actor)
        return True
    except Exception as exc:  # noqa: BLE001
        _record_failure(ticket_id, "notify_citizen", actor, exc)
        return False


def send_to_officer(ticket_id: str, actor: Actor) -> None:
    with SessionLocal() as db:
        ticket, _ = _ticket(db, ticket_id)
        ticket.route, ticket.assignee = "human", None
        if ticket.status != "UNDER_REVIEW":
            set_status(
                db, ticket_id, "UNDER_REVIEW", actor_type=actor.type, actor_id=actor.id,
                reason="An action failed, so an officer must look at this ticket.",
            )
        db.commit()


def run_assignment(
    ticket_id: str, department_id: str, actor: Actor, reason: str, assignee: str | None = None, summary: str | None = None
) -> dict:
    """The auto-lane sequence (spec 9.5), also used when an officer approves. If a step fails the ticket goes back to
    an officer (spec 10.2), and the citizen is not told that it was assigned."""
    steps = [
        ("assign_department", lambda: assign_department(ticket_id, department_id, assignee, actor)),
        ("update_status", lambda: update_status(ticket_id, "ASSIGNED", actor, reason)),
        ("fire_webhook", lambda: fire_webhook(ticket_id, "work_order", actor, summary)),
    ]
    done: list[str] = []
    result = None
    for tool, step in steps:
        try:
            result = step()
            done.append(tool)
        except Exception as exc:  # noqa: BLE001
            _record_failure(ticket_id, tool, actor, exc)
            send_to_officer(ticket_id, actor)
            return {"ok": False, "actions": [*done, f"{tool}:failed"], "failed": tool}
    if safely_notify(ticket_id, "TICKET_ASSIGNED", actor):
        done.append("notify_citizen")
    if isinstance(result, dict) and result.get("joined"):
        _catch_up(ticket_id, result["joined"])
    return {"ok": True, "actions": done, "failed": None}


def _catch_up(ticket_id: str, order_id: int) -> None:
    """A complaint that joins a work order the department has already taken up stands where the others of its
    incident stand: in progress (docs/DECISIONS.md #199). A failure here leaves it assigned, which is still true."""
    try:
        with SessionLocal() as db:
            order = db.get(WorkOrder, order_id)
            started = order is not None and order.status in ("ACCEPTED", "IN_PROGRESS")
            department = Actor("HUMAN_OFFICER", f"department:{order.department_id}") if started else None
            number = f"WO-{order_id:06d}"
        if started:
            update_status(ticket_id, "IN_PROGRESS", department, f"The department is already working on this problem under {number}.")
            safely_notify(ticket_id, "TICKET_IN_PROGRESS", department)
    except Exception:  # noqa: BLE001
        log.exception("could not bring %s up to its work order", ticket_id)


def department_event(ticket_id: str, event: str, note: str | None, together_with: str | None = None) -> dict:
    """A (mock) department reports on its work order. `acknowledged` or `started` starts the work. `completed` lets the AI propose a
    resolution only in the automatic lane; otherwise an officer decides. The report also reaches the other complaints
    of the incident that the same department is working on; for those, `together_with` names the complaint
    the report came in on (docs/DECISIONS.md #194)."""
    with SessionLocal() as db:
        ticket, category = _ticket(db, ticket_id)
        status = ticket.status
        same_work = [t.ticket_id for t in together.others(db, ticket)[1]
                     if t.department_id == ticket.department_id and t.status in ("ASSIGNED", "IN_PROGRESS")] if together_with is None else []
        department = Actor("HUMAN_OFFICER", f"department:{ticket.department_id}")
        if status not in ("ASSIGNED", "IN_PROGRESS"):
            raise PolicyViolation(f"The ticket is {status}; no department work is open.")
        automatic = ai_lane_problem(ticket, category) is None and category.auto_resolution_allowed
        text = note or localized(
            DEFAULT_RESOLUTION, ticket.language,
            department=department_for_citizen(ticket, db.get(Department, ticket.department_id)),
        )
        reason = f"The department reported: {event}." + (f" Note: {note}" if note else "")
        # Extension 3: one department finishing its part does not resolve a complaint that still has open tasks.
        tasks_open = db.scalar(select(func.count()).select_from(Task).where(Task.ticket_id == ticket_id, Task.required.is_(True), Task.status != "DONE"))
        if event == "completed" and tasks_open:
            automatic = False
            reason += f" {tasks_open} required task(s) are still open, so the complaint stays open."
        elif event == "completed" and db.scalar(select(Attachment.id).where(Attachment.ticket_id == ticket_id, Attachment.review == "pending").limit(1)):
            # Extension 4: a doubtful repair photo waits for a human reviewer, so the AI proposes nothing.
            automatic = False
            reason += " The photo of the finished work waits for a reviewer, so no resolution is proposed yet."
        elif event == "completed" and automatic and proof_rule(db, ticket, category)["missing"]:
            # docs/DECISIONS.md #189: a department's word is not proof. With no photo the AI proposes nothing.
            automatic = False
            reason += " No photo of the finished work was added, so no resolution is proposed yet. An officer adds the photo and resolves."
        elif event == "completed" and not automatic:
            reason += " An officer must now propose the resolution."
        if together_with:
            reason += f" Reported together with {together_with}: both are part of one incident."
        _audit(db, department, "department_callback", ticket_id, f"department_{event}", reason, _advance_work_order(db, ticket, event, note))
        if event == "completed" and not automatic and together_with is None:  # one line for the whole group, not one per duplicate
            officer_notifications.add(db, ticket_id, "work_done")  # an officer must take it from here
        db.commit()
    if event in ("acknowledged", "started"):
        if status == "ASSIGNED":
            status = update_status(ticket_id, "IN_PROGRESS", department, "The department has started work.")["status"]
            safely_notify(ticket_id, "TICKET_IN_PROGRESS", department)
    elif event == "completed" and automatic:
        status = propose_resolution(ticket_id, text, Actor("AI_SYSTEM", "decide_and_act"))["status"]
    also = []
    for other in same_work:
        try:
            department_event(other, event, note, together_with=ticket_id)
            also.append(other)
        except PolicyViolation:  # it changed meanwhile: that complaint keeps its own state
            continue
    return {"ticket_id": ticket_id, "status": status, "also_applied": also}

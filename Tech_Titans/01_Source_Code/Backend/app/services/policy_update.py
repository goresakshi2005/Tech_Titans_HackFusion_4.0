"""Activating a policy update while the system runs (docs/DECISIONS.md #179). One update is four files. They are
checked together and written in one transaction, or not at all: a refused update leaves the active rules as they
were. Every open complaint is then checked against the new rules. It keeps its number, its history and the day it was
submitted; what can change is the department, the days allowed, the need for review and the questions still open.

Doing the same thing twice changes nothing the second time: a complaint gets a new work order only when its
department really changes, and a citizen is asked again only when a new question appears."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.orm import Session

from app.agents.nodes.policy_gate import RULES
from app.config import settings
from app.db.models import Category, CategoryStats, Department, History, Incident, IntakeField, LocalRule, PolicyVersion, Ticket, WorkOrder
from app.db.session import SessionLocal
from app.seed.load_csvs import CATEGORY_COLUMNS, upsert
from app.services import policy_snapshot
from app.services.audit import write_audit
from app.services.policy import check_answers, due, effective
from app.services.policy_active import ACTIVATED, active_row, active_version, duty_officer, field_defs
from app.services.policy_snapshot import CATEGORY_EXTRA, FILES, ORIGINAL, Snapshot
from app.services.sla_predictor import compute_category_stats

log = logging.getLogger(__name__)

REJECTED, REPEATED = "REJECTED", "REPEATED"
OPEN = ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED")  # a finished complaint is history and is left alone
WORKING = ("ASSIGNED", "IN_PROGRESS")
POLICY_FLAGS = ("sensitive", "identity_hiding", "auto_resolution_allowed")
VERSION_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,24}$")
UPDATES_FOLDER = "policy_updates"
BAD_FOLDER = "invalid_V3"
SHOWN_PROBLEMS = 25
LOCK_KEY = 74179  # one activation at a time


def bundled(data_dir: Path | None = None) -> dict[str, list[str]]:
    """The update folders that came with the data, and the organisers' bad masters for the refusal test."""
    root = (data_dir or settings.DATA_DIR) / UPDATES_FOLDER
    versions = sorted(p.name for p in root.iterdir() if p.is_dir() and all((p / f).is_file() for f in FILES.values())) if root.is_dir() else []
    bad = sorted(p.stem for p in (root / BAD_FOLDER).glob("*.csv")) if (root / BAD_FOLDER).is_dir() else []
    return {"versions": versions, "bad_masters": bad}


def bundled_files(version: str, bad_master: str | None = None, data_dir: Path | None = None) -> dict[str, bytes]:
    """The files of a folder that came with the data. Raises LookupError for a name that is not there."""
    data_dir = data_dir or settings.DATA_DIR
    if version == ORIGINAL and not bad_master:
        return policy_snapshot.original_files(data_dir)
    known = bundled(data_dir)
    if version not in known["versions"] or (bad_master and bad_master not in known["bad_masters"]):
        raise LookupError(version if version not in known["versions"] else bad_master)
    root = data_dir / UPDATES_FOLDER
    return policy_snapshot.folder_files(root / version, root / BAD_FOLDER / f"{bad_master}.csv" if bad_master else None)


def _used(db: Session, category_id: str) -> bool:
    return any(
        db.scalar(select(func.count()).select_from(model).where(model.category_id == category_id))
        for model in (Ticket, History, Incident)
    )


def _write(db: Session, snap: Snapshot) -> dict[str, Any]:
    """Replaces the policy tables with the update. A category the update leaves out is removed, unless a complaint
    still uses it: that one stays as it was, so no complaint loses its category."""
    current = {c.category_id: c for c in db.scalars(select(Category))}
    columns = [*CATEGORY_COLUMNS, *CATEGORY_EXTRA]
    added = [r["category_id"] for r in snap.categories if r["category_id"] not in current]
    changed, flips = [], []
    for r in snap.categories:
        old = current.get(r["category_id"])
        if old is None:
            continue
        different = [c for c in columns if getattr(old, c) != r[c]]
        if different:
            changed.append(r["category_id"])
        flips += [{"category_id": r["category_id"], "flag": flag, "to": r[flag]} for flag in POLICY_FLAGS if flag in different]
    in_file = {r["category_id"] for r in snap.categories}
    left_out = sorted(set(current) - in_file)
    kept = [c for c in left_out if _used(db, c)]
    removed = [c for c in left_out if c not in kept]

    upsert(db, Department, snap.departments, "department_id")
    db.execute(delete(LocalRule))
    db.execute(delete(IntakeField))
    if removed:
        db.execute(delete(CategoryStats).where(CategoryStats.category_id.in_(removed)))
        db.execute(delete(Category).where(Category.category_id.in_(removed)))
    upsert(db, Category, snap.categories, "category_id")
    if snap.rules:
        db.execute(insert(LocalRule), snap.rules)
    if snap.fields:
        db.execute(insert(IntakeField), snap.fields)
    db.flush()
    db.expire_all()  # the tables were written without the ORM: nothing read earlier may be trusted now
    compute_category_stats(db, commit=False)
    return {
        "categories": len(snap.categories), "departments": len(snap.departments), "local_rules": len(snap.rules),
        "fields": [f["field_id"] for f in snap.fields], "added": added, "changed": changed, "removed": removed,
        "kept_in_use": kept, "policy_flips": flips,
    }


def _routes(db: Session) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """Which department each category, and each local rule, names now. Read before an update is written."""
    return (
        {c.category_id: c.responsible_department_id for c in db.scalars(select(Category))},
        {(r.category_id, r.taluka): r.department_id for r in db.scalars(select(LocalRule))},
    )


def _sentence(change: dict[str, Any], version: str) -> str:
    parts = []
    if "department" in change:
        parts.append(f"department {change['department']['from'] or 'none'} to {change['department']['to']}")
    if "sla_days" in change:
        parts.append(f"days allowed {change['sla_days']['from']} to {change['sla_days']['to']}, still counted from the day it was submitted")
    if "review_added" in change:
        parts.append("a person must now review it")
    if "questions" in change:
        asked = change["questions"]["to"]
        parts.append(f"details still needed: {', '.join(asked)}" if asked else "no details are needed any more")
    return f"Policy {version} was applied to this open complaint: {'; '.join(parts)}. Its number, history and submission date are unchanged."


def _reevaluate(db: Session, version: str, before: tuple[dict, dict], actor_id: str) -> tuple[list[dict], list[tuple[str, str]]]:
    """Checks every open, classified complaint against the rules that are active now. Returns what changed, and what
    must be sent once the change is committed (work orders and messages)."""
    old_master, old_rules = before
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    rules = {(r.category_id, r.taluka): r for r in db.scalars(select(LocalRule))}
    defs = field_defs(db)
    order = list(RULES)
    changes: list[dict] = []
    effects: list[tuple[str, str]] = []
    tickets = db.scalars(
        select(Ticket).where(Ticket.status.in_(OPEN), Ticket.category_id.is_not(None)).order_by(Ticket.ticket_id).with_for_update()
    ).all()
    for t in tickets:
        category = categories.get(t.category_id)
        if category is None:
            continue
        now = effective(category, rules.get((t.category_id, t.taluka)))
        change: dict[str, Any] = {}

        # The department follows the policy only while it still is the one the policy gave. An officer's own choice stays.
        was = old_rules.get((t.category_id, t.taluka)) or old_master.get(t.category_id)
        follows_policy = t.department_id is None or was is None or t.department_id == was
        if follows_policy and t.department_id != now.department_id:
            change["department"] = {"from": t.department_id, "to": now.department_id}
            t.department_id = now.department_id
            if t.assignee:
                t.assignee = duty_officer(db, category, now)
        if t.sla_days != now.sla_days:
            new_due = due(t.created_at, now.sla_days)
            change["sla_days"] = {"from": t.sla_days, "to": now.sla_days}
            change["due_at"] = {"from": t.due_at and t.due_at.isoformat(), "to": new_due.isoformat()}
            t.sla_days, t.due_at = now.sla_days, new_due

        # Review can be added, never taken away: a rule already on the ticket stays on it.
        wanted = [rule for rule, hit in (
            ("R1_SENSITIVE", category.sensitive), ("R2_IDENTITY_HIDING", category.identity_hiding),
            ("R3_AUTO_NOT_ALLOWED", not category.auto_resolution_allowed), ("R9_LOCAL_REVIEW", now.local_review),
        ) if hit and rule not in t.gate_rule_ids]
        if wanted:
            t.gate_rule_ids = sorted(({*t.gate_rule_ids, *wanted}) - {"R_AUTO_OK"}, key=order.index)
            change["review_added"] = wanted
            if t.route == "auto":
                t.route = "human"
                change["route"] = {"from": "auto", "to": "human"}
        if now.identity_protected and not t.identity_protected:
            t.identity_protected = True
            change["identity_protected"] = True

        asked_before = list(t.missing_fields or [])
        asked_now = list(check_answers(now.required_fields, defs, t.answers))
        if asked_now != asked_before:
            change["questions"] = {"from": asked_before, "to": asked_now}
            t.missing_fields = asked_now
            if set(asked_now) - set(asked_before):
                effects.append(("ask", t.ticket_id))

        t.policy_version = version
        if t.assignee and t.status in WORKING and t.department_id and _order_owed(db, t):
            effects.append(("work_order", t.ticket_id))
        if not change:
            continue
        t.updated_at = func.now()
        if t.assignee and ("department" in change or "sla_days" in change):
            effects.append(("tell", t.ticket_id))
        write_audit(
            db, actor_type="HUMAN_OFFICER", actor_id=actor_id, step="policy:reevaluate", action="policy_reapplied",
            ticket_id=t.ticket_id, affected_record=f"tickets/{t.ticket_id}", output={"version": version, **change},
            rule_id="R9_LOCAL_REVIEW" if "R9_LOCAL_REVIEW" in wanted else None, reason=_sentence(change, version),
        )
        changes.append({"ticket_id": t.ticket_id, **change})
    return changes, effects


def _order_owed(db: Session, ticket: Ticket) -> bool:
    """True when the complaint has work orders, but none for the department it is with now. A complaint that never
    had one (assigned before work orders were kept) is not given one here."""
    departments = set(db.scalars(select(WorkOrder.department_id).where(WorkOrder.ticket_id == ticket.ticket_id)))
    return bool(departments) and ticket.department_id not in departments


def _send(effects: list[tuple[str, str]], actor_id: str) -> dict[str, int]:
    """After the commit: the new department gets its work order, the citizen is told. A failure here is recorded on
    the ticket and does not undo the update; activating the same update again sends what is still owed."""
    from app.tools.registry import Actor, _record_failure, fire_webhook, safely_notify  # local import: the tools import the gate

    actor = Actor("HUMAN_OFFICER", actor_id)
    sent = {"work_orders": 0, "work_orders_failed": 0, "citizens_asked": 0, "citizens_told": 0}
    for kind, ticket_id in effects:
        if kind == "work_order":
            with SessionLocal() as db:
                ticket = db.get(Ticket, ticket_id)
                owed = ticket is not None and _order_owed(db, ticket)
            if not owed:
                continue
            try:
                fire_webhook(ticket_id, "work_order", actor)
                sent["work_orders"] += 1
            except Exception as exc:  # noqa: BLE001
                _record_failure(ticket_id, "fire_webhook", actor, exc)
                sent["work_orders_failed"] += 1
        elif kind == "ask":
            sent["citizens_asked"] += safely_notify(ticket_id, "MORE_DETAILS_NEEDED", actor)
        elif kind == "tell":
            sent["citizens_told"] += safely_notify(ticket_id, "POLICY_UPDATED", actor)
    return sent


def check(files: dict[str, bytes]) -> dict[str, Any]:
    """What the update holds and what is wrong with it. Reads the files only."""
    snap, problems = policy_snapshot.read(files)
    return {
        "valid": not problems, "problems": problems[:SHOWN_PROBLEMS], "problem_count": len(problems),
        "categories": len(snap.categories), "departments": len(snap.departments), "local_rules": len(snap.rules),
        "fields": [f["field_id"] for f in snap.fields],
    }


def activate(db: Session, version: str, files: dict[str, bytes], actor_id: str) -> dict[str, Any]:
    """Checks, writes and applies one update, and commits. With any problem nothing is written except the refusal
    itself, in the version log and the audit log."""
    if not VERSION_NAME.match(version):
        raise ValueError("A version name is 1 to 24 letters, digits, dots, dashes or underscores.")
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_KEY})
    still_active = active_version(db)
    snap, problems = policy_snapshot.read(files)
    if problems:
        shown = problems[:SHOWN_PROBLEMS]
        db.add(PolicyVersion(version=version, outcome=REJECTED, checksum=snap.checksum or None, actor_id=actor_id,
                             summary={"still_active": still_active, "problem_count": len(problems)}, problems=shown))
        write_audit(
            db, actor_type="HUMAN_OFFICER", actor_id=actor_id, step="officer:policy_update", action="policy_rejected",
            affected_record="policy", output={"version": version, "still_active": still_active, "problems": shown},
            reason=f"Policy update {version} was refused with {len(problems)} problem(s). Nothing was changed; {still_active} stays active.",
        )
        db.commit()
        return {"applied": False, "outcome": REJECTED, "version": version, "active": still_active, "problems": shown,
                "problem_count": len(problems)}

    current = active_row(db)
    repeat = current is not None and current.version == version and current.checksum == snap.checksum
    before = _routes(db)
    tables = {} if repeat else _write(db, snap)
    changes, effects = _reevaluate(db, version, before, actor_id)
    summary = {**tables, "previous": still_active, "open_cases_changed": len(changes),
               "moved": sum("department" in c for c in changes), "deadline_changed": sum("sla_days" in c for c in changes),
               "review_added": sum("review_added" in c for c in changes), "questions_changed": sum("questions" in c for c in changes)}
    row = PolicyVersion(version=version, outcome=REPEATED if repeat else ACTIVATED, checksum=snap.checksum, actor_id=actor_id, summary=summary)
    db.add(row)
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id=actor_id, step="officer:policy_update",
        action="policy_repeated" if repeat else "policy_activated", affected_record="policy", output={"version": version, **summary},
        reason=(f"Policy update {version} was applied again. It was already active, so the rules were not rewritten. " if repeat
                else f"Policy update {version} is active (before: {still_active}). ") + f"{len(changes)} open complaint(s) changed.",
    )
    db.commit()
    sent = _send(effects, actor_id)
    if any(sent.values()):
        row.summary = {**summary, **sent}
        db.commit()
    return {"applied": True, "outcome": row.outcome, "version": version, "active": version, "problems": [], "problem_count": 0,
            "summary": {**summary, **sent}, "changes": changes[:200]}


def log_rows(db: Session, limit: int = 30) -> list[dict[str, Any]]:
    rows = db.scalars(select(PolicyVersion).order_by(PolicyVersion.id.desc()).limit(limit))
    return [{"id": r.id, "version": r.version, "outcome": r.outcome, "ts": r.ts.isoformat(), "checksum": (r.checksum or "")[:12],
             "summary": r.summary, "problems": r.problems} for r in rows]

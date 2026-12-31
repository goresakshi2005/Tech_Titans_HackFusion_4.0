"""The policy that is active now, read from the tables (docs/DECISIONS.md #179). Every reader asks here, so a
complaint filed one second after an update follows the new rules with no restart."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, IntakeField, LocalRule, PolicyVersion, Ticket
from app.services.policy import Effective, FieldDef, check_answers, effective
from app.services.policy_snapshot import ORIGINAL

ACTIVATED = "ACTIVATED"


def active_row(db: Session) -> PolicyVersion | None:
    return db.scalar(select(PolicyVersion).where(PolicyVersion.outcome == ACTIVATED).order_by(PolicyVersion.id.desc()).limit(1))


def active_version(db: Session) -> str:
    """The name of the last update that was activated. Before any update it is the three original files."""
    row = active_row(db)
    return row.version if row else ORIGINAL


def rule_for(db: Session, category_id: str | None, taluka: str | None) -> LocalRule | None:
    """The local rule for exactly this category and taluka, or None. There is no partial match."""
    return db.get(LocalRule, (category_id, taluka)) if category_id and taluka else None


def for_ticket(db: Session, category: Category, taluka: str | None) -> Effective:
    return effective(category, rule_for(db, category.category_id, taluka))


def duty_officer(db: Session, category: Category, policy: Effective) -> str | None:
    """The duty officer of the department the policy names: the master's own assignee, or the matched department's."""
    if policy.department_id == category.responsible_department_id:
        return category.default_assignee
    known = db.scalar(select(Category.default_assignee).where(Category.responsible_department_id == policy.department_id).limit(1))
    if known:
        return known
    department = db.get(Department, policy.department_id)
    return f"{department.department_name} - Duty Officer (Demo)" if department else None


def field_defs(db: Session) -> dict[str, FieldDef]:
    return {f.field_id: FieldDef(f.field_id, f.prompt, f.type, f.constraint_text) for f in db.scalars(select(IntakeField))}


def missing_for(db: Session, ticket: Ticket, category: Category | None) -> dict[str, str]:
    """The required fields of the ticket's category that have no valid answer yet, each `missing` or `invalid`."""
    if category is None:
        return {}
    return check_answers(for_ticket(db, category, ticket.taluka).required_fields, field_defs(db), ticket.answers)


def questions(db: Session, ticket: Ticket, category: Category | None) -> list[dict[str, Any]]:
    """What to ask the citizen now: only the fields that are still open, with how to answer each."""
    if category is None:
        return []
    defs = field_defs(db)
    return [defs[field_id].as_dict() | {"problem": problem} for field_id, problem in missing_for(db, ticket, category).items()]


def answered(db: Session, ticket: Ticket, category: Category | None) -> list[dict[str, Any]]:
    """The required fields that have a valid answer, with the question as it is worded now. For the officer."""
    if category is None:
        return []
    defs = field_defs(db)
    required = for_ticket(db, category, ticket.taluka).required_fields
    open_fields = check_answers(required, defs, ticket.answers)
    return [{"field_id": f, "prompt": defs[f].prompt, "value": ticket.answers[f]} for f in required if f in defs and f not in open_fields]

"""What the active policy says about one complaint (docs/DECISIONS.md #179). Plain arithmetic: no database, no AI.
The same functions serve a new complaint, an open one that is checked again after an update, and the batch check
over the organisers' test rows. Nothing here names a category, a department or a field: all of it is data."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Protocol

FIELD_TYPES = ("text", "integer", "boolean", "enum")
EVIDENCE_MODES = ("before_after", "officer_note")
# Hours allowed at the supervisor and the senior officer when the master names none.
DEFAULT_ESCALATION_HOURS = (24, 12)


@dataclass(frozen=True)
class FieldDef:
    field_id: str
    prompt: str
    type: str
    constraint: str = ""

    @property
    def choices(self) -> list[str]:
        return [c for c in self.constraint.split("|") if c] if self.type == "enum" else []

    @property
    def bounds(self) -> tuple[int, int] | None:
        return parse_range(self.constraint) if self.type == "integer" else None

    def as_dict(self) -> dict[str, Any]:
        low, high = self.bounds or (None, None)
        return {"field_id": self.field_id, "prompt": self.prompt, "type": self.type, "choices": self.choices, "min": low, "max": high}


def split_fields(text: str | None) -> list[str]:
    """`a|b|c` as a list, in file order."""
    return [f.strip() for f in (text or "").split("|") if f.strip()]


def parse_range(text: str) -> tuple[int, int] | None:
    """`1..500` as (1, 500), or None when it is not a range."""
    low, dots, high = text.partition("..")
    try:
        bounds = int(low), int(high)
    except ValueError:
        return None
    return bounds if dots and bounds[0] <= bounds[1] else None


def parse_escalation_hours(text: str | None) -> tuple[int, int] | None:
    """`12|6` as (12, 6): the hours at the supervisor and at the senior officer. None when it is not two positive whole numbers."""
    parts = (text or "").split("|")
    try:
        hours = tuple(int(p) for p in parts)
    except ValueError:
        return None
    return hours if len(hours) == 2 and all(h > 0 for h in hours) else None  # type: ignore[return-value]


def answer_problem(field: FieldDef, answers: dict[str, Any]) -> str | None:
    """`missing`, `invalid` or None for one field. An answer is judged by the definitions that are active now."""
    if field.field_id not in answers or answers[field.field_id] is None:
        return "missing"
    value = answers[field.field_id]
    if field.type == "text":
        if not isinstance(value, str):
            return "invalid"
        return None if value.strip() else "missing"
    if field.type == "boolean":
        return None if isinstance(value, bool) else "invalid"
    if field.type == "integer":
        whole = isinstance(value, int) and not isinstance(value, bool) or isinstance(value, float) and value.is_integer()
        if not whole:
            return "invalid"
        bounds = field.bounds
        return None if bounds is None or bounds[0] <= value <= bounds[1] else "invalid"
    if field.type == "enum":
        return None if isinstance(value, str) and value in field.choices else "invalid"
    return "invalid"


def check_answers(required: list[str], fields: dict[str, FieldDef], answers: dict[str, Any] | None) -> dict[str, str]:
    """The required fields that still need an answer, in the order the master lists them, each with `missing` or
    `invalid`. A field the active definitions do not know cannot be asked, so it is left out."""
    answers = answers if isinstance(answers, dict) else {}
    out: dict[str, str] = {}
    for field_id in required:
        field = fields.get(field_id)
        if field and (problem := answer_problem(field, answers)):
            out[field_id] = problem
    return out


class CategoryRow(Protocol):
    responsible_department_id: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool
    required_fields: str
    evidence_mode: str | None
    escalation_hours: str | None


class RuleRow(Protocol):
    department_id: str
    sla_days: int
    require_review: bool


@dataclass(frozen=True)
class Effective:
    department_id: str
    sla_days: int
    review_required: bool
    identity_protected: bool
    local_rule: bool
    local_review: bool
    required_fields: list[str]
    evidence_mode: str | None
    escalation_hours: tuple[int, int]


def effective(category: CategoryRow, rule: RuleRow | None) -> Effective:
    """The master's defaults, with the department and the days replaced by the local rule for this exact category and
    taluka when there is one. A local rule can add review. It cannot take a protection of the master away."""
    protected = category.sensitive or category.identity_hiding
    local_review = bool(rule and rule.require_review)
    return Effective(
        department_id=rule.department_id if rule else category.responsible_department_id,
        sla_days=rule.sla_days if rule else category.sla_days,
        review_required=protected or not category.auto_resolution_allowed or local_review,
        identity_protected=protected,
        local_rule=rule is not None,
        local_review=local_review,
        required_fields=split_fields(category.required_fields),
        evidence_mode=category.evidence_mode or None,
        escalation_hours=parse_escalation_hours(category.escalation_hours) or DEFAULT_ESCALATION_HOURS,
    )


def due(submitted: dt.datetime, sla_days: int) -> dt.datetime:
    """Counted in calendar days from the day the complaint was first submitted, never from the day a rule changed."""
    return submitted + dt.timedelta(days=sla_days)

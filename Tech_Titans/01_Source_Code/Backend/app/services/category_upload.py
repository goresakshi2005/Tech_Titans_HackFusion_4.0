"""Replacing the category master while the system runs (docs/DECISIONS.md #122). The organisers test on data nobody
has seen: this shows that policy is read from the table, not from the code. The same checks as at startup apply."""
from __future__ import annotations

import csv
import io

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import Category, CategoryStats, Department, History, Incident, Ticket
from app.seed.load_csvs import CATEGORY_BOOLS, CATEGORY_COLUMNS, CATEGORY_FILE, CSVSchemaError, check_categories, read_rows, upsert
from app.services.sla_predictor import compute_category_stats

MAX_BYTES = 1_000_000
POLICY_FLAGS = ("sensitive", "identity_hiding", "auto_resolution_allowed")


def parse(content: bytes, filename: str = CATEGORY_FILE) -> list[dict]:
    """Rows of an uploaded file, checked like the file read at startup. Raises CSVSchemaError."""
    if len(content) > MAX_BYTES:
        raise CSVSchemaError(f"{filename}: larger than {MAX_BYTES // 1000} kB")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CSVSchemaError(f"{filename}: not a UTF-8 text file") from exc
    rows = read_rows(io.StringIO(text, newline=""), filename, CATEGORY_COLUMNS, CATEGORY_BOOLS)
    check_categories(rows, filename)
    ids = [r["category_id"] for r in rows]
    if any(not i for i in ids):
        raise CSVSchemaError(f"{filename}: a row has no category_id")
    if repeated := sorted({i for i in ids if ids.count(i) > 1}):
        raise CSVSchemaError(f"{filename}: category_id appears more than once: {repeated}")
    return rows


def _references(db: Session, category_id: str) -> dict[str, int]:
    counts = {
        "tickets": db.scalar(select(func.count()).select_from(Ticket).where(Ticket.category_id == category_id)),
        "history": db.scalar(select(func.count()).select_from(History).where(History.category_id == category_id)),
        "incidents": db.scalar(select(func.count()).select_from(Incident).where(Incident.category_id == category_id)),
    }
    return {k: v for k, v in counts.items() if v}


def diff(db: Session, rows: list[dict]) -> dict:
    """What applying the file would change. Reads only."""
    current = {c.category_id: c for c in db.scalars(select(Category))}
    departments = set(db.scalars(select(Department.department_id)))
    added, changed, flips, problems = [], [], [], []
    for r in rows:
        if r["responsible_department_id"] not in departments:
            problems.append(f"{r['category_id']}: department {r['responsible_department_id']!r} is not in the department directory")
        old = current.get(r["category_id"])
        if old is None:
            added.append({"category_id": r["category_id"], "subcategory": r["subcategory"],
                          **{flag: r[flag] for flag in POLICY_FLAGS}})
            continue
        fields = {c: {"from": getattr(old, c), "to": r[c]} for c in CATEGORY_COLUMNS if getattr(old, c) != r[c]}
        if fields:
            changed.append({"category_id": r["category_id"], "subcategory": r["subcategory"], "fields": fields})
        flips += [{"category_id": r["category_id"], "subcategory": r["subcategory"], "flag": flag, "to": r[flag]}
                  for flag in POLICY_FLAGS if flag in fields]
    in_file = {r["category_id"] for r in rows}
    removed = []
    for category_id, old in sorted(current.items()):
        if category_id not in in_file:
            used = _references(db, category_id)
            removed.append({"category_id": category_id, "subcategory": old.subcategory, "referenced_by": used})
            if used:
                problems.append(f"{category_id} is missing from the file but still used by {', '.join(f'{n} {k}' for k, n in used.items())}")
    return {"rows": len(rows), "added": added, "changed": changed, "removed": removed, "policy_flips": flips,
            "unchanged": len(rows) - len(added) - len(changed), "problems": problems}


def apply(db: Session, rows: list[dict]) -> dict:
    """Upserts the rows and removes unused categories that the file left out, in the caller's transaction.
    Raises CSVSchemaError, changing nothing, when the file has a problem."""
    change = diff(db, rows)
    if change["problems"]:
        raise CSVSchemaError("; ".join(change["problems"]))
    gone = [r["category_id"] for r in change["removed"]]
    if gone:
        db.execute(delete(CategoryStats).where(CategoryStats.category_id.in_(gone)))
        db.execute(delete(Category).where(Category.category_id.in_(gone)))
    upsert(db, Category, rows, "category_id")
    db.flush()
    compute_category_stats(db, commit=False)
    return change


def export(db: Session) -> str:
    """The table as a file in the format it is loaded from, so it can be edited and uploaded again."""
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=CATEGORY_COLUMNS, lineterminator="\r\n")
    writer.writeheader()
    for c in db.scalars(select(Category).order_by(Category.category_id)):
        writer.writerow({column: getattr(c, column) for column in CATEGORY_COLUMNS})  # booleans print as True / False
    return out.getvalue()

"""Reading and checking one policy update: four files that are activated together (docs/DECISIONS.md #179).
No database here. Every problem is collected with its file and row, so that a refused update says what is wrong.
A problem names a row of a rule file and never a citizen or a complaint."""
from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.seed.load_csvs import CATEGORY_BOOLS, CATEGORY_COLUMNS, CATEGORY_FILE, DEPARTMENT_BOOLS, DEPARTMENT_COLUMNS, DEPARTMENT_FILE
from app.services.policy import EVIDENCE_MODES, FIELD_TYPES, FieldDef, parse_escalation_hours, parse_range, split_fields

RULES_FILE = "local_rules.csv"
FIELDS_FILE = "fields.csv"
# The four files of an update, by the short name the API uses for each.
FILES = {"master": CATEGORY_FILE, "departments": DEPARTMENT_FILE, "rules": RULES_FILE, "fields": FIELDS_FILE}
RULE_COLUMNS = ["category_id", "taluka", "department_id", "sla_days", "require_review"]
FIELD_COLUMNS = ["field_id", "prompt", "type", "constraint"]
# Columns that later versions add to the master. A file without them is the original format.
CATEGORY_EXTRA = ["required_fields", "evidence_mode", "escalation_hours"]
PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
MAX_BYTES = 1_000_000
ORIGINAL = "V1"


@dataclass
class Snapshot:
    categories: list[dict[str, Any]] = field(default_factory=list)
    departments: list[dict[str, Any]] = field(default_factory=list)
    rules: list[dict[str, Any]] = field(default_factory=list)
    fields: list[dict[str, Any]] = field(default_factory=list)
    checksum: str = ""

    def field_defs(self) -> dict[str, FieldDef]:
        return {f["field_id"]: FieldDef(f["field_id"], f["prompt"], f["type"], f["constraint_text"]) for f in self.fields}


def _table(content: bytes, filename: str, required: list[str], problems: list[str], *, may_be_empty: bool = False) -> list[dict[str, str]]:
    """Rows as text, each with its row number in the file under `_row`. Row 1 is the header."""
    if len(content) > MAX_BYTES:
        problems.append(f"{filename}: larger than {MAX_BYTES // 1000} kB")
        return []
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        problems.append(f"{filename}: not a UTF-8 text file")
        return []
    reader = csv.DictReader(io.StringIO(text, newline=""))
    present = list(reader.fieldnames or [])
    if missing := [c for c in required if c not in present]:
        problems.append(f"{filename}: missing column(s) {', '.join(missing)}")
        return []
    rows = [{"_row": str(i), **{k: (v or "").strip() for k, v in raw.items() if k}} for i, raw in enumerate(reader, start=2)]
    if not rows and not may_be_empty:
        problems.append(f"{filename}: the file has no rows")
    return rows


def _bool(row: dict, column: str, filename: str, problems: list[str]) -> bool:
    if row[column] not in ("True", "False"):
        problems.append(f"{filename} row {row['_row']}: {column} must be True or False, not {row[column]!r}")
    return row[column] == "True"


def _positive(row: dict, column: str, filename: str, problems: list[str]) -> int:
    try:
        value = int(row[column])
    except ValueError:
        problems.append(f"{filename} row {row['_row']}: {column} must be a whole number, not {row[column]!r}")
        return 0
    if value <= 0:
        problems.append(f"{filename} row {row['_row']}: {column} must be more than zero, not {value}")
    return value


def _unique(rows: list[dict], key: tuple[str, ...], filename: str, problems: list[str]) -> None:
    first: dict[tuple[str, ...], str] = {}
    for row in rows:
        value = tuple(row[k] for k in key)
        if not all(value):
            problems.append(f"{filename} row {row['_row']}: {' and '.join(key)} must not be empty")
        elif value in first:
            problems.append(f"{filename} row {row['_row']}: {', '.join(value)} is already on row {first[value]} (duplicate key)")
        else:
            first[value] = row["_row"]


def read(files: dict[str, bytes]) -> tuple[Snapshot, list[str]]:
    """The checked update and its problems. With any problem the snapshot must not be used."""
    problems: list[str] = []
    for name, filename in FILES.items():
        if name not in files:
            problems.append(f"{filename}: the file is missing. An update is four files, activated together.")
    if problems:
        return Snapshot(), problems
    master = _table(files["master"], CATEGORY_FILE, CATEGORY_COLUMNS, problems)
    departments = _table(files["departments"], DEPARTMENT_FILE, DEPARTMENT_COLUMNS, problems)
    rules = _table(files["rules"], RULES_FILE, RULE_COLUMNS, problems, may_be_empty=True)
    fields = _table(files["fields"], FIELDS_FILE, FIELD_COLUMNS, problems, may_be_empty=True)
    if problems:
        return Snapshot(), problems

    snap = Snapshot(checksum=hashlib.sha256(b"\0".join(files[name] for name in FILES)).hexdigest())

    _unique(departments, ("department_id",), DEPARTMENT_FILE, problems)
    for row in departments:
        snap.departments.append({c: row[c] for c in DEPARTMENT_COLUMNS} | {b: _bool(row, b, DEPARTMENT_FILE, problems) for b in DEPARTMENT_BOOLS})
    department_ids = {d["department_id"] for d in departments}

    _unique(fields, ("field_id",), FIELDS_FILE, problems)
    for row in fields:
        where = f"{FIELDS_FILE} row {row['_row']}"
        if row["type"] not in FIELD_TYPES:
            problems.append(f"{where}: type {row['type']!r} is not one of {', '.join(FIELD_TYPES)}")
        elif row["type"] == "integer" and row["constraint"] and parse_range(row["constraint"]) is None:
            problems.append(f"{where}: an integer range is written a..b, not {row['constraint']!r}")
        elif row["type"] == "enum" and len(split_fields(row["constraint"])) < 1:
            problems.append(f"{where}: an enum needs its choices, separated by |")
        if not row["prompt"]:
            problems.append(f"{where}: the question text is empty")
        snap.fields.append({"field_id": row["field_id"], "prompt": row["prompt"], "type": row["type"], "constraint_text": row["constraint"]})
    field_ids = {f["field_id"] for f in fields}

    _unique(master, ("category_id",), CATEGORY_FILE, problems)
    for row in master:
        where = f"{CATEGORY_FILE} row {row['_row']} ({row['category_id']})"
        typed: dict[str, Any] = {c: row[c] for c in CATEGORY_COLUMNS}
        for b in sorted(CATEGORY_BOOLS):
            typed[b] = _bool(row, b, CATEGORY_FILE, problems)
        typed["sla_days"] = _positive(row, "sla_days", CATEGORY_FILE, problems)
        if row["default_priority"] not in PRIORITIES:
            problems.append(f"{where}: default_priority {row['default_priority']!r} is not allowed")
        if row["responsible_department_id"] not in department_ids:
            problems.append(f"{where}: department {row['responsible_department_id']!r} is not in {DEPARTMENT_FILE} (broken reference)")
        typed["required_fields"] = "|".join(split_fields(row.get("required_fields")))
        for field_id in split_fields(row.get("required_fields")):
            if field_id not in field_ids:
                problems.append(f"{where}: required field {field_id!r} is not defined in {FIELDS_FILE} (unknown field)")
        typed["evidence_mode"] = row.get("evidence_mode") or None
        if typed["evidence_mode"] and typed["evidence_mode"] not in EVIDENCE_MODES:
            problems.append(f"{where}: evidence_mode {typed['evidence_mode']!r} is not one of {', '.join(EVIDENCE_MODES)}")
        typed["escalation_hours"] = row.get("escalation_hours") or None
        if typed["escalation_hours"] and parse_escalation_hours(typed["escalation_hours"]) is None:
            problems.append(f"{where}: escalation_hours is two positive whole numbers written a|b, not {typed['escalation_hours']!r}")
        if (typed["sensitive"] or typed["identity_hiding"]) and typed["auto_resolution_allowed"]:
            problems.append(f"{where}: a protected category (sensitive or identity hidden) may not allow automatic resolution (unsafe closure)")
        snap.categories.append(typed)
    category_ids = {c["category_id"] for c in master}

    _unique(rules, ("category_id", "taluka"), RULES_FILE, problems)
    for row in rules:
        where = f"{RULES_FILE} row {row['_row']}"
        if row["category_id"] and row["category_id"] not in category_ids:
            problems.append(f"{where}: category {row['category_id']!r} is not in {CATEGORY_FILE} (broken reference)")
        if row["department_id"] not in department_ids:
            problems.append(f"{where}: department {row['department_id']!r} is not in {DEPARTMENT_FILE} (broken reference)")
        snap.rules.append({
            "category_id": row["category_id"], "taluka": row["taluka"], "department_id": row["department_id"],
            "sla_days": _positive(row, "sla_days", RULES_FILE, problems), "require_review": _bool(row, "require_review", RULES_FILE, problems),
        })
    return snap, problems


def folder_files(folder: Path, master: Path | None = None) -> dict[str, bytes]:
    """The four files of a version folder. `master` replaces the category master, for the organisers' bad-file tests."""
    out = {name: (folder / filename).read_bytes() for name, filename in FILES.items() if (folder / filename).is_file()}
    if master is not None:
        out["master"] = master.read_bytes()
    return out


def original_files(data_dir: Path) -> dict[str, bytes]:
    """The three original files as an update: the master and the directory as they are, with no local rule and no extra question."""
    return {
        "master": (data_dir / CATEGORY_FILE).read_bytes(), "departments": (data_dir / DEPARTMENT_FILE).read_bytes(),
        "rules": (",".join(RULE_COLUMNS) + "\r\n").encode(), "fields": (",".join(FIELD_COLUMNS) + "\r\n").encode(),
    }

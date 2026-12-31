"""Runs the organisers' policy test rows through the policy logic, with no database and no AI call.

    python scripts/policy_batch_check.py <folder with V2, V3, V4> [--out results.csv]

Each version folder holds its four policy files and a policy_cases.csv. The test rows are read here and nowhere
else: they are never loaded as policy or as history. For every row this prints nothing; it counts, and shows a
few examples: the department, the due date, whether a person must review it, whether the identity is protected,
which answers are missing or invalid, the evidence asked for and the escalation hours."""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.services import policy_snapshot  # noqa: E402
from app.services.policy import check_answers, due, effective  # noqa: E402

COLUMNS = ["test_id", "state", "submitted_on", "category_id", "taluka", "department_id", "sla_days", "due_on", "review_required",
           "identity_protected", "local_rule", "missing", "invalid", "evidence_mode", "escalation_hours"]


def run(folder: Path) -> tuple[list[dict], list[str]]:
    snap, problems = policy_snapshot.read(policy_snapshot.folder_files(folder))
    if problems:
        return [], problems
    categories = {c["category_id"]: SimpleNamespace(**c) for c in snap.categories}
    rules = {(r["category_id"], r["taluka"]): SimpleNamespace(**r) for r in snap.rules}
    defs = snap.field_defs()
    out = []
    with (folder / "policy_cases.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            now = effective(categories[row["category_id"]], rules.get((row["category_id"], row["taluka"])))
            try:
                answers = json.loads(row["answers_json"] or "{}")
            except json.JSONDecodeError:
                answers = None  # nothing usable: every required field needs a follow-up
            open_fields = check_answers(now.required_fields, defs, answers)
            submitted = dt.datetime.fromisoformat(row["submitted_on"])
            out.append({
                "test_id": row["test_id"], "state": row["state"], "submitted_on": row["submitted_on"], "category_id": row["category_id"],
                "taluka": row["taluka"], "department_id": now.department_id, "sla_days": now.sla_days,
                "due_on": due(submitted, now.sla_days).date().isoformat(), "review_required": now.review_required,
                "identity_protected": now.identity_protected, "local_rule": now.local_rule,
                "missing": "|".join(f for f, p in open_fields.items() if p == "missing"),
                "invalid": "|".join(f for f, p in open_fields.items() if p == "invalid"),
                "evidence_mode": now.evidence_mode or "original rules", "escalation_hours": "|".join(map(str, now.escalation_hours)),
            })
    return out, []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, help="write every row's result to this CSV")
    parser.add_argument("--query", default="C001,Nanded", help="category,taluka to follow across the versions")
    args = parser.parse_args()
    category, taluka = args.query.split(",")
    everything: list[dict] = []
    for folder in sorted(p for p in args.folder.iterdir() if p.is_dir() and (p / "policy_cases.csv").is_file()):
        rows, problems = run(folder)
        if problems:
            print(f"{folder.name}: refused - {problems[0]}")
            continue
        everything += rows
        n = len(rows)
        count = lambda test: sum(1 for r in rows if test(r))  # noqa: E731
        print(f"{folder.name}: {n} rows | NEW {count(lambda r: r['state'] == 'NEW')} OPEN {count(lambda r: r['state'] == 'OPEN')}"
              f" | local rule {count(lambda r: r['local_rule'])} | review {count(lambda r: r['review_required'])}"
              f" | identity protected {count(lambda r: r['identity_protected'])} | need follow-up {count(lambda r: r['missing'] or r['invalid'])}"
              f" (missing {count(lambda r: r['missing'])}, invalid {count(lambda r: r['invalid'])})")
        print("   evidence:", dict(collections.Counter(r["evidence_mode"] for r in rows)), "| escalation hours:", dict(collections.Counter(r["escalation_hours"] for r in rows)))
        same = next((r for r in rows if r["category_id"] == category and r["taluka"] == taluka), None)
        if same:
            print(f"   {category} in {taluka}: department {same['department_id']}, {same['sla_days']} days, review {same['review_required']},"
                  f" evidence {same['evidence_mode']}, escalation {same['escalation_hours']}")
    if args.out and everything:
        with args.out.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(everything)
        print(f"wrote {len(everything)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

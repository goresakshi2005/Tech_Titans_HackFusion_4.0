"""Scores the system on complaints it has never seen (docs/DECISIONS.md #162).

Runs every complaint in apps/api/app/seed/unseen_scenarios.json through the real intake, classifier and policy
gate, compares each outcome with the expected one and writes docs/UNSEEN_REPORT.md. No ticket is created and no
row is written. It makes about two AI calls per complaint. Run from apps/api with the database up:

    python ../../scripts/score_unseen.py              # all of them
    python ../../scripts/score_unseen.py --only G,H   # some groups or ids; prints, does not write the report
    python ../../scripts/score_unseen.py --check      # only check the scenario file; no AI call"""
import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.db.models import Category, History  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services import unseen  # noqa: E402

REPORT = ROOT / "docs" / "UNSEEN_REPORT.md"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="", help="comma-separated group letters or scenario ids")
    parser.add_argument("--check", action="store_true", help="check the scenario file and stop")
    parser.add_argument("--delay", type=float, default=0.0, help="seconds to wait between complaints")
    parser.add_argument("--save", type=Path, help="also write the raw outcomes to this JSON file")
    args = parser.parse_args()

    data = unseen.load()
    with SessionLocal() as db:
        wrong = unseen.problems(data, set(db.scalars(select(Category.category_id))),
                                set(db.scalars(select(History.broad_location_taluka).distinct())))
    if wrong:
        print("The scenario file has problems:", *wrong, sep="\n  ")
        return 2
    print(f"scenario file ok: {len(data['scenarios'])} complaints in {len(data['groups'])} groups")
    if args.check:
        return 0

    wanted = [w.strip() for w in args.only.split(",") if w.strip()]
    chosen = [s for s in data["scenarios"] if not wanted or s["id"] in wanted or s["id"][0] in wanted]
    results = []
    for n, scenario in enumerate(chosen, start=1):
        with SessionLocal() as db:
            outcome = unseen.run_scenario(db, scenario)
        verdict = unseen.judge(scenario["expect"], outcome)
        results.append({"id": scenario["id"], "outcome": outcome, "verdict": verdict})
        failed = [c for c, v in verdict.items() if v is False]
        print(f"[{n}/{len(chosen)}] {scenario['id']} lane={outcome['route'] or '-'} category={outcome['category'] or '-'} "
              f"{'FAILED ' + ','.join(failed) if failed else 'AI FAILED ' + ','.join(outcome['errors']) if outcome['errors'] else 'ok'}",
              flush=True)
        time.sleep(args.delay)

    total = unseen.summarise(data, results)
    print(json.dumps({k: total[k] for k in ("scenarios", "all_passed", "no_answer", "checks", "routine")}, indent=1))
    if args.save:
        args.save.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    if wanted:
        print("part of the set was run: the report was not written")
        return 0
    when = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
    REPORT.write_text(unseen.render(data, results, model=settings.llm_model, when=when), encoding="utf-8", newline="\n")
    print(f"wrote {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

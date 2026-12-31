"""Start the demo again from an empty desk (docs/DECISIONS.md #170).

Removes every complaint and everything recorded about them (citizens, chats, incidents, work orders, messages,
escalations, the audit log, photos). Keeps the organisers' data: categories, departments, past cases, statistics,
and the scorecard runs. It cannot be undone. Run from apps/api with the database up:

    python ../../scripts/reset_demo.py                 # only shows what would be removed
    python ../../scripts/reset_demo.py --yes           # removes it
    python ../../scripts/reset_demo.py --yes --scorecard   # also removes the scorecard runs

Not removed, because they live outside this database: traces already sent to Langfuse, emails in the n8n demo
inbox, and what a browser remembers (clear the site data, or the citizen app will show an unknown id)."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))
from app.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services import demo_reset  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--yes", action="store_true", help="really remove the data")
    parser.add_argument("--scorecard", action="store_true", help="also remove the scorecard runs")
    args = parser.parse_args()
    if not settings.DEMO_MODE:
        print("DEMO_MODE is off: this is not a demo database, nothing was done.")
        return 2
    with SessionLocal() as db:
        plan = demo_reset.plan(db, keep_scorecard=not args.scorecard)
        print(json.dumps(plan, indent=1))
        if not args.yes:
            print(f"\nNothing was removed. To remove these rows from {plan['database']}, run again with --yes.")
            return 0
        done = demo_reset.reset(db, keep_scorecard=not args.scorecard)
    left = {name: n for name, n in done["after"].items() if n}
    print(f"\nRemoved. Photo files deleted: {done['photo_files']}. Left in the removed tables: {left} (the one audit row says the reset happened).")
    print("The next complaint will be NVR-000001. Restart the API if it is running, and clear the browser's site data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

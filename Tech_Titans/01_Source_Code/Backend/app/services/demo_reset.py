"""Start the demo again from an empty desk (docs/DECISIONS.md #170).

Removes everything the system collected while running: complaints, citizens, chats, incidents, work orders,
messages, escalations, the audit log and the photos. Keeps what the organisers supplied and what is computed from
it: categories, departments, past cases with their embeddings, and the statistics. Only for a demo database:
`scripts/reset_demo.py` is the one caller, and it shows this plan and asks before anything is removed."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Attachment, Base
from app.seed.load_csvs import load_all
from app.services.audit import write_audit

# The organisers' three files, and the statistics computed from the history. Never removed.
KEPT = ("categories", "departments", "history", "category_stats")
SCORECARD = "eval_runs"  # a scorecard run takes minutes with the real AI, so it is kept unless asked otherwise


def tables(keep_scorecard: bool = True) -> list[str]:
    """Every table of the app except the kept ones, taken from the models so that a new table is not forgotten."""
    kept = set(KEPT) | ({SCORECARD} if keep_scorecard else set())
    return [t.name for t in Base.metadata.sorted_tables if t.name not in kept]


def _photos(db: Session) -> list[Path]:
    folder = Path(settings.UPLOAD_DIR)
    # Only files this database knows about; `.name` so a stored value can never point outside the folder.
    return [folder / Path(name).name for name in db.scalars(select(Attachment.file_name))]


def plan(db: Session, keep_scorecard: bool = True) -> dict:
    """What a reset would remove and keep. Reads only."""
    count = lambda name: db.scalar(text(f'SELECT count(*) FROM "{name}"'))  # noqa: E731 - names come from the models
    return {
        "database": f"{db.get_bind().url.host}/{db.get_bind().url.database}",
        "remove": {name: count(name) for name in tables(keep_scorecard)},
        "photo_files": sum(p.is_file() for p in _photos(db)),
        "keep": {name: count(name) for name in (*KEPT, *((SCORECARD,) if keep_scorecard else ()))},
    }


def reset(db: Session, keep_scorecard: bool = True) -> dict:
    """Removes the rows in one transaction, then the photo files, then reloads the three data files so the category
    policy is the one on disk again. Ticket numbers start again at NVR-000001."""
    if not settings.DEMO_MODE:
        raise RuntimeError("DEMO_MODE is off: this database is not a demo")
    before = plan(db, keep_scorecard)
    photos = _photos(db)
    names = ", ".join(f'"{name}"' for name in tables(keep_scorecard))
    # No CASCADE: if a kept table ever pointed at a removed one, this fails instead of emptying it too.
    db.execute(text(f"TRUNCATE {names} RESTART IDENTITY"))
    db.execute(text("ALTER SEQUENCE ticket_id_seq RESTART"))
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id="operator", step="officer:demo_reset", action="demo_reset",
        output={"removed": before["remove"], "photo_files": before["photo_files"]},
        reason="Demo only: all complaints and their records were removed to start the demo again.",
    )
    db.commit()
    removed_files = 0
    for path in photos:  # after the commit: a failed transaction must not leave rows without their files
        if path.is_file():
            path.unlink()
            removed_files += 1
    load_all(db, settings.DATA_DIR)
    return {**before, "photo_files": removed_files, "after": plan(db, keep_scorecard)["remove"]}

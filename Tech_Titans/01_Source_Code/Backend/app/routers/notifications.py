"""The officer's bell: what happened that an officer should know about (docs/DECISIONS.md #193)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.routers.review import require_officer
from app.services import officer_notifications

router = APIRouter(prefix="/api/notifications", tags=["notifications"], dependencies=[Depends(require_officer)])


@router.get("")
def notifications(seen: int = Query(default=0, ge=0), limit: int = Query(default=30, ge=1, le=100), db: Session = Depends(get_db)) -> dict:
    """The newest lines for the bell. `seen` is the id of the newest line this browser has shown; `unread` counts
    the lines after it. What was read is kept by the browser, so one officer reading does not hide a line from
    another. A line carries no name, phone number or complaint text, and no place for a protected complaint."""
    return officer_notifications.feed(db, seen, limit)

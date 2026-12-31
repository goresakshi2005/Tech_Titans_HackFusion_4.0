"""The officer's bell (docs/DECISIONS.md #193): what happened that an officer should know about.

A row is written where the event happens, in the caller's transaction, and holds the kind and the ticket only. The
words are made here when the list is read, from the kind and the ticket's category and place, so the table and the
list never hold a name, a phone number or the complaint's text. A protected complaint shows no place."""
from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import ESCALATION_NOTICE, Category, OfficerNotification, Ticket

# kind -> (importance, words). `{level}` is the escalation level the row carries.
KINDS: dict[str, tuple[str, str]] = {
    "needs_decision": ("normal", "New complaint needs your decision"),
    "injection": ("normal", "New complaint needs your decision: an instruction aimed at the system was blocked"),
    "dispute": ("high", "The citizen says it is not solved"),
    "escalated": ("high", "Deadline missed: escalated to level {level}"),
    "intervention": ("high", "Flagged for human intervention at the last level"),
    "handoff_loop": ("high", "A task was passed back and forth: it needs your decision"),
    "photo_review": ("normal", "A photo of the finished work waits for your review"),
    "work_done": ("normal", "The department finished the work: propose the resolution"),
    "no_reply": ("normal", "No reply from the citizen: a person should try to reach them"),
    "confirmed": ("low", "The citizen confirmed it is fixed"),
}


def for_status_change(ticket: Ticket, old_status: str, new_status: str, actor_type: str) -> str | None:
    """The kind of line a status change earns, if any. An officer's own action is not news to officers."""
    if new_status == "REOPENED":
        return "dispute"
    if new_status == "CLOSED" and actor_type == "CITIZEN":
        return "confirmed"
    # The AI hands a ticket to a person. After a dispute the "not solved" line already says so.
    if new_status == "UNDER_REVIEW" and actor_type == "AI_SYSTEM" and old_status != "REOPENED":
        blocked = old_status == "SUBMITTED" and "R8_PROMPT_INJECTION" in (ticket.gate_rule_ids or [])
        return "injection" if blocked else "needs_decision"
    return None


def add(db: Session, ticket_id: str, kind: str, **extra: object) -> None:
    db.add(OfficerNotification(ticket_id=ticket_id, kind=kind, extra=extra))


def feed(db: Session, seen: int = 0, limit: int = 30) -> dict:
    """The newest lines, and how many are newer than the last one this browser has seen."""
    rows = db.execute(
        select(OfficerNotification, Ticket, Category)
        .join(Ticket, Ticket.ticket_id == OfficerNotification.ticket_id)
        .outerjoin(Category, Category.category_id == Ticket.category_id)
        .where(OfficerNotification.kind.in_(KINDS))
        .order_by(OfficerNotification.ts.desc(), OfficerNotification.id.desc()).limit(limit)
    ).all()
    items = []
    for note, ticket, category in rows:
        level, words = KINDS[note.kind]
        # No category yet may still turn out to be a sensitive one, so its place is hidden too.
        protected = ticket.identity_protected or category is None or category.sensitive or category.identity_hiding
        place = None if protected else ", ".join(part for part in (ticket.locality, ticket.taluka) if part) or None
        items.append({
            "id": note.id, "kind": note.kind, "level": level, "title": words.format(level=note.extra.get("level", "")).strip(),
            "ticket_id": note.ticket_id, "category": category.subcategory if category else "Not classified", "place": place,
            "ts": note.ts.isoformat(),
        })
    unread = db.scalar(select(func.count()).select_from(OfficerNotification).where(OfficerNotification.id > seen, OfficerNotification.kind.in_(KINDS)))
    return {"items": items, "unread": unread, "latest_id": db.scalar(select(func.max(OfficerNotification.id))) or 0}


# What a department's "completed" report says when a person must take it from here (`department_event`).
_WORK_DONE = ("%required task(s) are still open%", "%waits for a reviewer%", "%No photo of the finished work%", "%An officer must now propose%")

_PAST_EVENTS = f"""
    SELECT h.ticket_id,
           CASE WHEN h.to_status = 'REOPENED' THEN 'dispute'
                WHEN h.to_status = 'CLOSED' THEN 'confirmed'
                WHEN h.from_status = 'SUBMITTED' AND 'R8_PROMPT_INJECTION' = ANY(t.gate_rule_ids) THEN 'injection'
                ELSE 'needs_decision' END AS kind,
           '{{}}'::jsonb AS extra, h.ts
      FROM status_history h JOIN tickets t ON t.ticket_id = h.ticket_id
     WHERE h.to_status = 'REOPENED'
        OR (h.to_status = 'CLOSED' AND h.actor_type = 'CITIZEN')
        OR (h.to_status = 'UNDER_REVIEW' AND h.actor_type = 'AI_SYSTEM' AND h.from_status IS DISTINCT FROM 'REOPENED')
    UNION ALL
    SELECT e.ticket_id, CASE e.kind {" ".join(f"WHEN '{old}' THEN '{new}'" for old, new in ESCALATION_NOTICE.items())} END,
           jsonb_build_object('level', e.level), e.ts
      FROM escalations e
     WHERE e.ticket_id IS NOT NULL AND e.kind IN ({", ".join(f"'{old}'" for old in ESCALATION_NOTICE)})
    UNION ALL
    SELECT a.ticket_id, 'work_done', '{{}}'::jsonb, a.ts
      FROM audit_log a
     WHERE a.ticket_id IS NOT NULL AND a.action = 'department_completed' AND a.reason NOT LIKE '%Reported together with%' AND ({" OR ".join(f"a.reason LIKE '{like}'" for like in _WORK_DONE)})
"""


def backfill(db: Session, limit: int = 30) -> int:
    """Lines for what happened before the bell existed, made from the records that were already kept: status
    changes, alerts and department reports. Only the newest `limit` events, which is what the list shows, each
    with the time it really happened. Safe on every start: an event that already has its line is skipped, because
    a line written with its event carries the same transaction time."""
    added = db.execute(text(f"""
        INSERT INTO officer_notifications (ticket_id, kind, extra, ts)
        SELECT p.ticket_id, p.kind, p.extra, p.ts
          FROM (SELECT * FROM ({_PAST_EVENTS}) events ORDER BY ts DESC LIMIT :limit) p
         WHERE NOT EXISTS (SELECT 1 FROM officer_notifications n WHERE n.ticket_id = p.ticket_id AND n.kind = p.kind AND n.ts = p.ts)
         ORDER BY p.ts
    """), {"limit": limit}).rowcount
    db.commit()
    return added

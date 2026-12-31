"""The officer's bell (docs/DECISIONS.md #193): what earns a line, what a line may show, and how "unread" is counted."""
from __future__ import annotations

import json

from sqlalchemy import text

from app.db.models import Escalation
from app.services import officer_notifications
from tests.test_graph import CHILD, OFFICER, category, draft


def feed(client, **params) -> dict:
    r = client.get("/api/notifications", params=params, headers=OFFICER)
    assert r.status_code == 200
    return r.json()


def lines(client, t) -> list[dict]:
    """This ticket's lines, oldest first."""
    return [n for n in reversed(feed(client, limit=100)["items"]) if n["ticket_id"] == t.id]


def test_only_a_complaint_that_needs_a_person_rings_the_bell(client, file_ticket):
    routine = file_ticket(draft(), category("C001"))
    assert routine.packet()["route"] == "auto" and lines(client, routine) == []
    unsure = file_ticket(draft(), category("C001", 0.5))
    assert unsure.packet()["route"] == "human"
    [line] = lines(client, unsure)
    assert line["kind"] == "needs_decision" and line["level"] == "normal" and line["title"] == "New complaint needs your decision"
    assert line["place"] == "Vazirabad, Nanded" and line["category"] and line["ts"]


def test_a_line_never_carries_personal_details(client, file_ticket):
    t = file_ticket(draft(**CHILD), category("C018", 0.96), display_name="Sunita Pawar", phone="9123456780")
    [line] = lines(client, t)
    assert line["kind"] == "needs_decision" and line["place"] is None  # a protected complaint shows no place
    assert set(line) == {"id", "kind", "level", "title", "ticket_id", "category", "place", "ts"}
    whole = json.dumps(feed(client, limit=100))
    for private in ("Sunita", "9123456780", "dhaba", "Bhokar bus stand", "Ramesh", "9876543210"):
        assert private not in whole


def test_a_dispute_and_a_confirmation_each_get_a_line(client, file_ticket):
    t = file_ticket(draft(), category("C001"))
    assert t.act("resolve", resolution_text="Filled and rolled.").status_code == 200
    assert lines(client, t) == []  # the officer's own action is not news
    assert t.dispute().status_code == 200
    [line] = lines(client, t)  # one line: the re-run that hands it back to an officer adds no second one
    assert line["kind"] == "dispute" and line["level"] == "high" and "not solved" in line["title"]
    assert t.act("resolve", resolution_text="Filled again, with tar.").status_code == 200
    assert t.confirm().status_code == 200
    assert [n["kind"] for n in lines(client, t)] == ["dispute", "confirmed"]
    assert lines(client, t)[-1]["level"] == "low"


def test_work_done_reaches_the_officer_when_a_person_must_resolve(client, file_ticket):
    t = file_ticket(draft(), category("C001", 0.5))
    assert t.act("approve_assignment").status_code == 200
    assert t.department_completes().status_code == 200
    assert [n["kind"] for n in lines(client, t)] == ["needs_decision", "work_done"]
    # In the automatic lane, with the photo, the AI proposes the resolution itself: nothing for an officer to do.
    routine = file_ticket(draft(), category("C001"))
    assert routine.department_completes().status_code == 200
    assert routine.packet()["status"] == "RESOLVED_PENDING_CONFIRMATION" and lines(client, routine) == []


def test_every_alert_row_rings_the_bell_except_the_officers_own(client, file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    for kind in ("sla_missed", "officer", "dispute", "recurrence", "no_reply", "handoff_loop", "evidence_review"):
        db.add(Escalation(ticket_id=t.id, kind=kind, reason="test", level=2))
    db.commit()
    got = lines(client, t)
    assert [n["kind"] for n in got] == ["escalated", "no_reply", "handoff_loop", "photo_review"]
    assert got[0]["title"] == "Deadline missed: escalated to level 2" and got[0]["level"] == "high"


def test_unread_is_counted_from_what_this_browser_has_seen(client, file_ticket):
    before = feed(client)["latest_id"]
    file_ticket(draft(), category("C001", 0.5))
    file_ticket(draft(), category("C001", 0.5))
    now = feed(client, seen=before)
    assert now["unread"] == 2 and now["latest_id"] > before and now["items"][0]["id"] == now["latest_id"]
    assert feed(client, seen=now["latest_id"])["unread"] == 0
    assert len(feed(client, limit=1)["items"]) == 1


def test_the_bell_is_for_officers_only(client):
    assert client.get("/api/notifications").status_code == 401
    assert client.get("/api/notifications", headers={"X-Citizen-Id": "00000000-0000-0000-0000-000000000000"}).status_code == 401


def test_past_events_get_their_lines_once_with_their_own_time(client, file_ticket, db):
    """What happened before the bell existed is shown too, built from the records that were already kept."""
    t = file_ticket(draft(), category("C001", 0.5))
    t.act("approve_assignment")
    t.department_completes()
    t.act("resolve", proof=False, resolution_text="Filled and rolled.")
    t.dispute()
    db.add(Escalation(ticket_id=t.id, kind="sla_missed", reason="test", level=1))
    db.add(Escalation(ticket_id=t.id, kind="officer", reason="test", level=2))
    db.commit()
    written_live = [(n["kind"], n["ts"]) for n in lines(client, t)]
    assert [k for k, _ in written_live] == ["needs_decision", "work_done", "dispute", "escalated"]
    assert officer_notifications.backfill(db) == 0  # every event already has its line: nothing is added twice
    db.execute(text("DELETE FROM officer_notifications"))  # as if these had happened before the bell existed
    db.commit()
    assert officer_notifications.backfill(db, limit=1000) >= 4  # this ticket's four, and other tests' tickets
    assert [(n["kind"], n["ts"]) for n in lines(client, t)] == written_live  # same lines, at the time they happened
    assert lines(client, t)[-1]["title"] == "Deadline missed: escalated to level 1"
    assert officer_notifications.backfill(db, limit=1000) == 0
    # only as many as the list shows, the newest ones
    db.execute(text("DELETE FROM officer_notifications"))
    db.commit()
    assert officer_notifications.backfill(db, limit=2) == 2
    assert [n["kind"] for n in lines(client, t)] == ["dispute", "escalated"]

"""Extension 6: recurring hotspots and possible root causes (docs/DECISIONS.md #184). Several reports of one leak are
one incident. Separate leaks months apart, each after a repair, are a returning problem: only that suggests a cause
the repairs did not reach, and only that proposes a preventive inspection, for an officer to review."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select, text

from app.db.models import Insight, Ticket
from app.services.insights import run_insights
from tests.test_graph import CHILD, OFFICER, category, draft

LEAK = "C005"


def recurring(client):
    return client.get("/api/sla/recurring", headers=OFFICER).json()


def at(found, key, locality):
    return next((p for p in found[key] if p["locality"] == locality), None)


def leak(file_ticket, db, locality, filed_days_ago, repaired_days_ago=None, category_id=LEAK, **more):
    """A complaint filed some days ago and, if a repair is given, closed that many days ago."""
    t = file_ticket(draft(locality=locality, **more), category(category_id))
    now = dt.datetime.now(dt.UTC)
    db.execute(text("UPDATE tickets SET created_at = :c, incident_id = NULL WHERE ticket_id = :t"), {"c": now - dt.timedelta(days=filed_days_ago), "t": t.id})
    if repaired_days_ago is not None:
        db.execute(text("UPDATE tickets SET status = 'CLOSED', closed_at = :d, resolved_at = :d WHERE ticket_id = :t"), {"d": now - dt.timedelta(days=repaired_days_ago), "t": t.id})
    db.commit()
    return t


def test_several_reports_of_one_leak_are_one_incident_not_a_returning_problem(file_ticket, db, client):
    tickets = [leak(file_ticket, db, "Shastri Nagar", 2), leak(file_ticket, db, "Shastri Nagar", 1), leak(file_ticket, db, "Shastri Nagar", 1), leak(file_ticket, db, "Shastri Nagar", 0)]
    found = recurring(client)
    assert at(found, "recurring", "Shastri Nagar") is None
    one = at(found, "one_incident", "Shastri Nagar")
    assert one["pattern"] == "one_incident" and one["reports"] == 4 and one["episode_count"] == 1
    assert [c["id"] for c in one["episodes"][0]["cases"]] == [t.id for t in tickets]
    assert "one event" in one["why"][1] and "not that the problem returns" in one["why"][1]
    assert "proposal" not in one  # nothing to inspect yet


def test_separate_leaks_months_apart_each_after_a_repair_are_a_returning_problem(file_ticket, db, client):
    first = leak(file_ticket, db, "Ganesh Nagar", 300, 290)
    second = leak(file_ticket, db, "Ganesh Nagar", 170, 160)
    third = leak(file_ticket, db, "Ganesh Nagar", 40, 35)
    fourth = leak(file_ticket, db, "Ganesh Nagar", 1)
    road = leak(file_ticket, db, "Ganesh Nagar", 150, 140, category_id="C001")  # ten days after the second repair
    p = at(recurring(client), "recurring", "Ganesh Nagar")
    assert p["pattern"] == "recurring" and p["category_id"] == LEAK
    assert p["episode_count"] == 4 and p["returns"] == 3 and p["gaps_days"] == [120, 120, 34]
    # The case IDs, dates and place of every episode are cited.
    assert [[c["id"] for c in e["cases"]] for e in p["episodes"]] == [[first.id], [second.id], [third.id], [fourth.id]]
    assert all(e["started"] and c["filed"] and c["locality"] == "Ganesh Nagar" for e in p["episodes"] for c in e["cases"])
    assert p["episodes"][0]["repaired"] and p["episodes"][3]["repaired"] is None and p["episodes"][1]["days_after_previous_repair"] == 120
    assert "came back after a recorded repair" in p["why"][1] and "symptom" in p["why"][2]
    # Another kind of complaint soon after a repair is cited beside it, not claimed as the cause.
    assert [(f["case_id"], f["days_after_repair"]) for f in p["followed_by"]] == [(road.id, 10)]
    # The uncertainty is spelled out, and the proposal is an inspection for a person to review.
    said = " ".join(p["uncertainty"])
    assert "small number" in said and "broad area" in said
    assert p["proposal"].startswith("Preventive inspection, for an officer to review") and p["department"] and p["inspection_case"] is None
    assert at(recurring(client), "one_incident", "Ganesh Nagar") is None


def test_many_reports_inside_one_episode_do_not_add_episodes(file_ticket, db, client):
    leak(file_ticket, db, "Hanuman Peth", 200, 190)
    leak(file_ticket, db, "Hanuman Peth", 100, 90)
    for days in (3, 2, 2, 1):  # the third leak, reported by four people
        leak(file_ticket, db, "Hanuman Peth", days)
    p = at(recurring(client), "recurring", "Hanuman Peth")
    assert p["episode_count"] == 3 and [e["reports"] for e in p["episodes"]] == [1, 1, 4] and p["returns"] == 2


def test_two_episodes_are_not_yet_a_pattern_and_an_unrepaired_one_is_not_a_return(file_ticket, db, client):
    leak(file_ticket, db, "Azad Chowk", 200, 190)
    leak(file_ticket, db, "Azad Chowk", 20)
    assert at(recurring(client), "recurring", "Azad Chowk") is None
    # Three episodes, but nothing was ever recorded as repaired: nobody can say it "came back after a repair".
    for days in (400, 250, 100):
        leak(file_ticket, db, "Nehru Colony", days)
    assert at(recurring(client), "recurring", "Nehru Colony") is None


def test_protected_complaints_are_never_grouped(file_ticket, db, client):
    for filed, repaired in ((300, 290), (170, 160), (40, 35)):
        leak(file_ticket, db, "Bhokar bus stand", filed, repaired, category_id="C018", **{k: v for k, v in CHILD.items() if k != "locality"})
    found = recurring(client)
    assert at(found, "recurring", "Bhokar bus stand") is None and at(found, "one_incident", "Bhokar bus stand") is None


def test_an_officer_can_turn_the_proposal_into_one_inspection_case(file_ticket, db, client):
    tickets = [leak(file_ticket, db, "Tilak Nagar", 300, 290), leak(file_ticket, db, "Tilak Nagar", 170, 160), leak(file_ticket, db, "Tilak Nagar", 40, 35)]
    body = {"category_id": LEAK, "taluka": "Nanded", "locality": "Tilak Nagar"}
    assert client.post("/api/sla/recurring/inspection", json=body).status_code == 401
    made = client.post("/api/sla/recurring/inspection", json=body, headers=OFFICER)
    assert made.status_code == 201
    case = db.get(Ticket, made.json()["ticket_id"])
    # It runs the normal pipeline like any coordination case: with the coordination cell, open, for officers to act on.
    assert case.category_id == "C029" and case.citizen_id is None and case.status == "ASSIGNED"
    for t in tickets:
        assert t.id in case.raw_input
    assert "Preventive inspection proposed" in case.raw_input and "Not certain:" in case.raw_input
    assert at(recurring(client), "recurring", "Tilak Nagar")["inspection_case"] == case.ticket_id
    again = client.post("/api/sla/recurring/inspection", json=body, headers=OFFICER)
    assert again.status_code == 409 and case.ticket_id in again.text  # one case, not two
    assert client.post("/api/sla/recurring/inspection", json=body | {"locality": "Nowhere"}, headers=OFFICER).status_code == 409
    assert [db.get(Ticket, t.id).status for t in tickets] == ["CLOSED"] * 3  # the earlier complaints are untouched


def test_the_officer_is_told_once_per_new_episode(file_ticket, db, client):
    for filed, repaired in ((300, 290), (170, 160), (200, 195)):  # three old episodes: nothing new to tell
        leak(file_ticket, db, "Old Mondha", filed, repaired)
    for filed, repaired in ((300, 290), (170, 160), (20, 15)):
        leak(file_ticket, db, "Vivek Nagar", filed, repaired)
    count = lambda: db.scalar(select(func.count()).select_from(Insight).where(Insight.kind == "root_cause", Insight.scope["locality"].astext == "Vivek Nagar"))  # noqa: E731
    run_insights()
    assert count() == 1
    assert db.scalar(select(func.count()).select_from(Insight).where(Insight.kind == "root_cause", Insight.scope["locality"].astext == "Old Mondha")) == 0
    note = db.scalar(select(Insight).where(Insight.kind == "root_cause", Insight.scope["locality"].astext == "Vivek Nagar"))
    assert note.title.startswith("Keeps returning:") and "Vivek Nagar" in note.title
    assert "preventive inspection is proposed for your review" in note.body and "Not certain" in note.body and len(note.scope["cases"]) == 3
    run_insights()
    assert count() == 1  # not again for the same episodes
    leak(file_ticket, db, "Vivek Nagar", 1)
    run_insights()
    assert count() == 2  # it came back once more

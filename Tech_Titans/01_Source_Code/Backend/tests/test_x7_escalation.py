"""Extension 7: reopening and escalating missed deadlines (docs/DECISIONS.md #180). A dispute or a missed deadline moves
the complaint up one level, from the duty officer to the supervisor and then to the senior officer. Each level has its
own time; the complaint's age, its own deadline and every earlier deadline are kept."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from sqlalchemy import func, select, text

from app.db.models import Escalation, Ticket
from app.services.sla_predictor import missed_deadline, run_predictor
from app.tools import registry
from tests.test_dispute import proposed  # noqa: F401 - a fixture
from tests.test_graph import OFFICER, category, draft

NOW = dt.datetime(2026, 12, 29, 12, tzinfo=dt.UTC)
HOUR = dt.timedelta(hours=1)


def ticket(level, due=None, level_due=None, flagged=None):
    return SimpleNamespace(escalation_level=level, due_at=due, level_due_at=level_due, intervention_at=flagged)


def test_which_deadline_counts_at_each_level():
    assert missed_deadline(ticket(0, due=NOW + HOUR), NOW) is None
    assert missed_deadline(ticket(0, due=NOW - HOUR), NOW) == NOW - HOUR
    # Above the duty officer only the level's own time counts, however old the complaint's deadline is.
    assert missed_deadline(ticket(1, due=NOW - 90 * HOUR, level_due=NOW + HOUR), NOW) is None
    assert missed_deadline(ticket(1, due=NOW - 90 * HOUR, level_due=NOW - HOUR), NOW) == NOW - HOUR
    assert missed_deadline(ticket(2, level_due=NOW - HOUR), NOW) == NOW - HOUR
    assert missed_deadline(ticket(2, level_due=NOW - HOUR, flagged=NOW), NOW) is None  # flagged once, then left to people


def test_hours_come_from_the_category_or_the_default():
    with_hours, without = SimpleNamespace(escalation_hours="12|6"), SimpleNamespace(escalation_hours=None)
    assert [registry.level_hours(with_hours, level) for level in (1, 2)] == [12, 6]
    assert [registry.level_hours(c, level) for c in (without, None) for level in (1, 2)] == [24, 12, 24, 12]


def backdate(client, t, hours):
    """The demo's clock: the complaint, its deadline and the present level's time all move into the past."""
    assert client.post("/api/admin/simulate/backdate", json={"ticket_id": t.id, "hours": hours}, headers=OFFICER).status_code == 200


def alone(db, t):
    """Tickets of earlier tests are finished, so the deadline check reports this one only."""
    db.execute(text("UPDATE tickets SET status = 'CLOSED' WHERE ticket_id <> :t"), {"t": t.id})
    db.commit()


def test_acceptance_a_dispute_then_a_missed_supervisor_deadline(proposed, client, webhook, db):  # noqa: F811
    t = proposed()
    filed = t.packet()
    assert t.dispute().json()["status"] == "REOPENED"
    p = t.packet()
    assert p["ticket_id"] == filed["ticket_id"] and p["created_at"] == filed["created_at"]  # one ID, the original age
    assert p["sla"]["due_at"] == filed["sla"]["due_at"]  # the complaint's own deadline is not reset
    assert (p["sla"]["escalation_level"], p["sla"]["escalation_level_name"]) == (1, "Supervisor")
    [first] = [e for e in p["escalations"] if e["kind"] == "dispute"]
    assert first["owner"].endswith(" - Supervisor") and first["next_deadline"] == p["sla"]["level_due_at"]
    given = dt.datetime.fromisoformat(first["next_deadline"]) - dt.datetime.fromisoformat(first["ts"])
    assert abs(given - 24 * HOUR) < dt.timedelta(minutes=1)  # the default: 24 hours for the supervisor
    assert "TICKET_ESCALATED" in [n["template_id"] for n in p["notifications"]]

    alone(db, t)
    assert run_predictor()["escalated"] == []  # the supervisor still has time
    backdate(client, t, 25)
    assert run_predictor()["escalated"] == [t.id] and run_predictor()["escalated"] == []
    p = t.packet()
    assert (p["sla"]["escalation_level"], p["sla"]["escalation_level_name"]) == (2, "Senior officer")
    assert p["status"] == "UNDER_REVIEW"  # a level, never a status
    rows = [e for e in p["escalations"] if e["kind"] in ("dispute", "sla_missed")]
    assert [(e["kind"], e["level"]) for e in rows] == [("dispute", 1), ("sla_missed", 2)]
    second = rows[1]
    assert second["owner"].endswith(" - Senior officer") and "Supervisor did not act by" in second["reason"]
    assert second["missed_deadline"] and second["next_deadline"] == p["sla"]["level_due_at"]
    # The whole ladder, with the deadline each level had: none is overwritten.
    assert [(s["level"], s["name"], bool(s["reached_at"]), bool(s["deadline"])) for s in p["escalation_ladder"]] == [
        (0, "Duty officer", True, True), (1, "Supervisor", True, True), (2, "Senior officer", True, True)]
    assert p["escalation_ladder"][1]["deadline"] == rows[0]["next_deadline"]
    assert [a["action"] for a in p["audit"] if a["action"].startswith("escalated_level")] == ["escalated_level_1", "escalated_level_2"]


def test_after_the_senior_officer_the_ticket_is_flagged_for_people_once(proposed, client, webhook, db):  # noqa: F811
    t = proposed()
    t.dispute()
    alone(db, t)
    backdate(client, t, 25)  # the supervisor's 24 hours pass
    assert run_predictor()["escalated"] == [t.id]
    p = t.packet()
    assert p["sla"]["escalation_level"] == 2 and p["sla"]["intervention_at"] is None
    backdate(client, t, 13)  # the senior officer's 12 hours pass
    assert run_predictor()["escalated"] == [t.id]
    p = t.packet()
    assert p["sla"]["escalation_level"] == 2 and p["sla"]["intervention_at"]  # no level above: a flag, not a level
    flag = p["escalations"][-1]
    assert (flag["kind"], flag["level"], flag["next_deadline"]) == ("intervention", 2, None) and "human intervention" in flag["reason"]
    assert "flagged_for_intervention" in [a["action"] for a in p["audit"]]
    backdate(client, t, 200)
    assert run_predictor()["escalated"] == []  # flagged once; from here it is with people
    assert db.scalar(select(func.count()).select_from(Escalation).where(Escalation.ticket_id == t.id, Escalation.kind == "intervention")) == 1


def test_each_dispute_counts_once_and_the_second_moves_up_again(proposed, db):  # noqa: F811
    t = proposed()
    t.dispute()
    citizen = registry.Actor("CITIZEN", "x")
    again = registry.raise_escalation(t.id, "dispute", None, "The citizen says the problem is not fixed.", citizen, trigger_key="dispute:1")
    assert again == {"skipped": True} and t.packet()["sla"]["escalation_level"] == 1
    t.act("approve_assignment")
    t.act("resolve", resolution_text="New lamp fitted.")
    t.dispute()
    p = t.packet()
    assert p["sla"]["escalation_level"] == 2 and [e["level"] for e in p["escalations"] if e["kind"] == "dispute"] == [1, 2]
    t.act("approve_assignment")
    t.act("resolve", resolution_text="Cable replaced.")
    t.dispute()  # at the top a dispute flags the ticket
    p = t.packet()
    assert p["sla"]["escalation_level"] == 2 and p["sla"]["intervention_at"] and len(p["disputes"]) == 3


def test_the_supervisors_hours_follow_the_active_policy(file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    db.execute(text("UPDATE categories SET escalation_hours = '12|6' WHERE category_id = 'C001'"))
    db.commit()
    try:
        result = t.act("escalate", note="slow").json()
        row = db.scalar(select(Escalation).where(Escalation.ticket_id == t.id))
        assert abs((row.next_deadline - row.ts) - 12 * HOUR) < dt.timedelta(minutes=1) and result["status"] == t.packet()["status"]
        assert db.get(Ticket, t.id).level_due_at == row.next_deadline
    finally:
        db.execute(text("UPDATE categories SET escalation_hours = NULL WHERE category_id = 'C001'"))
        db.commit()

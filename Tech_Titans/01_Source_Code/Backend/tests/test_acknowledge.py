"""An officer acknowledges a ticket's alerts (docs/DECISIONS.md #171)."""
from sqlalchemy import select

from app.config import settings
from app.db.models import AuditLog, Escalation
from app.services.sla_predictor import run_predictor
from tests.test_sla import age, water  # noqa: F401 - `water` is a fixture

OFFICER = {"Authorization": f"Bearer {settings.OFFICER_API_TOKEN}"}


def board_row(client, ticket_id):
    return next(t for t in client.get("/api/sla/board", headers=OFFICER).json()["tickets"] if t["ticket_id"] == ticket_id)


def test_acknowledging_marks_the_alerts_and_changes_nothing_else(water, webhook, client, db):  # noqa: F811
    t = water(49)
    assert run_predictor()["escalated"] == [t.id]
    before = t.packet()
    assert [e["acknowledged"] for e in before["escalations"]] == [False]
    assert board_row(client, t.id)["alerts_unacknowledged"] == 1

    assert t.act("acknowledge_escalations").status_code == 200

    after = t.packet()
    assert [e["acknowledged"] for e in after["escalations"]] == [True]
    assert board_row(client, t.id)["alerts_unacknowledged"] == 0
    for key in ("status", "route", "priority_label"):
        assert after[key] == before[key]
    assert after["sla"]["escalation_level"] == 1 and after["sla"]["due_at"] == before["sla"]["due_at"]
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.action == "acknowledge_escalations"))
    assert row.actor_type == "HUMAN_OFFICER" and row.output == {"acknowledged": 1, "kinds": ["sla_missed"], "level": 1}
    assert "unchanged" in row.reason


def test_an_acknowledged_ticket_still_rises_and_the_new_alert_is_unseen(water, webhook, client, db):  # noqa: F811
    t = water(49)
    run_predictor()
    t.act("acknowledge_escalations")
    age(db, t.id, 25)  # the supervisor's 24 hours are over
    assert run_predictor()["escalated"] == [t.id]
    p = t.packet()
    assert p["sla"]["escalation_level"] == 2
    assert sorted((e["level"], e["acknowledged"]) for e in p["escalations"]) == [(1, True), (2, False)]
    assert board_row(client, t.id)["alerts_unacknowledged"] == 1


def test_nothing_to_acknowledge_is_refused(file_ticket, db):
    from tests.test_graph import category, draft
    t = file_ticket(draft(), category("C001"))
    assert t.act("acknowledge_escalations").status_code == 409
    assert db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.action == "acknowledge_escalations")) is None


def test_only_an_officer_can_acknowledge(water, webhook, client, db):  # noqa: F811
    t = water(49)
    run_predictor()
    assert client.post(f"/api/review/{t.id}/action", json={"action": "acknowledge_escalations"}).status_code == 401
    assert client.post(f"/api/review/{t.id}/action", json={"action": "acknowledge_escalations"}, headers=t.headers).status_code == 401
    assert db.scalar(select(Escalation.acknowledged).where(Escalation.ticket_id == t.id)) is False

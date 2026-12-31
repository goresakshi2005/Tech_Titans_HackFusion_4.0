"""n8n as the automation layer (P3, problem statement "Workflow Automation"). n8n only delivers: it gets the same
redacted work order, it cannot stop one, and what it reports back passes the same status rules as any department."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import settings
from app.db.models import AuditLog, WebhookDelivery, WorkOrder
from app.tools import webhooks
from app.tools.webhooks import callback_signature
from tests.test_graph import CHILD, SCENARIO_B, category, draft

N8N = "http://n8n.invalid/webhook/nivaran-work-order"


@pytest.fixture
def n8n(monkeypatch, webhook):
    """n8n mode. `answers["n8n"]` is what n8n replies (None = unreachable)."""
    monkeypatch.setattr(settings, "WEBHOOK_MODE", "n8n")
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", N8N)
    answers = {"n8n": 200, "mock": 200}

    def post(url, payload):
        webhook.sent.append((url, payload))
        return answers["n8n" if url == N8N else "mock"]

    monkeypatch.setattr(webhooks, "post_json", post)
    return answers


def audit(db, ticket_id, action):
    return db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.action == action)).all()


def test_work_order_goes_to_n8n(file_ticket, n8n, webhook, db):
    t = file_ticket(draft(), category("C001"), name="Ramesh", phone="9876543210")
    assert t.packet()["status"] == "ASSIGNED"
    (url, payload), = webhook.sent
    assert url == N8N and payload["event"] == "work_order.created" and payload["ticket_id"] == t.id
    assert payload["callback_url"].endswith(f"sig={callback_signature(t.id)}")
    assert "Ramesh" not in str(payload) and "9876543210" not in str(payload)
    sent, = audit(db, t.id, "fire_webhook")
    assert sent.output["via"] == "n8n" and "to n8n" in sent.reason and sent.actor_type == "AI_SYSTEM"
    assert db.scalar(select(WorkOrder).where(WorkOrder.ticket_id == t.id)).status == "ISSUED"


@pytest.mark.parametrize("answer", [None, 500, 404])
def test_n8n_down_does_not_stop_the_work_order(file_ticket, n8n, webhook, db, answer):
    n8n["n8n"] = answer
    t = file_ticket(draft(), category("C001"))
    assert t.packet()["status"] == "ASSIGNED" and t.packet()["route"] == "auto"
    assert [url == N8N for url, _ in webhook.sent] == [True, False] and webhook.sent[1][0].endswith("/api/webhooks/mock/D001")
    rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.ticket_id == t.id).order_by(WebhookDelivery.id)).all()
    assert [(r.target_url == N8N, r.response_code) for r in rows] == [(True, answer), (False, 200)]
    failed, = audit(db, t.id, "fire_webhook:n8n_unreachable")
    assert failed.output["response_code"] == answer and "built-in receiver" in failed.reason
    sent, = audit(db, t.id, "fire_webhook")
    assert sent.output["via"] == "mock"
    assert len(db.scalars(select(WorkOrder).where(WorkOrder.ticket_id == t.id)).all()) == 1


def test_both_down_sends_the_ticket_to_an_officer(file_ticket, n8n, db):
    n8n["n8n"] = n8n["mock"] = None
    t = file_ticket(draft(), category("C001"))
    assert t.packet()["route"] == "human"
    assert audit(db, t.id, "fire_webhook") == [] and len(audit(db, t.id, "fire_webhook:n8n_unreachable")) == 1


def test_n8n_mode_without_an_address_uses_the_mock(file_ticket, n8n, webhook, monkeypatch, db):
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "")
    t = file_ticket(draft(), category("C001"))
    (url, _), = webhook.sent
    assert url.endswith("/api/webhooks/mock/D001") and audit(db, t.id, "fire_webhook")[0].output["via"] == "mock"
    assert audit(db, t.id, "fire_webhook:n8n_unreachable") == []


def test_a_sensitive_complaint_never_reaches_n8n(file_ticket, n8n, webhook):
    t = file_ticket(draft(**CHILD), category("C018", 0.96), text=SCENARIO_B)
    assert t.packet()["status"] == "UNDER_REVIEW" and webhook.sent == []


def test_what_n8n_reports_back_cannot_close_a_ticket(client, file_ticket, n8n):
    """The buttons in the email end here, with the signature from the work order."""
    t = file_ticket(draft(), category("C001"))
    url = f"/api/webhooks/department-callback?sig={callback_signature(t.id)}"
    assert client.post(url, json={"ticket_id": t.id, "event": "acknowledged"}).json()["status"] == "IN_PROGRESS"
    t.add_proof()
    assert client.post(url, json={"ticket_id": t.id, "event": "completed"}).json()["status"] == "RESOLVED_PENDING_CONFIRMATION"
    assert client.post(url, json={"ticket_id": t.id, "event": "closed"}).status_code == 422
    assert client.post(url.replace("sig=", "sig=0"), json={"ticket_id": t.id, "event": "completed"}).status_code == 401
    assert t.packet()["status"] == "RESOLVED_PENDING_CONFIRMATION"  # only the citizen closes it

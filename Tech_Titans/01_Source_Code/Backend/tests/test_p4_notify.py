"""Emails to the citizen and escalation alerts through n8n (P4). The citizen's address goes to n8n and nowhere else;
protected complaints are still told in the app only; a failed email changes nothing about the ticket."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text as sql

from app.config import settings
from app.db.models import AuditLog, Notification, WebhookDelivery
from app.tools import webhooks
from tests.test_graph import CHILD, SCENARIO_B, category, draft

ORDERS, NOTIFY = "http://n8n.invalid/webhook/nivaran-work-order", "http://n8n.invalid/webhook/nivaran-citizen-message"
ADDRESS = "asha@example.invalid"


@pytest.fixture
def n8n(monkeypatch, webhook):
    monkeypatch.setattr(settings, "WEBHOOK_MODE", "n8n")
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", ORDERS)
    monkeypatch.setattr(settings, "N8N_NOTIFY_WEBHOOK_URL", NOTIFY)
    answers = {NOTIFY: 200}

    def post(url, payload):
        webhook.sent.append((url, payload))
        return answers.get(url, 200)

    monkeypatch.setattr(webhooks, "post_json", post)
    return answers


def mails(webhook):
    return [payload for url, payload in webhook.sent if url == NOTIFY]


def test_status_message_is_emailed_through_n8n(file_ticket, n8n, webhook, db):
    t = file_ticket(draft(language="mr"), category("C001"), name="Asha", phone="9876543210", email=ADDRESS)
    mail, = mails(webhook)
    assert mail["event"] == "citizen.notification" and mail["to"] == ADDRESS and mail["language"] == "mr"
    assert mail["subject"] == f"Nivaran AI: {t.id}" and t.id in mail["message"] and "तुमची तक्रार" in mail["message"]
    assert set(mail) == {"event", "ticket_id", "template_id", "language", "to", "subject", "message"}  # nothing else about the person
    assert "Asha" not in str(mail) and "9876543210" not in str(mail)
    row = db.scalar(select(Notification).where(Notification.ticket_id == t.id, Notification.channel == "email"))
    assert row.delivered is True and row.message == mail["message"]
    assert {n["channel"] for n in t.seen_by_citizen()["notifications"]} == {"app", "email", "whatsapp_simulated"}


def test_the_address_is_kept_out_of_what_officers_and_the_audit_log_show(file_ticket, n8n, db):
    t = file_ticket(draft(), category("C001"), email=ADDRESS)
    deliveries = db.scalars(select(WebhookDelivery).where(WebhookDelivery.ticket_id == t.id)).all()
    assert [d.target_url for d in deliveries] == [ORDERS] and ADDRESS not in str([d.payload for d in deliveries])
    rows = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id)).all()
    assert ADDRESS not in str([(r.reason, r.output, r.input_summary) for r in rows])
    sent = next(r for r in rows if r.action == "notify_citizen")
    assert "email" in sent.output["channels"] and "not_delivered" not in sent.output


@pytest.mark.parametrize("answer", [None, 500])
def test_failed_email_changes_nothing_else(file_ticket, n8n, db, answer):
    n8n[NOTIFY] = answer
    t = file_ticket(draft(), category("C001"), email=ADDRESS)
    assert t.packet()["status"] == "ASSIGNED" and t.packet()["route"] == "auto"
    row = db.scalar(select(Notification).where(Notification.ticket_id == t.id, Notification.channel == "email"))
    assert row.delivered is False
    assert db.scalar(select(Notification).where(Notification.ticket_id == t.id, Notification.channel == "app")).delivered is True
    sent = db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.action == "notify_citizen"))
    assert sent.output["not_delivered"] == ["email"] and "Not delivered by: email" in sent.reason


def test_protected_complaint_is_never_emailed(file_ticket, n8n, webhook):
    t = file_ticket(draft(**CHILD), category("C018", 0.96), text=SCENARIO_B, email=ADDRESS)
    assert webhook.sent == [] and {n["channel"] for n in t.seen_by_citizen()["notifications"]} == {"app"}


def test_no_address_no_email(file_ticket, n8n, webhook):
    file_ticket(draft(), category("C001"), phone="9876543210")
    assert mails(webhook) == []


def test_without_the_second_address_email_stays_simulated(file_ticket, n8n, webhook, monkeypatch):
    monkeypatch.setattr(settings, "N8N_NOTIFY_WEBHOOK_URL", "")
    t = file_ticket(draft(), category("C001"), email=ADDRESS)
    assert mails(webhook) == [] and "email_simulated" in {n["channel"] for n in t.seen_by_citizen()["notifications"]}


def test_escalation_alert_goes_to_n8n_with_numbers_only(file_ticket, n8n, webhook, db):
    from app.services.sla_predictor import run_predictor
    db.execute(sql("UPDATE tickets SET status = 'CLOSED'"))
    db.commit()
    t = file_ticket(draft(), category("C005"), name="Asha", email=ADDRESS)
    webhook.sent.clear()
    db.execute(sql("UPDATE tickets SET created_at = created_at - interval '49 hours', due_at = due_at - interval '49 hours' WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    run_predictor()
    alert = next(p for url, p in webhook.sent if url == ORDERS and p["event"] == "escalation.raised")
    assert alert["ticket_id"] == t.id and alert["level"] >= 1 and alert["risk_score"] is not None
    assert "summary" not in alert and ADDRESS not in str(alert) and "Asha" not in str(alert)
    told, = [p for p in mails(webhook) if p["template_id"] == "TICKET_ESCALATED"]
    assert told["to"] == ADDRESS

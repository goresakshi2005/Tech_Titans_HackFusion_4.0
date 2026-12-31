"""Tools, both lanes, department callbacks, officer actions and the citizen's tracker (spec 10, 11.3, 11.4, 14)."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.config import settings
from app.db.models import AuditLog, Notification, WebhookDelivery
from app.i18n.templates import DEFAULT_RESOLUTION, NEUTRAL_DEPARTMENT, NOTIFICATIONS
from app.services.llm import LLMUnavailable
from app.services.status import PolicyViolation
from app.tools import registry
from app.tools.webhooks import callback_signature
from tests.test_graph import CHILD, SCENARIO_B, category, draft

AI = lambda: registry.Actor("AI_SYSTEM", "test")  # noqa: E731
OFFICER = {"Authorization": f"Bearer {settings.OFFICER_API_TOKEN}"}


def statuses(view: dict) -> list[str]:
    return [h["status"] for h in view["status_history"]]


def test_scenario_a_from_complaint_to_closed(file_ticket, webhook, db):
    t = file_ticket(draft(language="mr"), category("C001"), email="r@example.invalid")
    p = t.packet()
    assert p["status"] == "ASSIGNED" and p["assignee"].startswith("Public Works Department")
    delivery = db.scalar(select(WebhookDelivery).where(WebhookDelivery.ticket_id == t.id))
    assert delivery.mock_webhook_id == "MOCK-WEBHOOK-D001" and delivery.response_code == 200
    url, payload = webhook.sent[0]
    assert url.endswith("/api/webhooks/mock/D001")
    assert payload["event"] == "work_order.created" and payload["requested_by"] == "AI_SYSTEM"
    assert payload["summary"] == draft().description_redacted and payload["due_at"]
    decide = p["audit"][-1]
    assert decide["output"]["actions_taken"] == ["assign_department", "update_status", "fire_webhook", "notify_citizen"]

    view = t.seen_by_citizen()
    assert view["department"] == "Public Works Department" and view["sla_days"] == 5
    assert {n["channel"] for n in view["notifications"]} == {"app", "email_simulated", "whatsapp_simulated"}
    assert all(t.id in n["message"] and "तुमची तक्रार" in n["message"] for n in view["notifications"])
    assert t.confirm().status_code == 409  # nothing to confirm yet

    assert t.department_completes().json()["status"] == "RESOLVED_PENDING_CONFIRMATION"
    view = t.seen_by_citizen()
    assert view["resolution_by"] == "AI_SYSTEM" and "Public Works Department" in view["resolution_text"]
    assert t.department_completes().status_code == 409

    assert t.confirm().json()["status"] == "CLOSED"
    assert statuses(t.seen_by_citizen()) == ["SUBMITTED", "ASSIGNED", "RESOLVED_PENDING_CONFIRMATION", "CLOSED"]
    assert t.seen_by_citizen()["status_history"][-1]["actor_type"] == "CITIZEN"
    assert t.confirm().status_code == 409


def test_no_pii_leaves_in_the_work_order(file_ticket, webhook):
    file_ticket(draft(description_redacted="Ramesh 9876543210 a@b.in reports a pothole."), category("C001"))
    body = json.dumps(webhook.sent[0][1])
    for secret in ("Ramesh", "9876543210", "a@b.in"):
        assert secret not in body


@pytest.mark.parametrize("code", [500, None])
def test_failed_webhook_sends_the_ticket_to_an_officer_who_can_retry(file_ticket, webhook, code):
    webhook.code = code
    t = file_ticket(draft(), category("C001"))
    p = t.packet()
    assert p["status"] == "UNDER_REVIEW" and p["route"] == "human" and p["assignee"] is None
    assert "fire_webhook:failed" in [a["action"] for a in p["audit"]]
    assert p["webhooks"][0]["response_code"] == code
    assert [n["template_id"] for n in p["notifications"]][0] == "TICKET_RECEIVED_UNDER_REVIEW"
    assert "TICKET_ASSIGNED" not in [n["template_id"] for n in p["notifications"]]

    r = t.act("approve_assignment").json()
    assert r["status"] == "UNDER_REVIEW" and "try again" in r["warning"]
    webhook.code = 200
    assert t.act("approve_assignment").json() == {"ticket_id": t.id, "status": "ASSIGNED", "warning": None, "also_applied": None}


def test_failed_notification_does_not_undo_the_assignment(file_ticket, monkeypatch):
    def boom(*_):
        raise RuntimeError
    monkeypatch.setattr(registry, "add_notifications", boom)
    p = file_ticket(draft(), category("C001")).packet()
    assert p["status"] == "ASSIGNED" and "notify_citizen:failed" in [a["action"] for a in p["audit"]]


# --- sensitive tickets ------------------------------------------------------------------------------------

def test_sensitive_ticket_moves_only_when_an_officer_acts(file_ticket, webhook):
    t = file_ticket(draft(**CHILD), category("C018", 0.96), text=SCENARIO_B, email="r@example.invalid")
    assert webhook.sent == []
    assert t.act("approve_assignment").json()["status"] == "ASSIGNED"
    payload = webhook.sent[0][1]
    assert payload["requested_by"] == "HUMAN_OFFICER" and payload["department_id"] == "D018"
    assert "Ramesh" not in json.dumps(payload) and "9876543210" not in json.dumps(payload)

    assert t.department_completes().json()["status"] == "ASSIGNED"  # the AI may not propose a resolution
    assert "officer must now propose" in t.packet()["audit"][-1]["reason"]
    assert t.act("resolve", resolution_text="The child is safe.").json()["status"] == "RESOLVED_PENDING_CONFIRMATION"

    view = t.seen_by_citizen()
    assert view["department"] is None and view["resolution_by"] == "HUMAN_OFFICER"
    assert {n["channel"] for n in view["notifications"]} == {"app"}
    assert "Child" not in json.dumps(view["notifications"])  # the department name would reveal the topic
    assert t.confirm().json()["status"] == "CLOSED"


@pytest.mark.parametrize("call", [
    lambda i: registry.assign_department(i, "D001", None, AI()),
    lambda i: registry.fire_webhook(i, "work_order", AI()),
    lambda i: registry.propose_resolution(i, "done", AI()),
    lambda i: registry.update_status(i, "ASSIGNED", AI(), "x"),
    lambda i: registry.update_status(i, "CLOSED", AI(), "x"),
])
def test_ai_tools_are_blocked_and_logged_on_sensitive_tickets(file_ticket, webhook, db, call):
    t = file_ticket(draft(**CHILD), category("C018", 0.96))
    with pytest.raises(PolicyViolation):
        call(t.id)
    last = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id).order_by(AuditLog.audit_id)).all()[-1]
    assert last.action.endswith(":blocked") and last.actor_type == "AI_SYSTEM"
    assert t.packet()["status"] == "UNDER_REVIEW" and webhook.sent == []


# --- department callback ------------------------------------------------------------------------------------

def test_department_callback_needs_its_signature(client, file_ticket, webhook):
    t = file_ticket(draft(), category("C001"))
    url = webhook.sent[0][1]["callback_url"].split("8000")[-1]
    body = {"ticket_id": t.id, "event": "acknowledged"}
    other = callback_signature("NVR-999999")
    for bad in ("/api/webhooks/department-callback", f"/api/webhooks/department-callback?sig={other}"):
        assert client.post(bad, json=body).status_code == 401
    assert t.packet()["status"] == "ASSIGNED"
    assert client.post(url, json=body).json()["status"] == "IN_PROGRESS"
    assert client.post(url, json=body).json()["status"] == "IN_PROGRESS"  # repeated message changes nothing
    t.add_proof()  # without the photo a department's "completed" proposes nothing (docs/DECISIONS.md #189)
    r = client.post(url, json={"ticket_id": t.id, "event": "completed", "note": "Filled. Call 9876543210."})
    assert r.json()["status"] == "RESOLVED_PENDING_CONFIRMATION"
    assert t.seen_by_citizen()["resolution_text"] == "Filled. Call [PHONE]."
    assert "callback_url" not in t.packet()["webhooks"][0]["payload"]


def test_mock_receiver(client):
    assert client.post("/api/webhooks/mock/D002", json={"ticket_id": "NVR-1"}).json()["received"] is True
    assert client.post("/api/webhooks/mock/D999", json={}).status_code == 404


def test_simulation_is_demo_only_and_officer_only(client, file_ticket, monkeypatch):
    t = file_ticket(draft(), category("C001"))
    url, body = "/api/admin/simulate/department-complete", {"ticket_id": t.id}
    assert client.post(url, json=body).status_code == 401
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    assert client.post(url, json=body, headers=OFFICER).status_code == 404
    assert t.packet()["status"] == "ASSIGNED"


# --- officer actions ------------------------------------------------------------------------------------------

def test_override_then_approve(file_ticket, webhook):
    t = file_ticket(draft(), category("C001", 0.5))
    assert t.act("override_department", department_id="D999").status_code == 422
    assert t.act("override_department", department_id="D009").json()["status"] == "UNDER_REVIEW"
    assert webhook.sent == []
    assert t.act("approve_assignment").json()["status"] == "ASSIGNED"
    assert t.packet()["assignee"] == "Women and Child Development Department - Duty Officer (Demo)"
    # Changing it again takes the ticket back to review and needs a fresh approval and work order.
    assert t.act("override_department", department_id="D001").json()["status"] == "UNDER_REVIEW"
    assert t.packet()["assignee"] is None
    t.act("approve_assignment")
    assert [p["department_id"] for _, p in webhook.sent] == ["D009", "D001"]


def test_ticket_without_ai_summary_needs_an_officer_summary(file_ticket, webhook):
    t = file_ticket(LLMUnavailable("no_api_key"), text="रस्त्यावर खड्डा आहे")
    assert t.packet()["needs_summary"]
    assert t.act("approve_assignment").status_code == 422
    assert t.act("approve_assignment", department_id="D001", note="Pothole. Caller 9876543210.").json()["status"] == "ASSIGNED"
    assert webhook.sent[0][1]["summary"] == "Pothole. Caller [PHONE]."


def test_reject_needs_a_reason_and_is_final(file_ticket):
    t = file_ticket(draft(), category("C001", 0.5))
    assert t.act("reject").status_code == 422
    assert t.act("reject", note="Outside the district.").json()["status"] == "REJECTED"
    assert t.seen_by_citizen()["rejection_reason"] == "Outside the district."
    for action, body in [("approve_assignment", {}), ("resolve", {"resolution_text": "x"}), ("set_priority", {"priority": "LOW"}),
                         ("override_department", {"department_id": "D002"})]:
        assert t.act(action, **body).status_code == 409


def test_priority_and_note_are_logged_as_human(file_ticket):
    t = file_ticket(draft(), category("C001", 0.5))
    t.act("set_priority", priority="LOW")
    t.act("add_note", note="Called 9876543210.")
    p = t.packet()
    assert p["priority_label"] == "LOW"
    last = p["audit"][-2:]
    assert [(a["actor_type"], a["step"]) for a in last] == [
        ("HUMAN_OFFICER", "officer:set_priority"), ("HUMAN_OFFICER", "officer:add_note")]
    assert last[1]["reason"] == "Called [PHONE]."


def test_actions_need_the_officer_token_and_a_known_action(client, file_ticket):
    t = file_ticket(draft(), category("C001", 0.5))
    assert client.post(f"/api/review/{t.id}/action", json={"action": "reject", "note": "x"}).status_code == 401
    assert t.act("close").status_code == 422
    assert t.packet()["status"] == "UNDER_REVIEW"


# --- citizen's view ---------------------------------------------------------------------------------------------

def test_citizens_see_only_their_own_tickets(client, file_ticket):
    mine, other = file_ticket(draft(), category("C001")), file_ticket(draft(), category("C001"))
    assert [x["ticket_id"] for x in client.get("/api/grievances", headers=mine.headers).json()] == [mine.id]
    assert client.get(f"/api/grievances/{other.id}", headers=mine.headers).status_code == 404
    assert client.post(f"/api/grievances/{other.id}/confirm", headers=mine.headers).status_code == 404
    params = {"citizen_id": other.headers["X-Citizen-Id"]}
    assert client.get("/api/grievances", params=params, headers=mine.headers).status_code == 403
    assert client.get("/api/grievances").status_code == 422


def test_templates_exist_in_three_languages():
    slots = dict(ticket_id="NVR-000001", department="X", sla_days=3, status="ASSIGNED")
    for table in [*NOTIFICATIONS.values(), NEUTRAL_DEPARTMENT, DEFAULT_RESOLUTION]:
        assert set(table) == {"en", "hi", "mr"}
        assert all("{" not in t.format(**slots) for t in table.values())
    assert all("NVR-000001" in t.format(**slots) for n in NOTIFICATIONS.values() for t in n.values())


def test_an_email_says_what_happened_and_leads_to_the_tracker(monkeypatch):
    """docs/DECISIONS.md #203: a subject per event in the citizen's language, a link to the tracker, and the mail
    service's own account as the sender when only a placeholder address is set."""
    from app.i18n.templates import EMAIL_SUBJECT_DEFAULT, EMAIL_SUBJECTS, EMAIL_TRACK_LINE
    from app.services import notifications
    for table in [*EMAIL_SUBJECTS.values(), EMAIL_SUBJECT_DEFAULT, EMAIL_TRACK_LINE]:
        assert set(table) == {"en", "hi", "mr"}
    assert set(EMAIL_SUBJECTS) <= set(NOTIFICATIONS)
    assert notifications.email_subject("RESOLUTION_PROPOSED", "NVR-000007", "en") == "Nivaran AI NVR-000007: Resolved, please confirm"
    assert notifications.email_subject("TICKET_CLOSED", "NVR-000007", "mr") == "Nivaran AI NVR-000007: तक्रार बंद केली"
    assert notifications.email_subject("POLICY_UPDATED", "NVR-000007", "hi").endswith("आपकी शिकायत की जानकारी")
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://nivaran.example/")
    assert "https://nivaran.example/citizen?track=NVR-000007" in notifications.email_body("Done.", "NVR-000007", "en")
    monkeypatch.setattr(settings, "NOTIFY_FROM", "nivaran-demo@example.invalid")
    monkeypatch.setattr(settings, "SMTP_USER", "sender@example.com")
    assert notifications.sender() == "sender@example.com"
    monkeypatch.setattr(settings, "NOTIFY_FROM", "office@example.com")
    assert notifications.sender() == "office@example.com"

    posted = []

    class Fake:
        def __init__(self, host, port, timeout): posted.append((host, port))
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def starttls(self): posted.append("tls")
        def login(self, user, password): posted.append(("login", user))
        def send_message(self, mail): posted.append((mail["From"], mail["To"], mail["Subject"], mail.get_content()))

    monkeypatch.setattr(notifications.smtplib, "SMTP", Fake)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "x")
    assert notifications._send_email("r@example.invalid", "NVR-000007", "Body", "Subject line") is True
    assert posted[:3] == [("smtp.example.com", 587), "tls", ("login", "sender@example.com")]
    assert posted[3][:3] == ("office@example.com", "r@example.invalid", "Subject line") and posted[3][3].strip() == "Body"


def test_real_email_is_sent_only_when_enabled(file_ticket, monkeypatch, db):
    from app.services import notifications
    sent = []
    monkeypatch.setattr(notifications, "_send_email", lambda address, *_: sent.append(address) or False)
    file_ticket(draft(), category("C001"), email="r@example.invalid")
    assert sent == []
    monkeypatch.setattr(settings, "SMTP_ENABLED", True)
    t = file_ticket(draft(), category("C001"), email="r@example.invalid")
    row = db.scalar(select(Notification).where(Notification.ticket_id == t.id, Notification.channel == "email"))
    assert set(sent) == {"r@example.invalid"} and row.delivered is False
    assert t.packet()["status"] == "ASSIGNED"

"""The citizen's own e-mail address for status updates (docs/DECISIONS.md #168)."""
import uuid

from sqlalchemy import select

from app.config import settings
from app.db.models import AuditLog, Citizen, Notification
from tests.test_graph import category, draft

ADDRESS = "ramesh.patil@example.org"


def new_citizen(client) -> tuple[str, dict]:
    cid = client.post("/api/citizens", json={}).json()["citizen_id"]
    return cid, {"X-Citizen-Id": cid}


def test_set_read_change_and_remove(client, db):
    cid, me = new_citizen(client)
    url = f"/api/citizens/{cid}/email"
    assert client.get(url, headers=me).json() == {"email": None, "delivery": "simulated"}
    assert client.post(url, json={"email": f"  {ADDRESS} "}, headers=me).json() == {"email": "r•••@example.org", "delivery": "simulated"}
    assert db.get(Citizen, uuid.UUID(cid)).email == ADDRESS
    assert client.get(url, headers=me).json()["email"] == "r•••@example.org"
    assert client.post(url, json={"email": None}, headers=me).json()["email"] is None
    db.expire_all()
    assert db.get(Citizen, uuid.UUID(cid)).email is None
    rows = db.scalars(select(AuditLog).where(AuditLog.actor_id == cid, AuditLog.step == "citizen:email").order_by(AuditLog.audit_id)).all()
    assert [r.action for r in rows] == ["email_set", "email_removed"]
    assert all(ADDRESS not in f"{r.reason} {r.output} {r.input_summary} {r.affected_record}" for r in rows)  # no PII in the audit log


def test_the_full_address_is_never_returned(client):
    cid, me = new_citizen(client)
    answer = client.post(f"/api/citizens/{cid}/email", json={"email": ADDRESS}, headers=me).text
    assert ADDRESS not in answer and "ramesh" not in answer


def test_says_when_this_server_really_sends(client, monkeypatch):
    cid, me = new_citizen(client)
    monkeypatch.setattr(settings, "N8N_NOTIFY_WEBHOOK_URL", "http://n8n.invalid/webhook/x")
    monkeypatch.setattr(settings, "WEBHOOK_MODE", "n8n")
    assert client.get(f"/api/citizens/{cid}/email", headers=me).json()["delivery"] == "real"


def test_bad_addresses_are_refused(client):
    cid, me = new_citizen(client)
    for bad in ("ramesh", "a@b", "a b@example.org", "@example.org", "a@@example.org", "x" * 195 + "@example.org", ""):
        r = client.post(f"/api/citizens/{cid}/email", json={"email": bad}, headers=me)
        assert r.status_code == 422, bad  # removing is done with null, not with an empty text


def test_only_for_yourself_and_not_after_erasing(client):
    cid, me = new_citizen(client)
    other, them = new_citizen(client)
    assert client.post(f"/api/citizens/{cid}/email", json={"email": ADDRESS}, headers=them).status_code == 403
    assert client.get(f"/api/citizens/{cid}/email", headers=them).status_code == 403
    assert client.get(f"/api/citizens/{cid}/email").status_code == 422  # no id at all
    client.post(f"/api/citizens/{cid}/erase", headers=me)
    assert client.post(f"/api/citizens/{cid}/email", json={"email": ADDRESS}, headers=me).status_code == 409


def test_an_address_added_after_filing_gets_the_next_update(file_ticket, client, db):
    """The app has no e-mail box before filing, so this is the order things happen in."""
    t = file_ticket(draft(), category("C001"))
    cid = t.headers["X-Citizen-Id"]
    before = db.scalar(select(Notification).where(Notification.ticket_id == t.id, Notification.channel.like("email%")).limit(1))
    assert before is None
    client.post(f"/api/citizens/{cid}/email", json={"email": ADDRESS}, headers=t.headers)
    assert t.department_completes().status_code == 200
    channels = set(db.scalars(select(Notification.channel).where(Notification.ticket_id == t.id)))
    assert "email_simulated" in channels


def test_a_sensitive_complaint_is_never_emailed_even_with_an_address(file_ticket, client, db):
    t = file_ticket(draft(), category("C017"))
    client.post(f"/api/citizens/{t.headers['X-Citizen-Id']}/email", json={"email": ADDRESS}, headers=t.headers)
    assert t.act("add_note", note="seen").status_code == 200
    t.act("resolve", resolution_text="Handled by the unit.")
    channels = set(db.scalars(select(Notification.channel).where(Notification.ticket_id == t.id)))
    assert channels and not any(c.startswith("email") for c in channels)

"""Phase 2, milestone N8: consent and erasure, read-only Open311, work orders (docs/DECISIONS.md #137 to #140)."""
from __future__ import annotations

import io
import json

import pytest
from PIL import Image
from sqlalchemy import select, text

from app.config import settings
from app.db.models import Attachment, AuditLog, Category, Citizen, Dispute, IntakeSession, Ticket, WorkOrder
from app.services.privacy import ERASED
from tests.test_console import REVIEWER
from tests.test_graph import CHILD, OFFICER, category, draft

SECRET = "My name is Ramesh Kulkarni, phone 9876543210. The pothole is outside my house."


def photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (32, 24), "red").save(out, "JPEG")
    return out.getvalue()


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    return tmp_path


def citizen_id(t) -> str:
    return t.headers["X-Citizen-Id"]


# --- consent ----------------------------------------------------------------------------------------------------------

def test_consent_is_stored_with_its_version(client, db):
    assert client.get("/api/consent").json() == {"version": settings.CONSENT_VERSION, "photo_check": False}
    without = client.post("/api/citizens", json={}).json()
    assert without["consent_version"] is None and db.get(Citizen, without["citizen_id"]).consent_at is None
    given = client.post("/api/citizens", json={"consent": True}).json()
    row = db.get(Citizen, given["citizen_id"])
    assert given["consent_version"] == settings.CONSENT_VERSION == row.consent_version and row.consent_at is not None


def test_consent_can_be_given_later_and_again_for_a_new_notice(client, db, monkeypatch):
    cid = client.post("/api/citizens", json={}).json()["citizen_id"]
    me = {"X-Citizen-Id": cid}
    first = client.post(f"/api/citizens/{cid}/consent", headers=me).json()
    assert first["consent_version"] == settings.CONSENT_VERSION
    assert client.post(f"/api/citizens/{cid}/consent", headers=me).json() == first  # the same notice: the first date stays
    monkeypatch.setattr(settings, "CONSENT_VERSION", "2027-01")
    assert client.post(f"/api/citizens/{cid}/consent", headers=me).json()["consent_version"] == "2027-01"
    other = client.post("/api/citizens", json={}).json()["citizen_id"]
    assert client.post(f"/api/citizens/{other}/consent", headers=me).status_code == 403
    assert client.post(f"/api/citizens/{cid}/consent").status_code == 422


# --- erasure ----------------------------------------------------------------------------------------------------------

def test_erasure_removes_the_person_and_keeps_the_record(client, file_ticket, db, uploads):
    t = file_ticket(draft(description_original=SECRET, description_en=SECRET), category("C001"), text=SECRET, email="ramesh@example.org")
    cid = citizen_id(t)
    client.post(f"/api/grievances/{t.id}/attachments", files={"file": ("p.jpg", photo(), "image/jpeg")}, headers=t.headers)
    client.post(f"/api/review/{t.id}/attachments", files={"file": ("a.jpg", photo(), "image/jpeg")}, headers=OFFICER)
    db.execute(text("UPDATE tickets SET lat = 19.153, lon = 77.321 WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    stored = [uploads / n for n in db.scalars(select(Attachment.file_name).where(Attachment.ticket_id == t.id, Attachment.kind == "citizen_before"))]
    audit_before = [(a.audit_id, a.action, a.reason) for a in db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id).order_by(AuditLog.audit_id))]
    before = db.get(Ticket, t.id)
    kept = (before.status, before.category_id, before.department_id, before.description_redacted, before.route, list(before.gate_rule_ids))
    db.expire_all()

    answer = client.post(f"/api/citizens/{cid}/erase", headers=t.headers)
    assert answer.status_code == 200 and answer.json()["already"] is False
    assert {k: answer.json()[k] for k in ("tickets", "sessions", "photos")} == {"tickets": 1, "sessions": 1, "photos": 1}

    person = db.get(Citizen, cid)
    assert (person.display_name, person.phone, person.email) == (None, None, None) and person.erased_at is not None
    ticket = db.get(Ticket, t.id)
    assert ticket.raw_input == ERASED and ticket.draft["description_original"] == ERASED and ticket.lat is None and ticket.lon is None
    assert ticket.description_en == ticket.description_redacted
    assert (ticket.status, ticket.category_id, ticket.department_id, ticket.description_redacted, ticket.route, list(ticket.gate_rule_ids)) == kept
    session = db.scalar(select(IntakeSession).where(IntakeSession.citizen_id == person.citizen_id))
    assert [turn["text"] for turn in session.turns] == [ERASED] and session.draft["description_original"] == ERASED
    assert not any(p.exists() for p in stored)
    assert [a.kind for a in db.scalars(select(Attachment).where(Attachment.ticket_id == t.id))] == ["officer_after"]
    # Nothing that could name the person is left in the rows that describe them or their complaint.
    own = {"citizens": "citizen_id = :c", "tickets": "citizen_id = :c", "intake_sessions": "citizen_id = :c", "attachments": "ticket_id = :t", "disputes": "ticket_id = :t"}
    for table, mine in own.items():  # this citizen's rows only: other tests use the same sample phone number
        rows = db.execute(text(f"SELECT to_jsonb(x)::text FROM {table} x WHERE {mine}"), {"c": cid} if ":c" in mine else {"t": t.id}).scalars().all()
        assert not any("Kulkarni" in r or "9876543210" in r or "ramesh@example.org" in r for r in rows), table

    # The record of decisions is untouched, and the erasure itself is on record without any personal detail.
    after = [(a.audit_id, a.action, a.reason) for a in db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id).order_by(AuditLog.audit_id))]
    assert after == audit_before
    row = db.scalar(select(AuditLog).where(AuditLog.action == "erased_personal_data", AuditLog.actor_id == cid))
    assert row.actor_type == "CITIZEN" and row.output == {"tickets": 1, "sessions": 1, "photos": 1} and row.ticket_id is None
    assert "Kulkarni" not in json.dumps(row.as_dict(), default=str)


def test_after_erasure_the_complaint_is_still_handled_and_followed(client, file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    client.post(f"/api/citizens/{citizen_id(t)}/erase", headers=t.headers)
    seen = t.seen_by_citizen()
    assert seen["status"] == "ASSIGNED" and seen["description"] == ERASED
    packet = t.packet()
    assert packet["citizen_erased"] is True and packet["original_text"] == ERASED
    assert t.department_completes().json()["status"] == "RESOLVED_PENDING_CONFIRMATION"
    assert t.confirm().json()["status"] == "CLOSED"  # the citizen can still confirm the fix
    again = client.post(f"/api/citizens/{citizen_id(t)}/erase", headers=t.headers).json()
    assert again["already"] is True
    assert db.scalar(select(text("count(*)")).select_from(AuditLog).where(AuditLog.action == "erased_personal_data", AuditLog.actor_id == citizen_id(t))) == 1


def test_erasure_covers_the_dispute_text_and_is_only_for_oneself(client, file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    t.department_completes()
    t.dispute("Still broken. I am Ramesh Kulkarni.")
    other = client.post("/api/citizens", json={}).json()["citizen_id"]
    assert client.post(f"/api/citizens/{citizen_id(t)}/erase", headers={"X-Citizen-Id": other}).status_code == 403
    assert client.post(f"/api/citizens/{citizen_id(t)}/erase").status_code == 422
    assert client.post(f"/api/citizens/{citizen_id(t)}/erase", headers=OFFICER).status_code == 422  # an officer cannot do it for someone
    assert db.scalar(select(Dispute.reason_text).where(Dispute.ticket_id == t.id)) != ERASED
    client.post(f"/api/citizens/{citizen_id(t)}/erase", headers=t.headers)
    db.expire_all()
    assert db.scalar(select(Dispute.reason_text).where(Dispute.ticket_id == t.id)) == ERASED
    assert db.get(Ticket, t.id).dispute_count == 1


def test_reveal_contact_after_erasure_has_nothing_to_show(client, file_ticket):
    child = file_ticket(draft(**CHILD), category("C018"))
    client.post(f"/api/citizens/{citizen_id(child)}/erase", headers=child.headers)
    contact = client.post(f"/api/review/{child.id}/reveal-contact", json={}, headers=REVIEWER).json()
    assert "9876543210" not in json.dumps(contact) and "Ramesh" not in json.dumps(contact)


# --- Open311 ----------------------------------------------------------------------------------------------------------

def test_services_are_the_categories_that_are_not_sensitive(client, db):
    listed = client.get("/open311/v2/services.json").json()
    rows = db.scalars(select(Category)).all()
    public = {c.category_id for c in rows if not (c.sensitive or c.identity_hiding)}
    assert {s["service_code"] for s in listed} == public and len(public) < len(rows)
    one = listed[0]
    assert set(one) == {"service_code", "service_name", "description", "metadata", "type", "keywords", "group"}
    assert one["metadata"] is False and one["type"] == "realtime"


REQUEST_FIELDS = {
    "service_request_id", "status", "status_notes", "service_name", "service_code", "description", "agency_responsible", "service_notice",
    "requested_datetime", "updated_datetime", "expected_datetime", "address", "address_id", "zipcode", "lat", "long", "media_url",
}


def test_requests_show_ordinary_complaints_without_words_contact_or_position(client, file_ticket, db):
    t = file_ticket(draft(description_original=SECRET, description_en=SECRET), category("C001"), text=SECRET)
    db.execute(text("UPDATE tickets SET lat = 19.153, lon = 77.321 WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    child = file_ticket(draft(**CHILD), category("C018"))
    unknown = file_ticket(draft(), category(None, 0.2))
    rows = client.get("/open311/v2/requests.json").json()
    ids = {r["service_request_id"] for r in rows}
    assert t.id in ids and child.id not in ids and unknown.id not in ids
    row = next(r for r in rows if r["service_request_id"] == t.id)
    subcategory = db.get(Category, "C001").subcategory
    assert set(row) == REQUEST_FIELDS and row["status"] == "open" and row["status_notes"] == "ASSIGNED"
    assert row["description"] == row["service_name"] == subcategory and row["service_code"] == "C001"
    assert row["lat"] is None and row["long"] is None and row["address"] == "Vazirabad, Nanded" and row["agency_responsible"]
    whole = client.get("/open311/v2/requests.json").text
    for private in ("Kulkarni", "9876543210", "19.153", "Ramesh", "pothole is outside", citizen_id(t)):
        assert private not in whole


def test_one_request_and_the_filters(client, file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    child = file_ticket(draft(**CHILD), category("C018"))
    assert [r["service_request_id"] for r in client.get(f"/open311/v2/requests/{t.id}.json").json()] == [t.id]
    assert client.get(f"/open311/v2/requests/{child.id}.json").status_code == 404
    assert client.get("/open311/v2/requests/NVR-999999.json").status_code == 404
    assert client.get(f"/open311/v2/requests.json?service_request_id={t.id},{child.id}").json()[0]["service_request_id"] == t.id
    assert len(client.get(f"/open311/v2/requests.json?service_request_id={t.id},{child.id}").json()) == 1
    assert all(r["service_code"] == "C001" for r in client.get("/open311/v2/requests.json?service_code=C001").json())
    assert client.get("/open311/v2/requests.json?service_code=C018").json() == []
    assert t.id not in {r["service_request_id"] for r in client.get("/open311/v2/requests.json?status=closed").json()}
    t.department_completes()
    t.confirm()
    closed = client.get("/open311/v2/requests.json?status=closed").json()
    assert next(r for r in closed if r["service_request_id"] == t.id)["status_notes"] == "CLOSED"
    assert client.get("/open311/v2/requests.json?status=other").status_code == 422
    assert client.get("/open311/v2/requests.json?start_date=2099-01-01T00:00:00Z").json() == []
    for method in ("post", "put", "delete"):
        assert getattr(client, method)("/open311/v2/requests.json").status_code == 405  # read-only


# --- work orders ------------------------------------------------------------------------------------------------------

def orders(db, ticket_id):
    db.expire_all()
    return db.scalars(select(WorkOrder).where(WorkOrder.ticket_id == ticket_id).order_by(WorkOrder.id)).all()


def test_assignment_issues_a_work_order_and_the_callback_moves_it(client, file_ticket, webhook, db):
    t = file_ticket(draft(), category("C001"))
    [order] = orders(db, t.id)
    assert order.status == "ISSUED" and order.department_id == db.get(Ticket, t.id).department_id
    sent = db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.action == "fire_webhook"))
    assert sent.output["work_order_id"] == order.id
    url = webhook.sent[0][1]["callback_url"].split("8000")[-1]
    say = lambda event, **more: client.post(url, json={"ticket_id": t.id, "event": event, **more})  # noqa: E731

    assert say("acknowledged").json()["status"] == "IN_PROGRESS" and orders(db, t.id)[0].status == "ACCEPTED"
    assert say("started", note="Crew sent. Call 9876543210.").json()["status"] == "IN_PROGRESS"
    assert (orders(db, t.id)[0].status, orders(db, t.id)[0].note) == ("IN_PROGRESS", "Crew sent. Call [PHONE].")
    assert say("acknowledged").status_code == 200 and orders(db, t.id)[0].status == "IN_PROGRESS"  # never backwards
    t.add_proof()
    assert say("completed").json()["status"] == "RESOLVED_PENDING_CONFIRMATION" and orders(db, t.id)[0].status == "DONE"
    assert client.post("/api/webhooks/department-callback", json={"ticket_id": t.id, "event": "started"}).status_code == 401
    assert say("paused").status_code == 422
    packet = t.packet()
    assert [(w["number"], w["status"]) for w in packet["work_orders"]] == [(f"WO-{order.id:06d}", "DONE")]
    row = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.action == "department_started")).one()
    assert row.output == {"work_order_id": order.id, "work_order_status": "IN_PROGRESS"}


def test_started_alone_moves_the_ticket_to_in_progress_and_never_proposes(client, file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    event = lambda e: client.post("/api/admin/simulate/department-event", json={"ticket_id": t.id, "event": e}, headers=OFFICER)  # noqa: E731
    assert event("started").json()["status"] == "IN_PROGRESS" and orders(db, t.id)[0].status == "IN_PROGRESS"
    assert db.get(Ticket, t.id).resolution_text is None
    assert client.post("/api/admin/simulate/department-event", json={"ticket_id": t.id, "event": "started"}).status_code == 401


def test_done_work_order_on_a_human_lane_ticket_leaves_the_status_to_the_officer(client, file_ticket, db):
    t = file_ticket(draft(), category("C001", 0.5))  # low confidence: an officer approves
    assert orders(db, t.id) == []  # nothing is issued before a department is assigned
    assert t.act("approve_assignment").json()["status"] == "ASSIGNED"
    assert [o.status for o in orders(db, t.id)] == ["ISSUED"]
    done = client.post("/api/admin/simulate/department-event", json={"ticket_id": t.id, "event": "completed"}, headers=OFFICER)
    assert done.json()["status"] == "ASSIGNED" and orders(db, t.id)[0].status == "DONE"
    assert db.get(Ticket, t.id).status == "ASSIGNED"


def test_sensitive_ticket_gets_no_work_order(file_ticket, db):
    child = file_ticket(draft(**CHILD), category("C018"))
    assert orders(db, child.id) == [] and db.get(Ticket, child.id).status == "UNDER_REVIEW"


def test_department_view(client, file_ticket, db):
    db.execute(text("DELETE FROM work_orders"))
    db.commit()
    # two different problems: complaints about one problem share one work order (docs/DECISIONS.md #199)
    a = file_ticket(draft(), category("C001"))
    b = file_ticket(draft(locality="Shivaji Nagar", description_en="The footpath tiles outside the bus stand are broken and loose."), category("C001"))
    client.post("/api/admin/simulate/department-event", json={"ticket_id": a.id, "event": "acknowledged"}, headers=OFFICER)
    assert client.get("/api/work-orders").status_code == 401
    view = client.get("/api/work-orders", headers=OFFICER).json()
    department = db.get(Ticket, a.id).department_id
    assert view["statuses"] == ["ISSUED", "ACCEPTED", "IN_PROGRESS", "DONE"]
    assert view["departments"] == [{"department_id": department, "department": view["departments"][0]["department"], "total": 2,
                                    "ISSUED": 1, "ACCEPTED": 1, "IN_PROGRESS": 0, "DONE": 0}]
    assert {(w["ticket_id"], w["status"]) for w in view["work_orders"]} == {(a.id, "ACCEPTED"), (b.id, "ISSUED")}
    row = next(w for w in view["work_orders"] if w["ticket_id"] == a.id)
    assert row["place"] == "Vazirabad, Nanded" and row["subcategory"] and row["current"] is True and row["number"].startswith("WO-")
    assert [w["ticket_id"] for w in client.get("/api/work-orders?status=ACCEPTED", headers=OFFICER).json()["work_orders"]] == [a.id]
    assert client.get("/api/work-orders?department_id=D999", headers=OFFICER).json()["work_orders"] == []
    assert client.get("/api/work-orders?status=LOST", headers=OFFICER).status_code == 422
    # The list holds no words of the citizen and no contact.
    assert "large pothole" not in json.dumps(view).lower() and "9876543210" not in json.dumps(view) and "Ramesh" not in json.dumps(view)

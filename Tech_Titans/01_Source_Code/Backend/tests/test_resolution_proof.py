"""Proof with a resolution, and a photo with a dispute (docs/DECISIONS.md #188, #189). A complaint cannot be marked
resolved without the photo the policy asks for, whoever tries; a citizen who disputes can show that it is not fixed."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from app.config import settings
from app.db.models import Attachment, AuditLog
from tests.test_graph import CHILD, OFFICER, category, draft
from tests.test_n7 import photo


@pytest.fixture
def pothole(file_ticket):
    return file_ticket(draft(), category("C001"))


def dispute_photo(client, t, content=None):
    return client.post(f"/api/grievances/{t.id}/dispute/photo", files={"file": ("still.jpg", content or photo(), "image/jpeg")}, headers=t.headers)


def test_no_resolution_without_a_photo_of_the_finished_work(pothole, db):
    t = pothole
    rule = t.packet()["resolution_proof"]
    assert rule["photo_required"] is True and "photo of the finished work is needed" in rule["missing"]
    refused = t.act("resolve", proof=False, resolution_text="Filled and rolled.")
    assert refused.status_code == 409 and "photo of the finished work" in refused.json()["error"]["message"]
    assert t.packet()["status"] == "ASSIGNED"
    assert t.act("resolve", proof=False).status_code in (409, 422)  # and never without a note
    added = t.add_proof().json()
    assert t.packet()["resolution_proof"]["missing"] is None
    assert t.act("resolve", proof=False, resolution_text="Filled and rolled.").status_code == 200
    p = t.packet()
    assert p["status"] == "RESOLVED_PENDING_CONFIRMATION"
    # What is on record with the resolution: who, from which status to which, and which photo.
    row = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "officer:resolve").order_by(AuditLog.audit_id.desc())).first()
    assert row.actor_type == "HUMAN_OFFICER" and row.output["from"] == "ASSIGNED" and row.output["to"] == "RESOLVED_PENDING_CONFIRMATION"
    assert [x["id"] for x in row.output["photos"]] == [added["id"]] and row.output["photos"][0]["bytes"] > 0


def test_the_department_saying_done_is_not_proof(pothole):
    t = pothole
    r = t.department_completes(proof=False)
    assert r.status_code == 200
    p = t.packet()
    assert p["status"] != "RESOLVED_PENDING_CONFIRMATION"
    assert any("No photo of the finished work" in a["reason"] for a in p["audit"])
    t.add_proof()
    assert t.act("resolve", proof=False, resolution_text="Filled.").status_code == 200


def test_a_protected_complaint_needs_a_note_only(file_ticket):
    t = file_ticket(draft(**CHILD), category("C018", 0.96))
    rule = t.packet()["resolution_proof"]
    assert rule["photo_required"] is False and "protected" in rule["why"]
    t.act("approve_assignment")
    assert t.act("resolve", proof=False, resolution_text="The child is safe; the unit has taken over.").status_code == 200


def test_the_policy_can_say_that_a_note_is_enough(pothole, db):
    t = pothole
    db.execute(text("UPDATE categories SET evidence_mode = 'officer_note' WHERE category_id = 'C001'"))
    db.commit()
    try:
        assert t.packet()["resolution_proof"] == {"photo_required": False, "mode": "officer_note", "why": "The active policy asks for the officer's note only.", "missing": None, "photos": []}
        assert t.act("resolve", proof=False, resolution_text="Filled.").status_code == 200
    finally:
        db.execute(text("UPDATE categories SET evidence_mode = NULL WHERE category_id = 'C001'"))
        db.commit()


def test_after_a_dispute_the_old_photo_is_not_enough(pothole):
    t = pothole
    assert t.act("resolve", resolution_text="Filled.").status_code == 200 and t.dispute().status_code == 200
    rule = t.packet()["resolution_proof"]
    assert "taken after the citizen's dispute" in rule["missing"] and rule["photos"] == []
    assert t.act("resolve", proof=False, resolution_text="Filled again.").status_code == 409
    assert t.act("resolve", resolution_text="Filled again, with a new photo.").status_code == 200


def test_a_citizen_can_send_a_photo_with_the_dispute(pothole, client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    t = pothole
    assert dispute_photo(client, t).status_code == 409  # nothing was disputed yet
    t.act("resolve", resolution_text="Filled.")
    assert dispute_photo(client, t).status_code == 409  # still waiting for the citizen's answer
    assert t.dispute("The hole is still there.").status_code == 200
    sent = dispute_photo(client, t)
    assert sent.status_code == 201 and sent.json()["kind"] == "citizen_dispute" and sent.json()["dispute_number"] == 1
    # The same complaint, reopened; the photo is with it, without camera data, and the officer sees it.
    row = db.get(Attachment, sent.json()["id"])
    assert row.ticket_id == t.id and row.taken_at is None and row.lat is None and b"TestCam" not in (tmp_path / row.file_name).read_bytes()
    p = t.packet()
    assert [(x["kind"], x.get("dispute_number")) for x in p["photos"] if x["kind"] == "citizen_dispute"] == [("citizen_dispute", 1)]
    assert p["disputes"][0]["reason"] == "The hole is still there." and p["created_at"]
    assert client.get(f"/api/review/{t.id}/attachments/{row.id}", headers=OFFICER).status_code == 200
    assert [x["kind"] for x in t.seen_by_citizen()["photos"]].count("citizen_dispute") == 1
    # Only the owner, only a real photo, and it is not the office's proof.
    other = {"X-Citizen-Id": client.post("/api/citizens", json={"display_name": "Other", "phone": "9000000009"}).json()["citizen_id"]}
    assert client.post(f"/api/grievances/{t.id}/dispute/photo", files={"file": ("x.jpg", photo(), "image/jpeg")}, headers=other).status_code in (403, 404)
    assert dispute_photo(client, t, b"not a photo").status_code == 422
    assert t.packet()["resolution_proof"]["missing"]
    audit = [a for a in p["audit"] if a["action"] == "photo_added" and (a["output"] or {}).get("kind") == "citizen_dispute"]
    assert len(audit) == 1 and audit[0]["output"]["dispute_number"] == 1


def test_erasing_personal_data_removes_the_dispute_photo_too(pothole, client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    t = pothole
    t.act("resolve", resolution_text="Filled.")
    t.dispute()
    sent = dispute_photo(client, t).json()
    assert client.post(f"/api/citizens/{t.headers['X-Citizen-Id']}/erase", headers=t.headers).status_code == 200
    db.expire_all()
    assert db.get(Attachment, sent["id"]) is None


def test_an_office_photo_that_copies_the_dispute_photo_is_caught(pothole, client, db):
    """The citizen's dispute photo is compared too: the office cannot hand it back as the picture of the repair."""
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.effect_noise((640, 480), 60).convert("RGB").save(out, "JPEG")
    assert pothole.act("resolve", resolution_text="Pothole patched.").status_code == 200
    pothole.dispute()
    sent = client.post(f"/api/grievances/{pothole.id}/dispute/photo", files={"file": ("still.jpg", out.getvalue(), "image/jpeg")}, headers=pothole.headers)
    assert sent.status_code == 201
    copied = client.post(f"/api/review/{pothole.id}/attachments", files={"file": ("work.jpg", out.getvalue(), "image/jpeg")}, headers=OFFICER).json()
    assert copied["review"] == "pending"
    proof = pothole.packet()["resolution_proof"]
    assert proof["photos"] == [] and "waits for a reviewer" in proof["missing"]


def test_after_a_dispute_the_citizen_is_told_how_to_reach_the_office(pothole, file_ticket):
    """docs/DECISIONS.md #191: demo contact details, only once the citizen has said the fix did not work."""
    assert pothole.seen_by_citizen()["office_contact"] is None
    pothole.act("resolve", resolution_text="Filled.")
    assert pothole.seen_by_citizen()["office_contact"] is None  # resolved, not disputed
    assert pothole.dispute().status_code == 200
    contact = pothole.seen_by_citizen()["office_contact"]
    assert contact["department"] and contact["email"].endswith("@example.invalid") and contact["demo"] is True
    assert contact["phone"] == settings.HELPLINE_PHONE_DEMO and contact["quote"] == pothole.id
    # A protected complaint is given the helpline only, never its department.
    child = file_ticket(draft(**CHILD), category("C018", 0.96))
    child.act("approve_assignment")
    child.act("resolve", proof=False, resolution_text="The child is safe; the unit has taken over.")
    assert child.dispute("Nobody came.").status_code == 200
    hidden = child.seen_by_citizen()["office_contact"]
    assert hidden["department"] is None and hidden["email"] is None and hidden["phone"] == settings.HELPLINE_PHONE_DEMO
    # Once the complaint is finished the card goes away.
    pothole.act("approve_assignment")
    pothole.act("resolve", resolution_text="Filled again, with a new photo.")
    assert pothole.confirm().status_code == 200
    assert pothole.seen_by_citizen()["office_contact"] is None

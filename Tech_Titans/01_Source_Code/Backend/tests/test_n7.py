"""Phase 2, milestone N7: photos without camera data, a rounded position, place-name hints for speech to text
and the speech setting (docs/DECISIONS.md #131 to #136)."""
from __future__ import annotations

import io
import json

import pytest
from PIL import Image
from sqlalchemy import select, text

from app.config import settings
from app.db.models import Attachment, AuditLog, History, Notification, Ticket, WebhookDelivery
from app.services import attachments
from tests.test_console import REVIEWER
from tests.test_graph import CHILD, OFFICER, category, draft
from tests.test_stt import SCENARIO_A, chat, sarvam, speak, webm  # noqa: F401 - fixtures

GPS_IFD = 0x8825


def photo(kind="JPEG", size=(64, 48), camera=True, orientation=None) -> bytes:
    image = Image.new("RGB", size, "red")
    exif = Image.Exif()
    if camera:
        exif[0x010F] = "TestCam"  # maker
        exif[GPS_IFD] = {1: "N", 2: (19.0, 9.0, 12.0), 3: "E", 4: (77.0, 19.0, 4.0)}
    if orientation:
        exif[0x0112] = orientation
    out = io.BytesIO()
    image.save(out, kind, exif=exif)
    return out.getvalue()


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    return tmp_path


def send(client, ticket, content, headers=None, side="grievances", name="p.jpg", mime="image/jpeg"):
    return client.post(f"/api/{side}/{ticket.id}/attachments", files={"file": (name, content, mime)}, headers=headers or ticket.headers)


@pytest.fixture
def pothole(file_ticket):
    return file_ticket(draft(), category("C001"))


# --- photos -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_clean_keeps_the_picture_and_drops_the_camera_data(kind):
    source = photo(kind)
    assert dict(Image.open(io.BytesIO(source)).getexif().get_ifd(GPS_IFD))  # the test photo really carries a position
    data, mime, extension = attachments.clean(source)
    result = Image.open(io.BytesIO(data))
    assert result.format == kind and result.size == (64, 48) and mime == attachments.FORMATS[kind][0] and extension.startswith(".")
    assert dict(result.getexif()) == {} and not {"exif", "icc_profile", "comment"} & set(result.info)
    assert b"TestCam" not in data and b"Exif" not in data


def test_clean_turns_and_shrinks():
    data, _, _ = attachments.clean(photo(size=(4000, 1000), orientation=6))  # 6: the camera was held on its side
    assert Image.open(io.BytesIO(data)).size == (400, 1600)


@pytest.mark.parametrize("content", [b"", b"not a photo", b"GIF89a" + b"\x00" * 40, b"<svg xmlns='http://www.w3.org/2000/svg'/>"])
def test_clean_refuses_what_is_not_a_photo(content):
    with pytest.raises(attachments.BadPhoto):
        attachments.clean(content)


def test_clean_refuses_a_gif_named_jpg_and_a_large_file(monkeypatch):
    gif = io.BytesIO()
    Image.new("RGB", (4, 4)).save(gif, "GIF")
    with pytest.raises(attachments.BadPhoto):
        attachments.clean(gif.getvalue())
    monkeypatch.setattr(settings, "UPLOAD_MAX_BYTES", 100)
    with pytest.raises(attachments.BadPhoto) as too_big:
        attachments.clean(photo())
    assert too_big.value.status == 413


def test_uploaded_photo_has_no_exif_and_a_random_name(client, pothole, uploads, db):
    answer = send(client, pothole, photo(), name="IMG_ramesh_home.jpg")
    assert answer.status_code == 201 and answer.json()["kind"] == "citizen_before"
    row = db.scalar(select(Attachment).where(Attachment.ticket_id == pothole.id))
    assert "ramesh" not in row.file_name and row.uploaded_by == "CITIZEN" and row.mime == "image/jpeg"
    stored = (uploads / row.file_name).read_bytes()
    assert dict(Image.open(io.BytesIO(stored)).getexif()) == {} and b"TestCam" not in stored and len(stored) == row.bytes
    served = client.get(f"/api/grievances/{pothole.id}/attachments/{row.id}", headers=pothole.headers)
    assert served.status_code == 200 and served.content == stored and served.headers["content-type"] == "image/jpeg"
    assert pothole.seen_by_citizen()["photos"] == [{"id": row.id, "kind": "citizen_before", "mime": "image/jpeg", "bytes": row.bytes, "ts": row.ts.isoformat(), "position_source": None}]
    audit = db.scalar(select(AuditLog).where(AuditLog.ticket_id == pothole.id, AuditLog.action == "photo_added"))
    assert audit.actor_type == "CITIZEN" and set(audit.output) == {"kind", "mime", "bytes"} and row.file_name not in json.dumps(audit.as_dict(), default=str)


def test_wrong_type_wrong_owner_and_no_identity(client, pothole, file_ticket, db):
    assert send(client, pothole, b"%PDF-1.4 not a photo", name="x.jpg").status_code == 422
    other = file_ticket(draft(), category("C001"), phone="9000000001")
    assert send(client, pothole, photo(), headers=other.headers).status_code == 404
    assert client.post(f"/api/grievances/{pothole.id}/attachments", files={"file": ("p.jpg", photo(), "image/jpeg")}).status_code == 422
    assert db.scalar(select(Attachment).where(Attachment.ticket_id == pothole.id)) is None
    send(client, pothole, photo())
    row = db.scalar(select(Attachment).where(Attachment.ticket_id == pothole.id))
    link = f"/api/grievances/{pothole.id}/attachments/{row.id}"
    assert client.get(link, headers=other.headers).status_code == 404  # another citizen
    assert client.get(link).status_code == 422  # nobody
    assert client.get(f"/api/grievances/{other.id}/attachments/{row.id}", headers=other.headers).status_code == 404  # own ticket, someone else's photo
    assert client.get(f"/api/review/{pothole.id}/attachments/{row.id}").status_code == 401
    assert client.get(f"/api/review/{pothole.id}/attachments/{row.id}", headers=OFFICER).status_code == 200


def test_limit_per_ticket_and_finished_ticket(client, pothole, monkeypatch, db):
    monkeypatch.setattr(settings, "UPLOAD_MAX_PER_TICKET", 1)
    assert send(client, pothole, photo()).status_code == 201
    assert send(client, pothole, photo()).status_code == 409
    assert send(client, pothole, photo(), headers=OFFICER, side="review").status_code == 201  # the officer's side has its own count
    db.execute(text("UPDATE tickets SET status = 'CLOSED' WHERE ticket_id = :t"), {"t": pothole.id})
    db.commit()
    monkeypatch.setattr(settings, "UPLOAD_MAX_PER_TICKET", 5)
    assert send(client, pothole, photo()).status_code == 409
    assert pothole.seen_by_citizen()["can_add_photo"] is False


def test_officer_photo_is_shown_to_the_citizen_as_after(client, pothole, db):
    send(client, pothole, photo())
    assert send(client, pothole, photo("PNG"), side="review").status_code == 401  # a citizen id is not an officer token
    assert send(client, pothole, photo("PNG"), headers=OFFICER, side="review", name="after.png").status_code == 201
    kinds = [p["kind"] for p in pothole.seen_by_citizen()["photos"]]
    assert kinds == ["citizen_before", "officer_after"] == [p["kind"] for p in pothole.packet()["photos"]]
    after = pothole.seen_by_citizen()["photos"][1]
    assert client.get(f"/api/grievances/{pothole.id}/attachments/{after['id']}", headers=pothole.headers).headers["content-type"] == "image/png"
    assert db.scalar(select(AuditLog).where(AuditLog.ticket_id == pothole.id, AuditLog.step == "officer:photo")).actor_type == "HUMAN_OFFICER"


def test_protected_ticket_photo_is_for_the_reviewer_only(client, file_ticket, db):
    child = file_ticket(draft(**CHILD), category("C018"))
    assert db.get(Ticket, child.id).identity_protected
    send(client, child, photo())
    row = db.scalar(select(Attachment).where(Attachment.ticket_id == child.id))
    link = f"/api/review/{child.id}/attachments/{row.id}"
    assert child.packet()["photos"] == [] and client.get(link, headers=OFFICER).status_code == 404
    assert client.get(link, headers=REVIEWER).status_code == 200
    assert len(client.get(f"/api/review/{child.id}", headers=REVIEWER).json()["photos"]) == 1
    assert len(child.seen_by_citizen()["photos"]) == 1  # the citizen always sees their own


def test_photos_never_reach_the_ai_or_a_webhook(client, pothole, db):
    send(client, pothole, photo())
    name = db.scalar(select(Attachment.file_name).where(Attachment.ticket_id == pothole.id))
    assert all(name not in user and "photo" not in user.lower() for _, user in pothole.calls)
    for row in db.scalars(select(WebhookDelivery).where(WebhookDelivery.ticket_id == pothole.id)):
        assert name not in json.dumps(row.payload) and "attachment" not in json.dumps(row.payload)


# --- position ---------------------------------------------------------------------------------------------------------

def file_with_location(client, fake_llm, location):
    fake_llm(draft(), category("C001"))
    headers = {"X-Citizen-Id": client.post("/api/citizens", json={"display_name": "Ramesh", "phone": "9876543210"}).json()["citizen_id"]}
    session = client.post("/api/intake/sessions", json={}, headers=headers).json()["session_id"]
    client.post(f"/api/intake/{session}/message", json={"text": "pothole"}, headers=headers)
    return headers, client.post(f"/api/intake/{session}/confirm", json={"location": location} if location else {}, headers=headers)


def test_location_is_exact_and_kept_out_of_everything_public(client, file_ticket, fake_llm, db):
    file_ticket(draft(), category("C001"))  # moves older tickets out of the duplicate window
    headers, answer = file_with_location(client, fake_llm, {"lat": 19.1527891, "lon": 77.3210456})
    ticket_id = answer.json()["ticket_id"]
    ticket = db.get(Ticket, ticket_id)
    assert (float(ticket.lat), float(ticket.lon)) == (19.152789, 77.321046)  # exact since docs/DECISIONS.md #198, and still private
    for marker in ("19.15", "77.32"):
        for model in (AuditLog, WebhookDelivery, Notification):
            for row in db.scalars(select(model).where(model.ticket_id == ticket_id)):
                assert marker not in json.dumps(row.as_dict(), default=str), (model.__name__, marker)
        assert marker not in client.get(f"/api/review/queue", headers=OFFICER).text
        for page in ("/api/public/stats", "/api/public/heat"):
            assert marker not in client.get(page).text
    confirmed = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.action == "confirmed_draft"))
    assert confirmed.output["location_shared"] is True
    mine = client.get(f"/api/grievances/{ticket_id}", headers=headers).json()
    # The citizen who shared it gets it back, for the map on their tracker; nobody else's request does.
    assert mine["location_shared"] is True and mine["location"] == {"lat": 19.152789, "lon": 77.321046, "accuracy_m": None}
    stranger = {"X-Citizen-Id": client.post("/api/citizens", json={}).json()["citizen_id"]}
    assert client.get(f"/api/grievances/{ticket_id}", headers=stranger).status_code == 404
    assert client.get(f"/api/review/{ticket_id}", headers=OFFICER).json()["location"] == {"lat": 19.152789, "lon": 77.321046, "accuracy_m": None}


def test_no_location_changes_nothing_and_a_wrong_one_is_refused(client, file_ticket, fake_llm, db):
    file_ticket(draft(), category("C001"))
    _, answer = file_with_location(client, fake_llm, None)
    ticket = db.get(Ticket, answer.json()["ticket_id"])
    assert ticket.lat is None and ticket.lon is None
    assert client.get(f"/api/review/{ticket.ticket_id}", headers=OFFICER).json()["location"] is None
    _, wrong = file_with_location(client, fake_llm, {"lat": 191.5, "lon": 77.3})
    assert wrong.status_code == 422


def test_position_of_a_protected_ticket_is_for_the_reviewer_only(client, fake_llm, file_ticket, db):
    file_ticket(draft(), category("C001"))
    fake_llm(draft(**CHILD), category("C018"))
    headers = {"X-Citizen-Id": client.post("/api/citizens", json={}).json()["citizen_id"]}
    session = client.post("/api/intake/sessions", json={}, headers=headers).json()["session_id"]
    client.post(f"/api/intake/{session}/message", json={"text": "child"}, headers=headers)
    ticket_id = client.post(f"/api/intake/{session}/confirm", json={"location": {"lat": 19.2, "lon": 77.4}}, headers=headers).json()["ticket_id"]
    assert client.get(f"/api/review/{ticket_id}", headers=OFFICER).json()["location"] is None
    assert client.get(f"/api/review/{ticket_id}", headers=REVIEWER).json()["location"] == {"lat": 19.2, "lon": 77.4, "accuracy_m": None}


# --- place-name hints and speech ---------------------------------------------------------------------------------------

def test_sarvam_gets_the_place_names_of_the_history_file(chat, speak, sarvam, fake_llm, db):  # noqa: F811
    seen = sarvam(SCENARIO_A)
    fake_llm(draft())
    speak(chat())
    taluka, locality = db.execute(select(History.broad_location_taluka, History.broad_location_locality).limit(1)).one()
    assert b'name="keyterms"\r\n\r\n[' in seen[0] and taluka.encode() in seen[0] and locality.encode() in seen[0]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "transcribed").order_by(AuditLog.audit_id.desc())).output == {"needs_check": False}


def test_hints_can_be_switched_off(chat, speak, sarvam, fake_llm, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "STT_PLACE_HINTS", False)
    seen = sarvam(SCENARIO_A)
    fake_llm(draft())
    speak(chat())
    assert b'name="keyterms"\r\n\r\nnull' in seen[0]  # the installed client sends an empty field when none are given


def test_health_says_how_replies_are_spoken(client, monkeypatch):
    assert client.get("/api/meta/health").json()["tts"] == "browser"
    monkeypatch.setattr(settings, "TTS_PROVIDER", "disabled")
    assert client.get("/api/meta/health").json()["tts"] == "disabled"

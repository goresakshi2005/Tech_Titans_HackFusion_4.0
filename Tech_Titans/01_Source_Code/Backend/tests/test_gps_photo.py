"""GPS photos (docs/DECISIONS.md #198): a photo is accepted only with a position, live or from the file."""
import datetime as dt
import io

import pytest
from PIL import Image
from sqlalchemy import select

from app.config import settings
from app.db.models import Attachment, AuditLog, Ticket
from app.services import attachments, gps_photo
from tests.test_graph import CHILD, category, draft

OFFICER = {"Authorization": "Bearer officer-test"}
LAT, LON = 19.152789, 77.321046


@pytest.fixture(autouse=True)
def gps_required(monkeypatch):
    monkeypatch.setattr(settings, "PHOTO_GPS_REQUIRED", True)


def picture(*, gps: bool = False, taken: dt.datetime | None = None, colour=(90, 120, 90)) -> bytes:
    """A small JPEG, with the camera's position and time written into it when asked."""
    image = Image.new("RGB", (640, 480), colour)
    exif = Image.Exif()
    if taken is not None:
        local = taken.astimezone(dt.timezone(dt.timedelta(minutes=settings.EVIDENCE_CAMERA_UTC_OFFSET_MINUTES)))
        exif[0x0132] = local.strftime("%Y:%m:%d %H:%M:%S")
        exif.get_ifd(0x8769)[0x9003] = local.strftime("%Y:%m:%d %H:%M:%S")
    if gps:
        def dms(value: float):
            d = int(value); m = int((value - d) * 60); s = round(((value - d) * 60 - m) * 60, 4)
            return (float(d), float(m), s)
        exif.get_ifd(0x8825).update({1: "N", 2: dms(LAT), 3: "E", 4: dms(LON)})
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif)
    return out.getvalue()


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def send(client, ticket, content, *, who="citizen", **form):
    data = {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in form.items()}
    if who == "citizen":
        return client.post(f"/api/grievances/{ticket.id}/attachments", files={"file": ("p.jpg", content, "image/jpeg")}, data=data, headers=ticket.headers)
    return client.post(f"/api/review/{ticket.id}/attachments", files={"file": ("p.jpg", content, "image/jpeg")}, data=data, headers=OFFICER)


# ---- the rule itself ----

def test_a_live_capture_carries_the_position_read_with_it():
    p = gps_photo.position_of(picture(), lat=LAT, lon=LON, accuracy_m=12.34, live=True)
    assert (p.source, p.lat, p.lon, p.accuracy_m) == ("live", LAT, LON, 12.3)
    assert abs((p.taken_at - now()).total_seconds()) < 5  # the server's clock, not the phone's


def test_a_live_capture_without_a_position_is_refused():
    for lat, lon in ((None, None), (0, 0), (95, 10)):
        with pytest.raises(gps_photo.Refused) as refused:
            gps_photo.position_of(picture(), lat=lat, lon=lon, accuracy_m=None, live=True)
        assert refused.value.code == "no_location"


def test_a_file_needs_its_own_position_and_a_recent_time():
    good = gps_photo.position_of(picture(gps=True, taken=now() - dt.timedelta(hours=2)), lat=None, lon=None, accuracy_m=None, live=False)
    assert good.source == "file" and abs(good.lat - LAT) < 1e-5 and abs(good.lon - LON) < 1e-5

    cases = {
        "no_location": picture(taken=now()),
        "no_time": picture(gps=True),
        "too_old": picture(gps=True, taken=now() - dt.timedelta(hours=settings.PHOTO_GPS_MAX_AGE_HOURS + 2)),
        "bad_time": picture(gps=True, taken=now() + dt.timedelta(hours=5)),
    }
    for code, content in cases.items():
        with pytest.raises(gps_photo.Refused) as refused:
            gps_photo.position_of(content, lat=None, lon=None, accuracy_m=None, live=False)
        assert refused.value.code == code


def test_a_file_cannot_borrow_a_position_from_the_form():
    with pytest.raises(gps_photo.Refused):
        gps_photo.position_of(picture(taken=now()), lat=LAT, lon=LON, accuracy_m=5, live=False)


def test_a_repair_photo_cannot_be_older_than_its_complaint():
    taken = now() - dt.timedelta(hours=6)
    with pytest.raises(gps_photo.Refused) as refused:
        gps_photo.position_of(picture(gps=True, taken=taken), lat=None, lon=None, accuracy_m=None, live=False, not_before=now() - dt.timedelta(hours=2))
    assert refused.value.code == "before_complaint"


def test_with_the_rule_off_or_not_required_a_plain_photo_passes(monkeypatch):
    assert gps_photo.position_of(picture(), lat=None, lon=None, accuracy_m=None, live=False, required=False) is None
    monkeypatch.setattr(settings, "PHOTO_GPS_REQUIRED", False)
    assert gps_photo.position_of(picture(), lat=None, lon=None, accuracy_m=None, live=False) is None
    assert gps_photo.position_of(picture(), lat=None, lon=None, accuracy_m=None, live=True, required=True) is None


def test_the_band_is_added_under_the_picture_and_covers_nothing():
    plain = picture()
    text = gps_photo.lines(locality="Vazirabad", taluka="Nanded", lat=LAT, lon=LON, accuracy_m=12, taken_at=now(), ticket_id="NVR-000001", by="Citizen", source="live")
    assert text[0] == "Vazirabad, Nanded taluka" and "19.152789" in text[1] and "+/- 12 m" in text[1] and "NVR-000001" in text[2] and "Live capture" in text[2]
    stamped = Image.open(io.BytesIO(gps_photo.stamp(plain, text)))
    before = Image.open(io.BytesIO(plain))
    assert stamped.width == before.width and stamped.height > before.height
    assert stamped.getpixel((5, stamped.height - 3)) != before.getpixel((5, before.height - 3))  # the band, not the picture
    r, g, b = stamped.getpixel((320, 240)); o = before.getpixel((320, 240))
    assert max(abs(r - o[0]), abs(g - o[1]), abs(b - o[2])) < 12  # the picture itself is untouched
    assert gps_photo.lines(locality="वजीराबाद", taluka=None, lat=LAT, lon=LON, accuracy_m=None, taken_at=now(), ticket_id="NVR-000001", by="Officer", source="file")[0].startswith("Lat ")


# ---- through the API ----

def test_the_citizen_endpoint_refuses_a_plain_photo_and_says_why(client, file_ticket):
    ticket = file_ticket(draft(), category("C001"))
    refused = send(client, ticket, picture())
    assert refused.status_code == 422 and refused.json()["error"]["message"].startswith("no_location:")
    old = send(client, ticket, picture(gps=True, taken=now() - dt.timedelta(days=3)))
    assert old.status_code == 422 and old.json()["error"]["message"].startswith("too_old:")
    assert send(client, ticket, picture(), live=True).status_code == 422  # live, but no position came with it


def test_a_live_photo_is_stored_with_its_position_and_shown_with_the_band(client, file_ticket, db):
    ticket = file_ticket(draft(), category("C001"))
    added = send(client, ticket, picture(), live=True, lat=LAT, lon=LON, accuracy_m=14)
    assert added.status_code == 201 and added.json()["position_source"] == "live"
    row = db.get(Attachment, added.json()["id"])
    assert (float(row.lat), float(row.lon), float(row.accuracy_m), row.position_source) == (LAT, LON, 14.0, "live")
    stored = Image.open(attachments._folder() / row.file_name)
    assert stored.size == (640, 480) and not stored.getexif()  # the stored file stays the clean picture

    audit = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket.id, AuditLog.action == "photo_added").order_by(AuditLog.audit_id.desc())).first()
    assert audit.output["position_source"] == "live"
    assert "19.15" not in str(audit.output) + (audit.reason or "")  # how it was obtained, never where

    seen = client.get(f"/api/review/{ticket.id}/attachments/{row.id}", headers=OFFICER)
    assert seen.status_code == 200
    assert Image.open(io.BytesIO(seen.content)).height > 480  # the band under the picture
    mine = client.get(f"/api/grievances/{ticket.id}/attachments/{row.id}", headers=ticket.headers)
    assert Image.open(io.BytesIO(mine.content)).height > 480
    listed = client.get(f"/api/review/{ticket.id}", headers=OFFICER).json()["photos"]
    assert [p["position_source"] for p in listed if p["id"] == row.id] == ["live"]


def test_a_file_with_camera_position_is_accepted(client, file_ticket, db):
    ticket = file_ticket(draft(), category("C001"))
    added = send(client, ticket, picture(gps=True, taken=now() - dt.timedelta(minutes=20)))
    assert added.status_code == 201 and added.json()["position_source"] == "file"
    row = db.get(Attachment, added.json()["id"])
    assert abs(float(row.lat) - LAT) < 1e-5 and row.accuracy_m is None


def test_the_photo_check_answers_before_there_is_a_complaint(client, file_ticket):
    ticket = file_ticket(draft(), category("C001"))
    ok = client.post("/api/grievances/photo-check", files={"file": ("p.jpg", picture(gps=True, taken=now()), "image/jpeg")}, headers=ticket.headers)
    assert ok.status_code == 200 and ok.json()["position_source"] == "file" and abs(ok.json()["lat"] - LAT) < 1e-5
    bad = client.post("/api/grievances/photo-check", files={"file": ("p.jpg", picture(), "image/jpeg")}, headers=ticket.headers)
    assert bad.status_code == 422 and bad.json()["error"]["message"].startswith("no_location:")
    assert client.post("/api/grievances/photo-check", files={"file": ("p.txt", b"hello", "text/plain")}, headers=ticket.headers).status_code == 422


def test_the_officer_needs_a_gps_photo_too_and_the_map_is_audited(client, file_ticket, db):
    ticket = file_ticket(draft(), category("C001"))
    assert send(client, ticket, picture(), who="officer").status_code == 422
    added = send(client, ticket, picture(colour=(40, 40, 40)), who="officer", live=True, lat=LAT + 0.001, lon=LON, accuracy_m=8)
    assert added.status_code == 201 and added.json()["position_source"] == "live"

    t = db.get(Ticket, ticket.id)
    t.lat, t.lon = LAT, LON
    db.commit()
    before = db.scalar(select(AuditLog.audit_id).order_by(AuditLog.audit_id.desc()).limit(1))
    shown = client.post(f"/api/review/{ticket.id}/attachments/{added.json()['id']}/map", headers=OFFICER)
    body = shown.json()
    assert shown.status_code == 200 and body["photo"]["source"] == "live" and abs(body["photo"]["lat"] - (LAT + 0.001)) < 1e-6
    assert 100 < body["distance_m"] < 125 and body["reported"] == {"lat": LAT, "lon": LON}
    row = db.scalars(select(AuditLog).where(AuditLog.audit_id > before, AuditLog.action == "opened_photo_map")).one()
    assert row.actor_type == "HUMAN_OFFICER" and "19.15" not in str(row.output) + row.reason
    assert client.post(f"/api/review/{ticket.id}/attachments/999999/map", headers=OFFICER).status_code == 404


def test_a_protected_complaint_is_not_asked_for_a_location_and_gets_no_band(client, file_ticket, db):
    ticket = file_ticket(draft(**CHILD), category("C018", 0.96))
    assert attachments.known_protected(db, db.get(Ticket, ticket.id))
    added = send(client, ticket, picture())
    assert added.status_code == 201 and added.json()["position_source"] is None
    with_position = send(client, ticket, picture(colour=(10, 80, 160)), live=True, lat=LAT, lon=LON)
    assert with_position.status_code == 201
    seen = client.get(f"/api/grievances/{ticket.id}/attachments/{with_position.json()['id']}", headers=ticket.headers)
    assert Image.open(io.BytesIO(seen.content)).height == 480  # no place, position or time on the picture
    assert client.post(f"/api/review/{ticket.id}/attachments/{with_position.json()['id']}/map", headers=OFFICER).status_code == 403


def test_the_exact_location_is_kept_with_its_accuracy(db):
    from app.routers.intake import Location
    assert Location(lat=LAT, lon=LON, accuracy_m=9.4).accuracy_m == 9.4
    assert Location(lat=LAT, lon=LON).accuracy_m is None
    assert {"location_accuracy_m"} <= set(Ticket.__table__.columns.keys())
    assert {"accuracy_m", "position_source"} <= set(Attachment.__table__.columns.keys())


def test_the_map_of_the_complaints_location_is_audited_and_private(client, file_ticket, db):
    ticket = file_ticket(draft(), category("C001"))
    assert client.post(f"/api/review/{ticket.id}/location/map", headers=OFFICER).status_code == 409  # nothing shared
    t = db.get(Ticket, ticket.id)
    t.lat, t.lon, t.location_accuracy_m = LAT, LON, 9
    db.commit()
    shown = client.post(f"/api/review/{ticket.id}/location/map", headers=OFFICER)
    assert shown.status_code == 200 and shown.json() == {"lat": LAT, "lon": LON, "accuracy_m": 9.0, "place": "Vazirabad, Nanded"}
    row = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket.id, AuditLog.action == "opened_location_map")).one()
    assert row.actor_type == "HUMAN_OFFICER" and "19.15" not in str(row.output) + row.reason
    assert client.post("/api/review/NVR-999999/location/map", headers=OFFICER).status_code == 404

    hidden = file_ticket(draft(**CHILD), category("C018", 0.96))
    h = db.get(Ticket, hidden.id)
    h.lat, h.lon = LAT, LON
    db.commit()
    assert client.post(f"/api/review/{hidden.id}/location/map", headers=OFFICER).status_code == 403
    assert client.post(f"/api/review/{hidden.id}/location/map", headers={"Authorization": "Bearer reviewer-test"}).status_code == 200

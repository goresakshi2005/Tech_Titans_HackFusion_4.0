"""Extension 4: field verification and anti-spoofing (docs/DECISIONS.md #183). A photo of finished work is compared
with the complaint. The officer sees what matched, what looks suspicious and what remains uncertain; a doubtful photo
waits for a human reviewer; nothing here proves a repair or changes a status by itself."""
from __future__ import annotations

import datetime as dt
import importlib.util
import io
from pathlib import Path

import pytest
from PIL import Image, ImageFilter
from sqlalchemy import select, text

from app.db.models import Attachment
from tests.test_graph import OFFICER, category, draft
from tests.test_n7 import send, uploads  # noqa: F401 - a fixture and a helper

spec = importlib.util.spec_from_file_location("make_sample_photos", Path(__file__).resolve().parents[3] / "scripts" / "make_sample_photos.py")
samples = importlib.util.module_from_spec(spec)
spec.loader.exec_module(samples)

LAT, LON = 19.153, 77.321


def jpeg(picture: Image.Image, taken: dt.datetime | None = None, lat: float | None = None, lon: float | None = None) -> bytes:
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=88, exif=samples.camera(taken, lat, lon))
    return out.getvalue()


@pytest.fixture(scope="module")
def street():
    return {"before": samples.street(1, True, grain=11), "after": samples.street(1, False, grain=12), "elsewhere": samples.street(8, False, grain=13)}


@pytest.fixture
def pothole(file_ticket, client, db, street):
    """A pothole complaint with the citizen's photo and the place they shared."""
    db.execute(text("DELETE FROM attachments"))  # photos of earlier tests would count as "already used elsewhere"
    t = file_ticket(draft(), category("C001"))
    db.execute(text("UPDATE tickets SET lat = :lat, lon = :lon WHERE ticket_id = :t"), {"lat": LAT, "lon": LON, "t": t.id})
    db.commit()
    assert send(client, t, jpeg(street["before"])).status_code == 201
    t.now = dt.datetime.now()
    return t


def add(client, t, content):
    r = send(client, t, content, headers=OFFICER, side="review")
    assert r.status_code == 201, r.text
    return r.json()


def test_a_plausible_repair_shows_what_matched_and_what_changed(pothole, client, street):
    photo = add(client, pothole, jpeg(street["after"], pothole.now + dt.timedelta(hours=3), LAT + 0.0004, LON))
    report = photo["evidence"]
    assert report["result"] == "plausible" and report["suspicious"] == [] and report["uncertain"] == [] and photo["review"] is None
    said = " ".join(report["matched"])
    assert "same view as the citizen's photo" in said and "lower centre" in said  # where the pothole was
    assert "after the complaint was filed" in said and "within" in said and "not used on any other complaint" in said
    assert report["advice_only"] is True and "cannot prove" in report["note"]

    p = pothole.packet()
    assert p["status"] in ("ASSIGNED", "IN_PROGRESS")  # the check changed nothing
    assert [x["review"] for x in p["photos"] if x["kind"] == "officer_after"] == [None]
    row = next(a for a in p["audit"] if a["action"] == "evidence_checked")
    assert row["output"]["result"] == "plausible" and "status was not changed" in row["reason"]
    assert pothole.act("resolve", proof=False, resolution_text="Pothole patched.").json()["status"] == "RESOLVED_PENDING_CONFIRMATION"
    assert len([x for x in pothole.seen_by_citizen()["photos"] if x["kind"] == "officer_after"]) == 1


@pytest.mark.parametrize("fake, words", [
    (lambda s: s["before"], "same picture as the citizen's own photo"),
    (lambda s: s["before"].crop((260, 330, 1040, 880)), "cut-out part of the citizen's photo"),
])
def test_a_reused_or_cropped_photo_goes_to_a_human_reviewer(pothole, client, street, db, fake, words):
    photo = add(client, pothole, jpeg(fake(street)))
    report = photo["evidence"]
    assert report["result"] == "needs_review" and photo["review"] == "pending"
    assert any(words in s for s in report["suspicious"])
    # No camera data is a reason to ask for more, listed apart from what is suspicious.
    assert any("no time" in u for u in report["uncertain"]) and any("no position" in u for u in report["uncertain"])
    assert not any("time" in s or "position" in s for s in report["suspicious"])

    p = pothole.packet()
    [alert] = [e for e in p["escalations"] if e["kind"] == "evidence_review"]
    assert alert["acknowledged"] is False and "human review" in alert["reason"] and p["sla"]["escalation_level"] == 0
    # The citizen is not shown a doubtful photo as if it were proof, and cannot fetch it either.
    assert [x for x in pothole.seen_by_citizen()["photos"] if x["kind"] == "officer_after"] == []
    assert client.get(f"/api/grievances/{pothole.id}/attachments/{photo['id']}", headers=pothole.headers).status_code == 404
    # Nobody can mark the complaint resolved before a person has looked.
    blocked = pothole.act("resolve", proof=False, resolution_text="Pothole patched.")
    assert blocked.status_code == 409 and "reviewer" in blocked.json()["error"]["message"]
    assert pothole.department_completes(proof=False).json()["status"] in ("ASSIGNED", "IN_PROGRESS")

    review = lambda **body: client.post(f"/api/review/{pothole.id}/attachments/{photo['id']}/review", json=body, headers=OFFICER)  # noqa: E731
    assert review(decision="reject").status_code == 422  # a reason is required
    assert client.post(f"/api/review/{pothole.id}/attachments/{photo['id']}/review", json={"decision": "reject", "note": "x y z"}).status_code == 401
    assert review(decision="reject", note="Same picture as the citizen sent. Ramesh, 9876543210, must send a new one.").json()["review"] == "rejected"
    assert review(decision="accept", note="Changed my mind.").status_code == 409  # decided once
    p = pothole.packet()
    shown = next(x for x in p["photos"] if x["id"] == photo["id"])
    assert shown["review"] == "rejected" and "9876543210" not in shown["review_note"]
    assert [e["acknowledged"] for e in p["escalations"] if e["kind"] == "evidence_review"] == [True]
    assert any(a["action"] == "evidence_rejected" and a["actor_type"] == "HUMAN_OFFICER" for a in p["audit"])
    assert [x for x in pothole.seen_by_citizen()["photos"] if x["kind"] == "officer_after"] == []  # a rejected photo stays hidden
    # A rejected photo is not proof: the office must show a new one before it can resolve (docs/DECISIONS.md #189).
    again = pothole.act("resolve", proof=False, resolution_text="Pothole patched.")
    assert again.status_code == 409 and "photo of the finished work" in again.json()["error"]["message"]
    assert pothole.act("resolve", resolution_text="Pothole patched.").json()["status"] == "RESOLVED_PENDING_CONFIRMATION"


def test_a_reviewer_may_accept_a_doubtful_photo_after_looking(pothole, client, street):
    photo = add(client, pothole, jpeg(street["before"]))
    r = client.post(f"/api/review/{pothole.id}/attachments/{photo['id']}/review", json={"decision": "accept", "note": "Checked on site by phone."}, headers=OFFICER)
    assert r.json()["review"] == "accepted"
    assert len([x for x in pothole.seen_by_citizen()["photos"] if x["kind"] == "officer_after"]) == 1
    assert pothole.act("resolve", proof=False, resolution_text="Pothole patched.").status_code == 200


def test_another_place_and_an_old_date_are_suspicious(pothole, client, street):
    report = add(client, pothole, jpeg(street["elsewhere"], pothole.now - dt.timedelta(days=40), LAT + 0.054, LON + 0.01))["evidence"]
    assert report["result"] == "needs_review"
    assert any("before the complaint was filed" in s for s in report["suspicious"])
    assert any("km from the place the citizen reported" in s for s in report["suspicious"])
    # A different angle is not held against the photo.
    assert any("could not be lined up" in u and "does not mean another place" in u for u in report["uncertain"])


def test_missing_camera_data_or_a_blurred_picture_only_asks_for_more(pothole, client, street):
    blurred = street["elsewhere"].filter(ImageFilter.GaussianBlur(9))
    photo = add(client, pothole, jpeg(blurred))
    report = photo["evidence"]
    assert report["result"] == "more_evidence" and report["suspicious"] == [] and photo["review"] is None
    said = " ".join(report["uncertain"])
    assert "blurred" in said and "no time" in said and "no position" in said
    assert [e for e in pothole.packet()["escalations"] if e["kind"] == "evidence_review"] == []
    assert pothole.act("resolve", proof=False, resolution_text="Pothole patched.").status_code == 200  # uncertain is not an accusation


def test_a_photo_already_used_on_another_complaint_is_found(pothole, client, street, file_ticket):
    first = add(client, pothole, jpeg(street["after"], pothole.now + dt.timedelta(hours=3), LAT, LON))
    assert first["evidence"]["result"] == "plausible"
    other = file_ticket(draft(locality="Taroda"), category("C001"))
    again = add(client, other, jpeg(street["after"], pothole.now + dt.timedelta(hours=4)))
    assert again["review"] == "pending"
    assert any(f"already used on another complaint ({pothole.id})" in s for s in again["evidence"]["suspicious"])
    assert any("sent no photo" in u for u in again["evidence"]["uncertain"])


def test_a_citizens_gps_photo_keeps_its_position_in_the_row_not_in_the_file(pothole, client, street, db, uploads):  # noqa: F811
    send(client, pothole, jpeg(street["before"], pothole.now, LAT, LON))
    add(client, pothole, jpeg(street["after"], pothole.now + dt.timedelta(hours=1), LAT, LON))
    rows = db.scalars(select(Attachment).where(Attachment.ticket_id == pothole.id).order_by(Attachment.id)).all()
    for row in rows:
        assert row.phash and Image.open(uploads / row.file_name).getexif().get_ifd(0x8825) == {}  # the stored file has no camera data
        if row.kind == "citizen_before":
            # Since docs/DECISIONS.md #198 the citizen's photo keeps where and when it was taken, beside the clean file.
            # The first has no camera data (the rule is off in these tests); the second came with its own.
            assert row.evidence is None and (row.position_source, row.taken_at is None, row.lat is None) in ((None, True, True), ("file", False, False))
        else:
            assert row.taken_at is not None and float(row.lat) == LAT

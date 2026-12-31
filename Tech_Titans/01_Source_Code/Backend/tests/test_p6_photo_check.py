"""The AI's opinion on before and after photos (P6). It is advice: nothing here may change a ticket. Photos of a
protected complaint are never sent, and with the setting off no photo is sent at all."""
from __future__ import annotations

import io

import pytest
from PIL import Image
from sqlalchemy import select, text as sql

from app.agents.schemas import PhotoCheck
from app.config import settings
from app.db.models import AuditLog, Ticket
from app.services import photo_check
from app.services.llm import LLMResult, LLMUnavailable
from tests.test_graph import CHILD, OFFICER, category, draft
from tests.test_n7 import photo, pothole, send, uploads  # noqa: F401 - fixtures and helpers

FIXED = PhotoCheck(verdict="looks_fixed", same_place="yes", confidence=0.9, note="The pothole  appears filled. Call 9876543210.")


@pytest.fixture
def ai(monkeypatch):
    """Turns the check on with a fake AI. `ai.reply` is the answer or an exception; `ai.calls` is what was sent."""
    class Fake:
        reply: object = FIXED
        calls: list[dict] = []

    fake = Fake()
    fake.calls = []

    def call(system, user, schema, *, images=(), **_):
        fake.calls.append({"user": user, "images": list(images)})
        if isinstance(fake.reply, Exception):
            raise fake.reply
        return LLMResult(output=fake.reply, model="fake-vision", usage={"input": 600, "output": 40})

    monkeypatch.setattr(settings, "PHOTO_CHECK_ENABLED", True)
    monkeypatch.setattr(photo_check, "call_structured", call)
    return fake


def both(client, ticket):
    assert send(client, ticket, photo(size=(2000, 1500))).status_code == 201
    assert send(client, ticket, photo("PNG"), headers=OFFICER, side="review", name="a.png", mime="image/png").status_code == 201


def rows(db, ticket_id):
    db.expire_all()
    return db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.step == "photo_check").order_by(AuditLog.audit_id)).all()


def state(db, ticket_id):
    return tuple(db.execute(sql("SELECT status, route, priority_label, assignee, resolution_text, closed_at FROM tickets WHERE ticket_id = :t"), {"t": ticket_id}).one())


def test_opinion_appears_after_the_second_photo_and_changes_nothing(client, pothole, ai, db):
    send(client, pothole, photo())
    assert ai.calls == [] and pothole.packet()["photo_check"] is None  # one photo is not a pair
    before = state(db, pothole.id)
    send(client, pothole, photo("PNG"), headers=OFFICER, side="review", name="a.png", mime="image/png")
    call, = ai.calls
    assert "Potholes" in call["user"] and len(call["images"]) == 2
    assert state(db, pothole.id) == before
    shown = pothole.packet()["photo_check"]
    assert (shown["verdict"], shown["same_place"], shown["confidence"], shown["advice_only"]) == ("looks_fixed", "yes", 0.9, True)
    assert pothole.seen_by_citizen()["photo_check"] == {"verdict": "looks_fixed", "advice_only": True}  # no note, no number
    row, = rows(db, pothole.id)
    assert (row.actor_type, row.actor_id, row.action, row.model, float(row.confidence)) == ("AI_SYSTEM", "photo_check_agent", "photo_checked", "fake-vision", 0.9)
    assert "status was not changed" in row.reason and row.output["usage"] == {"input": 600, "output": 40}


def test_what_is_sent_is_small_and_what_is_kept_has_no_phone_number(client, pothole, ai, db):
    both(client, pothole)
    for data, mime in ai.calls[0]["images"]:
        picture = Image.open(io.BytesIO(data))
        assert mime == "image/jpeg" and max(picture.size) <= photo_check.MAX_SIDE and not picture.getexif()
    assert "Ramesh" not in ai.calls[0]["user"] and "9876543210" not in ai.calls[0]["user"]
    note = rows(db, pothole.id)[0].output["note"]
    assert "9876543210" not in note and note.startswith("The pothole appears filled.")


@pytest.mark.parametrize("answer", [
    PhotoCheck(verdict="looks_fixed", same_place="yes", confidence=0.4, note="Probably."),
    PhotoCheck(verdict="looks_fixed", same_place="no", confidence=0.95, note="A different road."),
])
def test_weak_or_wrong_place_opinion_is_shown_as_cannot_tell(client, pothole, ai, db, answer):
    ai.reply = answer
    both(client, pothole)
    assert pothole.packet()["photo_check"]["verdict"] == "cannot_tell"
    assert rows(db, pothole.id)[0].output["model_verdict"] == "looks_fixed"


def test_protected_complaint_sends_no_photo(client, file_ticket, ai, db):
    child = file_ticket(draft(**CHILD), category("C018"))
    both(client, child)
    assert ai.calls == [] and rows(db, child.id) == []
    assert child.packet()["photo_check"] is None and child.packet()["photo_check_possible"] is False
    assert child.seen_by_citizen()["photos_go_to_ai"] is False
    assert client.post(f"/api/review/{child.id}/photo-check", headers=OFFICER).status_code == 409
    assert ai.calls == []


def test_unclassified_complaint_sends_no_photo(client, file_ticket, ai, db):
    unknown = file_ticket(draft())  # classification fails, so the ticket has no category
    assert db.get(Ticket, unknown.id).category_id is None
    both(client, unknown)
    assert ai.calls == [] and unknown.packet()["photo_check"] is None


def test_switched_off_sends_nothing(client, pothole, ai, monkeypatch, db):
    monkeypatch.setattr(settings, "PHOTO_CHECK_ENABLED", False)
    both(client, pothole)
    assert ai.calls == [] and rows(db, pothole.id) == [] and pothole.packet()["photo_check"] is None
    assert pothole.seen_by_citizen()["photos_go_to_ai"] is False
    assert client.post(f"/api/review/{pothole.id}/photo-check", headers=OFFICER).status_code == 409


@pytest.mark.parametrize("code", ["refusal", "timeout"])
def test_ai_failure_shows_no_opinion_and_changes_nothing(client, pothole, ai, db, code):
    ai.reply = LLMUnavailable(code)
    send(client, pothole, photo())
    before = state(db, pothole.id)
    assert send(client, pothole, photo(), headers=OFFICER, side="review").status_code == 201  # the upload itself still works
    assert state(db, pothole.id) == before and pothole.packet()["photo_check"] is None
    row, = rows(db, pothole.id)
    assert (row.action, row.rule_id) == ("photo_check_failed", "R7_LLM_UNAVAILABLE") and code in row.reason


def test_a_new_photo_makes_the_old_opinion_go_and_asks_again(client, pothole, ai, db):
    both(client, pothole)
    ai.reply = PhotoCheck(verdict="not_fixed", same_place="yes", confidence=0.8, note="The hole is still open.")
    send(client, pothole, photo(), headers=OFFICER, side="review")
    assert len(ai.calls) == 2 and pothole.packet()["photo_check"]["verdict"] == "not_fixed"
    assert [r.output["verdict"] for r in rows(db, pothole.id)] == ["looks_fixed", "not_fixed"]


def test_officer_can_ask_again_and_the_citizen_can_still_dispute(client, pothole, ai, db):
    both(client, pothole)
    again = client.post(f"/api/review/{pothole.id}/photo-check", headers=OFFICER)
    assert again.status_code == 200 and again.json()["checked"] is True and again.json()["photo_check"]["verdict"] == "looks_fixed"
    assert len(ai.calls) == 2
    assert client.post(f"/api/review/{pothole.id}/photo-check").status_code == 401
    pothole.department_completes()
    assert db.get(Ticket, pothole.id).status == "RESOLVED_PENDING_CONFIRMATION"  # "looks fixed" closed nothing
    assert pothole.dispute().status_code in (200, 202)


def test_the_privacy_notice_is_a_different_one_while_photos_may_go_to_the_ai(client, ai, monkeypatch):
    on = client.get("/api/consent").json()
    assert on == {"version": settings.CONSENT_VERSION + "+photo-check", "photo_check": True}
    person = client.post("/api/citizens", json={"consent": True}).json()
    assert person["consent_version"] == on["version"]
    monkeypatch.setattr(settings, "PHOTO_CHECK_ENABLED", False)
    assert client.get("/api/consent").json() == {"version": settings.CONSENT_VERSION, "photo_check": False}


def test_erasing_the_citizen_removes_the_opinion(client, pothole, ai, db):
    both(client, pothole)
    citizen_id = pothole.headers["X-Citizen-Id"]
    assert client.post(f"/api/citizens/{citizen_id}/erase", headers=pothole.headers).status_code == 200
    assert pothole.packet()["photo_check"] is None  # its "before" photo is gone, so the opinion is about nothing

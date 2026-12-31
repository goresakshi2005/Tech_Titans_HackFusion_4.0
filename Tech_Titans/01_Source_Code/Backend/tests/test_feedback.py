"""The citizen rates a proposed resolution and says why (docs/DECISIONS.md #200)."""
from sqlalchemy import select

from app.db.models import AuditLog, ResolutionFeedback
from tests.test_graph import category, draft


def resolved(file_ticket):
    t = file_ticket(draft(), category("C001"))
    t.department_completes()
    assert t.packet()["status"] == "RESOLVED_PENDING_CONFIRMATION"
    return t


def confirm(client, t, **body):
    return client.post(f"/api/grievances/{t.id}/confirm", json=body, headers=t.headers)


def dispute(client, t, **body):
    return client.post(f"/api/grievances/{t.id}/dispute", json=body, headers=t.headers)


def test_a_satisfied_citizen_closes_the_complaint_and_the_rating_is_kept(client, file_ticket, db):
    t = resolved(file_ticket)
    assert confirm(client, t, rating=4, reason_text="Fixed, but it took a week.").json()["status"] == "CLOSED"
    packet = t.packet()
    assert [(f["fixed"], f["rating"], f["reason"]) for f in packet["feedback"]] == [(True, 4, "Fixed, but it took a week.")]
    row = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.action == "rated_resolution")).one()
    assert row.output == {"rating": 4, "fixed": True, "gave_reason": True} and "took a week" not in (row.reason or "")


def test_a_low_rating_needs_a_reason_and_changes_nothing_without_one(client, file_ticket, db):
    t = resolved(file_ticket)
    assert confirm(client, t, rating=2).status_code == 422
    assert confirm(client, t, rating=1, reason_text="  ").status_code == 422
    assert t.packet()["status"] == "RESOLVED_PENDING_CONFIRMATION" and t.packet()["feedback"] == []
    assert confirm(client, t, rating=0).status_code == 422 and confirm(client, t, rating=6).status_code == 422
    assert confirm(client, t, rating=5).json()["status"] == "CLOSED"  # a high rating needs no words


def test_confirming_without_a_rating_still_closes(file_ticket, db):
    t = resolved(file_ticket)
    assert t.confirm().json()["status"] == "CLOSED"
    assert db.scalars(select(ResolutionFeedback).where(ResolutionFeedback.ticket_id == t.id)).all() == []


def test_not_fixed_reopens_for_an_officer_with_the_rating(client, file_ticket, db):
    t = resolved(file_ticket)
    assert dispute(client, t, reason_text="The pothole is still there. Call me on 9876543210.", rating=1).json()["status"] == "REOPENED"
    packet = t.packet()
    assert packet["route"] == "human" and packet["status"] in ("REOPENED", "UNDER_REVIEW")  # spec R6: an officer decides
    (f,) = packet["feedback"]
    assert f["fixed"] is False and f["rating"] == 1 and "pothole is still there" in f["reason"] and "9876543210" not in f["reason"]
    assert dispute(client, resolved(file_ticket), reason_text="Still broken.", rating=9).status_code == 422


def test_a_rating_only_on_a_proposed_resolution_and_only_by_the_owner(client, file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    assert confirm(client, t, rating=5).status_code >= 400  # nothing was resolved yet
    other = file_ticket(draft(locality="Shivaji Nagar", description_en="The footpath tiles outside the bus stand are broken."), category("C001"))
    r = resolved(file_ticket)
    assert client.post(f"/api/grievances/{r.id}/confirm", json={"rating": 5}, headers=other.headers).status_code == 404
    assert db.scalars(select(ResolutionFeedback).where(ResolutionFeedback.ticket_id.in_([t.id, other.id, r.id]))).all() == []


def test_satisfaction_figures_are_counts_only(client, file_ticket, db):
    from sqlalchemy import text
    from tests.test_graph import OFFICER
    db.execute(text("DELETE FROM resolution_feedback"))  # the ratings of earlier tests
    db.commit()
    a, b = resolved(file_ticket), resolved(file_ticket)
    confirm(client, a, rating=5)
    dispute(client, b, reason_text="The pothole is still there, says Ramesh.", rating=1)
    s = client.get("/api/analytics", headers=OFFICER).json()["satisfaction"]
    assert (s["rated"], s["average"], s["not_fixed"], s["not_fixed_share"], s["low"]) == (2, 3.0, 1, 0.5, 1)
    assert [r["count"] for r in s["by_rating"]] == [1, 0, 0, 0, 1]
    (d,) = s["by_department"]
    assert d["name"] == "Public Works Department" and d["rated"] == 2 and d["average"] == 3.0
    assert "pothole" not in str(s) and "Ramesh" not in str(s)
    tile = client.get("/api/analytics/overview", headers=OFFICER).json()["satisfaction"]
    assert tile == {"rated": 2, "average": 3.0, "not_fixed": 1, "not_fixed_share": 0.5, "days": 30}
    assert client.get("/api/analytics?department_id=D999", headers=OFFICER).json()["satisfaction"]["rated"] == 0

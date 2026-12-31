"""One resolution for the tickets of an incident (docs/DECISIONS.md #172)."""
from sqlalchemy import select

from app.config import settings
from app.db.models import AuditLog, Incident, Ticket
from tests.test_dedup import CHILD, leak, templates
from tests.test_graph import category, draft

OFFICER = {"Authorization": f"Bearer {settings.OFFICER_API_TOKEN}"}
TEXT = "The main pipeline was repaired on Monday."


def incident_of(client, filed) -> dict:
    name = filed.packet()["incident"]["id"]
    return next(i for i in client.get("/api/incidents", headers=OFFICER).json() if i["display_id"] == name)


def resolve(client, incident, text=TEXT, headers=OFFICER):
    return client.post(f"/api/incidents/{incident['incident_id']}/resolve", json={"resolution_text": text}, headers=headers)


def three_leaks(file_ticket):
    """Two with a department, and one the AI was unsure about, which waits for an officer."""
    a = file_ticket(leak(0), category("C003"))
    b = file_ticket(leak(1), category("C003"))
    c = file_ticket(leak(2), category("C003", 0.5))
    assert [t.packet()["status"] for t in (a, b, c)] == ["ASSIGNED", "ASSIGNED", "UNDER_REVIEW"]
    return a, b, c


def test_no_separate_confirmation_of_the_grouping_is_needed(client, file_ticket):
    a, b, c = three_leaks(file_ticket)  # docs/DECISIONS.md #199: a group is one problem from the moment it is grouped
    r = resolve(client, incident_of(client, a))
    assert "confirm first" not in str(r.json())


def test_resolves_the_tickets_with_a_department_and_leaves_the_rest(client, file_ticket, db):
    a, b, c = three_leaks(file_ticket)
    assert a.act("confirm_incident").status_code == 200
    incident = incident_of(client, a)
    assert [t["resolves_together"] for t in incident["tickets"]] == [True, True, False]

    # No photo of the repair yet: nothing is resolved, and each ticket says why (docs/DECISIONS.md #189).
    early = resolve(client, incident, TEXT).json()
    assert early["resolved"] == [] and all("photo of the finished work" in s["why"] for s in early["skipped"] if s["ticket_id"] in (a.id, b.id))
    a.add_proof()  # one photo of the one repair serves every complaint of the confirmed incident
    r = resolve(client, incident, "  " + TEXT + " Call Ramesh on 9876543210.  ")
    assert r.status_code == 200
    out = r.json()
    assert out["resolved"] == [a.id, b.id] and out["incident"] == incident["display_id"]
    assert out["skipped"] == [{"ticket_id": c.id, "why": "still waiting for an officer's decision"}]

    for t in (a, b):
        p = t.packet()
        assert p["status"] == "RESOLVED_PENDING_CONFIRMATION"  # waits for its own citizen: nothing is closed
        assert "RESOLUTION_PROPOSED" in templates(t)
        seen = t.seen_by_citizen()
        assert TEXT in seen["resolution_text"] and "9876543210" not in seen["resolution_text"]  # masked like a single resolve
        row = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "officer:resolve")).one()
        assert row.actor_type == "HUMAN_OFFICER" and row.output == {"incident": incident["display_id"], "resolved_together": 2}
    assert c.packet()["status"] == "UNDER_REVIEW" and "RESOLUTION_PROPOSED" not in templates(c)
    assert db.get(Incident, db.get(Ticket, a.id).incident_id).status == "OPEN"  # one ticket is still open

    # Each citizen answers for their own ticket.
    assert a.confirm().status_code == 200 and b.dispute().status_code == 200
    assert a.packet()["status"] == "CLOSED" and b.packet()["route"] == "human"

    again = resolve(client, incident_of(client, a))
    assert again.status_code == 409 and "no ticket" in again.json()["error"]["message"]


def test_a_sensitive_incident_is_never_resolved_together(client, file_ticket):
    a, b = file_ticket(draft(**CHILD), category("C018", 0.96)), file_ticket(draft(**CHILD), category("C018", 0.96))
    a.act("confirm_incident")
    r = resolve(client, incident_of(client, a))
    assert r.status_code == 409 and "one by one" in r.json()["error"]["message"]
    assert a.packet()["status"] == "UNDER_REVIEW"


def test_needs_a_text_an_officer_and_a_real_incident(client, file_ticket):
    a, b, c = three_leaks(file_ticket)
    a.act("confirm_incident")
    incident = incident_of(client, a)
    assert resolve(client, incident, "   ").status_code == 422
    assert resolve(client, incident, headers={}).status_code == 401
    assert resolve(client, incident, headers=a.headers).status_code == 401
    assert client.post("/api/incidents/00000000-0000-0000-0000-000000000000/resolve", json={"resolution_text": TEXT}, headers=OFFICER).status_code == 404
    assert a.packet()["status"] == "ASSIGNED"

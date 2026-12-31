"""Extension 5: silent citizens and poor connectivity (docs/DECISIONS.md #181). An unfinished report can be taken up
again; a message or a submission sent twice after a lost connection counts once; a citizen who does not answer is
reminded, an urgent case is put in front of an officer, and silence never closes anything."""
from __future__ import annotations

from sqlalchemy import func, select, text

from app.db.models import Escalation, Ticket
from app.services.sla_predictor import run_predictor
from tests.test_dispute import proposed  # noqa: F401 - a fixture
from tests.test_graph import OFFICER, category, draft


def citizen(client, name="Asha"):
    return {"X-Citizen-Id": client.post("/api/citizens", json={"display_name": name, "phone": "9876543210"}).json()["citizen_id"]}


def unfinished(client, headers):
    return client.get("/api/intake/sessions/unfinished", headers=headers).json()["session"]


def start(client, headers, text_="There is a pothole near the school.", **body):
    session = client.post("/api/intake/sessions", json={}, headers=headers).json()["session_id"]
    reply = client.post(f"/api/intake/{session}/message", json={"text": text_, **body}, headers=headers)
    return session, reply


# --- an unfinished report ---------------------------------------------------------------------------------------------

def test_an_unfinished_report_can_be_taken_up_again(client, fake_llm):
    fake_llm(draft(confirmation_summary="A pothole near the school in Vazirabad."))
    me, other = citizen(client), citizen(client, "Ravi")
    assert unfinished(client, me) is None
    session, _ = start(client, me)

    saved = unfinished(client, me)
    assert saved["session_id"] == session and saved["saved_at"] and "Nanded" in saved["talukas"]
    assert [t["role"] for t in saved["turns"]] == ["citizen", "assistant"]
    assert saved["turns"][0]["text"] == "There is a pothole near the school."
    assert saved["reply"]["draft"]["locality"] == "Vazirabad" and saved["reply"]["needs_clarification"] is False
    assert unfinished(client, other) is None  # a report belongs to the citizen who started it

    # Taken up on another day, or another device: the same session is submitted, nothing is typed again.
    ticket = client.post(f"/api/intake/{session}/confirm", json={}, headers=me).json()["ticket_id"]
    assert ticket.startswith("NVR-") and unfinished(client, me) is None


def test_a_report_the_citizen_drops_is_not_offered_again(client, fake_llm):
    fake_llm(draft())
    me = citizen(client)
    session, _ = start(client, me)
    assert client.post(f"/api/intake/{session}/discard", json={}, headers=citizen(client, "Ravi")).status_code == 404
    assert client.post(f"/api/intake/{session}/discard", json={}, headers=me).json() == {"discarded": True}
    assert unfinished(client, me) is None


# --- a connection that drops ----------------------------------------------------------------------------------------

def test_a_message_sent_again_counts_once(client, fake_llm):
    calls = fake_llm(draft(confirmation_summary="A pothole near the school."))
    me = citizen(client)
    session, first = start(client, me, client_message_id="message-0001")
    again = client.post(f"/api/intake/{session}/message", json={"text": "There is a pothole near the school.", "client_message_id": "message-0001"}, headers=me)
    assert again.status_code == 200 and again.json() == first.json()
    assert len(calls) == 1  # the AI was not asked a second time
    assert [t["role"] for t in unfinished(client, me)["turns"]] == ["citizen", "assistant"]


def test_a_submission_sent_again_gives_one_complaint_and_one_number(client, fake_llm, db):
    fake_llm(draft(), category("C001"))
    me = citizen(client)
    session, _ = start(client, me)
    before = db.scalar(select(func.count()).select_from(Ticket))
    # The first answer never reached the phone, so it tries again when the connection is back, and once more.
    numbers = [client.post(f"/api/intake/{session}/confirm", json={}, headers=me).json()["ticket_id"] for _ in range(3)]
    assert len(set(numbers)) == 1
    assert db.scalar(select(func.count()).select_from(Ticket)) == before + 1
    assert [c["ticket_id"] for c in client.get("/api/grievances", headers=me).json()] == numbers[:1]
    assert client.post(f"/api/intake/{session}/message", json={"text": "again"}, headers=me).status_code == 409


# --- a citizen who does not answer ----------------------------------------------------------------------------------

def ask(db, t, priority):
    """The complaint has an extra question open, as after a policy update, and the citizen was told."""
    db.execute(text("UPDATE tickets SET missing_fields = '{landmark}', priority_label = :p WHERE ticket_id = :t"), {"p": priority, "t": t.id})
    db.commit()


def backdate(client, t, hours):
    assert client.post("/api/admin/simulate/backdate", json={"ticket_id": t.id, "hours": hours}, headers=OFFICER).status_code == 200


def reminders(p, template):
    return [n for n in p["notifications"] if n["template_id"] == template and n["channel"] == "app"]


def test_an_unanswered_question_is_reminded_once_and_an_urgent_case_is_flagged(file_ticket, client, db):
    urgent, routine = file_ticket(draft(), category("C001")), file_ticket(draft(locality="Taroda"), category("C001"))
    ask(db, urgent, "HIGH")
    ask(db, routine, "MEDIUM")
    assert run_predictor()["reminded"] == []  # asked just now
    for t in (urgent, routine):
        backdate(client, t, 25)
    before = urgent.packet()
    assert sorted(run_predictor()["reminded"]) == sorted([urgent.id, routine.id])
    assert run_predictor()["reminded"] == []  # once

    p = urgent.packet()
    assert len(reminders(p, "DETAILS_REMINDER")) == 1 and "never closes it" in reminders(p, "DETAILS_REMINDER")[0]["message"]
    [flag] = [e for e in p["escalations"] if e["kind"] == "no_reply"]
    assert "not answered" in flag["reason"] and flag["acknowledged"] is False
    # Silence changed nothing else: same status, same level, still with the department.
    assert (p["status"], p["sla"]["escalation_level"], p["assignee"]) == (before["status"], before["sla"]["escalation_level"], before["assignee"])
    row = next(a for a in p["audit"] if a["action"] == "details_reminder")
    assert row["actor_type"] == "SCHEDULER" and row["output"]["flagged_for_officer"] is True

    calm = routine.packet()
    assert len(reminders(calm, "DETAILS_REMINDER")) == 1 and [e for e in calm["escalations"] if e["kind"] == "no_reply"] == []

    silent = client.get("/api/analytics/overview", headers=OFFICER).json()["silent"]
    assert [s["ticket_id"] for s in silent if s["ticket_id"] in (urgent.id, routine.id)] == [urgent.id]
    urgent.act("acknowledge_escalations")
    assert urgent.id not in [s["ticket_id"] for s in client.get("/api/analytics/overview", headers=OFFICER).json()["silent"]]


def test_silence_about_a_fix_is_never_agreement(proposed, client, db):  # noqa: F811
    t = proposed()
    db.execute(text("UPDATE tickets SET priority_label = 'HIGH' WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    backdate(client, t, 3 * 24 + 1)
    assert t.id in run_predictor()["reminded"]
    p = t.packet()
    assert len(reminders(p, "CONFIRM_REMINDER")) == 1
    assert [e["kind"] for e in p["escalations"]] == ["no_reply"] and "whether the fix worked" in p["escalations"][0]["reason"]

    backdate(client, t, 60 * 24)  # two more months without a word
    run_predictor()
    p = t.packet()
    assert p["status"] == "RESOLVED_PENDING_CONFIRMATION"  # the scheduler never closes it; only a person may
    assert len(reminders(p, "CONFIRM_REMINDER")) == 1
    assert db.scalar(select(func.count()).select_from(Escalation).where(Escalation.ticket_id == t.id, Escalation.kind == "no_reply")) == 1

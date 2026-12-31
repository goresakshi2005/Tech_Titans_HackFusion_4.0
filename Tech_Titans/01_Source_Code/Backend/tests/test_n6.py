"""Phase 2, milestone N6: draft reply, incident brief, daily briefing, distress filter, corrected transcript and
the four-level escalation ladder (docs/DECISIONS.md #125 to #130)."""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select, text

from app.agents.schemas import Briefing, DraftReply, IncidentBrief
from app.config import settings
from app.db.models import AuditLog, Escalation, Insight, Ticket
from app.services import officer_help
from app.services.llm import LLMResult, LLMUnavailable
from app.services.sla_predictor import run_predictor
from app.tools.registry import level_name
from tests.conftest import FAKE_USAGE
from tests.test_dedup import leak
from tests.test_graph import CHILD, OFFICER, category, draft
from tests.test_sla import age, escalated_messages, water  # noqa: F401 - `water` is a fixture


@pytest.fixture
def ai(monkeypatch):
    """`ai(reply)` makes the officer-help AI answer with `reply` (a model instance or an exception). Returns the prompts sent."""

    def install(reply):
        calls = []

        def call(system, user, schema, **_):
            calls.append((system, user))
            if isinstance(reply, Exception):
                raise reply
            assert isinstance(reply, schema)
            return LLMResult(output=reply, model="fake-model", usage=FAKE_USAGE)

        monkeypatch.setattr(officer_help, "call_structured", call)
        return calls

    return install


def audit(db, step: str) -> AuditLog:
    return db.scalars(select(AuditLog).where(AuditLog.step == step).order_by(AuditLog.audit_id.desc())).first()


# --- #32 draft reply ---------------------------------------------------------------------------------------------

def ask_draft(client, ticket_id, instruction="The pothole was filled on Tuesday."):
    return client.post(f"/api/review/{ticket_id}/draft-reply", json={"instruction": instruction}, headers=OFFICER)


def test_draft_fills_the_box_and_sends_nothing(client, file_ticket, ai, db):
    t = file_ticket(draft(), category("C001"))
    before = t.packet()
    calls = ai(DraftReply(text="The pothole in your street has been filled. Please confirm whether the problem is solved."))
    r = ask_draft(client, t.id, "Filled. Call Ramesh on 9876543210 if needed.")
    assert r.status_code == 200 and r.json()["ai_generated"] is True and "filled" in r.json()["text"]
    assert "9876543210" not in calls[0][1] and "[PHONE]" in calls[0][1] and "English" in calls[0][0]
    after = t.packet()
    assert (after["status"], after["resolution_text"], len(after["notifications"])) == (before["status"], None, len(before["notifications"]))
    row = audit(db, "draft_reply")
    assert (row.actor_type, row.action, row.model) == ("AI_SYSTEM", "drafted", "fake-model") and row.output["usage"] == FAKE_USAGE
    assert "text" not in row.output and "filled" not in str(row.output)

    # Only the officer's own submit reaches the citizen, and it is recorded as the officer's.
    assert t.act("resolve", resolution_text=r.json()["text"] + " Thank you.").status_code == 200
    done = t.packet()
    assert done["status"] == "RESOLVED_PENDING_CONFIRMATION" and done["resolution_text"].endswith("Thank you.")
    assert [a["actor_type"] for a in done["audit"] if a["step"] == "officer:resolve"] == ["HUMAN_OFFICER"]


def test_draft_falls_back_when_the_ai_is_off_or_wrong(client, file_ticket, ai, db):
    t = file_ticket(draft(), category("C001"))
    r = ask_draft(client, t.id).json()  # no key in tests
    assert r["ai_generated"] is False and r["reason"] == "ai_unavailable" and t.id in r["text"]
    ai(LLMUnavailable("overloaded"))
    assert ask_draft(client, t.id).json()["ai_generated"] is False and audit(db, "draft_reply").action == "draft_reply_failed"
    ai(DraftReply(text="It will be repaired within 3 days."))  # a number nobody gave
    r = ask_draft(client, t.id).json()
    assert (r["ai_generated"], r["reason"]) == (False, "check_failed") and audit(db, "draft_reply").action == "draft_refused"
    ai(DraftReply(text="खड्डा भरला आहे."))  # wrong script for an English ticket
    assert ask_draft(client, t.id).json()["reason"] == "check_failed"


def test_draft_in_the_citizens_language_and_never_for_a_protected_ticket(client, file_ticket, ai):
    t = file_ticket(draft(language="mr"), category("C001"))
    calls = ai(DraftReply(text="तुमच्या रस्त्यावरील खड्डा भरला आहे. समस्या सुटली का ते कळवा."))
    assert ask_draft(client, t.id).json()["ai_generated"] is True and "Marathi" in calls[0][0]
    child = file_ticket(draft(**CHILD), category("C018", 0.96))
    calls = ai(DraftReply(text="x"))
    r = ask_draft(client, child.id).json()
    assert r == {"text": r["text"], "ai_generated": False, "reason": "protected"} and calls == []
    assert client.post(f"/api/review/{t.id}/draft-reply", json={"instruction": "x"}).status_code == 401


# --- #26 incident brief ------------------------------------------------------------------------------------------

@pytest.fixture
def incident(client, file_ticket):
    tickets = [file_ticket(leak(i), category("C003")) for i in range(3)]
    row = next(i for i in client.get("/api/incidents", headers=OFFICER).json() if i["ticket_count"] == 3 and tickets[0].id in [t["ticket_id"] for t in i["tickets"]])
    return row, [t.id for t in tickets]


def test_brief_is_stored_marked_and_cites_only_real_tickets(client, incident, ai, db):
    row, ids = incident
    assert row["can_brief"] is True and row["brief"] is None
    calls = ai(IncidentBrief(likely_cause="Likely one burst main pipeline.", affected_area="Vazirabad", suggested_action="Send one repair crew.",
                             cited_ticket_ids=[ids[0], "NVR-999999"]))
    r = client.post(f"/api/incidents/{row['incident_id']}/brief", headers=OFFICER)
    assert r.status_code == 200
    b = r.json()
    assert b["ai_generated"] is True and b["cited_ticket_ids"] == [ids[0]] and b["tickets_read"] == 3 and b["model"] == "fake-model"
    assert all(i in calls[0][1] for i in ids) and "Ramesh" not in calls[0][1] and "9876543210" not in calls[0][1]
    stored = db.scalars(select(Insight).where(Insight.kind == "incident_brief").order_by(Insight.id.desc())).first()
    assert stored.made_by == "AI_SYSTEM" and stored.scope["incident_id"] == row["incident_id"]
    a = audit(db, "incident_brief")
    assert (a.actor_type, a.action) == ("AI_SYSTEM", "briefed") and a.output["cited"] == [ids[0]] and a.output["usage"] == FAKE_USAGE
    listed = next(i for i in client.get("/api/incidents", headers=OFFICER).json() if i["incident_id"] == row["incident_id"])
    assert listed["brief"]["likely_cause"] == "Likely one burst main pipeline."
    assert all(i["kind"] != "incident_brief" for i in client.get("/api/insights", headers=OFFICER).json())


def test_brief_works_with_the_ai_off(client, incident, ai, db):
    row, ids = incident
    b = client.post(f"/api/incidents/{row['incident_id']}/brief", headers=OFFICER).json()
    assert b["ai_generated"] is False and b["model"] is None and b["cited_ticket_ids"] == ids
    assert b["likely_cause"].startswith("Not assessed. 3 people reported") and "Vazirabad" in b["affected_area"]
    ai(IncidentBrief(likely_cause="x", affected_area="y", suggested_action="z", cited_ticket_ids=["NVR-999999"]))  # cites nothing real
    b = client.post(f"/api/incidents/{row['incident_id']}/brief", headers=OFFICER).json()
    assert b["ai_generated"] is False and audit(db, "incident_brief").action == "brief_refused"


def test_no_brief_for_small_or_protected_incidents(client, file_ticket, ai):
    calls = ai(IncidentBrief(likely_cause="x", affected_area="y", suggested_action="z", cited_ticket_ids=[]))
    file_ticket(leak(0, locality="Taroda", taluka="Nanded"), category("C003"))
    small = next(i for i in client.get("/api/incidents", headers=OFFICER).json() if i["ticket_count"] == 1)
    assert small["can_brief"] is False
    r = client.post(f"/api/incidents/{small['incident_id']}/brief", headers=OFFICER)
    assert r.status_code == 409 and calls == []
    assert client.post("/api/incidents/00000000-0000-0000-0000-000000000000/brief", headers=OFFICER).status_code == 404


# --- #37 daily briefing ------------------------------------------------------------------------------------------

def test_briefing_counts_and_fallback(client, db, file_ticket):
    db.execute(text("UPDATE tickets SET status = 'CLOSED'"))
    db.execute(text("DELETE FROM insights"))
    db.commit()
    file_ticket(draft(), category("C001"))
    file_ticket(draft(**CHILD), category("C018", 0.96))
    r = client.post("/api/insights/briefing", headers=OFFICER).json()
    assert r["ai_generated"] is False and r["facts"]["new_last_24h"] == 2 and r["facts"]["open"] == 2 and r["facts"]["waiting_for_officer"] == 1
    assert "- 2 new in the last 24 hours" in r["text"] and "- 1 waiting for an officer" in r["text"]
    assert "Bhokar" not in str(r) and "child" not in str(r).lower()  # counts only
    assert client.get("/api/analytics/overview", headers=OFFICER).json()["briefing"]["id"] == r["id"]


def test_briefing_by_the_ai_is_checked_and_made_once_a_day(client, db, ai):
    db.execute(text("DELETE FROM insights"))
    db.commit()
    facts = officer_help.briefing_facts(db, dt.datetime.now(dt.UTC))
    calls = ai(Briefing(text=f"{facts['overdue']} complaints are past the deadline and {facts['open']} are open."))
    first = officer_help.make_briefing(only_if_missing=True)
    assert first["ai_generated"] is True and first["model"] == "fake-model" and "overdue:" in calls[0][1]
    assert officer_help.make_briefing(only_if_missing=True) is None and len(calls) == 1  # the scheduler does not repeat it
    a = audit(db, "daily_briefing")
    assert (a.actor_type, a.action) == ("AI_SYSTEM", "briefing_written") and a.output["facts"] == facts
    ai(Briefing(text="There are 987 complaints open."))  # an invented count
    again = client.post("/api/insights/briefing", headers=OFFICER).json()
    assert again["ai_generated"] is False and again["text"].startswith("- ") and audit(db, "daily_briefing").action == "briefing_refused"


# --- #11 distress ------------------------------------------------------------------------------------------------

def test_queue_filters_and_sorts_by_distress(client, file_ticket, db):
    db.execute(text("UPDATE tickets SET status = 'CLOSED'"))
    db.commit()
    calm = file_ticket(draft(sentiment="calm", urgency="high"), category("C001"))
    upset = file_ticket(draft(sentiment="distressed", urgency="low", locality="Taroda"), category("C001"))
    angry = file_ticket(draft(sentiment="angry", locality="Cidco"), category("C001"))
    queue = lambda **q: [p["ticket_id"] for p in client.get("/api/review/queue", params=q, headers=OFFICER).json()]  # noqa: E731
    assert queue(sentiment="distressed") == [upset.id]
    assert queue(sort="distress") == [upset.id, angry.id, calm.id]
    assert client.get("/api/review/queue", params={"sentiment": "sad"}, headers=OFFICER).status_code == 422


# --- #14 corrected transcript ------------------------------------------------------------------------------------

def test_corrected_transcript_is_saved_and_the_original_kept(file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    assert t.act("correct_transcript", transcript="fixed").status_code == 409  # typed, not spoken
    db.execute(text("UPDATE tickets SET input_mode = 'voice' WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    before = t.packet()
    assert before["input_mode"] == "voice" and before["transcript_corrected"] is None
    assert t.act("correct_transcript").status_code == 422
    assert t.act("correct_transcript", transcript="There is a large pothole in Vazirabad, Ramesh says.").status_code == 200
    after = t.packet()
    assert after["transcript_corrected"].startswith("There is a large pothole") and after["original_text"] == before["original_text"]
    assert (after["category"], after["route"], after["status"]) == (before["category"], before["route"], before["status"])  # not decided again
    row = next(a for a in after["audit"] if a["step"] == "officer:correct_transcript")
    assert row["actor_type"] == "HUMAN_OFFICER" and row["output"] == {"characters": 51, "replaced_earlier": False} and "Ramesh" not in str(row)


def test_protected_transcript_cannot_be_corrected_here(file_ticket, db):
    t = file_ticket(draft(**CHILD), category("C018", 0.96))
    db.execute(text("UPDATE tickets SET input_mode = 'voice' WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    assert t.act("correct_transcript", transcript="x").status_code == 409 and t.packet()["transcript_corrected"] is None


# --- #9 escalation ladder ----------------------------------------------------------------------------------------

def test_the_ladder_has_a_duty_officer_and_two_levels_above():
    assert [level_name(i) for i in range(3)] == [None, *settings.ESCALATION_LEVEL_NAMES] == [None, "Supervisor", "Senior officer"]


def test_sensitive_ticket_climbs_inside_the_system_only(water, webhook, db):  # noqa: F811
    t = water(25, draft(**CHILD), category("C018", 0.96))
    for hours in (0, 25, 13):
        age(db, t.id, hours) if hours else None
        run_predictor()
    p = t.packet()
    assert p["sla"]["escalation_level"] == 2 and p["sla"]["intervention_at"] and webhook.sent == [] and p["status"] == "UNDER_REVIEW"


def test_officer_can_raise_up_to_the_senior_officer(file_ticket):
    t = file_ticket(draft(), category("C001"))
    assert [t.act("escalate", note="slow").status_code for _ in range(3)] == [200, 200, 409]
    assert t.packet()["sla"]["escalation_level_name"] == "Senior officer"

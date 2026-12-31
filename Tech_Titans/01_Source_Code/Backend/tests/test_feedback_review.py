"""The AI suggests what to do with a "not fixed" answer; an officer decides with one click (docs/DECISIONS.md #200)."""
import pytest
from sqlalchemy import select

from app.agents.schemas import FeedbackReview
from app.db.models import AuditLog, ResolutionFeedback
from app.services import feedback_review
from app.services.llm import LLMResult, LLMUnavailable
from tests.test_graph import CHILD, OFFICER, category, draft

WORDS = "The pothole is still there, nobody came. Call Ramesh on 9876543210."


@pytest.fixture
def ai(monkeypatch):
    """`ai(reply)`: the next feedback review gets this answer (or raises it). Returns the prompts that were sent."""
    def install(reply):
        calls = []

        def call(system, user, schema, **_):
            calls.append((system, user))
            if isinstance(reply, Exception):
                raise reply
            return LLMResult(output=reply, model="fake-model", usage={"input_tokens": 1, "output_tokens": 1})

        monkeypatch.setattr(feedback_review, "call_structured", call)
        return calls
    return install


def disputed(client, file_ticket, rating=1, words=WORDS, intake=None, cat=None):
    t = file_ticket(intake or draft(), cat or category("C001"))
    t.department_completes()
    if t.packet()["status"] != "RESOLVED_PENDING_CONFIRMATION":  # the human lane: an officer proposes the resolution
        t.act("approve_assignment"), t.act("resolve", resolution_text="Done.")
    assert client.post(f"/api/grievances/{t.id}/dispute", json={"reason_text": words, "rating": rating}, headers=t.headers).status_code == 200
    return t


def advice(t):
    return t.packet()["feedback"][-1]["review"]


def test_the_ai_suggests_and_changes_nothing(client, file_ticket, ai, db):
    calls = ai(FeedbackReview(kind="work_not_done", suggestion="work_again", reason="The citizen says the pothole was never repaired.",
                              note="We are sorry. Your complaint goes back to the department."))
    t = disputed(client, file_ticket)
    packet = t.packet()
    assert packet["status"] == "UNDER_REVIEW" and packet["route"] == "human"  # R6: still with an officer
    assert advice(t) == {"kind": "work_not_done", "suggestion": "work_again", "reason": "The citizen says the pothole was never repaired.",
                         "note": "We are sorry. Your complaint goes back to the department.", "ai_generated": True}
    (_, user), = calls
    assert "pothole is still there" in user and "9876543210" not in user and "rating: 1 of 5" in user  # masked before the AI sees it
    row = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "feedback_review")).one()
    assert row.actor_type == "AI_SYSTEM" and row.action == "suggested" and row.output["suggestion"] == "work_again"
    assert "pothole" not in (row.reason or "") and "pothole" not in str(row.output)  # labels and numbers only


def test_without_the_ai_a_fixed_suggestion_is_used(client, file_ticket, ai, db):
    ai(LLMUnavailable("timeout"))
    t = disputed(client, file_ticket, rating=3)
    assert advice(t)["suggestion"] == "work_again" and advice(t)["kind"] == "unclear" and advice(t)["ai_generated"] is False and advice(t)["note"] is None
    actions = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "feedback_review").order_by(AuditLog.audit_id))]
    assert actions == ["feedback_review_failed", "suggested"]


def test_an_answer_that_fails_the_checks_is_not_shown(client, file_ticket, ai):
    ai(FeedbackReview(kind="slow", suggestion="close_with_note", reason="x" * 400, note="Thank you."))
    t = disputed(client, file_ticket)
    assert advice(t)["ai_generated"] is False and advice(t)["suggestion"] == "work_again"


def test_a_protected_complaint_is_never_sent_to_the_ai(client, file_ticket, ai, db):
    calls = ai(FeedbackReview(kind="unclear", suggestion="work_again", reason="r", note="n"))
    t = disputed(client, file_ticket, intake=draft(**CHILD), cat=category("C018", 0.96))
    assert calls == [] and advice(t) is None
    assert db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "feedback_review")).all() == []


def test_work_again_is_one_click_back_to_the_department(client, file_ticket, ai):
    ai(FeedbackReview(kind="work_not_done", suggestion="work_again", reason="Not repaired.", note="It goes back to the department."))
    t = disputed(client, file_ticket)
    assert t.act("approve_assignment").json()["status"] == "ASSIGNED"
    assert len(t.packet()["work_orders"]) == 2  # a new order for the second visit; the first stays as done


def test_an_officer_closes_with_a_note_and_the_citizen_reads_it(client, file_ticket, ai, db):
    ai(FeedbackReview(kind="staff_behaviour", suggestion="close_with_note", reason="The road is repaired; the complaint is about rude staff.",
                      note="Thank you. The repair is done and your words about the staff were passed on."))
    t = disputed(client, file_ticket, rating=2, words="Road is fixed but the staff were rude to my family.")
    assert t.act("close_after_feedback").status_code == 422  # a note is needed
    r = t.act("close_after_feedback", note=advice(t)["note"])
    assert r.json()["status"] == "CLOSED"
    seen = t.seen_by_citizen()
    assert seen["status"] == "CLOSED" and seen["closing_note"] == advice(t)["note"]
    assert "TICKET_CLOSED_AFTER_REVIEW" in [n["template_id"] for n in t.packet()["notifications"]]
    closing = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.action == "close_after_feedback")).one()
    assert closing.actor_type == "HUMAN_OFFICER"


def test_closing_with_a_note_is_only_for_a_disputed_complaint(file_ticket, ai):
    t = file_ticket(draft(), category("C001", 0.5))
    assert t.packet()["status"] == "UNDER_REVIEW" and t.act("close_after_feedback", note="No.").status_code == 409


def test_the_ai_never_closes(client, file_ticket, ai, db):
    ai(FeedbackReview(kind="slow", suggestion="close_with_note", reason="Fixed, but late.", note="Thank you for telling us."))
    t = disputed(client, file_ticket, rating=3, words="It is fixed now but it took a month.")
    assert advice(t)["suggestion"] == "close_with_note" and t.packet()["status"] == "UNDER_REVIEW"
    assert db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.actor_type == "AI_SYSTEM", AuditLog.action == "update_status",
                                             AuditLog.reason.ilike("%closed%"))).all() == []

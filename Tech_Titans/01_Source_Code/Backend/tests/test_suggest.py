"""When the AI cannot classify, similar past cases give the officer a hint (docs/DECISIONS.md #167)."""
from sqlalchemy import select

from app.agents.nodes import classify
from app.db.models import AuditLog, Category, History
from app.services.llm import LLMUnavailable
from tests.test_graph import draft


def test_a_past_case_points_to_its_own_category(db):
    case = db.scalar(select(History).where(History.embedding.is_not(None)).order_by(History.grievance_id).limit(1))
    hint = classify.suggest_from_history(case.complaint_text)
    assert hint["method"] == "nearest_past_cases" and 1 <= hint["votes"] <= hint["of"] <= classify.settings.RAG_TOP_K
    assert db.get(Category, hint["category_id"]) is not None


def test_no_hint_when_embedding_fails(monkeypatch):
    def broken(_):
        raise RuntimeError("no model")
    monkeypatch.setattr(classify, "embed_text", broken)
    assert classify.suggest_from_history("a pothole") is None


def test_the_hint_never_becomes_the_category(file_ticket, db, monkeypatch):
    """Even a unanimous vote for a routine category leaves the ticket unclassified, protected and with an officer."""
    monkeypatch.setattr(classify, "suggest_from_history",
                        lambda text: {"category_id": "C001", "votes": 5, "of": 5, "method": "nearest_past_cases"})
    t = file_ticket(draft(), LLMUnavailable("rate_limit"))
    p = t.packet()
    assert p["category"] is None and p["route"] == "human" and p["status"] == "UNDER_REVIEW"
    assert p["gate_rule_ids"] == ["R0_NO_CATEGORY", "R7_LLM_UNAVAILABLE"]
    assert p["citizen"].startswith("hidden")  # an unclassified ticket stays protected
    hint = p["classification"]["suggested_category"]
    assert hint["category_id"] == "C001" and hint["votes"] == 5 and hint["of"] == 5 and hint["sensitive"] is False
    assert hint["department_id"] == db.get(Category, "C001").responsible_department_id and hint["subcategory"]
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "classify"))
    assert row.action == "classify_failed" and row.rule_id == "R7_LLM_UNAVAILABLE"
    assert row.output["suggested_category"]["category_id"] == "C001" and "a hint, not a decision" in row.reason
    assert "suggested_category" not in str(t.seen_by_citizen())  # for officers only


def test_a_sensitive_hint_is_marked(file_ticket, monkeypatch):
    monkeypatch.setattr(classify, "suggest_from_history",
                        lambda text: {"category_id": "C017", "votes": 3, "of": 5, "method": "nearest_past_cases"})
    hint = file_ticket(draft(), LLMUnavailable("timeout")).packet()["classification"]["suggested_category"]
    assert hint["sensitive"] is True


def test_no_hint_no_field_and_a_working_ai_gives_none(file_ticket, monkeypatch):
    from app.agents.schemas import Classification
    monkeypatch.setattr(classify, "suggest_from_history", lambda text: None)
    assert file_ticket(draft(), LLMUnavailable("timeout")).packet()["classification"]["suggested_category"] is None
    ok = Classification(category_id="C001", confidence=0.95, rationale="pothole", alternatives=[])
    assert file_ticket(draft(), ok).packet()["classification"]["suggested_category"] is None

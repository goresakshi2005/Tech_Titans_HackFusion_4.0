"""Phase 2, milestone N9: similar past cases by vector search fused with keyword search (docs/DECISIONS.md #141)."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from app.agents.nodes.case_memory import retrieve_cases
from app.config import settings
from app.db.models import AuditLog, History
from app.services.embeddings import embed_text
from tests.test_graph import category, draft

QUERY = "The main water pipeline is leaking on the road."


def ids(cases) -> list[str]:
    return [c["grievance_id"] for c in cases]


def test_the_database_keeps_the_search_words_itself(db):
    kind = db.execute(text("SELECT data_type, is_generated FROM information_schema.columns WHERE table_name = 'history' AND column_name = 'search_text'")).one()
    assert tuple(kind) == ("tsvector", "ALWAYS")
    assert db.scalar(text("SELECT count(*) FROM pg_indexes WHERE tablename = 'history' AND indexname = 'history_search_text_idx'")) == 1
    assert db.scalar(text("SELECT count(*) FROM history WHERE search_text IS NULL")) == 0
    assert "search_text" not in db.scalars(select(History).limit(1)).one().as_dict()  # never in an API answer


def test_without_words_or_with_the_setting_off_it_is_the_vector_search(db, monkeypatch):
    vector = embed_text(QUERY)
    plain = ids(retrieve_cases(db, vector, "C003", 5))
    monkeypatch.setattr(settings, "RAG_HYBRID", False)
    assert ids(retrieve_cases(db, vector, "C003", 5, QUERY)) == plain
    monkeypatch.setattr(settings, "RAG_HYBRID", True)
    assert ids(retrieve_cases(db, vector, "C003", 5, "   ")) == plain
    assert ids(retrieve_cases(db, vector, "C003", 5, None)) == plain


def test_hybrid_keeps_the_rules_of_retrieval(db):
    vector = embed_text(QUERY)
    cases = retrieve_cases(db, vector, "C003", 5, QUERY)
    assert len(cases) == 5 == len(set(ids(cases))) and {c["category_id"] for c in cases} == {"C003"}
    assert all(0 <= c["similarity"] <= 1 for c in cases)
    topped = retrieve_cases(db, vector, "C014", 10, QUERY)  # fewer than 10 past cases in this category
    own = [c["category_id"] == "C014" for c in topped]
    assert len(topped) == 10 == len(set(ids(topped))) and own == sorted(own, reverse=True) and 0 < sum(own) < 10
    assert len(retrieve_cases(db, vector, None, 5, QUERY)) == 5


def test_shared_words_bring_a_case_forward(db):
    """A past case far down the vector ranking, asked for in its own words under another meaning, comes into the five."""
    vector = embed_text(QUERY)
    ranked = ids(retrieve_cases(db, vector, None, 400))
    far = db.get(History, ranked[-1])
    assert far.grievance_id not in ids(retrieve_cases(db, vector, None, 5))
    assert far.grievance_id in ids(retrieve_cases(db, vector, None, 5, far.complaint_text))


@pytest.mark.parametrize("words", [
    "a & b | !c (d) :* <-> 'quoted' \\ back", "रस्त्यावर मोठा खड्डा आहे", "the and of", "'; DROP TABLE history; --", "x" * 5000, "50% off!!! http://example.org/a?b=c",
])
def test_any_text_is_safe_to_search_with(db, words):
    cases = retrieve_cases(db, embed_text(QUERY), "C003", 5, words)
    assert len(cases) == 5
    assert db.scalar(text("SELECT count(*) FROM history")) > 0


def test_the_audit_row_says_which_search_was_used(file_ticket, db, monkeypatch):
    t = file_ticket(draft(), category("C001"))
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "case_memory"))
    assert row.output["search"] == "hybrid" and len(row.retrieved_case_ids) == settings.RAG_TOP_K
    monkeypatch.setattr(settings, "RAG_HYBRID", False)
    t = file_ticket(draft(), category("C001"))
    assert db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "case_memory")).output["search"] == "vector"

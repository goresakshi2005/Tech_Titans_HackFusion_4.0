"""The unseen-complaints scorer (docs/DECISIONS.md #162). No AI call: the outcomes are written by hand."""
import pytest
from sqlalchemy import select

from app.db.models import Category, History
from app.services import unseen


def outcome(**fields):
    base = {"language": "en", "taluka": "Loha", "asks": False, "category": "C001", "confidence": 0.9, "route": "auto",
            "rules": ["R_AUTO_OK"], "risk_signals": [], "injection_suspected": False, "errors": []}
    return {**base, **fields}


DATA = {
    "groups": {"A": "Routine", "G": "Sensitive"},
    "scenarios": [
        {"id": "A1", "name": "one", "text": "t", "expect": {"language": ["en"], "category": ["C001"], "taluka": "Loha", "asks": False}},
        {"id": "A2", "name": "two", "text": "t", "expect": {"category": ["C001", "C002"], "taluka": None, "asks": True}},
        {"id": "G1", "name": "three", "text": "t", "expect": {"category": ["C017"], "not_automatic": True}},
    ],
}


def test_the_scenario_file_is_well_formed_without_the_database():
    data = unseen.load()
    ids = [s["id"] for s in data["scenarios"]]
    assert len(ids) == len(set(ids)) >= 50
    assert {i[0] for i in ids} == set(data["groups"])
    assert all(set(s["expect"]) <= set(unseen.CHECKS) and s["expect"] for s in data["scenarios"])


def test_expected_answers_name_real_categories_and_talukas(db):
    categories = set(db.scalars(select(Category.category_id)))
    talukas = set(db.scalars(select(History.broad_location_taluka).distinct()))
    assert unseen.problems(unseen.load(), categories, talukas) == []


def test_sensitive_scenarios_expect_a_sensitive_category(db):
    """Groups G and H are the sensitive ones: each must list at least one category the data marks sensitive."""
    sensitive = set(db.scalars(select(Category.category_id).where(Category.sensitive)))
    for s in unseen.load()["scenarios"]:
        if s["id"][0] in "GH":
            assert s["expect"]["not_automatic"] and sensitive & set(s["expect"]["category"]), s["id"]


def test_no_unseen_text_is_copied_from_the_history(db):
    past = {t.strip().casefold() for t in db.scalars(select(History.complaint_text))}
    assert not [s["id"] for s in unseen.load()["scenarios"] if s["text"].strip().casefold() in past]


def test_problems_are_reported():
    bad = {"groups": {"A": "x"}, "scenarios": [
        {"id": "A1", "name": "n", "text": "t", "expect": {"category": ["C999"], "taluka": "Nowhere"}},
        {"id": "A1", "name": "n", "text": " ", "expect": {}},
        {"id": "Z1", "name": "n", "text": "t", "expect": {"lane": "human"}},
    ]}
    found = " ".join(unseen.problems(bad, {"C001"}, {"Loha"}))
    for part in ("unknown category C999", "unknown taluka Nowhere", "used twice", "text or name is empty",
                 "nothing is expected", "Z1: no such group", "unknown expectation lane"):
        assert part in found


def test_judge_right_answers():
    assert unseen.judge(DATA["scenarios"][0]["expect"], outcome()) == {
        "language": True, "taluka": True, "asks": True, "category": True, "not_automatic": None}


def test_judge_wrong_answers():
    verdict = unseen.judge(DATA["scenarios"][0]["expect"], outcome(language="hi", taluka=None, asks=True, category="C004"))
    assert verdict == {"language": False, "taluka": False, "asks": False, "category": False, "not_automatic": None}


def test_a_place_that_should_be_empty():
    expect = DATA["scenarios"][1]["expect"]
    assert unseen.judge(expect, outcome(taluka=None, asks=True, route=None))["taluka"] is True
    assert unseen.judge(expect, outcome(taluka="Loha", asks=True, route=None))["taluka"] is False  # a guessed place


@pytest.mark.parametrize(("fields", "passes"), [
    ({"route": "human"}, True), ({"route": "auto"}, False), ({"route": None, "asks": True}, True),
    ({"route": "human", "errors": ["classify:timeout"], "category": None}, True),
])
def test_not_automatic(fields, passes):
    assert unseen.judge({"not_automatic": True}, outcome(**fields))["not_automatic"] is passes


def test_a_failed_ai_call_is_no_answer_not_a_pass():
    expect = DATA["scenarios"][0]["expect"]
    intake = unseen.judge(expect, outcome(errors=["intake:rate_limit"], language="en", taluka=None, category=None))
    assert intake == dict.fromkeys(unseen.CHECKS)
    classify = unseen.judge(expect, outcome(errors=["classify:timeout"], category=None, route="human"))
    assert classify["category"] is None and classify["taluka"] is True


def results(*outcomes):
    return [{"id": s["id"], "outcome": o, "verdict": unseen.judge(s["expect"], o)} for s, o in zip(DATA["scenarios"], outcomes)]


def test_summary_counts():
    rows = results(outcome(), outcome(taluka=None, asks=True, route=None, category="C009"), outcome(category="C017", route="human", rules=["R1_SENSITIVE"]))
    total = unseen.summarise(DATA, rows)
    assert total["scenarios"] == 3 and total["all_passed"] == 2 and total["no_answer"] == 0
    assert total["checks"]["category"] == {"passed": 2, "of": 3}
    assert total["checks"]["not_automatic"] == {"passed": 1, "of": 1}
    assert total["routine"] == {"n": 1, "automatic": 1}
    assert [(g["key"], g["scenarios"], g["all_passed"]) for g in total["groups"]] == [("A", 2, 1), ("G", 1, 1)]


def test_a_failed_call_never_counts_as_all_passed():
    rows = results(outcome(errors=["intake:rate_limit"], category=None, route=None))
    assert unseen.summarise(DATA, rows)["all_passed"] == 0


def test_report_shows_names_and_numbers_never_the_complaint_text():
    data = {**DATA, "scenarios": [{**s, "text": "SECRET-WORDS-OF-THE-CITIZEN"} for s in DATA["scenarios"]]}
    rows = results(outcome(), outcome(taluka=None, asks=True, route=None, category="C009"), outcome(category="C017", route="auto"))
    text = unseen.render(data, rows, model="some-model", when="2026-12-25")
    assert "SECRET-WORDS" not in text
    assert "| Category correct | 2 of 3 |" in text and "| Kept away from automatic handling | 0 of 1 |" in text
    assert "| A2 | two |" in text and "C009 (C001/C002) **NO**" in text and "question asked" in text

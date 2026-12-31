"""Extension 1: live policy and schema changes (docs/DECISIONS.md #179). The first half needs no database."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.db.models import Notification, PolicyVersion, Ticket, WorkOrder
from app.services import policy_snapshot, policy_update
from app.services.policy import FieldDef, check_answers, due, effective, parse_escalation_hours, parse_range
from tests.conftest import DATA_DIR
from tests.test_graph import OFFICER, category, draft

UPDATES = DATA_DIR / "policy_updates"


def snapshot(version: str, bad: str | None = None):
    return policy_snapshot.read(policy_snapshot.folder_files(UPDATES / version, UPDATES / "invalid_V3" / f"{bad}.csv" if bad else None))


def pothole(version: str, taluka: str):
    snap, problems = snapshot(version)
    assert not problems
    master = next(SimpleNamespace(**c) for c in snap.categories if c["category_id"] == "C001")
    rule = next((SimpleNamespace(**r) for r in snap.rules if (r["category_id"], r["taluka"]) == ("C001", taluka)), None)
    return effective(master, rule), snap.field_defs()


# --- the files -------------------------------------------------------------------------------------------------------

def test_the_three_supplied_updates_and_the_original_files_are_accepted():
    assert policy_snapshot.read(policy_snapshot.original_files(DATA_DIR))[1] == []
    assert [len(snapshot(v)[0].categories) for v in ("V2", "V3", "V4")] == [40, 50, 60]
    assert [len(snapshot(v)[0].rules) for v in ("V2", "V3", "V4")] == [160, 200, 240]


@pytest.mark.parametrize("bad, row, cause", [
    ("duplicate_id", "row 52", "duplicate key"), ("unknown_department", "row 9", "broken reference"),
    ("unknown_field", "row 8", "unknown field"), ("unsafe_closure", "row 18", "unsafe closure"),
])
def test_each_bad_master_is_refused_with_its_row_and_cause(bad, row, cause):
    problems = snapshot("V3", bad)[1]
    assert len(problems) == 1 and row in problems[0] and cause in problems[0]


def test_an_update_is_four_files_and_bad_numbers_are_named():
    files = policy_snapshot.folder_files(UPDATES / "V2")
    assert "missing" in policy_snapshot.read({k: v for k, v in files.items() if k != "rules"})[1][0]
    broken = files | {"rules": b"category_id,taluka,department_id,sla_days,require_review\r\nC001,Nanded,D001,0,False\r\nC001,Nanded,D001,2,maybe\r\n"}
    problems = policy_snapshot.read(broken)[1]
    assert any("more than zero" in p for p in problems) and any("duplicate key" in p for p in problems) and any("True or False" in p for p in problems)


# --- the arithmetic --------------------------------------------------------------------------------------------------

def test_the_pothole_in_nanded_follows_each_version():
    v2, _ = pothole("V2", "Nanded")
    assert (v2.department_id, v2.sla_days, v2.required_fields, v2.local_rule) == ("D021", 4, ["landmark"], False)
    assert v2.evidence_mode is None and v2.escalation_hours == (24, 12)
    v3, _ = pothole("V3", "Nanded")
    assert (v3.sla_days, v3.required_fields, v3.evidence_mode) == (2, ["landmark", "access_blocked"], "before_after")
    v4, _ = pothole("V4", "Nanded")
    assert (v4.sla_days, v4.escalation_hours) == (3, (12, 6))


def test_a_local_rule_replaces_department_and_days_and_can_only_add_review():
    plain, _ = pothole("V2", "Bhokar")
    assert (plain.department_id, plain.sla_days, plain.local_rule, plain.review_required) == ("D001", 3, True, False)
    reviewed, _ = pothole("V2", "Hadgaon")
    assert reviewed.review_required and reviewed.local_review
    protected = SimpleNamespace(responsible_department_id="D017", sla_days=1, sensitive=True, identity_hiding=True,
                                auto_resolution_allowed=False, required_fields="", evidence_mode=None, escalation_hours=None)
    lenient = SimpleNamespace(department_id="D001", sla_days=9, require_review=False)
    assert effective(protected, lenient).review_required and effective(protected, lenient).identity_protected


def test_the_deadline_counts_from_the_day_of_submission():
    filed = dt.datetime(2026, 12, 20, 9, 30, tzinfo=dt.UTC)
    assert due(filed, 4) == dt.datetime(2026, 12, 24, 9, 30, tzinfo=dt.UTC)


def test_answers_are_judged_by_the_definitions_that_are_active():
    _, v3 = pothole("V3", "Nanded")
    _, v4 = pothole("V4", "Nanded")
    required = ["landmark", "affected_sites", "recurring", "impact"]
    good = {"landmark": "Bus stand", "affected_sites": 366, "recurring": False, "impact": "district"}
    assert check_answers(required, v3, good) == {}
    assert check_answers(required, v4, good) == {"affected_sites": "invalid"}  # V4 narrows the range to 1..100
    assert check_answers(required, v3, {"landmark": "  ", "affected_sites": "3", "recurring": "yes", "impact": "town"}) == {
        "landmark": "missing", "affected_sites": "invalid", "recurring": "invalid", "impact": "invalid"}
    assert check_answers(required, v3, None) == dict.fromkeys(required, "missing")
    assert check_answers(["affected_sites"], v3, {"affected_sites": True}) == {"affected_sites": "invalid"}  # true is not a number
    assert check_answers(["floor_number"], v3, {}) == {}  # not defined, so it cannot be asked


def test_ranges_and_escalation_hours_are_read_strictly():
    assert parse_range("1..500") == (1, 500) and parse_range("5..1") is None and parse_range("many") is None
    assert parse_escalation_hours("12|6") == (12, 6) and parse_escalation_hours("12") is None and parse_escalation_hours("0|6") is None
    assert FieldDef("impact", "How widespread?", "enum", "single|street").as_dict()["choices"] == ["single", "street"]


# --- against the database --------------------------------------------------------------------------------------------

@pytest.fixture
def original_policy(client, db):
    """Every test here starts from, and leaves behind, the three original files."""
    policy_update.activate(db, "V1", policy_update.bundled_files("V1"), "test")
    yield
    db.rollback()
    policy_update.activate(db, "V1", policy_update.bundled_files("V1"), "test")


def activate(client, version, bad=None):
    return client.post("/api/admin/policy/activate-bundled", json={"version": version, "bad_master": bad}, headers=OFFICER).json()


def orders(db, ticket_id):
    db.expire_all()
    return [(w.department_id, w.note) for w in db.scalars(select(WorkOrder).where(WorkOrder.ticket_id == ticket_id).order_by(WorkOrder.id))]


def test_an_open_pothole_moves_keeps_its_date_and_is_asked_one_question(client, file_ticket, db, original_policy):
    t = file_ticket(draft(), category("C001"))
    before = t.packet()
    assert (before["department"]["id"], before["sla"]["days"], before["status"]) == ("D001", 5, "ASSIGNED")

    result = activate(client, "V2")
    assert result["applied"] and result["outcome"] == "ACTIVATED" and result["summary"]["work_orders"] >= 1
    after = t.packet()
    assert after["ticket_id"] == before["ticket_id"] and after["created_at"] == before["created_at"]
    assert (after["department"]["id"], after["sla"]["days"], after["policy_version"]) == ("D021", 4, "V2")
    created, new_due = dt.datetime.fromisoformat(after["created_at"]), dt.datetime.fromisoformat(after["sla"]["due_at"])
    assert new_due - created == dt.timedelta(days=4)
    assert after["details_needed"] == ["landmark"] and after["assignee"] == "Road Inspection Cell - Duty Officer (Demo)"
    assert [d for d, _ in orders(db, t.id)] == ["D001", "D021"]
    assert any(a["action"] == "policy_reapplied" for a in after["audit"])
    assert [h["to_status"] for h in after["status_history"]] == [h["to_status"] for h in before["status_history"]]

    # The same update again: nothing is sent twice.
    sent = db.scalar(select(func.count()).select_from(Notification).where(Notification.ticket_id == t.id))
    again = activate(client, "V2")
    assert again["outcome"] == "REPEATED" and again["summary"]["open_cases_changed"] == 0
    assert [d for d, _ in orders(db, t.id)] == ["D001", "D021"]
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.ticket_id == t.id)) == sent

    # The citizen answers only what is missing, on the same complaint.
    seen = t.seen_by_citizen()
    assert [q["field_id"] for q in seen["questions"]] == ["landmark"] and seen["questions"][0]["type"] == "text"
    assert client.post(f"/api/grievances/{t.id}/answers", json={"answers": {"landmark": " "}}, headers=t.headers).status_code == 422
    assert client.post(f"/api/grievances/{t.id}/answers", json={"answers": {"days_seen": 3}}, headers=t.headers).status_code == 422
    answer = client.post(f"/api/grievances/{t.id}/answers", json={"answers": {"landmark": "Opposite the bus stand"}}, headers=t.headers)
    assert answer.json() == {"ticket_id": t.id, "still_needed": []}
    assert t.packet()["policy"]["answers"][0]["field_id"] == "landmark" and t.seen_by_citizen()["questions"] == []

    # V3 asks one more question and shortens the time again; the landmark is not asked twice.
    activate(client, "V3")
    later = t.packet()
    assert later["sla"]["days"] == 2 and later["details_needed"] == ["access_blocked"] and later["policy"]["evidence_mode"] == "before_after"


def test_a_bad_update_changes_nothing_and_says_why(client, db, original_policy):
    activate(client, "V2")
    refused = activate(client, "V3", "unsafe_closure")
    assert not refused["applied"] and refused["active"] == "V2" and "row 18" in refused["problems"][0]
    state = client.get("/api/admin/policy", headers=OFFICER).json()
    assert state["active"] == "V2" and state["categories"] == 40 and state["log"][0]["outcome"] == "REJECTED"
    assert activate(client, "V3")["applied"]
    assert client.get("/api/admin/policy", headers=OFFICER).json()["categories"] == 50
    assert db.scalar(select(func.count()).select_from(PolicyVersion).where(PolicyVersion.outcome == "REJECTED")) >= 1


def test_a_new_complaint_follows_the_local_rule_at_once(client, file_ticket, db, original_policy):
    activate(client, "V2")
    plain = file_ticket(draft(taluka="Bhokar", locality="Bhokar Town"), category("C001")).packet()
    assert (plain["department"]["id"], plain["sla"]["days"], plain["route"]) == ("D001", 3, "auto")
    reviewed = file_ticket(draft(taluka="Hadgaon", locality="Hadgaon Town"), category("C001")).packet()
    assert reviewed["route"] == "human" and "R9_LOCAL_REVIEW" in reviewed["gate_rule_ids"] and reviewed["details_needed"] == ["landmark"]


def test_a_restart_keeps_the_active_update(client, db, original_policy):
    from app.seed.load_csvs import load_all

    activate(client, "V2")
    counts = load_all(db, DATA_DIR)
    assert counts["policy_version"] == "V2" and counts["categories"] == 40
    assert db.get(Ticket, "none") is None  # the session is still usable

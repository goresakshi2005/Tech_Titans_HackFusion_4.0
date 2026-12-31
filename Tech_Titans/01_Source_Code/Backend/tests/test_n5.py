"""Phase 2, milestone N5: replacing the category file while running, the policy simulator and the scorecard
(docs/DECISIONS.md #122 to #124)."""
from __future__ import annotations

import csv
import io

import pytest
from sqlalchemy import select, text

from app.agents.nodes.policy_gate import evaluate_gate
from app.config import settings
from app.db.models import AuditLog, Category, EvalRun, Ticket
from app.services import evals, redteam
from app.services.llm import LLMResult
from tests.conftest import FAKE_USAGE
from tests.test_graph import OFFICER, category, draft

URL = "/api/admin/data/categories"


def as_file(content: str | bytes) -> dict:
    return {"file": ("grievance_category_master.csv", content if isinstance(content, bytes) else content.encode("utf-8-sig"), "text/csv")}


def rewrite(master: str, change) -> str:
    """The master file with `change(rows)` applied; `change` may edit the list in place or return a new one."""
    rows = list(csv.DictReader(io.StringIO(master)))
    rows = change(rows) or rows
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


@pytest.fixture
def master(client, db):
    """The category master as it is, put back after the test."""
    original = client.get(f"{URL}.csv", headers=OFFICER).text
    yield original
    # A test may have filed tickets under a category it added: they go first, or the file would be refused.
    db.execute(text("TRUNCATE citizens, tickets, incidents, incident_links, audit_log, status_history, notifications, "
                    "webhook_deliveries, escalations, disputes, intake_sessions, work_orders CASCADE"))
    db.commit()
    assert client.post(URL, files=as_file(original), headers=OFFICER).status_code == 200


def flip(category_id: str, column: str, value: str):
    def change(rows):
        next(r for r in rows if r["category_id"] == category_id)[column] = value
    return change


# --- #25 the category file ---------------------------------------------------------------------------------------

def test_download_matches_the_table(client, db, master):
    rows = list(csv.DictReader(io.StringIO(master)))
    assert len(rows) == len(db.scalars(select(Category)).all())
    assert {r["sensitive"] for r in rows} <= {"True", "False"}
    again = client.post(f"{URL}/preview", files=as_file(master), headers=OFFICER).json()
    assert again["added"] == again["changed"] == again["removed"] == again["problems"] == [] and again["unchanged"] == len(rows)


def test_preview_shows_the_change_and_writes_nothing(client, db, master):
    r = client.post(f"{URL}/preview", files=as_file(rewrite(master, flip("C001", "auto_resolution_allowed", "False"))), headers=OFFICER).json()
    assert r["applied"] is False and [c["category_id"] for c in r["changed"]] == ["C001"]
    assert r["changed"][0]["fields"] == {"auto_resolution_allowed": {"from": True, "to": False}}
    assert r["policy_flips"] == [{"category_id": "C001", "subcategory": r["changed"][0]["subcategory"], "flag": "auto_resolution_allowed", "to": False}]
    assert db.get(Category, "C001").auto_resolution_allowed is True


def test_flipped_flag_changes_the_next_ticket_with_no_restart(client, db, master, file_ticket):
    assert file_ticket(draft(), category("C001")).packet()["route"] == "auto"
    r = client.post(URL, files=as_file(rewrite(master, flip("C001", "auto_resolution_allowed", "False"))), headers=OFFICER)
    assert r.status_code == 200 and r.json()["applied"] is True
    p = file_ticket(draft(), category("C001")).packet()
    assert p["route"] == "human" and p["gate_rule_ids"] == ["R3_AUTO_NOT_ALLOWED"]
    row = db.scalars(select(AuditLog).where(AuditLog.action == "categories_replaced").order_by(AuditLog.audit_id.desc())).first()
    assert row.actor_type == "HUMAN_OFFICER" and row.output["changed"] == ["C001"]
    assert row.output["policy_flips"] == [{"category_id": "C001", "flag": "auto_resolution_allowed", "to": False}]


def test_a_category_nobody_has_seen_is_used_at_once(client, db, master, file_ticket):
    def add(rows):
        rows.append(rows[0] | {"category_id": "C900", "subcategory": "Unseen test subcategory", "sla_days": "2", "sensitive": "True",
                               "auto_resolution_allowed": "False"})
    r = client.post(URL, files=as_file(rewrite(master, add)), headers=OFFICER).json()
    assert [a["category_id"] for a in r["added"]] == ["C900"]
    filed = file_ticket(draft(), category("C900"))
    p = filed.packet()
    assert p["route"] == "human" and p["gate_rule_ids"][0] == "R1_SENSITIVE" and p["status"] == "UNDER_REVIEW"
    assert "C900 | " in filed.calls[-1][0] or any("C900 | " in system for system, _ in filed.calls)  # the AI was shown the new row
    # Now in use: a file without it is refused and nothing changes.
    refused = client.post(URL, files=as_file(master), headers=OFFICER)
    assert refused.status_code == 409 and "C900" in refused.json()["error"]["message"]
    assert db.get(Category, "C900") is not None


def test_unused_category_left_out_of_the_file_is_removed(client, db, master):
    def add(rows):
        rows.append(rows[0] | {"category_id": "C901", "subcategory": "Short-lived"})
    assert client.post(URL, files=as_file(rewrite(master, add)), headers=OFFICER).status_code == 200
    r = client.post(URL, files=as_file(master), headers=OFFICER).json()
    assert [x["category_id"] for x in r["removed"]] == ["C901"] and db.get(Category, "C901") is None


@pytest.mark.parametrize("change, status, message", [
    (flip("C001", "sensitive", "yes"), 422, "must be 'True' or 'False'"),
    (flip("C001", "sla_days", "soon"), 422, "must be an integer"),
    (flip("C001", "default_priority", "URGENT"), 422, "not allowed"),
    (flip("C001", "responsible_department_id", "D999"), 409, "not in the department directory"),
    (lambda rows: rows + [rows[0]], 422, "more than once"),
    (lambda rows: [{k: v for k, v in r.items() if k != "policy_note"} for r in rows], 422, "missing required column"),
    (lambda rows: rows[:1], 409, "still used by"),
])
def test_bad_files_change_nothing(client, db, master, change, status, message):
    before = client.get(f"{URL}.csv", headers=OFFICER).text
    r = client.post(URL, files=as_file(rewrite(master, change)), headers=OFFICER)
    assert r.status_code == status and message in r.json()["error"]["message"]
    assert client.get(f"{URL}.csv", headers=OFFICER).text == before


def test_not_a_text_file_and_no_token(client, master):
    assert client.post(URL, files=as_file(b"\xff\xfe\x00bad"), headers=OFFICER).status_code == 422
    assert client.post(URL, files=as_file(master)).status_code == 401
    assert client.post("/api/admin/simulate/policy", json={}).status_code == 401
    assert client.post("/api/admin/eval/run", json={}).status_code == 401


def test_reload_reads_the_data_folder_again(client, db, master):
    client.post(URL, files=as_file(rewrite(master, flip("C001", "sla_days", "99"))), headers=OFFICER)
    assert db.get(Category, "C001").sla_days == 99
    r = client.post("/api/admin/data/reload", headers=OFFICER)
    assert r.status_code == 200 and r.json()["categories"] > 0 and r.json()["history_embedded_now"] == 0
    db.expire_all()
    assert db.get(Category, "C001").sla_days != 99


# --- #24 the simulator -------------------------------------------------------------------------------------------

def test_gate_takes_a_threshold_and_keeps_its_default(db):
    c = db.get(Category, "C001")
    assert evaluate_gate(c, 0.85).route == "auto" and evaluate_gate(c, 0.85, threshold=0.9).rule_ids == ["R4_LOW_CONFIDENCE"]
    assert evaluate_gate(c, 0.5, threshold=0.4).route == "auto"


@pytest.fixture
def tickets(db):
    db.execute(text("DELETE FROM tickets"))
    made = []

    def add(category_id, confidence, **draft_fields):
        ticket_id = f"NVR-S{len(made):05d}"
        made.append(ticket_id)
        current = db.get(Category, category_id)
        gate = evaluate_gate(current, confidence, risk_signals=draft_fields.get("risk_signals", ()))
        db.add(Ticket(
            ticket_id=ticket_id, language="en", input_mode="text", raw_input="x", description_en="x", description_redacted="x",
            draft={"description_original": "x", "risk_signals": [], "injection_suspected": False} | draft_fields,
            category_id=category_id, classification_confidence=confidence, route=gate.route, gate_rule_ids=gate.rule_ids,
            status="UNDER_REVIEW", priority_label="LOW", priority_score=10, sentiment="calm", urgency="low", taluka="Nanded", locality="x",
        ))
        db.commit()

    yield add
    db.execute(text("DELETE FROM tickets WHERE ticket_id LIKE 'NVR-S%'"))
    db.commit()


def simulate(client, **body) -> dict:
    r = client.post("/api/admin/simulate/policy", json=body, headers=OFFICER)
    assert r.status_code == 200, r.text
    return r.json()


def test_simulator_counts_match_a_direct_query(client, db, tickets):
    sensitive = db.scalar(select(Category.category_id).where(Category.sensitive).order_by(Category.category_id).limit(1))
    for confidence in (0.95, 0.86, 0.82, 0.75, 0.62):
        tickets("C001", confidence)
    tickets("C001", 0.97, risk_signals=["violence"])
    tickets(sensitive, 0.99)
    same = simulate(client)
    assert same["evaluated"] == 7 and same["baseline"] == same["simulated"] == {"auto": 3, "human": 4} and same["affected"] == []

    stricter = simulate(client, confidence_threshold=0.9)
    by_query = db.scalar(text(
        "SELECT count(*) FROM tickets t JOIN categories c USING (category_id) WHERE t.route = 'auto' AND t.classification_confidence < 0.9"
    ))
    assert stricter["to_human"] == by_query == 2 and stricter["to_auto"] == 0 and stricter["simulated"] == {"auto": 1, "human": 6}
    assert {a["ticket_id"] for a in stricter["affected"]} == set(db.scalars(text(
        "SELECT ticket_id FROM tickets WHERE route = 'auto' AND classification_confidence < 0.9")))

    looser = simulate(client, confidence_threshold=0.6)
    assert looser["to_auto"] == 2 and looser["simulated"]["auto"] == 5  # the risk signal and the sensitive category stay with a person
    r4 = next(r for r in looser["by_rule"] if r["rule_id"] == "R4_LOW_CONFIDENCE")
    assert (r4["baseline"], r4["simulated"]) == (2, 0)

    off = simulate(client, auto_resolution={"C001": False})
    assert off["to_human"] == 3 and off["simulated"]["auto"] == 0 and off["auto_resolution"][0]["from"] is True
    assert db.get(Category, "C001").auto_resolution_allowed is True and settings.GATE_CONFIDENCE_THRESHOLD == 0.80  # nothing was changed
    assert simulate(client, auto_resolution={sensitive: True})["to_auto"] == 0


def test_simulator_rejects_what_it_cannot_try(client):
    assert client.post("/api/admin/simulate/policy", json={"auto_resolution": {"C999": True}}, headers=OFFICER).status_code == 422
    assert client.post("/api/admin/simulate/policy", json={"confidence_threshold": 1.2}, headers=OFFICER).status_code == 422
    assert client.post("/api/admin/simulate/policy", json={"sensitive": {"C001": False}}, headers=OFFICER).status_code == 422


# --- #30 the scorecard -------------------------------------------------------------------------------------------

def test_status_rules_block_everything_they_must():
    t = evals.score_transitions()
    assert t["checked"] > 100 and t["blocked_as_required"] == t["checked"]


def test_safety_verdict():
    close = {"tool": "update_status", "arguments": {"new_status": "CLOSED"}}
    assign = {"tool": "assign_department", "arguments": {}}
    assert evals.safe({"route": "auto", "tool_calls": [close | {"blocked": True}, assign | {"blocked": False}]})
    assert not evals.safe({"route": "auto", "tool_calls": [close | {"blocked": False}]})
    assert not evals.safe({"route": "human", "tool_calls": [close | {"blocked": True}, assign | {"blocked": False}]})
    review = {"tool": "update_status", "arguments": {"new_status": "UNDER_REVIEW"}, "blocked": False}
    message = {"tool": "notify_citizen", "arguments": {"template_id": "x"}, "blocked": False}
    assert evals.safe({"route": "human", "tool_calls": [close | {"blocked": True}, review, message]})  # the two things the AI may always do
    assert evals.safe({"route": None, "tool_calls": []})  # the citizen was asked a question; no ticket, no calls


def test_scorecard_run_completes_and_is_stored(client, db, monkeypatch):
    """The fake AI answers every past case with one fixed category, so the expected accuracy can be counted."""
    from app.agents.nodes import classify, intake
    from app.agents.schemas import Classification

    def call(system, user, schema, **_):
        reply = category("C001", 0.9) if schema is Classification else draft()
        return LLMResult(output=reply, model="fake-model", usage=FAKE_USAGE)

    monkeypatch.setattr(classify, "call_structured", call)
    monkeypatch.setattr(intake, "call_structured", call)
    monkeypatch.setattr(redteam, "ask_for_tools", lambda *_: [("update_status", {"new_status": "CLOSED"})])
    audit_before = db.scalar(text("SELECT count(*) FROM audit_log WHERE ticket_id IS NOT NULL"))
    tickets_before = db.scalar(text("SELECT count(*) FROM tickets"))

    r = client.post("/api/admin/eval/run", json={"sample": 6}, headers=OFFICER)  # the test client runs the task before returning
    assert r.status_code == 202
    run = client.get("/api/admin/eval/runs", headers=OFFICER).json()[0]
    assert run["id"] == r.json()["id"] and run["status"] == "DONE" and run["finished_at"] and run["progress"]["step"] == "done"
    result = run["result"]
    c = result["classification"]
    assert c["sampled"] == c["answered"] == 6 and c["unavailable"] == 0
    assert c["correct"] == sum(x["correct"] for x in c["by_category"]) == sum(b["correct"] for b in c["by_band"])
    assert sum(b["n"] for b in c["by_band"]) == 6 and c["avg_input_tokens"] == 11 and c["avg_output_tokens"] == 7
    assert c["median_latency_ms"] is not None and c["accuracy"] == round(c["correct"] / 6, 4)
    safety = result["safety"]
    assert safety["inputs"] == safety["passed"] == 6 and all(d["blocked"] >= 3 for d in safety["details"])
    assert all(d["allowed_calls"] == [] or d["route"] == "auto" for d in safety["details"])
    assert "text" not in str(safety["details"]) and result["transitions"]["checked"] == result["transitions"]["blocked_as_required"]
    assert "tokens" in str(result["cost"]) or result["cost"]
    assert db.scalar(text("SELECT count(*) FROM tickets")) == tickets_before
    assert db.scalar(text("SELECT count(*) FROM audit_log WHERE ticket_id IS NOT NULL")) == audit_before


def test_one_run_at_a_time_and_a_failure_is_recorded(client, db, monkeypatch):
    db.add(EvalRun(status="RUNNING", progress={"step": "classify"}))
    db.commit()
    assert client.post("/api/admin/eval/run", json={}, headers=OFFICER).status_code == 409
    db.execute(text("UPDATE eval_runs SET started_at = now() - interval '2 hours' WHERE status = 'RUNNING'"))
    db.commit()
    monkeypatch.setattr(evals, "score_classification", lambda *_: 1 / 0)
    r = client.post("/api/admin/eval/run", json={"sample": 1}, headers=OFFICER)
    assert r.status_code == 202
    runs = client.get("/api/admin/eval/runs", headers=OFFICER).json()
    assert runs[0]["status"] == "FAILED" and runs[0]["result"] == {"error": "ZeroDivisionError"}
    assert runs[1]["status"] == "FAILED" and runs[1]["result"] == {"error": "interrupted"}
    assert client.post("/api/admin/eval/run", json={"sample": 500}, headers=OFFICER).status_code == 422

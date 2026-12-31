"""Extension 3: department dependencies and hand-off loops (docs/DECISIONS.md #182). One grievance carries linked
tasks; a task that waits cannot start; the grievance cannot be resolved while a required task is open; a task sent
A -> B -> A with no progress stops and the coordination cell's senior officer becomes responsible."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.db.models import Escalation, Task
from tests.test_graph import CHILD, OFFICER, category, draft


@pytest.fixture
def burst_pipe(file_ticket, client):
    """A burst pipe that damaged a road and a streetlight: three tasks, the road waits for the pipe."""
    t = file_ticket(draft(description_redacted="A burst pipe flooded the road and a streetlight went dark."), category("C001"))
    ids = [d["department_id"] for d in client.get("/api/departments").json()]
    water, power, roads = ids[1], ids[2], ids[0]

    def add(title, department, depends_on=(), **more):
        r = client.post("/api/tasks", json={"ticket_id": t.id, "title": title, "department_id": department, "days": 2, "depends_on": list(depends_on), **more}, headers=OFFICER)
        assert r.status_code == 201, r.text
        return r.json()["tasks"][-1]

    pipe = add("Repair the burst pipe", water)
    light = add("Inspect the streetlight", power)
    road = add("Repair the road", roads, [pipe["id"]])
    t.pipe, t.light, t.road, t.departments = pipe, light, road, (water, power, roads)
    return t


def act(client, task, action, **body):
    return client.post(f"/api/tasks/{task['id']}/{action}", json=body, headers=OFFICER)


def by_number(result, task):
    return next(x for x in result["tasks"] if x["id"] == task["id"])


def test_each_task_has_an_owner_a_deadline_and_a_status_and_the_road_waits(burst_pipe, client):
    tasks = burst_pipe.packet()["tasks"]
    assert [(x["title"], x["status"]) for x in tasks] == [("Repair the burst pipe", "READY"), ("Inspect the streetlight", "READY"), ("Repair the road", "WAITING")]
    pipe, light, road = tasks
    assert all(x["owner"] and x["department"]["id"] and x["number"].startswith("T-") for x in tasks)
    assert pipe["due_at"] and light["due_at"]  # two days from the moment they could start
    assert road["due_at"] is None and road["days"] == 2 and road["waiting_for"] == [pipe["number"]]
    assert road["depends_on"] == [{"id": pipe["id"], "number": pipe["number"], "title": "Repair the burst pipe", "done": False}]

    # The road cannot be started or finished early, whoever asks.
    for action in ("start", "complete"):
        r = act(client, road, action)
        assert r.status_code == 409 and pipe["number"] in r.json()["error"]["message"]
    # Electricity works in parallel with the pipe.
    assert by_number(act(client, light, "start").json(), light)["status"] == "IN_PROGRESS"

    done = act(client, pipe, "complete", note="Pipe replaced. Call 9876543210.").json()
    assert by_number(done, pipe)["status"] == "DONE" and by_number(done, pipe)["note"] == "Pipe replaced. Call [PHONE]."
    road = by_number(done, road)
    assert road["status"] == "READY" and road["due_at"] and road["waiting_for"] == [] and road["can"]["start"]
    assert done["open_required"] == [light["number"], road["number"]]


def test_the_grievance_stays_open_until_every_required_task_is_done(burst_pipe, client):
    t = burst_pipe
    # The complaint's own department reports "completed": the AI must not propose a resolution yet.
    assert t.department_completes().json()["status"] in ("ASSIGNED", "IN_PROGRESS")
    blocked = t.act("resolve", resolution_text="Everything is repaired.")
    assert blocked.status_code == 409 and "required tasks are open" in blocked.json()["error"]["message"]
    assert t.packet()["status"] in ("ASSIGNED", "IN_PROGRESS")
    assert any(a["action"] == "update_status:blocked" and "T-" in a["reason"] for a in t.packet()["audit"])

    act(client, t.pipe, "complete")
    act(client, t.light, "complete")
    assert t.act("resolve", resolution_text="Everything is repaired.").status_code == 409  # the road is still open
    last = act(client, t.road, "complete").json()
    assert last["open_required"] == []
    assert t.act("resolve", resolution_text="Pipe, light and road are repaired.").json()["status"] == "RESOLVED_PENDING_CONFIRMATION"
    assert t.confirm().json()["status"] == "CLOSED"
    # A finished complaint takes no new tasks.
    late = client.post("/api/tasks", json={"ticket_id": t.id, "title": "One more thing", "department_id": t.departments[0], "days": 1}, headers=OFFICER)
    assert late.status_code == 409


def test_an_optional_task_does_not_hold_the_grievance(file_ticket, client):
    t = file_ticket(draft(), category("C001"))
    department = client.get("/api/departments").json()[0]["department_id"]
    r = client.post("/api/tasks", json={"ticket_id": t.id, "title": "Repaint the kerb", "department_id": department, "days": 5, "required": False}, headers=OFFICER)
    assert r.json()["open_required"] == []
    assert t.act("resolve", resolution_text="Repaired.").json()["status"] == "RESOLVED_PENDING_CONFIRMATION"


def test_an_unchanged_task_sent_a_b_a_stops_and_the_senior_officer_takes_it(burst_pipe, client, db, webhook):
    t = burst_pipe
    a, b, _ = t.departments
    moved = act(client, t.pipe, "transfer", department_id=b, note="Not our pipe: it is a street lighting duct.")
    assert moved.status_code == 200 and by_number(moved.json(), t.pipe)["department"]["id"] == b
    sent = len(webhook.sent)

    back = act(client, t.pipe, "transfer", department_id=a, note="It is a water pipe. Ask Ramesh on 9876543210.")
    assert back.status_code == 200
    pipe = by_number(back.json(), t.pipe)
    assert pipe["department"]["id"] == "D020" and pipe["stopped_at"] and pipe["owner"].endswith("Senior officer")
    assert pipe["can"]["transfer"] is False and pipe["can"]["decide"] is True and pipe["can"]["complete"] is True
    # The whole history is kept, with the move that was refused.
    assert [(m["outcome"]) for m in pipe["transfers"]] == ["moved", "stopped"]
    assert "9876543210" not in str(pipe["transfers"])
    assert len(webhook.sent) == sent + 1 and webhook.sent[-1][1]["event"] == "task.handoff_stopped"
    assert "/D020" in webhook.sent[-1][0] and "description" not in webhook.sent[-1][1]

    p = t.packet()
    [alert] = [e for e in p["escalations"] if e["kind"] == "handoff_loop"]
    assert "with no progress" in alert["reason"] and alert["owner"] == pipe["owner"] and alert["acknowledged"] is False
    assert p["sla"]["escalation_level"] == 0  # an alert, not a step on the complaint's own ladder
    assert any(x["action"] == "task_handoff_stopped" for x in p["audit"])

    # No more passing it around.
    again = act(client, t.pipe, "transfer", department_id=b, note="Still not ours.")
    assert again.status_code == 409 and "stopped" in again.json()["error"]["message"]
    assert db.scalar(select(func.count()).select_from(Escalation).where(Escalation.ticket_id == t.id, Escalation.kind == "handoff_loop")) == 1

    # The senior officer decides who does it; then the work goes on.
    decided = act(client, t.pipe, "decide", department_id=a, note="Water Supply owns every pressurised pipe.")
    pipe = by_number(decided.json(), t.pipe)
    assert pipe["department"]["id"] == a and pipe["stopped_at"] is None and [m["outcome"] for m in pipe["transfers"]][-1] == "decided"
    assert by_number(act(client, t.pipe, "complete").json(), t.road)["status"] == "READY"


def test_a_hand_off_after_real_progress_is_not_a_loop(burst_pipe, client):
    t = burst_pipe
    a, b, _ = t.departments
    act(client, t.pipe, "transfer", department_id=b, note="Needs the lighting team's duct map first.")
    assert act(client, t.pipe, "progress", note="Duct map checked: the pipe runs under the footpath.").status_code == 200
    back = act(client, t.pipe, "transfer", department_id=a, note="Map attached, the repair is yours.")
    pipe = by_number(back.json(), t.pipe)
    assert pipe["department"]["id"] == a and pipe["stopped_at"] is None and [m["outcome"] for m in pipe["transfers"]] == ["moved", "moved"]


def test_the_number_of_returns_before_a_stop_is_a_setting(burst_pipe, client, monkeypatch):
    """With a limit of 2 a task may come back once with no progress; the second return is stopped (docs/DECISIONS.md #186)."""
    from app.config import settings
    monkeypatch.setattr(settings, "HANDOFF_LOOP_LIMIT", 2)
    t = burst_pipe
    a, b, _ = t.departments
    assert t.packet()["handoff_loop_limit"] == 2
    for department, note in [(b, "Not ours."), (a, "It is yours.")]:  # A -> B -> A: the first return is allowed
        pipe = by_number(act(client, t.pipe, "transfer", department_id=department, note=note).json(), t.pipe)
        assert pipe["stopped_at"] is None and pipe["department"]["id"] == department
    pipe = by_number(act(client, t.pipe, "transfer", department_id=b, note="No, yours.").json(), t.pipe)  # the second is not
    assert pipe["stopped_at"] and pipe["department"]["id"] == "D020"
    assert [m["outcome"] for m in pipe["transfers"]] == ["moved", "moved", "stopped"]


def test_what_a_task_may_not_do(burst_pipe, client, file_ticket):
    t = burst_pipe
    a = t.departments[0]
    assert act(client, t.pipe, "transfer", department_id=a).status_code == 422  # no reason given
    assert act(client, t.pipe, "transfer", department_id="D999", note="x y z").status_code == 422
    assert act(client, t.pipe, "transfer", department_id=t.pipe["department"]["id"], note="to ourselves").status_code == 422
    assert act(client, t.pipe, "decide", department_id=a, note="nothing was stopped").status_code == 409
    assert client.post("/api/tasks/999999/start", json={}, headers=OFFICER).status_code == 404
    assert client.post("/api/tasks", json={"ticket_id": t.id, "title": "x y z", "department_id": a, "days": 1}).status_code == 401
    # A task can only wait for a task of the same complaint.
    other = file_ticket(draft(locality="Taroda"), category("C001"))
    r = client.post("/api/tasks", json={"ticket_id": other.id, "title": "Fill the trench", "department_id": a, "days": 1, "depends_on": [t.pipe["id"]]}, headers=OFFICER)
    assert r.status_code == 422


def test_a_protected_complaint_sends_no_task_notice(file_ticket, client, webhook, db):
    t = file_ticket(draft(**CHILD), category("C018", 0.96))
    sent = len(webhook.sent)
    department = client.get("/api/departments").json()[0]["department_id"]
    r = client.post("/api/tasks", json={"ticket_id": t.id, "title": "Visit the place", "department_id": department, "days": 1}, headers=OFFICER)
    assert r.status_code == 201 and len(webhook.sent) == sent
    assert db.scalar(select(func.count()).select_from(Task).where(Task.ticket_id == t.id)) == 1

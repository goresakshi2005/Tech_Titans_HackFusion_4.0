"""Department dashboard (docs/DECISIONS.md #187): one row per department with counts of its complaints and tasks."""
from __future__ import annotations

from tests.test_graph import OFFICER, category, draft


def board(client):
    return client.get("/api/analytics/departments", headers=OFFICER).json()


def row(result, department_id):
    return next(r for r in result["departments"] if r["department_id"] == department_id)


def test_every_department_of_the_master_has_a_row_and_it_is_for_officers(client, db):
    from app.db.models import Department
    from sqlalchemy import func, select
    assert client.get("/api/analytics/departments").status_code == 401
    result = board(client)
    assert len(result["departments"]) == db.scalar(select(func.count()).select_from(Department))
    assert result["total"]["open"] == sum(r["open"] for r in result["departments"])


def test_a_new_complaint_and_its_tasks_are_counted_under_their_departments(client, file_ticket):
    before = board(client)
    t = file_ticket(draft(), category("C001"))
    department = t.packet()["department"]["id"]
    after = board(client)
    was, now = row(before, department), row(after, department)
    assert now["open"] == was["open"] + 1 and now["new_today"] == was["new_today"] + 1 and now["assigned"] == was["assigned"] + 1
    # Two linked tasks for another department: one can start, one waits for it.
    other = next(r["department_id"] for r in after["departments"] if r["department_id"] != department)
    add = lambda title, wait=(): client.post("/api/tasks", json={"ticket_id": t.id, "title": title, "department_id": other, "days": 2, "depends_on": list(wait)}, headers=OFFICER).json()["tasks"][-1]  # noqa: E731
    first = add("Repair the pipe")
    add("Repair the road", [first["id"]])
    tasks_before, tasks = row(after, other)["tasks"], row(board(client), other)["tasks"]
    assert tasks["ready"] == tasks_before["ready"] + 1 and tasks["waiting"] == tasks_before["waiting"] + 1
    client.post(f"/api/tasks/{first['id']}/complete", json={}, headers=OFFICER)
    tasks = row(board(client), other)["tasks"]
    assert tasks["done"] == tasks_before["done"] + 1 and tasks["ready"] == tasks_before["ready"] + 1 and tasks["waiting"] == tasks_before["waiting"]
    # The queue can be opened for one department: the filter that the dashboard links to.
    listed = client.get(f"/api/review/queue?department_id={department}", headers=OFFICER).json()
    assert t.id in [q["ticket_id"] for q in listed] and {q["department"]["id"] for q in listed} == {department}


def test_a_closed_complaint_moves_from_open_to_completed(client, file_ticket):
    t = file_ticket(draft(), category("C001"))
    department = t.packet()["department"]["id"]
    was = row(board(client), department)
    assert t.act("resolve", resolution_text="Filled and rolled.").status_code == 200 and t.confirm().status_code == 200
    now = row(board(client), department)
    assert now["open"] == was["open"] - 1 and now["completed"] == was["completed"] + 1

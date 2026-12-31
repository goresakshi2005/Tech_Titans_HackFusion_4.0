"""Duplicates move together (docs/DECISIONS.md #194, #199): what an officer or the department does to one complaint
of an incident is done to the others, with no separate confirmation of the grouping. What a citizen answers stays
their own."""
from sqlalchemy import select

from app.db.models import AuditLog, WorkOrder
from app.services import officer_notifications
from tests.test_dedup import CHILD, leak
from tests.test_graph import OFFICER, category, draft
from tests.test_officer_notifications import lines


def leaks(file_ticket, *confidence):
    return [file_ticket(leak(i), category("C003", c)) for i, c in enumerate(confidence)]


def statuses(*tickets):
    return [t.packet()["status"] for t in tickets]


def test_a_group_shares_actions_as_soon_as_it_is_grouped(file_ticket):
    a, b = leaks(file_ticket, 0.5, 0.5)
    assert a.packet()["incident"]["shares_actions"] is True and a.packet()["incident"]["confirmed"] is False
    r = a.act("approve_assignment").json()
    assert r["also_applied"]["applied"] == [b.id] and statuses(a, b) == ["ASSIGNED", "ASSIGNED"]


def test_a_complaint_taken_out_of_the_group_is_left_alone(file_ticket):
    a, b, c = leaks(file_ticket, 0.5, 0.5, 0.5)
    assert c.act("unlink_incident").status_code == 200  # a wrong match: not the same problem
    r = a.act("approve_assignment").json()
    assert r["also_applied"]["applied"] == [b.id] and statuses(a, b, c) == ["ASSIGNED", "ASSIGNED", "UNDER_REVIEW"]


def test_one_work_order_for_the_whole_problem(client, file_ticket, db):
    a, b, c = leaks(file_ticket, 0.5, 0.5, 0.5)
    a.act("approve_assignment")
    assert statuses(a, b, c) == ["ASSIGNED"] * 3
    db.expire_all()
    made = db.scalars(select(WorkOrder).where(WorkOrder.ticket_id.in_([a.id, b.id, c.id]))).all()
    assert [w.ticket_id for w in made] == [a.id]  # the department is asked once
    joined = db.scalars(select(AuditLog).where(AuditLog.ticket_id == b.id, AuditLog.action == "fire_webhook:joined")).one()
    assert joined.output == {"kind": "work_order", "work_order_id": made[0].id, "joined": True}
    number = f"WO-{made[0].id:06d}"
    assert [w["number"] for w in b.packet()["work_orders"]] == [number]  # the later complaint shows the order it joined
    listed = [w for w in client.get("/api/work-orders", headers=OFFICER).json()["work_orders"] if w["number"] == number]
    assert len(listed) == 1 and listed[0]["incident"] == {"id": a.packet()["incident"]["id"], "count": 3}
    # the department's report moves the one order, and all three complaints
    client.post("/api/admin/simulate/department-event", json={"ticket_id": a.id, "event": "started"}, headers=OFFICER)
    db.expire_all()
    assert db.get(WorkOrder, made[0].id).status == "IN_PROGRESS" and statuses(a, b, c) == ["IN_PROGRESS"] * 3


def test_a_complaint_that_joins_work_already_started_is_in_progress_too(client, file_ticket):
    a, b = leaks(file_ticket, 0.93, 0.5)  # one goes straight to the department, one waits for an officer
    client.post("/api/admin/simulate/department-event", json={"ticket_id": a.id, "event": "started"}, headers=OFFICER)
    assert statuses(a, b) == ["IN_PROGRESS", "UNDER_REVIEW"]
    b.act("approve_assignment")
    assert statuses(a, b) == ["IN_PROGRESS", "IN_PROGRESS"]
    assert [w["number"] for w in b.packet()["work_orders"]] == [w["number"] for w in a.packet()["work_orders"]]


def test_a_protected_complaint_never_joins_a_work_order(file_ticket, db):
    a, b = file_ticket(draft(**CHILD), category("C018", 0.96)), file_ticket(draft(**CHILD), category("C018", 0.96))
    a.act("approve_assignment")
    assert statuses(a, b) == ["ASSIGNED", "UNDER_REVIEW"]
    assert db.scalars(select(AuditLog).where(AuditLog.ticket_id.in_([a.id, b.id]), AuditLog.action == "fire_webhook:joined")).all() == []


def test_an_approval_reaches_every_duplicate_that_waits(file_ticket, db):
    a, b, c = leaks(file_ticket, 0.5, 0.5, 0.93)  # two wait for an officer, one is already with the department
    assert statuses(a, b, c) == ["UNDER_REVIEW", "UNDER_REVIEW", "ASSIGNED"]
    assert a.packet()["incident"]["shares_actions"] is True
    r = a.act("approve_assignment").json()
    name = a.packet()["incident"]["id"]
    assert r["also_applied"] == {"incident": name, "applied": [b.id], "skipped": [{"ticket_id": c.id, "why": "it is ASSIGNED"}]}
    assert statuses(a, b, c) == ["ASSIGNED"] * 3 and b.packet()["department"]["id"] == a.packet()["department"]["id"]
    row = db.scalars(select(AuditLog).where(AuditLog.ticket_id == b.id, AuditLog.step == "officer:approve_assignment")).one()
    assert row.actor_type == "HUMAN_OFFICER" and row.output == {"incident": name, "together_with": a.id} and a.id in row.reason


def test_one_resolution_and_one_photo_for_all_and_each_citizen_answers_alone(file_ticket):
    a, b, c = leaks(file_ticket, 0.93, 0.93, 0.5)
    a.act("confirm_incident")
    r = a.act("resolve", resolution_text="The main pipeline was repaired.").json()  # the helper adds the photo to `a` only
    assert r["also_applied"]["applied"] == [b.id]
    assert r["also_applied"]["skipped"] == [{"ticket_id": c.id, "why": "still waiting for an officer's decision"}]
    assert statuses(a, b, c) == ["RESOLVED_PENDING_CONFIRMATION", "RESOLVED_PENDING_CONFIRMATION", "UNDER_REVIEW"]
    assert "pipeline was repaired" in b.seen_by_citizen()["resolution_text"]
    # One citizen's answer is theirs alone: it neither closes nor reopens the others.
    assert a.confirm().status_code == 200
    assert statuses(a, b) == ["CLOSED", "RESOLVED_PENDING_CONFIRMATION"]
    assert b.dispute().status_code == 200
    assert a.packet()["status"] == "CLOSED" and b.packet()["route"] == "human"


def test_priority_department_and_escalation_are_shared(file_ticket):
    a, b = leaks(file_ticket, 0.93, 0.93)
    a.act("confirm_incident")
    assert a.act("set_priority", priority="CRITICAL").json()["also_applied"]["applied"] == [b.id]
    assert b.packet()["priority_label"] == "CRITICAL"
    assert a.act("escalate", note="The leak is flooding the road.").json()["also_applied"]["applied"] == [b.id]
    assert [t.packet()["sla"]["escalation_level"] for t in (a, b)] == [1, 1]
    assert a.act("override_department", department_id="D001").json()["also_applied"]["applied"] == [b.id]
    assert statuses(a, b) == ["UNDER_REVIEW"] * 2 and b.packet()["department"]["id"] == "D001"


def test_a_note_stays_with_one_complaint_and_a_rejection_reaches_the_group(file_ticket):
    a, b = leaks(file_ticket, 0.5, 0.5)
    assert a.act("add_note", note="Called the ward office.").json()["also_applied"] is None
    assert a.act("reject", note="This road belongs to the national highway authority.").json()["also_applied"]["applied"] == [b.id]
    assert statuses(a, b) == ["REJECTED", "REJECTED"]


def test_protected_complaints_are_always_handled_one_by_one(file_ticket):
    a, b = file_ticket(draft(**CHILD), category("C018", 0.96)), file_ticket(draft(**CHILD), category("C018", 0.96))
    a.act("confirm_incident")
    assert a.packet()["incident"]["shares_actions"] is False
    assert a.act("approve_assignment").json()["also_applied"] is None
    assert statuses(a, b) == ["ASSIGNED", "UNDER_REVIEW"]


def test_the_departments_report_reaches_the_duplicates_it_works_on(client, file_ticket, db):
    a, b, c = leaks(file_ticket, 0.5, 0.5, 0.5)
    a.act("confirm_incident")
    a.act("approve_assignment")
    assert statuses(a, b, c) == ["ASSIGNED"] * 3
    started = client.post("/api/admin/simulate/department-event", json={"ticket_id": a.id, "event": "started"}, headers=OFFICER)
    assert started.status_code == 200 and started.json()["also_applied"] == [b.id, c.id]
    assert statuses(a, b, c) == ["IN_PROGRESS"] * 3
    officer_notifications.backfill(db, limit=100000)  # whatever earlier tests left without a line
    before = len(lines(client, a)) + len(lines(client, b)) + len(lines(client, c))
    done = a.department_completes().json()
    assert done["also_applied"] == [b.id, c.id]
    assert all(any(x["action"] == "department_completed" for x in t.packet()["audit"]) for t in (a, b, c))
    # the bell rings once for the group, not once per duplicate
    assert len(lines(client, a)) + len(lines(client, b)) + len(lines(client, c)) == before + 1
    assert officer_notifications.backfill(db, limit=100000) == 0  # ... and the history agrees: no line per duplicate
    assert any(a.id in x["reason"] for x in b.packet()["audit"] if x["action"] == "department_completed")
    # ... and the officer then resolves all three with one action
    assert a.act("resolve", proof=False, resolution_text="Repaired.").json()["also_applied"]["applied"] == [b.id, c.id]
    assert statuses(a, b, c) == ["RESOLVED_PENDING_CONFIRMATION"] * 3


def test_the_sla_board_says_which_incident_a_row_belongs_to(client, file_ticket):
    a, b = leaks(file_ticket, 0.93, 0.93)
    alone = file_ticket(draft(), category("C001"))
    rows = {t["ticket_id"]: t for t in client.get("/api/sla/board", headers=OFFICER).json()["tickets"]}
    name = a.packet()["incident"]["id"]
    assert rows[a.id]["incident"] == rows[b.id]["incident"] == {"id": name, "count": 2, "confirmed": False, "one_by_one": False}
    assert rows[alone.id]["incident"] is None

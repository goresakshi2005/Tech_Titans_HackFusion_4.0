import { describe, expect, it } from "vitest";
import type { Task } from "./api";
import { deadline, tasksSummary } from "./Tasks";

const task = (over: Partial<Task>): Task => ({
  id: 1, number: "T-000001", title: "Repair the burst pipe", required: true, status: "READY", department: { id: "D002", name: "Water Supply" }, owner: "Water Supply",
  depends_on: [], waiting_for: [], days: 2, ready_at: null, due_at: null, overdue: false, note: null, stopped_at: null, completed_at: null, created_at: null,
  transfers: [], can: { start: true, progress: true, complete: true, transfer: true, decide: false }, ...over,
});

describe("linked tasks of a grievance", () => {
  it("says the complaint stays open while a required task is open", () => {
    const tasks = [task({ status: "DONE" }), task({ id: 2, status: "WAITING" }), task({ id: 3, status: "READY", required: false })];
    expect(tasksSummary(tasks)).toBe("1 of 2 required tasks done. The complaint stays open until all of them are.");
  });

  it("says the complaint can be resolved once every required task is done, optional ones aside", () => {
    expect(tasksSummary([task({ status: "DONE" }), task({ id: 2, status: "READY", required: false })])).toContain("can now be resolved");
  });

  it("gives a waiting task its time allowed, not a date it cannot keep", () => {
    expect(deadline(task({ status: "WAITING", days: 3 }))).toBe("3 days once it can start");
    expect(deadline(task({ status: "WAITING", days: 1 }))).toBe("1 day once it can start");
    expect(deadline(task({ due_at: "2026-12-31T10:00:00Z" }))).toMatch(/^Due /);
    expect(deadline(task({ due_at: "2026-12-01T10:00:00Z", overdue: true }))).toMatch(/^Overdue since /);
    expect(deadline(task({ status: "DONE", completed_at: "2026-12-30T10:00:00Z" }))).toMatch(/^Done /);
  });
});

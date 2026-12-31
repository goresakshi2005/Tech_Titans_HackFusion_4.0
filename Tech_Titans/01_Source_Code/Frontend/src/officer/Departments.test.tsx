import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { DepartmentRow } from "./api";
import { Board, busy } from "./Departments";

const row = (over: Partial<DepartmentRow>): DepartmentRow => ({
  department_id: "D002", department: "Water Supply Department", open: 0, new_today: 0, waiting_for_officer: 0, assigned: 0, in_progress: 0,
  awaiting_confirmation: 0, overdue: 0, escalated: 0, completed: 0, tasks: { ready: 0, in_progress: 0, waiting: 0, overdue: 0, done: 0 }, ...over,
});
const total = { open: 7, new_today: 1, waiting_for_officer: 2, assigned: 3, in_progress: 1, awaiting_confirmation: 1, overdue: 2, escalated: 1, completed: 4 };

describe("department dashboard", () => {
  it("knows a department with nothing from one with work", () => {
    expect(busy(row({}))).toBe(false);
    expect(busy(row({ tasks: { ready: 0, in_progress: 0, waiting: 1, overdue: 0, done: 0 } }))).toBe(true);
  });

  it("lists working departments with their counts, links each to its queue and keeps idle ones short", () => {
    const departments = [row({ open: 7, overdue: 2, tasks: { ready: 1, in_progress: 0, waiting: 2, overdue: 0, done: 0 } }), row({ department_id: "D013", department: "Agriculture Department" })];
    const html = renderToStaticMarkup(<MemoryRouter><Board data={{ departments, total, as_of: "2026-12-30T10:00:00Z" }} /></MemoryRouter>);
    for (const text of ["Open complaints", "Department with work", "2 overdue", 'href="/officer/queue?department=D002"', "Water Supply Department", "Linked tasks: 1 ready · 2 waiting", "Nothing yet for: Agriculture Department."]) expect(html).toContain(text);
    expect(html).not.toContain('data-department="D013"');
  });
});

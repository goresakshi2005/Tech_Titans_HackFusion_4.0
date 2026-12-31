import { expect, test } from "vitest";
import { hasRunningDeadline, hoursPastDeadline } from "./simulateTime";

const NOW = Date.parse("2026-12-25T10:00:00Z");
const sla = (due_at: string | null, days: number | null = 5) => ({ days, due_at, risk_score: null, risk_label: null, escalation_level: 0, escalation_level_name: null });

test("a ticket with time left jumps to one hour past its deadline", () => {
  expect(hoursPastDeadline(sla("2026-12-27T10:00:00Z"), NOW)).toBe(49);
  expect(hoursPastDeadline(sla("2026-12-25T10:20:00Z"), NOW)).toBe(2);
});

test("an escalated ticket jumps past the time its present level has", () => {
  expect(hoursPastDeadline({ ...sla("2026-12-20T10:00:00Z"), escalation_level: 1, level_due_at: "2026-12-26T10:00:00Z" }, NOW)).toBe(25);
  expect(hoursPastDeadline({ ...sla("2026-12-20T10:00:00Z"), escalation_level: 2, level_due_at: "2026-12-25T16:00:00Z" }, NOW)).toBe(7);
});

test("a deadline already missed needs one hour only", () => {
  expect(hoursPastDeadline(sla("2026-12-20T10:00:00Z", 3), NOW)).toBe(1);
});

test("offered only while the deadline is running", () => {
  expect(hasRunningDeadline({ status: "ASSIGNED", sla: sla("2026-12-27T10:00:00Z") })).toBe(true);
  expect(hasRunningDeadline({ status: "CLOSED", sla: sla("2026-12-27T10:00:00Z") })).toBe(false);
  expect(hasRunningDeadline({ status: "RESOLVED_PENDING_CONFIRMATION", sla: sla("2026-12-27T10:00:00Z") })).toBe(false);
  expect(hasRunningDeadline({ status: "SUBMITTED", sla: sla(null, null) })).toBe(false);
});

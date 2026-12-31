import { expect, test } from "vitest";
import { togetherState } from "./Incidents";

const ticket = (resolves_together: boolean) => ({ ticket_id: "NVR-000001", status: "ASSIGNED", priority_label: "HIGH" as const, similarity: null, summary: "", resolves_together });
const incident = (over = {}) => ({ tickets: [ticket(true), ticket(true), ticket(false)], sensitive: false, confirmed_by_officer: true, ticket_count: 3, ...over });

test("counts only the tickets a department is working on", () => {
  expect(togetherState(incident())).toEqual({ count: 2, blocked: null });
});

test("an automatic grouping needs no confirmation first (docs/DECISIONS.md #199)", () => {
  expect(togetherState(incident({ confirmed_by_officer: false }))).toEqual({ count: 2, blocked: null });
});

test("a single ticket needs no confirmation", () => {
  expect(togetherState(incident({ tickets: [ticket(true)], ticket_count: 1, confirmed_by_officer: false }))).toEqual({ count: 1, blocked: null });
});

test("never offered for a sensitive incident, or when no ticket is with a department", () => {
  expect(togetherState(incident({ sensitive: true })).count).toBe(0);
  expect(togetherState(incident({ tickets: [ticket(false)] }))).toEqual({ count: 0, blocked: null });
});

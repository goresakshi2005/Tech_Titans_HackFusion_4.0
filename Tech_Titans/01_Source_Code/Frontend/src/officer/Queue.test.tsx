import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Packet } from "./api";
import QueueTable from "./QueueTable";
import { counts, groupRows, inView, isWaiting, kindOf, matches, timeLeft } from "./queueView";

const NOW = new Date("2026-12-30T06:00:00Z").getTime();
const DAY = 86_400_000;
const at = (days: number) => new Date(NOW + days * DAY).toISOString();

function ticket(id: string, over: Partial<Packet> = {}, due: number | null = 5): Packet {
  return {
    ticket_id: id, created_at: at(-3), status: "ASSIGNED", priority_label: "MEDIUM", priority_score: 40, sentiment: "calm", urgency: "medium",
    taluka: "Nanded", locality: "Shivaji Nagar", route: "auto", gate_rule_ids: ["R_AUTO_OK"], gate_reason_text: "", identity_protected: false,
    repeat_of: null, out_of_scope_suspected: false, confidence_signals: null,
    category: { id: "C1", name: "Roads", subcategory: "Pothole on road" }, department: { id: "D1", name: "Public Works" }, assignee: null,
    confidence: 0.9, summary: "", input_mode: "text", incident: null, trace_url: null, evidence_summary: null, policy_version: null, details_needed: [],
    sla: { days: 10, due_at: due === null ? null : at(due), risk_score: null, risk_label: null, escalation_level: 0, escalation_level_name: null },
    ...over,
  };
}

const waiting = ticket("NVR-000001", { route: "human", status: "UNDER_REVIEW" });
const late = ticket("NVR-000002", { sla: { days: 10, due_at: at(-2.5), risk_score: null, risk_label: null, escalation_level: 2, escalation_level_name: "Collector" } });
const soon = ticket("NVR-000003", {}, 1.5);
const resolved = ticket("NVR-000004", { status: "RESOLVED_PENDING_CONFIRMATION" }, -4);

test("a ticket waits for the officer only in the human lane and before a decision", () => {
  expect(isWaiting(waiting)).toBe(true);
  expect(isWaiting(ticket("a", { route: "auto", status: "UNDER_REVIEW" }))).toBe(false);
  expect(isWaiting(ticket("b", { route: "human", status: "ASSIGNED" }))).toBe(false);
});

test("the tiles count what their view lists", () => {
  const all = [waiting, late, soon, resolved];
  expect(counts(all, NOW)).toEqual({ all: 4, needs: 1, overdue: 1, soon: 1, auto: 3 });
  expect(all.filter((p) => inView(p, "overdue", NOW)).map((p) => p.ticket_id)).toEqual(["NVR-000002"]);
});

test("a ticket that waits for the citizen is not called overdue", () => {
  expect(inView(resolved, "overdue", NOW)).toBe(false);
  expect(timeLeft(resolved, NOW).title).toBe("Waiting for the citizen");
});

test("the time line says how late or how near, and names an escalation", () => {
  expect(timeLeft(late, NOW)).toMatchObject({ tone: "late", title: "2 days overdue", note: "Escalated, level 2", used: 1 });
  expect(timeLeft(soon, NOW)).toMatchObject({ tone: "soon", title: "1 day left" });
  expect(timeLeft(ticket("c"), NOW)).toMatchObject({ tone: "ok", title: "5 days left", used: 0.5 });
  expect(timeLeft(ticket("d", {}, null), NOW)).toMatchObject({ tone: "none", title: "No due date" });
});

test("an escalated ticket shows the time its present level has", () => {
  const sla = { ...late.sla, escalation_level: 1, escalation_level_name: "Supervisor" };
  expect(timeLeft({ ...late, sla: { ...sla, level_due_at: new Date(NOW + 5 * 3_600_000).toISOString() } }, NOW)).toMatchObject({ tone: "soon", title: "Supervisor: 5 h left" });
  expect(timeLeft({ ...late, sla: { ...sla, level_due_at: new Date(NOW - 3 * 3_600_000).toISOString() } }, NOW)).toMatchObject({ tone: "late", title: "Supervisor: 3 h late" });
  expect(timeLeft({ ...late, sla: { ...sla, escalation_level: 2, intervention_at: new Date(NOW).toISOString() } }, NOW)).toMatchObject({ tone: "late", title: "Needs human intervention" });
});

test("search needs every word, in the number, problem, place or department", () => {
  expect(matches(waiting, "pothole shivaji")).toBe(true);
  expect(matches(waiting, "nvr-000001")).toBe(true);
  expect(matches(waiting, "public works")).toBe(true);
  expect(matches(waiting, "pothole pune")).toBe(false);
  expect(matches(waiting, "  ")).toBe(true);
});

test("tickets of one incident become one row where the first stood", () => {
  const incident = { id: "INC-1", count: 3, confirmed: true, title: "Water leak" };
  const rows = groupRows([ticket("a", { incident }), ticket("b"), ticket("c", { incident }), ticket("d", { incident: { ...incident, id: "INC-2" } })]);
  expect(rows.map((r) => (r.kind === "group" ? r.tickets.map((p) => p.ticket_id).join("+") : r.ticket.ticket_id))).toEqual(["a+c", "b", "d"]);
});

test("an incident filed several times keeps its number with one ticket in the list", () => {
  const rows = groupRows([ticket("a", { incident: { id: "INC-9", count: 3, confirmed: false, title: "Water leak" } }), ticket("b", { incident: { id: "INC-8", count: 1, confirmed: false, title: "Alone" } })]);
  expect(rows.map((r) => (r.kind === "group" ? r.id : r.ticket.ticket_id))).toEqual(["INC-9", "b"]);
});

test("the picture comes from the category words, with a general one as the fallback", () => {
  expect(kindOf(waiting)).toBe("road");
  expect(kindOf(ticket("e", { category: { id: "C9", name: "Revenue", subcategory: "Land record" } }))).toBe("other");
  expect(kindOf(ticket("f", { category: null }))).toBe("other");
});

test("the list offers Decide only where the officer must decide", () => {
  const html = renderToStaticMarkup(<QueueTable tickets={[waiting, late]} selected={null} onSelect={() => {}} now={NOW} />);
  expect(html).toContain('aria-label="Decide NVR-000001"');
  expect(html).toContain('aria-label="Open NVR-000002"');
  expect(html).toContain("2 days overdue");
  expect(html).not.toContain("R_AUTO_OK");
});

test("an incident is one folded row that says how many complaints it holds", () => {
  const incident = { id: "INC-1", count: 11, confirmed: true, title: "Water leak" };
  const html = renderToStaticMarkup(<QueueTable tickets={[ticket("NVR-000010", { incident }), ticket("NVR-000011", { incident })]} selected={null} onSelect={() => {}} now={NOW} />);
  expect(html).toContain("11 complaints");
  expect(html).toContain("2 of them in this list");
  expect(html.match(/data-testid="queue-row"/g)).toBeNull();
});

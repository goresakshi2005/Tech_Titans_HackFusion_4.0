import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { expect, test } from "vitest";
import type { Incident } from "./api";
import { Board } from "./Incidents";
import { found, inFilter, ordered, standWords, totals, viewOf } from "./incidentsView";

const NOW = new Date("2026-12-31T06:00:00Z").getTime();
const at = (days: number) => new Date(NOW + days * 86_400_000).toISOString();
type T = Incident["tickets"][number];
const ticket = (id: string, status: string, over: Partial<T> = {}): T => ({ ticket_id: id, status, priority_label: "MEDIUM", similarity: null, summary: `Words of ${id}`,
  resolves_together: true, created_at: at(-3), department: "Water Supply Department", due_at: at(4), intervention: false, ...over });
const incident = (id: string, tickets: T[], over: Partial<Incident> = {}): Incident => ({ incident_id: id, brief: null, can_brief: false, display_id: id, title: "Pipeline leakage: Vazirabad",
  category: "Pipeline leakage", status: "OPEN", ticket_count: tickets.length, confirmed_by_officer: false, sensitive: false, last_seen_at: at(0), taluka: "Nanded", locality: "Vazirabad", tickets, ...over });

const leak = incident("INC-LEAK", [ticket("NVR-000001", "UNDER_REVIEW", { priority_label: "CRITICAL", due_at: at(-3) }), ticket("NVR-000002", "ASSIGNED"), ticket("NVR-000003", "ASSIGNED"),
  ticket("NVR-000004", "IN_PROGRESS"), ticket("NVR-000005", "CLOSED", { priority_label: "CRITICAL" })]);
const light = incident("INC-LIGHT", [ticket("NVR-000010", "ASSIGNED", { department: "Electricity Department", due_at: at(1.5) }), ticket("NVR-000011", "IN_PROGRESS", { department: "Electricity Department" })],
  { category: "Street light not working", locality: "Shivaji Nagar" });
const child = incident("INC-CHILD", [ticket("NVR-000020", "UNDER_REVIEW", { intervention: true, department: "District Child Protection Unit" })], { category: "Child safety / protection concern", sensitive: true });
const done = incident("INC-DONE", [ticket("NVR-000030", "CLOSED"), ticket("NVR-000031", "RESOLVED_PENDING_CONFIRMATION")], { status: "RESOLVED" });

test("one problem is counted from its complaints", () => {
  const v = viewOf(leak, NOW);
  expect(v.counts).toEqual({ officer: 1, forwarded: 2, progress: 1, resolved: 1 });
  expect([v.open, v.waiting, v.overdue, v.department, v.priority]).toEqual([4, 1, true, "Water Supply Department", "CRITICAL"]);
  expect(v.time).toMatchObject({ tone: "late", title: "Overdue by 3 days", note: "most overdue of the 4" });
  expect(standWords(v.counts).map((w) => w.text)).toEqual(["1 with an officer", "2 forwarded", "1 in progress", "1 resolved"]);
});

test("the time left is the worst of the open complaints", () => {
  expect(viewOf(light, NOW).time).toMatchObject({ tone: "soon", title: "1 day left", note: "closest deadline of the 2" });
  expect(viewOf(child, NOW).time).toMatchObject({ tone: "late", title: "Needs human intervention" });
  expect(viewOf(done, NOW).time.tone).toBe("none");
  expect(viewOf(done, NOW).open).toBe(0);
});

test("the most urgent problem comes first and a finished one last", () => {
  const views = ordered([done, light, leak, child].map((i) => viewOf(i, NOW)));
  expect(views.map((v) => v.incident.display_id)).toEqual(["INC-LEAK", "INC-CHILD", "INC-LIGHT", "INC-DONE"]);
  expect(totals(views)).toEqual({ open: 3, complaints: 8, waiting: 2, overdue: 2, sensitive: 1 });
});

test("tiles and search narrow the list", () => {
  const [l, c, s, d] = [leak, child, light, done].map((i) => viewOf(i, NOW));
  expect([l, c, s, d].map((v) => inFilter(v, "waiting"))).toEqual([true, true, false, false]);
  expect([l, c, s, d].map((v) => inFilter(v, "sensitive"))).toEqual([false, true, false, false]);
  expect([l, c, s, d].map((v) => inFilter(v, "open"))).toEqual([true, true, true, false]);
  expect(found(s, "shivaji") && found(s, "electricity") && found(l, "nvr-000004") && found(l, "inc-leak")).toBe(true);
  expect(found(l, "street light")).toBe(false);
});

const draw = (opened: string | null, filter = "" as const) => renderToStaticMarkup(
  <MemoryRouter><Board views={ordered([leak, light, child, done].map((i) => viewOf(i, NOW)))} filter={filter} setFilter={() => {}} text="" setText={() => {}}
    opened={opened} setOpened={() => {}} auth="x" now={NOW} onDone={async () => {}} /></MemoryRouter>);

test("the page shows one row per problem and nothing of the complaints until a row is opened", () => {
  const html = draw(null);
  expect(html.split('data-testid="incident-row"').length - 1).toBe(4);
  for (const text of ["Open problems", "8 complaints", "Need my decision", "INC-LEAK", "Vazirabad, Nanded", "Water Supply Department", "1 with an officer", "Overdue by 3 days", "Decide", "decided one by one"])
    expect(html).toContain(text);
  expect(html).not.toContain("Words of NVR-000001");
  expect(html).not.toContain("incident-detail");
});

test("an opened row lists its complaints, the ones with an officer first", () => {
  const html = draw("INC-LEAK");
  expect(html.split('data-testid="incident-detail"').length - 1).toBe(1);
  expect(html.indexOf("Words of NVR-000001")).toBeGreaterThan(0);
  expect(html.indexOf("Words of NVR-000001")).toBeLessThan(html.indexOf("Words of NVR-000002"));
  expect(html).toContain("/officer/queue?ticket=NVR-000001");
  expect(html).toContain("Show all 5 complaints");
});

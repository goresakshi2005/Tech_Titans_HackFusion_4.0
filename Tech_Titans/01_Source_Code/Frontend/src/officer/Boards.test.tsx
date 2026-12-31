import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { Board, Detail, Overview as OverviewData, Packet, WorkOrderBoard } from "./api";
import { View as OverviewView } from "./Overview";
import { complaintsNote, matches, problemCount } from "./queueView";
import { firstSentence, Standing } from "./board";
import { sharedWords } from "./Actions";
import { deadlineWords, entries, groupOf, View as SlaView } from "./SlaBoard";
import { Notices } from "./TicketPanel";
import { Summary } from "./WorkOrders";

const html = (node: React.ReactNode) => renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>);
const NOW = Date.parse("2026-12-30T10:00:00Z");
type Ticket = Board["tickets"][number];
const ticket = (over: Partial<Ticket>): Ticket => ({
  ticket_id: "NVR-000010", status: "ASSIGNED", category: "Water quality concern", department: "Water Supply Department", taluka: "Loha", locality: "Loha Town",
  due_at: "2027-01-02T10:00:00Z", sla_used: 0.4, overdue: false, risk_score: 0.31, risk_label: "LOW", escalation_level: 0, alerts_unacknowledged: 0, ...over,
} as Ticket);

describe("list pages of the officer console", () => {
  it("keeps the first sentence of a long reason for a row", () => {
    expect(firstSentence("This category is marked sensitive. It must be handled by a person.")).toBe("This category is marked sensitive.");
    expect(firstSentence("Sensitive category")).toBe("Sensitive category");
    expect(firstSentence(null)).toBe("");
  });

  it("shows one chip for how a complaint stands: escalated before late before risk", () => {
    expect(html(<Standing level={2} overdue risk="HIGH" />)).toContain("Escalated · level 2");
    expect(html(<Standing level={0} overdue risk="HIGH" />)).toContain("Overdue");
    expect(html(<Standing level={0} risk="HIGH" />)).toContain("High delay risk");
    expect(html(<Standing level={0} risk="LOW" />)).toContain("On track");
  });

  it("says a deadline in days, not in percent", () => {
    expect(deadlineWords(ticket({}), NOW)).toBe("3 days left");
    expect(deadlineWords(ticket({ due_at: "2026-12-30T20:00:00Z" }), NOW)).toBe("Less than a day left");
    expect(deadlineWords(ticket({ due_at: "2026-12-19T04:05:00Z", overdue: true, sla_used: 12.25 }), NOW)).toBe("11 days late");
    expect([ticket({ overdue: true }), ticket({ sla_used: 0.8 }), ticket({})].map(groupOf)).toEqual(["late", "soon", "ok"]);
  });

  it("opens the SLA board on the overdue complaints and links each to its ticket", () => {
    const data = { tickets: [ticket({ ticket_id: "NVR-000003", due_at: "2026-12-19T04:05:00Z", overdue: true, sla_used: 12.25, escalation_level: 2, alerts_unacknowledged: 1 }), ticket({})],
      awaiting_confirmation: [], hotspots: [], departments: [], slowest_categories: [], hotspot_rule: { count: 3, days: 7 }, confirm_reminder_days: 3 } as unknown as Board;
    const out = html(<SlaView data={data} busy={false} onRaise={() => {}} now={NOW} />);
    for (const text of ["Overdue complaints", "11 days late", "Escalated · level 2", "Alert not seen yet", 'href="/officer/queue?ticket=NVR-000003"', "Close to the deadline", "On track"]) expect(out).toContain(text);
    expect(out).not.toContain("NVR-000010"); // on track: not in the overdue list
    expect(out).not.toContain("1225%");
  });

  it("shows the complaints of one incident as one row that speaks for its worst complaint", () => {
    const one = { id: "INC-AB12", count: 3, confirmed: false };
    const tickets = [
      ticket({ ticket_id: "NVR-000020", incident: one, sla_used: 0.5 }),
      ticket({ ticket_id: "NVR-000003", category: "Potholes / damaged roads", overdue: true, sla_used: 2, due_at: "2026-12-24T10:00:00Z" }),
      ticket({ ticket_id: "NVR-000036", incident: one, overdue: true, sla_used: 13, due_at: "2026-12-18T04:05:00Z", escalation_level: 2, status: "IN_PROGRESS" }),
      ticket({ ticket_id: "NVR-000042", incident: one, overdue: true, sla_used: 12, due_at: "2026-12-19T04:05:00Z", escalation_level: 1 }),
    ];
    const rows = entries(tickets);
    expect(rows.map((e) => [e.key, e.head.ticket_id, e.group, e.tickets.map((t) => t.ticket_id)])).toEqual([
      ["INC-AB12", "NVR-000036", "late", ["NVR-000036", "NVR-000042", "NVR-000020"]], // worst first; one late member makes the row late
      ["NVR-000003", "NVR-000003", "late", ["NVR-000003"]],
    ]);
    const data = { tickets, awaiting_confirmation: [], hotspots: [], departments: [], slowest_categories: [], hotspot_rule: { count: 3, days: 7 }, confirm_reminder_days: 3 } as unknown as Board;
    const out = html(<SlaView data={data} busy={false} onRaise={() => {}} now={NOW} />);
    expect(out.match(/data-testid="sla-row"/g)).toHaveLength(2); // four complaints, two rows
    for (const text of ["3 complaints", "filed 3 times", "12 days late", "most overdue of the 3", "Escalated · level 2", "not the same for all", 'href="/officer/queue?ticket=NVR-000036"', "INC-AB12"]) expect(out).toContain(text);
    // The tile counts problems, and says how many complaints they are (docs/DECISIONS.md #199).
    expect(out).not.toContain("NVR-000042"); // listed only when the row is opened
    expect(out).toContain("NVR-000003"); // a complaint by itself keeps its number on the row
  });

  it("counts problems first and shows an incident once, under its own number (docs/DECISIONS.md #199)", () => {
    const packet = (id: string, incident: string | null) => ({ ticket_id: id, status: "UNDER_REVIEW", route: "human", priority_label: "HIGH", category: { name: "Roads", subcategory: "Potholes" },
      locality: "Vazirabad", taluka: "Nanded", department: null, created_at: "2026-12-20T00:00:00Z", gate_reason_text: "Needs a person.",
      sla: { escalation_level: 0, escalation_level_name: null, risk_label: "LOW", due_at: null }, incident: incident && { id: incident, count: 3, confirmed: false, title: "Potholes" } }) as unknown as Packet;
    const waiting = [packet("NVR-000001", "INC-AB12"), packet("NVR-000002", "INC-AB12"), packet("NVR-000003", null)];
    expect(problemCount(waiting)).toBe(2);
    expect(complaintsNote(2, 3)).toBe("3 complaints");
    expect(complaintsNote(3, 3)).toBeUndefined();
    expect(matches(waiting[0], "inc-ab12")).toBe(true);
    const overview = { tiles: { new_today: 1, auto_routed_today: 0, open: 9, waiting_for_officer: 3, high_risk: 4, overdue: 6, awaiting_confirmation: 0 },
      problems: { open: 5, waiting_for_officer: 2, high_risk: 4, overdue: 3 },
      at_risk: [{ ticket_id: "NVR-000001", department: "PWD", status: "ASSIGNED", risk_score: 0.9, risk_label: "HIGH", sla_used: 1.2, overdue: true, escalation_level: 1, incident: { id: "INC-AB12", count: 3 } }],
      insights: [], briefing: null, silent: [] } as unknown as OverviewData;
    const out = html(<OverviewView data={overview} waiting={waiting} onDismiss={() => {}} />);
    expect(out.match(/data-testid="decide-row"/g)).toHaveLength(2); // three complaints, two rows
    for (const text of ["INC-AB12", "filed 3 times, 2 waiting", "6 complaints", "9 complaints", "3 complaints"]) expect(out).toContain(text);
    expect(out).not.toContain("NVR-000002");
  });

  it("says what an action did to the duplicates", () => {
    expect(sharedWords(null)).toBe("");
    expect(sharedWords({ incident: "INC-AB12", applied: [], skipped: [] })).toBe("");
    expect(sharedWords({ incident: "INC-AB12", applied: ["NVR-000042", "NVR-000020"], skipped: [{ ticket_id: "NVR-000059", why: "already closed" }] }))
      .toBe("Also done for 2 other complaints of INC-AB12: NVR-000042, NVR-000020. Left as it is: NVR-000059 (already closed).");
  });

  it("adds up the work orders of every department at each step", () => {
    const board = { statuses: ["ISSUED", "ACCEPTED", "IN_PROGRESS", "DONE"], work_orders: [], departments: [
      { department_id: "D001", department: "Public Works Department", total: 12, ISSUED: 8, ACCEPTED: 0, IN_PROGRESS: 1, DONE: 3 },
      { department_id: "D002", department: "Water Supply Department", total: 9, ISSUED: 8, ACCEPTED: 0, IN_PROGRESS: 0, DONE: 1 },
    ] } as WorkOrderBoard;
    const out = html(<Summary board={board} chosen="ISSUED" />);
    expect(out).toMatch(/aria-pressed="true"[^>]*>.*?>16<.*?Issued/s);
    expect(out).toMatch(/>4<.*?Done/s);
  });

  it("folds the notices to departments into one line and still says when one failed", () => {
    const sent = [{ id: 1, kind: "work_order", mock_webhook_id: "MOCK-WEBHOOK-D022", response_code: 200, ts: "" }, { id: 2, kind: "task", mock_webhook_id: "MOCK-WEBHOOK-D002", response_code: 500, ts: "" }] as Detail["webhooks"];
    const out = html(<Notices sent={sent} />);
    expect(out).toContain("2 notices sent to departments");
    expect(out).toContain("1 failed");
    expect(html(<Notices sent={sent.slice(0, 1)} />)).toContain("1 notice sent to departments, all delivered");
    expect(html(<Notices sent={[]} />)).toBe("");
  });
});

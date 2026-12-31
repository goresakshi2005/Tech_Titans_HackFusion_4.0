import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Pattern, RecurringReport } from "./api";
import { MemoryRouter } from "react-router-dom";
import { patternLine, RecurringView, whenLine } from "./Recurring";

const one = (id: string, filed: string, repaired: string | null = null) => ({ id, source: "ticket" as const, filed, repaired, locality: "Shastri Nagar" });
const base = { category_id: "C005", category: "Pipeline leakage", taluka: "Nanded", locality: "Shastri Nagar", report_count: 4 };
const single: Pattern = {
  ...base, pattern: "one_incident", episode_count: 1, reports: 4, why: ["4 reports within 2 days, and no repair was recorded in between.", "They are reports of one event by several people."],
  episodes: [{ number: 1, started: "2026-12-28", repaired: null, reports: 4, days_after_previous_repair: null, cases: ["NVR-1", "NVR-2", "NVR-3", "NVR-4"].map((id) => one(id, "2026-12-28")) }],
};
const returning: Pattern = {
  ...base, locality: "Ganesh Nagar", pattern: "recurring", episode_count: 3, returns: 2, gaps_days: [120, 125], department: "Water Supply Department",
  why: ["Reported in 3 separate episodes.", "2 times it came back after a recorded repair.", "The repairs treat a symptom."],
  uncertainty: ["3 episodes is a small number.", "\"Ganesh Nagar\" is a broad area."],
  followed_by: [{ category: "Potholes / damaged roads", case_id: "NVR-9", filed: "2026-07-01", days_after_repair: 10, repair_of: "2026-06-21" }],
  proposal: "Preventive inspection, for an officer to review: ask Water Supply Department to look for the cause.", inspection_case: null,
  episodes: [
    { number: 1, started: "2026-02-10", repaired: "2026-02-20", reports: 1, days_after_previous_repair: null, cases: [one("NVR-5", "2026-02-10", "2026-02-20")] },
    { number: 2, started: "2026-06-20", repaired: "2026-06-21", reports: 1, days_after_previous_repair: 120, cases: [one("NVR-6", "2026-06-20", "2026-06-21")] },
    { number: 3, started: "2026-10-24", repaired: null, reports: 1, days_after_previous_repair: 125, cases: [one("NVR-7", "2026-10-24")] },
  ],
};
const rule = { min_episodes: 3, lookback_days: 1095, same_incident_days: 14, follow_days: 60 };
const KEY = "C005|Nanded|Ganesh Nagar";
const show = (data: Partial<RecurringReport>, opened: string | null = null) =>
  renderToStaticMarkup(<MemoryRouter><RecurringView data={{ recurring: [], one_incident: [], rule, ...data }} opened={opened} /></MemoryRouter>);

describe("returning problems and possible root causes", () => {
  it("tells the two patterns apart in one line", () => {
    expect(patternLine(single)).toBe("4 reports of one event, no repair in between");
    expect(patternLine(returning)).toBe("3 separate episodes, 2 after a recorded repair");
  });

  it("counts both lists and the open inspection cases in the tiles", () => {
    const html = show({ recurring: [returning, { ...returning, locality: "Takli", inspection_case: "NVR-000090" }], one_incident: [single] });
    expect(html).toMatch(/data-testid="tile-returning".*?>2<.*?Keep returning after repairs/s);
    expect(html).toMatch(/data-testid="tile-events".*?>1<.*?One event, many reports/s);
    expect(html).toMatch(/data-testid="tile-inspections".*?>1<.*?Inspection case open.*?1 waiting for a decision/s);
  });

  it("shows several reports of one leak as one row, with no inspection proposed", () => {
    const html = show({ one_incident: [single] });
    for (const text of ["One incident", "Shastri Nagar, Nanded", "All on one day · 28 Dec 2026", "No repair recorded yet", "NVR-1, NVR-2, and 2 more", "moves to the list above"]) expect(html).toContain(text);
    expect(whenLine({ ...single, first_report: "2026-12-04", last_report: "2026-12-30" } as typeof single)).toBe("Over 26 days · from 4 Dec 2026");
    expect(html).not.toContain("raise-inspection");
    expect(html).not.toContain("What is not certain");
  });

  it("links one event to its incident when the system grouped the reports", () => {
    const html = show({ one_incident: [{ ...single, incident: "INC-4c69c58d" } as Pattern] });
    expect(html).toContain('href="/officer/incidents?find=INC-4c69c58d"');
    expect(html).toContain("See the incident");
    expect(html).not.toContain("NVR-1,");
  });

  it("shows a returning problem as one closed row: episodes, how often it came back, when it was last seen", () => {
    const html = show({ recurring: [returning] });
    for (const text of ["Keeps returning", "Ganesh Nagar, Nanded · Water Supply Department", "since Feb 2026", "2 times", "120 and 125 days after the repair", "24 Oct 2026", ">Review<"]) expect(html).toContain(text);
    expect(html.match(/days after the repair" class="[^"]*bg-danger/g)).toHaveLength(2);
    expect(html).not.toContain("returning-detail");
  });

  it("opens the row in place: every episode with dates and case IDs, the proposal first, the doubt folded under it", () => {
    const html = show({ recurring: [returning] }, KEY);
    for (const text of ["What happened", "first report", "120 days after the repair", "125 days after the repair", "not recorded", "NVR-5", "NVR-7", "It may be unrelated", "NVR-9",
      "Suggested step", "Preventive inspection, for an officer to review", 'data-testid="raise-inspection"', "Nothing happens until an officer decides",
      "<details", "Why this is a suggestion, not a finding", "What is not certain", "small number"]) expect(html).toContain(text);
    expect(html.indexOf("Suggested step")).toBeLessThan(html.indexOf("What is not certain"));
  });

  it("names the inspection case, with a link to it, instead of offering a second one", () => {
    const html = show({ recurring: [{ ...returning, inspection_case: "NVR-000090" }] }, KEY);
    expect(html).toContain("NVR-000090");
    expect(html).toContain('href="/officer/queue?ticket=NVR-000090"');
    expect(html).toContain(">Open<");
    expect(html).not.toContain("raise-inspection");
  });
});

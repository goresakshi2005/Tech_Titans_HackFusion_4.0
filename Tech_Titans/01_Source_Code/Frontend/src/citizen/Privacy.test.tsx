import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Summary, WorkOrderBadge } from "../officer/WorkOrders";
import type { WorkOrderBoard } from "../officer/api";
import { ERASED, type ComplaintDetail } from "../shared/api";
import { strings } from "../shared/i18n";
import ConsentNotice from "./ConsentNotice";
import ErasePanel from "./ErasePanel";
import { DetailView } from "./Tracker";

const detail: ComplaintDetail = {
  ticket_id: "NVR-000001", status: "ASSIGNED", created_at: "2026-12-15T05:00:00Z", description: ERASED, department: "Public Works Department",
  sla_days: 5, identity_protected: false, resolution_text: null, resolution_by: null, rejection_reason: null, incident_summary: null, can_explain: true,
  status_history: [{ status: "SUBMITTED", ts: "2026-12-15T05:00:00Z", actor_type: "CITIZEN" }], notifications: [],
};

describe("consent and erasure", () => {
  it("shows the notice in the reader's language before anything is filed", () => {
    for (const code of ["en", "hi", "mr"] as const) {
      const html = renderToStaticMarkup(<ConsentNotice t={strings[code]} />);
      expect(html).toContain('data-testid="consent"');
      expect(html).toContain(strings[code].consentNotice.slice(0, 20));
    }
  });

  it("asks before erasing: the first screen has no button that erases", () => {
    const html = renderToStaticMarkup(<ErasePanel citizenId="x" t={strings.mr} onErased={() => {}} />);
    expect(html).toContain(strings.mr.eraseExplain);
    expect(html).toContain('data-testid="erase"');
    expect(html).not.toContain("erase-confirm");
  });

  it("tells the citizen in their language that their words were erased", () => {
    const html = renderToStaticMarkup(<DetailView data={detail} language="mr" t={strings.mr} saving={false} onConfirm={() => {}} onDispute={() => {}} />);
    expect(html).toContain(strings.mr.erasedText);
    expect(html).not.toContain("Erased at the citizen");
  });
});

describe("work orders", () => {
  const board: WorkOrderBoard = {
    statuses: ["ISSUED", "ACCEPTED", "IN_PROGRESS", "DONE"],
    departments: [{ department_id: "D001", department: "Public Works Department", total: 5, ISSUED: 1, ACCEPTED: 1, IN_PROGRESS: 2, DONE: 1 }],
    work_orders: [],
  };

  it("counts the work orders at each step", () => {
    const html = renderToStaticMarkup(<Summary board={board} />);
    for (const name of ["Issued", "Accepted", "In progress", "Done"]) expect(html).toContain(name);
    expect(html.match(/tabular-nums[^"]*">(\d+)</g)?.map((m) => m.replace(/.*>(\d+)<$/, "$1"))).toEqual(["1", "1", "2", "1"]);
    expect(renderToStaticMarkup(<Summary board={{ ...board, departments: [] }} />)).toBe("");
  });

  it("names every status in words", () => {
    expect(board.statuses.map((s) => renderToStaticMarkup(<WorkOrderBadge status={s} />).replace(/<[^>]+>/g, ""))).toEqual(["Issued", "Accepted", "In progress", "Done"]);
  });
});

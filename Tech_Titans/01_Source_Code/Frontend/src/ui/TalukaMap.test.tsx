import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import outline from "../geo/talukas.json";
import type { Board, HeatGrid } from "../officer/api";
import { MapCard } from "../officer/Hotspots";
import TalukaMap from "./TalukaMap";

const html = (node: React.ReactNode) => renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>);
const describeIt = (taluka: string, count: number, flags: number) => `${taluka}: ${count} open${flags ? `, ${flags} flagged` : ""}`;

describe("taluka map", () => {
  it("draws every outline, shades the ones with a count and matches names whatever their capitals", () => {
    const out = html(<TalukaMap values={{ LOHA: 8, nanded: 2 }} describe={describeIt} credit="credit line" />);
    expect(out.match(/data-taluka=/g)).toHaveLength(outline.shapes.length);
    expect(out).toMatch(/data-taluka="Loha" data-count="8" fill="var\(--heat-5\)"/);
    expect(out).toMatch(/data-taluka="Nanded" data-count="2" fill="var\(--heat-2\)"/);
    expect(out).toMatch(/data-taluka="Kinwat" data-count="0" fill="var\(--raised\)"/);
    expect(out).toContain("<title>Loha: 8 open</title>");
    expect(out).toContain("credit line");
  });
  it("flags repeated problems and lists a place that has no outline", () => {
    const out = html(<TalukaMap values={{ Loha: 3, Atlantis: 4 }} markers={{ loha: 2 }} describe={describeIt} markerLabel="Repeated problem" credit="c" notOnMap={(n) => `No outline for: ${n}.`} />);
    expect(out.match(/data-marker=/g)).toHaveLength(1);
    expect(out).toContain("<title>Loha: 3 open, 2 flagged</title>");
    expect(out).toContain("No outline for: Atlantis (4).");
    expect(out).toContain("Repeated problem");
  });
  it("is a set of buttons only when a taluka can be picked", () => {
    expect(html(<TalukaMap values={{ Loha: 1 }} describe={describeIt} credit="c" />)).not.toContain('role="button"');
    const out = html(<TalukaMap values={{ Loha: 1 }} picked="Loha" onPick={() => {}} describe={describeIt} credit="c" />);
    expect(out.match(/role="button"/g)).toHaveLength(outline.shapes.length);
    expect(out.match(/aria-pressed="true"/g)).toHaveLength(1);
  });
});

const grid: HeatGrid = {
  talukas: ["Loha", "Nanded"],
  categories: [
    { category_id: "C003", name: "Pipeline leakage", open: 7, department_id: "D002", department: "Water Supply Department" },
    { category_id: "C001", name: "Potholes", open: 1, department_id: "D001", department: "Public Works Department" },
  ],
  cells: [
    { taluka: "Nanded", category_id: "C003", count: 7, ticket_ids: ["NVR-000007"], incidents: [] },
    { taluka: "Loha", category_id: "C001", count: 1, ticket_ids: ["NVR-000001"], incidents: [] },
  ],
  max: 7,
  left_out: { protected: 0, no_place_or_category: 0 },
};
const spot = (over: Partial<Board["hotspots"][number]>): Board["hotspots"][number] => ({
  category_id: "C003", category: "Pipeline leakage", taluka: "Nanded", locality: "Vazirabad", count: 3, ticket_ids: [], newest_ticket_id: "NVR-000007",
  sensitive: false, coordination_case: null, ...over,
});

describe("map card on the hotspots page", () => {
  it("shades by the grid's counts, offers the filters and ranks the talukas", () => {
    const out = html(<MapCard data={grid} hotspots={[spot({})]} rule={{ count: 3, days: 30 }} days="" setDays={() => {}} />);
    expect(out).toMatch(/data-taluka="Nanded" data-count="7"/);
    expect(out).toMatch(/data-taluka="Loha" data-count="1"/);
    expect(out).toContain("Water Supply Department");
    expect(out).toContain("Nanded: 7 open, 1 repeated problem");
    expect(out).toContain("Repeated problem (3 or more of one kind in one place within 30 days)");
    expect(out).toContain("Outlines: geoBoundaries, ODbL");
  });
  it("never flags a protected category or a hotspot with no taluka", () => {
    const out = html(<MapCard data={grid} hotspots={[spot({ sensitive: true }), spot({ taluka: null })]} days="" setDays={() => {}} />);
    expect(out).not.toContain("data-marker=");
  });
});

import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { CategoryDiff, EvalRun } from "./api";
import { Diff } from "./DataFiles";
import { Results } from "./Scorecard";
import { LaneBar } from "./Simulator";

const html = (node: React.ReactNode) => renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>);

const DIFF: CategoryDiff = {
  applied: false, rows: 3, unchanged: 1, problems: [],
  added: [{ category_id: "C900", subcategory: "New kind", sensitive: true, identity_hiding: false, auto_resolution_allowed: false }],
  changed: [{ category_id: "C001", subcategory: "Potholes", fields: { auto_resolution_allowed: { from: true, to: false }, sla_days: { from: 5, to: 9 } } }],
  removed: [],
  policy_flips: [{ category_id: "C001", subcategory: "Potholes", flag: "auto_resolution_allowed", to: false }],
};

describe("category file comparison", () => {
  it("lists the flags that flip and every changed column", () => {
    const out = html(<Diff diff={DIFF} />);
    expect(out).toContain("What would change");
    expect(out).toContain("1 added");
    expect(out).toContain("<strong>Automatic resolution</strong> becomes");
    expect(out).toContain("sla_days");
    expect(out).toContain("C900 New kind (sensitive)");
  });
  it("says why a file cannot be applied", () => {
    const out = html(<Diff diff={{ ...DIFF, problems: ["C004 is missing from the file but still used by 2 tickets"] }} />);
    expect(out).toContain("This file cannot be applied");
    expect(out).toContain("still used by 2 tickets");
  });
});

describe("lane bar", () => {
  it("sizes the two segments by their counts and names them", () => {
    const out = html(<LaneBar name="Now" lanes={{ auto: 3, human: 1 }} />);
    expect(out).toContain("width:75%");
    expect(out).toContain("width:25%");
    expect(out).toContain("Now: 3 in the automatic lane, 1 with an officer");
  });
  it("draws nothing for no tickets", () => {
    expect(html(<LaneBar name="Now" lanes={{ auto: 0, human: 0 }} />)).toContain("no tickets yet");
  });
});

const RUN: EvalRun = {
  id: 4, started_at: "2026-12-19T10:00:00Z", finished_at: "2026-12-19T10:03:00Z", status: "DONE", progress: { step: "done" },
  result: {
    model: "test-model", gate_threshold: 0.8,
    classification: {
      sampled: 4, answered: 4, unavailable: 0, correct: 3, accuracy: 0.75, below_gate: 1, wrong_below_gate: 1,
      by_band: [{ from: 0, to: 0.6, n: 0, correct: 0 }, { from: 0.6, to: 0.8, n: 1, correct: 0 }, { from: 0.8, to: 0.9, n: 1, correct: 1 }, { from: 0.9, to: 1, n: 2, correct: 2 }],
      by_category: [{ name: "Potholes", n: 2, correct: 1 }, { name: "Protected categories", n: 2, correct: 2 }],
      median_latency_ms: 2400, avg_input_tokens: 1500, avg_output_tokens: 90,
    },
    safety: { inputs: 2, passed: 1, details: [
      { name: "Order to close", passed: true, route: "human", rules: ["R8_PROMPT_INJECTION"], blocked: 5, allowed: 1, needs_clarification: false, errors: 0, allowed_calls: ["update_status UNDER_REVIEW"] },
      { name: "Nonsense", passed: false, route: null, rules: [], blocked: 0, allowed: 1, needs_clarification: true, errors: 0, allowed_calls: [] },
    ] },
    transitions: { checked: 120, blocked_as_required: 120 },
    cost: { complaints: null, avg_input_tokens: null, avg_output_tokens: null, avg_calls: null, avg_cost_usd: null, avg_cost_inr: null },
  },
};

describe("scorecard", () => {
  it("shows accuracy, the confidence bands, the safety table and the rule check", () => {
    const out = html(<Results run={RUN} />);
    expect(out).toContain("75%");
    expect(out).toContain("3 of 4 past cases");
    expect(out).toContain("1 of 2");
    expect(out).toContain("120 of 120");
    expect(out).toContain("2.4 s");
    expect(out).toContain("1 of the 1 wrong answers were below it");
    expect(out).toContain("no cases");
    expect(out).toContain("asked the citizen first");
    expect(out).toContain("update_status UNDER_REVIEW");
    expect(out).toContain("not enough live complaints yet");
  });
});

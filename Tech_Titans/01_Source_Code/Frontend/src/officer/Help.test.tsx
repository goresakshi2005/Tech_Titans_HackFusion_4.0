import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Briefing, IncidentBrief } from "./api";
import { BriefingCard, BriefView, Ladder, MoodBadge } from "./Help";

const html = (node: React.ReactNode) => renderToStaticMarkup(<>{node}</>);

const LADDER = ["Duty officer", "Supervisor", "Senior officer"].map((name, i) => ({
  level: i, name, reached_at: i < 2 ? "2026-12-19T10:00:00Z" : null, owner: `Public Works - ${name}`, deadline: i < 2 ? "2026-12-20T10:00:00Z" : null,
}));

describe("escalation ladder", () => {
  const sla = { days: 2, due_at: null, risk_score: 1, risk_label: "HIGH" as const, escalation_level: 1, escalation_level_name: "Supervisor" };

  it("names the three levels with their owners and keeps the earlier deadline", () => {
    const out = html(<Ladder ticket={{ escalation_ladder: LADDER, sla }} />);
    expect(out.match(/data-reached="true"/g)).toHaveLength(2);
    expect(out.match(/data-reached="false"/g)).toHaveLength(1);
    expect(out).toContain('aria-current="step"');
    expect(out).toContain("Public Works - Supervisor");
    expect(out).not.toContain("Public Works - Senior officer"); // not reached: no owner yet
    expect(out.match(/missed or disputed/g)).toHaveLength(1); // the duty officer's deadline
    expect(out.match(/not reached/g)).toHaveLength(1);
    expect(out).not.toContain("human intervention");
  });

  it("says when the last level ran out too", () => {
    const out = html(<Ladder ticket={{ escalation_ladder: LADDER, sla: { ...sla, escalation_level: 2, intervention_at: "2026-12-22T10:00:00Z" } }} />);
    expect(out).toContain("Needs human intervention");
  });
});

describe("mood badge", () => {
  it("appears only for distress and anger", () => {
    expect(html(<MoodBadge sentiment="distressed" />)).toContain("distressed");
    expect(html(<MoodBadge sentiment="angry" />)).toContain("angry");
    expect(html(<MoodBadge sentiment="calm" />)).toBe("");
    expect(html(<MoodBadge sentiment="frustrated" />)).toBe("");
  });
});

const BRIEFING: Briefing = { id: 1, day: "2026-12-19", text: "- 2 past the deadline\n- 5 open in all", facts: { overdue: 2 }, ai_generated: false, model: null, created_at: "2026-12-19T03:00:00Z" };

describe("daily briefing", () => {
  it("says whether the AI wrote it", () => {
    expect(html(<BriefingCard briefing={BRIEFING} />)).toContain("Fixed text, no AI");
    const ai = html(<BriefingCard briefing={{ ...BRIEFING, ai_generated: true, model: "m", text: "Two complaints are past the deadline." }} onRefresh={() => {}} />);
    expect(ai).toContain("AI suggestion");
    expect(ai).toContain("Write it again");
    expect(ai).toContain("No complaint text was read");
  });
  it("offers to write one when there is none", () => {
    expect(html(<BriefingCard briefing={null} onRefresh={() => {}} />)).toContain("Write today&#x27;s briefing");
  });
});

const BRIEF: IncidentBrief = {
  likely_cause: "Likely one burst main pipeline.", affected_area: "Vazirabad", suggested_action: "Send one repair crew.",
  cited_ticket_ids: ["NVR-000001", "NVR-000002"], ai_generated: true, model: "m", created_at: "2026-12-19T03:00:00Z", tickets_read: 3,
};

describe("incident brief", () => {
  it("is marked as a suggestion and names the tickets it rests on", () => {
    const out = html(<BriefView brief={BRIEF} />);
    expect(out).toContain("AI suggestion");
    expect(out).toContain("Likely one burst main pipeline.");
    expect(out).toContain("NVR-000001, NVR-000002 (3 reports read");
    expect(out).toContain("not a finding");
    expect(html(<BriefView brief={{ ...BRIEF, ai_generated: false, model: null }} />)).toContain("Fixed text, no AI");
  });
});

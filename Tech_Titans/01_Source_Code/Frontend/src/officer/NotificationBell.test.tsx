import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { BellLine } from "./api";
import { ago, badge, BellList } from "./NotificationBell";

const NOW = new Date("2026-12-30T10:00:00Z").getTime();
const line = (over: Partial<BellLine> = {}): BellLine => ({
  id: 7, kind: "dispute", level: "high", title: "The citizen says it is not solved", ticket_id: "NVR-000027",
  category: "Potholes / damaged roads", place: "Ardhapur Town, Ardhapur", ts: "2026-12-30T09:55:00Z", ...over,
});

describe("the officer's bell", () => {
  it("shows a number only when something is new, and keeps it short", () => {
    expect(badge(0)).toBe("");
    expect(badge(3)).toBe("3");
    expect(badge(250)).toBe("99+");
  });

  it("tells the time in plain words", () => {
    expect(ago("2026-12-30T09:59:40Z", NOW)).toBe("just now");
    expect(ago("2026-12-30T09:55:00Z", NOW)).toBe("5 min ago");
    expect(ago("2026-12-30T07:00:00Z", NOW)).toBe("3 h ago");
    expect(ago("2026-12-28T10:00:00Z", NOW)).toBe("2 d ago");
  });

  it("lists what happened, where, and on which complaint", () => {
    const html = renderToStaticMarkup(<BellList items={[line(), line({ id: 5, kind: "confirmed", level: "low", title: "The citizen confirmed it is fixed" })]} seen={6} now={NOW} onOpen={() => {}} />);
    expect(html).toContain("The citizen says it is not solved");
    expect(html).toContain("Potholes / damaged roads · Ardhapur Town, Ardhapur");
    expect(html).toContain("NVR-000027");
    expect(html).toContain("5 min ago");
    expect(html.match(/data-new="true"/g)).toHaveLength(1); // only the line newer than what was seen
    expect(html).toContain('data-kind="confirmed"');
  });

  it("shows no place for a protected complaint", () => {
    const html = renderToStaticMarkup(<BellList items={[line({ category: "Child safety / protection concern", place: null })]} seen={0} now={NOW} onOpen={() => {}} />);
    expect(html).toContain("Child safety / protection concern</span>");
    expect(html).not.toContain(" · </span>");
  });

  it("says so when there is nothing yet", () => {
    expect(renderToStaticMarkup(<BellList items={[]} seen={0} now={NOW} onOpen={() => {}} />)).toContain("Nothing yet");
  });
});

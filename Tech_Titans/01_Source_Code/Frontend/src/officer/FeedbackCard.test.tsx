import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Detail } from "./api";
import FeedbackCard, { stars, waiting } from "./FeedbackCard";

const notFixed = { fixed: false, rating: 1, reason: "The pothole is still there.", ts: "2026-12-31T05:00:00Z",
  review: { kind: "work_not_done", suggestion: "work_again" as const, reason: "The citizen says it was never repaired.", note: "It goes back to the department.", ai_generated: true } };
const ticket = (over: Partial<Detail>) => ({ ticket_id: "NVR-000001", status: "UNDER_REVIEW", identity_protected: false, department: { id: "D001", name: "Public Works Department" }, feedback: [notFixed], ...over }) as unknown as Detail;
const render = (over: Partial<Detail> = {}) => renderToStaticMarkup(<FeedbackCard ticket={ticket(over)} auth="x" onDone={async () => {}} />);

test("a not-fixed answer shows the rating, the words, the AI suggestion and both decisions", () => {
  const html = render();
  expect(stars(2)).toBe("★★☆☆☆");
  for (const text of ["1 of 5", "The pothole is still there.", "AI suggestion", "Work again", "Work not done", "Advice only: you decide.", 'data-testid="feedback-work-again"', 'data-testid="feedback-close"'])
    expect(html).toContain(text);
});

test("the decision is offered only while the complaint is back with an officer", () => {
  expect(waiting(ticket({}))).not.toBeNull();
  expect(waiting(ticket({ status: "ASSIGNED" }))).toBeNull();
  expect(waiting(ticket({ feedback: [{ ...notFixed, fixed: true, rating: 5, review: null }] }))).toBeNull();
  const sent = render({ status: "ASSIGNED" });
  expect(sent).toContain("says it is not fixed");
  expect(sent).not.toContain("feedback-work-again");
});

test("a protected complaint has no suggestion, and the officer still decides", () => {
  const html = render({ identity_protected: true, feedback: [{ ...notFixed, review: null }] });
  expect(html).toContain("not read by the AI");
  expect(html).toContain('data-testid="feedback-close"');
});

test("nothing is shown without feedback", () => {
  expect(render({ feedback: [] })).toBe("");
});

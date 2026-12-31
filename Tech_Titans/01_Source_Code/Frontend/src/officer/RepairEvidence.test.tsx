import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Detail, RepairPhoto } from "./api";
import RepairEvidence, { repairPhotos } from "./RepairEvidence";

const photo = (over: Partial<RepairPhoto>): RepairPhoto => ({ id: 7, kind: "officer_after", mime: "image/jpeg", bytes: 1000, ts: "2026-12-30T10:00:00Z", ...over });
const report = (over: Partial<NonNullable<RepairPhoto["evidence"]>>): NonNullable<RepairPhoto["evidence"]> => ({
  result: "plausible", matched: [], suspicious: [], uncertain: [], checked_at: "2026-12-30T10:00:00Z", advice_only: true, note: "It cannot prove that the repair was done.", ...over,
});
const show = (photos: RepairPhoto[]) =>
  renderToStaticMarkup(<RepairEvidence ticket={{ ticket_id: "NVR-000001", photos } as unknown as Detail} auth="t" onDone={async () => {}} />);

describe("evidence check on a photo of finished work", () => {
  it("is only about the office's photos that were checked", () => {
    const photos = [photo({ id: 1, kind: "citizen_before" }), photo({ id: 2 }), photo({ id: 3, evidence: report({}) })];
    expect(repairPhotos({ photos }).map((p) => p.id)).toEqual([3]);
    expect(show([photo({ id: 1, kind: "citizen_before" })])).toBe("");
  });

  it("shows what matched, what looks suspicious and what remains uncertain as three lists", () => {
    const html = show([photo({ review: "pending", evidence: report({ result: "needs_review", matched: ["Not used elsewhere."], suspicious: ["A cut-out part of the citizen's photo."], uncertain: ["No time in the photo."] }) })]);
    for (const text of ["What matched", "What looks suspicious", "What remains uncertain", "Needs a human review", "cut-out part", "No time in the photo."]) expect(html).toContain(text);
    expect(html).toContain('data-testid="evidence-reject"');
    expect(html).toContain("cannot be marked resolved yet");
    expect(html).toContain("cannot prove");
  });

  it("offers no decision on a photo that is merely uncertain, and says it is not an accusation", () => {
    const html = show([photo({ evidence: report({ result: "more_evidence", uncertain: ["The photo carries no position."] }) })]);
    expect(html).toContain("Uncertain is not an accusation");
    expect(html).not.toContain("evidence-reject");
    expect(html).not.toContain("What looks suspicious");
  });

  it("keeps the reviewer's decision and reason on the photo", () => {
    const html = show([photo({ review: "rejected", review_note: "Same picture as the citizen sent.", evidence: report({ result: "needs_review", suspicious: ["Same picture."] }) })]);
    expect(html).toContain("A reviewer rejected this photo");
    expect(html).toContain("Reason: Same picture as the citizen sent.");
    expect(html).not.toContain("evidence-accept");
  });
});

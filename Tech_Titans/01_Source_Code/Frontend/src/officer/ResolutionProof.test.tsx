import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Detail } from "./api";
import ResolutionProof, { proofLine } from "./ResolutionProof";

type Proof = NonNullable<Detail["resolution_proof"]>;
const proof = (over: Partial<Proof>): Proof => ({ photo_required: true, mode: null, why: "The policy names no proof for this category, so a photo is asked for.", missing: null, photos: [], ...over });
const show = (p: Proof) => renderToStaticMarkup(<ResolutionProof ticket={{ ticket_id: "NVR-000001", resolution_proof: p } as unknown as Detail} auth="t" onDone={async () => {}} />);

describe("proof with a resolution", () => {
  it("says what is missing and offers to add the photo in the form", () => {
    const html = show(proof({ missing: "A photo of the finished work is needed before the complaint can be marked resolved." }));
    expect(html).toContain('data-missing="yes"');
    expect(html).toContain("A photo of the finished work is needed");
    expect(html).toContain("Add a GPS photo of the finished work");
    expect(html).toContain("proof-add-capture"); // both ways are GPS photos (docs/DECISIONS.md #198)
  });

  it("counts the photos on record once the rule is met", () => {
    expect(proofLine(proof({ photos: [{ id: 1, mime: "image/jpeg", bytes: 10, added_at: "2026-12-30T10:00:00Z" }] }))).toMatch(/^1 photo of the finished work on record/);
    expect(show(proof({ photos: [{ id: 1, mime: "image/jpeg", bytes: 10, added_at: "2026-12-30T10:00:00Z" }] }))).toContain('data-missing="no"');
  });

  it("asks for no photo when the policy or the protection of the complaint says a note is enough", () => {
    const html = show(proof({ photo_required: false, mode: "officer_note", why: "The active policy asks for the officer's note only." }));
    expect(html).toContain("No photo needed. The active policy asks for the officer&#x27;s note only.");
    expect(html).not.toContain("proof-add");
  });
});

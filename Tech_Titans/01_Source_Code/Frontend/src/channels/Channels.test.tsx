import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { guestFromLink } from "../citizen/CitizenApp";
import DraftCard from "../citizen/DraftCard";
import LocationButton, { exact } from "../citizen/LocationButton";
import Photos from "../citizen/Photos";
import { trackLink } from "../citizen/TrackQr";
import type { MessageReply } from "../shared/api";
import { strings } from "../shared/i18n";
import Listen, { voiceFor } from "../shared/speech";
import BeforeAfter from "../ui/Photos";
import { IDLE_SECONDS } from "./Kiosk";

const KEY = "0b0e6c1a-7a0f-4c59-9a55-0d2f4a1c9e11";
const reply: MessageReply = {
  transcript: "pothole", needs_transcript_check: false, needs_clarification: false, clarifying_question: null,
  similar_open_count: 0, llm_unavailable: false,
  draft: { language: "en", description_original: "pothole", category_guess: "Roads", taluka: "Nanded", locality: null, urgency: "high", confirmation_summary: "ok" },
};
const t = strings.mr;

afterEach(() => vi.unstubAllGlobals());

describe("position", () => {
  it("is kept exact, to six decimals (docs/DECISIONS.md #198)", () => {
    expect(exact(19.1527891234)).toBe(19.152789);
    expect(exact(77.3210456789)).toBe(77.321046);
  });

  it("is offered on the draft only where the browser can tell", () => {
    const card = () => renderToStaticMarkup(<DraftCard reply={reply} talukas={["Nanded"]} busy={false} t={t} onConfirm={() => {}} onDescriptionChange={() => {}} />);
    vi.stubGlobal("navigator", {});
    expect(card()).not.toContain("use-location");
    vi.stubGlobal("navigator", { geolocation: { getCurrentPosition: () => {} } });
    expect(card()).toContain(t.useLocation);
  });

  it("says what was added and lets the citizen take it back", () => {
    vi.stubGlobal("navigator", { geolocation: { getCurrentPosition: () => {} } });
    const html = renderToStaticMarkup(<LocationButton value={{ lat: 19.153, lon: 77.321 }} onChange={() => {}} t={t} />);
    expect(html).toContain(t.locationAdded);
    expect(html).toContain("location-remove");
    expect(html).toContain("19.153000, 77.321000"); // their own position, shown back to them (docs/DECISIONS.md #198)
  });
});

describe("listen", () => {
  it("picks a voice for the language, an Indian one first, or none", () => {
    const voices = [{ lang: "en-US" }, { lang: "hi_IN" }, { lang: "en-IN" }];
    expect(voiceFor("en", voices)).toBe(2);
    expect(voiceFor("hi", voices)).toBe(1);
    expect(voiceFor("mr", voices)).toBe(-1);
    expect(voiceFor("en", [{ lang: "en-GB" }])).toBe(0);
  });

  it("shows nothing where the browser cannot speak", () => {
    expect(renderToStaticMarkup(<Listen text="नमस्कार" language="mr" t={t} />)).toBe("");
  });
});

describe("kiosk", () => {
  it("clears after one minute", () => expect(IDLE_SECONDS).toBe(60));

  it("puts the handover key in the kiosk receipt link only", () => {
    expect(trackLink("NVR-000012", "http://x")).toBe("http://x/citizen?track=NVR-000012");
    expect(trackLink("NVR-000012", "http://x", KEY)).toBe(`http://x/citizen?track=NVR-000012&key=${KEY}`);
  });

  it("reads a handover link and ignores anything else", () => {
    expect(guestFromLink(`?track=nvr-000012&key=${KEY}`, false)).toEqual({ ticketId: "NVR-000012", citizenId: KEY });
    expect(guestFromLink("?track=NVR-000012", false)).toBeNull();
    expect(guestFromLink("?track=NVR-000012&key=<script>", false)).toBeNull();
    expect(guestFromLink(`?key=${KEY}`, false)).toBeNull();
  });
});

describe("photos", () => {
  const photo = (id: number, kind: "citizen_before" | "officer_after") => ({ id, kind, mime: "image/jpeg", bytes: 10, ts: "" });
  const labels = { before: t.photoBefore, after: t.photoAfter, none: t.photoNone };

  it("shows the citizen's and the office's photos side by side", () => {
    const html = renderToStaticMarkup(<BeforeAfter photos={[photo(1, "citizen_before")]} load={() => new Promise(() => {})} labels={labels} />);
    const [before, after] = html.split('data-testid="photos-officer_after"');
    expect(before).toContain(t.photoBefore);
    expect(before).not.toContain(t.photoNone);
    expect(after).toContain(t.photoAfter);
    expect(after).toContain(t.photoNone);
    expect(html).not.toContain("/attachments/"); // never a plain link: a photo is fetched with the viewer's own id
  });

  it("offers adding a photo only while the complaint is open", () => {
    const view = (canAdd: boolean, photos = [photo(1, "citizen_before")]) =>
      renderToStaticMarkup(<Photos citizenId={KEY} ticketId="NVR-000012" photos={photos} canAdd={canAdd} t={t} onChange={() => {}} />);
    expect(view(true)).toContain("photo-add");
    expect(view(true)).toContain(t.photoNote);
    expect(view(false)).not.toContain("photo-add");
    expect(view(false, [])).toBe("");
  });
});

describe("strings", () => {
  it("has every text in all three languages", () => {
    const keys = Object.keys(strings.en).sort();
    expect(Object.keys(strings.hi).sort()).toEqual(keys);
    expect(Object.keys(strings.mr).sort()).toEqual(keys);
    for (const key of ["waNote", "kioskReceipt", "photoNote", "locationRefused", "kioskPrivacy"] as const) {
      expect(strings.hi[key]).not.toBe(strings.en[key]);
      expect(strings.mr[key]).not.toBe(strings.en[key]);
    }
  });
});

describe("AI opinion on the photos", () => {
  it("tells the citizen in one cautious line and leaves the decision to them", async () => {
    const { PhotoOpinion } = await import("../citizen/Photos");
    for (const language of ["en", "hi", "mr"] as const) {
      const t = strings[language];
      const out = renderToStaticMarkup(<PhotoOpinion opinion={{ verdict: "looks_fixed", advice_only: true }} t={t} />);
      expect(out).toContain('data-verdict="looks_fixed"');
      expect(out).toContain(t.photoAiFixed);
      expect(out).toContain(t.photoAiAdvice);
    }
  });
  it("shows the officer the verdict, the confidence, a warning about the place, and that it is advice", async () => {
    const { Opinion } = await import("../officer/OfficerPhotos");
    const base = { verdict: "cannot_tell", same_place: "no", confidence: 0.82, note: "The second photo shows a different road.", checked_at: "2026-12-22T10:00:00Z", advice_only: true } as const;
    const out = renderToStaticMarkup(<Opinion ticket={{ photo_check: base, photo_check_possible: true }} busy={false} onCheck={() => {}} />);
    expect(out).toContain("Cannot tell");
    expect(out).toContain("confidence 82%");
    expect(out).toContain("may not show the same place");
    expect(out).toContain("Advice only. It does not change the status");
    expect(out).toContain("Check again");
  });
  it("offers a first check when there is none, and shows nothing when the photos may not be sent", async () => {
    const { Opinion } = await import("../officer/OfficerPhotos");
    expect(renderToStaticMarkup(<Opinion ticket={{ photo_check: null, photo_check_possible: true }} busy={false} onCheck={() => {}} />)).toContain("Check now");
    expect(renderToStaticMarkup(<Opinion ticket={{ photo_check: null, photo_check_possible: false }} busy={false} onCheck={() => {}} />)).toBe("");
  });
});

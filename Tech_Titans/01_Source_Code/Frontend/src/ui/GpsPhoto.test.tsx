import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import DraftCard from "../citizen/DraftCard";
import { AddPhoto, gpsWords, photoProblem } from "../citizen/Photos";
import PhotoPlace, { distanceWords, mapUrl } from "../officer/PhotoPlace";
import { ApiError, photoForm, type MessageReply, type Photo } from "../shared/api";
import { strings } from "../shared/i18n";
import LocationButton, { SharedLocation } from "../citizen/LocationButton";
import GpsPhotoButtons, { refusal, refusalCode } from "./GpsPhoto";
import HiddenMap from "./Map";

const file = new File(["x"], "road.jpg", { type: "image/jpeg" });
const reply: MessageReply = {
  transcript: "pothole", needs_transcript_check: false, needs_clarification: false, clarifying_question: null,
  similar_open_count: 0, llm_unavailable: false,
  draft: { language: "en", description_original: "pothole", category_guess: "Roads", taluka: "Nanded", locality: null, urgency: "high", confirmation_summary: "ok" },
};

describe("a GPS photo on its way to the server (docs/DECISIONS.md #198)", () => {
  it("carries the position read with a live capture", () => {
    const form = photoForm({ file, live: true, lat: 19.152789, lon: 77.321046, accuracy_m: 12 });
    expect(form.get("live")).toBe("true");
    expect(form.get("lat")).toBe("19.152789");
    expect(form.get("lon")).toBe("77.321046");
    expect(form.get("accuracy_m")).toBe("12");
  });

  it("sends a chosen file alone: its position must be inside it", () => {
    const form = photoForm({ file, live: false, lat: 1, lon: 2 });
    expect([...form.keys()]).toEqual(["file"]);
    expect([...photoForm(file).keys()]).toEqual(["file"]);
  });
});

describe("the two ways to add a photo", () => {
  it("are both offered wherever a photo is added", () => {
    const html = renderToStaticMarkup(<GpsPhotoButtons id="x" fileId="x-file" onPick={() => {}} />);
    expect(html).toContain('data-testid="x-capture"');
    expect(html).toContain("Capture photo");
    expect(html).toContain("Upload GPS photo");
    expect(html).not.toContain("gps-camera"); // the camera opens only when asked
  });

  it("are on the page where the citizen checks the complaint, in their language", () => {
    for (const t of [strings.en, strings.hi, strings.mr]) {
      const html = renderToStaticMarkup(<DraftCard reply={reply} talukas={["Nanded"]} busy={false} t={t} onConfirm={() => {}} onDescriptionChange={() => {}} />);
      expect(html).toContain(t.draftPhotoTitle);
      expect(html).toContain(t.photoCapture);
      expect(html).toContain(t.photoUploadGps);
      expect(html).toContain(t.draftLocationTitle);
    }
    expect(gpsWords(strings.mr).take).toBe(strings.mr.cameraTake);
  });

  it("replace the plain upload after filing too", () => {
    const html = renderToStaticMarkup(<AddPhoto citizenId="c" ticketId="NVR-000001" t={strings.en} onAdded={() => {}} />);
    expect(html).toContain("photo-add-capture");
    expect(html).toContain("Only GPS photos are accepted");
  });
});

describe("the location on a map", () => {
  it("is offered to the citizen once a location is there, and stays hidden until asked", () => {
    const t = strings.mr;
    const html = renderToStaticMarkup(<LocationButton value={{ lat: 19.152789, lon: 77.321046, accuracy_m: 9 }} onChange={() => {}} t={t} />);
    expect(html).toContain(t.mapShow);
    expect(html).toContain('data-open="no"');
    expect(html).not.toContain("<iframe");
    expect(html).not.toContain("openstreetmap");
  });

  it("is on the tracker of a filed complaint, with the coordinates", () => {
    const html = renderToStaticMarkup(<SharedLocation value={{ lat: 19.152789, lon: 77.321046, accuracy_m: 9 }} t={strings.en} />);
    expect(html).toContain("19.152789, 77.321046");
    expect(html).toContain(strings.en.mapShow);
    expect(html).not.toContain("<iframe");
  });

  it("is hidden for the officer too", () => {
    const html = renderToStaticMarkup(<HiddenMap id="m" lat={19.1} lon={77.3} show="Show" hide="Hide" title="x" />);
    expect(html).toContain('data-testid="m-show"');
    expect(html).not.toContain("<iframe");
  });
});

describe("a refused photo", () => {
  it("is explained by its reason", () => {
    expect(refusalCode("no_location: the photo has no location")).toBe("no_location");
    expect(refusal("too_old: the photo was taken too long ago")).toContain("Take a new one");
    expect(refusal("the file is not a readable photo")).toBe("the file is not a readable photo");
    const t = strings.hi;
    expect(photoProblem(new ApiError(422, "no_location: the photo has no location"), t)).toBe(t.photoNoLocation);
    expect(photoProblem(new ApiError(422, "too_old: x"), t)).toBe(t.photoTooOld);
    expect(photoProblem(new ApiError(409, "full"), t)).toBe(t.photoFull);
    expect(photoProblem(new Error("offline"), t)).toBe(t.errorNetwork);
  });
});

describe("where a photo was taken, for the officer", () => {
  const photo = (source: Photo["position_source"]): Photo => ({ id: 7, kind: "citizen_before", mime: "image/jpeg", bytes: 1, ts: "2026-12-30T10:00:00Z", position_source: source });

  it("shows how the position was obtained and keeps the map hidden until asked", () => {
    const live = renderToStaticMarkup(<PhotoPlace photo={photo("live")} ticketId="NVR-000001" auth="t" />);
    expect(live).toContain("Live location");
    expect(live).toContain("Show on map");
    expect(live).not.toContain("<iframe");
    expect(live).not.toContain("openstreetmap");
    expect(renderToStaticMarkup(<PhotoPlace photo={photo("file")} ticketId="NVR-000001" auth="t" />)).toContain("From photo file");
    expect(renderToStaticMarkup(<PhotoPlace photo={photo(null)} ticketId="NVR-000001" auth="t" />)).toContain("No GPS position");
  });

  it("puts the pin on the photo's position", () => {
    expect(mapUrl(19.152789, 77.321046)).toContain("marker=19.152789%2C77.321046");
    expect(distanceWords(84)).toBe("84 m");
    expect(distanceWords(2340)).toBe("2.3 km");
  });
});

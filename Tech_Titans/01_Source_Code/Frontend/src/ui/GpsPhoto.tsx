import { Camera, MapPin, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { GpsPhoto } from "../shared/api";
import { Button, Notice } from "./kit";

/** A photo is accepted only with a position (docs/DECISIONS.md #198): taken here with the position read at that
 * moment, or a file in which the camera wrote its own position and time. The server decides; this only collects. */
export type GpsWords = {
  capture: string; upload: string; title: string; finding: string; found: string; weak: string;
  noLocation: string; noCamera: string; take: string; cancel: string;
};

export const GPS_WORDS: GpsWords = {
  capture: "Capture photo",
  upload: "Upload GPS photo",
  title: "Take a GPS photo",
  finding: "Finding the exact location…",
  found: "Location found, accurate to about {m} m.",
  weak: "The location is not exact yet (about {m} m). Move outdoors or wait a moment.",
  noLocation: "A GPS photo needs the location. Allow location for this site and try again.",
  noCamera: "The camera could not be opened. Allow the camera for this site, or upload a GPS photo.",
  take: "Take photo",
  cancel: "Cancel",
};

/** Why the server refused a photo, in plain words. The code is the start of the server's message. */
export const REFUSALS: Record<string, string> = {
  no_location: "This photo has no location in it. Turn on location in the camera, or use Capture photo.",
  no_time: "This photo does not say when it was taken. Use a photo straight from the camera, or Capture photo.",
  too_old: "This photo was taken too long ago. Take a new one.",
  bad_time: "The time in this photo is in the future. Check the camera's clock, or use Capture photo.",
  before_complaint: "This photo was taken before the complaint was filed, so it cannot show the finished work.",
};
export const refusalCode = (message: string) => Object.keys(REFUSALS).find((code) => message.startsWith(`${code}:`)) ?? null;
export const refusal = (message: string) => { const code = refusalCode(message); return code ? REFUSALS[code] : message; };

export const GOOD_ENOUGH_M = 100;
const WAIT_MS = 12000; // after this the best reading so far is used, and its accuracy is shown with the photo

type Fix = { lat: number; lon: number; accuracy_m: number };

/** The camera inside the page. The position is read while the camera is open; without one there is no photo. */
export function CameraCapture({ words, onTake, onClose }: { words: GpsWords; onTake: (photo: GpsPhoto) => void; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [fix, setFix] = useState<Fix | null>(null);
  const [waited, setWaited] = useState(false);
  const [problem, setProblem] = useState<"camera" | "location" | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let stream: MediaStream | null = null;
    let closed = false;
    if (!navigator.mediaDevices?.getUserMedia) setProblem("camera");
    else
      navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 } }, audio: false }).then(
        (s) => {
          if (closed) { s.getTracks().forEach((track) => track.stop()); return; }
          stream = s;
          if (video.current) { video.current.srcObject = s; void video.current.play().catch(() => undefined); }
        },
        () => { if (!closed) setProblem("camera"); },
      );
    let watch: number | null = null;
    if (!navigator.geolocation) setProblem((p) => p ?? "location");
    else
      watch = navigator.geolocation.watchPosition(
        (p) => setFix((best) => {
          const next = { lat: p.coords.latitude, lon: p.coords.longitude, accuracy_m: p.coords.accuracy };
          return !best || next.accuracy_m <= best.accuracy_m ? next : best;
        }),
        () => setProblem((p) => p ?? "location"),
        { enableHighAccuracy: true, maximumAge: 0, timeout: 20000 },
      );
    const timer = window.setTimeout(() => setWaited(true), WAIT_MS);
    return () => {
      closed = true;
      stream?.getTracks().forEach((track) => track.stop());
      if (watch !== null) navigator.geolocation.clearWatch(watch);
      window.clearTimeout(timer);
    };
  }, []);

  const exact = !!fix && fix.accuracy_m <= GOOD_ENOUGH_M;
  const usable = !!fix && (exact || waited);

  function take() {
    const v = video.current;
    if (!v || !fix || !v.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")?.drawImage(v, 0, 0);
    canvas.toBlob((blob) => {
      if (blob) onTake({ file: new File([blob], "capture.jpg", { type: "image/jpeg" }), live: true, ...fix });
    }, "image/jpeg", 0.9);
  }

  const metres = (text: string) => text.replace("{m}", String(Math.max(1, Math.round(fix?.accuracy_m ?? 0))));
  return (
    <div role="dialog" aria-modal="true" aria-label={words.title} data-testid="gps-camera" className="fixed inset-0 z-50 grid place-items-center bg-black/80 p-3">
      <div className="w-full max-w-lg space-y-3 rounded-2xl bg-surface p-4 shadow-card">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-ink">{words.title}</h2>
          <button type="button" aria-label={words.cancel} className="rounded-md p-1 text-muted hover:bg-raised" onClick={onClose}><X className="size-5" aria-hidden /></button>
        </div>
        {problem === "camera" ? <Notice data-testid="gps-camera-problem">{words.noCamera}</Notice> : (
          <video ref={video} playsInline muted onLoadedMetadata={() => setReady(true)} className="aspect-[4/3] w-full rounded-lg bg-black object-cover" />
        )}
        {problem === "location" && !fix ? <Notice data-testid="gps-location-problem">{words.noLocation}</Notice> : (
          <p data-testid="gps-fix" data-state={exact ? "exact" : fix ? "weak" : "finding"} role="status"
            className={`flex items-start gap-2 rounded-lg px-3 py-2 text-sm ${exact ? "bg-ok-soft text-ok-text" : "bg-raised text-muted"}`}>
            <MapPin className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              {!fix ? words.finding : metres(exact ? words.found : words.weak)}
              {fix && <span className="block font-mono text-xs">{fix.lat.toFixed(6)}, {fix.lon.toFixed(6)}</span>}
            </span>
          </p>
        )}
        <div className="flex gap-3">
          <Button data-testid="gps-take" variant="accent" className="flex-1" disabled={!usable || !ready || problem === "camera"} onClick={take}>
            <Camera className="size-4" aria-hidden />{words.take}
          </Button>
          <Button variant="ghost" onClick={onClose}>{words.cancel}</Button>
        </div>
      </div>
    </div>
  );
}

type Props = {
  words?: GpsWords; onPick: (photo: GpsPhoto) => void; busy?: boolean; disabled?: boolean; size?: "sm" | "md";
  /** Test ids: `id` on the upload button, `id-capture` on the camera button, `fileId` on the hidden file input. */
  id: string; fileId: string; className?: string;
};

/** The two ways to add a photo, both GPS photos: take it here, or choose a file that carries its own position. */
export default function GpsPhotoButtons({ words = GPS_WORDS, onPick, busy, disabled, size = "md", id, fileId, className = "" }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [camera, setCamera] = useState(false);
  return (
    <div className={`grid grid-cols-2 gap-2 ${className}`}>
      <Button data-testid={`${id}-capture`} size={size} variant="primary" disabled={disabled || busy} onClick={() => setCamera(true)}>
        <Camera className="size-4" aria-hidden />{words.capture}
      </Button>
      <Button data-testid={id} size={size} busy={busy} disabled={disabled || busy} onClick={() => input.current?.click()}>
        {!busy && <Upload className="size-4" aria-hidden />}{words.upload}
      </Button>
      <input ref={input} data-testid={fileId} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" tabIndex={-1} aria-hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = ""; // the same file can be chosen again
          if (file) onPick({ file, live: false });
        }} />
      {camera && <CameraCapture words={words} onClose={() => setCamera(false)} onTake={(photo) => { setCamera(false); onPick(photo); }} />}
    </div>
  );
}

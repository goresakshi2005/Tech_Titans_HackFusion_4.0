import { MapPin, X } from "lucide-react";
import { useState } from "react";
import type { Location } from "../shared/api";
import type { Strings } from "../shared/i18n";
import { Button } from "../ui/kit";
import HiddenMap from "../ui/Map";

/** Six decimals is the exact spot. The citizen chooses to share it, and only officers see it (docs/DECISIONS.md #198). */
export const exact = (value: number) => Math.round(value * 1e6) / 1e6;

export const canLocate = () => typeof navigator !== "undefined" && !!navigator.geolocation;

/** A location already on a complaint: the coordinates, and a map that opens when asked. Nothing can be changed here. */
export function SharedLocation({ value, t }: { value: { lat: number; lon: number; accuracy_m?: number | null }; t: Strings }) {
  return (
    <div className="space-y-2" data-testid="shared-location">
      <p className="text-sm font-medium text-ink">{t.draftLocationTitle}</p>
      <p className="flex items-start gap-2 rounded-lg bg-raised px-3 py-2 text-sm text-ink">
        <MapPin className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
        <span className="font-mono text-xs">
          {value.lat.toFixed(6)}, {value.lon.toFixed(6)}
          {value.accuracy_m != null && <span className="font-sans text-muted"> · {t.locationWithin.replace("{m}", String(Math.max(1, Math.round(value.accuracy_m))))}</span>}
        </span>
      </p>
      <HiddenMap id="shared-location-map" lat={value.lat} lon={value.lon} show={t.mapShow} hide={t.mapHide} title={t.mapTitle} />
    </div>
  );
}

type Props = { value: Location | null; onChange: (value: Location | null) => void; t: Strings; disabled?: boolean; fromPhoto?: boolean };

/** Optional. Saying no, or a browser that cannot tell, changes nothing about the complaint. */
export default function LocationButton({ value, onChange, t, disabled, fromPhoto }: Props) {
  const [state, setState] = useState<"idle" | "finding" | "refused">("idle");

  function find() {
    setState("finding");
    navigator.geolocation.getCurrentPosition(
      (p) => {
        onChange({ lat: exact(p.coords.latitude), lon: exact(p.coords.longitude), accuracy_m: Math.round(p.coords.accuracy) });
        setState("idle");
      },
      () => setState("refused"),
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 },
    );
  }

  if (value)
    return (
      <div className="space-y-2">
      <div data-testid="location-added" className="flex items-start justify-between gap-2 rounded-lg bg-ok-soft px-3 py-2 text-sm text-ok-text">
        <span className="flex items-start gap-2">
          <MapPin className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>
            {t.locationAdded}{fromPhoto && <> {t.locationFromPhoto}</>}
            <span className="block font-mono text-xs">
              {value.lat.toFixed(6)}, {value.lon.toFixed(6)}
              {value.accuracy_m !== undefined && <span className="font-sans"> · {t.locationWithin.replace("{m}", String(Math.max(1, Math.round(value.accuracy_m))))}</span>}
            </span>
          </span>
        </span>
        <button type="button" data-testid="location-remove" className="inline-flex shrink-0 items-center gap-1 underline underline-offset-2" onClick={() => onChange(null)}><X className="size-3.5" aria-hidden />{t.locationRemove}</button>
      </div>
      {/* The citizen's own position, on a map only when they ask for it. */}
      <HiddenMap id="location-map" lat={value.lat} lon={value.lon} show={t.mapShow} hide={t.mapHide} title={t.mapTitle} disabled={disabled}>
        <p className="text-xs text-muted">{t.mapNote}</p>
      </HiddenMap>
      </div>
    );
  if (!canLocate()) return null;
  return (
    <div className="space-y-1">
      <Button data-testid="use-location" block busy={state === "finding"} disabled={disabled || state === "finding"} onClick={find}>
        <MapPin className="size-4" aria-hidden />
        {state === "finding" ? t.locationFinding : t.useLocation}
      </Button>
      {state === "refused" && <p data-testid="location-refused" role="status" className="text-xs text-muted">{t.locationRefused}</p>}
    </div>
  );
}

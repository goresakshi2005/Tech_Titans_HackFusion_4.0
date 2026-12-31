import { Map as MapIcon, MapPin, Radio, X } from "lucide-react";
import { MapFrame, mapUrl } from "../ui/Map";
import { useState } from "react";
import type { Photo } from "../shared/api";
import { Badge, Button } from "../ui/kit";
import { review, type PhotoMap } from "./api";

export { mapUrl };

export const distanceWords = (m: number) => (m < 1000 ? `${m} m` : `${(m / 1000).toFixed(1)} km`);

/** Under a GPS photo: how its position was obtained, and a map that stays hidden until the officer asks for it
 * (docs/DECISIONS.md #198). Opening it is written to the audit log. */
export default function PhotoPlace({ photo, ticketId, auth, maxDistance = 500 }: { photo: Photo; ticketId: string; auth: string; maxDistance?: number }) {
  const [map, setMap] = useState<PhotoMap | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!photo.position_source) return <p className="text-xs text-faint" data-testid="photo-no-gps">No GPS position with this photo.</p>;

  async function open() {
    setBusy(true);
    setError(null);
    try {
      setMap(await review.photoMap(auth, ticketId, photo.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "The map could not be opened.");
    } finally {
      setBusy(false);
    }
  }

  const far = map?.distance_m != null && map.distance_m > maxDistance;
  return (
    <div className="space-y-1.5" data-testid="photo-place" data-source={photo.position_source}>
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <Badge tone={photo.position_source === "live" ? "ok" : "neutral"}>
          {photo.position_source === "live" ? <Radio className="size-3.5" aria-hidden /> : <MapPin className="size-3.5" aria-hidden />}
          {photo.position_source === "live" ? "Live location" : "From photo file"}
        </Badge>
        {map
          ? <Button size="sm" variant="ghost" data-testid="photo-map-hide" onClick={() => setMap(null)}><X className="size-4" aria-hidden />Hide map</Button>
          : <Button size="sm" data-testid="photo-map-show" busy={busy} disabled={busy} onClick={() => void open()}>{!busy && <MapIcon className="size-4" aria-hidden />}Show on map</Button>}
      </div>
      {map && (
        <div className="space-y-1.5" data-testid="photo-map">
          <MapFrame lat={map.photo.lat} lon={map.photo.lon} title="Where the photo was taken" />
          <p className="font-mono text-xs text-ink">
            {map.photo.lat.toFixed(6)}, {map.photo.lon.toFixed(6)}
            {map.photo.accuracy_m != null && <span className="font-sans text-muted"> · within about {Math.round(map.photo.accuracy_m)} m</span>}
          </p>
          {map.place && <p className="text-xs text-muted">Reported place: {map.place}</p>}
          {map.distance_m != null
            ? <p data-testid="photo-distance" className={`rounded-md px-2.5 py-1.5 text-xs ${far ? "bg-warn-soft text-warn-text" : "bg-ok-soft text-ok-text"}`}>{distanceWords(map.distance_m)} from the position the citizen shared{far ? ". That is further than expected." : "."}</p>
            : <p className="text-xs text-muted">The citizen shared no position to compare with.</p>}
        </div>
      )}
      {error && <p className="text-xs text-danger-text">{error}</p>}
    </div>
  );
}

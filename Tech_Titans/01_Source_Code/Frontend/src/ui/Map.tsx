import { Map as MapIcon, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button } from "./kit";

/** The box the embedded map shows: about 300 m around the point. */
export function mapUrl(lat: number, lon: number): string {
  const d = 0.003;
  const box = [lon - d, lat - d, lon + d, lat + d].map((v) => v.toFixed(6)).join("%2C");
  return `https://www.openstreetmap.org/export/embed.html?bbox=${box}&layer=mapnik&marker=${lat.toFixed(6)}%2C${lon.toFixed(6)}`;
}

/** The map itself, with a pin on the point. It is loaded from openstreetmap.org, so it is drawn only when asked for. */
export function MapFrame({ lat, lon, title, className = "h-56" }: { lat: number; lon: number; title: string; className?: string }) {
  return <iframe title={title} src={mapUrl(lat, lon)} loading="lazy" referrerPolicy="no-referrer" className={`w-full rounded-lg border border-line ${className}`} />;
}

type Props = {
  lat: number; lon: number; show: string; hide: string; title: string; id: string; disabled?: boolean;
  /** Called before the map opens, e.g. to write the opening to the audit log. A failure keeps the map closed. */
  onOpen?: () => Promise<unknown>;
  children?: ReactNode;
};

/** A map that stays hidden until its button is pressed (docs/DECISIONS.md #198). */
export default function HiddenMap({ lat, lon, show, hide, title, id, disabled, onOpen, children }: Props) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function reveal() {
    setFailed(false);
    if (onOpen) {
      setBusy(true);
      try {
        await onOpen();
      } catch {
        setFailed(true);
        return;
      } finally {
        setBusy(false);
      }
    }
    setOpen(true);
  }

  return (
    <div className="space-y-1.5" data-testid={id} data-open={open ? "yes" : "no"}>
      {open
        ? <Button size="sm" variant="ghost" data-testid={`${id}-hide`} onClick={() => setOpen(false)}><X className="size-4" aria-hidden />{hide}</Button>
        : <Button size="sm" data-testid={`${id}-show`} busy={busy} disabled={disabled || busy} onClick={() => void reveal()}>{!busy && <MapIcon className="size-4" aria-hidden />}{show}</Button>}
      {open && <><MapFrame lat={lat} lon={lon} title={title} />{children}</>}
      {failed && <p className="text-xs text-danger-text">The map could not be opened.</p>}
    </div>
  );
}

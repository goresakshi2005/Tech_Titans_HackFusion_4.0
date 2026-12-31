import { QRCodeSVG } from "qrcode.react";
import type { Strings } from "../shared/i18n";

/** The link holds the ticket number and nothing else: no name, no session, no secret (docs/DECISIONS.md #112). */
export const trackLink = (ticketId: string, origin = window.location.origin, key?: string) =>
  `${origin}/citizen?track=${encodeURIComponent(ticketId)}${key ? `&key=${encodeURIComponent(key)}` : ""}`;

type Props = { ticketId: string; t: Strings; size?: number; note?: string;
  /** Kiosk receipts only: the throwaway identity that owns this one ticket, so the citizen's own phone can follow it (docs/DECISIONS.md #136). */
  handover?: string };

export default function TrackQr({ ticketId, t, size = 104, note, handover }: Props) {
  return (
    <figure className="flex items-center gap-4 text-left" data-testid="track-qr">
      {/* Always dark on white, in the dark theme too: phone cameras read it best that way. */}
      <span className="shrink-0 rounded-lg bg-white p-2">
        <QRCodeSVG value={trackLink(ticketId, undefined, handover)} size={size} level="M" bgColor="#ffffff" fgColor="#0f172a" title={ticketId} />
      </span>
      <figcaption className="text-sm text-muted">{note ?? t.qrNote}</figcaption>
    </figure>
  );
}

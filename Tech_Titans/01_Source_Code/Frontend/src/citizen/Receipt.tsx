import { Printer } from "lucide-react";
import type { ComplaintDetail } from "../shared/api";
import type { Strings } from "../shared/i18n";
import { Stamp } from "../ui/File";
import { Button } from "../ui/kit";
import TrackQr from "./TrackQr";

type Props = {
  ticketId: string;
  /** Filled in once the complaint has been read back; the number is shown at once. */
  data?: ComplaintDetail | null;
  t: Strings;
  date: (ts: string) => string;
};

/** What a counter clerk would hand over: the file number, where it went, by when, and a code to come back to it. */
export default function Receipt({ ticketId, data, t, date }: Props) {
  const rows: [string, string][] = [];
  if (data) {
    rows.push([t.receiptDate, date(data.created_at)]);
    if (!data.identity_protected && data.department) {
      rows.push([t.department, data.department]);
      if (data.sla_days !== null) rows.push([t.expectedDays, `${data.sla_days} ${t.days}`]);
    }
  }
  return (
    <section className="relative border border-paper-line bg-paper" data-testid="receipt">
      <div className="space-y-4 p-5 sm:p-6">
        <span className="absolute right-4 top-4">
          <Stamp size="lg" tone="ok" tilt={-8} note={data ? date(data.created_at) : undefined}>{t.stamp_SUBMITTED}</Stamp>
        </span>
        <div className="pr-32 sm:pr-40">
          <h2 className="text-lg font-bold text-brand-text">{t.receiptTitle}</h2>
          <p className="text-sm text-muted">{t.createdNote}</p>
        </div>
        <div>
          <p className="text-sm text-muted">{t.createdNumber}</p>
          <p data-testid="ticket-id" className="font-mono text-4xl font-bold tracking-wider text-brand-text">{ticketId}</p>
        </div>
        {rows.length > 0 && (
          <dl className="grid animate-fade-in grid-cols-2 gap-x-5 gap-y-3 text-sm">
            {rows.map(([name, value]) => (
              <div key={name} className="min-w-0">
                <dt className="text-xs uppercase tracking-wide text-muted">{name}</dt>
                <dd className="break-words font-semibold">{value}</dd>
              </div>
            ))}
          </dl>
        )}
        <div className="border-t border-paper-line/60 pt-4"><TrackQr ticketId={ticketId} t={t} size={84} /></div>
      </div>
      <div className="flex justify-end border-t-2 border-dashed border-paper-line bg-paper-edge px-5 py-3 print:hidden sm:px-6">
        <Button data-testid="print-receipt" onClick={() => window.print()}><Printer className="size-4" aria-hidden />{t.printReceipt}</Button>
      </div>
    </section>
  );
}

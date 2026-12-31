import { ChevronLeft, CircleHelp, Mail, MessageCircle, Phone, Star } from "lucide-react";
import { useState, type ReactNode } from "react";
import { api, ApiError, ERASED, type ComplaintDetail, type GpsPhoto, type TicketStatus, type WhyCard } from "../shared/api";
import type { Language, Strings } from "../shared/i18n";
import { usePolling } from "../shared/usePolling";
import { Button, CARD, INPUT, Notice } from "../ui/kit";
import { FileMovement, Stamp, type StampTone } from "../ui/File";
import Listen from "../shared/speech";
import EmailUpdates from "./EmailUpdates";
import ErasePanel from "./ErasePanel";
import { SharedLocation } from "./LocationButton";
import GpsPhotoButtons from "../ui/GpsPhoto";
import Photos, { gpsWords } from "./Photos";
import Questions from "./Questions";
import { storage } from "./storage";
import TrackQr from "./TrackQr";

const LOCALE: Record<Language, string> = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };

const TONE: Record<TicketStatus, StampTone> = {
  SUBMITTED: "ok", UNDER_REVIEW: "brand", ASSIGNED: "brand", IN_PROGRESS: "brand",
  RESOLVED_PENDING_CONFIRMATION: "ok", CLOSED: "ok", REOPENED: "accent", REJECTED: "danger",
};

/** Where a complaint stands, as the stamp on its file. */
export function StatusStamp({ status, t, size, tilt }: { status: TicketStatus; t: Strings; size?: "sm" | "lg"; tilt?: number }) {
  return <Stamp tone={TONE[status]} size={size} tilt={tilt}>{t[`stamp_${status}`]}</Stamp>;
}

// The usual journey. A rejected or reopened ticket is off this path, so it shows its stamp alone.
const JOURNEY: TicketStatus[] = ["SUBMITTED", "ASSIGNED", "IN_PROGRESS", "RESOLVED_PENDING_CONFIRMATION", "CLOSED"];
const POSITION: Partial<Record<TicketStatus, number>> = { SUBMITTED: 0, UNDER_REVIEW: 1, ASSIGNED: 1, IN_PROGRESS: 2, RESOLVED_PENDING_CONFIRMATION: 3, CLOSED: 5 };

/** Where the file is now and the desks it passes. It says that a machine sorted it, and nothing about how:
 * the steps the AI took are for officers (docs/DECISIONS.md #174). */
export function Where({ data, t, when }: { data: ComplaintDetail; t: Strings; when: (ts: string) => string }) {
  const at = POSITION[data.status];
  if (at === undefined) return null;
  const withDepartment = (data.status === "ASSIGNED" || data.status === "IN_PROGRESS") && !data.identity_protected && data.department;
  const desks = JOURNEY.map((step, i) => {
    // With an officer and with the department share a desk; say which one it is.
    const shown: TicketStatus = i === 1 && data.status === "UNDER_REVIEW" ? "UNDER_REVIEW" : step;
    const reached = [...data.status_history].reverse().find((h) => h.status === step);
    return { name: t[`status_${shown}`], when: reached && when(reached.ts), stamp: <StatusStamp status={step} t={t} tilt={i % 2 ? 4 : -5} /> };
  });
  return (
    <div data-testid="where">
      <p className="bg-chrome px-4 py-3 text-white">
        <span className="block text-xs text-white/80">{t.fileAt}</span>
        <span className="block break-words text-lg font-bold">{withDepartment ? data.department : t[`status_${data.status}`]}</span>
      </p>
      <FileMovement desks={desks} current={at} here={t.fileHere} className="border-t-0" />
      <p className="mt-2 text-xs text-muted" data-testid="automated-note">{t.automatedNote}</p>
    </div>
  );
}

type Props = {
  language: Language; t: Strings; selected: string | null; onSelect: (id: string | null) => void;
  /** From a kiosk receipt: who may look at that one ticket on this phone. */
  guest?: { ticketId: string; citizenId: string } | null;
};

export default function Tracker({ language, t, selected, onSelect, guest }: Props) {
  const citizenId = (guest && guest.ticketId === selected ? guest.citizenId : null) ?? storage.citizenId();
  // A link opened on another phone: this browser never filed anything, so it may not see the ticket.
  if (!citizenId) return <p className="py-10 text-center text-muted">{selected ? t.trackOtherDevice : t.none}</p>;
  return selected ? (
    <Detail key={selected} {...{ citizenId, language, t }} id={selected} onBack={() => onSelect(null)} />
  ) : (
    <List {...{ citizenId, language, t, onSelect }} />
  );
}

const LoadError = ({ t }: { t: Strings }) => <Notice>{t.loadError}</Notice>;

function List({ citizenId, language, t, onSelect }: { citizenId: string; language: Language; t: Strings; onSelect: (id: string) => void }) {
  const [erasedAt, setErasedAt] = useState(0); // erasing removes the address, so the panel reads it again
  const { data, error, refresh } = usePolling("list", () => api.complaints(citizenId));
  return (
    <div className="space-y-3 py-5">
      {error !== null && <LoadError t={t} />}
      {data?.length === 0 && <p className="py-10 text-center text-muted">{t.none}</p>}
      <div className="grid gap-3 empty:hidden md:grid-cols-2">
      {data?.map((c) => (
        <button key={c.ticket_id} className={`${CARD} block w-full p-4 text-left transition-colors hover:border-brand`} onClick={() => onSelect(c.ticket_id)}>
          <span className="flex items-baseline justify-between gap-2">
            <span className="font-mono font-semibold text-brand-text">{c.ticket_id}</span>
            <span className="text-xs text-faint">{new Date(c.created_at).toLocaleDateString(LOCALE[language])}</span>
          </span>
          <span className="mt-1.5 line-clamp-2 break-words text-sm">{c.description === ERASED ? t.erasedText : c.description}</span>
          <span className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5">
            <StatusStamp status={c.status} t={t} />
            {POSITION[c.status] !== undefined && <span className="text-sm text-muted">{t[`status_${c.status}`]}</span>}
          </span>
        </button>
      ))}
      </div>
      {data && <EmailUpdates key={erasedAt} citizenId={citizenId} t={t} className="mt-6" />}
      {data && <ErasePanel citizenId={citizenId} t={t} onErased={() => { setErasedAt(Date.now()); void refresh(); }} />}
    </div>
  );
}

function Detail({ citizenId, id, language, t, onBack }: { citizenId: string; id: string; language: Language; t: Strings; onBack: () => void }) {
  const { data, error, refresh } = usePolling(id, () => api.complaint(citizenId, id));
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const [photoLost, setPhotoLost] = useState(false);

  async function answer(task: () => Promise<unknown>) {
    setSaving(true);
    setFailed(false);
    try {
      await task();
    } catch {
      setFailed(true);
    }
    await refresh();
    setSaving(false);
  }

  return (
    <div className="space-y-4 py-5">
      <Button variant="ghost" size="sm" className="-ml-2" onClick={onBack}><ChevronLeft className="size-4" aria-hidden />{t.back}</Button>
      {error instanceof ApiError && error.status === 404 ? <Notice tone="warn" data-testid="not-yours">{t.trackOtherDevice}</Notice> : (error !== null || failed) && <LoadError t={t} />}
      {photoLost && <Notice tone="warn" data-testid="dispute-photo-lost">{t.disputePhotoFailed}</Notice>}
      {data && (
        <DetailView {...{ data, language, t, saving }} onConfirm={(rating, reason) => void answer(() => api.confirmResolved(citizenId, id, rating, reason))}
          onDispute={(reason, file, rating) => void answer(async () => {
            await api.dispute(citizenId, id, reason, rating);
            // The dispute stands whatever happens to the photo: on a poor connection it can be added again later.
            if (file) await api.addDisputePhoto(citizenId, id, file).then(() => setPhotoLost(false), () => setPhotoLost(true));
          })}
          aside={
            <details className={`${CARD} p-4 text-sm`}>
              <summary className="font-medium">{t.alsoQr}</summary>
              <div className="mt-3"><TrackQr ticketId={data.ticket_id} t={t} size={88} /></div>
            </details>
          }>
          {!!data.questions?.length && <Questions citizenId={citizenId} ticketId={id} questions={data.questions} t={t} onSaved={() => void refresh()} />}
          {data.can_explain && <Why key={`${data.status}:${data.status_history.length}`} load={() => api.why(citizenId, id)} t={t} />}
          <section className={`${CARD} p-4 empty:hidden`}><Photos citizenId={citizenId} ticketId={id} photos={data.photos ?? []} canAdd={data.can_add_photo ?? false} opinion={data.photo_check} goesToAi={data.photos_go_to_ai} t={t} onChange={() => void refresh()} /></section>
        </DetailView>
      )}
    </div>
  );
}

type ViewProps = { data: ComplaintDetail; language: Language; t: Strings; saving: boolean; onConfirm: (rating: number, reason?: string) => void; onDispute: (reason: string, file?: GpsPhoto, rating?: number) => void;
  /** Shown under the main card, and at the end of the side column. */
  children?: ReactNode; aside?: ReactNode };

export function DetailView({ data, language, t, saving, onConfirm, onDispute, children, aside }: ViewProps) {
  const when = (ts: string) => new Date(ts).toLocaleString(LOCALE[language], { dateStyle: "medium", timeStyle: "short" });
  const card = `${CARD} p-4`;
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
     <div className="min-w-0 space-y-4">
      <section className={card}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-mono text-xl font-semibold text-brand-text">{data.ticket_id}</h2>
          <StatusStamp status={data.status} t={t} size="lg" tilt={-6} />
        </div>
        <div className="mt-4 empty:hidden"><Where data={data} t={t} when={when} /></div>
        <Listen className="mt-3" language={language} t={t} text={[t[`status_${data.status}`], data.notifications.at(-1)?.message ?? ""].join(". ")} />
        <p className="mt-4 whitespace-pre-wrap break-words text-sm">{data.description === ERASED ? t.erasedText : data.description}</p>
        {data.identity_protected ? (
          <p className="mt-3 text-sm text-muted">{t.protected}</p>
        ) : (
          data.department && (
            <p className="mt-3 text-sm text-muted">
              {t.department}: {data.department}
              {data.sla_days !== null && (<><br />{t.expectedDays}: {data.sla_days} {t.days}</>)}
            </p>
          )
        )}
        {data.location && <div className="mt-4"><SharedLocation value={data.location} t={t} /></div>}
        {data.out_of_scope_suspected && <Notice tone="warn" role="note" className="mt-3">{t.outOfScope}</Notice>}
        {data.incident_summary && <p className="mt-3 rounded-lg bg-info-soft px-3 py-2 text-sm text-info-text">{t.incidentNote.replace("{count}", String(data.incident_summary.ticket_count))}</p>}
        {data.status === "CLOSED" && data.closing_note && <p className="mt-3 break-words rounded-lg bg-info-soft px-3 py-2 text-sm text-info-text" data-testid="closing-note"><span className="font-semibold">{t.closingNote}:</span> {data.closing_note}</p>}
        {data.status === "REJECTED" && data.rejection_reason && <p className="mt-3 break-words text-sm">{t.rejectedReason}: {data.rejection_reason}</p>}
      </section>

      {data.status === "RESOLVED_PENDING_CONFIRMATION" && (
        <section className="animate-rise rounded-xl border border-warn-text/40 bg-warn-soft p-4 text-ink">
          <h3 className="text-lg font-semibold">{t.resolutionTitle}</h3>
          <p className="mt-1 break-words">{data.resolution_text}</p>
          <p className="mt-1 text-xs text-muted">{data.resolution_by === "AI_SYSTEM" ? t.proposedByAI : t.proposedByOfficer}</p>
          <ResolutionAnswer t={t} saving={saving} onConfirm={onConfirm} onDispute={onDispute} />
        </section>
      )}
      {data.office_contact && <OfficeContact contact={data.office_contact} t={t} />}
      {children}
     </div>
     <div className="min-w-0 space-y-4">
      <section className={card}>
        <h3 className="font-semibold">{t.timeline}</h3>
        <ol className="mt-3 space-y-3 border-l-2 border-line pl-4 text-sm">
          {data.status_history.map((h, i) => (
            <li key={i} className="relative">
              <span className="absolute -left-[1.4rem] top-1 size-2.5 rounded-full bg-brand ring-4 ring-surface" aria-hidden />
              {t[`status_${h.status}`]}
              <span className="block text-xs text-faint">{when(h.ts)}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className={card}>
        <h3 className="font-semibold">{t.messages}</h3>
        {/* The newest message is the one that matters; the rest are one press away. */}
        <ul className="mt-3 text-sm">{data.notifications.slice(-1).map((n, i) => <Message key={i} n={n} when={when} t={t} />)}</ul>
        {data.notifications.length > 1 && (
          <details className="mt-2 text-sm">
            <summary className="w-fit text-brand-text underline underline-offset-2 hover:no-underline">{t.earlierMessages.replace("{count}", String(data.notifications.length - 1))}</summary>
            <ul className="mt-2 space-y-3">{data.notifications.slice(0, -1).reverse().map((n, i) => <Message key={i} n={n} when={when} t={t} />)}</ul>
          </details>
        )}
      </section>
      {aside}
     </div>
    </div>
  );
}

/** After a dispute: how to reach the office outside the app. Plain text, not links: these are demo details. */
export function OfficeContact({ contact, t }: { contact: NonNullable<ComplaintDetail["office_contact"]>; t: Strings }) {
  return (
    <section className={`${CARD} p-4 text-sm`} data-testid="office-contact">
      <h3 className="flex items-center gap-2 font-semibold"><Phone className="size-4 text-brand-text" aria-hidden />{t.contactTitle}</h3>
      <p className="mt-1 text-muted">{t.contactIntro}</p>
      <dl className="mt-3 space-y-1.5">
        {contact.department && <div className="flex flex-wrap gap-x-2"><dt className="text-muted">{t.department}:</dt><dd className="font-medium">{contact.department}</dd></div>}
        {contact.email && <div className="flex flex-wrap gap-x-2"><dt className="text-muted">{t.contactEmail}:</dt><dd className="select-all break-all font-medium">{contact.email}</dd></div>}
        <div className="flex flex-wrap gap-x-2"><dt className="text-muted">{t.contactPhone}:</dt><dd className="select-all font-medium tabular-nums">{contact.phone}</dd></div>
        <div className="flex flex-wrap gap-x-2"><dt className="text-muted">{t.contactQuote}:</dt><dd className="select-all font-mono font-medium">{contact.quote}</dd></div>
      </dl>
      {contact.demo && <p className="mt-3 text-xs text-faint">{t.contactDemo}</p>}
    </section>
  );
}

function Message({ n, when, t }: { n: ComplaintDetail["notifications"][number]; when: (ts: string) => string; t: Strings }) {
  return (
    <li className="rounded-lg bg-raised px-3 py-2">
      {n.message}
      <span className="block text-xs text-faint">
        {when(n.ts)}
        {n.channel.startsWith("email") && <> · <Mail className="inline size-3.5" aria-hidden /> Email</>}
        {n.channel.startsWith("whatsapp") && <> · <MessageCircle className="inline size-3.5" aria-hidden /> WhatsApp</>}
        {n.channel.endsWith("_simulated") && ` (${t.simulated})`}
        {!n.delivered && ` (${t.notDelivered})`}
      </span>
    </li>
  );
}

/** At or under this rating the citizen says why, as the server asks too (docs/DECISIONS.md #200). */
export const LOW_RATING = 2;

/** What "Yes, it is fixed" still needs before it can be sent: a rating, and words for a low one. */
export function confirmBlocked(rating: number, reason: string): "rating" | "reason" | null {
  return rating < 1 ? "rating" : rating <= LOW_RATING && reason.trim().length < 3 ? "reason" : null;
}

/** The citizen's answer to a proposed resolution: a rating first, then fixed or not fixed. */
function ResolutionAnswer({ t, saving, onConfirm, onDispute }: Pick<ViewProps, "t" | "saving" | "onConfirm" | "onDispute">) {
  const [rating, setRating] = useState(0);
  const [reason, setReason] = useState("");
  const [disputing, setDisputing] = useState(false); // "not fixed" has its own box for the words: one box at a time
  const blocked = confirmBlocked(rating, reason);
  const label = (n: number) => t[`rating_${n}` as "rating_1"];
  return (
    <div className="mt-3" data-testid="resolution-answer">
      <p className="text-sm font-medium" id="rating-prompt">{t.ratingPrompt}</p>
      <div role="radiogroup" aria-labelledby="rating-prompt" className="mt-1.5 flex items-center gap-1">
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} type="button" role="radio" aria-checked={rating === n} data-testid={`rating-${n}`} disabled={saving}
            aria-label={`${t.ratingStar.replace("{n}", String(n))}: ${label(n)}`} title={label(n)} onClick={() => setRating(n)}
            className="rounded-lg p-1.5 transition-transform hover:scale-110 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand">
            <Star className={`size-8 ${n <= rating ? "fill-warn-text text-warn-text" : "text-muted"}`} aria-hidden />
          </button>
        ))}
        {rating > 0 && <span className="ml-2 text-sm font-medium" data-testid="rating-chosen">{label(rating)}</span>}
      </div>
      {rating === 0 && <p className="mt-1 text-xs text-muted">{t.ratingNeeded}</p>}
      {rating > 0 && !disputing && (
        <label className="mt-2 block text-sm">
          {rating <= LOW_RATING ? t.ratingReasonNeeded : t.ratingReason}
          <textarea data-testid="rating-reason" className={INPUT} rows={2} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />
        </label>
      )}
      {!disputing && (
        <Button data-testid="confirm-resolved" variant="accent" size="lg" block className="mt-3" disabled={saving || blocked !== null}
          onClick={() => onConfirm(rating, reason.trim() || undefined)}>
          {saving ? t.confirming : t.confirmResolved}
        </Button>
      )}
      <DisputeForm t={t} saving={saving} rating={rating} said={reason} open={disputing} setOpen={setDisputing} onDispute={onDispute} />
    </div>
  );
}

function DisputeForm({ t, saving, rating, said, open, setOpen, onDispute }: { t: Strings; saving: boolean; rating: number; said: string; open: boolean; setOpen: (open: boolean) => void;
  onDispute: (reason: string, file?: GpsPhoto, rating?: number) => void }) {
  const [reason, setReason] = useState("");
  const [file, setFile] = useState<GpsPhoto | undefined>();
  if (!open)
    return (
      <Button data-testid="dispute" size="lg" block className="mt-2" disabled={saving || rating < 1} onClick={() => { setReason(said); setOpen(true); }}>
        {t.disputeButton}
      </Button>
    );
  return (
    <div className="mt-3 space-y-2">
      <label className="block text-sm">
        {t.disputePrompt}
        <textarea data-testid="dispute-reason" className={INPUT} rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      <div className="space-y-1 text-sm">
        <p>{t.disputePhotoAdd}</p>
        {file ? (
          <p data-testid="dispute-photo-chosen" className="flex items-center justify-between gap-2 rounded-lg bg-ok-soft px-3 py-2 text-ok-text">
            <span>{file.live ? t.draftPhotoLive : file.file.name}</span>
            <button type="button" className="underline underline-offset-2" onClick={() => setFile(undefined)}>{t.draftPhotoRemove}</button>
          </p>
        ) : <GpsPhotoButtons id="dispute-photo-add" fileId="dispute-photo" words={gpsWords(t)} disabled={saving} onPick={setFile} />}
        <span className="block text-xs text-muted">{t.photoNote}</span>
      </div>
      <div className="flex gap-3">
        <Button data-testid="send-dispute" variant="primary" className="flex-1" disabled={saving || reason.trim().length < 3 || rating < 1} onClick={() => onDispute(reason.trim(), file, rating)}>
          {t.disputeSend}
        </Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>{t.cancel}</Button>
      </div>
    </div>
  );
}

/** Loaded only when asked for: the first time it may need an AI call. */
function Why({ load, t }: { load: () => Promise<WhyCard>; t: Strings }) {
  const [card, setCard] = useState<WhyCard | "loading" | "failed" | null>(null);
  async function show() {
    setCard("loading");
    try {
      setCard(await load());
    } catch {
      setCard("failed");
    }
  }
  if (card === null || card === "failed")
    return (
      <div>
        <Button data-testid="why" block onClick={() => void show()}><CircleHelp className="size-4" aria-hidden />{t.whyButton}</Button>
        {card === "failed" && <Notice className="mt-2">{t.whyFailed}</Notice>}
      </div>
    );
  return (
    <section data-testid="why-card" className="animate-rise rounded-xl border border-brand/40 bg-brand-soft p-4 text-sm" aria-live="polite">
      <h3 className="font-semibold">{t.whyButton}</h3>
      <p className="mt-2">{card === "loading" ? t.whyLoading : card.text}</p>
      {card !== "loading" && card.ai_generated && <p className="mt-2 text-xs text-muted">{t.aiNote}</p>}
    </section>
  );
}

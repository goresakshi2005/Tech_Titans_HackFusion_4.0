import { ClipboardCheck, MapPin, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { DraftEdits, GpsPhoto, Location, MessageReply, PhotoCheck, Urgency } from "../shared/api";
import { LANGUAGES, type Language, type Strings } from "../shared/i18n";
import GpsPhotoButtons from "../ui/GpsPhoto";
import { Button, Field, INPUT, Notice } from "../ui/kit";
import LocationButton, { exact } from "./LocationButton";
import { gpsWords, photoProblem } from "./Photos";

export const MAX_DRAFT_PHOTOS = 4;
type Held = { photo: GpsPhoto; url: string };

type Props = {
  reply: MessageReply;
  talukas: string[];
  busy: boolean;
  t: Strings;
  onConfirm: (edits: DraftEdits, location: Location | null, photos: GpsPhoto[]) => void;
  /** Asks the server whether a chosen file is a GPS photo. Photos wait in the browser until the complaint is filed. */
  checkPhoto?: (file: File) => Promise<PhotoCheck>;
  /** The description is re-read by the intake agent, so its English and redacted versions stay in step. */
  onDescriptionChange: (text: string) => void;
};

/** Editable draft (spec 12.1). Nothing is filed until Confirm. Mount with a new `key` for each reply. */
export default function DraftCard({ reply, talukas, busy, t, onConfirm, onDescriptionChange, checkPhoto }: Props) {
  const { draft } = reply;
  const [description, setDescription] = useState(draft.description_original);
  const [edits, setEdits] = useState<DraftEdits>({
    category_guess: draft.category_guess,
    taluka: draft.taluka,
    locality: draft.locality,
    urgency: draft.urgency,
    language: draft.language,
  });
  const [location, setLocation] = useState<Location | null>(null);
  const [fromPhoto, setFromPhoto] = useState(false);
  const [held, setHeld] = useState<Held[]>([]);
  const [checking, setChecking] = useState(false);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const urls = useRef<string[]>([]);
  useEffect(() => () => urls.current.forEach((url) => URL.revokeObjectURL(url)), []);

  /** A photo knows where it was taken, so it fills in the place of the problem unless the citizen already did. */
  function keep(photo: GpsPhoto) {
    const url = URL.createObjectURL(photo.file);
    urls.current.push(url);
    setHeld((list) => [...list, { photo, url }].slice(0, MAX_DRAFT_PHOTOS));
    if (!location && photo.lat !== undefined && photo.lon !== undefined) {
      setLocation({ lat: exact(photo.lat), lon: exact(photo.lon), ...(photo.accuracy_m !== undefined ? { accuracy_m: Math.round(photo.accuracy_m) } : {}) });
      setFromPhoto(true);
    }
  }

  async function pick(photo: GpsPhoto) {
    setPhotoError(null);
    if (photo.live || !checkPhoto) return keep(photo);
    setChecking(true);
    try {
      const found = await checkPhoto(photo.file);
      keep(found.lat !== null && found.lon !== null ? { ...photo, lat: found.lat, lon: found.lon } : photo);
    } catch (e) {
      setPhotoError(photoProblem(e, t));
    } finally {
      setChecking(false);
    }
  }
  const set = (change: Partial<DraftEdits>) => setEdits((e) => ({ ...e, ...change }));
  const descriptionChanged = description.trim() !== draft.description_original.trim();

  return (
    <section className="animate-rise overflow-hidden rounded-2xl border border-brand/40 bg-surface shadow-card" aria-label={t.draftTitle}>
      <div className="flex items-start gap-3 bg-brand-soft px-4 py-3">
        <ClipboardCheck className="mt-0.5 size-5 shrink-0 text-brand-text" aria-hidden />
        <div>
          <h2 className="text-base font-semibold text-ink">{t.draftTitle}</h2>
          {!reply.llm_unavailable && <p className="text-xs text-muted">{t.aiNote}</p>}
        </div>
      </div>

      <div className="space-y-3 p-4">
        <Field label={t.description}>
          <textarea className={INPUT} rows={4} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <Field label={t.category}>
          <input className={INPUT} maxLength={200} value={edits.category_guess} onChange={(e) => set({ category_guess: e.target.value })} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t.taluka}>
            <select className={INPUT} value={edits.taluka ?? ""} onChange={(e) => set({ taluka: e.target.value || null })}>
              <option value="">{t.notSelected}</option>
              {talukas.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </Field>
          <Field label={t.locality}>
            <input className={INPUT} maxLength={200} value={edits.locality ?? ""} onChange={(e) => set({ locality: e.target.value || null })} />
          </Field>
          <Field label={t.urgency}>
            <select className={INPUT} value={edits.urgency} onChange={(e) => set({ urgency: e.target.value as Urgency })}>
              {(["low", "medium", "high"] as const).map((u) => (
                <option key={u} value={u}>
                  {t[u]}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t.language}>
            <select className={INPUT} value={edits.language} onChange={(e) => set({ language: e.target.value as Language })}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.name}
                </option>
              ))}
            </select>
          </Field>
        </div>

        <div className="space-y-2 rounded-xl border border-line p-3" data-testid="draft-photos">
          <p className="text-sm font-medium text-ink">{t.draftPhotoTitle}</p>
          {held.length > 0 && (
            <ul className="grid grid-cols-2 gap-2">
              {held.map((h, i) => (
                <li key={h.url} data-testid="draft-photo" className="overflow-hidden rounded-lg border border-line">
                  <img src={h.url} alt="" className="aspect-[4/3] w-full object-cover" />
                  <div className="flex items-center justify-between gap-1 px-2 py-1.5 text-xs">
                    <span className="flex items-center gap-1 text-ok-text"><MapPin className="size-3.5 shrink-0" aria-hidden />{h.photo.live ? t.draftPhotoLive : t.draftPhotoFile}</span>
                    <button type="button" data-testid="draft-photo-remove" className="inline-flex items-center gap-0.5 text-muted underline underline-offset-2" disabled={busy}
                      onClick={() => setHeld((list) => list.filter((_, n) => n !== i))}><X className="size-3" aria-hidden />{t.draftPhotoRemove}</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {held.length < MAX_DRAFT_PHOTOS && <GpsPhotoButtons id="draft-photo-add" fileId="draft-photo-file" words={gpsWords(t)} busy={checking} disabled={busy} onPick={(photo) => void pick(photo)} />}
          <p className="text-xs text-muted">{checking ? t.draftPhotoChecking : t.photoNote}</p>
          {photoError && <Notice data-testid="draft-photo-error">{photoError}</Notice>}
        </div>

        <div className="space-y-2 rounded-xl border border-line p-3" data-testid="draft-location">
          <p className="text-sm font-medium text-ink">{t.draftLocationTitle}</p>
          <LocationButton value={location} onChange={(value) => { setLocation(value); setFromPhoto(false); }} t={t} disabled={busy} fromPhoto={fromPhoto} />
        </div>

        {reply.similar_open_count > 0 && (
          <Notice tone="info" role="note" data-testid="similar-note">{t.similarNote.replace("{count}", String(reply.similar_open_count))}</Notice>
        )}
        {reply.needs_clarification && <Notice tone="warn" role="note">{t.needsDetails}</Notice>}
        {descriptionChanged && (
          <div className="space-y-2">
            <Notice tone="warn" role="note">{t.updateHint}</Notice>
            <Button block disabled={busy || !description.trim()} onClick={() => onDescriptionChange(description.trim())}>
              {t.updateDraft}
            </Button>
          </div>
        )}
        <Button
          data-testid="confirm"
          variant="accent"
          size="lg"
          block
          busy={busy}
          disabled={busy || checking || reply.needs_clarification || descriptionChanged}

          onClick={() => onConfirm(edits, location, held.map((h) => h.photo))}
        >
          {busy ? t.submitting : t.confirm}
        </Button>
      </div>
    </section>
  );
}

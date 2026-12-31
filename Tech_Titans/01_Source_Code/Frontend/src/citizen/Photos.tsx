import { Sparkles } from "lucide-react";
import { useState } from "react";
import { api, ApiError, type ComplaintDetail, type GpsPhoto, type Photo } from "../shared/api";
import type { Strings } from "../shared/i18n";
import GpsPhotoButtons, { refusalCode, type GpsWords } from "../ui/GpsPhoto";
import { Notice } from "../ui/kit";
import BeforeAfter from "../ui/Photos";

/** The camera and upload buttons in the citizen's language. */
export const gpsWords = (t: Strings): GpsWords => ({
  capture: t.photoCapture, upload: t.photoUploadGps, title: t.cameraTitle, finding: t.cameraFinding, found: t.cameraFound,
  weak: t.cameraWeak, noLocation: t.cameraNoLocation, noCamera: t.cameraNoCamera, take: t.cameraTake, cancel: t.cancel,
});

/** Why a photo was not taken, in the citizen's language. */
export function photoProblem(e: unknown, t: Strings): string {
  if (!(e instanceof ApiError)) return t.errorNetwork;
  const code = refusalCode(e.message);
  if (code) return { no_location: t.photoNoLocation, no_time: t.photoNoTime, too_old: t.photoTooOld, bad_time: t.photoBadTime }[code] ?? t.photoBad;
  return e.status === 409 ? t.photoFull : e.status === 429 ? t.tooMany : e.status < 500 ? t.photoBad : t.errorNetwork;
}

type AddProps = { citizenId: string; ticketId: string; t: Strings; onAdded: () => void; goesToAi?: boolean };

/** Take or choose one GPS photo (docs/DECISIONS.md #198). The server decides whether it is one; the note says the rule. */
export function AddPhoto({ citizenId, ticketId, t, onAdded, goesToAi }: AddProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(photo: GpsPhoto) {
    setBusy(true);
    setError(null);
    try {
      await api.addPhoto(citizenId, ticketId, photo);
      onAdded();
    } catch (e) {
      setError(photoProblem(e, t));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <GpsPhotoButtons id="photo-add" fileId="photo-file" words={gpsWords(t)} busy={busy} onPick={(photo) => void send(photo)} />
      <p className="text-xs text-muted">{t.photoNote}{goesToAi && <> {t.photoAiNote}</>}</p>
      {error && <Notice>{error}</Notice>}
    </div>
  );
}

type Opinion = NonNullable<ComplaintDetail["photo_check"]>;
type Props = { citizenId: string; ticketId: string; photos: Photo[]; canAdd: boolean; t: Strings; onChange: () => void; opinion?: Opinion | null; goesToAi?: boolean };

/** The AI's opinion in one cautious line. The citizen still decides whether the problem is fixed. */
export function PhotoOpinion({ opinion, t }: { opinion: Opinion; t: Strings }) {
  const text = { looks_fixed: t.photoAiFixed, not_fixed: t.photoAiNotFixed, cannot_tell: t.photoAiUnsure }[opinion.verdict];
  return (
    <p data-testid="photo-opinion" data-verdict={opinion.verdict} className="flex items-start gap-2 rounded-lg bg-raised px-3 py-2 text-sm text-muted">
      <Sparkles className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>{text} {t.photoAiAdvice}</span>
    </p>
  );
}

export default function Photos({ citizenId, ticketId, photos, canAdd, t, onChange, opinion, goesToAi }: Props) {
  if (photos.length === 0 && !canAdd) return null;
  return (
    <section className="space-y-3" data-testid="photos">
      <h3 className="font-semibold">{t.photosTitle}</h3>
      {photos.length > 0 && (
        <BeforeAfter photos={photos} load={(id) => api.photo(citizenId, ticketId, id)} labels={{ before: t.photoBefore, after: t.photoAfter, none: t.photoNone, dispute: t.photoDispute }} />
      )}
      {opinion && <PhotoOpinion opinion={opinion} t={t} />}
      {canAdd && <AddPhoto {...{ citizenId, ticketId, t, goesToAi }} onAdded={onChange} />}
    </section>
  );
}

import { CircleCheck, CircleHelp, CircleX, MapPin, Sparkles } from "lucide-react";
import { useState } from "react";
import type { GpsPhoto } from "../shared/api";
import GpsPhotoButtons, { refusal } from "../ui/GpsPhoto";
import { Badge, Button, InfoTip, Notice, SectionTitle } from "../ui/kit";
import HiddenMap from "../ui/Map";
import BeforeAfter from "../ui/Photos";
import { review, type Detail } from "./api";
import PhotoPlace from "./PhotoPlace";
import RepairEvidence from "./RepairEvidence";

/** The citizen's photo beside the office's photo of the finished work, and the approximate position if one was shared. */
export default function OfficerPhotos({ ticket, auth, onDone }: { ticket: Detail; auth: string; onDone: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [checking, setChecking] = useState(false);

  async function check() {
    setChecking(true);
    setError(null);
    try {
      const done = await review.checkPhotos(auth, ticket.ticket_id);
      if (!done.checked) setError("The AI could not give an opinion just now. Nothing was changed.");
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The photos could not be checked.");
    } finally {
      setChecking(false);
    }
  }

  async function send(photo: GpsPhoto) {
    setBusy(true);
    setError(null);
    try {
      await review.addPhoto(auth, ticket.ticket_id, photo);
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? refusal(e.message) : "The photo could not be added.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-3 rounded-xl border border-line p-4 text-sm" data-testid="officer-photos">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-1.5">
          <SectionTitle>Photos and place</SectionTitle>
          <InfoTip>
            Only GPS photos are accepted: taken here with the location on, or a file from the last 24 hours that carries the camera's own
            position and time. The place, position and time are shown under the photo. The citizen sees this photo beside their own.{" "}
            {ticket.photo_check_possible || ticket.photo_check
              ? "The AI compares the citizen's photo with yours and gives an opinion. It changes nothing on the ticket."
              : "These photos are not sent to the AI."}
          </InfoTip>
        </span>
      </div>
      <div className="space-y-1.5">
        <p className="font-medium">Add a photo of the finished work</p>
        <GpsPhotoButtons id="officer-photo-add" fileId="officer-photo-file" size="sm" busy={busy} onPick={(photo) => void send(photo)} className="max-w-md" />
      </div>
      <p className="flex items-start gap-2 text-muted" data-testid="officer-location">
        <MapPin className="mt-0.5 size-4 shrink-0" aria-hidden />
        {ticket.location
          ? <span title="Shared by the citizen">Position shared by the citizen: <span className="font-mono text-ink">{ticket.location.lat.toFixed(6)}, {ticket.location.lon.toFixed(6)}</span>{ticket.location.accuracy_m != null && <> (within about {Math.round(ticket.location.accuracy_m)} m)</>}</span>
          : ticket.location_shared
            ? "Position shared. Shown to the sensitive-case reviewer only."
            : "No position shared."}
      </p>
      {ticket.location && (
        <HiddenMap id="location-map" lat={ticket.location.lat} lon={ticket.location.lon} show="Show the complaint's location on a map" hide="Hide map"
          title="The position the citizen shared" onOpen={() => review.locationMap(auth, ticket.ticket_id)}>
          <p className="text-xs text-muted">The pin is the position the citizen shared for this complaint. Opening this map is logged.</p>
        </HiddenMap>
      )}
      <BeforeAfter
        photos={ticket.photos}
        load={(id) => review.photo(auth, ticket.ticket_id, id)}
        labels={{ before: "From the citizen", after: "After the work", none: "No photo.", dispute: "From the citizen, with the dispute: not fixed" }}
        under={(photo) => <PhotoPlace photo={photo} ticketId={ticket.ticket_id} auth={auth} />}
      />
      <RepairEvidence ticket={ticket} auth={auth} onDone={onDone} />
      <Opinion ticket={ticket} busy={checking} onCheck={() => void check()} />
      {ticket.identity_protected && <p className="text-xs text-muted">Protected ticket: the citizen's photo is shown to the sensitive-case reviewer only.</p>}
      {error && <Notice>{error}</Notice>}
    </section>
  );
}

const VERDICT = {
  looks_fixed: { tone: "ok", icon: CircleCheck, label: "Looks fixed" },
  not_fixed: { tone: "danger", icon: CircleX, label: "Does not look fixed" },
  cannot_tell: { tone: "neutral", icon: CircleHelp, label: "Cannot tell" },
} as const;

/** What the AI makes of the two photos. An opinion beside the evidence: the officer and the citizen still decide. */
export function Opinion({ ticket, busy, onCheck }: { ticket: Pick<Detail, "photo_check" | "photo_check_possible">; busy: boolean; onCheck: () => void }) {
  const opinion = ticket.photo_check;
  if (!opinion && !ticket.photo_check_possible) return null;
  const verdict = opinion && VERDICT[opinion.verdict];
  return (
    <div className="rounded-lg border border-line p-3" data-testid="photo-check" data-verdict={opinion?.verdict ?? "none"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex flex-wrap items-center gap-2 font-medium">
          <Sparkles className="size-4 text-muted" aria-hidden />
          AI opinion on the photos
          {verdict && <Badge tone={verdict.tone}><verdict.icon className="size-3.5" aria-hidden />{verdict.label}</Badge>}
          {opinion && <span className="text-xs font-normal tabular-nums text-muted">confidence {Math.round(opinion.confidence * 100)}%</span>}
        </p>
        <Button data-testid="photo-check-run" size="sm" busy={busy} disabled={busy || !ticket.photo_check_possible} onClick={onCheck}>{opinion ? "Check again" : "Check now"}</Button>
      </div>
      {opinion ? (
        <>
          {opinion.note && <p className="mt-2">{opinion.note}</p>}
          {opinion.same_place !== "yes" && (
            <p className="mt-2 rounded-md bg-warn-soft px-2.5 py-1.5 text-warn-text">
              {opinion.same_place === "no" ? "The two photos may not show the same place." : "It is not clear that the two photos show the same place."}
            </p>
          )}
        </>
      ) : (
        <p className="mt-2 text-muted">No opinion yet for these two photos.</p>
      )}
      <p className="mt-2 text-xs text-muted">Advice only. It does not change the status; look at the photos yourself.</p>
    </div>
  );
}

import { useState } from "react";
import type { GpsPhoto } from "../shared/api";
import GpsPhotoButtons, { refusal } from "../ui/GpsPhoto";
import { Button, Notice } from "../ui/kit";
import { review, type Detail, type RepairPhoto } from "./api";

type Proof = NonNullable<Detail["resolution_proof"]>;

/** What the officer is told before resolving: the rule for this complaint and whether it is met. */
export function proofLine(proof: Proof): string {
  if (!proof.photo_required) return `No photo needed. ${proof.why}`;
  if (proof.missing) return proof.missing;
  const n = proof.photos.length;
  return `${n} photo${n === 1 ? "" : "s"} of the finished work on record. ${proof.why}`;
}

/** Inside the resolve form: a resolution needs the proof the policy asks for, and the photo can be added right here. */
export default function ResolutionProof({ ticket, auth, onDone }: { ticket: Detail; auth: string; onDone: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const proof = ticket.resolution_proof;
  if (!proof) return null;
  const waiting = !!proof.missing && ((ticket.photos ?? []) as RepairPhoto[]).some((x) => x.kind === "officer_after" && x.review === "pending");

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
    <div className="rounded-lg border border-line p-3" data-testid="resolution-proof" data-missing={proof.missing ? "yes" : "no"}>
      <p className="font-medium">Proof for this resolution</p>
      <p className={`mt-1 ${proof.missing ? "text-danger-text" : "text-muted"}`}>{proofLine(proof)}</p>
      {proof.photo_required && (
        <>
          <p className="mt-2 text-muted">{proof.missing ? "Add a GPS photo of the finished work:" : "Add another GPS photo:"}</p>
          <GpsPhotoButtons id="proof-add" fileId="proof-file" size="sm" busy={busy} onPick={(photo) => void send(photo)} className="mt-1 max-w-md" />
        </>
      )}
      {waiting && (
        <p className="mt-2 text-muted" data-testid="proof-review-hint">
          <Button variant="link" onClick={() => document.querySelector('[data-testid="repair-evidence"]')?.scrollIntoView({ behavior: "smooth", block: "center" })}>Review the photo</Button>
          {" "}It is under "Photos and place" on the Summary tab: give a reason, then accept or reject it.
        </p>
      )}
      {error && <Notice className="mt-2">{error}</Notice>}
    </div>
  );
}

// Extension 4 (docs/DECISIONS.md #183): what the evidence check found on each photo of finished work. Three lists:
// what matched, what looks suspicious, what remains uncertain. A doubtful photo waits here for a person's decision.
import { CircleCheck, CircleHelp, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Field, INPUT, Notice, type Tone } from "../ui/kit";
import { PrivateImage } from "../ui/Photos";
import { review, type Detail, type RepairPhoto } from "./api";

const RESULT: Record<NonNullable<RepairPhoto["evidence"]>["result"], [string, Tone]> = {
  plausible: ["Nothing contradicts the complaint", "ok"],
  more_evidence: ["More evidence would help", "warn"],
  needs_review: ["Needs a human review", "danger"],
};

const REVIEW: Record<NonNullable<RepairPhoto["review"]>, string> = {
  pending: "Waiting for a reviewer. The citizen cannot see this photo, and the complaint cannot be marked resolved yet.",
  accepted: "A reviewer accepted this photo after looking at it.",
  rejected: "A reviewer rejected this photo. The citizen is not shown it.",
};

export function repairPhotos(ticket: Pick<Detail, "photos">): RepairPhoto[] {
  return (ticket.photos as RepairPhoto[]).filter((p) => p.kind === "officer_after" && p.evidence);
}

function List({ title, items, tone, icon: Icon, testid }: { title: string; items: string[]; tone: string; icon: typeof CircleCheck; testid: string }) {
  if (!items.length) return null;
  return (
    <div data-testid={testid}>
      <p className={`flex items-center gap-1.5 font-semibold ${tone}`}><Icon className="size-4" aria-hidden />{title}</p>
      <ul className="mt-1 list-disc space-y-1 pl-6">
        {items.map((text, i) => <li key={i} className="break-words">{text}</li>)}
      </ul>
    </div>
  );
}

export default function RepairEvidence({ ticket, auth, onDone }: { ticket: Detail; auth: string; onDone: () => Promise<void> }) {
  const photos = repairPhotos(ticket);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!photos.length) return null;

  async function decide(photo: RepairPhoto, decision: "accept" | "reject") {
    setBusy(true);
    setError(null);
    try {
      await review.reviewEvidence(auth, ticket.ticket_id, photo.id, decision, note.trim());
      setNote("");
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The decision could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3" data-testid="repair-evidence">
      <p className="font-medium">Evidence check on the photo{photos.length > 1 ? "s" : ""} of the finished work</p>
      {photos.map((photo, i) => {
        const report = photo.evidence!;
        const [label, tone] = RESULT[report.result];
        return (
          <div key={photo.id} className="rounded-lg border border-line p-3" data-testid="evidence-report" data-result={report.result} data-review={photo.review ?? "none"}>
            <div className="flex flex-wrap items-start gap-3">
              <div className="w-28 shrink-0"><PrivateImage key={photo.id} load={() => review.photo(auth, ticket.ticket_id, photo.id)} alt={`Photo ${i + 1} of the finished work`} /></div>
              <div className="min-w-0 flex-1 basis-64 space-y-3">
                <p className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">Photo {i + 1}</span>
                  <Badge tone={tone}>{label}</Badge>
                </p>
                <List title="What matched" items={report.matched} tone="text-ok-text" icon={CircleCheck} testid="evidence-matched" />
                <List title="What looks suspicious" items={report.suspicious} tone="text-danger-text" icon={ShieldAlert} testid="evidence-suspicious" />
                <List title="What remains uncertain" items={report.uncertain} tone="text-warn-text" icon={CircleHelp} testid="evidence-uncertain" />
                {report.result === "more_evidence" && <p className="text-muted">Uncertain is not an accusation: it means this photo alone does not settle it. Ask the department for another photo if you need one.</p>}
              </div>
            </div>
            {photo.review && (
              <Notice tone={photo.review === "pending" ? "warn" : photo.review === "accepted" ? "ok" : "danger"} role="status" className="mt-3" data-testid="evidence-review-state">
                {REVIEW[photo.review]}{photo.review_note && photo.review !== "pending" ? ` Reason: ${photo.review_note}` : ""}
              </Notice>
            )}
            {photo.review === "pending" && (
              <div className="mt-3 space-y-2">
                <Field label="Your reason" hint="(kept in the audit log)">
                  <textarea className={INPUT} rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} data-testid="evidence-note" />
                </Field>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="danger" disabled={busy || note.trim().length < 3} data-testid="evidence-reject" onClick={() => void decide(photo, "reject")}>Reject the photo</Button>
                  <Button size="sm" disabled={busy || note.trim().length < 3} data-testid="evidence-accept" onClick={() => void decide(photo, "accept")}>Accept it after looking</Button>
                </div>
              </div>
            )}
          </div>
        );
      })}
      <p className="text-xs text-muted">{photos[0].evidence!.note} Rules in code, not an AI model.</p>
      {error && <Notice>{error}</Notice>}
    </div>
  );
}

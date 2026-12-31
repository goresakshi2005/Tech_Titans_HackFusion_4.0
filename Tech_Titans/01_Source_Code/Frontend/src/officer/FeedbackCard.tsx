import { Sparkles } from "lucide-react";
import { useState } from "react";
import { Button, INPUT, Notice } from "../ui/kit";
import { review, type Detail } from "./api";

type Feedback = NonNullable<Detail["feedback"]>[number];

const KIND: Record<string, string> = {
  work_not_done: "Work not done", partly_done: "Work partly done", slow: "Fixed, but slow", staff_behaviour: "About staff behaviour",
  different_problem: "A different problem", unclear: "Unclear",
};
export const SUGGESTION: Record<string, string> = { work_again: "Work again", close_with_note: "Close with a note" };

export const stars = (n: number) => "★".repeat(n) + "☆".repeat(5 - n);

/** Filled stars stand out and the empty ones step back, whatever the font does with the two shapes. */
function Stars({ n, className = "" }: { n: number; className?: string }) {
  return <span aria-hidden className={`tracking-wide ${className}`}><span className="text-warn-text">{"★".repeat(n)}</span><span className="opacity-30">{"★".repeat(5 - n)}</span></span>;
}
const when = (ts: string) => new Date(ts).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

/** The newest "not fixed" answer waits for the officer's decision while the complaint is back with an officer. */
export function waiting(ticket: Pick<Detail, "status" | "feedback">): Feedback | null {
  const last = (ticket.feedback ?? []).at(-1);
  return last && !last.fixed && (ticket.status === "UNDER_REVIEW" || ticket.status === "REOPENED") ? last : null;
}

/** What the citizen answered to each resolution (docs/DECISIONS.md #200). For the answer that waits: the AI's
 * suggestion, and the two decisions, each one click. The AI advises; only the officer sends work back or closes. */
export default function FeedbackCard({ ticket, auth, onDone }: { ticket: Detail; auth: string; onDone: () => Promise<void> }) {
  const open = waiting(ticket);
  const [closing, setClosing] = useState(false);
  const [note, setNote] = useState(open?.review?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const all = ticket.feedback ?? [];
  if (!all.length) return null;

  async function act(body: Parameters<typeof review.act>[2]) {
    setBusy(true); setFailed(null);
    try {
      const done = await review.act(auth, ticket.ticket_id, body);
      if (done.warning) setFailed(done.warning);
      await onDone();
    } catch (e) {
      setFailed(e instanceof Error ? e.message : "That did not work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2" data-testid="citizen-feedback">
      {all.filter((f) => f !== open).map((f) => (
        <Notice key={f.ts} tone={f.fixed && f.rating > 2 ? "ok" : "warn"} role="note" className="break-words">
          <span className="font-semibold">Citizen&apos;s rating: <Stars n={f.rating} /> {f.rating} of 5</span>
          {" · "}{f.fixed ? "says it is fixed" : "says it is not fixed"} ({when(f.ts)})
          {f.reason && <span className="block">{f.reason}</span>}
        </Notice>
      ))}
      {open && (
        <section className="rounded-xl border border-warn-text/40 bg-warn-soft p-4 text-ink" data-testid="feedback-decision">
          <p className="text-xs font-semibold uppercase tracking-wide text-warn-text">The citizen is not satisfied · your decision</p>
          <p className="mt-1 font-semibold"><Stars n={open.rating} className="text-lg" /> {open.rating} of 5 · says it is not fixed <span className="font-normal text-muted">({when(open.ts)})</span></p>
          {open.reason && <p className="mt-1 break-words">&ldquo;{open.reason}&rdquo;</p>}
          {open.review ? (
            <p className="mt-3 rounded-lg bg-surface px-3 py-2 text-sm" data-testid="feedback-suggestion">
              <span className="inline-flex items-center gap-1 font-semibold"><Sparkles className="size-3.5" aria-hidden />
                {open.review.ai_generated ? "AI suggestion" : "Suggestion from the rating"}: {SUGGESTION[open.review.suggestion]}</span>
              {" · "}{KIND[open.review.kind] ?? open.review.kind}
              <span className="block text-muted">{open.review.reason} Advice only: you decide.</span>
            </p>
          ) : (
            <p className="mt-3 text-sm text-muted" data-testid="feedback-no-suggestion">
              {ticket.identity_protected ? "A protected complaint is not read by the AI: there is no suggestion." : "No suggestion yet. You can decide without one."}
            </p>
          )}
          {closing ? (
            <div className="mt-3 space-y-2">
              <label className="block text-sm">
                Note to the citizen (they read it in the app)
                <textarea data-testid="feedback-note" className={INPUT} rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              <div className="flex flex-wrap gap-2">
                <Button data-testid="feedback-close-send" variant="primary" disabled={busy || note.trim().length < 3} onClick={() => void act({ action: "close_after_feedback", note: note.trim() })}>Close the complaint</Button>
                <Button variant="ghost" disabled={busy} onClick={() => setClosing(false)}>Cancel</Button>
              </div>
            </div>
          ) : (
            <div className="mt-3 flex flex-wrap gap-2">
              <Button data-testid="feedback-work-again" variant={open.review?.suggestion === "close_with_note" ? undefined : "accent"} disabled={busy || !ticket.department}
                title={ticket.department ? `Send it back to ${ticket.department.name} with a new work order` : "Choose a department first"}
                onClick={() => void act({ action: "approve_assignment" })}>Work again</Button>
              <Button data-testid="feedback-close" variant={open.review?.suggestion === "close_with_note" ? "accent" : undefined} disabled={busy} onClick={() => setClosing(true)}>Close with a note</Button>
            </div>
          )}
          {failed && <Notice className="mt-2">{failed}</Notice>}
        </section>
      )}
    </div>
  );
}

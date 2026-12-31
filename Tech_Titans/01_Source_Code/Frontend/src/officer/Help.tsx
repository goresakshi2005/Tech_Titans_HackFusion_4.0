import { Sparkles } from "lucide-react";
import { useState } from "react";
import { Badge, Button, CARD, INPUT, InfoTip, Notice, SectionTitle } from "../ui/kit";
import { review, type Briefing, type Detail, type IncidentBrief } from "./api";

/** Marks text the AI wrote, or says plainly that it did not. */
export function Source({ ai, model }: { ai: boolean; model?: string | null }) {
  return ai ? (
    <Badge tone="violet" title={model ? `Written by ${model}` : undefined}><Sparkles className="size-3" aria-hidden />AI suggestion</Badge>
  ) : (
    <Badge title="The AI was not used: these are the recorded facts in a fixed wording">Fixed text, no AI</Badge>
  );
}

const MOOD: Record<string, "danger" | "orange"> = { distressed: "danger", angry: "orange" };

/** Shown only for the two moods an officer should notice. The AI read it from the complaint, so it is an estimate. */
export function MoodBadge({ sentiment }: { sentiment: string }) {
  const tone = MOOD[sentiment];
  return tone ? <Badge tone={tone} title="Mood as the AI read it from the complaint. An estimate.">{sentiment}</Badge> : null;
}

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

/** Every level of the ladder: who holds the complaint there, when it got there and the deadline it had. */
export function Ladder({ ticket }: { ticket: Pick<Detail, "escalation_ladder" | "sla"> }) {
  const level = ticket.sla.escalation_level;
  return (
    <div className="rounded-xl border border-line p-4" data-testid="ladder">
      <div className="flex items-center gap-1.5">
        <SectionTitle note={level ? undefined : "(not escalated)"}>Escalation ladder</SectionTitle>
        <InfoTip>A level is an alert, never a status. A dispute or a missed deadline moves the complaint up one level, once. Each level has its own time; the complaint's age and its own deadline never change.</InfoTip>
      </div>
      {ticket.sla.intervention_at && (
        <p className="mt-3 rounded-lg bg-danger-soft px-3 py-2 text-sm font-medium text-danger-text" data-testid="intervention">
          Needs human intervention: the last level missed its deadline too ({when(ticket.sla.intervention_at)}).
        </p>
      )}
      <ol className="mt-3 grid gap-2 sm:grid-cols-3">
        {ticket.escalation_ladder.map((step) => {
          const reached = step.level <= level;
          return (
            <li key={step.level} data-reached={reached} aria-current={step.level === level ? "step" : undefined}
              className={`rounded-lg border px-3 py-2 ${step.level === level ? "border-danger bg-danger-soft" : reached ? "border-line bg-raised" : "border-dashed border-line text-faint"}`}>
              <p className="text-xs">{step.level ? `Level ${step.level}` : "Start"}</p>
              <p className={`font-medium ${reached ? "text-ink" : ""}`}>{step.name}</p>
              {step.owner && reached && <p className="text-xs">{step.owner}</p>}
              <p className="mt-1 text-xs">{step.reached_at ? `${step.level ? "Reached" : "Filed"} ${when(step.reached_at)}` : reached ? "reached" : "not reached"}</p>
              {step.deadline && (
                <p className="text-xs" data-missed={step.level < level || !!ticket.sla.intervention_at}>
                  Deadline {when(step.deadline)}{(step.level < level || ticket.sla.intervention_at) ? " (missed or disputed)" : ""}
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** For a spoken complaint: the officer can save a corrected transcript. The recording's own transcript is kept. */
export function Transcript({ ticket, auth, onDone }: { ticket: Detail; auth: string; onDone: () => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (ticket.input_mode !== "voice" || ticket.original_text === null) return null;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await review.act(auth, ticket.ticket_id, { action: "correct_transcript", transcript: text.trim() });
      setEditing(false);
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save.");
    }
    setBusy(false);
  }

  return (
    <div className="mt-3 border-t border-line pt-3" data-testid="transcript">
      <p className="text-muted">Spoken complaint: the text above was written by speech recognition.</p>
      {ticket.transcript_corrected && !editing && (
        <p className="mt-2 whitespace-pre-wrap break-words rounded-lg bg-raised p-3"><span className="block text-xs text-muted">Corrected by an officer</span>{ticket.transcript_corrected}</p>
      )}
      {editing ? (
        <div className="mt-2 space-y-2">
          <label className="block font-medium text-muted">
            Corrected transcript
            <textarea className={INPUT} rows={4} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <p className="text-xs text-muted">The original stays on record and the category is not decided again. If the correction changes what the complaint is about, change the department yourself.</p>
          {error && <Notice>{error}</Notice>}
          <div className="flex gap-2">
            <Button data-testid="save-transcript" variant="primary" size="sm" busy={busy} disabled={busy || !text.trim()} onClick={() => void save()}>Save correction</Button>
            <Button variant="ghost" size="sm" onClick={() => setEditing(false)}>Cancel</Button>
          </div>
        </div>
      ) : (
        <Button variant="link" className="mt-1" onClick={() => { setText(ticket.transcript_corrected ?? ticket.original_text ?? ""); setEditing(true); }}>
          {ticket.transcript_corrected ? "Edit the correction" : "Correct the transcript"}
        </Button>
      )}
    </div>
  );
}

/** The morning briefing: today's counts as a paragraph, or as a plain list when the AI was not used. */
export function BriefingCard({ briefing, busy, onRefresh }: { briefing: Briefing | null; busy?: boolean; onRefresh?: () => void }) {
  return (
    <section className={`${CARD} p-4`} data-testid="briefing">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex flex-wrap items-center gap-2 text-base font-semibold">Daily briefing {briefing && <Source ai={briefing.ai_generated} model={briefing.model} />}</h2>
        {onRefresh && <Button size="sm" busy={busy} disabled={busy} onClick={onRefresh}>{briefing ? "Write it again" : "Write today's briefing"}</Button>}
      </div>
      {briefing ? (
        <>
          <p className="mt-2 max-w-5xl whitespace-pre-line break-words">{briefing.text}</p>
          <p className="mt-1.5 text-xs text-faint" title="From counts only. No complaint text was read.">
            {new Date(briefing.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · from counts only
            <span className="sr-only">. No complaint text was read.</span>
          </p>
        </>
      ) : (
        <p className="mt-2 text-sm text-muted">No briefing yet today.</p>
      )}
    </section>
  );
}

/** A suggested common cause for an incident. Always marked as a suggestion. */
export function BriefView({ brief }: { brief: IncidentBrief }) {
  return (
    <div className="mt-3 rounded-lg bg-raised p-3" data-testid="brief">
      <p className="flex flex-wrap items-center gap-2 font-medium">Brief <Source ai={brief.ai_generated} model={brief.model} /></p>
      <dl className="mt-2 space-y-1.5">
        <div><dt className="text-xs text-muted">Likely cause</dt><dd className="break-words">{brief.likely_cause}</dd></div>
        <div><dt className="text-xs text-muted">Area</dt><dd className="break-words">{brief.affected_area}</dd></div>
        <div><dt className="text-xs text-muted">Suggested next step</dt><dd className="break-words">{brief.suggested_action}</dd></div>
      </dl>
      <details className="mt-2 text-xs text-faint">
        <summary className="hover:text-ink">A suggestion to check, not a finding · {brief.tickets_read} reports read</summary>
        <p className="mt-1 break-words">Based on {brief.cited_ticket_ids.join(", ")} ({brief.tickets_read} reports read, personal details removed).</p>
      </details>
    </div>
  );
}

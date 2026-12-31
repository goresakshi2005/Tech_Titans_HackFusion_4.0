import { useEffect, useState } from "react";
import { api } from "../shared/api";
import { Sparkles } from "lucide-react";
import { Button, INPUT, Notice } from "../ui/kit";
import { review, type ActionBody, type Detail, type AlsoApplied } from "./api";
import ResolutionProof from "./ResolutionProof";
import { hasRunningDeadline, hoursPastDeadline } from "./simulateTime";

// Incident actions sit next to the incident itself, in TicketPanel.
type Kind = Exclude<ActionBody["action"], "confirm_incident" | "unlink_incident" | "correct_transcript" | "acknowledge_escalations" | "close_after_feedback">;

const PRIORITIES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

/** Which actions the ticket's status allows. The API enforces the same rules; this only hides dead buttons. */
export function available(status: string): Kind[] {
  switch (status) {
    case "SUBMITTED":
      return ["approve_assignment", "override_department", "escalate", "reject", "set_priority", "add_note"];
    case "UNDER_REVIEW":
      return ["approve_assignment", "override_department", "resolve", "escalate", "reject", "set_priority", "add_note"];
    case "ASSIGNED":
    case "IN_PROGRESS":
      return ["resolve", "override_department", "escalate", "reject", "set_priority", "add_note"];
    case "RESOLVED_PENDING_CONFIRMATION":
      return ["set_priority", "add_note"];
    case "REOPENED": // normally for a second only, until the dispute has been processed
      return ["override_department", "escalate", "add_note"];
    default:
      return ["add_note"];
  }
}

const LABEL: Record<Kind, string> = {
  approve_assignment: "Approve assignment",
  override_department: "Change department",
  resolve: "Propose resolution",
  escalate: "Escalate",
  reject: "Reject",
  set_priority: "Set priority",
  add_note: "Add note",
  close_unconfirmed: "Close: citizen did not answer",
};

const TEXT: Partial<Record<Kind, string>> = {
  resolve: "Resolution (shown to the citizen)",
  reject: "Reason (shown to the citizen)",
  escalate: "Reason (sent to the department, no names or phone numbers)",
  add_note: "Note (officers only)",
  close_unconfirmed: "Why it is being closed (kept in the audit log)",
};

type Props = { ticket: Detail; auth: string; onDone: () => Promise<void> };

/** Actions that reach every complaint of a confirmed incident. The API decides; this is for the note only. */
const SHARED: Kind[] = ["approve_assignment", "override_department", "resolve", "escalate", "set_priority", "reject", "close_unconfirmed"];

/** What an action did to the duplicates, in one or two sentences. */
export function sharedWords(also: AlsoApplied | null | undefined): string {
  if (!also || (!also.applied.length && !also.skipped.length)) return "";
  const done = also.applied.length ? `Also done for ${also.applied.length} other complaint${also.applied.length === 1 ? "" : "s"} of ${also.incident}: ${also.applied.join(", ")}.` : "";
  const left = also.skipped.length ? `Left as ${also.skipped.length === 1 ? "it is" : "they are"}: ${also.skipped.map((x) => `${x.ticket_id} (${x.why})`).join("; ")}.` : "";
  return [done, left].filter(Boolean).join(" ");
}

export default function Actions({ ticket, auth, onDone }: Props) {
  const [open, setOpen] = useState<Kind | null>(null);
  const [text, setText] = useState("");
  const [choice, setChoice] = useState("");
  const [departments, setDepartments] = useState<{ id: string; name: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [hint, setHint] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [draftNote, setDraftNote] = useState<string | null>(null);

  /** Asks for a draft and puts it in the box. Nothing reaches the citizen until the officer presses the button below. */
  async function draft() {
    setDrafting(true);
    setDraftNote(null);
    try {
      const d = await review.draftReply(auth, ticket.ticket_id, hint.trim());
      setText(d.text);
      setDraftNote(
        d.ai_generated ? "AI draft, in the citizen's language. Read and edit it: you are the one sending it."
          : d.reason === "protected" ? "A protected complaint is not sent to the AI for drafting. This is a fixed starting text."
          : d.reason === "check_failed" ? "The AI draft did not pass the checks, so this is a fixed starting text."
          : "The AI is not available, so this is a fixed starting text.",
      );
    } catch (e) {
      setDraftNote(e instanceof Error ? e.message : "No draft could be made.");
    }
    setDrafting(false);
  }

  useEffect(() => {
    api.departments().then((rows) => setDepartments(rows.map((d) => ({ id: String(d.department_id), name: String(d.department_name) }))), () => {});
  }, []);

  const actions = available(ticket.status).filter((kind) => kind !== "escalate" || ticket.sla.escalation_level < ticket.escalation_ladder.length);
  // Offered only once the citizen was reminded and has still not answered. The API checks the same thing.
  if (ticket.can_close_unconfirmed) actions.push("close_unconfirmed");
  // The status can change while a form is open (another officer, or the department).
  const current = open && actions.includes(open) ? open : null;
  const needsSummary = current === "approve_assignment" && ticket.needs_summary;
  const textLabel = needsSummary ? "Short summary for the department (no names or phone numbers)" : current && TEXT[current];
  const needsChoice = current === "override_department" || current === "set_priority";
  const ready = (!textLabel || text.trim()) && (!needsChoice || choice);

  const canComplete = ["ASSIGNED", "IN_PROGRESS"].includes(ticket.status);
  const canAge = hasRunningDeadline(ticket);
  const overdue = !!ticket.sla.due_at && Date.parse(ticket.sla.due_at) < Date.now();

  /** Demo only: the ticket is moved back in time (logged as a demo step), then the deadline check runs at once
   *  instead of at its next minute, so the escalation shows straight away. */
  const age = (hours: number) =>
    run(async () => {
      await review.backdate(auth, ticket.ticket_id, hours);
      const check = await review.runPredictor(auth);
      const days = hours % 24 ? `${hours} hours` : `${hours / 24} day${hours === 24 ? "" : "s"}`;
      return { warning: `Demo: this ticket now counts as filed ${days} earlier. ${check.escalated.includes(ticket.ticket_id) ? "The deadline check escalated it." : "The deadline check found nothing to escalate yet."}` };
    });

  /** Demo only: the time the citizen has had to answer is skipped, then the check runs. The citizen gets one
   *  reminder and an urgent case is flagged; nothing is closed (docs/DECISIONS.md #181). */
  const silent = ticket.awaiting_citizen && !ticket.awaiting_citizen.reminded ? ticket.awaiting_citizen : null;
  const staySilent = (hours: number) =>
    run(async () => {
      await review.backdate(auth, ticket.ticket_id, hours);
      const check = await review.runPredictor(auth);
      return { warning: check.reminded?.includes(ticket.ticket_id)
        ? "Demo: the citizen has not replied. One reminder was sent; an urgent case is also flagged for an officer. Silence is not agreement, so the complaint stays open."
        : "Demo: the check ran and sent no reminder." };
    });

  function start(kind: Kind) {
    setOpen(kind);
    setText("");
    setChoice("");
    setMessage(null);
    setHint("");
    setDraftNote(null);
  }

  async function run(task: () => Promise<{ warning?: string | null }>) {
    setBusy(true);
    setMessage(null);
    try {
      const { warning } = await task();
      setMessage(warning ?? null);
      setOpen(null);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "The action failed.");
    }
    await onDone();
    setBusy(false);
  }

  function submit() {
    if (!current) return;
    const body: ActionBody = { action: current };
    if (current === "override_department") body.department_id = choice;
    if (current === "set_priority") body.priority = choice;
    if (current === "resolve") body.resolution_text = text.trim();
    else if (textLabel) body.note = text.trim();
    void run(async () => {
      const done = await review.act(auth, ticket.ticket_id, body);
      return { warning: [done.warning, sharedWords(done.also_applied)].filter(Boolean).join(" ") || null };
    });
  }

  return (
    <div className="text-sm">
      <div className="flex flex-wrap gap-2">
        {actions.map((kind, i) => (
          <Button key={kind} size={i === 0 ? "md" : "sm"} variant={i === 0 ? "accent" : "secondary"} disabled={busy} selected={current === kind} aria-pressed={current === kind} onClick={() => start(kind)}
            className={i === 0 ? "" : `self-center !border-line ${kind === "reject" && current !== kind ? "!text-danger-text" : ""}`}>
            {LABEL[kind]}
          </Button>
        ))}
      </div>
      <div className="empty:hidden">
        {ticket.demo_mode && (canComplete || canAge || silent) && (
          <span className="mt-3 inline-flex flex-wrap items-center gap-1 rounded-lg border border-dashed border-line-strong py-0.5 pl-2.5 pr-0.5" title="Shown in demo mode only. These stand in for time passing and for the department's own reports.">
            <span className="mr-1 text-xs font-semibold uppercase tracking-wide text-info-text">Demo tools</span>
            {canAge && (
              <>
                <Button data-testid="simulate-day" size="sm" variant="ghost" disabled={busy} onClick={() => void age(24)} className="!text-info-text"
                  title="Moves this ticket's filing time back by one day, then runs the deadline check">
                  Simulate time: +1 day
                </Button>
                <Button data-testid="simulate-deadline" size="sm" variant="ghost" disabled={busy} className="!text-info-text"
                  onClick={() => void age(hoursPastDeadline(ticket.sla, Date.now()))}
                  title="Moves this ticket back in time until the deadline that counts now has passed, then runs the deadline check">
                  {ticket.sla.escalation_level > 0 && ticket.sla.level_due_at ? `Skip past the ${(ticket.sla.escalation_level_name ?? "level").toLowerCase()}'s deadline` : overdue ? "Run the deadline check" : "Skip past the deadline"}
                </Button>
              </>
            )}
            {silent && (
              <Button data-testid="simulate-silence" size="sm" variant="ghost" disabled={busy} className="!text-info-text"
                onClick={() => void staySilent(silent.remind_after_hours + 1)}
                title="Skips the time the citizen has to answer, then runs the check that sends the reminder">
                Citizen does not reply
              </Button>
            )}
            {canComplete && (
              <Button
                data-testid="simulate"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => void run(() => review.simulateComplete(auth, ticket.ticket_id).then(() => ({})))}
                className="!text-info-text"
              >
                Department completes work
              </Button>
            )}
          </span>
        )}
      </div>
      {message && <Notice tone="warn" className="mt-3">{message}</Notice>}
      {current && (
        <div className="mt-3 max-w-xl animate-rise space-y-3 rounded-xl border border-line bg-surface p-4">
          {current === "approve_assignment" && (
            <p>
              Assign to <strong>{ticket.department?.name ?? "no department yet: use Change department first"}</strong> and send a mock work order.
            </p>
          )}
          {needsChoice && (
            <label className="block font-medium text-muted">
              {current === "set_priority" ? "Priority" : "New department (you approve it afterwards)"}
              <select className={INPUT} value={choice} onChange={(e) => setChoice(e.target.value)}>
                <option value="">Choose…</option>
                {current === "set_priority"
                  ? PRIORITIES.map((p) => <option key={p}>{p}</option>)
                  : departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
          )}
          {current === "resolve" && <ResolutionProof ticket={ticket} auth={auth} onDone={onDone} />}
          {current === "resolve" && (
            <div className="rounded-lg bg-raised p-3" data-testid="draft-box">
              <label className="block font-medium text-muted">
                What was done, in a few words (for a draft)
                <input className={INPUT} maxLength={500} value={hint} onChange={(e) => setHint(e.target.value)} placeholder="e.g. pothole filled, road reopened" />
              </label>
              <Button data-testid="draft" size="sm" className="mt-2" busy={drafting} disabled={drafting || hint.trim().length < 3} onClick={() => void draft()}>
                <Sparkles className="size-3.5" aria-hidden />{drafting ? "Drafting…" : "Draft with AI"}
              </Button>
              {draftNote && <p role="status" className="mt-2 text-xs text-muted">{draftNote}</p>}
            </div>
          )}
          {textLabel && (
            <label className="block font-medium text-muted">
              {textLabel}
              <textarea className={INPUT} rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
          )}
          {current && SHARED.includes(current) && ticket.incident && ticket.incident.count > 1 && (
            <p data-testid="shared-note" className="rounded-lg bg-brand-soft px-3 py-2 text-brand-text">
              {ticket.incident.shares_actions
                ? current === "reject"
                  ? `This rejects all ${ticket.incident.count} complaints of ${ticket.incident.id}, and every one of those citizens is told. If only this complaint should be rejected, take it out of the group first.`
                  : `This is one of ${ticket.incident.count} complaints about the same problem (${ticket.incident.id}). What you do here is done for the others too. Each citizen still answers for their own complaint.`
                : "Protected complaints are handled one by one: this applies to this complaint only."}
              {ticket.incident.shares_actions && (
                <>
                  {" "}
                  <button type="button" data-testid="leave-group" className="font-medium underline underline-offset-2 hover:no-underline" disabled={busy}
                    onClick={() => void review.act(auth, ticket.ticket_id, { action: "unlink_incident" }).then(onDone, (e) => setMessage(e instanceof Error ? e.message : "Could not take it out of the group."))}>
                    Not the same problem? Take this complaint out of the group.
                  </button>
                </>
              )}
            </p>
          )}
          <div className="flex gap-2">
            <Button
              data-testid="submit-action"
              variant={current === "reject" ? "danger" : "primary"}
              busy={busy}
              disabled={busy || !ready || (current === "approve_assignment" && !ticket.department) || (current === "resolve" && !!ticket.resolution_proof?.missing)}
              onClick={submit}
            >
              {busy ? "Working…" : LABEL[current]}
            </Button>
            <Button variant="ghost" onClick={() => setOpen(null)}>Cancel</Button>
          </div>
        </div>
      )}
    </div>
  );
}

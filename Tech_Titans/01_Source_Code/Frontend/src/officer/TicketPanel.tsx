import { CircleCheck, Info, Scale } from "lucide-react";
import { useState, type ReactNode } from "react";
import Drawer, { Tabs } from "../ui/Drawer";
import { Badge, Button, Notice, SectionTitle } from "../ui/kit";
import { ActorIcon, ConfidenceMeter, label, PriorityChip, RouteChip, RuleChip, StatusPill, TraceAnchor } from "../ui/status";
import Actions from "./Actions";
import FeedbackCard from "./FeedbackCard";
import { review, type Contact, type Detail } from "./api";
import Evidence from "./Evidence";
import { Ladder, MoodBadge, Transcript } from "./Help";
import OfficerPhotos from "./OfficerPhotos";
import { WorkOrderBadge } from "./WorkOrders";
import Pipeline, { type PipelineItem } from "../ui/Pipeline";
import BlockedRequests from "./BlockedRequests";
import { Picture } from "./board";
import Tasks from "./Tasks";
import TimeTravel from "./TimeTravel";

const contact = (c: Contact) => [c.display_name, c.phone, c.email].filter(Boolean).join(", ") || "no contact details given";

type Props = { ticket: Detail; auth: string; onClose: () => void; onDone: () => Promise<void> };
type Tab = "summary" | "evidence" | "activity";

const share = (value: number) => `${Math.round(value * 100)}%`;

/** Why the confidence is what it is. The value used is the lower of the model's number and the combined one. */
function Signals({ s }: { s: NonNullable<Detail["confidence_signals"]> }) {
  const parts: [string, string, string][] = [
    ["Model's own estimate", share(s.model), "What the AI said about itself"],
    ["Lead over runner-up", share(s.margin), "How far ahead of the next best category"],
    ["Similar past cases agree", s.neighbours === null ? "no history" : share(s.neighbours), "Share of the nearest past cases filed under this category"],
    ["Complaint complete", share(s.complete), "Fewer missing details, more certainty"],
  ];
  return (
    <dl className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4" data-testid="confidence-signals">
      {parts.map(([name, value, title]) => (
        <div key={name} title={title} className="rounded-lg bg-raised px-3 py-2">
          <dt className="text-xs text-muted">{name}</dt>
          <dd className="font-semibold tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const STEP_NAME = { understand: "Understand the complaint", policy: "Check policy", recall: "Recall similar cases", duplicates: "Look for duplicates", act: "Act" } as const;

/** The same steps the citizen saw, with the reasons only an officer may read. */
const pipeline = (ticket: Detail): PipelineItem[] =>
  ticket.progress.steps.map((s) => ({
    key: s.key, state: s.state, ok: s.ok, rules: s.rules, title: STEP_NAME[s.key], detail: s.reason,
    meta: s.ts ? `${new Date(s.ts).toLocaleTimeString("en-IN")}${s.confidence != null ? ` · confidence ${Math.round(s.confidence * 100)}%` : ""}` : undefined,
  }));

const MOOD_FLAGGED = new Set(["distressed", "angry"]);

const Block = ({ children }: { children: ReactNode }) => <div className="rounded-xl border border-line bg-surface p-4">{children}</div>;

/** A few facts side by side, each a small label over its value, divided by hairlines. */
export function Facts({ items, className = "" }: { items: [label: string, value: ReactNode, tone?: "danger"][]; className?: string }) {
  return (
    <dl className={`grid gap-px overflow-hidden rounded-lg border border-line bg-line ${className}`} style={{ gridTemplateColumns: `repeat(${items.length}, minmax(0, 1fr))` }}>
      {items.map(([name, value, tone]) => (
        <div key={name} className="min-w-0 bg-surface px-3 py-2">
          <dt className="text-xs text-muted">{name}</dt>
          <dd className={`break-words font-semibold ${tone === "danger" ? "text-danger-text" : ""}`}>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** One ticket, opened over the queue: what it says, why it was routed this way, and what the officer can do. */
/** "I have seen these alerts." It changes nothing else: the level stays and the ticket still rises when it is due. */
function Acknowledge({ ticket, auth, onDone }: { ticket: Detail; auth: string; onDone: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const unseen = ticket.escalations.filter((e) => !e.acknowledged).length;
  if (unseen === 0) return null;
  async function acknowledge() {
    setBusy(true);
    setFailed(false);
    try {
      await review.act(auth, ticket.ticket_id, { action: "acknowledge_escalations" });
    } catch {
      setFailed(true);
    }
    await onDone();
    setBusy(false);
  }
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button size="sm" data-testid="acknowledge" busy={busy} disabled={busy} onClick={() => void acknowledge()}
        title="Marks the alerts as seen. The escalation level and the deadline do not change.">
        Acknowledge {unseen === 1 ? "this alert" : `${unseen} alerts`}
      </Button>
      {failed && <span className="text-sm text-danger-text">Could not acknowledge. Try again.</span>}
    </div>
  );
}

/** The first thing in the panel: what is proposed, why it is the officer's to decide, and the buttons. */
function Decision({ ticket, children }: { ticket: Detail; children: ReactNode }) {
  const undecided = ticket.status === "UNDER_REVIEW" || ticket.status === "SUBMITTED";
  const byAi = ticket.classification?.by === "AI_SYSTEM";
  const headline = ticket.assignee ? `Assigned to ${ticket.assignee}`
    : !undecided ? label(ticket.status)
    : ticket.department ? `${byAi ? "The AI suggests" : "Proposed"}: send to ${ticket.department.name}`
    : "No department proposed: you choose";
  const dueAt = ticket.sla.due_at ? new Date(ticket.sla.due_at) : null;
  const due = dueAt ? dueAt.toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : null;
  const late = dueAt !== null && dueAt.getTime() < Date.now() && !["CLOSED", "REJECTED", "RESOLVED_PENDING_CONFIRMATION"].includes(ticket.status);
  const facts: [string, ReactNode, "danger"?][] = [["Priority", label(ticket.priority_label)]];
  if (ticket.confidence !== null && byAi) facts.push(["AI confidence", `${Math.round(ticket.confidence * 100)}%`]);
  facts.push(late ? ["Deadline", `Overdue, was due ${due}`, "danger"] : ["Deadline", due ? `Due ${due}` : "No due date"]);
  const Icon = undecided ? Scale : CircleCheck;
  return (
    <section data-testid="decision" className="mb-5 rounded-xl border border-line bg-surface p-4 text-sm shadow-card">
      <div className="flex items-start gap-3">
        <span className={`grid size-10 shrink-0 place-items-center rounded-xl ${undecided ? "bg-accent-soft text-accent-text" : "bg-brand-soft text-brand-text"}`}><Icon className="size-5" aria-hidden /></span>
        <div className="min-w-0">
          <h3 className="text-xs font-bold uppercase tracking-widest text-accent-text">{undecided ? "Your decision" : "Where it stands"}</h3>
          <p className="mt-0.5 break-words text-lg font-semibold text-ink">{headline}</p>
        </div>
      </div>
      <Facts items={facts} className="mt-3" />
      {ticket.gate_reason_text && (
        <p className="mt-3 flex gap-2 break-words rounded-lg bg-raised px-3 py-2.5">
          <Info className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
          <span><strong className="font-semibold">{ticket.route === "human" ? "Why it came to you" : "Why it went straight through"}:</strong> {ticket.gate_reason_text}</span>
        </p>
      )}
      <div className="mt-4 border-t border-line pt-4">{children}</div>
    </section>
  );
}

const EVIDENCE = { before_after: "Before and after photos", officer_note: "A work note from the officer" } as const;
const said = (v: string | number | boolean) => (typeof v === "boolean" ? (v ? "Yes" : "No") : String(v));

/** What the active policy says about this ticket: its version, the proof asked for, and the extra questions. */
function PolicyBlock({ policy }: { policy: NonNullable<Detail["policy"]> }) {
  const behind = policy.version !== null && policy.version !== policy.active_version;
  return (
    <Block>
      <div className="flex flex-wrap items-center gap-2" data-testid="ticket-policy">
        <SectionTitle>Policy</SectionTitle>
        <Badge tone="brand" title="The policy version this ticket was last checked against">{policy.version ?? policy.active_version}</Badge>
        {policy.local_rule && <Badge tone="info" title="A local rule for this category in this taluka sets the department and the days">local rule</Badge>}
        {behind && <Badge tone="warn" title="A finished complaint is not changed by a later update">active now: {policy.active_version}</Badge>}
      </div>
      <Facts className="mt-2 [&_dd]:font-normal" items={[
        ["Proof asked for a resolution", policy.evidence_mode ? EVIDENCE[policy.evidence_mode] : "The original evidence rules"],
        ["Hours allowed after an escalation", `Supervisor ${policy.escalation_hours[0]} h, senior officer ${policy.escalation_hours[1]} h`],
      ]} />
      {policy.questions.length > 0 && (
        <div className="mt-3" data-testid="ticket-questions">
          <p className="font-medium">Asked of the citizen, not answered yet</p>
          <ul className="mt-1 list-disc pl-5 text-muted">
            {policy.questions.map((q) => <li key={q.field_id}>{q.prompt}{q.problem === "invalid" && <span className="text-warn-text"> (the earlier answer no longer fits the rules)</span>}</li>)}
          </ul>
          <p className="mt-1 text-xs text-faint">The complaint is not held back while these are open.</p>
        </div>
      )}
      {policy.answers.length > 0 && (
        <dl className="mt-3 grid gap-x-4 gap-y-1 sm:grid-cols-[auto_1fr]" data-testid="ticket-answers">
          {policy.answers.map((a) => <div key={a.field_id} className="contents"><dt className="text-muted">{a.prompt}</dt><dd className="break-words font-medium">{said(a.value)}</dd></div>)}
        </dl>
      )}
    </Block>
  );
}

export default function TicketPanel({ ticket, auth, onClose, onDone }: Props) {
  const [tab, setTab] = useState<Tab>("summary");
  const [showOriginal, setShowOriginal] = useState(false);
  const [revealed, setRevealed] = useState<Contact | null>(null);
  const [failed, setFailed] = useState(false);
  const [moment, setMoment] = useState<number | null>(null); // null follows the newest row
  const at = Math.min(moment ?? Infinity, ticket.audit.length - 1);
  const c = ticket.citizen;
  const k = ticket.classification;
  const terms = ticket.priority_terms;

  async function reveal() {
    try {
      setRevealed(await review.revealContact(auth, ticket.ticket_id));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }

  const header = (
    <>
      <div className="flex items-center gap-3.5">
        <Picture text={`${ticket.category?.name ?? ""} ${ticket.category?.subcategory ?? ""}`} priority={ticket.priority_label} />
        <div className="min-w-0">
          <h2 className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <span className="text-lg font-semibold">{ticket.category ? ticket.category.subcategory : "Not classified"}</span>
            <StatusPill status={ticket.status} />
            <PriorityChip priority={ticket.priority_label} score={ticket.priority_score} />
            <RouteChip route={ticket.route} />
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            <span className="font-mono text-[0.8125rem] text-ink">{ticket.ticket_id}</span> · {[ticket.locality, ticket.taluka].filter(Boolean).join(", ") || "place unknown"}
          </p>
        </div>
      </div>
    </>
  );

  return (
    <Drawer title={ticket.ticket_id} header={header} onClose={onClose}>
      <Decision ticket={ticket}><Actions ticket={ticket} auth={auth} onDone={onDone} /></Decision>
      <Tabs tabs={[["summary", "Summary"], ["evidence", "Evidence"], ["activity", `Activity (${ticket.audit.length})`]]} value={tab} onChange={setTab} />
      {tab === "summary" && (
        <div className="mt-4 space-y-4 text-sm">
          <Block>
            <div className="flex flex-wrap items-center gap-2">
              <SectionTitle>Summary</SectionTitle>
              {!ticket.needs_summary && <Badge tone="violet" title="AI-generated, may contain mistakes">AI-generated</Badge>}
            </div>
            <p className="mt-1.5 break-words text-base leading-relaxed">{ticket.summary}</p>
            {ticket.original_text === null ? (
              <p className="mt-2 text-muted">Original text hidden: this category protects the citizen's identity.</p>
            ) : (
              <div className="mt-2">
                <Button variant="link" onClick={() => setShowOriginal((v) => !v)}>{showOriginal ? "Hide" : "Show"} original text</Button>
                {showOriginal && <p className="mt-1 whitespace-pre-wrap break-words rounded-lg bg-raised p-3">{ticket.original_text}</p>}
              </div>
            )}
            {ticket.citizen_erased && <Notice tone="info" role="note" className="mt-3" data-testid="citizen-erased">The citizen asked for their personal details to be erased. Their words, contact details, photos and position are gone; the complaint is still to be handled.</Notice>}
            <Facts className="mt-3 [&_dd]:font-normal" items={[
              ["Citizen", <>
                {typeof c !== "string" ? contact(c) : revealed ? contact(revealed) : c}
                {ticket.can_reveal_contact && !revealed && (
                  <Button data-testid="reveal" variant="link" className="ml-2" onClick={() => void reveal()}>Reveal contact (this is logged)</Button>
                )}
              </>],
              ["Mood", ticket.needs_summary ? "not assessed" : MOOD_FLAGGED.has(ticket.sentiment) ? <MoodBadge sentiment={ticket.sentiment} /> : ticket.sentiment],
              ["Urgency", ticket.urgency],
            ]} />
            {failed && <Notice className="mt-2">The contact details could not be opened.</Notice>}
            <Transcript ticket={ticket} auth={auth} onDone={onDone} />
          </Block>
          {ticket.policy && <PolicyBlock policy={ticket.policy} />}

          <BlockedRequests blocked={ticket.blocked_requests} />
          {ticket.repeat_of && (
            <Notice tone="warn" role="note">Reported again: the same problem in the same place was closed as <strong className="font-mono">{ticket.repeat_of}</strong>. The earlier fix may not have held.</Notice>
          )}
          {ticket.out_of_scope_suspected && !ticket.category && (
            <Notice tone="warn" role="note">
              The AI found no category that fits, so this may be outside what this office handles. You decide.
              {k && k.nearest_departments.length > 0 && <> Closest departments by description (a weak hint): {k.nearest_departments.map((d) => d.department).join(", ")}.</>}
            </Notice>
          )}
          {k?.suggested_category && !ticket.category && (
            <Notice tone="info" role="note" data-testid="suggested-category">
              The AI could not classify this complaint. The {k.suggested_category.of} most similar past cases point to{" "}
              <strong>{k.suggested_category.subcategory}</strong> ({k.suggested_category.votes} of {k.suggested_category.of}), handled by{" "}
              <strong>{k.suggested_category.department}</strong>
              {k.suggested_category.sensitive && <> (a sensitive category)</>}. This is a hint from old cases, not a decision: read the complaint and choose.
            </Notice>
          )}
          <FeedbackCard ticket={ticket} auth={auth} onDone={onDone} />
          {(ticket.disputes.length > 0 || ticket.escalations.length > 0) && (
            <div className="space-y-2">
              {ticket.disputes.map((d) => (
                <Notice key={d.ts} tone="warn" role="note" className="break-words">The citizen disputed the fix ({new Date(d.ts).toLocaleString("en-IN")}): {d.reason}</Notice>
              ))}
              {ticket.escalations.map((e) => (
                <Notice key={e.id} role="note" className={`break-words ${e.acknowledged ? "!bg-raised !text-ink" : ""}`} data-acknowledged={e.acknowledged}>
                  {e.kind === "recurrence" ? "Hotspot" : e.kind === "intervention" ? "Flagged for human intervention" : e.kind === "no_reply" ? "No reply from the citizen" : e.kind === "handoff_loop" ? "Hand-off loop stopped" : e.kind === "evidence_review" ? "Repair photo needs review" : `Escalation level ${e.level}`}
                  {" "}({new Date(e.ts).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}): {e.reason}
                  {e.owner && e.kind !== "recurrence" && e.kind !== "no_reply" && <span className="block text-xs">Now with: {e.owner}{e.next_deadline && <> · must act by {new Date(e.next_deadline).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</>}</span>}
                  {e.acknowledged && <span className="ml-2 whitespace-nowrap text-xs font-medium text-muted">Seen by an officer</span>}
                </Notice>
              ))}
              <Acknowledge ticket={ticket} auth={auth} onDone={onDone} />
            </div>
          )}
          {ticket.sla.escalation_level > 0 && <Ladder ticket={ticket} />}

          {/* The proof comes before the paperwork: a resolution needs it (docs/DECISIONS.md #189). */}
          <OfficerPhotos ticket={ticket} auth={auth} onDone={onDone} />

          <Block>
              <SectionTitle>Routing</SectionTitle>
              <p className="mt-1">{ticket.assignee ? `Assigned to: ${ticket.assignee}` : `Proposed department: ${ticket.department?.name ?? "none"}`}</p>
              <Notices sent={ticket.webhooks} />
              {ticket.work_orders.map((w) => (
                <p key={w.id} className="mt-1" data-testid="ticket-work-order">
                  Work order <span className="font-mono">{w.number}</span>: <WorkOrderBadge status={w.status} />
                  {w.note && <span className="block break-words text-muted">{w.note}</span>}
                </p>
              ))}
              {ticket.resolution_text && (
                <p className="mt-2 break-words">{["RESOLVED_PENDING_CONFIRMATION", "CLOSED"].includes(ticket.status) ? "Resolution" : "Disputed resolution"}: {ticket.resolution_text}</p>
              )}
              {ticket.trace_url && <p className="mt-2">Public decision trace: <TraceAnchor url={ticket.trace_url} label={`Trace of ${ticket.ticket_id}`} /></p>}
          </Block>

          <Tasks ticket={ticket} auth={auth} onDone={onDone} />

          {/* How the system got here. Folded: the decision above is what the officer came for. */}
          <details className="rounded-xl border border-line" data-testid="how">
            <summary className="px-4 py-3 font-semibold">How this was classified and prioritised</summary>
            <div className="space-y-4 px-4 pb-4">
            <Block>
              <SectionTitle>Priority: {ticket.priority_label} <span className="font-normal text-faint">score {ticket.priority_score}</span></SectionTitle>
              <dl className="mt-2 grid grid-cols-2 gap-2">
                {([["Severity", terms.severity], ["Urgency", terms.urgency], ["Area affected", terms.scope], ["People reporting", terms.people_reporting]] as const).map(([name, value]) => (
                  <div key={name} className="rounded-lg bg-raised px-3 py-2">
                    <dt className="text-xs text-muted">{name}</dt>
                    <dd className="font-semibold tabular-nums">+{value}</dd>
                  </div>
                ))}
              </dl>
            </Block>

          <Block>
            <SectionTitle>Category: {ticket.category ? `${ticket.category.subcategory} (${ticket.category.id})` : "not classified"}</SectionTitle>
            {ticket.confidence !== null && k?.by === "AI_SYSTEM" && (
              <p className="mt-1 flex items-center gap-2 text-muted" title="An estimate">AI confidence <ConfidenceMeter value={ticket.confidence} /></p>
            )}
            {ticket.confidence_signals && k?.by === "AI_SYSTEM" && <Signals s={ticket.confidence_signals} />}
            {k && <p className="mt-2 break-words">{k.rationale}</p>}
            {k && k.alternatives.length > 0 && (
              <p className="mt-1 text-muted">Also considered: {k.alternatives.map((a) => `${a.subcategory ?? a.category_id} (${Math.round(a.confidence * 100)}%)`).join(", ")}</p>
            )}
          </Block>

          <Block>
            <SectionTitle>Policy rules applied</SectionTitle>
            <ul className="mt-2 space-y-2">
              {ticket.rules.map((r) => (
                <li key={r.id} className="flex flex-wrap items-baseline gap-2"><RuleChip id={r.id} /> <span>{r.meaning}</span></li>
              ))}
            </ul>
          </Block>
            </div>
          </details>
        </div>
      )}
      {tab === "evidence" && <Evidence ticket={ticket} auth={auth} onDone={onDone} />}
      {tab === "activity" && (
        <div className="mt-4 space-y-4">
        <Block>
          <SectionTitle note={ticket.progress.entry === "dispute" ? "(the run after the dispute)" : undefined}>What the agents did</SectionTitle>
          <div className="mt-3"><Pipeline items={pipeline(ticket)} /></div>
        </Block>
        <TimeTravel ticket={ticket} at={at} onChange={(i) => setMoment(i === ticket.audit.length - 1 ? null : i)} />
        <ol className="space-y-4 border-l-2 border-line pl-4 text-sm">
          {ticket.audit.map((a, i) => (
            <li key={a.audit_id} className={`relative transition-opacity ${i > at ? "opacity-35" : ""}`}>
              <span className="absolute -left-[1.4rem] top-1 size-2.5 rounded-full bg-brand ring-4 ring-surface" aria-hidden />
              <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-faint">
                <ActorIcon actor={a.actor_type} /> {new Date(a.ts).toLocaleString("en-IN")} · {label(a.actor_type)} · {label(a.action)}
                {a.confidence !== null && ` · ${Math.round(a.confidence * 100)}%`}
              </p>
              <p className="break-words">{a.reason}</p>
            </li>
          ))}
        </ol>
        </div>
      )}
    </Drawer>
  );
}

/** The notices sent to departments, as one line. The single deliveries open on request; a failed one is always said. */
export function Notices({ sent }: { sent: Detail["webhooks"] }) {
  if (sent.length === 0) return null;
  const ok = (w: Detail["webhooks"][number]) => w.response_code !== null && w.response_code < 300;
  const failed = sent.filter((w) => !ok(w)).length;
  return (
    <details className="mt-1 text-muted" data-testid="notices">
      <summary className="cursor-pointer">
        {sent.length} {sent.length === 1 ? "notice" : "notices"} sent to departments{failed ? <span className="font-semibold text-danger-text">, {failed} failed</span> : ", all delivered"}
      </summary>
      <ul className="mt-1 space-y-0.5 pl-4 text-xs">
        {sent.map((w) => <li key={w.id}>Mock {label(w.kind)} <span className="font-mono">{w.mock_webhook_id}</span>: {ok(w) ? "delivered" : `failed (${w.response_code ?? "no answer"})`}</li>)}
      </ul>
    </details>
  );
}

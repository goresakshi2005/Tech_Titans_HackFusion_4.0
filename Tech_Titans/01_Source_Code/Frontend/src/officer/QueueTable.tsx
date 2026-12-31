import { ArrowRight, ChevronDown, ChevronRight, Construction, Droplet, FileText, HeartPulse, IndianRupee, Layers, Lightbulb, ShieldAlert, Trash2, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { Badge, CARD, EmptyState, Pager, usePaged } from "../ui/kit";
import { StatusPill } from "../ui/status";
import type { Packet } from "./api";
import { age, groupRows, isWaiting, kindOf, timeLeft, worst, type Kind, type Row } from "./queueView";

// The review queue as a short list: what the complaint is, who has it, where it stands and how much time is left.
// Confidence, lane, rule and mood are not repeated here; they are on the ticket itself (docs/DECISIONS.md #178).

type Props = { tickets: Packet[]; selected: string | null; onSelect: (id: string) => void; now?: number };

export const ICON: Record<Kind, LucideIcon> = { safety: ShieldAlert, water: Droplet, road: Construction, light: Lightbulb, waste: Trash2, money: IndianRupee, health: HeartPulse, other: FileText };
export const TINT: Record<Packet["priority_label"], string> = {
  CRITICAL: "bg-danger-soft text-danger-text",
  HIGH: "bg-warn-soft text-warn-text",
  MEDIUM: "bg-brand-soft text-brand-text",
  LOW: "bg-raised text-muted",
};
const BAR = { late: "bg-danger", soon: "bg-saffron", ok: "bg-flag-green", none: "" };
const GRID = "lg:grid lg:grid-cols-[minmax(0,1fr)_15rem_9.5rem_12rem_7.5rem] lg:items-center";
const CELL = "px-4 py-1 lg:py-3";

const place = (p: Packet) => [p.locality, p.taluka].filter(Boolean).join(", ") || "Place unknown";

function Time({ ticket, now }: { ticket: Packet; now: number }) {
  const t = timeLeft(ticket, now);
  return (
    <div className={CELL} data-testid="time-left" data-tone={t.tone}>
      <span className={`block text-sm font-semibold ${t.tone === "late" ? "text-danger-text" : ""}`}>{t.title}</span>
      {t.used !== null && (
        <span className="my-1 block h-1.5 w-36 overflow-hidden rounded-full bg-raised" aria-hidden>
          <span className={`block h-full rounded-full ${BAR[t.tone]}`} style={{ width: `${Math.round(t.used * 100)}%` }} />
        </span>
      )}
      {t.note && <span className="block text-xs text-muted">{t.note}</span>}
    </div>
  );
}

function Action({ decide, onClick, label }: { decide: boolean; onClick: () => void; label: string }) {
  const look = decide ? "bg-accent text-on-accent shadow-sm hover:bg-accent-hover" : "border border-line-strong bg-surface text-brand-text hover:bg-raised";
  return (
    <div className={`${CELL} lg:pr-5 lg:text-right`}>
      <button type="button" aria-label={label} className={`inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3.5 text-sm font-semibold transition-colors ${look}`} onClick={(e) => { e.stopPropagation(); onClick(); }}>
        {decide ? "Decide" : "Open"}
        {decide && <ArrowRight className="size-3.5" aria-hidden />}
      </button>
    </div>
  );
}

function Picture({ ticket }: { ticket: Packet }) {
  const Icon = ICON[kindOf(ticket)];
  return (
    <span className={`grid size-10 shrink-0 place-items-center rounded-xl ${TINT[ticket.priority_label]}`} title={`Priority: ${ticket.priority_label.toLowerCase()}`}>
      <Icon className="size-5" aria-hidden />
      <span className="sr-only">Priority: {ticket.priority_label.toLowerCase()}</span>
    </span>
  );
}

function Flags({ ticket }: { ticket: Packet }) {
  return (
    <>
      {ticket.repeat_of && <Badge tone="orange" title={`The same problem was closed as ${ticket.repeat_of}`}>reported again</Badge>}
      {ticket.out_of_scope_suspected && !ticket.category && <Badge tone="warn" title="The AI found no category that fits">maybe out of scope</Badge>}
      {ticket.details_needed?.length > 0 && <Badge tone="info" title={`The active policy asks the citizen for: ${ticket.details_needed.join(", ")}. The complaint is not held back.`}>details asked</Badge>}
    </>
  );
}

function One({ ticket, selected, onSelect, now, inside }: { ticket: Packet; selected: boolean; onSelect: (id: string) => void; now: number; inside?: boolean }) {
  return (
    <li
      data-testid="queue-row"
      data-ticket={ticket.ticket_id}
      onClick={() => onSelect(ticket.ticket_id)}
      className={`${GRID} cursor-pointer border-t border-line py-2 transition-colors lg:py-0 ${selected ? "bg-brand-soft" : inside ? "bg-raised/50 hover:bg-raised" : "hover:bg-raised"}`}
    >
      <div className={`${CELL} flex items-center gap-3.5 ${inside ? "lg:pl-12" : ""}`}>
        {!inside && <Picture ticket={ticket} />}
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
            {ticket.category ? ticket.category.subcategory : <span className="font-normal text-faint">Not classified</span>}
            <Flags ticket={ticket} />
          </p>
          <p className="mt-0.5 text-sm text-muted">
            <span className="font-mono text-[0.8125rem] text-ink">{ticket.ticket_id}</span> · {place(ticket)} · filed {age(ticket.created_at, now)}{ticket.input_mode === "voice" && " · spoken"}
          </p>
        </div>
      </div>
      <div className={`${CELL} text-sm text-muted`}>{ticket.department?.name ?? <span className="text-faint">No department yet</span>}</div>
      <div className={CELL}><StatusPill status={ticket.status} /></div>
      <Time ticket={ticket} now={now} />
      <Action decide={isWaiting(ticket)} onClick={() => onSelect(ticket.ticket_id)} label={`${isWaiting(ticket) ? "Decide" : "Open"} ${ticket.ticket_id}`} />
    </li>
  );
}

function Group({ row, selected, onSelect, now }: { row: Extract<Row, { kind: "group" }>; selected: string | null; onSelect: (id: string) => void; now: number }) {
  const holdsSelected = row.tickets.some((p) => p.ticket_id === selected);
  const [open, setOpen] = useState(holdsSelected);
  const first = row.tickets[0];
  const oldest = row.tickets.reduce((a, b) => (a.created_at < b.created_at ? a : b));
  const next = row.tickets.find(isWaiting);
  const total = first.incident!.count;
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <>
      <li
        data-testid="queue-group"
        data-incident={row.id}
        onClick={() => setOpen(!open)}
        className={`${GRID} cursor-pointer border-t border-line py-2 transition-colors lg:py-0 ${holdsSelected && !open ? "bg-brand-soft" : "hover:bg-raised"}`}
      >
        <div className={`${CELL} flex items-center gap-3.5`}>
          <Picture ticket={first} />
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
              {first.category ? first.category.subcategory : first.incident!.title}
              <button
                type="button"
                aria-expanded={open}
                className="inline-flex items-center gap-1 rounded-full bg-brand-soft px-2.5 py-0.5 text-xs font-semibold text-brand-text hover:underline"
                title={`${first.incident!.title}: one incident`}
                onClick={(e) => { e.stopPropagation(); setOpen(!open); }}
              >
                <Layers className="size-3" aria-hidden />
                {total} complaints
                <Chevron className="size-3" aria-hidden />
              </button>
            </p>
            <p className="mt-0.5 text-sm text-muted">
              <span className="font-mono text-[0.8125rem] text-ink" data-testid="queue-incident-id">{row.id}</span> · {place(first)} · first filed {age(oldest.created_at, now)}{row.tickets.length < total && ` · ${row.tickets.length} of them in this list`}
            </p>
          </div>
        </div>
        <div className={`${CELL} text-sm text-muted`}>{first.department?.name ?? <span className="text-faint">No department yet</span>}</div>
        <div className={CELL}><StatusPill status={(next ?? first).status} /></div>
        <Time ticket={worst(row.tickets)} now={now} />
        <Action decide={Boolean(next)} onClick={() => onSelect((next ?? first).ticket_id)} label={`${next ? "Decide" : "Open"} ${(next ?? first).ticket_id}, the first of this incident`} />
      </li>
      {open && row.tickets.map((p) => <One key={p.ticket_id} ticket={p} selected={selected === p.ticket_id} onSelect={onSelect} now={now} inside />)}
    </>
  );
}

/** Rows arrive already sorted by the API. A click on a row opens the ticket; a click on an incident row unfolds it. */
export default function QueueTable({ tickets, selected, onSelect, now = Date.now() }: Props) {
  const paged = usePaged(groupRows(tickets), 15);
  if (!tickets.length) return <EmptyState>Nothing here. No complaint matches this view.</EmptyState>;
  return (
    <div className="space-y-3">
      <div className={`${CARD} overflow-hidden`}>
        <div className={`${GRID} hidden bg-raised/60 text-[0.6875rem] font-bold uppercase tracking-widest text-faint`} aria-hidden>
          <span className="px-4 py-2.5">Complaint</span><span className="px-4 py-2.5">Department</span><span className="px-4 py-2.5">Status</span><span className="px-4 py-2.5">Time left</span><span />
        </div>
        <ul className="[&>li:first-child]:border-t-0 lg:[&>li:first-child]:border-t">
          {paged.rows.map((row) =>
            row.kind === "one"
              ? <One key={row.ticket.ticket_id} ticket={row.ticket} selected={selected === row.ticket.ticket_id} onSelect={onSelect} now={now} />
              : <Group key={row.id} row={row} selected={selected} onSelect={onSelect} now={now} />,
          )}
        </ul>
      </div>
      <Pager {...paged} noun="rows" />
    </div>
  );
}

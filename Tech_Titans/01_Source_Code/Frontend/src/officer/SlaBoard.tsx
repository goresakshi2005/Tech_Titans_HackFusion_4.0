import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { review, type Board } from "./api";
import { ChevronDown, ChevronRight, CircleAlert, CircleCheck, Layers, Timer } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, CARD, CardHead, EmptyState, Pager, Skeleton, usePaged } from "../ui/kit";
import { label, StatusPill } from "../ui/status";
import { CELL, FilterTiles, HEAD, HEAD_CELL, OPEN, Picture, ROW, Standing, type TileSpec } from "./board";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function SlaBoard() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

const percent = (share: number) => `${Math.round(share * 100)}%`;
const place = (t: { locality: string | null; taluka: string | null }) => [t.locality, t.taluka].filter(Boolean).join(", ") || "Unknown";
const card = `${CARD} p-4 text-sm`;

/** Which tickets are about to run late, where problems repeat and where work piles up (spec 8.7, 12.2). */
function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const { data, error, refresh } = usePolling("sla", () => review.board(auth));
  const refused = useRefusal(error, onRefused);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function run(task: () => Promise<string>) {
    setBusy(true);
    try {
      setMessage(await task());
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "The action failed.");
    }
    await refresh();
    setBusy(false);
  }

  const predict = () =>
    run(async () => {
      const r = await review.runPredictor(auth);
      return `Checked ${r.evaluated} open tickets. ${r.escalated.length ? `Escalated: ${r.escalated.join(", ")}.` : "Nothing new to escalate."}`;
    });
  const raiseCase = (id: string) => run(async () => `Opened coordination case ${(await review.coordinationCase(auth, id)).ticket_id}.`);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p role="status" className="min-h-5 text-sm text-muted">{message}</p>
        <Button data-testid="run-predictor" variant="primary" size="sm" busy={busy} disabled={busy} onClick={() => void predict()}>
          Run predictor now
        </Button>
      </div>
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data === null && error === null && <Skeleton rows={6} />}
      {data && <View data={data} busy={busy} onRaise={(id) => void raiseCase(id)} />}
    </div>
  );
}

type Ticket = Board["tickets"][number];
type Group = "late" | "soon" | "ok";
const DAY = 86_400_000;

/** Late, close to the deadline (three quarters of the time used) or on track. */
export const groupOf = (t: Ticket): Group => (t.overdue ? "late" : t.sla_used >= 0.75 ? "soon" : "ok");

/** The deadline in plain words: "11 days late", "Less than a day left", "3 days left". */
export function deadlineWords(t: Ticket, now: number): string {
  if (!t.due_at) return t.overdue ? "Overdue" : "No due date";
  const gap = new Date(t.due_at).getTime() - now;
  const whole = Math.floor(Math.abs(gap) / DAY);
  const days = `${whole} ${whole === 1 ? "day" : "days"}`;
  if (gap < 0 || t.overdue) return whole < 1 ? "Overdue today" : `${days} late`;
  return whole < 1 ? "Less than a day left" : `${days} left`;
}

const BAR: Record<Group, string> = { late: "bg-danger", soon: "bg-saffron", ok: "bg-flag-green" };
const GRID = "lg:grid lg:grid-cols-[minmax(0,1fr)_13rem_9.5rem_11rem_11rem_6rem] lg:items-center";

const WORST: Group[] = ["late", "soon", "ok"];
const due = (t: Ticket, group: Group) => t.due_at && `${group === "late" ? "Was due" : "Due"} ${new Date(t.due_at).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}`;

/** One line of the board: a complaint, or the complaints of one incident (docs/DECISIONS.md #194). */
export type Entry = { key: string; tickets: Ticket[]; head: Ticket; group: Group };

/** Complaints of one incident become one entry, placed where its first complaint stood. The entry speaks for its
 *  worst complaint (the most overdue), so a group never looks better than any of its members. */
export function entries(tickets: Ticket[]): Entry[] {
  const out: Entry[] = [];
  const byIncident = new Map<string, Entry>();
  for (const t of tickets) {
    const found = t.incident ? byIncident.get(t.incident.id) : undefined;
    if (found) {
      found.tickets.push(t);
      continue;
    }
    const entry: Entry = { key: t.incident?.id ?? t.ticket_id, tickets: [t], head: t, group: groupOf(t) };
    if (t.incident) byIncident.set(t.incident.id, entry);
    out.push(entry);
  }
  for (const e of out) {
    e.tickets.sort((x, y) => WORST.indexOf(groupOf(x)) - WORST.indexOf(groupOf(y)) || y.sla_used - x.sla_used);
    e.head = e.tickets[0];
    e.group = groupOf(e.head);
  }
  return out;
}

function Row({ entry, now }: { entry: Entry; now: number }) {
  const [open, setOpen] = useState(false);
  const { head: t, group, tickets } = entry;
  const many = tickets.length > 1;
  const filed = t.incident?.count ?? 1; // one problem keeps its incident number even with one complaint on the board (#199)
  const level = Math.max(...tickets.map((x) => x.escalation_level));
  const unseen = tickets.some((x) => x.alerts_unacknowledged > 0);
  const mixed = new Set(tickets.map((x) => x.status)).size > 1;
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <>
      <li className={`${GRID} ${ROW}`} data-testid="sla-row" data-group={group} data-count={tickets.length}>
        <div className={`${CELL} flex items-center gap-3.5`}>
          <Picture text={t.category ?? ""} />
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
              {t.category ?? <span className="font-normal text-faint">Not classified</span>}
              {many && (
                <button type="button" data-testid="sla-group" aria-expanded={open} onClick={() => setOpen(!open)}
                  title={`${t.incident!.id}: the same problem, filed ${tickets.length} times`}
                  className="inline-flex items-center gap-1 rounded-full bg-brand-soft px-2.5 py-0.5 text-xs font-semibold text-brand-text hover:underline">
                  <Layers className="size-3" aria-hidden />{tickets.length} complaints<Chevron className="size-3" aria-hidden />
                </button>
              )}
            </p>
            <p className="mt-0.5 text-muted"><span className="font-mono text-[0.8125rem] text-ink" data-testid="sla-number">{many || filed > 1 ? t.incident!.id : t.ticket_id}</span> · {place(t)}{(many || filed > 1) && ` · filed ${Math.max(filed, tickets.length)} times`}</p>
          </div>
        </div>
        <div className={`${CELL} text-muted`}>{t.department ?? <span className="text-faint">No department yet</span>}</div>
        <div className={CELL}><StatusPill status={t.status} />{mixed && <span className="mt-1 block text-xs text-muted">not the same for all</span>}</div>
        <div className={CELL} title={group === "late" ? undefined : `${percent(t.sla_used)} of the allowed time is used`}>
          <span className={`block font-semibold ${group === "late" ? "text-danger-text" : ""}`}>{deadlineWords(t, now)}</span>
          <span className="my-1 block h-1.5 w-28 overflow-hidden rounded-full bg-raised" aria-hidden>
            <span className={`block h-full rounded-full ${BAR[group]}`} style={{ width: `${Math.min(100, Math.max(5, Math.round(t.sla_used * 100)))}%` }} />
          </span>
          <span className="block text-xs text-muted">{many ? `${group === "late" ? "most overdue" : "closest deadline"} of the ${tickets.length}` : due(t, group)}</span>
        </div>
        <div className={CELL} title={`Estimated delay risk ${t.risk_score.toFixed(2)} of 1, from demo history. A warning only.`}>
          <Standing level={level} risk={t.risk_label} />
          {unseen && <span className="mt-1 block text-xs font-medium text-warn-text" title="An officer has not acknowledged these alerts yet. Open the ticket to do so.">Alert not seen yet</span>}
        </div>
        <div className={`${CELL} lg:pr-5 lg:text-right`}><Link to={`/officer/queue?ticket=${encodeURIComponent(t.ticket_id)}`} className={OPEN}>Open</Link></div>
      </li>
      {many && open && (
        <li className="border-t border-line bg-raised/50 px-4 py-2 lg:pl-[4.75rem]" data-testid="sla-members">
          <p className="pb-1 text-xs text-muted">
            Filed {tickets.length} times. Each complaint keeps its own number and its own deadline.{" "}
            {t.incident!.one_by_one ? "These are protected complaints, so each one is handled by itself."
              : "They are one problem, so an action on one is done for all."}
          </p>
          <ul className="divide-y divide-dashed divide-line">
            {tickets.map((x) => {
              const g = groupOf(x);
              return (
                <li key={x.ticket_id} data-testid="sla-member" className="flex flex-wrap items-baseline gap-x-4 gap-y-0.5 py-1.5">
                  <span className="w-28 font-mono text-[0.8125rem]">{x.ticket_id}</span>
                  <span className={`w-36 font-semibold ${g === "late" ? "text-danger-text" : ""}`}>{deadlineWords(x, now)}</span>
                  <span className="min-w-0 flex-1 text-muted">{[due(x, g), label(x.status), x.escalation_level > 0 && `escalated · level ${x.escalation_level}`].filter(Boolean).join(" · ")}</span>
                  <Link to={`/officer/queue?ticket=${encodeURIComponent(x.ticket_id)}`} className="font-medium text-brand-text underline underline-offset-2 hover:no-underline">Open</Link>
                </li>
              );
            })}
          </ul>
        </li>
      )}
    </>
  );
}

export function View({ data, busy, onRaise, now = Date.now() }: { data: Board; busy: boolean; onRaise: (id: string) => void; now?: number }) {
  const count = (g: Group) => data.tickets.filter((t) => groupOf(t) === g).length;
  const [chosen, setChosen] = useState<string>(count("late") ? "late" : "");
  const all = entries(data.tickets);
  const shown = chosen ? all.filter((e) => e.group === chosen) : all;
  const paged = usePaged(shown, 15);
  // A tile counts problems: the complaints of one incident are one (docs/DECISIONS.md #199). Its small line says how many complaints they are.
  const problem = (g: Group) => all.filter((e) => e.group === g).length;
  const problems = (g: Group) => (problem(g) < count(g) ? `${count(g)} complaints` : undefined);
  const tiles: TileSpec[] = [
    { key: "late", name: "Overdue", value: problem("late"), icon: CircleAlert, tint: "bg-danger-soft text-danger-text", strong: count("late") ? "text-danger-text" : undefined, note: problems("late") },
    { key: "soon", name: "Close to the deadline", value: problem("soon"), icon: Timer, tint: "bg-warn-soft text-warn-text", note: problems("soon") },
    { key: "ok", name: "On track", value: problem("ok"), icon: CircleCheck, tint: "bg-ok-soft text-ok-text", note: problems("ok") },
  ];
  return (
    <>
      <FilterTiles tiles={tiles} chosen={chosen} onChoose={(key) => { setChosen(key); paged.setPage(0); }} className="grid-cols-1 sm:grid-cols-3" />
      <section className="space-y-3">
        <CardHead
          title={chosen === "late" ? "Overdue complaints" : chosen === "soon" ? "Complaints close to their deadline" : chosen === "ok" ? "Complaints on track" : "All open complaints"}
          info={<>Highest delay risk first. Risk is estimated from demo history, not a verified fact, and is a warning only. A ticket moves up one level when its deadline is missed or the citizen disputes the fix: from the duty officer to the supervisor, then to the senior officer.</>}
        />
        {shown.length === 0 ? <EmptyState>{data.tickets.length === 0 ? "No open tickets." : "No complaint in this group."}</EmptyState> : (
          <div className={`${CARD} overflow-hidden`}>
            <div className={`${GRID} ${HEAD}`} aria-hidden>
              <span className={HEAD_CELL}>Complaint</span><span className={HEAD_CELL}>Department</span><span className={HEAD_CELL}>Status</span><span className={HEAD_CELL}>Deadline</span><span className={HEAD_CELL}>Standing</span><span />
            </div>
            <ul className="text-sm [&>li:first-child]:border-t-0 lg:[&>li:first-child]:border-t">{paged.rows.map((e) => <Row key={e.key} entry={e} now={now} />)}</ul>
          </div>
        )}
        <Pager {...paged} noun="rows" />
      </section>
      {data.awaiting_confirmation.length > 0 && (
        <section className={card} data-testid="awaiting-confirmation">
          <CardHead
            title="Resolved, but the citizen has not answered"
            info={<>Reminded after {data.confirm_reminder_days} days, still silent after {2 * data.confirm_reminder_days}. Nothing closes by itself:
              open the ticket in the review queue (status "resolved pending confirmation") to close it with a note.</>}
          />
          <ul className="mt-3 space-y-1.5">
            {data.awaiting_confirmation.map((w) => (
              <li key={w.ticket_id} className="flex flex-wrap items-baseline gap-x-3">
                <span className="font-mono font-semibold">{w.ticket_id}</span>
                <span>{w.department ?? "No department"}</span>
                <span className="text-muted">waiting {w.days_waiting.toFixed(0)} days, reminded {new Date(w.reminded_at).toLocaleDateString("en-IN")}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <section className={`${card} min-w-0`}>
          <CardHead title="Repeated problems" info={<>{data.hotspot_rule.count} or more complaints of one kind in one place within {data.hotspot_rule.days} days.</>} />
          {data.hotspots.length === 0 && <p className="mt-3 text-muted">None right now.</p>}
          <ul className="mt-3 space-y-3">
            {data.hotspots.map((h) => (
              <li key={`${h.category_id}:${h.newest_ticket_id}`} className="rounded-lg bg-raised p-3">
                <p><strong>{h.category}</strong>, {place(h)}: {h.count} complaints</p>
                <p className="line-clamp-2 break-words font-mono text-xs text-muted" title={h.ticket_ids.join(", ")}>{h.ticket_ids.join(", ")}</p>
                {h.coordination_case ? (
                  <p className="mt-2">Coordination case open: {h.coordination_case}</p>
                ) : h.sensitive ? (
                  <p className="mt-2">Sensitive complaints are handled one by one.</p>
                ) : (
                  <Button size="sm" className="mt-2" disabled={busy} onClick={() => onRaise(h.newest_ticket_id)}>
                    Raise coordination case
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </section>
        <section className={`${card} min-w-0 overflow-x-auto`}>
          <h2 className="text-base font-semibold">Where work is piling up</h2>
          <table className="mt-3 w-full text-left">
            <thead className="text-xs uppercase tracking-wide text-muted">
              <tr>{["Department", "Open", "Load", "High risk", "Overdue", "Waiting for an officer"].map((h) => <th key={h} scope="col" className="pb-2 pr-3 font-semibold">{h}</th>)}</tr>
            </thead>
            <tbody>
              {data.departments.map((d) => (
                <tr key={d.department} className="border-t border-line tabular-nums">
                  <td className="py-1.5 pr-3">{d.department}</td><td>{d.open}</td>
                  <td title="Open tickets against the average department. Above 1.0 raises the delay risk of its tickets.">{d.load > 1 ? <Badge tone="orange">{d.load.toFixed(1)}×</Badge> : `${d.load.toFixed(1)}×`}</td>
                  <td>{d.high_risk}</td><td>{d.overdue}</td><td>{d.waiting_for_officer}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3 className="mt-4 text-xs font-semibold uppercase tracking-wide text-muted">Most often late in the demo history</h3>
          <ul className="mt-1 text-muted">
            {data.slowest_categories.map((c) => <li key={c.category} className="flex justify-between gap-3 border-t border-line py-1 first:border-0"><span>{c.category}</span><span className="tabular-nums">{percent(c.past_breach_rate)}</span></li>)}
          </ul>
        </section>
      </div>
    </>
  );
}

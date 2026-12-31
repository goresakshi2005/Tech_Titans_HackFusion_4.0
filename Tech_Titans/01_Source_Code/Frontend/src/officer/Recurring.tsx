import { ChevronDown, ChevronRight, ClipboardCheck, Layers, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, CARD, CardHead, ShowMore } from "../ui/kit";
import { review, type Pattern, type RecurringReport } from "./api";
import { CELL, DECIDE, HEAD, HEAD_CELL, OPEN, Picture, StatTiles, type TileSpec } from "./board";

type Returning = Extract<Pattern, { pattern: "recurring" }>;
type OneEvent = Extract<Pattern, { pattern: "one_incident" }>;

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const month = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { month: "short", year: "numeric" });
const place = (p: Pattern) => [p.locality, p.taluka].filter(Boolean).join(", ");
const keyOf = (p: Pattern) => `${p.category_id}|${p.taluka}|${p.locality}`;
const times = (n: number) => `${n} time${n === 1 ? "" : "s"}`;
const listed = (words: (string | number)[]) => (words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`);
const queue = (id: string) => `/officer/queue?ticket=${encodeURIComponent(id)}`;

const GRID_R = "lg:grid lg:grid-cols-[minmax(0,1fr)_6.5rem_12rem_14rem_8rem_8rem] lg:items-center";
const GRID_E = "lg:grid lg:grid-cols-[minmax(0,1fr)_7rem_17rem_12rem_10rem] lg:items-center";
const MORE = "[&>button]:mx-4 [&>button]:mb-3"; // the "show all" link sits inside the card
const LABEL = "text-[0.6875rem] font-bold uppercase tracking-widest text-faint";

/** One line that tells the two patterns apart by their numbers. */
export function patternLine(p: Pattern): string {
  if (p.pattern === "recurring") return `${p.episode_count} separate episodes, ${p.returns} after a recorded repair`;
  return `${p.reports} reports of one event, no repair in between`;
}

/** One dot per episode, placed by its date. A red dot is an episode that began after the one before it was repaired.
    Every date is also written in the table of the opened row. */
export function Timeline({ pattern }: { pattern: Pattern }) {
  const at = pattern.episodes.map((e) => Date.parse(e.started));
  const first = Math.min(...at);
  const span = Math.max(Math.max(...at) - first, 86_400_000);
  return (
    <div className="relative h-5 w-full max-w-48" role="img" aria-label={`Timeline: ${patternLine(pattern)}`}>
      <span className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded bg-line" />
      {pattern.episodes.map((e, i) => (
        <span key={e.number} title={`Episode ${e.number}, ${day(e.started)}${e.days_after_previous_repair != null ? `, ${e.days_after_previous_repair} days after the repair` : ""}`}
          className={`absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface ${e.days_after_previous_repair != null ? "bg-danger" : "bg-faint"}`}
          style={{ left: `${3 + ((at[i] - first) / span) * 94}%` }} />
      ))}
    </div>
  );
}

function lastSeen(p: Pattern): string {
  return p.episodes.flatMap((e) => e.cases.map((c) => c.filed)).sort().at(-1) ?? p.episodes[p.episodes.length - 1].started;
}

function ReturningRow({ p, open, busy, onToggle, onInspect }: { p: Returning; open: boolean; busy?: boolean; onToggle: () => void; onInspect?: (p: Pattern) => void }) {
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <li className={`border-t border-line ${open ? "bg-raised/50 shadow-[inset_3px_0_0_var(--color-brand)]" : ""}`} data-testid="returning-row" data-pattern="recurring" data-place={p.locality}>
      <div className={`${GRID_R} cursor-pointer py-2 transition-colors hover:bg-raised lg:py-0`} onClick={onToggle}>
        <div className={`${CELL} flex items-center gap-3.5`}>
          <Picture text={p.category} />
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">{p.category}<Badge tone="danger">Keeps returning</Badge></p>
            <p className="mt-0.5 text-sm text-muted">{place(p)} · {p.department}</p>
          </div>
        </div>
        <div className={`${CELL} tabular-nums`}>
          <span className="text-xl font-bold leading-none" data-testid="returning-episodes">{p.episode_count}</span>
          <span className="ml-1.5 text-xs text-muted lg:ml-0 lg:block">since {month(p.episodes[0].started)}</span>
        </div>
        <div className={CELL}><Timeline pattern={p} /></div>
        <div className={CELL}>
          <p className="text-sm font-semibold text-danger-text" data-testid="returning-back">{times(p.returns)}</p>
          <p className="text-xs text-muted">{listed(p.gaps_days)} days after the repair</p>
        </div>
        <div className={`${CELL} text-sm text-muted`}><span className="lg:hidden">Last seen </span>{day(lastSeen(p))}</div>
        <div className={`${CELL} lg:pr-5 lg:text-right`}>
          <button type="button" aria-expanded={open} data-testid="returning-open" className={p.inspection_case ? OPEN : DECIDE} onClick={(e) => { e.stopPropagation(); onToggle(); }}>
            {p.inspection_case ? "Open" : "Review"}<Chevron className="size-4" aria-hidden />
          </button>
        </div>
      </div>
      {open && <ReturningDetail p={p} busy={busy} onInspect={onInspect} />}
    </li>
  );
}

/** The opened row: what the records show on the left, the suggested step on the right, the doubt folded under it. */
export function ReturningDetail({ p, busy, onInspect }: { p: Returning; busy?: boolean; onInspect?: (p: Pattern) => void }) {
  return (
    <div className="grid gap-4 border-t border-dashed border-line px-4 pb-5 pt-4 lg:grid-cols-2 lg:pl-[4.75rem]" data-testid="returning-detail">
      <section className="rounded-xl border border-line bg-surface p-4 text-sm">
        <h3 className={LABEL}>What happened</h3>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-left">
            <thead><tr className={LABEL}>{["Episode", "Reported", "Repaired", "Came back", "Case"].map((h) => <th key={h} className="pb-1.5 pr-3 font-bold">{h}</th>)}</tr></thead>
            <tbody>
              {p.episodes.map((e) => (
                <tr key={e.number} className="border-t border-line align-top">
                  <td className="py-1.5 pr-3 tabular-nums">{e.number}</td>
                  <td className="py-1.5 pr-3 whitespace-nowrap">{day(e.started)}{e.reports > 1 && <span className="block text-xs text-muted">{e.reports} reports</span>}</td>
                  <td className={`py-1.5 pr-3 whitespace-nowrap ${e.repaired ? "font-medium text-ok-text" : "text-muted"}`}>{e.repaired ? day(e.repaired) : "not recorded"}</td>
                  <td className={`py-1.5 pr-3 ${e.days_after_previous_repair != null ? "font-semibold text-danger-text" : "text-muted"}`}>
                    {e.days_after_previous_repair != null ? `${e.days_after_previous_repair} days after the repair` : e.number === 1 ? "first report" : "no repair before it"}
                  </td>
                  <td className="py-1.5 font-mono text-xs text-muted">{e.cases.slice(0, 3).map((c) => c.id).join(", ")}{e.cases.length > 3 ? `, and ${e.cases.length - 3} more` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {p.followed_by.length > 0 && (
          <>
            <h3 className={`${LABEL} mt-4`}>Also reported there soon after a repair</h3>
            <ul className="mt-1.5 space-y-0.5">
              {p.followed_by.map((f) => <li key={f.case_id}>{f.category}, {day(f.filed)}, {f.days_after_repair} days after the repair <span className="font-mono text-xs text-muted">{f.case_id}</span></li>)}
            </ul>
            <p className="mt-1 text-xs text-muted">Listed because of place and time only. It may be unrelated.</p>
          </>
        )}
      </section>
      <section className="rounded-xl border border-line bg-surface p-4 text-sm">
        <h3 className={LABEL}>Suggested step</h3>
        <p className="mt-2 rounded-lg border border-brand/20 bg-brand-soft/60 p-3">{p.proposal}</p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          {p.inspection_case ? (
            <p data-testid="inspection-open" className="flex flex-wrap items-center gap-2 text-muted">
              Inspection case open: <span className="font-mono text-ink">{p.inspection_case}</span>
              <Link to={queue(p.inspection_case)} className={OPEN}>Open the case</Link>
            </p>
          ) : (
            <Button data-testid="raise-inspection" size="sm" variant="primary" busy={busy} disabled={busy} onClick={() => onInspect?.(p)}>Raise the inspection case</Button>
          )}
        </div>
        <p className="mt-2 text-xs text-muted">Nothing happens until an officer decides.</p>
        <details className="mt-3">
          <summary className="cursor-pointer font-semibold text-brand-text underline-offset-2 hover:underline">Why this is a suggestion, not a finding</summary>
          <p className={`${LABEL} mt-2`}>What the records show</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">{p.why.map((w) => <li key={w}>{w}</li>)}</ul>
          <p className={`${LABEL} mt-2`}>What is not certain</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-muted">{p.uncertainty.map((u) => <li key={u}>{u}</li>)}</ul>
        </details>
      </section>
    </div>
  );
}

/** When the reports of one event came in, in a few words. */
export function whenLine(p: OneEvent): string {
  const big = [...p.episodes].sort((a, b) => b.reports - a.reports)[0];
  const first = p.first_report ?? big.started;
  const last = p.last_report ?? big.cases.map((c) => c.filed).sort().at(-1) ?? first;
  const days = Math.round((Date.parse(last) - Date.parse(first)) / 86_400_000);
  return days < 1 ? `All on one day · ${day(first)}` : `Over ${days} day${days === 1 ? "" : "s"} · from ${day(first)}`;
}

function OneEventRow({ p }: { p: OneEvent }) {
  const ids = p.episodes.flatMap((e) => e.cases.map((c) => c.id));
  return (
    <li className={`${GRID_E} border-t border-line py-2 lg:py-0`} data-testid="one-event-row" data-pattern="one_incident" data-place={p.locality} title={p.why[0]}>
      <div className={`${CELL} flex items-center gap-3.5`}>
        <Picture text={p.category} />
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">{p.category}<Badge tone="brand">One incident</Badge></p>
          <p className="mt-0.5 text-sm text-muted">{place(p)}</p>
        </div>
      </div>
      <div className={`${CELL} tabular-nums`}>
        <span className="text-xl font-bold leading-none">{p.reports}</span>
        <span className="ml-1.5 text-xs text-muted lg:hidden">reports</span>
      </div>
      <div className={`${CELL} text-sm text-muted`}>{whenLine(p)}</div>
      <div className={`${CELL} text-sm text-muted`}>{p.repaired ? `Repaired ${day(p.repaired)}` : "No repair recorded yet"}</div>
      <div className={`${CELL} text-sm lg:pr-5 lg:text-right`}>
        {p.incident
          ? <Link to={`/officer/incidents?find=${encodeURIComponent(p.incident)}`} data-testid="one-event-link" className="font-semibold text-brand-text underline underline-offset-2">See the incident</Link>
          : <span className="font-mono text-xs text-muted">{ids.slice(0, 2).join(", ")}{ids.length > 2 ? `, and ${ids.length - 2} more` : ""}</span>}
      </div>
    </li>
  );
}

/** Extension 6: problems that return after repairs first, each one row that opens in place; then, for contrast, single
    events that many people reported. Looks only: the counting is done by the server (docs/DECISIONS.md #184). */
export function RecurringView({ data, busy, message, onInspect, opened: first = null }: { data: RecurringReport; busy?: boolean; message?: string | null; onInspect?: (p: Pattern) => void; opened?: string | null }) {
  const [opened, setOpened] = useState<string | null>(first);
  const returning = data.recurring.filter((p): p is Returning => p.pattern === "recurring");
  const events = data.one_incident.filter((p): p is OneEvent => p.pattern === "one_incident");
  const inspected = returning.filter((p) => p.inspection_case).length;
  const tiles: TileSpec[] = [
    { key: "returning", name: "Keep returning after repairs", value: returning.length, icon: RotateCcw, tint: "bg-danger-soft text-danger-text", strong: returning.length ? "text-danger-text" : "" },
    { key: "events", name: "One event, many reports", value: events.length, icon: Layers, tint: "bg-brand-soft text-brand-text" },
    { key: "inspections", name: `Inspection case${inspected === 1 ? "" : "s"} open`, value: inspected, icon: ClipboardCheck, tint: "bg-warn-soft text-warn-text",
      note: returning.length > inspected ? `${returning.length - inspected} waiting for a decision` : undefined },
  ];
  return (
    <section className="space-y-3" data-testid="recurring">
      <CardHead
        title="Returning problems and possible root causes"
        info={`Complaints of one kind in one locality are put in order of time. Reports made before the repair are one incident. A report after a recorded repair starts a new episode. ${data.rule.min_episodes} or more episodes, with at least one after a repair, is called returning. Counted by rules; protected categories are left out.`}
        action={message ? <p role="status" className="text-sm text-muted">{message}</p> : undefined}
      />
      <StatTiles tiles={tiles} />

      <div>
        <h3 className="text-sm font-semibold">Keeps returning</h3>
        <p className="text-sm text-muted">Each repair closed the complaint and the problem came back. Only this list suggests a cause the repairs did not reach.</p>
      </div>
      <div className={`${CARD} overflow-hidden`} data-testid="returning-board">
        <div className={`${HEAD} ${GRID_R}`}>{["Problem", "Episodes", "Timeline", "Came back after a repair", "Last seen", ""].map((h) => <div key={h} className={HEAD_CELL}>{h}</div>)}</div>
        {returning.length === 0 ? <p className="border-t border-line px-4 py-6 text-center text-sm text-muted">None right now.</p> : (
          <div className={MORE}><ShowMore items={returning} first={5} noun="places">
            {(shown) => (
              <ul>
                {shown.map((p) => <ReturningRow key={keyOf(p)} p={p} open={opened === keyOf(p)} busy={busy} onInspect={onInspect} onToggle={() => setOpened(opened === keyOf(p) ? null : keyOf(p))} />)}
              </ul>
            )}
          </ShowMore></div>
        )}
        {returning.length > 0 && (
          <p className="flex items-center gap-4 border-t border-line bg-raised/60 px-4 py-2.5 text-xs text-muted">
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-faint" />an episode</span>
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-danger" />came back after a repair</span>
          </p>
        )}
      </div>

      <div className="pt-2">
        <h3 className="text-sm font-semibold">One event, many reports</h3>
        <p className="text-sm text-muted">Many people affected at once. This does not show that the problem returns.</p>
      </div>
      <div className={`${CARD} overflow-hidden`} data-testid="one-event-board">
        <div className={`${HEAD} ${GRID_E}`}>{["Problem", "Reports", "When", "Repair", ""].map((h) => <div key={h} className={HEAD_CELL}>{h}</div>)}</div>
        {events.length === 0 ? <p className="border-t border-line px-4 py-6 text-center text-sm text-muted">None right now.</p> : (
          <div className={MORE}><ShowMore items={events} first={5} noun="incidents">{(shown) => <ul>{shown.map((p) => <OneEventRow key={keyOf(p)} p={p} />)}</ul>}</ShowMore></div>
        )}
        {events.length > 0 && <p className="border-t border-line bg-raised/60 px-4 py-2.5 text-xs text-muted">If one of these comes back after its repair, it moves to the list above.</p>}
      </div>
    </section>
  );
}

export default function Recurring({ auth, data, refresh }: { auth: string; data: RecurringReport; refresh: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  async function inspect(p: Pattern) {
    setBusy(true);
    try {
      const made = await review.raiseInspection(auth, { category_id: p.category_id, taluka: p.taluka, locality: p.locality });
      setMessage(`Inspection case ${made.ticket_id} raised.`);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not raise the case.");
    }
    await refresh();
    setBusy(false);
  }
  return <RecurringView data={data} busy={busy} message={message} onInspect={(p) => void inspect(p)} />;
}

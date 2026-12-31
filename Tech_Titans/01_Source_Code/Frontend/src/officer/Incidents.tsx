import { AlertCircle, ChevronDown, ChevronRight, Inbox, Layers, Search, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { usePolling } from "../shared/usePolling";
import { review, type Incident } from "./api";
import { CELL, DECIDE, FilterTiles, HEAD, HEAD_CELL, OPEN, Picture, type TileSpec } from "./board";
import { BriefView } from "./Help";
import { found, inFilter, ordered, standWords, STANDS, STAND_NAME, totals, viewOf, type Filter, type Stand, type View } from "./incidentsView";
import { age } from "./queueView";
import { Badge, Button, EmptyState, INPUT, Notice, Pager, ShowMore, Skeleton, usePaged } from "../ui/kit";
import { PriorityChip, StatusPill } from "../ui/status";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Incidents() {
  return <WithToken>{(auth, onRefused) => <List auth={auth} onRefused={onRefused} />}</WithToken>;
}

const GRID = "lg:grid lg:grid-cols-[minmax(0,1fr)_5rem_11rem_13.5rem_11rem_8rem] lg:items-center";
const BAR: Record<Stand, string> = { officer: "bg-accent", forwarded: "bg-brand", progress: "bg-info-text", resolved: "bg-ok-text" };
const METER = { late: "bg-danger", soon: "bg-saffron", ok: "bg-ok-text", none: "bg-line" };

/** One row per problem: the complaints about it are counted, not listed, until the row is opened (spec 12.2). */
function List({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const { data, error, refresh } = usePolling("incidents", () => review.incidents(auth));
  const refused = useRefusal(error, onRefused);
  const [filter, setFilter] = useState<Filter>("");
  // The Hotspots page links here with one incident to find: it is searched for and opened.
  const [asked] = useSearchParams();
  const [text, setText] = useState(asked.get("find") ?? "");
  const [opened, setOpened] = useState<string | null>(asked.get("find"));
  const now = Date.now();
  return (
    <div className="space-y-4">
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data === null && error === null && <Skeleton rows={6} />}
      {data?.length === 0 && <EmptyState>No incidents yet.</EmptyState>}
      {!!data?.length && <Board views={ordered(data.map((i) => viewOf(i, now)))} {...{ filter, setFilter, text, setText, opened, setOpened, auth, now }} onDone={refresh} />}
    </div>
  );
}

type BoardProps = { views: View[]; filter: Filter; setFilter: (f: Filter) => void; text: string; setText: (t: string) => void; opened: string | null;
  setOpened: (id: string | null) => void; auth: string; now: number; onDone: () => Promise<unknown> };

/** The tiles, the search and the rows. Split from the loading so that it can be drawn in a test. */
export function Board({ views, filter, setFilter, text, setText, opened, setOpened, auth, now, onDone }: BoardProps) {
  const n = totals(views);
  const tiles: TileSpec[] = [
    { key: "open", name: "Open problems", value: n.open, icon: Layers, tint: "bg-brand-soft text-brand-text", note: `${n.complaints} complaint${n.complaints === 1 ? "" : "s"}` },
    { key: "waiting", name: "Need my decision", value: n.waiting, icon: Inbox, tint: "bg-accent-soft text-accent-text" },
    { key: "overdue", name: "Overdue", value: n.overdue, icon: AlertCircle, tint: "bg-danger-soft text-danger-text", strong: n.overdue ? "text-danger-text" : "" },
    { key: "sensitive", name: "Sensitive", value: n.sensitive, icon: ShieldAlert, tint: "bg-danger-soft text-danger-text", note: "decided one by one" },
  ];
  const shown = views.filter((v) => inFilter(v, filter) && found(v, text));
  const paged = usePaged(shown, 12);
  return (
    <>
      <FilterTiles tiles={tiles} chosen={filter} onChoose={(key) => { setFilter(key as Filter); paged.setPage(0); }} />
      <label className="relative block">
        <span className="sr-only">Search incidents</span>
        <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-faint" aria-hidden />
        <input data-testid="incident-search" className={`${INPUT} !mt-0 !pl-10`} placeholder="Search by incident number, place or problem" value={text}
          onChange={(e) => { setText(e.target.value); paged.setPage(0); }} />
      </label>
      <div className="overflow-hidden rounded-xl border border-line bg-surface shadow-card" data-testid="incident-board">
        <div className={`${HEAD} ${GRID}`}>
          {["Problem", "Filed", "Department", "Where the complaints stand", "Time left", ""].map((h) => <div key={h} className={HEAD_CELL}>{h}</div>)}
        </div>
        {shown.length === 0 && <p className="border-t border-line px-4 py-8 text-center text-sm text-muted" data-testid="incident-none">No problem matches. Clear the search or press the chosen tile again.</p>}
        <ul>
          {paged.rows.map((v) => (
            <Row key={v.incident.display_id} v={v} open={opened === v.incident.display_id} now={now} auth={auth} onDone={onDone}
              onToggle={() => setOpened(opened === v.incident.display_id ? null : v.incident.display_id)} />
          ))}
        </ul>
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-line bg-raised/60 px-4 py-2.5 text-xs text-muted">
          <span className="flex flex-wrap gap-x-4 gap-y-1" data-testid="incident-legend">
            {STANDS.map((s) => <span key={s} className="inline-flex items-center gap-1.5"><span className={`size-2.5 rounded-sm ${BAR[s]}`} />{STAND_NAME[s][0].toUpperCase() + STAND_NAME[s].slice(1)}</span>)}
          </span>
          <Pager {...paged} noun="problems" />
        </div>
      </div>
    </>
  );
}

function Row({ v, open, now, auth, onToggle, onDone }: { v: View; open: boolean; now: number; auth: string; onToggle: () => void; onDone: () => Promise<unknown> }) {
  const i = v.incident;
  const place = [i.locality, i.taluka].filter(Boolean).join(", ");
  const total = STANDS.reduce((n, s) => n + v.counts[s], 0);
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <li className={`border-t border-line ${open ? "bg-raised/50 shadow-[inset_3px_0_0_var(--color-brand)]" : ""}`} data-testid="incident-row" data-incident={i.display_id}>
      <div className={`${GRID} cursor-pointer py-2 transition-colors hover:bg-raised lg:py-0`} onClick={onToggle}>
        <div className={`${CELL} flex items-center gap-3.5`}>
          <Picture text={i.category} priority={v.priority} />
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
              {i.category}
              {i.sensitive ? <Badge tone="danger" title="Sensitive: each complaint is decided by itself">sensitive</Badge> : v.priority && (v.priority === "CRITICAL" || v.priority === "HIGH") && <PriorityChip priority={v.priority} />}
              {v.open === 0 && <Badge tone="neutral">finished</Badge>}
            </p>
            <p className="mt-0.5 text-sm text-muted">
              <span className="font-mono text-[0.8125rem] text-ink" data-testid="incident-id">{i.display_id}</span>
              {place && <> · {place}</>}{v.firstFiled && <> · first filed {age(v.firstFiled, now)}</>}
            </p>
          </div>
        </div>
        <div className={`${CELL} tabular-nums`}>
          <span className="text-xl font-bold leading-none" data-testid="incident-count">{i.ticket_count}</span>
          <span className="ml-1.5 text-xs text-muted lg:ml-0 lg:block">complaint{i.ticket_count === 1 ? "" : "s"}</span>
        </div>
        <div className={`${CELL} text-sm text-muted`}>
          {v.department ?? <span className="text-faint">No department yet</span>}
          {v.departments > 1 && <span className="block text-xs text-faint">and {v.departments - 1} more</span>}
        </div>
        <div className={CELL}>
          <div className="flex h-2 w-full max-w-52 overflow-hidden rounded-full bg-line" role="img" aria-label={standWords(v.counts).map((w) => w.text).join(", ") || "no complaints"}>
            {total > 0 && STANDS.map((s) => v.counts[s] > 0 && <span key={s} className={BAR[s]} style={{ width: `${(v.counts[s] / total) * 100}%` }} />)}
          </div>
          <p className="mt-1.5 text-xs text-muted" data-testid="incident-stand">
            {standWords(v.counts).map((w, k) => <span key={w.stand}>{k > 0 && " · "}<span className={w.stand === "officer" ? "font-semibold text-accent-text" : ""}>{w.text}</span></span>)}
          </p>
        </div>
        <div className={CELL}>
          <p className={`text-sm font-semibold ${v.time.tone === "late" ? "text-danger-text" : ""}`}>{v.time.title}</p>
          {v.time.used !== null && <div className="my-1 h-1.5 w-full max-w-36 overflow-hidden rounded-full bg-line"><span className={`block h-full rounded-full ${METER[v.time.tone]}`} style={{ width: `${v.time.used * 100}%` }} /></div>}
          {v.time.note && <p className="text-xs text-muted">{v.time.note}</p>}
        </div>
        <div className={`${CELL} lg:pr-5 lg:text-right`}>
          <button type="button" aria-expanded={open} data-testid="incident-open" className={v.waiting > 0 ? DECIDE : OPEN} onClick={(e) => { e.stopPropagation(); onToggle(); }}>
            {v.waiting > 0 ? "Decide" : "Open"}<Chevron className="size-4" aria-hidden />
          </button>
        </div>
      </div>
      {open && <Detail v={v} auth={auth} onDone={onDone} />}
    </li>
  );
}

/** The opened row: the AI's brief and the one shared action on the left, the complaints on the right. */
function Detail({ v, auth, onDone }: { v: View; auth: string; onDone: () => Promise<unknown> }) {
  const i = v.incident;
  const first = [...i.tickets].sort((a, b) => Number(STANDS.indexOf(rankOf(a.status))) - Number(STANDS.indexOf(rankOf(b.status))));
  return (
    <div className="grid gap-4 border-t border-dashed border-line px-4 pb-5 pt-4 lg:grid-cols-2 lg:pl-[4.75rem]" data-testid="incident-detail">
      <section className="rounded-xl border border-line bg-surface p-4 text-sm">
        <h3 className="text-[0.6875rem] font-bold uppercase tracking-widest text-faint">What to do</h3>
        {i.sensitive && <p className="mt-2 text-muted">Sensitive complaints are shown together but decided one by one: open each complaint on the right.</p>}
        {!i.sensitive && !i.brief && !i.can_brief && <p className="mt-2 text-muted">A common cause is suggested from three complaints on. Open a complaint on the right to act on it; what you do there is done for all of them.</p>}
        <Brief incident={i} auth={auth} onDone={onDone} />
        <ResolveAll incident={i} auth={auth} onDone={onDone} />
      </section>
      <section className="rounded-xl border border-line bg-surface p-4 text-sm">
        <h3 className="text-[0.6875rem] font-bold uppercase tracking-widest text-faint">Complaints · {i.tickets.length}</h3>
        <ShowMore items={first} first={4} noun="complaints">
          {(shown) => (
            <ul className="mt-2 divide-y divide-line">
              {shown.map((t) => (
                <li key={t.ticket_id} className="grid grid-cols-[auto_auto_minmax(0,1fr)] items-center gap-x-3 py-2" data-testid="incident-member">
                  <Link to={`/officer/queue?ticket=${encodeURIComponent(t.ticket_id)}`} className="font-mono text-[0.8125rem] font-semibold text-brand-text underline-offset-2 hover:underline" title="Open this complaint">{t.ticket_id}</Link>
                  <StatusPill status={t.status} />
                  <span className="truncate text-muted" title={t.summary}>{t.summary}</span>
                </li>
              ))}
            </ul>
          )}
        </ShowMore>
      </section>
    </div>
  );
}

const rankOf = (status: string): Stand => (["SUBMITTED", "UNDER_REVIEW", "REOPENED"].includes(status) ? "officer" : status === "ASSIGNED" ? "forwarded" : status === "IN_PROGRESS" ? "progress" : "resolved");

/** A suggested common cause, asked for by the officer. Offered from three tickets on, and never for a sensitive category. */
function Brief({ incident, auth, onDone }: { incident: Incident; auth: string; onDone: () => Promise<unknown> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!incident.can_brief && !incident.brief) return null;

  async function ask() {
    setBusy(true);
    setError(null);
    try {
      await review.briefIncident(auth, incident.incident_id);
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "No brief could be made.");
    }
    setBusy(false);
  }

  return (
    <>
      {incident.brief && <BriefView brief={incident.brief} />}
      {incident.can_brief && (
        <Button data-testid="brief-button" size="sm" className="mt-3" busy={busy} disabled={busy} onClick={() => void ask()}>
          {busy ? "Reading the reports…" : incident.brief ? "Write the brief again" : "Suggest a common cause"}
        </Button>
      )}
      {error && <Notice className="mt-2">{error}</Notice>}
    </>
  );
}

/** How many tickets one shared resolution would reach, and why the button is not offered when it is not. */
export function togetherState(incident: Pick<Incident, "tickets" | "sensitive" | "confirmed_by_officer" | "ticket_count">): { count: number; blocked: string | null } {
  const count = incident.tickets.filter((t) => t.resolves_together).length;
  const blocked = incident.sensitive ? "Sensitive complaints are resolved one by one."
    : null; // no separate confirmation of the grouping is needed (docs/DECISIONS.md #199)
  return { count: incident.sensitive ? 0 : count, blocked };
}

/** One resolution text for every ticket of the incident that a department is working on. Each citizen still answers
 *  for their own ticket; nothing is closed here. */
function ResolveAll({ incident, auth, onDone }: { incident: Incident; auth: string; onDone: () => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { count, blocked } = togetherState(incident);
  if (count === 0 && !result) return null;

  async function send() {
    setBusy(true);
    setError(null);
    try {
      const r = await review.resolveIncident(auth, incident.incident_id, text.trim());
      setResult(`Resolution proposed on ${r.resolved.length} ticket${r.resolved.length === 1 ? "" : "s"}; each citizen confirms or disputes their own.${r.skipped.length ? ` Left as they were: ${r.skipped.length}.` : ""}`);
      setOpen(false);
      setText("");
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The action failed.");
    }
    setBusy(false);
  }

  return (
    <div className="mt-3" data-testid="resolve-all">
      {result && <Notice tone="ok" role="status">{result}</Notice>}
      {count > 0 && blocked && <p className="text-xs text-muted" data-testid="resolve-all-blocked">{blocked}</p>}
      {count > 0 && !blocked && !open && (
        <Button size="sm" data-testid="resolve-all-button" onClick={() => { setOpen(true); setResult(null); }}>
          {count === 1 ? "Propose a resolution" : `Resolve all ${count} tickets with a department`}
        </Button>
      )}
      {open && (
        <div className="animate-rise space-y-2 rounded-xl border border-line bg-surface p-3">
          <label className="block font-medium text-muted">
            Resolution (shown to each citizen, no names or phone numbers)
            <textarea className={INPUT} rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} data-testid="resolve-all-text" />
          </label>
          <p className="text-xs text-muted">
            Goes to the {count} ticket{count === 1 ? "" : "s"} a department is working on.
            {incident.tickets.length > count && <> The other {incident.tickets.length - count} stay as they are.</>} Nothing is closed: each citizen answers for their own ticket.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="primary" data-testid="resolve-all-send" busy={busy} disabled={busy || !text.trim()} onClick={() => void send()}>Propose to {count === 1 ? "the citizen" : `${count} citizens`}</Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setOpen(false)}>Cancel</Button>
          </div>
        </div>
      )}
      {error && <Notice className="mt-2">{error}</Notice>}
    </div>
  );
}

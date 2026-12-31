import { CircleAlert, Inbox, MessageCircleQuestion, TrendingUp } from "lucide-react";
import { Link } from "react-router-dom";
import { usePolling } from "../shared/usePolling";
import { CARD, CardHead, ShowMore, Skeleton } from "../ui/kit";
import { CELL, DECIDE, EYEBROW, firstSentence, LinkTiles, Picture, ROW, Standing, type TileSpec } from "./board";
import { review, type Overview as Data, type Packet } from "./api";
import { complaintsNote, groupRows } from "./queueView";
import { useState } from "react";
import { BriefingCard } from "./Help";
import InsightList from "./Insights";
import { deadlineWords } from "./SlaBoard";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Overview() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

// The open tickets of the human lane. "Waiting" is the same three statuses the server counts in its tile.
const HUMAN_LANE = { route: "human", status: "", department_id: "", priority: "", sentiment: "", sort: "priority" };
const UNDECIDED = new Set(["SUBMITTED", "UNDER_REVIEW", "REOPENED"]);

/** What waits for an officer first, then everything the system is handling without one. */
function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const { data, error, refresh } = usePolling("overview", () => review.overview(auth));
  const waiting = usePolling("needs", async () => (await review.queue(auth, HUMAN_LANE)).filter((p) => UNDECIDED.has(p.status)));
  const refused = useRefusal(error, onRefused);
  const dismiss = (id: number) => void review.dismissInsight(auth, id).then(refresh, refresh);
  const [writing, setWriting] = useState(false);
  const write = () => {
    setWriting(true);
    void review.writeBriefing(auth).then(refresh, refresh).finally(() => setWriting(false));
  };
  return (
    <div className="space-y-5">
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data === null && error === null && <Skeleton rows={6} />}
      {data && <View data={data} waiting={waiting.data ?? undefined} onDismiss={dismiss} writing={writing} onWrite={write} />}
    </div>
  );
}

const QUEUE_WAITING = "/officer/queue?route=human";
const ticketLink = (id: string) => `/officer/queue?ticket=${encodeURIComponent(id)}`;
const LIST = `${CARD} overflow-hidden text-sm [&>li:first-child]:border-t-0`;
const NUMBER = "font-mono text-[0.8125rem] text-ink";

type ViewProps = { data: Data; /** Tickets in the human lane with no decision yet, highest priority first. */ waiting?: Packet[];
  onDismiss: (id: number) => void; writing?: boolean; onWrite?: () => void; now?: number };

const fresh = (n: number | undefined): TileSpec["trend"] => (n === undefined ? undefined : n > 0 ? { text: `▲ ${n} new since yesterday`, tone: "up" } : { text: "none new since yesterday", tone: "calm" });
const METER = { late: "bg-danger", soon: "bg-saffron", ok: "bg-ok-text" };
const HEADING = "flex items-baseline justify-between gap-3";
const MORE = "text-sm font-medium text-brand-text underline underline-offset-2 hover:no-underline";

/** How long a citizen has been silent, in a word or two. */
export function silentFor(since: string, now: number): string {
  const days = Math.floor((now - Date.parse(since)) / 86_400_000);
  return days < 1 ? "today" : `${days} day${days === 1 ? "" : "s"}`;
}

/** Filed against resolved for each of the last seven days: two thin bars a day. The numbers are in each bar's title. */
export function WeekBars({ week }: { week: NonNullable<Data["week"]> }) {
  const top = Math.max(1, ...week.flatMap((d) => [d.filed, d.resolved]));
  const name = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  return (
    <div data-testid="week-bars">
      <div className="flex h-12 items-end gap-1.5" role="img" aria-label={`Last 7 days: ${week.reduce((n, d) => n + d.filed, 0)} filed, ${week.reduce((n, d) => n + d.resolved, 0)} resolved`}>
        {week.map((d) => (
          <div key={d.day} className="flex h-full flex-1 items-end gap-0.5" title={`${name(d.day)}: ${d.filed} filed, ${d.resolved} resolved`}>
            <span className="flex-1 rounded-t-sm bg-brand" style={{ height: `${Math.max(4, (d.filed / top) * 100)}%` }} />
            <span className="flex-1 rounded-t-sm bg-ok-text" style={{ height: `${Math.max(4, (d.resolved / top) * 100)}%` }} />
          </div>
        ))}
      </div>
      <p className="mt-1.5 flex gap-3 text-xs text-muted">
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-brand" />filed</span>
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-ok-text" />resolved</span>
      </p>
    </div>
  );
}

export function View({ data, waiting, onDismiss, writing, onWrite, now = Date.now() }: ViewProps) {
  const t = data.tiles;
  // The main number is problems: the complaints of one incident are one (docs/DECISIONS.md #199).
  const p = data.problems ?? t;
  const needs: TileSpec[] = [
    { key: "waiting", name: "Waiting for an officer", value: p.waiting_for_officer, icon: Inbox, tint: "bg-brand-soft text-brand-text", note: complaintsNote(p.waiting_for_officer, t.waiting_for_officer), trend: fresh(data.since_yesterday?.waiting_for_officer) },
    { key: "overdue", name: "Overdue", value: p.overdue, icon: CircleAlert, tint: "bg-danger-soft text-danger-text", strong: t.overdue ? "text-danger-text" : undefined, note: complaintsNote(p.overdue, t.overdue), trend: fresh(data.since_yesterday?.overdue) },
    { key: "risk", name: "High delay risk", value: p.high_risk, icon: TrendingUp, tint: "bg-warn-soft text-warn-text", note: complaintsNote(p.high_risk, t.high_risk) },
    { key: "unanswered", name: "Unanswered resolutions", value: t.awaiting_confirmation, icon: MessageCircleQuestion, tint: "bg-raised text-muted" },
  ];
  // One row for an incident, where its first complaint stood.
  const rows = groupRows(waiting ?? []).map((row) => (row.kind === "one" ? { head: row.ticket, incident: null, here: 1 } : { head: row.tickets[0], incident: row.tickets[0].incident!, here: row.tickets.length }));
  const first = rows.slice(0, 5);
  const silent = data.silent ?? [];
  const rated = data.satisfaction && data.satisfaction.rated > 0 ? data.satisfaction : null;
  const glance: { key: string; value: React.ReactNode; name: string; note?: string; to: string; strong?: boolean }[] = [
    { key: "new", value: t.new_today, name: "Filed today", to: "/officer/queue" },
    { key: "auto", value: t.auto_routed_today, name: "Sent on by the AI", note: "of today's, no officer needed", to: "/officer/queue?route=auto", strong: true },
    ...(t.resolved_today !== undefined ? [{ key: "resolved", value: t.resolved_today, name: "Resolved today", to: "/officer/queue" }] : []),
    { key: "open", value: p.open, name: "Open problems", note: complaintsNote(p.open, t.open), to: "/officer/queue" },
    ...(rated ? [{ key: "rating", value: <>{rated.average?.toFixed(1)} <span className="text-sm font-normal text-muted">of 5</span></>, name: "Citizen rating",
      note: `${rated.rated} rating${rated.rated === 1 ? "" : "s"} · ${rated.not_fixed} said "not fixed"`, to: "/officer/analytics" }] : []),
  ];
  return (
    <>
      <div data-testid="tiles">
        <LinkTiles tiles={needs} to={{ waiting: QUEUE_WAITING, overdue: "/officer/sla", risk: "/officer/sla", unanswered: "/officer/sla" }} />
      </div>

      {waiting && (
        <section data-testid="decide-first" className="space-y-2">
          <div className={HEADING}>
            <h2 className={EYEBROW}>Decide these first</h2>
            {rows.length > first.length && <Link className={MORE} to={QUEUE_WAITING}>All {rows.length} waiting</Link>}
          </div>
          {first.length === 0 ? (
            <p className={`${CARD} p-4 text-sm text-muted`}>Nothing is waiting for a decision.</p>
          ) : (
            <ul className={LIST}>
              {first.map(({ head: p, incident, here }) => (
                <li key={incident?.id ?? p.ticket_id} data-testid="decide-row" data-incident={incident?.id} className={`${ROW} lg:grid lg:grid-cols-[minmax(0,1fr)_10rem_7rem] lg:items-center`}>
                  <div className={`${CELL} flex items-center gap-3.5`}>
                    <Picture text={`${p.category?.name ?? ""} ${p.category?.subcategory ?? ""}`} priority={p.priority_label} />
                    <div className="min-w-0">
                      <p className="font-semibold">{p.category ? p.category.subcategory : <span className="font-normal text-faint">Not classified</span>}</p>
                      <p className="mt-0.5 truncate text-muted">
                        <span className={NUMBER}>{incident ? incident.id : p.ticket_id}</span> · {[p.locality, p.taluka].filter(Boolean).join(", ") || "place unknown"}
                        {incident && <> · filed {incident.count} times{here < incident.count ? `, ${here} waiting` : ""}</>}
                      </p>
                      <p className="mt-0.5 truncate text-xs text-faint" title={p.gate_reason_text ?? undefined}>{firstSentence(p.gate_reason_text)}</p>
                    </div>
                  </div>
                  <div className={CELL}><Standing level={p.sla.escalation_level} name={p.sla.escalation_level_name} risk={p.sla.risk_label} /></div>
                  <div className={`${CELL} lg:pr-5 lg:text-right`}><Link to={ticketLink(p.ticket_id)} className={DECIDE}>Decide</Link></div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <div className={`grid items-start gap-4 ${silent.length ? "2xl:grid-cols-2" : ""}`}>
        <section className={`${CARD} p-4 text-sm`} data-testid="deadlines">
          <div className={HEADING}><h2 className="font-semibold">Closest to their deadline</h2><Link className={MORE} to="/officer/sla">SLA board</Link></div>
          {data.at_risk.length === 0 ? <p className="mt-2 text-muted">No open tickets.</p> : (
            <ul className="mt-2 divide-y divide-line">
              {data.at_risk.map((r) => {
                const tone = r.overdue ? "late" : r.sla_used >= 0.75 ? "soon" : "ok";
                return (
                  <li key={r.ticket_id}>
                    <Link to={ticketLink(r.ticket_id)} className="grid grid-cols-[7.5rem_minmax(0,1fr)_auto] items-center gap-x-3 py-2 hover:bg-raised sm:grid-cols-[7.5rem_minmax(0,1fr)_4rem_auto]">
                      <span className={`${NUMBER} font-semibold`}>{r.incident ? r.incident.id : r.ticket_id}</span>
                      <span className="truncate text-muted" title={r.department ?? undefined}>
                        {[r.category ?? r.department ?? "No department yet", r.place].filter(Boolean).join(" · ")}{r.incident && <span className="text-faint"> · filed {r.incident.count} times</span>}
                      </span>
                      <span className="hidden h-1.5 overflow-hidden rounded-full bg-line sm:block"><span className={`block h-full rounded-full ${METER[tone]}`} style={{ width: `${Math.min(1, Math.max(0.04, r.sla_used)) * 100}%` }} /></span>
                      <span className={`whitespace-nowrap text-xs font-semibold ${tone === "late" ? "text-danger-text" : tone === "soon" ? "text-warn-text" : "text-muted"}`}>
                        {r.escalation_level > 0 && <span className="mr-1.5 rounded-full bg-danger px-1.5 py-0.5 text-[0.6875rem] text-white">L{r.escalation_level}</span>}
                        {deadlineWords({ due_at: r.due_at ?? null, overdue: r.overdue } as Parameters<typeof deadlineWords>[0], now)}
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {silent.length > 0 && (
          <section className={`${CARD} p-4 text-sm`} data-testid="silent">
            <h2 className="font-semibold">Urgent, and the citizen is not replying</h2>
            <ShowMore items={silent} first={3} noun="complaints">
              {(shown) => (
                <ul className="mt-2 divide-y divide-line">
                  {shown.map((s) => (
                    <li key={`${s.ticket_id}:${s.since}`}>
                      <Link to={ticketLink(s.ticket_id)} className="grid grid-cols-[7.5rem_minmax(0,1fr)_auto] items-center gap-x-3 py-2 hover:bg-raised">
                        <span className={`${NUMBER} font-semibold`}>{s.ticket_id}</span>
                        <span className="truncate text-muted" title={s.reason}>{firstSentence(s.reason)}</span>
                        <span className="whitespace-nowrap text-xs font-semibold">{silentFor(s.since, now)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </ShowMore>
            <p className="mt-2 text-xs text-faint">A person should try to reach them. Silence is not agreement: the complaint stays open.</p>
          </section>
        )}
      </div>

      <section className="space-y-2" data-testid="glance">
        <div className={HEADING}><h2 className={EYEBROW}>Today at a glance</h2><Link className={MORE} to="/officer/analytics">Analytics</Link></div>
        <div className={`${CARD} grid grid-cols-2 overflow-hidden sm:grid-cols-3 2xl:flex`}>
          {data.week && (
            <div className="col-span-2 border-b border-line p-4 sm:col-span-3 2xl:w-56 2xl:shrink-0 2xl:border-b-0 2xl:border-r">
              <p className="mb-2 text-xs font-semibold text-muted">Filed and resolved · last 7 days</p>
              <WeekBars week={data.week} />
            </div>
          )}
          {glance.map((g) => (
            <Link key={g.key} to={g.to} data-testid={`glance-${g.key}`} className={`border-line p-4 hover:bg-raised 2xl:flex-1 2xl:border-l 2xl:first:border-l-0 ${g.strong ? "bg-brand-soft/40" : ""}`}>
              <span className={`block text-2xl font-bold leading-none tabular-nums ${g.strong ? "text-brand-text" : ""}`}>{g.value}</span>
              <span className="mt-1.5 block text-sm text-muted">{g.name}</span>
              {g.note && <span className="block text-xs text-faint">{g.note}</span>}
            </Link>
          ))}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className={EYEBROW}>Briefing and notes</h2>
        <BriefingCard briefing={data.briefing} busy={writing} onRefresh={onWrite} />
        <div className={`${CARD} p-4`}>
          <CardHead className="mb-3" title="Worth a look" info="Made by counting, not by the AI. Nothing here changed a ticket." />
          <ShowMore items={data.insights} first={4} noun="notes">{(shown) => <InsightList items={shown} onDismiss={onDismiss} />}</ShowMore>
        </div>
      </section>
    </>
  );
}

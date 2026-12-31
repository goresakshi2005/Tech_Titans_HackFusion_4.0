import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../shared/api";
import { ChartCard, percent, RankedBars, Stat, type Ranked } from "../ui/charts";
import VolumeChart from "../ui/VolumeChart";
import { Button, CARD, CardHead, Skeleton, TD, TR } from "../ui/kit";
import { review, type Analytics as Data } from "./api";
import WithToken, { Alert, useRefusal } from "./WithToken";

const RANGES: [string, string][] = [["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last 12 months"]];
const TOP = 8;

export default function Analytics() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [days, setDays] = useState("30");
  const [department, setDepartment] = useState("");
  const [departments, setDepartments] = useState<{ id: string; name: string }[]>([]);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<unknown>(null);
  const refused = useRefusal(error, onRefused);

  const load = useCallback(() => {
    review.analytics(auth, days, department).then((d) => {
      setData(d);
      setError(null);
    }, setError);
  }, [auth, days, department]);
  useEffect(load, [load]);
  useEffect(() => {
    api.departments().then((rows) => setDepartments(rows.map((d) => ({ id: String(d.department_id), name: String(d.department_name) }))), () => {});
  }, []);

  const select = "rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 text-sm text-ink";
  return (
    <div className="space-y-4">
      {/* One row of filters above everything they change. */}
      <div className="flex flex-wrap items-center gap-3">
        <select data-testid="range" aria-label="Period" className={select} value={days} onChange={(e) => setDays(e.target.value)}>
          {RANGES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select>
        <select data-testid="department" aria-label="Department" className={`${select} max-w-64`} value={department} onChange={(e) => setDepartment(e.target.value)}>
          <option value="">All departments</option>
          {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
        <Button size="sm" className="ml-auto" onClick={load}><RefreshCw className="size-4" aria-hidden />Refresh</Button>
      </div>
      {error !== null && !refused && <Alert>The figures could not be loaded.</Alert>}
      {!data && error === null && <Skeleton rows={6} />}
      {data && <View data={data} />}
    </div>
  );
}

/** Folds the tail into one row, so the chart never grows past what can be read. */
export function topRows(rows: { name: string; count: number }[], top = TOP): Ranked[] {
  const shown: Ranked[] = rows.slice(0, top).map((r) => ({ name: r.name, value: r.count }));
  const rest = rows.slice(top);
  if (rest.length) shown.push({ name: `Other (${rest.length} kinds)`, value: rest.reduce((sum, r) => sum + r.count, 0) });
  return shown;
}

/** How citizens rated the resolutions of this period. Numbers only: a citizen's words are on their own ticket. */
export function SatisfactionCard({ s }: { s: NonNullable<Data["satisfaction"]> }) {
  const most = Math.max(1, ...s.by_rating.map((r) => r.count));
  return (
    <section className={`${CARD} overflow-hidden`} data-testid="satisfaction">
      <CardHead className="px-4 py-3" title="Citizen satisfaction" info="With every answer to a resolution the citizen gives 1 to 5 stars. Counts and averages only; the reasons are on each ticket." />
      {s.rated === 0 ? <p className="border-t border-line px-4 py-6 text-sm text-muted">No resolution was rated in this period.</p> : (
        <div className="grid gap-4 border-t border-line p-4 lg:grid-cols-[minmax(0,16rem)_minmax(0,1fr)]">
          <div>
            <p className="text-3xl font-semibold tabular-nums">{s.average?.toFixed(1)} <span className="text-base font-normal text-muted">of 5</span></p>
            <p className="text-sm text-muted">from {s.rated} rating{s.rated === 1 ? "" : "s"} · {s.not_fixed} said &ldquo;not fixed&rdquo; ({percent(s.not_fixed_share)})</p>
            <ul className="mt-3 space-y-1 text-sm">
              {[...s.by_rating].reverse().map((r) => (
                <li key={r.rating} className="grid grid-cols-[3.5rem_minmax(0,1fr)_2rem] items-center gap-2 tabular-nums">
                  <span>{r.rating} star{r.rating === 1 ? "" : "s"}</span>
                  <span className="h-2 overflow-hidden rounded-full bg-raised"><span className="block h-full rounded-full bg-brand" style={{ width: `${(r.count / most) * 100}%` }} /></span>
                  <span className="text-right">{r.count}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-raised text-xs uppercase tracking-wide text-muted">
                <tr>{["Department", "Ratings", "Average", "Not fixed", "1 or 2 stars"].map((h) => <th key={h} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">{h}</th>)}</tr>
              </thead>
              <tbody>
                {s.by_department.map((d) => (
                  <tr key={d.name} className={`${TR} tabular-nums`}>
                    <td className={TD}>{d.name}</td>
                    <td className={TD}>{d.rated}</td>
                    <td className={`${TD} ${d.average !== null && d.average < 3 ? "font-semibold text-danger-text" : ""}`}>{d.average?.toFixed(1) ?? "–"}</td>
                    <td className={TD}>{d.not_fixed} ({percent(d.not_fixed_share)})</td>
                    <td className={TD}>{d.low}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}

export function View({ data }: { data: Data }) {
  const { totals, rates } = data;
  const of = (n: number, what: string) => `from ${n} ${what}`;
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" data-testid="analytics-tiles">
        <Stat label="Received" value={totals.received} note={`${totals.open} open, ${totals.closed} closed, ${totals.rejected} rejected`} />
        <Stat label="Typical days to close" value={rates.median_resolve_days === null ? "–" : rates.median_resolve_days.toFixed(1)} note={of(rates.closed_n, "closed")} />
        <Stat label="Resolved on time" value={percent(rates.sla_compliance)} note={of(rates.sla_n, "with a resolution and a deadline")} />
        <Stat label="Automatic lane" value={percent(rates.ai_lane_share)} note={of(rates.decided_n, "received")} />
        <Stat label="Reopened after a fix" value={percent(rates.reopen_rate)} note={of(rates.reached_fix_n, "that reached a fix")} />
      </div>
      <ChartCard
        title="Complaints per day"
        note="By the lane each one took. Days are counted in India Standard Time."
        table={{ columns: ["Day", "Automatic lane", "With an officer"], rows: data.volume.filter((d) => d.auto + d.human > 0).map((d) => [d.day, d.auto, d.human]) }}
      >
        <VolumeChart data={data.volume} />
      </ChartCard>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <ChartCard title="By kind of problem" note="Protected categories are counted together and never listed one by one.">
          <RankedBars rows={topRows(data.by_category)} unit="complaints" />
        </ChartCard>
        <ChartCard title="By department" note="Complaints received in this period.">
          <RankedBars rows={data.by_department.map((d) => ({ name: d.name, value: d.received, hint: `${d.open} open` }))} unit="complaints" />
        </ChartCard>
      </div>
      {data.satisfaction && <SatisfactionCard s={data.satisfaction} />}
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <section className={`${CARD} overflow-hidden`}>
          <CardHead className="px-4 py-3" title="Where work is stuck" info="Open complaints of this period by department: how many are past their deadline, and how old the typical one is." />
          <div className="overflow-x-auto border-t border-line">
            <table className="w-full text-left text-sm">
              <thead className="bg-raised text-xs uppercase tracking-wide text-muted">
                <tr>{["Department", "Open", "Overdue", "Share", "Typical age"].map((h) => <th key={h} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">{h}</th>)}</tr>
              </thead>
              <tbody>
                {data.by_department.filter((d) => d.open > 0).map((d) => (
                  <tr key={d.name} className={`${TR} tabular-nums`}>
                    <td className={TD}>{d.name}</td>
                    <td className={TD}>{d.open}</td>
                    <td className={`${TD} ${d.overdue ? "font-semibold text-danger-text" : ""}`}>{d.overdue}</td>
                    <td className={TD}>{percent(d.breach_share)}</td>
                    <td className={TD}>{d.median_age_days === null || d.median_age_days === undefined ? "–" : `${d.median_age_days.toFixed(1)} d`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <ChartCard title="Open work by assignee" note="The duty officers named in the category master.">
          <RankedBars rows={data.by_assignee.map((a) => ({ name: a.assignee, value: a.open }))} unit="open complaints" />
        </ChartCard>
      </div>
    </>
  );
}

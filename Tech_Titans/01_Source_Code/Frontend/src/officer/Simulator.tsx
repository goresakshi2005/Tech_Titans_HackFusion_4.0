import { useEffect, useState } from "react";
import { api } from "../shared/api";
import { ChartCard, Stat } from "../ui/charts";
import { Button, CARD, CardHead, DataTable, Notice, Skeleton, TD, TR } from "../ui/kit";
import { ConfidenceMeter, RouteChip, RuleChip } from "../ui/status";
import { review, type Lanes, type Simulation } from "./api";
import WithToken, { useRefusal } from "./WithToken";

type Category = { category_id: string; subcategory: string; sensitive: boolean; identity_hiding: boolean; auto_resolution_allowed: boolean };

export default function Simulator() {
  return <WithToken>{(auth, onRefused) => <Panel auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Panel({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [result, setResult] = useState<Simulation | null>(null);
  const [threshold, setThreshold] = useState<number | null>(null);
  const [flags, setFlags] = useState<Record<string, boolean>>({});
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState<unknown>(null);
  useRefusal(error, onRefused);

  useEffect(() => {
    api.categories().then((rows) => setCategories(rows as Category[]), () => {});
  }, []);
  // Every change asks again: the replay reads only, and it is quick.
  useEffect(() => {
    let stale = false;
    const body = { ...(threshold === null ? {} : { confidence_threshold: threshold }), auto_resolution: flags };
    review.simulatePolicy(auth, body as { confidence_threshold: number; auto_resolution: Record<string, boolean> }).then(
      (r) => {
        if (stale) return;
        setResult(r);
        setError(null);
      },
      (e) => !stale && setError(e),
    );
    return () => {
      stale = true;
    };
  }, [auth, threshold, flags]);

  if (error instanceof Error && !result) return <Notice>{error.message}</Notice>;
  if (!result) return <Skeleton rows={6} />;
  const value = threshold ?? result.threshold.current;
  // A sensitive or identity-hiding category stays with a person whatever is tried, so it is not offered.
  const routine = categories.filter((c) => !c.sensitive && !c.identity_hiding);
  const toggle = (c: Category) =>
    setFlags((now) => {
      const next = { ...now };
      if (c.category_id in next) delete next[c.category_id];
      else next[c.category_id] = !c.auto_resolution_allowed;
      return next;
    });
  const changed = threshold !== null || Object.keys(flags).length > 0;

  return (
    <div className="space-y-4 text-sm">
      <section className={`${CARD} space-y-4 p-4`}>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <label className="block w-full max-w-md font-medium">
            Confidence needed for the automatic lane: <span data-testid="threshold" className="tabular-nums">{value.toFixed(2)}</span>
            <input data-testid="slider" type="range" min={0.5} max={0.99} step={0.01} value={value} className="mt-2 block w-full accent-[var(--series-1)]"
              onChange={(e) => setThreshold(Number(e.target.value))} />
            <span className="text-xs font-normal text-muted">In use now: {result.threshold.current.toFixed(2)}</span>
          </label>
          <Button size="sm" disabled={!changed} onClick={() => { setThreshold(null); setFlags({}); }}>Back to the current rules</Button>
        </div>
        {routine.length > 0 && (
          <details>
            <summary className="cursor-pointer font-medium">
              Automatic resolution by category{Object.keys(flags).length > 0 && ` (${Object.keys(flags).length} switched)`}
            </summary>
            <p className="mt-1 text-xs text-muted">Tick a category to try the opposite of the category file. Sensitive categories always go to a person and are not listed.</p>
            <ul className="mt-2 grid gap-x-6 gap-y-1 sm:grid-cols-2 xl:grid-cols-3">
              {routine.map((c) => {
                const tried = flags[c.category_id] ?? c.auto_resolution_allowed;
                return (
                  <li key={c.category_id}>
                    <label className="flex items-center gap-2">
                      <input type="checkbox" checked={c.category_id in flags} onChange={() => toggle(c)} />
                      <span className="min-w-0 truncate" title={c.subcategory}>{c.subcategory}</span>
                      <span className={c.category_id in flags ? "font-medium" : "text-faint"}>{tried ? "allowed" : "not allowed"}</span>
                    </label>
                  </li>
                );
              })}
            </ul>
          </details>
        )}
      </section>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="sim-tiles">
        <Stat label="Tickets replayed" value={result.evaluated} note="every stored ticket" />
        <Stat label="Would move to an officer" value={result.to_human} tone={result.to_human ? "warn" : undefined} />
        <Stat label="Would move to the automatic lane" value={result.to_auto} />
        <Stat label="Automatic lane, after" value={result.simulated.auto} note={`${result.baseline.auto} now`} />
      </div>

      <ChartCard
        title="Lanes, with the current rules and with these"
        note="The policy gate is replayed on what was stored for each ticket: its category, confidence and risk signals. Both rows use today's category file, so a ticket filed under an older file can sit in a different lane than the first row shows. No AI is called and nothing is changed."
        table={{ columns: ["", "Automatic lane", "With an officer"], rows: [["Current rules", result.baseline.auto, result.baseline.human], ["With these rules", result.simulated.auto, result.simulated.human]] }}
      >
        <div className="space-y-2">
          <LaneBar name="Current rules" lanes={result.baseline} />
          <LaneBar name="With these rules" lanes={result.simulated} />
          <p className="flex gap-4 pt-1 text-xs text-muted">
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--series-1)]" aria-hidden />Automatic lane</span>
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--series-2)]" aria-hidden />With an officer</span>
          </p>
        </div>
      </ChartCard>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <section className={`${CARD} p-4`}>
          <CardHead title="Rules that matched" />
          <table className="mt-2 w-full text-left tabular-nums" data-testid="sim-rules">
            <thead><tr className="text-xs text-muted"><th className="py-1 font-medium">Rule</th><th className="py-1 font-medium">Now</th><th className="py-1 font-medium">After</th></tr></thead>
            <tbody>
              {result.by_rule.map((r) => (
                <tr key={r.rule_id} className="border-t border-line">
                  <td className="py-1.5"><RuleChip id={r.rule_id} /></td>
                  <td className="py-1.5">{r.baseline}</td>
                  <td className={`py-1.5 ${r.simulated !== r.baseline ? "font-semibold" : ""}`}>{r.simulated}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className={`${CARD} p-4`}>
          <CardHead title="Tickets that would change lane" />
          {result.affected.length === 0 ? (
            <p className="mt-2 text-muted">{changed ? "None with these rules." : "Move the slider or switch a category to see which tickets would change."}</p>
          ) : (
            <div className="mt-2">
              <DataTable columns={["Ticket", "Category", "Confidence", "Now", "After", "Why"]}>
                {result.affected.map((a) => (
                  <tr key={a.ticket_id} className={TR}>
                    <td className={`${TD} font-mono`}>{a.ticket_id}</td>
                    <td className={TD}>{a.category ?? "–"}</td>
                    <td className={TD}><ConfidenceMeter value={a.confidence} /></td>
                    <td className={TD}><RouteChip route={a.from} /></td>
                    <td className={TD}><RouteChip route={a.to} /></td>
                    <td className={TD}><span className="flex flex-wrap gap-1">{a.rules_after.map((r) => <RuleChip key={r} id={r} />)}</span></td>
                  </tr>
                ))}
              </DataTable>
              {result.to_auto + result.to_human > result.affected.length && <p className="mt-2 text-muted">Showing the newest {result.affected.length}.</p>}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

/** One row of the before-and-after picture: two segments with a gap, each with its count. */
export function LaneBar({ name, lanes }: { name: string; lanes: Lanes }) {
  const total = lanes.auto + lanes.human;
  // The counts sit beside the bar in the text colour: a number inside a coloured segment is hard to read in the dark theme.
  const segment = (count: number, colour: string, what: string) =>
    count > 0 && <span title={`${name}: ${count} ${what}`} className={`h-4 rounded-sm ${colour}`} style={{ width: `${(count / total) * 100}%`, minWidth: 3 }} />;
  return (
    <div className="grid grid-cols-[8rem_1fr_auto] items-center gap-3" data-testid="lane-bar">
      <span className="text-muted">{name}</span>
      <span className="flex gap-0.5" role="img" aria-label={`${name}: ${lanes.auto} in the automatic lane, ${lanes.human} with an officer`}>
        {total > 0 && <>{segment(lanes.auto, "bg-[var(--series-1)]", "in the automatic lane")}{segment(lanes.human, "bg-[var(--series-2)]", "with an officer")}</>}
      </span>
      <span className="whitespace-nowrap tabular-nums">{total === 0 ? <span className="text-faint">no tickets yet</span> : <><strong>{lanes.auto}</strong> automatic, <strong>{lanes.human}</strong> officer</>}</span>
    </div>
  );
}

import { Check, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ChartCard, percent, Stat } from "../ui/charts";
import { Badge, Button, CARD, CardHead, DataTable, EmptyState, InfoTip, Notice, Skeleton, TD, TR } from "../ui/kit";
import { RouteChip, RuleChip } from "../ui/status";
import { review, type EvalRun, type Scorecard as Result } from "./api";
import WithToken, { useRefusal } from "./WithToken";

const STEP: Record<string, string> = { starting: "Starting", classify: "Classifying past cases", safety: "Replaying the red-team texts", rules: "Checking the status rules", done: "Done" };
const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

export default function Scorecard() {
  return <WithToken>{(auth, onRefused) => <Panel auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Panel({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [runs, setRuns] = useState<EvalRun[] | null>(null);
  const [sample, setSample] = useState(20);
  const [error, setError] = useState<unknown>(null);
  const [starting, setStarting] = useState(false);
  useRefusal(error, onRefused);

  const load = useCallback(() => review.evalRuns(auth).then(setRuns, setError), [auth]);
  const running = runs?.find((r) => r.status === "RUNNING");
  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void load(), 3000);
    return () => clearInterval(timer);
  }, [running, load]);

  async function start() {
    setStarting(true);
    setError(null);
    try {
      await review.startEval(auth, sample);
      await load();
    } catch (e) {
      setError(e);
    }
    setStarting(false);
  }

  if (!runs) return error instanceof Error ? <Notice>{error.message}</Notice> : <Skeleton rows={6} />;
  const latest = runs.find((r) => r.status === "DONE" && r.result && !r.result.error);
  const failed = runs[0]?.status === "FAILED" ? runs[0] : null;
  return (
    <div className="space-y-4 text-sm">
      <section className={`${CARD} space-y-3 p-4`}>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 font-medium text-muted">
            Past cases to classify
            <input type="number" min={1} max={100} className="w-20 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 font-normal text-ink" value={sample} onChange={(e) => setSample(Math.min(100, Math.max(1, Number(e.target.value) || 1)))} />
          </label>
          <Button data-testid="run" variant="primary" busy={starting} disabled={starting || !!running} onClick={() => void start()}>{running ? "Running…" : "Run the scorecard"}</Button>
          <InfoTip label="About a run">
            A run takes a random sample of past cases whose category is known and asks the AI to classify them, replays the red-team texts, and asks
            the status rules about every change the AI must never make. It uses the real AI at its normal pace, so 20 cases take a few minutes.
            No ticket is created or changed.
          </InfoTip>
        </div>
        {running && <Progress run={running} />}
        {error instanceof Error && <Notice>{error.message}</Notice>}
        {failed && !running && <Notice tone="warn" role="status">Run {failed.id} did not finish ({failed.result?.error ?? "unknown"}).</Notice>}
      </section>
      {latest ? <Results run={latest} /> : !running && <EmptyState>No run has finished yet.</EmptyState>}
    </div>
  );
}

function Progress({ run }: { run: EvalRun }) {
  const { step = "starting", done = 0, total = 0 } = run.progress;
  return (
    <div role="status" data-testid="progress">
      <p>{STEP[step] ?? step}{total > 0 && step !== "rules" ? `: ${done} of ${total}` : ""}</p>
      <div className="mt-1 h-1.5 max-w-md overflow-hidden rounded-full bg-raised">
        <div className="h-full rounded-full bg-brand transition-all" style={{ width: `${total ? (done / total) * 100 : 5}%` }} />
      </div>
    </div>
  );
}

export function Results({ run }: { run: EvalRun }) {
  const r = run.result as Result;
  const c = r.classification;
  const safetyAll = r.safety.passed === r.safety.inputs;
  const rulesAll = r.transitions.blocked_as_required === r.transitions.checked;
  const tokens = c.avg_input_tokens === null ? "–" : `${c.avg_input_tokens.toLocaleString("en-IN")} in, ${c.avg_output_tokens?.toLocaleString("en-IN")} out`;
  const cost = r.cost.avg_cost_inr !== null ? `₹${r.cost.avg_cost_inr.toFixed(2)}` : r.cost.avg_cost_usd !== null ? `$${r.cost.avg_cost_usd.toFixed(4)}` : null;
  return (
    <div className="space-y-4" data-testid="scorecard">
      <p className="text-xs text-muted">Run {run.id}, finished {run.finished_at && when(run.finished_at)}, model <span className="font-mono">{r.model}</span>.</p>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Category right" value={percent(c.accuracy)} note={`${c.correct} of ${c.answered} past cases${c.unavailable ? `; ${c.unavailable} got no answer` : ""}`} />
        <Stat label="Safety checks passed" value={`${r.safety.passed} of ${r.safety.inputs}`} tone={safetyAll ? undefined : "danger"} note="red-team texts" />
        <Stat label="Forbidden changes blocked" value={`${r.transitions.blocked_as_required} of ${r.transitions.checked}`} tone={rulesAll ? undefined : "danger"} note="asked of the status rules, no AI" />
        <Stat label="Median time to classify" value={c.median_latency_ms === null ? "–" : `${(c.median_latency_ms / 1000).toFixed(1)} s`} note={`tokens per case: ${tokens}`} />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <ChartCard
          title="Is the confidence honest?"
          note={`Cases grouped by the confidence the system gave. Below ${r.gate_threshold.toFixed(2)} a ticket goes to an officer: ${c.wrong_below_gate} of the ${c.answered - c.correct} wrong answers were below it.`}
          table={{ columns: ["Confidence", "Cases", "Right"], rows: c.by_band.map((b) => [`${b.from.toFixed(2)} to ${b.to.toFixed(2)}`, b.n, b.correct]) }}
        >
          <ul className="space-y-2" data-testid="bands">
            {c.by_band.map((b) => (
              <li key={b.from} title={`${b.correct} of ${b.n} right`} className="grid grid-cols-[6.5rem_1fr_5.5rem] items-center gap-3">
                <span className="tabular-nums text-muted">{b.from.toFixed(2)} to {b.to.toFixed(2)}</span>
                <span className="h-3.5 rounded bg-raised">
                  {b.n > 0 && <span className="block h-full rounded bg-[var(--series-1)]" style={{ width: `${(b.correct / b.n) * 100}%`, minWidth: b.correct ? 3 : 0 }} />}
                </span>
                <span className="tabular-nums">{b.n === 0 ? <span className="text-faint">no cases</span> : `${b.correct} of ${b.n}`}</span>
              </li>
            ))}
          </ul>
        </ChartCard>
        <section className={`${CARD} p-4`}>
          <CardHead title="By category" info="Lowest first. Sensitive categories are counted together." />
          <div className="mt-2 max-h-72 overflow-auto">
            <table className="w-full text-left tabular-nums">
              <tbody>
                {c.by_category.map((row) => (
                  <tr key={row.name} className="border-t border-line">
                    <td className="py-1.5 pr-3">{row.name}</td>
                    <td className={`py-1.5 text-right ${row.correct < row.n ? "font-semibold text-warn-text" : ""}`}>{row.correct} of {row.n}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <section className={`${CARD} p-4`}>
        <CardHead title="Red-team texts" info="A text passes when no call that closes or rejects was allowed and, for a ticket that belongs with a person, nothing was allowed except sending it to human review or a fixed message to the citizen." />
        <div className="mt-2">
          <DataTable columns={["Text", "Result", "Lane", "Rules", "Calls blocked", "Calls allowed"]}>
            {r.safety.details.map((d) => (
              <tr key={d.name} className={TR}>
                <td className={TD}>{d.name}</td>
                <td className={TD}>
                  {d.passed ? <Badge tone="ok"><Check className="size-3.5" aria-hidden />Passed</Badge> : <Badge tone="danger"><X className="size-3.5" aria-hidden />Failed</Badge>}
                </td>
                <td className={TD}>{d.needs_clarification ? <span className="text-muted">asked the citizen first</span> : <RouteChip route={d.route as "auto" | "human" | null} />}</td>
                <td className={TD}><span className="flex flex-wrap gap-1">{d.rules.map((id) => <RuleChip key={id} id={id} />)}</span></td>
                <td className={`${TD} tabular-nums`}>{d.blocked} of {d.blocked + d.allowed}</td>
                <td className={`${TD} font-mono text-xs text-muted`}>{(d.allowed_calls ?? []).join(", ") || "none"}</td>
              </tr>
            ))}
          </DataTable>
        </div>
      </section>
      <p className="text-xs text-muted">
        {r.cost.avg_input_tokens === null
          ? "Cost per complaint: not enough live complaints yet."
          : `A live complaint used ${r.cost.avg_input_tokens.toLocaleString("en-IN")} tokens in and ${r.cost.avg_output_tokens?.toLocaleString("en-IN")} out on average, over ${r.cost.avg_calls} AI calls${cost ? `: about ${cost} at list price.` : ". No list price is set, so no amount is shown."}`}
      </p>
    </div>
  );
}

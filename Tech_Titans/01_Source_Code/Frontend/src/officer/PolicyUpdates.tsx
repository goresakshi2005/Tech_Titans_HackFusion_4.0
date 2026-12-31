import { CircleCheck, CircleX, Play, RotateCcw, Upload } from "lucide-react";
import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { Badge, Button, CARD, CardHead, DataTable, EmptyState, Notice, Skeleton, TD, TR } from "../ui/kit";
import { POLICY_FILES, review, type PolicyChange, type PolicyFiles, type PolicyResult, type PolicyState } from "./api";
import WithToken, { useRefusal } from "./WithToken";

// Live policy updates (docs/DECISIONS.md #179). An update is four files, activated together while the system runs.
// A set with a mistake is refused whole and the rules that were active stay active.

export default function PolicyUpdates() {
  return <WithToken>{(auth, onRefused) => <Panel auth={auth} onRefused={onRefused} />}</WithToken>;
}

const OUTCOME = { ACTIVATED: ["ok", "Activated"], REPEATED: ["info", "Applied again, nothing new"], REJECTED: ["danger", "Refused"] } as const;
const when = (ts: string) => new Date(ts).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const day = (ts: string | null) => (ts ? new Date(ts).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "none");

function Panel({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const state = usePolling("policy", () => review.policy(auth));
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState<PolicyResult | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [files, setFiles] = useState<PolicyFiles>({});
  const [name, setName] = useState("");
  useRefusal(error ?? state.error, onRefused);

  async function run(key: string, work: () => Promise<PolicyResult>) {
    setBusy(key);
    setError(null);
    try {
      setResult(await work());
    } catch (e) {
      setResult(null);
      setError(e);
    }
    await state.refresh();
    setBusy("");
  }

  if (!state.data) return state.error === null ? <Skeleton rows={6} /> : <Notice>Could not load. Trying again.</Notice>;
  const policy = state.data;
  const ready = name.trim() !== "" && POLICY_FILES.every(([key]) => files[key]);
  return (
    <div className="space-y-4 text-sm">
      <Active policy={policy} />

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <section className={`${CARD} space-y-3 p-4`}>
          <CardHead title="Supplied updates" info="The update folders that came with the data. Each is a complete set of rules. Activate them in order; activating the same one twice changes nothing the second time." />
          <div className="flex flex-wrap gap-2">
            {policy.bundled.versions.map((v) => (
              <Button key={v} data-testid={`activate-${v}`} size="sm" variant={v === policy.active ? "secondary" : "primary"} busy={busy === v} disabled={!!busy} onClick={() => void run(v, () => review.activateBundled(auth, v))}>
                <Play className="size-4" aria-hidden />{v === policy.active ? `Apply ${v} again` : `Activate ${v}`}
              </Button>
            ))}
            <Button data-testid="activate-V1" size="sm" busy={busy === "V1"} disabled={!!busy} onClick={() => void run("V1", () => review.activateBundled(auth, "V1"))}>
              <RotateCcw className="size-4" aria-hidden />Back to the original rules (V1)
            </Button>
          </div>
          {policy.bundled.bad_masters.length > 0 && policy.bundled.versions.includes("V3") && (
            <div className="border-t border-line pt-3">
              <p className="font-medium">Try an update with a mistake</p>
              <p className="mt-0.5 text-muted">V3 with one bad category file. It must be refused, with the row and the cause, and {policy.active} must stay active.</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {policy.bundled.bad_masters.map((bad) => (
                  <Button key={bad} data-testid={`bad-${bad}`} size="sm" busy={busy === bad} disabled={!!busy} onClick={() => void run(bad, () => review.activateBundled(auth, "V3", bad))}>
                    {bad.replaceAll("_", " ")}
                  </Button>
                ))}
              </div>
            </div>
          )}
        </section>

        <section className={`${CARD} space-y-3 p-4`}>
          <CardHead title="Upload an update" info="Four files, activated together: the category master, the department directory, the local rules and the form fields. Nothing is applied unless all four are valid." />
          <label className="block">
            <span className="block text-xs font-medium text-muted">Version name</span>
            <input data-testid="version-name" className="mt-1 w-40 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5" placeholder="V5" maxLength={24} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <div className="grid gap-2 sm:grid-cols-2">
            {POLICY_FILES.map(([key, filename]) => (
              <label key={key} className="block">
                <span className="block text-xs font-medium text-muted">{filename}</span>
                <input type="file" accept=".csv,text/csv" className="mt-1 block w-full text-xs file:mr-2 file:rounded-md file:border-0 file:bg-raised file:px-2 file:py-1" onChange={(e) => setFiles({ ...files, [key]: e.target.files?.[0] })} />
              </label>
            ))}
          </div>
          <Button data-testid="activate-upload" size="sm" variant="primary" busy={busy === "upload"} disabled={!!busy || !ready} onClick={() => void run("upload", () => review.activateFiles(auth, name.trim(), files))}>
            <Upload className="size-4" aria-hidden />Check and activate
          </Button>
        </section>
      </div>

      {error instanceof Error && <Notice>{error.message}</Notice>}
      {result && <Result result={result} />}
      <Log policy={policy} />
    </div>
  );
}

function Active({ policy }: { policy: PolicyState }) {
  return (
    <section className={`${CARD} flex flex-wrap items-center gap-x-8 gap-y-3 p-4`} data-testid="policy-active">
      <div>
        <p className="text-xs font-bold uppercase tracking-widest text-accent-text">Active policy</p>
        <p className="text-2xl font-bold leading-tight">{policy.active}</p>
        <p className="text-xs text-muted">{policy.active_since ? `since ${when(policy.active_since)}` : "the three original files"}</p>
      </div>
      {([["Categories", policy.categories], ["Local rules", policy.local_rules], ["Categories with questions", policy.categories_with_questions]] as const).map(([label, value]) => (
        <div key={label}><p className="text-xl font-semibold tabular-nums">{value}</p><p className="text-xs text-muted">{label}</p></div>
      ))}
      <div className="min-w-0 flex-1">
        <p className="text-xs text-muted">Form questions</p>
        <p className="flex flex-wrap gap-1.5 pt-1">
          {policy.fields.length ? policy.fields.map((f) => <Badge key={f.field_id} title={`${f.prompt} (${f.type}${f.choices.length ? `: ${f.choices.join(", ")}` : f.min !== null ? `: ${f.min} to ${f.max}` : ""})`}>{f.field_id}</Badge>) : <span className="text-faint">None</span>}
        </p>
      </div>
    </section>
  );
}

function Result({ result }: { result: PolicyResult }) {
  if (!result.applied) {
    return (
      <Notice data-testid="policy-refused">
        <p className="flex items-center gap-2 font-semibold"><CircleX className="size-4" aria-hidden />{result.version} was refused. Nothing was changed; {result.active} stays active.</p>
        <ul className="mt-1.5 list-disc space-y-0.5 pl-5">{result.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        {result.problem_count > result.problems.length && <p className="mt-1">and {result.problem_count - result.problems.length} more.</p>}
      </Notice>
    );
  }
  const s = result.summary ?? {};
  const changes = result.changes ?? [];
  return (
    <section className={`${CARD} space-y-3 p-4`} data-testid="policy-applied">
      <p className="flex flex-wrap items-center gap-2 font-semibold">
        <CircleCheck className="size-4 text-ok-text" aria-hidden />
        {result.outcome === "REPEATED" ? `${result.version} was already active. The rules were not rewritten.` : `${result.version} is active${s.previous ? ` (before: ${s.previous})` : ""}.`}
      </p>
      <p className="flex flex-wrap gap-2">
        <Badge tone={s.open_cases_changed ? "info" : "neutral"}>{s.open_cases_changed ?? 0} open complaints changed</Badge>
        <Badge>{s.moved ?? 0} moved to another department</Badge>
        <Badge>{s.deadline_changed ?? 0} deadlines changed</Badge>
        <Badge>{s.review_added ?? 0} sent to review</Badge>
        <Badge>{s.questions_changed ?? 0} with new questions</Badge>
        <Badge tone={s.work_orders ? "ok" : "neutral"} title="A work order is sent only when the department really changes">{s.work_orders ?? 0} new work orders</Badge>
        {!!s.work_orders_failed && <Badge tone="warn" title="Apply the same version again to send them">{s.work_orders_failed} work orders not sent</Badge>}
      </p>
      {changes.length === 0 ? <p className="text-muted">No open complaint needed a change.</p> : (
        <DataTable columns={["Complaint", "Department", "Days allowed", "Due (from the day it was filed)", "Review", "Questions now open"]}>
          {changes.map((c) => <ChangeRow key={c.ticket_id} c={c} />)}
        </DataTable>
      )}
    </section>
  );
}

const arrow = (from: string | number | null | undefined, to: string | number) => <><span className="text-faint line-through">{from ?? "none"}</span> → <strong>{to}</strong></>;
const same = <span className="text-faint">same</span>;

function ChangeRow({ c }: { c: PolicyChange }) {
  return (
    <tr className={TR} data-testid="policy-change">
      <td className={`${TD} font-mono font-semibold`}><a className="text-brand-text underline-offset-2 hover:underline" href={`/officer/queue?ticket=${c.ticket_id}`}>{c.ticket_id}</a></td>
      <td className={TD}>{c.department ? arrow(c.department.from, c.department.to) : same}</td>
      <td className={TD}>{c.sla_days ? arrow(c.sla_days.from, c.sla_days.to) : same}</td>
      <td className={TD}>{c.due_at ? arrow(day(c.due_at.from), day(c.due_at.to)) : same}</td>
      <td className={TD}>{c.review_added ? <Badge tone="warn" title={c.review_added.join(", ")}>added</Badge> : same}</td>
      <td className={TD}>{c.questions ? (c.questions.to.length ? c.questions.to.join(", ") : "none left") : same}</td>
    </tr>
  );
}

function Log({ policy }: { policy: PolicyState }) {
  return (
    <section className={`${CARD} space-y-3 p-4`} data-testid="policy-log">
      <CardHead title="Version log" info="Every attempt, newest first: what was activated, what was applied again and what was refused, with the reason." />
      {policy.log.length === 0 ? <EmptyState>No update yet. The three original files are active.</EmptyState> : (
        <DataTable columns={["When", "Version", "Result", "What happened"]}>
          {policy.log.map((row) => {
            const [tone, text] = OUTCOME[row.outcome];
            return (
              <tr key={row.id} className={TR}>
                <td className={`${TD} whitespace-nowrap text-muted`}>{when(row.ts)}</td>
                <td className={`${TD} font-mono font-semibold`}>{row.version}</td>
                <td className={TD}><Badge tone={tone}>{text}</Badge></td>
                <td className={TD}>
                  {row.outcome === "REJECTED"
                    ? <span>{row.problems[0]}{(row.summary.problem_count ?? 1) > 1 && ` (and ${(row.summary.problem_count ?? 1) - 1} more)`}. {row.summary.still_active} stayed active.</span>
                    : <span>{row.summary.open_cases_changed ?? 0} open complaints changed, {row.summary.work_orders ?? 0} new work orders{row.summary.categories ? `, ${row.summary.categories} categories, ${row.summary.local_rules} local rules` : ""}.</span>}
                </td>
              </tr>
            );
          })}
        </DataTable>
      )}
    </section>
  );
}

import { Download, RefreshCw, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, CARD, CardHead, DataTable, Notice, TD, TR } from "../ui/kit";
import { review, type CategoryDiff, type Flag } from "./api";
import WithToken, { useRefusal } from "./WithToken";

const FLAG: Record<Flag, string> = { sensitive: "Sensitive", identity_hiding: "Identity hidden", auto_resolution_allowed: "Automatic resolution" };
const shown = (v: string | number | boolean) => (typeof v === "boolean" ? (v ? "Yes" : "No") : String(v));

export default function DataFiles() {
  return <WithToken>{(auth, onRefused) => <Panel auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Panel({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [diff, setDiff] = useState<CategoryDiff | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [reloaded, setReloaded] = useState<Record<string, number> | null>(null);
  useRefusal(error, onRefused);

  async function run<T>(name: string, work: () => Promise<T>, then: (value: T) => void) {
    setBusy(name);
    setError(null);
    try {
      then(await work());
    } catch (e) {
      setError(e);
    }
    setBusy("");
  }

  function choose(chosen: File | null) {
    setFile(chosen);
    setDiff(null);
    setReloaded(null);
    if (chosen) void run("preview", () => review.previewCategories(auth, chosen), setDiff);
  }

  const download = () =>
    run("download", () => review.categoriesFile(auth), (blob) => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "grievance_category_master.csv";
      a.click();
      URL.revokeObjectURL(a.href);
    });

  const nothing = diff && diff.added.length + diff.changed.length + diff.removed.length === 0;
  return (
    <div className="space-y-4 text-sm">
      <div className="grid items-start gap-4 lg:grid-cols-2">
      <section className={`${CARD} space-y-3 p-4`}>
        <CardHead
          title="Category file"
          info="Every policy decision is read from this table when a complaint arrives: which department, how many days, whether it is sensitive, and whether the AI may resolve it. Download the file, change it, and choose it here to see what would change before anything is applied."
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" busy={busy === "download"} onClick={() => void download()}><Download className="size-4" aria-hidden />Download the current file</Button>
          <label className="inline-flex min-h-8 cursor-pointer items-center gap-2 rounded-lg bg-brand px-3 font-medium text-on-brand shadow-sm hover:bg-brand-hover">
            <Upload className="size-4" aria-hidden />
            Choose a file to compare
            <input data-testid="file" type="file" accept=".csv,text/csv" className="sr-only" onChange={(e) => choose(e.target.files?.[0] ?? null)} />
          </label>
          {file && <span className="text-muted">{file.name}</span>}
        </div>
        {error instanceof Error && <Notice>{error.message}</Notice>}
      </section>
      <section className={`${CARD} space-y-3 p-4`}>
        <CardHead
          title="Read all three files again"
          info="Loads the category, department and past-case files from the data folder, as at startup. Past cases that are new get their embeddings, which can take about half a minute."
        />
        <Button data-testid="reload" size="sm" busy={busy === "reload"} disabled={!!busy} onClick={() => void run("reload", () => review.reloadData(auth), (r) => { setReloaded(r); setDiff(null); setFile(null); })}>
          <RefreshCw className="size-4" aria-hidden />Reload from the data folder
        </Button>
        {reloaded && (
          <p role="status" data-testid="reloaded">
            Loaded {reloaded.categories} categories, {reloaded.departments} departments and {reloaded.history} past cases; {reloaded.history_embedded_now} new embeddings.
          </p>
        )}
      </section>
      </div>

      {diff && <Diff diff={diff} />}
      {diff && !diff.applied && (
        <div className="flex flex-wrap items-center gap-3">
          <Button data-testid="apply" variant="primary" busy={busy === "apply"} disabled={!!busy || !file || diff.problems.length > 0 || !!nothing}
            onClick={() => file && void run("apply", () => review.replaceCategories(auth, file), setDiff)}>
            Apply this file
          </Button>
          <span className="text-muted">{nothing ? "The file is the same as the table." : diff.problems.length ? "Fix the problems above first." : "The change is written to the audit log."}</span>
        </div>
      )}
      {diff?.applied && (
        <Notice tone="ok" role="status">
          Applied. The next complaint follows the new table. <Link className="font-medium underline underline-offset-2" to="/citizen">File a test complaint</Link>
        </Notice>
      )}

    </div>
  );
}

export function Diff({ diff }: { diff: CategoryDiff }) {
  return (
    <section className={`${CARD} space-y-4 p-4`} data-testid="diff">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-2 text-base font-semibold">{diff.applied ? "What changed" : "What would change"}</h2>
        <Badge tone="ok">{diff.added.length} added</Badge>
        <Badge tone="info">{diff.changed.length} changed</Badge>
        <Badge tone={diff.removed.length ? "warn" : "neutral"}>{diff.removed.length} removed</Badge>
        <Badge>{diff.unchanged} unchanged</Badge>
      </div>
      {diff.problems.length > 0 && (
        <Notice>
          <p className="font-medium">This file cannot be applied:</p>
          <ul className="mt-1 list-disc pl-5">{diff.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </Notice>
      )}
      {diff.policy_flips.length > 0 && (
        <div>
          <h3 className="font-semibold">Policy flags that change</h3>
          <ul className="mt-1 space-y-1" data-testid="flips">
            {diff.policy_flips.map((f) => (
              <li key={f.category_id + f.flag} className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-muted">{f.category_id}</span>{f.subcategory}:
                <strong>{FLAG[f.flag]}</strong> becomes <Badge tone={f.to === (f.flag === "auto_resolution_allowed") ? "ok" : "warn"}>{shown(f.to)}</Badge>
              </li>
            ))}
          </ul>
        </div>
      )}
      {diff.changed.length > 0 && (
        <DataTable columns={["Id", "Subcategory", "Column", "Now", "In the file"]}>
          {diff.changed.flatMap((c) =>
            Object.entries(c.fields).map(([column, v]) => (
              <tr key={c.category_id + column} className={TR}>
                <td className={`${TD} font-mono`}>{c.category_id}</td>
                <td className={TD}>{c.subcategory}</td>
                <td className={`${TD} font-mono`}>{column}</td>
                <td className={`${TD} break-words text-muted`}>{shown(v.from)}</td>
                <td className={`${TD} break-words font-medium`}>{shown(v.to)}</td>
              </tr>
            )),
          )}
        </DataTable>
      )}
      {diff.added.length > 0 && (
        <p>New: {diff.added.map((a) => `${a.category_id} ${a.subcategory}${a.sensitive ? " (sensitive)" : ""}`).join("; ")}</p>
      )}
      {diff.removed.length > 0 && (
        <p>Not in the file: {diff.removed.map((r) => `${r.category_id} ${r.subcategory}`).join("; ")}</p>
      )}
    </section>
  );
}

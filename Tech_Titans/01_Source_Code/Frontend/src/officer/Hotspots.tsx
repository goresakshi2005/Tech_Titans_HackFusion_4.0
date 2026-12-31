import { useState } from "react";
import { Link } from "react-router-dom";
import { usePolling } from "../shared/usePolling";
import { heatStep, RankedBars } from "../ui/charts";
import { Button, CARD, CardHead, Skeleton } from "../ui/kit";
import TalukaMap from "../ui/TalukaMap";
import { review, type Board, type HeatGrid } from "./api";
import InsightList from "./Insights";
import Recurring from "./Recurring";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Hotspots() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [days, setDays] = useState("");
  const grid = usePolling(`heatgrid:${days}`, () => review.heatGrid(auth, days));
  const board = usePolling("board", () => review.board(auth));
  const notes = usePolling("insights", () => review.insights(auth));
  const returning = usePolling("recurring", () => review.recurring(auth));
  const refused = useRefusal(grid.error ?? notes.error, onRefused);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function check() {
    setBusy(true);
    try {
      const r = await review.runInsights(auth);
      const returns = r.returning_problems ?? 0;
      setMessage(r.surges + r.quiet_areas + returns ? `Added ${r.surges} unusual rises, ${r.quiet_areas} quiet areas and ${returns} returning problems.` : "Nothing new.");
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "The check failed.");
    }
    await notes.refresh();
    setBusy(false);
  }
  const dismiss = (id: number) => void review.dismissInsight(auth, id).then(notes.refresh, notes.refresh);
  const placeNotes = notes.data?.filter((i) => i.kind === "surge" || i.kind === "quiet_area" || i.kind === "root_cause") ?? [];

  return (
    <div className="space-y-4">
      {(grid.error !== null || notes.error !== null) && !refused && <Alert>Could not load. Trying again.</Alert>}
      {grid.data === null && grid.error === null && <Skeleton rows={6} />}
      {grid.data && <MapCard data={grid.data} hotspots={board.data?.hotspots ?? []} rule={board.data?.hotspot_rule} days={days} setDays={setDays} />}
      {grid.data && <Grid data={grid.data} />}
      {returning.data && <Recurring auth={auth} data={returning.data} refresh={returning.refresh} />}
      <section className={`${CARD} p-4`}>
        <CardHead
          title="Unusual rises and quiet areas"
          info="Checked every hour against the demo history. A rise is more complaints of one kind in one taluka than the history makes likely. A quiet area files far fewer than its own past share."
          action={
            <div className="flex items-center gap-3">
              {message && <p role="status" className="text-sm text-muted">{message}</p>}
              <Button data-testid="run-insights" size="sm" busy={busy} disabled={busy} onClick={() => void check()}>Check now</Button>
            </div>
          }
        />
        <div className="mt-2"><InsightList items={placeNotes} busy={busy} onDismiss={dismiss} /></div>
      </section>
    </div>
  );
}

const RANGES = [["", "All open complaints"], ["7", "Filed in the last 7 days"], ["30", "Filed in the last 30 days"]] as const;
const SELECT = "rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 text-sm text-ink";
const same = (a: string | null, b: string) => (a ?? "").trim().toLowerCase() === b.trim().toLowerCase();

/** The grid's counts on an outline map, one shade per taluka, with the repeated problems flagged. Filters sit in one
    row above. Protected categories are in neither the counts nor the flags. */
export function MapCard({ data, hotspots, rule, days, setDays }: {
  data: HeatGrid; hotspots: Board["hotspots"]; rule?: Board["hotspot_rule"]; days: string; setDays: (d: string) => void;
}) {
  const [category, setCategory] = useState("");
  const [department, setDepartment] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const departments = [...new Map(data.categories.filter((c) => c.department_id).map((c) => [c.department_id!, c.department ?? c.department_id!]))].sort((a, b) => a[1].localeCompare(b[1]));
  const kinds = data.categories.filter((c) => !department || c.department_id === department);
  const shown = new Set(kinds.filter((c) => !category || c.category_id === category).map((c) => c.category_id));
  const cells = data.cells.filter((c) => shown.has(c.category_id));
  const flagged = hotspots.filter((h) => !h.sensitive && h.taluka && shown.has(h.category_id));
  const values: Record<string, number> = {};
  for (const c of cells) values[c.taluka] = (values[c.taluka] ?? 0) + c.count;
  const markers: Record<string, number> = {};
  for (const h of flagged) markers[h.taluka!] = (markers[h.taluka!] ?? 0) + 1;
  const name = (id: string) => data.categories.find((c) => c.category_id === id)?.name ?? id;
  const here = picked ? cells.filter((c) => same(c.taluka, picked)).sort((a, b) => b.count - a.count) : [];
  const repeats = picked ? flagged.filter((h) => same(h.taluka, picked)) : [];
  const ranked = Object.entries(values).sort((a, b) => b[1] - a[1]);

  return (
    <section className={`${CARD} p-4`} data-testid="map-card">
      <CardHead
        title="Open complaints on the map"
        info="Darker means more open complaints. Select a taluka to see what is open there. An orange dot counts the repeated problems in that taluka; it sits on the taluka, not on the exact spot, because the data has no coordinates."
      />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <select data-testid="map-range" aria-label="Period" className={SELECT} value={days} onChange={(e) => setDays(e.target.value)}>
          {RANGES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <select data-testid="map-department" aria-label="Department" className={`${SELECT} max-w-64`} value={department} onChange={(e) => { setDepartment(e.target.value); setCategory(""); }}>
          <option value="">All departments</option>
          {departments.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
        <select data-testid="map-category" aria-label="Kind of complaint" className={`${SELECT} max-w-64`} value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">All kinds</option>
          {kinds.map((c) => <option key={c.category_id} value={c.category_id}>{c.name}</option>)}
        </select>
      </div>
      <div className="mt-4 grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <TalukaMap
          values={values}
          markers={markers}
          picked={picked}
          onPick={(taluka) => setPicked(picked === taluka ? null : taluka)}
          describe={(taluka, count, flags) => `${taluka}: ${count} open${flags ? `, ${flags} repeated ${flags === 1 ? "problem" : "problems"}` : ""}`}
          markerLabel={rule ? `Repeated problem (${rule.count} or more of one kind in one place within ${rule.days} days)` : "Repeated problem"}
          credit="Outlines: geoBoundaries, ODbL. Illustrative; the complaints are demo data."
          notOnMap={(names) => `No outline for: ${names}.`}
        />
        <div className="min-w-0 text-sm" data-testid="map-detail" aria-live="polite">
          {picked ? (
            <>
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="text-base font-semibold">{picked}</h3>
                <button className="text-xs text-muted underline underline-offset-2 hover:text-ink" onClick={() => setPicked(null)}>All talukas</button>
              </div>
              <p className="mt-0.5 text-muted">{values[here[0]?.taluka ?? ""] ?? 0} open</p>
              {here.length === 0 ? (
                <p className="mt-3 text-muted">Nothing open here for this choice.</p>
              ) : (
                <ul className="mt-3 divide-y divide-line">
                  {here.map((c) => (
                    <li key={c.category_id} className="py-2">
                      <p className="flex justify-between gap-3"><span>{name(c.category_id)}</span><span className="font-semibold tabular-nums">{c.count}</span></p>
                      <p className="mt-0.5 break-words font-mono text-xs text-muted">{c.ticket_ids.join(", ")}{c.count > c.ticket_ids.length ? ", …" : ""}</p>
                    </li>
                  ))}
                </ul>
              )}
              {repeats.length > 0 && (
                <div className="mt-3 rounded-lg border border-line p-3">
                  <p className="font-medium">Repeated problems</p>
                  <ul className="mt-1 space-y-1 text-muted">
                    {repeats.map((h) => <li key={`${h.category_id}|${h.locality}`}>{h.category}, {h.locality}: {h.count} complaints</li>)}
                  </ul>
                  <Link className="mt-2 inline-block underline underline-offset-2" to="/officer/sla">Open the SLA board</Link>
                </div>
              )}
            </>
          ) : (
            <>
              <h3 className="mb-3 text-base font-semibold">By taluka</h3>
              <RankedBars rows={ranked.map(([taluka, value]) => ({ name: taluka, value }))} unit="open" empty="No open complaints with a place and a category for this choice." />
            </>
          )}
        </div>
      </div>
    </section>
  );
}

/** Open complaints by taluka and kind, as a table of counts: the same numbers the map shades, split by kind. */
export function Grid({ data }: { data: HeatGrid }) {
  const [picked, setPicked] = useState<string | null>(null);
  const cells = new Map(data.cells.map((c) => [`${c.taluka}|${c.category_id}`, c]));
  const open = picked ? cells.get(picked) : undefined;
  const leftOut = data.left_out.protected + data.left_out.no_place_or_category;
  return (
    <section className={`${CARD} p-4`} data-testid="heat-grid">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <CardHead title="Open complaints by place and kind" info="Select a cell to see its tickets. Protected categories are never placed on the grid." />
          {leftOut > 0 && (
            <p className="mt-0.5 text-xs text-muted">
              {`${leftOut} open complaints are not in the grid: ${data.left_out.protected} in protected categories, ${data.left_out.no_place_or_category} with no category or place yet.`}
            </p>
          )}
        </div>
        {data.max > 0 && (
          <p className="flex items-center gap-1.5 text-xs text-muted" aria-label={`Colour scale from 1 to ${data.max}`}>
            1 {[1, 2, 3, 4, 5].map((s) => <span key={s} className="size-4 rounded-sm" style={{ background: `var(--heat-${s})` }} aria-hidden />)} {data.max}
          </p>
        )}
      </div>
      {data.categories.length === 0 ? (
        <p className="mt-4 text-sm text-muted">No open complaints with a place and a category.</p>
      ) : (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[40rem] table-fixed border-separate border-spacing-0.5 text-sm">
            <thead>
              <tr>
                <th className="sticky left-0 w-32 bg-surface" />
                {data.categories.map((c) => (
                  <th key={c.category_id} scope="col" className="px-1 pb-1 text-left align-bottom text-xs font-medium leading-tight text-muted">{c.name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.talukas.map((taluka) => (
                <tr key={taluka}>
                  <th scope="row" className="sticky left-0 whitespace-nowrap bg-surface pr-3 text-left font-normal text-muted">{taluka}</th>
                  {data.categories.map((c) => {
                    const key = `${taluka}|${c.category_id}`;
                    const cell = cells.get(key);
                    const step = heatStep(cell?.count ?? 0, data.max);
                    return (
                      <td key={c.category_id} className="p-0">
                        {cell ? (
                          <button
                            data-cell={key}
                            aria-pressed={picked === key}
                            title={`${taluka}, ${c.name}: ${cell.count} open`}
                            onClick={() => setPicked(picked === key ? null : key)}
                            className={`h-8 w-full rounded font-semibold tabular-nums ${picked === key ? "ring-2 ring-ink ring-offset-1 ring-offset-surface" : ""}`}
                            style={{ background: `var(--heat-${step})`, color: `var(--heat-ink-${step})` }}
                          >
                            {cell.count}
                          </button>
                        ) : (
                          <span className="block h-8 rounded bg-raised" aria-label={`${taluka}, ${c.name}: none`} />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && (
        <div className="mt-4 animate-rise rounded-lg border border-line p-3 text-sm" data-testid="cell-detail">
          <p className="font-medium">
            {open.taluka}, {data.categories.find((c) => c.category_id === open.category_id)?.name}: {open.count} open
          </p>
          <p className="mt-1 text-muted">
            Tickets{open.count > open.ticket_ids.length ? ` (newest ${open.ticket_ids.length})` : ""}: <span className="font-mono text-ink">{open.ticket_ids.join(", ")}</span>
          </p>
          {open.incidents.length > 0 && (
            <p className="mt-1 text-muted">
              Grouped as <span className="font-mono text-ink">{open.incidents.join(", ")}</span>. <Link className="underline underline-offset-2" to="/officer/incidents">Open incidents</Link>
            </p>
          )}
        </div>
      )}
    </section>
  );
}

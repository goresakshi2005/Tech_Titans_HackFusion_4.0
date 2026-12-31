import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { CircleCheck, ClipboardList, Hammer, ThumbsUp, type LucideIcon } from "lucide-react";
import { Badge, CARD, EmptyState, Notice, Pager, Skeleton, type Tone, usePaged } from "../ui/kit";
import { label, StatusPill } from "../ui/status";
import { CELL, FilterTiles, HEAD, HEAD_CELL, Picture, ROW } from "./board";
import { review, type WorkOrderBoard, type WorkOrderRow, type WorkOrderStatus } from "./api";
import WithToken, { Alert, useRefusal } from "./WithToken";

const TONES: Record<WorkOrderStatus, Tone> = { ISSUED: "neutral", ACCEPTED: "info", IN_PROGRESS: "warn", DONE: "ok" };
const NAMES: Record<WorkOrderStatus, string> = { ISSUED: "Issued", ACCEPTED: "Accepted", IN_PROGRESS: "In progress", DONE: "Done" };
/** What the department would report next, and the event that says so. */
const NEXT: Partial<Record<WorkOrderStatus, ["acknowledged" | "started" | "completed", string]>> = {
  ISSUED: ["acknowledged", "accepts"], ACCEPTED: ["started", "starts"], IN_PROGRESS: ["completed", "finishes"],
};

export const WorkOrderBadge = ({ status }: { status: WorkOrderStatus }) => <Badge tone={TONES[status]}>{NAMES[status]}</Badge>;

export default function WorkOrders() {
  return <WithToken>{(auth, onRefused) => <Board auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Board({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [department, setDepartment] = useState("");
  const [status, setStatus] = useState("");
  const { data, error, refresh } = usePolling(`work-orders:${department}:${status}`, () => review.workOrders(auth, department, status));
  const refused = useRefusal(error, onRefused);
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  async function report(row: WorkOrderRow, event: "acknowledged" | "started" | "completed") {
    setBusy(row.id);
    setFailed(null);
    try {
      await review.simulateDepartment(auth, row.ticket_id, event);
    } catch (e) {
      setFailed(`${row.number}: ${e instanceof Error ? e.message : "could not be reported"}`);
    }
    await refresh();
    setBusy(null);
  }

  return (
    <div className="space-y-5">
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data === null && error === null && <Skeleton rows={6} />}
      {data && <Summary board={department ? { ...data, departments: data.departments.filter((d) => d.department_id === department) } : data} chosen={status} onChoose={setStatus} />}
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <select data-testid="wo-department" aria-label="Department" className={SELECT} value={department} onChange={(e) => setDepartment(e.target.value)}>
          <option value="">All departments</option>
          {data?.departments.map((d) => <option key={d.department_id} value={d.department_id}>{d.department} ({d.total})</option>)}
        </select>
        <p className="text-muted">One work order is issued each time a complaint is sent to a department. A finished work order does not close a complaint.</p>
      </div>
      {failed && <Notice>{failed}</Notice>}
      {data && (data.work_orders.length === 0 ? (
        <EmptyState>No work orders here. One is issued each time a complaint is sent to a department.</EmptyState>
      ) : (
        <Rows rows={data.work_orders} busy={busy} onReport={(w, e) => void report(w, e)} />
      ))}
    </div>
  );
}

const SELECT = "rounded-lg border border-line-strong bg-surface px-3 py-2";
const GRID = "lg:grid lg:grid-cols-[minmax(0,1fr)_13rem_11rem_6rem_9.5rem] lg:items-center";
const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

function Rows({ rows, busy, onReport }: { rows: WorkOrderRow[]; busy: number | null; onReport: (row: WorkOrderRow, event: "acknowledged" | "started" | "completed") => void }) {
  const paged = usePaged(rows, 15);
  return (
    <div className="space-y-3">
      <div className={`${CARD} overflow-hidden`}>
        <div className={`${GRID} ${HEAD}`} aria-hidden>
          <span className={HEAD_CELL}>Work order</span><span className={HEAD_CELL}>Department</span><span className={HEAD_CELL}>Status</span><span className={HEAD_CELL}>Due</span>
          <span className={HEAD_CELL} title="There is no real department system in the demo. These buttons stand in for its reports.">Demo</span>
        </div>
        <ul className="text-sm [&>li:first-child]:border-t-0 lg:[&>li:first-child]:border-t">
          {paged.rows.map((w) => {
            const next = NEXT[w.status];
            const open = ["ASSIGNED", "IN_PROGRESS"].includes(w.ticket_status) && w.current;
            return (
              <li className={`${GRID} ${ROW}`} key={w.id} data-testid="wo-row">
                <div className={`${CELL} flex items-center gap-3.5`}>
                  <Picture text={w.subcategory ?? ""} priority={w.priority} />
                  <div className="min-w-0">
                    <p className="font-semibold">{w.subcategory ?? <span className="font-normal text-muted">Protected: not shown</span>}</p>
                    <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-muted">
                      <span className="font-mono text-[0.8125rem] text-ink">{w.number}</span> · <span className="font-mono text-[0.8125rem]" data-testid="work-order-for">{w.incident ? w.incident.id : w.ticket_id}</span>
                      {w.incident && <span>· {w.incident.count} complaints</span>} <StatusPill status={w.ticket_status} />
                    </p>
                    <p className="mt-0.5 text-muted">{[w.place, `issued ${day(w.created_at)}`].filter(Boolean).join(" · ")}</p>
                  </div>
                </div>
                <div className={`${CELL} text-muted`}>{w.department}</div>
                <div className={CELL}>
                  <WorkOrderBadge status={w.status} />
                  {w.note && <span className="mt-1 block break-words text-xs text-muted">{w.note}</span>}
                  {!w.current && w.status !== "DONE" && !w.note && <span className="mt-1 block text-xs text-muted">No longer with this department</span>}
                </div>
                <div className={`${CELL} whitespace-nowrap`}>{w.due_at ? day(w.due_at) : "–"}</div>
                <div className={CELL}>
                  {next && open ? (
                    <button type="button" data-testid="wo-next" title={`Demo: the department ${next[1]}`} disabled={busy !== null} onClick={() => onReport(w, next[0])}
                      className="inline-flex min-h-8 items-center rounded-lg border border-dashed border-line-strong px-3 text-sm font-medium capitalize text-info-text transition-colors hover:bg-raised disabled:opacity-50">
                      {busy === w.id ? "Working…" : next[1]}<span className="sr-only"> (Department {next[1]})</span>
                    </button>
                  ) : (
                    <span className="text-xs text-faint">{w.status === "DONE" ? "Finished" : `Complaint is ${label(w.ticket_status).toLowerCase()}`}</span>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </div>
      <Pager {...paged} noun="work orders" />
    </div>
  );
}

const TILE: Record<WorkOrderStatus, [LucideIcon, string]> = {
  ISSUED: [ClipboardList, "bg-raised text-muted"], ACCEPTED: [ThumbsUp, "bg-info-soft text-info-text"],
  IN_PROGRESS: [Hammer, "bg-warn-soft text-warn-text"], DONE: [CircleCheck, "bg-ok-soft text-ok-text"],
};

/** How many work orders stand at each step, over the departments listed. A tile chooses that step for the list below. */
export function Summary({ board, chosen = "", onChoose = () => {} }: { board: WorkOrderBoard; chosen?: string; onChoose?: (status: string) => void }) {
  if (board.departments.length === 0) return null;
  const tiles = board.statuses.map((s) => ({ key: s, name: NAMES[s], value: board.departments.reduce((n, d) => n + d[s], 0), icon: TILE[s][0], tint: TILE[s][1] }));
  return <div data-testid="wo-summary"><FilterTiles tiles={tiles} chosen={chosen} onChoose={onChoose} /></div>;
}

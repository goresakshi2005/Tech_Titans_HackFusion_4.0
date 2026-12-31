import { Building2, CircleAlert, FolderOpen, TrendingUp } from "lucide-react";
import { Link } from "react-router-dom";
import { usePolling } from "../shared/usePolling";
import { CARD, Skeleton } from "../ui/kit";
import { LinkTiles, type TileSpec } from "./board";
import { review, type DepartmentBoard, type DepartmentRow } from "./api";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Departments() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const board = usePolling("departments", () => review.departments(auth));
  const refused = useRefusal(board.error, onRefused);
  return (
    <div className="space-y-4">
      {board.error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {board.data === null && board.error === null && <Skeleton rows={8} />}
      {board.data && <Board data={board.data} />}
    </div>
  );
}

/** Departments that have nothing at all are listed last and kept short. */
export function busy(row: DepartmentRow): boolean {
  const t = row.tasks;
  return row.open + row.completed + row.new_today + t.ready + t.in_progress + t.waiting + t.done > 0;
}

// Where a department's open complaints stand: one bar, and the same four numbers beside it, so colour is never the
// only way to read it.
const STEPS: [key: "waiting_for_officer" | "assigned" | "in_progress" | "awaiting_confirmation", name: string, colour: string][] = [
  ["waiting_for_officer", "Needs an officer", "bg-accent"],
  ["assigned", "Assigned", "bg-brand"],
  ["in_progress", "In progress", "bg-flag-green"],
  ["awaiting_confirmation", "Waiting for citizen", "bg-line-strong"],
];

function Card({ row }: { row: DepartmentRow }) {
  const parts = STEPS.map(([key, name, colour]) => ({ name, colour, n: row[key] }));
  const sum = parts.reduce((a, b) => a + b.n, 0);
  const t = row.tasks;
  const tasks = [[t.ready, "ready"], [t.in_progress, "in progress"], [t.waiting, "waiting"], [t.overdue, "overdue"]].filter(([n]) => (n as number) > 0);
  return (
    <li className={`${CARD} flex flex-col gap-3 p-4`} data-department={row.department_id}>
      <div className="flex items-start justify-between gap-3">
        <Link className="min-w-0 font-semibold text-ink hover:text-brand-text hover:underline" to={`/officer/queue?department=${row.department_id}`}>{row.department}</Link>
        <span className="shrink-0 text-right leading-none">
          <span className="block text-2xl font-bold tabular-nums">{row.open}</span>
          <span className="mt-1 block text-xs text-muted">open</span>
        </span>
      </div>
      {sum > 0 && (
        <span className="flex h-1.5 gap-0.5 overflow-hidden rounded-full" aria-hidden>
          {parts.filter((x) => x.n > 0).map((x) => <span key={x.name} className={`h-full rounded-full ${x.colour}`} style={{ flexGrow: x.n }} />)}
        </span>
      )}
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
        {parts.map((x) => (
          <div key={x.name} className="flex items-center justify-between gap-2">
            <dt className="flex min-w-0 items-center gap-1.5 text-muted"><span className={`size-2 shrink-0 rounded-full ${x.colour}`} aria-hidden />{x.name}</dt>
            <dd className={`tabular-nums ${x.n === 0 ? "text-faint" : "font-medium"}`}>{x.n}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-auto flex flex-wrap gap-x-4 gap-y-1 border-t border-line pt-3 text-sm text-muted">
        <span className={row.overdue ? "font-semibold text-danger-text" : ""}>{row.overdue} overdue</span>
        <span className={row.escalated ? "font-semibold text-danger-text" : ""}>{row.escalated} escalated</span>
        <span>{row.new_today} new today</span>
        <span>{row.completed} closed</span>
      </p>
      {tasks.length > 0 && <p className="text-xs text-muted" data-testid="department-tasks">Linked tasks: {tasks.map(([n, name]) => `${n} ${name}`).join(" · ")}</p>}
    </li>
  );
}

/** One card per department: its complaints and its linked tasks, as counts. The name opens the queue for that department. */
export function Board({ data }: { data: DepartmentBoard }) {
  const active = data.departments.filter(busy);
  const idle = data.departments.filter((r) => !busy(r));
  const tiles: TileSpec[] = [
    { key: "open", name: "Open complaints", value: data.total.open, icon: FolderOpen, tint: "bg-brand-soft text-brand-text" },
    { key: "overdue", name: "Overdue", value: data.total.overdue, icon: CircleAlert, tint: "bg-danger-soft text-danger-text", strong: data.total.overdue ? "text-danger-text" : undefined },
    { key: "escalated", name: "Escalated", value: data.total.escalated, icon: TrendingUp, tint: "bg-warn-soft text-warn-text" },
    { key: "departments", name: active.length === 1 ? "Department with work" : "Departments with work", value: active.length, icon: Building2, tint: "bg-raised text-muted" },
  ];
  return (
    <>
      <div data-testid="departments-total">
        <LinkTiles tiles={tiles} to={{ open: "/officer/queue", overdue: "/officer/sla", escalated: "/officer/sla", departments: "/officer/work-orders" }} />
      </div>
      {active.length === 0 ? (
        <p className={`${CARD} p-4 text-sm text-muted`}>No department has a complaint yet.</p>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">{active.map((r) => <Card key={r.department_id} row={r} />)}</ul>
      )}
      {idle.length > 0 && <p className="text-sm text-muted" data-testid="departments-idle">Nothing yet for: {idle.map((r) => r.department).join(", ")}.</p>}
    </>
  );
}

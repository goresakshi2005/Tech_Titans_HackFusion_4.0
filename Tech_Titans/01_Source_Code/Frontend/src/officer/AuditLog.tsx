import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { review } from "./api";
import { DataTable, EmptyState, Pager, Skeleton, TD, TR, usePaged } from "../ui/kit";
import { ActorIcon, ACTORS, label, RuleChip } from "../ui/status";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function AuditLog() {
  return <WithToken>{(auth, onRefused) => <Log auth={auth} onRefused={onRefused} />}</WithToken>;
}

/** Everything the AI, officers, citizens and the scheduler did, newest first. */
function Log({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [filter, setFilter] = useState({ ticket_id: "", actor_type: "", problems: "", limit: "200" });
  const { data, error } = usePolling(`audit:${JSON.stringify(filter)}`, () => review.audit(auth, filter));
  const refused = useRefusal(error, onRefused);
  const paged = usePaged(data ?? [], 25);
  return (
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <input aria-label="Ticket" className="w-40 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 font-mono placeholder:font-sans placeholder:text-faint" placeholder="Ticket number" value={filter.ticket_id} onChange={(e) => setFilter({ ...filter, ticket_id: e.target.value.trim().toUpperCase() })} />
        <select aria-label="Who" className="rounded-lg border border-line-strong bg-surface px-2.5 py-1.5" value={filter.actor_type} onChange={(e) => setFilter({ ...filter, actor_type: e.target.value })}>
          <option value="">Everyone</option>
          {ACTORS.map((a) => <option key={a} value={a}>{label(a)}</option>)}
        </select>
        <label className="flex items-center gap-2">
          <input type="checkbox" className="size-4 accent-[var(--brand)]" checked={filter.problems === "true"} onChange={(e) => setFilter({ ...filter, problems: e.target.checked ? "true" : "" })} />
          Only blocked or failed actions
        </label>
      </div>
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data === null && error === null && <Skeleton rows={6} />}
      {data?.length === 0 && <EmptyState>Nothing found.</EmptyState>}
      {data && data.length > 0 && (
        <DataTable columns={["Time", "Who", "Ticket", "Action", "Rule", "Confidence", "Model", "Reason"]}>
          {paged.rows.map((a) => (
            <tr key={a.audit_id} className={`${TR} ${/blocked|failed/.test(a.action) ? "bg-danger-soft/50" : ""}`}>
              <td className={`${TD} whitespace-nowrap text-muted`} title={new Date(a.ts).toLocaleString("en-IN")}>{new Date(a.ts).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</td>
              <td className={`${TD} whitespace-nowrap`}><ActorIcon actor={a.actor_type} /> {label(a.actor_type)}</td>
              <td className={`${TD} whitespace-nowrap font-mono`}>{a.ticket_id ?? <span className="font-sans text-faint">–</span>}</td>
              <td className={`${TD} whitespace-nowrap`}>{label(a.action)}</td>
              <td className={TD}>{a.rule_id && <RuleChip id={a.rule_id} />}</td>
              <td className={`${TD} tabular-nums`}>{a.confidence !== null && `${Math.round(a.confidence * 100)}%`}</td>
              <td className={`${TD} whitespace-nowrap text-xs text-muted`}>{a.model}</td>
              <td className={`${TD} min-w-72 break-words`}>{a.reason}</td>
            </tr>
          ))}
        </DataTable>
      )}
      <Pager {...paged} noun="entries" />
    </div>
  );
}

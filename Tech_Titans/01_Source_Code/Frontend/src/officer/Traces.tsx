import { useEffect, useState } from "react";
import { api, type Health } from "../shared/api";
import { usePolling } from "../shared/usePolling";
import { DataTable, EmptyState, Notice, Pager, Skeleton, TD, TR, usePaged } from "../ui/kit";
import { RouteChip, RuleChip, TraceAnchor } from "../ui/status";
import { Alert } from "./WithToken";

/** The observability link for the judges (spec 13): no login, and nothing here identifies a citizen. */
export default function Traces() {
  const { data, error } = usePolling("traces", api.traces);
  const [langfuse, setLangfuse] = useState<Health["langfuse"] | null>(null);
  useEffect(() => {
    api.health().then((h) => setLangfuse(h.langfuse), () => {});
  }, []);
  const paged = usePaged(data ?? [], 20);
  return (
    <div className="space-y-3">
      {langfuse === "disabled" && <Notice tone="warn" role="status">Tracing is off: the Langfuse keys are not set.</Notice>}
      {langfuse === "error" && <Alert>Langfuse could not be reached or did not accept the keys.</Alert>}
      {error !== null && <Alert>Could not load. Trying again.</Alert>}
      {data === null && error === null && <Skeleton rows={6} />}
      {data?.length === 0 && <EmptyState>No traces yet.</EmptyState>}
      {data && data.length > 0 && (
        <DataTable columns={["Ticket", "Filed", "Lane", "Main rule", "Trace"]}>
          {paged.rows.map((t) => (
            <tr key={t.ticket_id} className={TR}>
              <td className={`${TD} font-mono font-semibold`}>{t.ticket_id}</td>
              <td className={`${TD} text-muted`}>{new Date(t.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</td>
              <td className={TD}><RouteChip route={t.route} /></td>
              <td className={TD}><RuleChip id={t.primary_rule} /></td>
              <td className={TD}><TraceAnchor url={t.trace_url} label={`Trace of ${t.ticket_id}`} /></td>
            </tr>
          ))}
        </DataTable>
      )}
      <Pager {...paged} noun="traces" />
    </div>
  );
}

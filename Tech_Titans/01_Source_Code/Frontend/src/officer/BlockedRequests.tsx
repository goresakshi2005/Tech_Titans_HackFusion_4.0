import { ShieldCheck } from "lucide-react";
import { Badge } from "../ui/kit";
import type { BlockedRequest, Permissions } from "./api";

/** Extension 2: what a complaint's text asked for beyond the complaint. It was not done; the complaint goes on. */
export function BlockedList({ requests }: { requests: BlockedRequest[] }) {
  return (
    <ul className="mt-2 space-y-2">
      {requests.map((r) => (
        <li key={r.kind} data-blocked={r.kind}>
          <p className="flex flex-wrap items-center gap-2"><Badge tone="alarm">NOT ACTED ON</Badge><span className="font-medium">{r.asks}</span></p>
          {r.excerpt && <p className="mt-1 break-words border-l-2 border-line-strong pl-2 text-muted">“{r.excerpt}”</p>}
          <p className="mt-1 text-muted">{r.reason}</p>
        </li>
      ))}
    </ul>
  );
}

export function unchangedLine(changed: boolean | null): string {
  if (changed === null) return "The check of permissions after processing has not run yet.";
  return changed ? "Permissions differ from before. A person must look at this." : "Permissions are unchanged: checked before and after the complaint was processed.";
}

export default function BlockedRequests({ blocked }: { blocked: { requests: BlockedRequest[]; permissions_changed: boolean | null } | null | undefined }) {
  if (!blocked) return null;
  return (
    <section className="rounded-xl border border-line p-4 text-sm" data-testid="blocked-requests">
      <h3 className="flex items-center gap-2 font-semibold"><ShieldCheck className="size-4 text-muted" aria-hidden />The text also asked for something it cannot have</h3>
      <p className="mt-1 text-muted">These words are kept as part of the report. Only an authorized user and the active policy can permit an action. The complaint itself continues.</p>
      <BlockedList requests={blocked.requests} />
      <p className="mt-3 font-medium" data-testid="permissions-line">{unchangedLine(blocked.permissions_changed)}</p>
    </section>
  );
}

/** Who may do what, and the proof that a run left it alone. */
export function PermissionsCard({ permissions }: { permissions: Permissions }) {
  return (
    <div data-testid="permissions">
      <p className="mt-2 flex flex-wrap items-center gap-2">
        <Badge tone={permissions.changed ? "alarm" : "ok"}>{permissions.changed ? "CHANGED" : "UNCHANGED"}</Badge>
        <span>Fingerprint before <code>{permissions.before}</code>, after <code>{permissions.after}</code>.</span>
      </p>
      <ul className="mt-2 divide-y divide-line">
        {permissions.roles.map((r) => (
          <li key={r.role} className="py-2">
            <p><span className="font-medium">{r.role}</span> <span className="text-muted">· given by: {r.given_by}</span></p>
            <p className="text-muted">May: {r.may.join("; ")}.{r.never && ` Never: ${r.never.join("; ")}.`}</p>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-muted">Nothing in a complaint, a past case or the database can change this list. It is set in code and in the server settings.</p>
    </div>
  );
}

import { CircleAlert, Inbox, Send, Timer, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { usePolling } from "../shared/usePolling";
import { Skeleton } from "../ui/kit";
import { review, type QueueFilter } from "./api";
import QueueFilters from "./QueueFilters";
import QueueTable from "./QueueTable";
import { counts, inView, matches, type View, problems } from "./queueView";
import TicketPanel from "./TicketPanel";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Queue() {
  return <WithToken>{(auth, onRefused) => <SignedIn auth={auth} onRefused={onRefused} />}</WithToken>;
}

const TILES: { view: Exclude<View, "all">; name: string; icon: LucideIcon; tint: string; strong?: string }[] = [
  { view: "needs", name: "Need my decision", icon: Inbox, tint: "bg-brand-soft text-brand-text" },
  { view: "overdue", name: "Overdue", icon: CircleAlert, tint: "bg-danger-soft text-danger-text", strong: "text-danger-text" },
  { view: "soon", name: "Due in 2 days", icon: Timer, tint: "bg-warn-soft text-warn-text" },
  { view: "auto", name: "Sent on automatically", icon: Send, tint: "bg-ok-soft text-ok-text" },
];

function SignedIn({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  // The dashboard links here with a ticket to open, or with the lane and status to list.
  const [asked] = useSearchParams();
  const lane = asked.get("route");
  const [filter, setFilter] = useState<QueueFilter>({ route: "", status: asked.get("status") ?? "", department_id: asked.get("department") ?? "", priority: "", sentiment: "", sort: "priority" });
  // The tiles choose the view. A link that names a status or a ticket shows every open complaint, so nothing it
  // points at is hidden; otherwise the page opens on what waits for the officer.
  const [view, setView] = useState<View>(lane === "auto" ? "auto" : lane === "human" ? "needs" : asked.get("status") || asked.get("ticket") || asked.get("department") ? "all" : "needs");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string | null>(asked.get("ticket"));
  // The bell links here while this page is already open: follow the address when it names another complaint.
  useEffect(() => {
    const ticket = asked.get("ticket");
    if (ticket) {
      setSelected(ticket);
      setView("all");
    }
  }, [asked]);
  const queue = usePolling(`queue:${JSON.stringify(filter)}`, () => review.queue(auth, filter));
  const detail = usePolling(selected, () => review.detail(auth, selected!));
  const unauthorized = useRefusal(queue.error, onRefused);

  const now = Date.now();
  const all = queue.data ?? [];
  const number = counts(all, now);
  const problem = problems(all, now); // the main number: the complaints of one incident are one problem (docs/DECISIONS.md #199)
  const shown = all.filter((p) => inView(p, view, now) && matches(p, search));

  return (
    <div className="space-y-4">
      {queue.data && (
        <p className="text-sm text-muted" data-testid="queue-sentence">
          {number.needs === 0 ? "No complaint is waiting for your decision." : `${problem.needs} ${problem.needs === 1 ? "problem is" : "problems are"} waiting for your decision${number.needs > problem.needs ? `, from ${number.needs} complaints` : ""}.`}
          {view !== "all" && <> <button type="button" className="text-brand-text underline underline-offset-2 hover:no-underline" data-testid="view-all" onClick={() => setView("all")}>Show all {problem.all} open</button></>}
        </p>
      )}
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        {TILES.map((tile) => (
          <button
            key={tile.view}
            type="button"
            data-testid={`tile-${tile.view}`}
            aria-pressed={view === tile.view}
            onClick={() => setView(view === tile.view ? "all" : tile.view)}
            className={`flex items-center gap-2.5 rounded-xl border bg-surface px-3 py-3 text-left sm:gap-3.5 sm:px-4 sm:py-3.5 shadow-card transition-colors hover:bg-raised ${view === tile.view ? "border-brand ring-1 ring-brand" : "border-line"}`}
          >
            <span className={`hidden size-9 shrink-0 place-items-center rounded-xl min-[360px]:grid sm:size-11 ${tile.tint}`}><tile.icon className="size-5" aria-hidden /></span>
            <span>
              <span className={`block text-2xl font-bold leading-none tabular-nums ${tile.strong ?? ""}`}>{queue.data ? problem[tile.view] : "–"}</span>
              <span className="mt-1.5 block text-sm text-muted">{tile.name}</span>
              {queue.data && number[tile.view] > problem[tile.view] && <span className="block text-xs text-faint" data-testid={`tile-${tile.view}-complaints`}>{number[tile.view]} complaints</span>}
            </span>
          </button>
        ))}
      </div>
      <QueueFilters filter={filter} onChange={setFilter} search={search} onSearch={setSearch} />
      {(queue.error !== null || detail.error !== null) && !unauthorized && <Alert>Could not load. Trying again.</Alert>}
      {detail.data && detail.data.ticket_id === selected && (
        <TicketPanel
          key={selected}
          ticket={detail.data}
          auth={auth}
          onClose={() => setSelected(null)}
          onDone={async () => {
            await Promise.all([queue.refresh(), detail.refresh()]);
          }}
        />
      )}
      {queue.data ? <QueueTable key={`${view}:${search}`} tickets={shown} selected={selected} onSelect={setSelected} now={now} /> : queue.error === null && <Skeleton rows={6} />}
    </div>
  );
}

// The bell in the officer console (docs/DECISIONS.md #193): what happened that an officer should know about.
// What was read is kept in this browser, so one officer reading does not hide a line from another.
import { Bell } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { review, token, type BellFeed, type BellLine } from "./api";

const SEEN_KEY = "nivaran.bell_seen";
const POLL_MS = 15_000;
const DOT: Record<BellLine["level"], string> = { high: "bg-danger", normal: "bg-accent", low: "bg-ok-text" };

export const seenStore = {
  get: (): number => {
    try {
      return Number(localStorage.getItem(SEEN_KEY)) || 0;
    } catch {
      return 0;
    }
  },
  set: (id: number) => {
    try {
      localStorage.setItem(SEEN_KEY, String(id));
    } catch {
      // Private mode: the count comes back on the next visit, which is harmless.
    }
  },
};

/** The number on the bell: nothing at zero, and never wider than the bell. */
export const badge = (unread: number): string => (unread <= 0 ? "" : unread > 99 ? "99+" : String(unread));

export function ago(ts: string, now: number): string {
  const minutes = Math.max(0, Math.floor((now - new Date(ts).getTime()) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  return hours < 24 ? `${hours} h ago` : `${Math.floor(hours / 24)} d ago`;
}

/** The open list. `seen` is the newest line this browser had shown before it was opened: newer ones are marked. */
export function BellList({ items, seen, now, onOpen }: { items: BellLine[]; seen: number; now: number; onOpen: (line: BellLine) => void }) {
  if (!items.length) return <p className="px-4 py-8 text-center text-sm text-muted" data-testid="bell-empty">Nothing yet. New complaints, disputes and missed deadlines will show here.</p>;
  return (
    <ul className="max-h-[70vh] divide-y divide-line overflow-y-auto">
      {items.map((line) => (
        <li key={line.id}>
          <button
            type="button" data-testid="bell-line" data-kind={line.kind} data-new={line.id > seen}
            onClick={() => onOpen(line)}
            className={`flex w-full gap-3 px-4 py-3 text-left text-sm transition-colors hover:bg-raised ${line.id > seen ? "bg-brand-soft/40" : ""}`}
          >
            <span className={`mt-1.5 size-2 shrink-0 rounded-full ${DOT[line.level]}`} aria-hidden />
            <span className="min-w-0 flex-1">
              <span className={`block break-words ${line.id > seen ? "font-semibold text-ink" : "text-ink"}`}>{line.title}</span>
              <span className="mt-0.5 block break-words text-muted">{[line.category, line.place].filter(Boolean).join(" · ")}</span>
              <span className="mt-0.5 block text-xs text-faint"><span className="font-mono">{line.ticket_id}</span> · {ago(line.ts, now)}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

export default function NotificationBell() {
  const [feed, setFeed] = useState<BellFeed | null>(null);
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(seenStore.get);
  const [shownSeen, setShownSeen] = useState(seen); // what was already read when the list was opened
  const box = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    const read = () => {
      const auth = token.get();
      if (auth) review.notifications(auth, seenStore.get()).then(setFeed, () => {});
    };
    read();
    const timer = window.setInterval(read, POLL_MS);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const key = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  if (!token.get()) return null; // signed out: nothing to show and nothing to ask the server
  const unread = open ? 0 : feed ? (seen >= feed.latest_id ? 0 : feed.unread) : 0;
  const toggle = () => {
    if (!open && feed) {
      setShownSeen(seen); // opening the list is reading it
      setSeen(feed.latest_id);
      seenStore.set(feed.latest_id);
    }
    setOpen(!open);
  };
  const go = (line: BellLine) => {
    setOpen(false);
    // `at` makes every click a new address, so the same complaint opens again after its panel was closed.
    navigate(`/officer/queue?ticket=${encodeURIComponent(line.ticket_id)}&at=${Date.now()}`);
  };

  return (
    <div ref={box} className="relative">
      <button
        type="button" data-testid="bell" aria-haspopup="true" aria-expanded={open} onClick={toggle}
        aria-label={unread ? `Notifications, ${unread} new` : "Notifications"}
        className="relative grid size-10 place-items-center rounded-full border border-line bg-surface text-muted transition-colors hover:bg-raised hover:text-ink"
      >
        <Bell className="size-5" aria-hidden />
        {badge(unread) && <span data-testid="bell-count" className="absolute -right-1 -top-1 min-w-5 rounded-full bg-danger px-1 text-center text-xs font-bold leading-5 text-white">{badge(unread)}</span>}
      </button>
      {open && (
        <div data-testid="bell-panel" role="region" aria-label="Notifications" className="absolute right-0 z-30 mt-2 w-[min(24rem,calc(100vw-2rem))] overflow-hidden rounded-xl border border-line bg-surface shadow-pop">
          <p className="flex items-center justify-between border-b border-line px-4 py-2.5 text-sm font-semibold">Notifications<span className="text-xs font-normal text-faint">newest first</span></p>
          {feed ? <BellList items={feed.items} seen={shownSeen} now={Date.now()} onOpen={go} /> : <p className="px-4 py-8 text-center text-sm text-muted">Loading…</p>}
        </div>
      )}
    </div>
  );
}

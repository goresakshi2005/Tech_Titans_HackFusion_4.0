// A poor connection must not lose or double a complaint (docs/DECISIONS.md #181). A submission that could not reach
// the server is kept on this device and sent again; the server gives the same number however often it arrives.
import { ApiError, type DraftEdits, type Location } from "../shared/api";

const KEY = "nivaran.pending_submission";

export type Pending = { citizenId: string; sessionId: string; edits: DraftEdits; location: Location | null; savedAt: string };

/** True when the request may simply be sent again: it never reached the server, the server was not reachable behind
 *  its gateway, or it asked us to slow down. Any other answer is the server's decision and is not retried. */
export function canRetry(e: unknown): boolean {
  if (!(e instanceof ApiError)) return true; // fetch itself failed: no connection
  return [408, 429, 502, 503, 504].includes(e.status);
}

/** Seconds to wait before attempt number `attempt` (1, 2, ...): quick at first, then at most once a minute. */
export const retryDelay = (attempt: number) => Math.min(60, 5 * 2 ** Math.max(0, attempt - 1));

/** An id for one message. The same id is sent with every retry of that message, so it is counted once. */
export function newMessageId(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `m-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
  }
}

/** Ids per text: sending the same words again after a failure reuses the id; new words get a new one. */
export function messageIds() {
  let last: { text: string; id: string } | null = null;
  return {
    for(text: string): string {
      if (last?.text !== text) last = { text, id: newMessageId() };
      return last.id;
    },
    done() {
      last = null;
    },
  };
}

function valid(v: unknown): v is Pending {
  const p = v as Pending | null;
  return !!p && typeof p.citizenId === "string" && typeof p.sessionId === "string" && typeof p.edits === "object" && p.edits !== null && typeof p.savedAt === "string";
}

export const pending = {
  /** The saved submission of this citizen, if any. One left by somebody else on a shared phone is not theirs to send. */
  load(citizenId: string | null): Pending | null {
    try {
      const p: unknown = JSON.parse(localStorage.getItem(KEY) ?? "null");
      return valid(p) && p.citizenId === citizenId ? p : null;
    } catch {
      return null;
    }
  },
  save(p: Pending) {
    try {
      localStorage.setItem(KEY, JSON.stringify(p));
    } catch {
      /* kept for this visit only */
    }
  },
  clear() {
    try {
      localStorage.removeItem(KEY);
    } catch {
      /* nothing to clear */
    }
  },
};

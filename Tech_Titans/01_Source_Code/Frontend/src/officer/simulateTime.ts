import type { Detail } from "./api";

/** Statuses whose deadline is still running; the same list the deadline check uses on the server. */
const RUNNING = ["SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED"];
const HOUR = 3_600_000;

export const hasRunningDeadline = (ticket: Pick<Detail, "status" | "sla">) =>
  RUNNING.includes(ticket.status) && !!ticket.sla.days && !!ticket.sla.due_at;

/** How many hours to move the ticket back so that it is one hour past the deadline that counts now: the complaint's
 *  own while it is with the duty officer, the level's time once it has been escalated (docs/DECISIONS.md #180). */
export function hoursPastDeadline(sla: { due_at: string | null; escalation_level?: number; level_due_at?: string | null }, now: number): number {
  const deadline = sla.escalation_level && sla.level_due_at ? sla.level_due_at : sla.due_at;
  const left = deadline ? (Date.parse(deadline) - now) / HOUR : 0;
  return Math.max(1, Math.ceil(left) + 1);
}

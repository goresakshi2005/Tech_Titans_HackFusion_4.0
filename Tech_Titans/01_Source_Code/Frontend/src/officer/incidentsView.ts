import type { Incident } from "./api";

// What the Incidents page shows for one problem, worked out from its complaints. Looks only: nothing here decides
// or changes anything.

export type Stand = "officer" | "forwarded" | "progress" | "resolved";
export const STANDS: Stand[] = ["officer", "forwarded", "progress", "resolved"];
export const STAND_NAME: Record<Stand, string> = { officer: "with an officer", forwarded: "forwarded", progress: "in progress", resolved: "resolved" };

const STAND_OF: Record<string, Stand> = {
  SUBMITTED: "officer", UNDER_REVIEW: "officer", REOPENED: "officer", ASSIGNED: "forwarded", IN_PROGRESS: "progress",
  RESOLVED_PENDING_CONFIRMATION: "resolved", CLOSED: "resolved",
};
const PRIORITY = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];
const DAY = 86_400_000;

export type Time = { tone: "late" | "soon" | "ok" | "none"; title: string; note: string; used: number | null };

export type View = {
  incident: Incident;
  counts: Record<Stand, number>;
  /** Complaints that still need work: everything but the resolved, closed and rejected ones. */
  open: number;
  waiting: number;
  overdue: boolean;
  department: string | null;
  departments: number;
  priority: string | null;
  firstFiled: string | null;
  time: Time;
  /** Lower comes first: an officer's decision, then how badly it stands against its deadline. */
  rank: number;
};

const days = (n: number) => `${n} ${n === 1 ? "day" : "days"}`;
const shortDate = (ms: number) => new Date(ms).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

export function viewOf(incident: Incident, now: number): View {
  const counts: Record<Stand, number> = { officer: 0, forwarded: 0, progress: 0, resolved: 0 };
  const byDepartment = new Map<string, number>();
  const open: Incident["tickets"] = [];
  let priority = -1;
  for (const t of incident.tickets) {
    const stand = STAND_OF[t.status];
    if (stand) counts[stand] += 1;
    if (stand && stand !== "resolved") {
      open.push(t);
      priority = Math.max(priority, PRIORITY.indexOf(t.priority_label));
    }
    if (t.department) byDepartment.set(t.department, (byDepartment.get(t.department) ?? 0) + 1);
  }
  const department = [...byDepartment.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
  const dues = open.map((t) => (t.due_at ? new Date(t.due_at).getTime() : null)).filter((d): d is number => d !== null);
  const due = dues.length ? Math.min(...dues) : null;
  const many = open.length > 1;
  let time: Time;
  if (!open.length) time = counts.resolved ? { tone: "none", title: "No work is open", note: "resolved, or waiting for the citizens", used: null } : { tone: "none", title: "–", note: "", used: null };
  else if (open.some((t) => t.intervention)) time = { tone: "late", title: "Needs human intervention", note: "No level is left above", used: 1 };
  else if (due === null) time = { tone: "none", title: "No deadline yet", note: "", used: null };
  else if (due < now) {
    const late = Math.floor((now - due) / DAY);
    time = { tone: "late", title: late < 1 ? "Overdue" : `Overdue by ${days(late)}`, note: many ? `most overdue of the ${open.length}` : `was due ${shortDate(due)}`, used: 1 };
  } else {
    const left = Math.floor((due - now) / DAY);
    time = { tone: left < 2 ? "soon" : "ok", title: left < 1 ? "Less than a day left" : `${days(left)} left`,
      note: many ? `closest deadline of the ${open.length}` : `due ${shortDate(due)}`, used: Math.min(0.95, Math.max(0.08, 1 - (due - now) / (7 * DAY))) };
  }
  const created = incident.tickets.map((t) => t.created_at).filter((d): d is string => !!d).sort();
  const lateness = time.tone === "late" ? 0 : time.tone === "soon" ? 1 : time.tone === "ok" ? 2 : 3;
  return {
    incident, counts, open: open.length, waiting: counts.officer, overdue: time.tone === "late", department, departments: byDepartment.size,
    priority: priority >= 0 ? PRIORITY[priority] : null, firstFiled: created[0] ?? null, time,
    rank: (open.length ? 0 : 100) + (counts.officer ? 0 : 10) + lateness,
  };
}

/** Most urgent first; among equals the problem with more complaints. */
export function ordered(views: View[]): View[] {
  return [...views].sort((a, b) => a.rank - b.rank || b.incident.ticket_count - a.incident.ticket_count || a.incident.display_id.localeCompare(b.incident.display_id));
}

export type Filter = "" | "open" | "waiting" | "overdue" | "sensitive";

export function inFilter(v: View, filter: Filter): boolean {
  return filter === "open" ? v.open > 0 : filter === "waiting" ? v.waiting > 0 : filter === "overdue" ? v.overdue : filter === "sensitive" ? v.incident.sensitive && v.open > 0 : true;
}

export function found(v: View, text: string): boolean {
  const q = text.trim().toLowerCase();
  if (!q) return true;
  const i = v.incident;
  return [i.display_id, i.title, i.category, i.locality ?? "", i.taluka ?? "", v.department ?? "", ...i.tickets.map((t) => t.ticket_id)].some((s) => s.toLowerCase().includes(q));
}

/** "1 with an officer · 18 forwarded": the non-empty parts, in the order of the bar. */
export function standWords(counts: Record<Stand, number>): { stand: Stand; text: string }[] {
  return STANDS.filter((s) => counts[s] > 0).map((s) => ({ stand: s, text: `${counts[s]} ${STAND_NAME[s]}` }));
}

export function totals(views: View[]) {
  const open = views.filter((v) => v.open > 0);
  return {
    open: open.length, complaints: open.reduce((n, v) => n + v.incident.ticket_count, 0), waiting: views.filter((v) => v.waiting > 0).length,
    overdue: views.filter((v) => v.overdue).length, sensitive: open.filter((v) => v.incident.sensitive).length,
  };
}

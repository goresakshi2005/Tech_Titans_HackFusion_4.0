import type { Packet } from "./api";

// What the review queue shows, worked out from the tickets the server sent. Nothing here changes a ticket
// (docs/DECISIONS.md #178).

const DAY = 86_400_000;
const SOON = 2 * DAY;

/** The statuses in which a human-lane ticket waits for an officer to decide. */
const WAITING = new Set(["SUBMITTED", "UNDER_REVIEW", "REOPENED"]);
const FINISHED = new Set(["CLOSED", "REJECTED"]);

export const isWaiting = (p: Packet) => p.route === "human" && WAITING.has(p.status);

const dueAt = (p: Packet) => (p.sla.due_at && !FINISHED.has(p.status) && p.status !== "RESOLVED_PENDING_CONFIRMATION" ? new Date(p.sla.due_at).getTime() : null);
export const isOverdue = (p: Packet, now: number) => { const due = dueAt(p); return due !== null && due < now; };
export const isDueSoon = (p: Packet, now: number) => { const due = dueAt(p); return due !== null && due >= now && due - now <= SOON; };

export type View = "all" | "needs" | "overdue" | "soon" | "auto";

export const inView = (p: Packet, view: View, now: number) =>
  view === "needs" ? isWaiting(p) : view === "overdue" ? isOverdue(p, now) : view === "soon" ? isDueSoon(p, now) : view === "auto" ? p.route === "auto" : true;

export function counts(tickets: Packet[], now: number): Record<View, number> {
  const count = (view: View) => tickets.filter((p) => inView(p, view, now)).length;
  return { all: tickets.length, needs: count("needs"), overdue: count("overdue"), soon: count("soon"), auto: count("auto") };
}

/** How many different problems the complaints are: those of one incident are one problem (docs/DECISIONS.md #199). */
export const problemCount = (tickets: Packet[]) => new Set(tickets.map((p) => p.incident?.id ?? p.ticket_id)).size;

/** The tiles by problem, beside `counts`, which stays by complaint. */
export function problems(tickets: Packet[], now: number): Record<View, number> {
  const count = (view: View) => problemCount(tickets.filter((p) => inView(p, view, now)));
  return { all: problemCount(tickets), needs: count("needs"), overdue: count("overdue"), soon: count("soon"), auto: count("auto") };
}

/** "61 complaints" under a count of problems, only when the two differ. */
export const complaintsNote = (problemsN: number, complaints: number) => (complaints > problemsN ? `${complaints} complaints` : undefined);

/** Does the ticket match what was typed in the search box? Number, incident number, problem, place or department; all words must match. */
export function matches(p: Packet, text: string): boolean {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = [p.ticket_id, p.incident?.id, p.category?.subcategory, p.category?.name, p.locality, p.taluka, p.department?.name].filter(Boolean).join(" ").toLowerCase();
  return words.every((w) => hay.includes(w));
}

export type Row = { kind: "one"; ticket: Packet } | { kind: "group"; id: string; tickets: Packet[] };

/** Tickets of one incident become one row, placed where the first of them stood. An incident filed more than once is
 * a group row under its own number even when only one of its tickets is in the list (docs/DECISIONS.md #199); an
 * incident with a single complaint stays an ordinary row. */
export function groupRows(tickets: Packet[]): Row[] {
  const members = new Map<string, Packet[]>();
  for (const p of tickets) if (p.incident) members.set(p.incident.id, [...(members.get(p.incident.id) ?? []), p]);
  const rows: Row[] = [];
  const placed = new Set<string>();
  for (const p of tickets) {
    const group = p.incident ? members.get(p.incident.id)! : [];
    if (group.length < 2 && !(p.incident && p.incident.count > 1)) rows.push({ kind: "one", ticket: p });
    else if (!placed.has(p.incident!.id)) {
      placed.add(p.incident!.id);
      rows.push({ kind: "group", id: p.incident!.id, tickets: group });
    }
  }
  return rows;
}

export type TimeLeft = {
  tone: "late" | "soon" | "ok" | "none";
  title: string;
  note: string;
  /** How much of the promised time is used, 0 to 1; null when there is nothing to draw. */
  used: number | null;
};

const days = (n: number) => `${n} ${n === 1 ? "day" : "days"}`;
const shortDate = (ms: number) => new Date(ms).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

/** The one line that says how the ticket stands against its deadline. */
export function timeLeft(p: Packet, now: number): TimeLeft {
  if (p.status === "RESOLVED_PENDING_CONFIRMATION") return { tone: "none", title: "Waiting for the citizen", note: "to confirm it is fixed", used: null };
  if (FINISHED.has(p.status)) return { tone: "none", title: "Finished", note: "", used: null };
  if (p.sla.intervention_at) return { tone: "late", title: "Needs human intervention", note: "No level is left above", used: 1 };
  if (p.sla.escalation_level > 0 && p.sla.level_due_at) {
    // Escalated: what counts now is the time its present level has, not the complaint's own deadline.
    const left = new Date(p.sla.level_due_at).getTime() - now;
    const hours = Math.max(1, Math.round(Math.abs(left) / 3_600_000));
    const who = p.sla.escalation_level_name ?? `Level ${p.sla.escalation_level}`;
    return { tone: left < 0 ? "late" : "soon", title: left < 0 ? `${who}: ${hours} h late` : `${who}: ${hours} h left`, note: `Escalated, level ${p.sla.escalation_level}`, used: null };
  }
  const due = dueAt(p);
  if (due === null) return { tone: "none", title: "No due date", note: "", used: null };
  const escalated = p.sla.escalation_level > 0 ? `Escalated, level ${p.sla.escalation_level}` : "";
  if (due < now) {
    const late = Math.floor((now - due) / DAY);
    return { tone: "late", title: late < 1 ? "Overdue" : `${days(late)} overdue`, note: escalated || `Was due ${shortDate(due)}`, used: 1 };
  }
  const left = due - now;
  const whole = Math.floor(left / DAY);
  const total = p.sla.days ? p.sla.days * DAY : null;
  return {
    tone: left <= SOON ? "soon" : "ok",
    title: whole < 1 ? "Less than a day left" : `${days(whole)} left`,
    note: [`Due ${shortDate(due)}`, escalated].filter(Boolean).join(" · "),
    used: total ? Math.min(1, Math.max(0.05, 1 - left / total)) : null,
  };
}

/** The ticket of a group that stands worst against its deadline: its line is shown for the whole group. */
export function worst(tickets: Packet[]): Packet {
  const key = (p: Packet) => dueAt(p) ?? Number.POSITIVE_INFINITY;
  return tickets.reduce((a, b) => (key(b) < key(a) ? b : a));
}

export type Kind = "safety" | "water" | "road" | "light" | "waste" | "money" | "health" | "other";

// The picture beside a complaint is chosen from plain words in its category text. It is decoration only: a category
// with none of these words gets the general picture, and no rule or routing reads this.
const WORDS: [Kind, RegExp][] = [
  ["safety", /child|women|woman|protection|harass|abuse|violence|safety/],
  ["water", /water|pipeline|leak|drain|sewer|flood/],
  ["road", /road|pothole|bridge|footpath|traffic/],
  ["light", /light|electric|power|transformer|voltage/],
  ["waste", /waste|garbage|sanitation|clean|toilet|dump/],
  ["money", /brib|corrupt|pension|ration|payment|scholarship|subsidy/],
  ["health", /health|hospital|medic|doctor|ambulance/],
];

export function kindOfText(text: string): Kind {
  const lower = text.toLowerCase();
  return WORDS.find(([, words]) => words.test(lower))?.[0] ?? "other";
}

export const kindOf = (p: Packet): Kind => kindOfText(`${p.category?.name ?? ""} ${p.category?.subcategory ?? ""}`);

export function age(created: string, now: number): string {
  const hours = (now - new Date(created).getTime()) / 3_600_000;
  return hours < 1 ? "just now" : hours < 24 ? "today" : hours < 48 ? "yesterday" : `${Math.floor(hours / 24)} days ago`;
}

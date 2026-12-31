// How ticket facts look everywhere: one colour per status, priority, lane and actor.
import { Stamp, type StampTone } from "./File";
import { Bot, Clock, ExternalLink, Hand, UserRound } from "lucide-react";
import { Badge, type Tone } from "./kit";

/** "UNDER_REVIEW" -> "under review". */
export const label = (code: string) => code.toLowerCase().replaceAll("_", " ");

const STAMP: Record<string, [string, StampTone]> = {
  SUBMITTED: ["Received", "ok"], UNDER_REVIEW: ["With officer", "brand"], ASSIGNED: ["Forwarded", "brand"], IN_PROGRESS: ["In progress", "brand"],
  RESOLVED_PENDING_CONFIRMATION: ["Resolved", "ok"], CLOSED: ["Closed", "ok"], REOPENED: ["Reopened", "accent"], REJECTED: ["Not accepted", "danger"],
};

/** A ticket's status as the stamp on its file: the same short words the citizen sees, with the status code in plain
 * words as the tooltip. `text` replaces the short word. */
export function StatusPill({ status, text }: { status: string; text?: string }) {
  const [word, tone] = STAMP[status] ?? [label(status), "brand"];
  return <Stamp tone={tone} tilt={-2} title={label(status)}>{text ?? word}</Stamp>;
}

const PRIORITY_TONE: Record<string, Tone> = { CRITICAL: "alarm", HIGH: "orange", MEDIUM: "warn", LOW: "neutral" };

export function PriorityChip({ priority, score }: { priority: string; score?: number }) {
  return <Badge tone={PRIORITY_TONE[priority] ?? "neutral"} title={score === undefined ? undefined : `Score ${score}`}>{priority}</Badge>;
}

export function RouteChip({ route }: { route: "auto" | "human" | null }) {
  if (!route) return null;
  return <Badge tone={route === "auto" ? "info" : "violet"}>{route.toUpperCase()}</Badge>;
}

/** Rule ids in plain words. The id itself (spec section 8) stays readable as the first part and in the tooltip. */
const RULE_WORDS: Record<string, string> = {
  R0_NO_CATEGORY: "No category",
  R1_SENSITIVE: "Sensitive",
  R2_IDENTITY_HIDING: "Identity hidden",
  R3_AUTO_NOT_ALLOWED: "No automatic lane",
  R4_LOW_CONFIDENCE: "Low confidence",
  R5_RISK_SIGNAL: "Risk to a person",
  R6_DISPUTE_REOPENED: "Disputed",
  R7_LLM_UNAVAILABLE: "AI unavailable",
  R8_PROMPT_INJECTION: "Instruction in text",
  R9_LOCAL_REVIEW: "Local rule: review",
  R_AUTO_OK: "Routine",
};

export function RuleChip({ id, title }: { id: string; title?: string }) {
  const words = RULE_WORDS[id];
  const code = id.startsWith("R_") ? "" : id.split("_")[0];
  return (
    <Badge tone={id === "R_AUTO_OK" ? "info" : "neutral"} title={title ? `${id}: ${title}` : id}>
      {words ? <>{code && <span className="font-mono opacity-70">{code}</span>}{words}</> : <span className="font-mono">{id}</span>}
    </Badge>
  );
}

type Risk = "LOW" | "MEDIUM" | "HIGH";
const RISK_TONE: Record<Risk, Tone> = { HIGH: "orange", MEDIUM: "warn", LOW: "neutral" };

export function RiskChip({ label: risk, level, name }: { label: Risk | null; level: number; name?: string | null }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      {risk ? <Badge tone={RISK_TONE[risk]} title="Estimated from demo history">{risk}</Badge> : <span className="text-faint">Not checked yet</span>}
      {level > 0 && <Badge tone="alarm" title={name ? `Level ${level}: ${name}` : undefined}>Escalated, level {level}</Badge>}
    </span>
  );
}

export function TraceAnchor({ url, label: name }: { url: string; label: string }) {
  return (
    <a className="inline-flex items-center gap-1 font-medium text-brand-text underline underline-offset-2 hover:no-underline" href={url} target="_blank" rel="noreferrer" aria-label={name}>
      Open <ExternalLink className="size-3.5" aria-hidden />
    </a>
  );
}

/** The AI's stated confidence as a bar. It is an estimate, which the title says. */
export function ConfidenceMeter({ value }: { value: number | null }) {
  if (value === null) return <span className="text-faint">None</span>;
  const percent = Math.round(value * 100);
  const colour = percent >= 80 ? "bg-brand" : percent >= 60 ? "bg-warn-text" : "bg-danger";
  return (
    <span className="inline-flex items-center gap-2" title="The AI's own estimate">
      <span className="h-1.5 w-12 overflow-hidden rounded-full bg-raised" aria-hidden>
        <span className={`block h-full rounded-full ${colour}`} style={{ width: `${percent}%` }} />
      </span>
      <span className="tabular-nums">{percent}%</span>
    </span>
  );
}

export type Actor = "AI_SYSTEM" | "HUMAN_OFFICER" | "CITIZEN" | "SCHEDULER";
const ACTOR = { AI_SYSTEM: Bot, HUMAN_OFFICER: UserRound, CITIZEN: Hand, SCHEDULER: Clock };
export const ACTORS = Object.keys(ACTOR) as Actor[];

export function ActorIcon({ actor }: { actor: Actor }) {
  const Icon = ACTOR[actor] ?? UserRound;
  return <Icon className="inline size-4 shrink-0 text-faint" aria-hidden />;
}

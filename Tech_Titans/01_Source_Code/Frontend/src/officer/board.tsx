import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Badge } from "../ui/kit";
import { ICON, TINT } from "./QueueTable";
import { kindOfText } from "./queueView";

// The parts the officer's list pages share with the review queue: a row of tiles, the picture beside a row, a column
// head, one chip that says how a complaint stands. Looks only; no page decides anything here (docs/DECISIONS.md #190).

export type TileSpec = { key: string; name: string; value: ReactNode; icon: LucideIcon; tint: string; strong?: string; note?: string; /** What changed lately, in a few words. */ trend?: { text: string; tone: "up" | "calm" } };

const TILE = "flex items-center gap-2.5 rounded-xl border bg-surface px-3 py-3 text-left shadow-card transition-colors hover:bg-raised sm:gap-3.5 sm:px-4 sm:py-3.5";

function TileBody({ tile }: { tile: TileSpec }) {
  return (
    <>
      <span className={`hidden size-9 shrink-0 place-items-center rounded-xl min-[360px]:grid sm:size-11 ${tile.tint}`}><tile.icon className="size-5" aria-hidden /></span>
      <span className="min-w-0">
        <span className={`block text-2xl font-bold leading-none tabular-nums ${tile.strong ?? ""}`}>{tile.value}</span>
        <span className="mt-1.5 block text-sm text-muted">{tile.name}</span>
        {tile.note && <span className="block text-xs text-faint">{tile.note}</span>}
        {tile.trend && <span className={`mt-0.5 block text-xs font-semibold ${tile.trend.tone === "up" ? "text-danger-text" : "text-faint"}`}>{tile.trend.text}</span>}
      </span>
    </>
  );
}

/** Tiles that lead to another page. */
export function LinkTiles({ tiles, to, className = "grid-cols-2 xl:grid-cols-4" }: { tiles: TileSpec[]; to: Record<string, string>; className?: string }) {
  return (
    <div className={`grid gap-3 ${className}`}>
      {tiles.map((tile) => <Link key={tile.key} to={to[tile.key]} data-testid={`tile-${tile.key}`} className={`${TILE} border-line`}><TileBody tile={tile} /></Link>)}
    </div>
  );
}

/** Tiles that only say a number. */
export function StatTiles({ tiles, className = "grid-cols-1 sm:grid-cols-3" }: { tiles: TileSpec[]; className?: string }) {
  return (
    <div className={`grid gap-3 ${className}`}>
      {tiles.map((tile) => <div key={tile.key} data-testid={`tile-${tile.key}`} className={`${TILE} border-line hover:bg-surface`}><TileBody tile={tile} /></div>)}
    </div>
  );
}

/** Tiles that choose what the list below shows. Pressing the chosen one again shows everything. */
export function FilterTiles({ tiles, chosen, onChoose, className = "grid-cols-2 xl:grid-cols-4" }: { tiles: TileSpec[]; chosen: string; onChoose: (key: string) => void; className?: string }) {
  return (
    <div className={`grid gap-3 ${className}`}>
      {tiles.map((tile) => (
        <button key={tile.key} type="button" data-testid={`tile-${tile.key}`} aria-pressed={chosen === tile.key} onClick={() => onChoose(chosen === tile.key ? "" : tile.key)}
          className={`${TILE} ${chosen === tile.key ? "border-brand ring-1 ring-brand" : "border-line"}`}>
          <TileBody tile={tile} />
        </button>
      ))}
    </div>
  );
}

/** The picture beside a row: chosen from plain words of the complaint type, tinted by priority. Decoration only. */
export function Picture({ text, priority }: { text: string; priority?: string | null }) {
  const Icon = ICON[kindOfText(text)];
  const tint = TINT[(priority ?? "LOW") as keyof typeof TINT] ?? TINT.LOW;
  return (
    <span className={`grid size-10 shrink-0 place-items-center rounded-xl ${tint}`} title={priority ? `Priority: ${priority.toLowerCase()}` : undefined}>
      <Icon className="size-5" aria-hidden />
      {priority && <span className="sr-only">Priority: {priority.toLowerCase()}</span>}
    </span>
  );
}

export const HEAD = "hidden bg-raised/60 text-[0.6875rem] font-bold uppercase tracking-widest text-faint";
export const HEAD_CELL = "px-4 py-2.5";
export const CELL = "px-4 py-1 lg:py-3";
export const ROW = "border-t border-line py-2 transition-colors hover:bg-raised lg:py-0";
export const EYEBROW = "text-xs font-bold uppercase tracking-widest text-muted";
const ACTION = "inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3.5 text-sm font-semibold transition-colors";
export const DECIDE = `${ACTION} bg-accent text-on-accent shadow-sm hover:bg-accent-hover`;
export const OPEN = `${ACTION} border border-line-strong bg-surface text-brand-text hover:bg-raised`;

type Risk = "LOW" | "MEDIUM" | "HIGH" | null;

/** One chip for how a complaint stands, the most serious fact only: escalated, then late, then the estimated risk. */
export function Standing({ level, name, overdue, risk }: { level: number; name?: string | null; overdue?: boolean; risk?: Risk }) {
  if (level > 0) return <Badge tone="alarm" title={name ? `Level ${level}: ${name}` : undefined}>Escalated · level {level}</Badge>;
  if (overdue) return <Badge tone="alarm">Overdue</Badge>;
  if (risk === "HIGH") return <Badge tone="orange" title="Estimated from demo history">High delay risk</Badge>;
  if (risk === "MEDIUM") return <Badge tone="warn" title="Estimated from demo history">Some delay risk</Badge>;
  return <span className="text-xs text-faint">{risk === "LOW" ? "On track" : "Not checked yet"}</span>;
}

/** The first sentence of a longer explanation, for a list row. The whole text stays on the complaint itself. */
export function firstSentence(text: string | null | undefined): string {
  const t = (text ?? "").trim();
  const end = t.search(/[.!?](\s|$)/);
  return end === -1 ? t : t.slice(0, end + 1);
}

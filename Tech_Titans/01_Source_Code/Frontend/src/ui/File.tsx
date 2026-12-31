import type { ReactNode } from "react";

// A complaint shown as an office file (docs/DECISIONS.md #174): an ink stamp for where it stands, and its movement
// from desk to desk. Both say everything in words; the colour and the tilt are decoration.

export type StampTone = "ok" | "brand" | "accent" | "danger";

const INK: Record<StampTone, string> = {
  ok: "border-ok-text text-ok-text",
  brand: "border-brand-text text-brand-text",
  accent: "border-accent-text text-accent-text",
  danger: "border-danger-text text-danger-text",
};

type StampProps = { tone?: StampTone; tilt?: number; size?: "sm" | "lg"; /** A second, smaller line: a date. */ note?: string; title?: string; children: ReactNode };

export function Stamp({ tone = "brand", tilt = -4, size = "sm", note, title, children }: StampProps) {
  const shape = size === "lg" ? "border-[3px] border-double px-3 py-1.5 text-base" : "border-2 px-2 py-0.5 text-[0.6875rem]";
  return (
    <span data-testid="stamp" title={title} className={`inline-block shrink-0 select-none whitespace-nowrap text-center font-mono font-bold uppercase tracking-wider ${shape} ${INK[tone]}`} style={{ transform: `rotate(${tilt}deg)` }}>
      {children}
      {note && <span className="block text-[0.625rem] font-semibold tracking-normal">{note}</span>}
    </span>
  );
}

export type Desk = { name: string; /** When the file left this desk. */ when?: string; stamp?: ReactNode };

type Props = {
  desks: Desk[];
  /** The desk the file is on now. A number past the last desk means the file is closed. */
  current: number;
  /** Said under the current desk, e.g. "File is here now". */
  here: string;
  className?: string;
};

export function FileMovement({ desks, current, here, className = "" }: Props) {
  return (
    <ol className={`divide-y divide-line border border-line bg-surface ${className}`} data-testid="file-movement" data-at={Math.min(current, desks.length)}>
      {desks.map((desk, i) => {
        const done = i < current;
        const now = i === current;
        const mark = done ? "bg-ok-text text-surface" : now ? "border-[3px] border-accent text-accent-text" : "border-2 border-dashed border-line-strong text-muted";
        return (
          <li key={i} aria-current={now ? "step" : undefined} className={`flex items-center gap-3 px-4 py-3 ${now ? "bg-accent-soft" : ""}`}>
            <span aria-hidden className={`grid size-7 shrink-0 place-items-center rounded-full text-sm font-bold ${mark}`}>{i + 1}</span>
            <span className="min-w-0 flex-1">
              <span className={`block font-semibold ${done || now ? "text-ink" : "text-muted"}`}>{desk.name}</span>
              {done && desk.when && <span className="block text-xs text-muted">{desk.when}</span>}
              {now && <span className="block text-xs font-semibold text-accent-text">{here}</span>}
            </span>
            {done && desk.stamp}
          </li>
        );
      })}
    </ol>
  );
}

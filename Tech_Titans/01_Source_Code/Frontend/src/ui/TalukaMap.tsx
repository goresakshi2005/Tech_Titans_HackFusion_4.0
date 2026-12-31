import type { ReactNode } from "react";
import outline from "../geo/talukas.json";
import { heatStep } from "./charts";

type Shape = (typeof outline.shapes)[number];
const key = (name: string) => name.trim().toLowerCase();

export type TalukaMapProps = {
  /** A count per taluka name, however the name is capitalised. */
  values: Record<string, number>;
  /** How many repeated problems to flag on a taluka. */
  markers?: Record<string, number>;
  picked?: string | null;
  onPick?: (taluka: string) => void;
  /** "Loha: 4 open complaints". Also used as the hover text. */
  describe: (taluka: string, count: number, flagged: number) => string;
  markerLabel?: string;
  /** Where the outlines come from, and that the picture is illustrative. */
  credit: ReactNode;
  notOnMap?: (names: string) => ReactNode;
};

/** The talukas shaded by a count: one blue ramp, darker means more. The outlines come from an open boundary file
    (docs/DECISIONS.md #152); the counts come from the caller. A taluka that has a count but no outline is listed below. */
export default function TalukaMap({ values, markers = {}, picked, onPick, describe, markerLabel, credit, notOnMap }: TalukaMapProps) {
  const counts = new Map(Object.entries(values).map(([name, n]) => [key(name), n]));
  const flags = new Map(Object.entries(markers).map(([name, n]) => [key(name), n]));
  const drawn = new Set(outline.shapes.map((s) => key(s.name)));
  const missing = Object.entries(values).filter(([name, n]) => n > 0 && !drawn.has(key(name)));
  const max = Math.max(0, ...outline.shapes.map((s) => counts.get(key(s.name)) ?? 0));
  const pickedKey = picked ? key(picked) : null;
  // The picked taluka is drawn last so that its outline is not covered by its neighbours.
  const order = [...outline.shapes].sort((a, b) => Number(key(a.name) === pickedKey) - Number(key(b.name) === pickedKey));

  const area = (s: Shape) => {
    const count = counts.get(key(s.name)) ?? 0;
    const isPicked = key(s.name) === pickedKey;
    const label = describe(s.name, count, flags.get(key(s.name)) ?? 0);
    const press = onPick && (() => onPick(s.name));
    return (
      <path
        key={s.name}
        d={s.d}
        data-taluka={s.name}
        data-count={count}
        fill={count > 0 ? `var(--heat-${heatStep(count, max)})` : "var(--raised)"}
        stroke={isPicked ? "var(--ink)" : "var(--surface)"}
        strokeWidth={isPicked ? 2.5 : 1.5}
        strokeLinejoin="round"
        className={press ? "cursor-pointer outline-none hover:brightness-90 focus-visible:brightness-75" : undefined}
        {...(press && {
          role: "button",
          tabIndex: 0,
          "aria-pressed": isPicked,
          "aria-label": label,
          onClick: press,
          onKeyDown: (e: React.KeyboardEvent) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              press();
            }
          },
        })}
      >
        <title>{label}</title>
      </path>
    );
  };

  return (
    <figure data-testid="taluka-map" className="m-0">
      <svg viewBox={`-4 -4 ${outline.width + 8} ${outline.height + 8}`} className="mx-auto block h-auto max-h-[44rem] w-full" role="group" aria-label="Map of talukas">
        {order.map(area)}
        <g pointerEvents="none" fontFamily="inherit" textAnchor="middle">
          {outline.shapes.map((s) => {
            const count = counts.get(key(s.name)) ?? 0;
            const ink = count > 0 ? `var(--heat-ink-${heatStep(count, max)})` : "var(--muted)";
            // A halo in the taluka's own colour keeps a label readable where it runs over a neighbour.
            const halo = { paintOrder: "stroke", stroke: count > 0 ? `var(--heat-${heatStep(count, max)})` : "var(--raised)", strokeWidth: 4, strokeLinejoin: "round" } as const;
            const flagged = flags.get(key(s.name)) ?? 0;
            return (
              <g key={s.name}>
                <text x={s.x} y={s.y - (count > 0 ? 3 : -5)} fontSize="14" fill={ink} {...halo}>{s.name}</text>
                {count > 0 && <text x={s.x} y={s.y + 15} fontSize="16" fontWeight="600" fill={ink} {...halo}>{count}</text>}
                {flagged > 0 && (
                  <g data-marker={s.name}>
                    <circle cx={s.x} cy={s.y - 30} r="11" fill="var(--series-2)" stroke="var(--surface)" strokeWidth="2" />
                    <text x={s.x} y={s.y - 25} fontSize="14" fontWeight="700" fill="#0f172a">{flagged}</text>
                  </g>
                )}
              </g>
            );
          })}
        </g>
      </svg>
      <figcaption className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        {max > 0 && (
          <span className="flex items-center gap-1.5" aria-label={`Colour scale from 1 to ${max}`}>
            1 {[1, 2, 3, 4, 5].map((step) => <span key={step} className="size-3.5 rounded-sm" style={{ background: `var(--heat-${step})` }} aria-hidden />)} {max}
          </span>
        )}
        {markerLabel && flags.size > 0 && (
          <span className="flex items-center gap-1.5">
            <span className="size-3.5 rounded-full" style={{ background: "var(--series-2)" }} aria-hidden /> {markerLabel}
          </span>
        )}
        <span className="text-faint">{credit}</span>
      </figcaption>
      {missing.length > 0 && notOnMap && (
        <p className="mt-1 text-xs text-muted" data-testid="not-on-map">{notOnMap(missing.map(([name, n]) => `${name} (${n})`).join(", "))}</p>
      )}
    </figure>
  );
}

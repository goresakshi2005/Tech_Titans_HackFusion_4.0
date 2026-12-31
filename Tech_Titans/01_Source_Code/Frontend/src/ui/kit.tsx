// The shared building blocks. Pages compose these and add layout only, so every screen looks the same.
import { ChevronLeft, ChevronRight, Inbox, Info, LoaderCircle, Moon, Sun } from "lucide-react";
import { useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { currentTextSize, currentTheme, saveTextSize, saveTheme, type TextSize, type Theme } from "./theme";

// --- buttons -----------------------------------------------------------------------------------------------------

type Variant = "primary" | "accent" | "secondary" | "ghost" | "danger" | "link";
type Size = "sm" | "md" | "lg";

const VARIANT: Record<Variant, string> = {
  primary: "bg-brand text-on-brand shadow-sm hover:bg-brand-hover",
  accent: "bg-accent text-on-accent shadow-sm hover:bg-accent-hover",
  secondary: "border border-line-strong bg-surface text-ink hover:bg-raised",
  ghost: "text-muted hover:bg-raised hover:text-ink",
  danger: "bg-danger text-white shadow-sm hover:opacity-90",
  link: "text-brand-text underline underline-offset-2 hover:no-underline",
};
const SIZE: Record<Size, string> = { sm: "min-h-8 px-3 text-sm", md: "min-h-10 px-4 text-sm", lg: "min-h-12 px-5 text-base" };

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size; block?: boolean; busy?: boolean; selected?: boolean };

/** `type` defaults to "button": a form's submit button must say so. */
export function Button({ variant = "secondary", size = "md", block, busy, selected, className = "", children, ...rest }: ButtonProps) {
  const shape = variant === "link" ? "" : `rounded-lg font-medium ${SIZE[size]}`;
  const chosen = selected ? "border-brand bg-brand-soft text-brand-text" : VARIANT[variant];
  return (
    <button
      type="button"
      {...rest}
      className={`inline-flex items-center justify-center gap-2 transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${shape} ${chosen} ${block ? "w-full" : ""} ${className}`}
    >
      {busy && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

// --- surfaces ----------------------------------------------------------------------------------------------------

export const CARD = "rounded-xl border border-line bg-surface shadow-card";

export function Card({ className = "", children, ...rest }: React.HTMLAttributes<HTMLElement>) {
  return <section {...rest} className={`${CARD} ${className}`}>{children}</section>;
}

export function SectionTitle({ children, note }: { children: ReactNode; note?: ReactNode }) {
  return (
    <h3 className="text-sm font-semibold text-ink">
      {children}
      {note && <span className="ml-1 font-normal text-faint">{note}</span>}
    </h3>
  );
}

// --- badges ------------------------------------------------------------------------------------------------------

export type Tone = "neutral" | "brand" | "ok" | "warn" | "orange" | "danger" | "alarm" | "info" | "violet";

const TONE: Record<Tone, string> = {
  neutral: "bg-raised text-muted",
  brand: "bg-brand-soft text-brand-text",
  ok: "bg-ok-soft text-ok-text",
  warn: "bg-warn-soft text-warn-text",
  orange: "bg-orange-soft text-orange-text",
  danger: "bg-danger-soft text-danger-text",
  alarm: "bg-danger text-white",
  info: "bg-info-soft text-info-text",
  violet: "bg-violet-soft text-violet-text",
};

export function Badge({ tone = "neutral", title, mono, children }: { tone?: Tone; title?: string; mono?: boolean; children: ReactNode }) {
  return (
    <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${mono ? "font-mono" : ""} ${TONE[tone]}`}>
      {children}
    </span>
  );
}

// --- messages ----------------------------------------------------------------------------------------------------

const ALERT: Record<"danger" | "warn" | "info" | "ok", string> = {
  danger: "bg-danger-soft text-danger-text",
  warn: "bg-warn-soft text-warn-text",
  info: "bg-info-soft text-info-text",
  ok: "bg-ok-soft text-ok-text",
};

export function Notice({ tone = "danger", role = "alert", className = "", children, ...rest }: { tone?: keyof typeof ALERT; role?: "alert" | "status" | "note" } & React.HTMLAttributes<HTMLParagraphElement>) {
  return <p {...rest} role={role} className={`rounded-lg px-3 py-2 text-sm ${ALERT[tone]} ${className}`}>{children}</p>;
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className={`${CARD} flex flex-col items-center gap-2 px-6 py-10 text-center text-muted`}>
      <Inbox className="size-8 text-faint" aria-hidden />
      <p>{children}</p>
    </div>
  );
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className={`${CARD} space-y-3 p-4`} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-4 animate-pulse rounded bg-raised" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </div>
  );
}

// --- forms -------------------------------------------------------------------------------------------------------

export const INPUT = "mt-1 w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-ink placeholder:text-faint";

export function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="font-medium text-muted">{label}</span>
      {hint && <span className="ml-1 text-faint">{hint}</span>}
      {children}
    </label>
  );
}

// --- tables ------------------------------------------------------------------------------------------------------

export const TD = "px-3 py-2 align-top";
export const TR = "border-t border-line";

export function DataTable({ columns, children }: { columns: string[]; children: ReactNode }) {
  return (
    <div className={`${CARD} overflow-x-auto`}>
      <table className="w-full text-left text-sm">
        <thead className="bg-raised text-xs uppercase tracking-wide text-muted">
          <tr>{columns.map((h) => <th key={h} scope="col" className="whitespace-nowrap px-3 py-2.5 font-semibold">{h}</th>)}</tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

// --- brand and theme ---------------------------------------------------------------------------------------------

export function Logo({ size = "md", tagline }: { size?: "md" | "lg"; tagline?: string }) {
  const mark = size === "lg" ? "size-12 rounded-2xl" : "size-9 rounded-xl";
  return (
    <span className="inline-flex items-center gap-3">
      <span className={`grid shrink-0 place-items-center bg-brand text-on-brand ${mark}`} aria-hidden>
        <svg viewBox="0 0 24 24" className={size === "lg" ? "size-7" : "size-5"} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M4 12.5 9.5 18 20 6.5" />
        </svg>
      </span>
      <span className="leading-tight">
        <span className={`block font-semibold tracking-tight text-ink ${size === "lg" ? "text-3xl" : "text-lg"}`}>Nivaran AI</span>
        {tagline && <span className="block text-xs text-muted">{tagline}</span>}
      </span>
    </span>
  );
}

export function ThemeSwitch({ label }: { label: string }) {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  const next: Theme = theme === "dark" ? "light" : "dark";
  return (
    <Button
      variant="ghost"
      size="sm"
      aria-label={label}
      title={label}
      className="!px-2"
      onClick={() => {
        saveTheme(next);
        setTheme(next);
      }}
    >
      {theme === "dark" ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
    </Button>
  );
}

/** "A+" makes everything on the page larger; pressed again, it goes back. Remembered in this browser. */
export function TextSizeSwitch({ label }: { label: string }) {
  const [size, setSize] = useState<TextSize>(currentTextSize);
  const next: TextSize = size === "large" ? "normal" : "large";
  return (
    <Button
      variant="ghost"
      size="sm"
      data-testid="text-size"
      aria-label={label}
      aria-pressed={size === "large"}
      title={label}
      className={`!px-2 font-semibold ${size === "large" ? "!bg-brand-soft !text-brand-text" : ""}`}
      onClick={() => {
        saveTextSize(next);
        setSize(next);
      }}
    >
      <span aria-hidden>A{size === "large" ? "−" : "+"}</span>
    </Button>
  );
}

// --- help, long lists --------------------------------------------------------------------------------------------

/** An explanation that stays out of the way: an (i) that shows its text on hover or focus. The text is in the page for
 * screen readers either way. `align` is the side of the icon the box grows towards. */
export function InfoTip({ children, align = "left", label = "About this" }: { children: ReactNode; align?: "left" | "right"; label?: string }) {
  return (
    <span className="group/tip relative inline-flex align-middle">
      <button type="button" aria-label={label} className="grid size-5 place-items-center rounded-full text-faint hover:text-ink focus-visible:text-ink">
        <Info className="size-4" aria-hidden />
      </button>
      <span
        role="note"
        className={`absolute top-full z-30 mt-1.5 hidden w-72 rounded-lg border border-line bg-surface p-3 text-left text-xs font-normal normal-case leading-relaxed tracking-normal text-muted shadow-pop group-hover/tip:block group-focus-within/tip:block max-sm:fixed max-sm:inset-x-4 max-sm:top-auto max-sm:w-auto ${align === "left" ? "sm:left-0" : "sm:right-0"}`}
      >
        {children}
      </span>
    </span>
  );
}

/** A card heading with an optional explanation behind an (i) and an optional control on the right. */
export function CardHead({ title, info, action, className = "" }: { title: ReactNode; info?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={`flex flex-wrap items-center justify-between gap-2 ${className}`}>
      <h2 className="flex items-center gap-1.5 text-base font-semibold">{title}{info && <InfoTip>{info}</InfoTip>}</h2>
      {action}
    </div>
  );
}

/** Splits a long list into pages. The page falls back to the last one when the list shrinks. */
export function usePaged<T>(items: T[], size = 25) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(items.length / size));
  const at = Math.min(page, pages - 1);
  return { rows: items.slice(at * size, at * size + size), page: at, pages, total: items.length, size, setPage };
}

export function Pager({ page, pages, total, size, setPage, noun = "rows" }: { page: number; pages: number; total: number; size: number; setPage: (p: number) => void; noun?: string }) {
  if (total <= size) return null;
  return (
    <nav aria-label="Pages" className="flex items-center justify-between gap-3 text-sm text-muted" data-testid="pager">
      <span className="tabular-nums">{page * size + 1}–{Math.min(total, (page + 1) * size)} of {total} {noun}</span>
      <span className="flex items-center gap-1">
        <Button size="sm" className="!px-2" aria-label="Previous page" disabled={page === 0} onClick={() => setPage(page - 1)}><ChevronLeft className="size-4" aria-hidden /></Button>
        <span className="px-1 tabular-nums">{page + 1} / {pages}</span>
        <Button size="sm" className="!px-2" aria-label="Next page" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}><ChevronRight className="size-4" aria-hidden /></Button>
      </span>
    </nav>
  );
}

/** Shows the first `first` items and a button for the rest. */
export function ShowMore<T>({ items, first = 3, noun = "items", children }: { items: T[]; first?: number; noun?: string; children: (shown: T[]) => ReactNode }) {
  const [all, setAll] = useState(false);
  const more = items.length - first;
  return (
    <>
      {children(all ? items : items.slice(0, first))}
      {more > 0 && (
        <Button variant="link" className="mt-2 text-sm" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${items.length} ${noun}`}
        </Button>
      )}
    </>
  );
}

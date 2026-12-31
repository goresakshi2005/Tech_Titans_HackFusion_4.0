import { Landmark } from "lucide-react";
import type { ReactNode } from "react";
import { strings } from "../shared/i18n";

// The frame of a public-service site, shared by every page (docs/DECISIONS.md #174). Colours and words only:
// no emblem, seal or government logo is used anywhere.

/** The thin saffron, white and green line under the top strip. */
export function FlagLine() {
  return <div aria-hidden className="flex h-1.5 print:hidden"><span className="flex-1 bg-saffron" /><span className="flex-1 bg-white" /><span className="flex-1 bg-flag-green" /></div>;
}

/** The dark strip at the very top. It is dark in both themes, so what sits in it uses the dark colours. */
export function TopStrip({ children }: { children: ReactNode }) {
  return (
    <div data-theme="dark" className="bg-chrome-deep text-sm text-ink print:hidden">
      <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-x-4 px-4 py-1">{children}</div>
    </div>
  );
}

/** The name of the service. `subtitle` says which part of it this is; it is in the reader's language where one is known. */
export function Brand({ subtitle = strings.en.govSubtitle, small }: { subtitle?: string; small?: boolean }) {
  return (
    <span className="flex min-w-0 items-center gap-3 text-left text-white">
      <span className={`grid shrink-0 place-items-center rounded-full border-2 border-white ${small ? "size-10" : "size-11 sm:size-14"}`} aria-hidden><Landmark className={small ? "size-5" : "size-6 sm:size-7"} /></span>
      <span className="min-w-0 leading-tight">
        <span lang="mr" className={`block font-bold ${small ? "text-xl" : "text-2xl sm:text-[1.75rem]"}`}>निवारण</span>
        <span className={`block text-white/85 ${small ? "text-xs" : "text-sm"}`}>Nivaran AI · {subtitle}</span>
      </span>
    </span>
  );
}

/** The navy band with the name on the left. `children` go on the right. */
export function Masthead({ brand, children }: { brand: ReactNode; children?: ReactNode }) {
  return (
    <div className="bg-chrome text-white print:hidden">
      <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3 sm:py-4">
        {brand}
        {children}
      </div>
    </div>
  );
}

export const FOOT_LINK = "underline underline-offset-2 hover:no-underline";

export function SiteFooter({ children }: { children?: ReactNode }) {
  return (
    <footer className="mt-8 bg-chrome-deep text-sm text-white/85 print:hidden">
      <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-x-8 gap-y-3 px-4 py-5">
        {children}
      </div>
    </footer>
  );
}

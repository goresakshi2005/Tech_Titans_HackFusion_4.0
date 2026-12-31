import { Activity, Building2, ChartColumn, FileStack, ChevronDown, ChevronRight, ClipboardCheck, Database, FlaskConical, Grid3x3, Layers, LayoutDashboard, ListChecks, ScrollText, ShieldAlert, SlidersHorizontal, Timer, Wrench, type LucideIcon } from "lucide-react";
import { lazy, Suspense, useEffect, useState, type ReactElement } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { api, type Health } from "../shared/api";
import { review, token } from "./api";
import HealthBanner from "../shared/HealthBanner";
import { Brand, FlagLine } from "../ui/Frame";
import { InfoTip, Skeleton, ThemeSwitch } from "../ui/kit";
import AuditLog from "./AuditLog";
import Categories from "./Categories";
import DataFiles from "./DataFiles";
import Departments from "./Departments";
import Hotspots from "./Hotspots";
import Incidents from "./Incidents";
import Assistant from "./Assistant";
import NotificationBell from "./NotificationBell";
import Overview from "./Overview";
import PolicyUpdates from "./PolicyUpdates";
import Queue from "./Queue";
import RedTeam from "./RedTeam";
import Scorecard from "./Scorecard";
import WorkOrders from "./WorkOrders";
import Simulator from "./Simulator";
import SlaBoard from "./SlaBoard";
import Traces from "./Traces";

// The chart library is large and only this page draws with it, so it is fetched when the page is opened.
const Analytics = lazy(() => import("./Analytics"));

type Page = { path: string; name: string; blurb: string; icon: LucideIcon; element: ReactElement };

// One list drives the sidebar, the routes and the page headings.
const GROUPS: [string, Page[]][] = [
  ["Work", [
    { path: "", name: "Dashboard", blurb: "What waits for an officer, first. Everything else is being handled and is listed below it.", icon: LayoutDashboard, element: <Overview /> },
    { path: "queue", name: "Review queue", blurb: "Open complaints, highest priority first. Select a ticket to act on it.", icon: ListChecks, element: <Queue /> },
    { path: "work-orders", name: "Work orders", blurb: "What each department has been asked to do, and how far it has got. A finished work order does not close a complaint.", icon: Wrench, element: <WorkOrders /> },
    { path: "incidents", name: "Incidents", blurb: "Complaints about one problem, grouped. Each keeps its own number and status.", icon: Layers, element: <Incidents /> },
    { path: "departments", name: "Departments", blurb: "Each department's complaints and linked tasks, as counts. Select a department to open its complaints.", icon: Building2, element: <Departments /> },
    { path: "sla", name: "SLA board", blurb: "Which tickets are about to run late, where problems repeat and where work piles up.", icon: Timer, element: <SlaBoard /> },
  ]],
  ["Insight", [
    { path: "analytics", name: "Analytics", blurb: "How many complaints came in, where they went and how long they took. Counts only.", icon: ChartColumn, element: <Analytics /> },
    { path: "hotspots", name: "Hotspots", blurb: "Where open complaints are piling up, unusual rises, and places that have gone quiet.", icon: Grid3x3, element: <Hotspots /> },
  ]],
  ["Proof", [
    { path: "traces", name: "Traces", blurb: "The public Langfuse trace of every complaint: the agents' steps, the rules applied, the past cases found and the tools used. Names and contact details are masked. For sensitive or unclassified complaints the text is left out completely.", icon: Activity, element: <Traces /> },
    { path: "audit", name: "Audit log", blurb: "Everything the AI, officers, citizens and the scheduler did, newest first.", icon: ScrollText, element: <AuditLog /> },
    { path: "red-team", name: "Red team", blurb: "Try to trick the system. The text goes through the same intake, classification and policy rules as a real complaint, but no ticket is created. The AI is also offered the real tools, and the result shows what the policy layer would do with each call.", icon: ShieldAlert, element: <RedTeam /> },
    { path: "scorecard", name: "Scorecard", blurb: "The system scores itself: past cases with a known answer, the red-team texts and the status rules.", icon: ClipboardCheck, element: <Scorecard /> },
    { path: "simulator", name: "Policy simulator", blurb: "What if the rules were stricter or looser? Replays the policy gate over stored tickets. Nothing is changed.", icon: FlaskConical, element: <Simulator /> },
  ]],
  ["Setup", [
    { path: "policy", name: "Policy updates", blurb: "Activate a new set of rules while the system runs: which department, how many days, which extra questions. Open complaints keep their number and history and are checked against the new rules. A set with a mistake is refused whole.", icon: FileStack, element: <PolicyUpdates /> },
    { path: "categories", name: "Category policy", blurb: "The category master with its policy flags, read live from the database.", icon: SlidersHorizontal, element: <Categories /> },
    { path: "data", name: "Data files", blurb: "Replace the category file while the system runs. The next complaint follows the new policy, with no restart.", icon: Database, element: <DataFiles /> },
  ]],
];
const PAGES = GROUPS.flatMap(([, pages]) => pages);

const link = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-3 whitespace-nowrap rounded-lg px-3 py-2 text-sm transition-colors ${
    isActive ? "bg-brand-soft font-semibold text-brand-text lg:shadow-[inset_3px_0_0_var(--saffron)]" : "text-ink hover:bg-raised"
  }`;

/** The groups an officer opens now and then. They stay folded until asked for, or until one of their pages is open. */
const FOLDED = new Set(["Proof", "Setup"]);

export default function OfficerApp() {
  const { pathname } = useLocation();
  const here = pathname.replace(/^\/officer\/?/, "").replace(/\/$/, "");
  const page = PAGES.find((p) => p.path === here) ?? PAGES[0];
  const waiting = useWaiting(pathname);
  const group = GROUPS.find(([, pages]) => pages.includes(page))![0];
  const [unfolded, setUnfolded] = useState<string[]>([]);
  const shown = (name: string) => !FOLDED.has(name) || name === group || unfolded.includes(name);
  // On a wide screen the assistant is docked beside the Dashboard, and only there: the other pages keep their full
  // width and open it from the page head (docs/DECISIONS.md #202). It starts open where there is room for it and
  // folded on a smaller laptop; the officer's own choice is kept.
  const wide = useMedia("(min-width: 1280px)") && page.path === "";
  const [dock, setDock] = useState<HTMLElement | null>(null);
  const [folded, setFolded] = useState(() => {
    const kept = read(DOCK_KEY);
    return kept ? kept === "folded" : !(typeof matchMedia === "function" && matchMedia("(min-width: 1536px)").matches);
  });
  const fold = (value: boolean) => {
    setFolded(value);
    try {
      localStorage.setItem(DOCK_KEY, value ? "folded" : "open");
    } catch {
      /* private mode: the choice lasts until the page is closed */
    }
  };
  return (
    <div className="min-h-screen bg-canvas text-ink">
    <FlagLine />
    <div className="lg:flex">
      <aside className="border-line bg-surface max-lg:border-b lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-60 lg:shrink-0 lg:flex-col lg:border-r">
        <div className="flex items-center justify-between gap-2 bg-chrome px-4 py-4 max-lg:mb-2 lg:mb-3">
          <Link to="/officer" aria-label="Dashboard"><Brand subtitle="Officer console" small /></Link>
          <span data-theme="dark" className="lg:hidden"><ThemeSwitch label="Switch between light and dark" /></span>
        </div>
        <nav aria-label="Officer console" className="flex gap-1 overflow-x-auto px-2 pb-2 lg:flex-1 lg:flex-col lg:gap-0 lg:overflow-visible lg:px-3">
          {GROUPS.map(([name, pages]) => (
            <div key={name} className="flex gap-1 lg:mb-4 lg:flex-col">
              {FOLDED.has(name) ? (
                <button
                  type="button"
                  data-testid={`fold-${name.toLowerCase()}`}
                  aria-expanded={shown(name)}
                  className="hidden items-center justify-between rounded-lg px-3 pb-1 pt-1 text-xs font-bold uppercase tracking-widest text-accent-text hover:bg-raised lg:flex"
                  onClick={() => setUnfolded(unfolded.includes(name) ? unfolded.filter((n) => n !== name) : [...unfolded, name])}
                >
                  {name}
                  {shown(name) ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronRight className="size-3.5" aria-hidden />}
                </button>
              ) : (
                <p className="hidden px-3 pb-1 text-xs font-bold uppercase tracking-widest text-accent-text lg:block">{name}</p>
              )}
              {/* Folding is for the tall side menu only. On a small screen the menu is one scrolling line and shows every page. */}
              {pages.map((p) => (
                <NavLink key={p.path} to={p.path ? `/officer/${p.path}` : "/officer"} end={p.path === ""} className={(state) => `${link(state)} ${shown(name) ? "" : "lg:hidden"}`}>
                  <p.icon className="size-4 shrink-0" aria-hidden />
                  {p.name}
                  {p.path === "" && waiting > 0 && <span data-testid="waiting-count" title="Waiting for an officer" className="ml-auto rounded-full bg-accent px-2 text-xs font-bold text-on-accent">{waiting}</span>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="hidden items-center justify-between border-t border-line px-4 py-3 text-sm lg:flex">
          <span className="flex gap-3"><Link className="text-muted underline underline-offset-2 hover:text-ink" to="/citizen">Citizen app</Link><Link className="text-muted underline underline-offset-2 hover:text-ink" to="/public">Open figures</Link></span>
          <ThemeSwitch label="Switch between light and dark" />
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <HealthBanner />
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-surface px-4 py-3 md:px-6">
          <div>
            <p className="text-xs text-faint">{group} <span aria-hidden>/</span> <span className="text-muted">{page.name}</span></p>
            <h1 className="flex items-center gap-2 text-xl font-semibold tracking-tight">{page.name}<InfoTip label={`About ${page.name}`}>{page.blurb}</InfoTip></h1>
          </div>
          <div className="flex items-center gap-3"><Services /><Assistant dock={wide ? dock : null} folded={folded} onFold={fold} /><NotificationBell /></div>
        </header>
        <main className="mx-auto w-full max-w-[1600px] px-4 py-4 md:px-6 md:py-5">
          <Suspense fallback={<Skeleton rows={6} />}>
          <Routes>
            {PAGES.map((p) => (p.path === "" ? <Route key="index" index element={p.element} /> : <Route key={p.path} path={p.path} element={p.element} />))}
          </Routes>
          </Suspense>
        </main>
      </div>
      {wide && <aside ref={setDock} aria-label="Assistant" data-testid="assistant-dock" className="sticky top-0 h-screen shrink-0 empty:hidden" />}
    </div>
    </div>
  );
}

const DOCK_KEY = "nivaran.assistant_dock";
const read = (key: string): string | null => {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
};

/** Whether the window matches a media query, kept up to date. False where there is no window. */
function useMedia(query: string): boolean {
  const [matches, setMatches] = useState(() => typeof matchMedia === "function" && matchMedia(query).matches);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const list = matchMedia(query);
    const change = () => setMatches(list.matches);
    change();
    list.addEventListener("change", change);
    return () => list.removeEventListener("change", change);
  }, [query]);
  return matches;
}

/** How many tickets wait for an officer, for the mark in the menu. Read on arrival, on a change of page and once a
 * minute; the start page itself keeps its own, fresher count. Zero while signed out or when it cannot be read. */
function useWaiting(pathname: string): number {
  const [count, setCount] = useState(0);
  useEffect(() => {
    const read = () => {
      const auth = token.get();
      if (auth) review.overview(auth).then((o) => setCount(o.tiles.waiting_for_officer), () => {});
    };
    read();
    const timer = window.setInterval(read, 60_000);
    return () => window.clearInterval(timer);
  }, [pathname]);
  return count;
}

const SERVICES: [keyof Health, string][] = [["db", "Database"], ["llm", "AI"], ["stt", "Voice"], ["langfuse", "Tracing"]];

/** What the system can do right now, in one line. The line names a service only when it is not working; a service
 * that is switched off is a valid way to run and is told in the hint. */
function Services() {
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => {
    api.health().then(setHealth, () => {});
  }, []);
  if (!health) return null;
  const down = SERVICES.filter(([key]) => health[key] !== "ok" && health[key] !== "disabled").map(([, name]) => name);
  const detail = SERVICES.map(([key, name]) => `${name}: ${health[key] === "disabled" ? "switched off" : health[key]}`).join(" · ");
  return (
    <p data-testid="services" title={detail} className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${down.length ? "border-danger bg-danger-soft text-danger-text" : "border-line bg-surface text-muted"}`}>
      <span className={`size-2 rounded-full ${down.length ? "bg-danger" : "bg-ok-text"}`} aria-hidden />
      {down.length ? `Not working: ${down.join(", ")}` : "All systems working"}
      <span className="sr-only">. {detail}</span>
    </p>
  );
}

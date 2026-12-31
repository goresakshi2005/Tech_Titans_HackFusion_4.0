import { ArrowUpDown, Search, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../shared/api";
import { label } from "../ui/status";
import type { QueueFilter } from "./api";

const STATUSES = ["SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "RESOLVED_PENDING_CONFIRMATION", "REOPENED", "CLOSED", "REJECTED"];
const BOX = "rounded-xl border border-line bg-surface";
/** The filters that sit behind the "Filters" button. The lane is chosen with the tiles above the list. */
const HIDDEN: (keyof QueueFilter)[] = ["status", "priority", "sentiment", "department_id"];

type Props = { filter: QueueFilter; onChange: (f: QueueFilter) => void; search: string; onSearch: (text: string) => void };

/** One line: search, a button for the less-used filters, and the order. */
export default function QueueFilters({ filter, onChange, search, onSearch }: Props) {
  const [departments, setDepartments] = useState<[string, string][]>([]);
  const active = HIDDEN.filter((key) => filter[key]).length;
  const [open, setOpen] = useState(active > 0);
  useEffect(() => {
    api.departments().then((rows) => setDepartments(rows.map((d) => [String(d.department_id), String(d.department_name)])), () => {});
  }, []);
  const select = (name: string, key: keyof QueueFilter, options: [string, string][]) => (
    <label className="block">
      <span className="block text-xs font-medium text-muted">{name}</span>
      <select className="mt-1 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5" value={filter[key]} onChange={(e) => onChange({ ...filter, [key]: e.target.value })}>
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </label>
  );
  return (
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <label className={`${BOX} flex min-w-56 flex-1 items-center gap-2.5 px-3.5 py-2.5 focus-within:border-brand`}>
          <Search className="size-4 shrink-0 text-faint" aria-hidden />
          <span className="sr-only">Search the list</span>
          <input
            type="search"
            data-testid="queue-search"
            className="w-full bg-transparent text-ink outline-none placeholder:text-faint"
            placeholder="Search by complaint number, place or problem"
            value={search}
            onChange={(e) => onSearch(e.target.value)}
          />
        </label>
        <button type="button" data-testid="queue-filters" aria-expanded={open} className={`${BOX} inline-flex items-center gap-2 px-3.5 py-2.5 font-medium hover:bg-raised`} onClick={() => setOpen(!open)}>
          <SlidersHorizontal className="size-4 text-muted" aria-hidden />
          Filters
          {active > 0 && <span className="rounded-full bg-brand px-1.5 text-xs font-bold text-on-brand">{active}</span>}
        </button>
        <label className={`${BOX} inline-flex items-center gap-2 px-3.5 py-2 font-medium`}>
          <ArrowUpDown className="size-4 text-muted" aria-hidden />
          <span className="sr-only">Order</span>
          <select data-testid="queue-sort" className="bg-transparent py-0.5 outline-none" value={filter.sort} onChange={(e) => onChange({ ...filter, sort: e.target.value })}>
            <option value="priority">Most urgent first</option>
            <option value="oldest">Oldest first</option>
            <option value="newest">Newest first</option>
            <option value="distress">Most distressed first</option>
          </select>
        </label>
      </div>
      {open && (
        <div className={`${BOX} flex flex-wrap items-end gap-x-4 gap-y-3 px-4 py-3`} data-testid="queue-filter-panel">
          {select("Status", "status", [["", "All open"], ...STATUSES.map((s): [string, string] => [s, label(s)])])}
          {select("Priority", "priority", [["", "All"], ...["CRITICAL", "HIGH", "MEDIUM", "LOW"].map((p): [string, string] => [p, p.toLowerCase()])])}
          {select("Mood", "sentiment", [["", "All"], ["distressed", "Distressed"], ["angry", "Angry"], ["frustrated", "Frustrated"], ["calm", "Calm"]])}
          {select("Department", "department_id", [["", "All"], ...departments])}
          {active > 0 && (
            <button type="button" className="inline-flex items-center gap-1 py-1.5 text-muted underline underline-offset-2 hover:text-ink" onClick={() => onChange({ ...filter, status: "", priority: "", sentiment: "", department_id: "" })}>
              <X className="size-3.5" aria-hidden />Clear filters
            </button>
          )}
        </div>
      )}
    </div>
  );
}

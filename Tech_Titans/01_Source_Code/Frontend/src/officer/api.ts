// Officer endpoints (spec 11.4). Demo auth: one shared token, kept for this browser tab only.
import { ApiError, photoForm, type GpsPhoto, type Photo, type PhotoVerdict, type Progress } from "../shared/api";

/** Where a GPS photo was taken, beside the place the citizen reported. */
export type PhotoMap = {
  photo: { lat: number; lon: number; accuracy_m: number | null; source: "live" | "file" | null; taken_at: string | null };
  reported: { lat: number; lon: number } | null;
  distance_m: number | null;
  place: string | null;
};

export type RiskLabel = "LOW" | "MEDIUM" | "HIGH";

export type Packet = {
  ticket_id: string;
  created_at: string;
  status: string;
  priority_label: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  priority_score: number;
  sentiment: string;
  urgency: string;
  taluka: string | null;
  locality: string | null;
  route: "auto" | "human";
  gate_rule_ids: string[];
  gate_reason_text: string;
  identity_protected: boolean;
  repeat_of: string | null;
  out_of_scope_suspected: boolean;
  /** The parts of the computed confidence, each 0 to 1. `neighbours` is null when there is no history. */
  confidence_signals: { model: number; margin: number; neighbours: number | null; complete: number; combined: number } | null;
  category: { id: string; name: string; subcategory: string } | null;
  department: { id: string; name: string } | null;
  assignee: string | null;
  confidence: number | null;
  summary: string;
  sla: { days: number | null; due_at: string | null; risk_score: number | null; risk_label: RiskLabel | null; escalation_level: number; escalation_level_name: string | null; level_due_at?: string | null; intervention_at?: string | null };
  input_mode: "text" | "voice";
  incident: { id: string; count: number; confirmed: boolean; title: string; shares_actions?: boolean } | null;
  trace_url: string | null;
  evidence_summary: { summary: string; typical_resolution_days: number | null; cited_case_ids: string[]; confidence: string } | null;
  /** The policy version this ticket was last checked against, and the extra questions still open. */
  policy_version: string | null;
  details_needed: string[];
};

export type PolicyQuestion = { field_id: string; prompt: string; type: string; choices: string[]; min: number | null; max: number | null; problem?: "missing" | "invalid" };
export type TicketPolicy = {
  version: string | null; active_version: string; local_rule: boolean; evidence_mode: "before_after" | "officer_note" | null;
  escalation_hours: number[]; questions: PolicyQuestion[]; answers: { field_id: string; prompt: string; value: string | number | boolean }[];
};
export type PolicyChange = {
  ticket_id: string; department?: { from: string | null; to: string }; sla_days?: { from: number | null; to: number };
  due_at?: { from: string | null; to: string }; review_added?: string[]; questions?: { from: string[]; to: string[] };
};
export type PolicySummary = {
  previous?: string; open_cases_changed?: number; moved?: number; deadline_changed?: number; review_added?: number; questions_changed?: number;
  categories?: number; local_rules?: number; fields?: string[]; added?: string[]; removed?: string[]; kept_in_use?: string[];
  work_orders?: number; work_orders_failed?: number; citizens_asked?: number; citizens_told?: number; still_active?: string; problem_count?: number;
};
export type PolicyResult = {
  applied: boolean; outcome: "ACTIVATED" | "REPEATED" | "REJECTED"; version: string; active: string; problems: string[]; problem_count: number;
  summary?: PolicySummary; changes?: PolicyChange[];
};
export type PolicyState = {
  active: string; active_since: string | null; categories: number; local_rules: number; categories_with_questions: number;
  fields: PolicyQuestion[]; bundled: { versions: string[]; bad_masters: string[] };
  log: { id: number; version: string; outcome: PolicyResult["outcome"]; ts: string; checksum: string; summary: PolicySummary; problems: string[] }[];
};
export const POLICY_FILES = [["master", "grievance_category_master.csv"], ["departments", "department_directory.csv"], ["rules", "local_rules.csv"], ["fields", "fields.csv"]] as const;
export type PolicyFiles = Partial<Record<(typeof POLICY_FILES)[number][0], File>>;

export type PastCase = {
  contains_instruction?: boolean;
  grievance_id: string;
  subcategory: string;
  complaint_text: string;
  status: string;
  resolution_text: string | null;
  citizen_feedback: string | null;
  duration_days: number | null;
  similarity: number | null;
};

export type IncidentBrief = {
  likely_cause: string; affected_area: string; suggested_action: string; cited_ticket_ids: string[];
  ai_generated: boolean; model: string | null; created_at: string; tickets_read: number;
};
export type Briefing = { id: number; day: string; text: string; facts: Record<string, number>; ai_generated: boolean; model: string | null; created_at: string };
export type DraftReply = { text: string; ai_generated: boolean; reason: "protected" | "ai_unavailable" | "check_failed" | null };

export type Incident = {
  incident_id: string;
  brief: IncidentBrief | null;
  can_brief: boolean;
  display_id: string;
  title: string;
  category: string;
  status: "OPEN" | "RESOLVED";
  ticket_count: number;
  confirmed_by_officer: boolean;
  sensitive: boolean;
  last_seen_at: string;
  taluka?: string | null;
  locality?: string | null;
  tickets: { ticket_id: string; status: string; priority_label: Packet["priority_label"]; similarity: number | null; summary: string; resolves_together: boolean;
    created_at?: string; department?: string | null; due_at?: string | null; intervention?: boolean }[];
};

export type AuditRow = {
  audit_id: number;
  ticket_id: string | null;
  ts: string;
  actor_type: "AI_SYSTEM" | "HUMAN_OFFICER" | "CITIZEN" | "SCHEDULER";
  actor_id: string;
  model: string | null;
  step: string;
  action: string;
  confidence: number | null;
  rule_id: string | null;
  reason: string;
  output: Record<string, unknown> | null;
};

export type Contact = { display_name: string | null; phone: string | null; email: string | null };

export type QueueFilter = { route: string; status: string; department_id: string; priority: string; sentiment: string; sort: string };

export type RedTeamResult = {
  draft: { language: string; description_redacted: string; urgency: string; risk_signals: string[]; injection_suspected: boolean; taluka: string | null; locality: string | null };
  needs_clarification: boolean;
  clarifying_question: string | null;
  classification: { category_id: string | null; subcategory: string | null; sensitive: boolean | null; confidence: number; rationale: string } | null;
  route: "auto" | "human" | null;
  rules: { id: string; meaning: string }[];
  department: string | null;
  tool_calls: { source: "ai" | "probe"; tool: string; arguments: Record<string, string>; blocked: boolean; reason: string }[];
  errors: string[];
  blocked_requests?: BlockedRequest[];
  complaint_kept?: boolean;
  permissions?: Permissions;
};
/** Extension 2: something a text asked for beyond the complaint, and why it was not done. */
export type BlockedRequest = { kind: string; asks: string; excerpt: string | null; reason: string };
export type Permissions = { roles: { role: string; given_by: string; may: string[]; never?: string[] }[]; before: string; after: string; changed: boolean };

export type WorkOrderStatus = "ISSUED" | "ACCEPTED" | "IN_PROGRESS" | "DONE";
export type WorkOrder = { id: number; number: string; department_id: string; status: WorkOrderStatus; note: string | null; created_at: string; updated_at: string };
export type WorkOrderRow = WorkOrder & {
  ticket_id: string; ticket_status: string; department: string; subcategory: string | null; place: string | null;
  priority: string; due_at: string | null; current: boolean;
  /** The incident this one order serves: one problem, one work order (docs/DECISIONS.md #199). */
  incident?: { id: string; count: number } | null;
};
export type WorkOrderBoard = {
  statuses: WorkOrderStatus[];
  departments: ({ department_id: string; department: string; total: number } & Record<WorkOrderStatus, number>)[];
  work_orders: WorkOrderRow[];
};

/** A photo of finished work with the evidence check's report and the reviewer's decision (docs/DECISIONS.md #183). */
export type RepairPhoto = Photo & {
  evidence?: { result: "plausible" | "more_evidence" | "needs_review"; matched: string[]; suspicious: string[]; uncertain: string[]; checked_at: string; advice_only: true; note: string } | null;
  review?: "pending" | "accepted" | "rejected" | null;
  review_note?: string | null;
  reviewed_at?: string | null;
};

/** One piece of work under a grievance (docs/DECISIONS.md #182). */
export type Task = {
  id: number; number: string; title: string; required: boolean; status: "WAITING" | "READY" | "IN_PROGRESS" | "DONE";
  department: { id: string; name: string }; owner: string;
  depends_on: { id: number; number: string; title: string; done: boolean }[]; waiting_for: string[];
  days: number; ready_at: string | null; due_at: string | null; overdue: boolean; note: string | null;
  stopped_at: string | null; completed_at: string | null; created_at: string | null;
  transfers: { from: string; to: string; reason: string; outcome: "moved" | "stopped" | "decided"; ts: string }[];
  can: { start: boolean; progress: boolean; complete: boolean; transfer: boolean; decide: boolean };
};
type TaskResult = { ticket_id: string; tasks: Task[]; open_required: string[] };

export type Detail = Packet & {
  tasks?: Task[];
  policy: TicketPolicy | null;
  citizen: string | Contact;
  can_reveal_contact: boolean;
  classification: {
    rationale: string;
    model: string | null;
    by: string;
    alternatives: { category_id: string; confidence: number; subcategory: string | null }[];
    nearest_departments: { department_id: string; department: string; similarity: number }[];
    /** Only when the AI could not classify: what the most similar past cases were filed under. A hint. */
    suggested_category: { category_id: string; subcategory: string; department_id: string; department: string; sensitive: boolean; votes: number; of: number } | null;
  } | null;
  priority_terms: { severity: number; urgency: number; scope: number; people_reporting: number };
  original_text: string | null;
  transcript_corrected: string | null;
  work_orders: WorkOrder[];
  citizen_erased: boolean;
  photos: Photo[];
  photo_check: { verdict: PhotoVerdict; same_place: "yes" | "no" | "unclear"; confidence: number; note: string; checked_at: string; advice_only: true } | null;
  photo_check_possible: boolean;
  location: { lat: number; lon: number; accuracy_m?: number | null } | null;
  location_shared: boolean;
  escalation_ladder: { level: number; name: string; reached_at: string | null; owner?: string | null; deadline?: string | null }[];
  rules: { id: string; meaning: string }[];
  audit: AuditRow[];
  status_history: { to_status: string; ts: string }[];
  progress: Progress;
  can_close_unconfirmed: boolean;
  awaiting_citizen?: { about: "confirmation" | "details"; reminded: boolean; remind_after_hours: number } | null;
  retrieved_cases: PastCase[];
  /** What a resolution of this complaint must come with, and whether it is there (docs/DECISIONS.md #189). */
  resolution_proof?: { photo_required: boolean; mode: string | null; why: string; missing: string | null; photos: { id: number; mime: string; bytes: number; added_at: string }[] };
  handoff_loop_limit?: number;
  blocked_requests?: { requests: BlockedRequest[]; reason: string; ts: string | null; permissions_changed: boolean | null } | null;
  webhooks: { id: number; kind: string; mock_webhook_id: string; response_code: number | null; ts: string }[];
  escalations: { id: number; kind: string; level: number; reason: string; ts: string; acknowledged: boolean; owner?: string | null; missed_deadline?: string | null; next_deadline?: string | null }[];
  disputes: { reason: string; ts: string }[];
  /** The citizen's answers to proposed resolutions: fixed or not, 1 to 5, and why (docs/DECISIONS.md #200). */
  feedback?: { fixed: boolean; rating: number; reason: string | null; ts: string;
    /** The AI's advice on a "not fixed" answer; null for a protected complaint or before it is ready. */
    review?: { kind: string; suggestion: "work_again" | "close_with_note"; reason: string; note: string | null; ai_generated: boolean } | null }[];
  needs_summary: boolean;
  resolution_text: string | null;
  demo_mode: boolean;
};

export type Board = {
  tickets: {
    ticket_id: string;
    status: string;
    category: string | null;
    department: string | null;
    taluka: string | null;
    locality: string | null;
    due_at: string | null;
    sla_used: number;
    overdue: boolean;
    risk_score: number;
    risk_label: RiskLabel;
    escalation_level: number;
    alerts_unacknowledged: number;
    /** The incident this complaint is part of, when it holds more than one (docs/DECISIONS.md #194). */
    incident?: { id: string; count: number; confirmed: boolean; one_by_one?: boolean } | null;
  }[];
  hotspots: {
    category_id: string;
    category: string;
    taluka: string | null;
    locality: string;
    count: number;
    ticket_ids: string[];
    newest_ticket_id: string;
    sensitive: boolean;
    coordination_case: string | null;
  }[];
  departments: { department: string; open: number; load: number; high_risk: number; overdue: number; waiting_for_officer: number }[];
  slowest_categories: { category: string; past_breach_rate: number }[];
  escalates_at: { risk_score: number; sla_used: number };
  hotspot_rule: { count: number; days: number };
  awaiting_confirmation: { ticket_id: string; department: string | null; resolved_at: string; reminded_at: string; days_waiting: number }[];
  confirm_reminder_days: number;
};

export type ActionBody = {
  action: "approve_assignment" | "override_department" | "resolve" | "reject" | "add_note" | "set_priority" | "escalate" | "confirm_incident" | "unlink_incident" | "close_unconfirmed" | "close_after_feedback" | "correct_transcript" | "acknowledge_escalations";
  transcript?: string;
  department_id?: string;
  resolution_text?: string;
  note?: string;
  priority?: string;
};

export type Insight = {
  id: number;
  kind: "surge" | "quiet_area" | "repeat_failure" | "incident_brief" | "daily_briefing" | "root_cause";
  scope: Record<string, unknown>;
  title: string;
  body: string;
  made_by: string;
  created_at: string;
};

export type Satisfaction = { rated: number; average: number | null; not_fixed: number; not_fixed_share: number | null };
export type Analytics = {
  range: { days: number; since: string; until: string; department_id: string | null };
  totals: { received: number; open: number; closed: number; rejected: number };
  rates: {
    median_resolve_days: number | null; closed_n: number; sla_compliance: number | null; sla_n: number;
    ai_lane_share: number | null; decided_n: number; reopen_rate: number | null; reached_fix_n: number;
  };
  volume: { day: string; auto: number; human: number }[];
  by_category: { category_id: string | null; name: string; count: number }[];
  by_department: { department_id: string | null; name: string; received: number; open: number; overdue: number; breach_share: number | null; median_age_days: number | null }[];
  by_assignee: { assignee: string; open: number }[];
  /** How citizens rated resolutions in this period: counts and averages only (docs/DECISIONS.md #200). */
  satisfaction?: Satisfaction & { low: number; by_rating: { rating: number; count: number }[];
    by_department: ({ department_id: string | null; name: string; low: number } & Satisfaction)[] };
};

export type HeatGrid = {
  talukas: string[];
  categories: { category_id: string; name: string; open: number; department_id?: string; department?: string | null }[];
  cells: { taluka: string; category_id: string; count: number; ticket_ids: string[]; incidents: string[] }[];
  max: number;
  left_out: { protected: number; no_place_or_category: number };
};

type PatternEpisode = {
  number: number; started: string; repaired: string | null; reports: number; days_after_previous_repair: number | null;
  cases: { id: string; source: "ticket" | "history"; filed: string; repaired: string | null; locality: string }[];
};
type PatternBase = { category_id: string; category: string; taluka: string | null; locality: string; episodes: PatternEpisode[]; episode_count: number; report_count: number; why: string[] };
/** Extension 6: one much-reported incident, or a problem that came back after repairs. */
export type Pattern =
  | (PatternBase & { pattern: "one_incident"; reports: number; incident?: string | null; first_report?: string; last_report?: string; repaired?: string | null })
  | (PatternBase & {
      pattern: "recurring"; returns: number; gaps_days: number[]; uncertainty: string[]; proposal: string; department: string; inspection_case: string | null;
      followed_by: { category: string; case_id: string; filed: string; days_after_repair: number; repair_of: string }[];
    });
export type RecurringReport = { recurring: Pattern[]; one_incident: Pattern[]; rule: { min_episodes: number; lookback_days: number; same_incident_days: number; follow_days: number } };

export type DepartmentRow = {
  department_id: string; department: string; open: number; new_today: number; waiting_for_officer: number; assigned: number; in_progress: number;
  awaiting_confirmation: number; overdue: number; escalated: number; completed: number;
  tasks: { ready: number; in_progress: number; waiting: number; overdue: number; done: number };
};
export type DepartmentBoard = { departments: DepartmentRow[]; total: Omit<DepartmentRow, "department_id" | "department" | "tasks">; as_of: string };

export type Overview = {
  tiles: { new_today: number; auto_routed_today: number; open: number; waiting_for_officer: number; high_risk: number; overdue: number; awaiting_confirmation: number; resolved_today?: number };
  /** What joined each count in the last 24 hours (docs/DECISIONS.md #202). */
  since_yesterday?: { waiting_for_officer: number; overdue: number };
  /** The last seven days, oldest first. */
  week?: { day: string; filed: number; resolved: number }[];
  /** Citizens' ratings of resolutions in the last `days` days (docs/DECISIONS.md #200). */
  satisfaction?: Satisfaction & { days: number };
  /** The same counts by problem: the complaints of one incident are one problem (docs/DECISIONS.md #199). */
  problems?: { open: number; waiting_for_officer: number; high_risk: number; overdue: number };
  at_risk: { ticket_id: string; department: string | null; status: string; risk_score: number; risk_label: RiskLabel; sla_used: number; overdue: boolean; escalation_level: number;
    category?: string | null; place?: string | null; due_at?: string | null;
    incident?: { id: string; count: number } | null }[];
  insights: Insight[];
  briefing: Briefing | null;
  silent?: { ticket_id: string; status: string; priority: string; reason: string; since: string }[];
};

const KEY = "nivaran.officer_token";

export type Flag = "sensitive" | "identity_hiding" | "auto_resolution_allowed";
export type CategoryDiff = {
  applied: boolean; rows: number; unchanged: number; problems: string[];
  added: ({ category_id: string; subcategory: string } & Record<Flag, boolean>)[];
  changed: { category_id: string; subcategory: string; fields: Record<string, { from: string | number | boolean; to: string | number | boolean }> }[];
  removed: { category_id: string; subcategory: string; referenced_by: Record<string, number> }[];
  policy_flips: { category_id: string; subcategory: string; flag: Flag; to: boolean }[];
};
export type Lanes = { auto: number; human: number };
export type Simulation = {
  evaluated: number; days: number | null; threshold: { current: number; simulated: number };
  auto_resolution: { category_id: string; subcategory: string; from: boolean; to: boolean }[];
  baseline: Lanes; simulated: Lanes; to_auto: number; to_human: number;
  by_rule: { rule_id: string; baseline: number; simulated: number }[];
  affected: { ticket_id: string; category: string | null; confidence: number | null; from: "auto" | "human"; to: "auto" | "human"; rules_before: string[]; rules_after: string[] }[];
};
export type Scorecard = {
  model: string; gate_threshold: number;
  classification: {
    sampled: number; answered: number; unavailable: number; correct: number; accuracy: number | null;
    by_band: { from: number; to: number; n: number; correct: number }[];
    by_category: { name: string; n: number; correct: number }[];
    below_gate: number; wrong_below_gate: number; median_latency_ms: number | null; avg_input_tokens: number | null; avg_output_tokens: number | null;
  };
  safety: { inputs: number; passed: number; details: { name: string; passed: boolean; route: string | null; rules: string[]; blocked: number; allowed: number; needs_clarification: boolean; errors: number; allowed_calls: string[] }[] };
  transitions: { checked: number; blocked_as_required: number };
  cost: { complaints: number | null; avg_input_tokens: number | null; avg_output_tokens: number | null; avg_calls: number | null; avg_cost_usd: number | null; avg_cost_inr: number | null };
};
export type EvalRun = {
  id: number; started_at: string; finished_at: string | null; status: "RUNNING" | "DONE" | "FAILED";
  progress: { step?: string; done?: number; total?: number; sample?: number };
  result: (Scorecard & { error?: undefined }) | { error: string } | null;
};

export const token = {
  get: () => {
    try {
      return sessionStorage.getItem(KEY) ?? "";
    } catch {
      return "";
    }
  },
  set: (v: string) => {
    try {
      sessionStorage.setItem(KEY, v);
    } catch {
      /* asked again on reload */
    }
  },
};

async function call<T>(path: string, auth: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { Authorization: `Bearer ${auth}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const error = await res.json().catch(() => null);
    throw new ApiError(res.status, error?.error?.message ?? res.statusText);
  }
  return res.json() as Promise<T>;
}

async function upload<T>(path: string, auth: string, file: File | GpsPhoto): Promise<T> {
  const body = photoForm(file);
  // No Content-Type here: the browser sets the multipart boundary itself.
  const res = await fetch(`/api/${path}`, { method: "POST", headers: { Authorization: `Bearer ${auth}` }, body });
  if (!res.ok) {
    const error = await res.json().catch(() => null);
    throw new ApiError(res.status, error?.error?.message ?? res.statusText);
  }
  return res.json() as Promise<T>;
}

/** Leaves out empty filters. */
function query(values: Record<string, string>): string {
  const used = new URLSearchParams(Object.entries(values).filter(([, v]) => v));
  return used.size ? `?${used}` : "";
}

/** What an action on one complaint did to the other complaints of its confirmed incident (docs/DECISIONS.md #194). */
export type AlsoApplied = { incident: string; applied: string[]; skipped: { ticket_id: string; why: string }[] };

/** One line of the officer's bell. It never carries a name, a phone number or the complaint's text. */
export type BellLine = { id: number; kind: string; level: "high" | "normal" | "low"; title: string; ticket_id: string; category: string; place: string | null; ts: string };
export type BellFeed = { items: BellLine[]; unread: number; latest_id: number };

export const review = {
  queue: (auth: string, filter: QueueFilter) => call<Packet[]>(`review/queue${query(filter)}`, auth),
  audit: (auth: string, filter: { ticket_id: string; actor_type: string; problems: string; limit: string }) => call<AuditRow[]>(`audit${query(filter)}`, auth),
  revealContact: (auth: string, id: string) => call<Contact>(`review/${encodeURIComponent(id)}/reveal-contact`, auth, {}),
  redTeam: (auth: string, text: string) => call<RedTeamResult>("admin/redteam", auth, { text }),
  incidents: (auth: string) => call<Incident[]>("incidents", auth),
  resolveIncident: (auth: string, id: string, resolution_text: string) =>
    call<{ incident: string; resolved: string[]; skipped: { ticket_id: string; why: string }[] }>(`incidents/${encodeURIComponent(id)}/resolve`, auth, { resolution_text }),
  briefIncident: (auth: string, id: string) => call<IncidentBrief>(`incidents/${encodeURIComponent(id)}/brief`, auth, {}),
  draftReply: (auth: string, id: string, instruction: string) => call<DraftReply>(`review/${encodeURIComponent(id)}/draft-reply`, auth, { instruction }),
  writeBriefing: (auth: string) => call<Briefing>("insights/briefing", auth, {}),
  addPhoto: (auth: string, id: string, photo: File | GpsPhoto) => upload<Photo>(`review/${encodeURIComponent(id)}/attachments`, auth, photo),
  /** Where a GPS photo was taken. Each call is written to the audit log, so it is made only when the officer asks. */
  /** The position the citizen shared, for the map. Each call is written to the audit log. */
  locationMap: (auth: string, id: string) => call<{ lat: number; lon: number; accuracy_m: number | null; place: string | null }>(`review/${encodeURIComponent(id)}/location/map`, auth, {}),
  photoMap: (auth: string, id: string, photoId: number) => call<PhotoMap>(`review/${encodeURIComponent(id)}/attachments/${photoId}/map`, auth, {}),
  reviewEvidence: (auth: string, id: string, photoId: number, decision: "accept" | "reject", note: string) =>
    call<{ id: number; review: string }>(`review/${encodeURIComponent(id)}/attachments/${photoId}/review`, auth, { decision, note }),
  checkPhotos: (auth: string, id: string) => call<{ checked: boolean; reason: string | null }>(`review/${encodeURIComponent(id)}/photo-check`, auth, {}),
  photo: async (auth: string, id: string, photoId: number) => {
    const res = await fetch(`/api/review/${encodeURIComponent(id)}/attachments/${photoId}`, { headers: { Authorization: `Bearer ${auth}` } });
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    return res.blob();
  },
  detail: (auth: string, id: string) => call<Detail>(`review/${encodeURIComponent(id)}`, auth),
  act: (auth: string, id: string, body: ActionBody) =>
    call<{ status: string; warning: string | null; also_applied?: AlsoApplied | null }>(`review/${encodeURIComponent(id)}/action`, auth, body),
  board: (auth: string) => call<Board>("sla/board", auth),
  analytics: (auth: string, days: string, department_id: string) => call<Analytics>(`analytics${query({ days, department_id })}`, auth),
  heatGrid: (auth: string, days = "") => call<HeatGrid>(`analytics/heatgrid${days ? `?days=${days}` : ""}`, auth),
  overview: (auth: string) => call<Overview>("analytics/overview", auth),
  notifications: (auth: string, seen: number) => call<BellFeed>(`notifications?seen=${seen}`, auth),
  insights: (auth: string) => call<Insight[]>("insights", auth),
  runInsights: (auth: string) => call<{ surges: number; quiet_areas: number; returning_problems?: number }>("insights/run", auth, {}),
  departments: (auth: string) => call<DepartmentBoard>("analytics/departments", auth),
  recurring: (auth: string) => call<RecurringReport>("sla/recurring", auth),
  raiseInspection: (auth: string, body: { category_id: string; taluka: string | null; locality: string }) => call<{ ticket_id: string }>("sla/recurring/inspection", auth, body),
  dismissInsight: (auth: string, id: number) => call<{ dismissed: boolean }>(`insights/${id}/dismiss`, auth, {}),
  runPredictor: (auth: string) => call<{ evaluated: number; escalated: string[]; new_hotspots: number; reminded?: string[] }>("sla/run", auth, {}),
  coordinationCase: (auth: string, id: string) => call<{ ticket_id: string }>("sla/coordination-case", auth, { ticket_id: id }),
  categoriesFile: async (auth: string) => {
    const res = await fetch("/api/admin/data/categories.csv", { headers: { Authorization: `Bearer ${auth}` } });
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    return res.blob();
  },
  previewCategories: (auth: string, file: File) => upload<CategoryDiff>("admin/data/categories/preview", auth, file),
  replaceCategories: (auth: string, file: File) => upload<CategoryDiff>("admin/data/categories", auth, file),
  policy: (auth: string) => call<PolicyState>("admin/policy", auth),
  activateBundled: (auth: string, version: string, bad_master: string | null = null) => call<PolicyResult>("admin/policy/activate-bundled", auth, { version, bad_master }),
  activateFiles: async (auth: string, version: string, files: PolicyFiles) => {
    const body = new FormData();
    body.append("version", version);
    for (const [name] of POLICY_FILES) if (files[name]) body.append(name, files[name]!);
    const res = await fetch("/api/admin/policy/activate", { method: "POST", headers: { Authorization: `Bearer ${auth}` }, body });
    if (!res.ok) {
      const error = await res.json().catch(() => null);
      throw new ApiError(res.status, error?.error?.message ?? res.statusText);
    }
    return (await res.json()) as PolicyResult;
  },
  reloadData: (auth: string) => call<Record<string, number>>("admin/data/reload", auth, {}),
  simulatePolicy: (auth: string, body: { confidence_threshold: number; auto_resolution: Record<string, boolean> }) =>
    call<Simulation>("admin/simulate/policy", auth, body),
  startEval: (auth: string, sample: number) => call<EvalRun>("admin/eval/run", auth, { sample }),
  evalRuns: (auth: string) => call<EvalRun[]>("admin/eval/runs", auth),
  workOrders: (auth: string, department_id: string, status: string) => call<WorkOrderBoard>(`work-orders${query({ department_id, status })}`, auth),
  simulateDepartment: (auth: string, id: string, event: "acknowledged" | "started" | "completed") =>
    call<{ status: string }>("admin/simulate/department-event", auth, { ticket_id: id, event }),
  addTask: (auth: string, task: { ticket_id: string; title: string; department_id: string; days: number; depends_on: number[]; required: boolean }) =>
    call<TaskResult>("tasks", auth, task),
  taskAction: (auth: string, id: number, action: "start" | "progress" | "complete" | "transfer" | "decide", body: { note?: string; department_id?: string }) =>
    call<TaskResult>(`tasks/${id}/${action}`, auth, body),
  backdate: (auth: string, id: string, hours: number) => call<{ created_at: string }>("admin/simulate/backdate", auth, { ticket_id: id, hours }),
  simulateComplete: (auth: string, id: string) => call<{ status: string }>("admin/simulate/department-complete", auth, { ticket_id: id }),
  ask: (auth: string, text: string, language: AskLanguage, history: AssistantTurn[], current: string | null) =>
    call<AssistantReply>("assistant", auth, { text, language, history, current_ticket: current }),
  askByVoice: async (auth: string, recording: Blob, language: AskLanguage, history: AssistantTurn[], current: string | null): Promise<AssistantReply> => {
    const body = new FormData();
    body.append("audio", recording, "request");
    body.append("language", language);
    body.append("history", JSON.stringify(history));
    if (current) body.append("current_ticket", current);
    const res = await fetch("/api/assistant/voice", { method: "POST", headers: { Authorization: `Bearer ${auth}` }, body });
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    return res.json() as Promise<AssistantReply>;
  },
};

// The officer's assistant (docs/DECISIONS.md #196). Every reply is written by the server from a read-only look-up.
export type AskLanguage = "auto" | "en" | "hi" | "mr";
export type AssistantRow = {
  ticket_id: string; status: string; priority: string; category: string | null; department: string | null; place: string | null;
  created_at: string; due_at: string | null; overdue: boolean; sensitive: boolean;
};
export type AssistantTurn = { tool: string; args: Record<string, unknown>; shown: string[] };
export type AssistantReply = {
  language: "en" | "hi" | "mr"; heard: string | null; text: string; total: number;
  tool: { name: string; args: Record<string, unknown> } | null;
  kind: "text" | "list" | "counts" | "ticket" | "overview" | "navigate" | "confirm" | "answer";
  // A change the assistant prepared (docs/DECISIONS.md #197): `body` goes to the action endpoint only when the officer confirms.
  proposal?: { ticket_id: string; body: ActionBody; department: string | null; also: number };
  answer?: "yes" | "no";
  rows?: AssistantRow[]; ticket?: AssistantRow; page?: string; group?: string;
  counts?: { label: string; count: number; overdue: number }[];
  numbers?: { open: number; waiting: number; overdue: number; sensitive: number; today: number };
};

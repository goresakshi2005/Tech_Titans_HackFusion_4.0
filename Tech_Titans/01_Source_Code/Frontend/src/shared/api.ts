// Thin API client. All calls go through the Vite proxy to the FastAPI backend (spec section 11).
import type { Language } from "./i18n";

export type Health = { status: string; db: string; llm: string; stt: string; langfuse: string; tts?: string };
export type Urgency = "low" | "medium" | "high";

export type IntakeDraft = {
  language: Language;
  description_original: string;
  category_guess: string;
  taluka: string | null;
  locality: string | null;
  urgency: Urgency;
  confirmation_summary: string;
};

/** The transcript is unsure: the citizen checks it and sends it as text. */
export type TranscriptCheck = { transcript: string; needs_transcript_check: true };

export type WhyCard = { text: string; ai_generated: boolean };

export type MessageReply = {
  transcript: string;
  needs_transcript_check: false;
  draft: IntakeDraft;
  needs_clarification: boolean;
  clarifying_question: string | null;
  similar_open_count: number;
  llm_unavailable: boolean;
};

/** A report the citizen started and did not submit; the server keeps it (docs/DECISIONS.md #181). */
export type Unfinished = {
  session_id: string;
  talukas: string[];
  saved_at: string;
  turns: { role: "citizen" | "assistant"; text: string }[];
  reply: MessageReply | null;
};

export type DraftEdits = Pick<IntakeDraft, "category_guess" | "taluka" | "locality" | "urgency" | "language">;

export type TicketStatus =
  | "SUBMITTED" | "UNDER_REVIEW" | "ASSIGNED" | "IN_PROGRESS"
  | "RESOLVED_PENDING_CONFIRMATION" | "CLOSED" | "REOPENED" | "REJECTED";

export type Complaint = {
  ticket_id: string;
  status: TicketStatus;
  created_at: string;
  description: string;
};

export type ComplaintDetail = Complaint & {
  department: string | null;
  sla_days: number | null;
  identity_protected: boolean;
  resolution_text: string | null;
  resolution_by: string | null;
  rejection_reason: string | null;
  /** The officer's note when they closed the complaint after the citizen's "not fixed" answer. */
  closing_note?: string | null;
  incident_summary: { ticket_count: number } | null;
  can_explain: boolean;
  out_of_scope_suspected?: boolean;
  photos?: Photo[];
  can_add_photo?: boolean;
  /** The AI's opinion on the before and after photos. Advice only. */
  photo_check?: { verdict: PhotoVerdict; advice_only: true } | null;
  photos_go_to_ai?: boolean;
  location_shared?: boolean;
  /** The citizen's own position, as they shared it. */
  location?: { lat: number; lon: number; accuracy_m: number | null } | null;
  /** Extra questions the active policy asks for this kind of complaint. Only the ones still open. */
  questions?: Question[];
  /** Offered after the citizen disputed a resolution: demo contact details of the office, never a real one. */
  office_contact?: { department: string | null; email: string | null; phone: string; quote: string; demo: boolean } | null;
  status_history: { status: TicketStatus; ts: string; actor_type: string }[];
  notifications: { channel: string; message: string; ts: string; delivered: boolean }[];
};

export type Question = { field_id: string; prompt: string; type: "text" | "integer" | "boolean" | "enum"; choices: string[]; min: number | null; max: number | null; problem: "missing" | "invalid" };
export type Answer = string | number | boolean;

export type PhotoVerdict = "looks_fixed" | "not_fixed" | "cannot_tell";
export type Photo = { id: number; kind: "citizen_before" | "officer_after" | "citizen_dispute"; mime: string; bytes: number; ts: string; dispute_number?: number | null;
  /** How the photo's position was obtained: read with a capture in the page, or written into the file by the camera. */
  position_source?: "live" | "file" | null };
/** The exact position the citizen chose to share (docs/DECISIONS.md #198). Shown to officers only. */
export type Location = { lat: number; lon: number; accuracy_m?: number };
/** A photo on its way to the server: taken in the page with its position, or a file that carries its own. */
export type GpsPhoto = { file: File; live: boolean; lat?: number; lon?: number; accuracy_m?: number };
export type PhotoCheck = { position_source: "file" | null; lat: number | null; lon: number | null; taken_at: string | null };

/** The upload as the server reads it. */
export function photoForm(photo: GpsPhoto | File): FormData {
  const body = new FormData();
  const p = photo instanceof File ? { file: photo, live: false } as GpsPhoto : photo;
  body.append("file", p.file);
  if (p.live && p.lat !== undefined && p.lon !== undefined) {
    body.append("live", "true");
    body.append("lat", String(p.lat));
    body.append("lon", String(p.lon));
    if (p.accuracy_m !== undefined) body.append("accuracy_m", String(p.accuracy_m));
  }
  return body;
}

/** What the server puts in place of the citizen's own words after an erasure. */
export const ERASED = "[Erased at the citizen's request]";

export type StepState = "done" | "running" | "waiting" | "skipped";
export type StepKey = "understand" | "policy" | "recall" | "duplicates" | "act";
/** One pipeline step. A ticket that is or might be sensitive carries `key` and `state` only. */
export type ProgressStep = {
  key: StepKey;
  state: StepState;
  ok?: boolean;
  rules?: string[];
  facts?: { category?: string | null; route?: "auto" | "human" | null; cases?: number; linked?: boolean; department?: string | null };
  reason?: string;
  action?: string;
  ts?: string;
  confidence?: number | null;
};
export type Progress = { ticket_id: string; entry: "new" | "dispute"; finished: boolean; restricted: boolean; steps: ProgressStep[] };

export type TraceLink = { ticket_id: string; trace_url: string; route: "auto" | "human"; primary_rule: string; created_at: string };

/** `email` has its name part hidden. `delivery` is "simulated" on a server that sends no real e-mail. */
export type EmailUpdates = { email: string | null; delivery: "real" | "simulated" };

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // The browser sets the multipart boundary itself for a recording.
  const type = init?.body instanceof FormData ? undefined : { "Content-Type": "application/json" };
  const res = await fetch(path, { ...init, headers: { ...type, ...init?.headers } });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = body?.error?.message ?? message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

function post<T>(path: string, body: unknown, citizenId?: string): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: JSON.stringify(body),
    headers: citizenId ? { "X-Citizen-Id": citizenId } : undefined,
  });
}

export const api = {
  health: () => request<Health>("/api/meta/health"),
  categories: () => request<Record<string, unknown>[]>("/api/categories"),
  departments: () => request<Record<string, unknown>[]>("/api/departments"),
  traces: () => request<TraceLink[]>("/api/traces"),
  createCitizen: (preferred_language: Language, phone?: string) => // The privacy notice is on every screen that leads here, so creating an identity records that it was shown.
    post<{ citizen_id: string; consent_version: string | null }>("/api/citizens", { preferred_language, phone, consent: true }),
  consentVersion: () => request<{ version: string; photo_check?: boolean }>("/api/consent"),
  giveConsent: (citizenId: string) => post<{ consent_version: string }>(`/api/citizens/${citizenId}/consent`, {}, citizenId),
  emailUpdates: (citizenId: string) => request<EmailUpdates>(`/api/citizens/${citizenId}/email`, { headers: { "X-Citizen-Id": citizenId } }),
  setEmailUpdates: (citizenId: string, email: string | null) => post<EmailUpdates>(`/api/citizens/${citizenId}/email`, { email }, citizenId),
  erase: (citizenId: string) => post<{ erased_at: string; already: boolean }>(`/api/citizens/${citizenId}/erase`, {}, citizenId),
  createSession: (citizenId: string, language: Language) =>
    post<{ session_id: string; talukas: string[] }>("/api/intake/sessions", { language }, citizenId),
  /** `messageId` stays the same when the same message is sent again after a lost connection, so it counts once. */
  sendMessage: (citizenId: string, sessionId: string, text: string, input_mode: "text" | "voice" = "text", messageId?: string) =>
    post<MessageReply>(`/api/intake/${sessionId}/message`, { text, input_mode, client_message_id: messageId }, citizenId),
  unfinished: (citizenId: string) => request<{ session: Unfinished | null }>("/api/intake/sessions/unfinished", { headers: { "X-Citizen-Id": citizenId } }),
  discardSession: (citizenId: string, sessionId: string) => post<{ discarded: boolean }>(`/api/intake/${sessionId}/discard`, {}, citizenId),
  sendRecording: (citizenId: string, sessionId: string, recording: Blob) => {
    const body = new FormData();
    body.append("audio", recording, "complaint");
    return request<MessageReply | TranscriptCheck>(`/api/intake/${sessionId}/message`, { method: "POST", body, headers: { "X-Citizen-Id": citizenId } });
  },
  confirm: (citizenId: string, sessionId: string, draft_edits: DraftEdits, location?: Location | null) =>
    post<{ ticket_id: string; status: string }>(`/api/intake/${sessionId}/confirm`, { draft_edits, location: location ?? undefined }, citizenId),
  addPhoto: (citizenId: string, id: string, photo: GpsPhoto | File) =>
    request<Photo>(`/api/grievances/${id}/attachments`, { method: "POST", body: photoForm(photo), headers: { "X-Citizen-Id": citizenId } }),
  /** Asks whether a file will be accepted as a GPS photo, before there is a complaint to attach it to. */
  checkPhoto: (citizenId: string, file: File) =>
    request<PhotoCheck>("/api/grievances/photo-check", { method: "POST", body: photoForm(file), headers: { "X-Citizen-Id": citizenId } }),
  /** Photos are private, so they are fetched with the citizen's id and shown from memory, never by a plain link. */
  photo: async (citizenId: string, id: string, photoId: number) => {
    const res = await fetch(`/api/grievances/${id}/attachments/${photoId}`, { headers: { "X-Citizen-Id": citizenId } });
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    return res.blob();
  },
  complaints: (citizenId: string) => request<Complaint[]>("/api/grievances", { headers: { "X-Citizen-Id": citizenId } }),
  complaint: (citizenId: string, id: string) =>
    request<ComplaintDetail>(`/api/grievances/${id}`, { headers: { "X-Citizen-Id": citizenId } }),
  progress: (citizenId: string, id: string) =>
    request<Progress>(`/api/grievances/${id}/progress`, { headers: { "X-Citizen-Id": citizenId } }),
  why: (citizenId: string, id: string) => request<WhyCard>(`/api/grievances/${id}/why`, { headers: { "X-Citizen-Id": citizenId } }),
  /** A photo with a dispute. The dispute itself is already recorded: this can fail and be sent again. */
  addDisputePhoto: (citizenId: string, id: string, photo: GpsPhoto | File) =>
    request<Photo>(`/api/grievances/${id}/dispute/photo`, { method: "POST", body: photoForm(photo), headers: { "X-Citizen-Id": citizenId } }),
  /** `rating` is 1 to 5: how satisfied the citizen is with the work (docs/DECISIONS.md #200). */
  dispute: (citizenId: string, id: string, reason_text: string, rating?: number) =>
    post<{ status: string }>(`/api/grievances/${id}/dispute`, { reason_text, rating }, citizenId),
  answer: (citizenId: string, id: string, answers: Record<string, Answer>) =>
    post<{ still_needed: string[] }>(`/api/grievances/${id}/answers`, { answers }, citizenId),
  confirmResolved: (citizenId: string, id: string, rating?: number, reason_text?: string) =>
    post<{ status: string }>(`/api/grievances/${id}/confirm`, { rating, reason_text: reason_text || undefined }, citizenId),
};

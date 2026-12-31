-- Nivaran AI database schema (spec section 7). Idempotent: applied on every API start.
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. reference tables loaded from CSV (IDs unchanged)
CREATE TABLE IF NOT EXISTS categories (
  category_id              text PRIMARY KEY,         -- C001..C030
  category                 text NOT NULL,
  subcategory              text NOT NULL,
  responsible_department_id text NOT NULL,
  responsible_department   text NOT NULL,
  default_assignee         text NOT NULL,
  sla_days                 int  NOT NULL,
  sensitive                boolean NOT NULL,
  identity_hiding          boolean NOT NULL,
  default_priority         text NOT NULL CHECK (default_priority IN ('LOW','MEDIUM','HIGH','CRITICAL')),
  auto_resolution_allowed  boolean NOT NULL,
  policy_note              text NOT NULL
);

CREATE TABLE IF NOT EXISTS departments (
  department_id        text PRIMARY KEY,             -- D001..D020
  department_name      text NOT NULL,
  service_scope        text NOT NULL,
  jurisdiction_type    text NOT NULL,
  jurisdiction_mapping text NOT NULL,
  contact_email_demo   text NOT NULL,
  contact_channel      text NOT NULL,
  mock_webhook_id      text NOT NULL,
  is_real_contact      boolean NOT NULL,
  notes                text
);

CREATE TABLE IF NOT EXISTS history (
  grievance_id            text PRIMARY KEY,          -- GRV-00001..GRV-00800
  complaint_text          text NOT NULL,
  category_id             text NOT NULL REFERENCES categories,
  category                text, subcategory text,
  department_id           text NOT NULL REFERENCES departments,
  broad_location_taluka   text NOT NULL,
  broad_location_locality text NOT NULL,
  submission_date         date NOT NULL,
  resolution_date         date,
  status                  text NOT NULL,
  resolution_text         text,
  citizen_feedback        text,
  priority                text,
  sla_days                int,
  sensitive               boolean,
  identity_hiding         boolean,
  resolution_actor        text,
  ai_auto_closed          boolean,
  data_origin             text,
  embedding               vector(384)
);
CREATE INDEX IF NOT EXISTS history_embedding_idx ON history USING hnsw (embedding vector_cosine_ops);

-- 2. statistics computed at seed time (section 8.7)
CREATE TABLE IF NOT EXISTS category_stats (
  category_id   text PRIMARY KEY REFERENCES categories,
  n_resolved    int NOT NULL,
  median_days   numeric NOT NULL,
  p80_days      numeric NOT NULL,
  breach_rate   numeric NOT NULL,     -- share of resolved rows whose duration > sla_days
  auto_close_rate numeric NOT NULL    -- share with ai_auto_closed = true
);

-- 3. operational tables
CREATE TABLE IF NOT EXISTS citizens (
  citizen_id   uuid PRIMARY KEY,
  display_name text,
  phone        text,
  email        text,
  preferred_language text NOT NULL DEFAULT 'en',    -- en | hi | mr
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE SEQUENCE IF NOT EXISTS ticket_id_seq;         -- NVR-000001 ... (spec 8.1)

CREATE TABLE IF NOT EXISTS tickets (
  ticket_id          text PRIMARY KEY,              -- NVR-000001 ...
  citizen_id         uuid REFERENCES citizens,
  language           text NOT NULL,                 -- en | hi | mr (detected)
  input_mode         text NOT NULL,                 -- text | voice
  raw_input          text NOT NULL,                 -- original transcript or text
  description_en     text NOT NULL,                 -- normalised English
  description_redacted text NOT NULL,               -- PII-masked version shown in logs/traces
  draft              jsonb NOT NULL,                -- the confirmed IntakeDraft (section 9.3)
  category_id        text REFERENCES categories,    -- null only if classification failed
  classification_confidence numeric,
  route              text NOT NULL CHECK (route IN ('auto','human')),
  gate_rule_ids      text[] NOT NULL,               -- all rules that fired, first = primary
  status             text NOT NULL,                 -- section 8.2
  priority_label     text NOT NULL,
  priority_score     numeric NOT NULL,
  sentiment          text NOT NULL,                 -- calm | frustrated | angry | distressed
  urgency            text NOT NULL,                 -- low | medium | high
  taluka             text,
  locality           text,
  department_id      text REFERENCES departments,
  assignee           text,
  incident_id        uuid,
  sla_days           int,
  due_at             timestamptz,
  sla_risk_score     numeric,
  escalation_level   int NOT NULL DEFAULT 0,
  identity_protected boolean NOT NULL DEFAULT false,
  embedding          vector(384),
  langfuse_trace_id  text,
  langfuse_trace_url text,
  resolution_text    text,
  resolved_at        timestamptz,
  closed_at          timestamptz,
  dispute_count      int NOT NULL DEFAULT 0,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tickets_embedding_idx ON tickets USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS tickets_open_idx ON tickets (category_id, taluka, created_at) WHERE status NOT IN ('CLOSED','REJECTED');

CREATE TABLE IF NOT EXISTS incidents (
  incident_id   uuid PRIMARY KEY,
  category_id   text NOT NULL REFERENCES categories,
  taluka        text,
  locality      text,
  title         text NOT NULL,
  first_seen_at timestamptz NOT NULL,
  last_seen_at  timestamptz NOT NULL,
  ticket_count  int NOT NULL DEFAULT 1,
  status        text NOT NULL DEFAULT 'OPEN',        -- OPEN | RESOLVED
  confirmed_by_officer boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS incident_links (
  incident_id  uuid REFERENCES incidents,
  ticket_id    text REFERENCES tickets,
  similarity   numeric,
  linked_by    text NOT NULL,                        -- AI_SYSTEM | officer id
  linked_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (incident_id, ticket_id)
);

CREATE TABLE IF NOT EXISTS audit_log (                             -- section 10.3
  audit_id      bigserial PRIMARY KEY,
  ticket_id     text REFERENCES tickets,
  ts            timestamptz NOT NULL DEFAULT now(),
  actor_type    text NOT NULL CHECK (actor_type IN ('AI_SYSTEM','HUMAN_OFFICER','CITIZEN','SCHEDULER')),
  actor_id      text NOT NULL,                       -- agent/node name, officer id, citizen id
  model         text,                                -- LLM model id when an LLM was used
  step          text NOT NULL,                       -- intake | classify | policy_gate | case_memory | dedup | decide | tool:<name> | officer:<action> | citizen:<action> | sla
  action        text NOT NULL,                       -- short verb phrase
  input_summary text,
  output        jsonb,
  confidence    numeric,
  rule_id       text,
  retrieved_case_ids text[],
  affected_record text,                              -- e.g. tickets/NVR-000012
  reason        text NOT NULL,                       -- one or two sentences, no PII
  trace_id      text
);
CREATE INDEX IF NOT EXISTS audit_ticket_idx ON audit_log (ticket_id, ts);

CREATE TABLE IF NOT EXISTS status_history (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  from_status text, to_status text NOT NULL,
  actor_type  text NOT NULL, actor_id text NOT NULL,
  note        text,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS notifications (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  channel     text NOT NULL,                         -- app | email_simulated | whatsapp_simulated | email
  language    text NOT NULL,
  template_id text NOT NULL,
  message     text NOT NULL,
  delivered   boolean NOT NULL DEFAULT true,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
  id            bigserial PRIMARY KEY,
  ticket_id     text REFERENCES tickets,
  department_id text REFERENCES departments,
  mock_webhook_id text NOT NULL,
  kind          text NOT NULL,                       -- work_order | escalation | status_update
  payload       jsonb NOT NULL,
  target_url    text NOT NULL,
  response_code int,
  ts            timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS escalations (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  kind        text NOT NULL,                         -- sla_risk | recurrence | dispute | officer
  risk_score  numeric,
  reason      text NOT NULL,
  level       int NOT NULL,
  acknowledged boolean NOT NULL DEFAULT false,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS disputes (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  reason_text text NOT NULL,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS intake_sessions (                       -- pre-ticket chat state
  session_id   uuid PRIMARY KEY,
  citizen_id   uuid,
  language     text,
  turns        jsonb NOT NULL DEFAULT '[]',          -- [{role, text, ts}]
  draft        jsonb,                                -- latest IntakeDraft
  created_at   timestamptz NOT NULL DEFAULT now()
);

-- 4. phase 2 additions (docs/FEATURE_PLAN.md, docs/DECISIONS.md #97). Nothing above is renamed or removed.
CREATE TABLE IF NOT EXISTS insights (                              -- machine-made observations for officers
  id          bigserial PRIMARY KEY,
  kind        text NOT NULL,                         -- surge | quiet_area | repeat_failure | incident_brief | daily_briefing
  scope       jsonb NOT NULL,                        -- {category_id, taluka, locality, incident_id, ticket_ids, day}
  title       text NOT NULL,
  body        text NOT NULL,                         -- no PII
  score       numeric,
  made_by     text NOT NULL,                         -- SCHEDULER | AI_SYSTEM
  model       text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  dismissed   boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS insights_kind_idx ON insights (kind, created_at);

CREATE TABLE IF NOT EXISTS attachments (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  kind        text NOT NULL,                         -- citizen_before | officer_after
  file_name   text NOT NULL,                         -- random name on disk, never the uploaded name
  mime        text NOT NULL,
  bytes       int NOT NULL,
  uploaded_by text NOT NULL,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS work_orders (
  id            bigserial PRIMARY KEY,
  ticket_id     text REFERENCES tickets,
  department_id text REFERENCES departments,
  status        text NOT NULL DEFAULT 'ISSUED',      -- ISSUED | ACCEPTED | IN_PROGRESS | DONE
  note          text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS eval_runs (
  id          bigserial PRIMARY KEY,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status      text NOT NULL,                         -- RUNNING | DONE | FAILED
  progress    jsonb NOT NULL DEFAULT '{}',
  result      jsonb
);

ALTER TABLE tickets ADD COLUMN IF NOT EXISTS confidence_signals     jsonb;      -- the parts of the computed confidence
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS out_of_scope_suspected boolean NOT NULL DEFAULT false;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS repeat_of              text;       -- an earlier closed ticket for the same problem
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS lat                    numeric;    -- rounded to 3 decimals; never logged or traced
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS lon                    numeric;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS transcript_corrected   text;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS confirm_reminded_at    timestamptz;
ALTER TABLE citizens ADD COLUMN IF NOT EXISTS consent_at      timestamptz;
ALTER TABLE citizens ADD COLUMN IF NOT EXISTS consent_version text;
ALTER TABLE citizens ADD COLUMN IF NOT EXISTS erased_at       timestamptz;

-- #22 hybrid search: the words of each past case, kept by the database itself (docs/DECISIONS.md #141).
ALTER TABLE history ADD COLUMN IF NOT EXISTS search_text tsvector
  GENERATED ALWAYS AS (to_tsvector('english', complaint_text)) STORED;
CREATE INDEX IF NOT EXISTS history_search_text_idx ON history USING gin (search_text);

-- 5. citizen authentication and email verification
CREATE TABLE IF NOT EXISTS citizen_accounts (
  account_id    uuid PRIMARY KEY,
  citizen_id    uuid NOT NULL UNIQUE REFERENCES citizens(citizen_id),
  email         text NOT NULL UNIQUE,
  full_name     text NOT NULL,
  profession    text,
  gender        text,
  phone         text,
  password_hash text NOT NULL,
  is_verified   boolean NOT NULL DEFAULT false,
  verified_at   timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE citizen_accounts ADD COLUMN IF NOT EXISTS profession text;
ALTER TABLE citizen_accounts ADD COLUMN IF NOT EXISTS gender text;

CREATE TABLE IF NOT EXISTS verification_codes (
  id          bigserial PRIMARY KEY,
  account_id  uuid NOT NULL REFERENCES citizen_accounts(account_id) ON DELETE CASCADE,
  code_hash   text NOT NULL,
  purpose     text NOT NULL DEFAULT 'email_verify',
  attempts    int NOT NULL DEFAULT 0,
  expires_at  timestamptz NOT NULL,
  used_at     timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS verification_codes_account_idx ON verification_codes (account_id, purpose, created_at);

CREATE TABLE IF NOT EXISTS auth_sessions (
  token_hash  text PRIMARY KEY,
  account_id  uuid NOT NULL REFERENCES citizen_accounts(account_id) ON DELETE CASCADE,
  expires_at  timestamptz NOT NULL,
  revoked_at  timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS auth_sessions_account_idx ON auth_sessions (account_id);

-- 6. live policy and schema changes (docs/DECISIONS.md #179)
ALTER TABLE categories ADD COLUMN IF NOT EXISTS required_fields text NOT NULL DEFAULT '';
ALTER TABLE categories ADD COLUMN IF NOT EXISTS evidence_mode text;
ALTER TABLE categories ADD COLUMN IF NOT EXISTS escalation_hours text;

CREATE TABLE IF NOT EXISTS local_rules (
  category_id    text NOT NULL REFERENCES categories(category_id),
  taluka         text NOT NULL,
  department_id  text NOT NULL REFERENCES departments(department_id),
  sla_days       int NOT NULL CHECK (sla_days > 0),
  require_review boolean NOT NULL,
  PRIMARY KEY (category_id, taluka)
);

CREATE TABLE IF NOT EXISTS intake_fields (
  field_id    text PRIMARY KEY,
  prompt      text NOT NULL,
  type        text NOT NULL,
  constraint_text text NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS policy_versions (
  id          bigserial PRIMARY KEY,
  version     text NOT NULL,
  outcome     text NOT NULL,
  checksum    text,
  actor_id    text NOT NULL,
  summary     jsonb NOT NULL DEFAULT '{}'::jsonb,
  problems    jsonb NOT NULL DEFAULT '[]'::jsonb,
  ts          timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE tickets ADD COLUMN IF NOT EXISTS answers jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS missing_fields text[] NOT NULL DEFAULT '{}';
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS policy_version text;

-- Extension 7: one level up on a dispute or a missed deadline (docs/DECISIONS.md #180). `due_at` stays the deadline of
-- the complaint itself; `level_due_at` is the time the present level has. Earlier deadlines are kept on the rows of
-- `escalations`. A trigger is counted once: `trigger_key` is unique per ticket.
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS level_due_at timestamptz;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS intervention_at timestamptz;
ALTER TABLE escalations ADD COLUMN IF NOT EXISTS trigger_key text;
ALTER TABLE escalations ADD COLUMN IF NOT EXISTS missed_deadline timestamptz;
ALTER TABLE escalations ADD COLUMN IF NOT EXISTS next_deadline timestamptz;
ALTER TABLE escalations ADD COLUMN IF NOT EXISTS owner text;
CREATE UNIQUE INDEX IF NOT EXISTS escalations_trigger_once ON escalations (ticket_id, trigger_key) WHERE trigger_key IS NOT NULL;
-- The ladder had four levels and now has two above the duty officer. The rows of `escalations` keep what happened.
UPDATE tickets SET escalation_level = 2 WHERE escalation_level > 2;

-- Extension 5: unfinished reports and silent citizens (docs/DECISIONS.md #181). An unfinished report is the intake
-- session itself; `last_message_id` makes a message that is sent again after a lost connection count once.
ALTER TABLE intake_sessions ADD COLUMN IF NOT EXISTS updated_at timestamptz;
ALTER TABLE intake_sessions ADD COLUMN IF NOT EXISTS discarded_at timestamptz;
ALTER TABLE intake_sessions ADD COLUMN IF NOT EXISTS last_message_id text;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS questions_reminded_at timestamptz;

-- Extension 3 (docs/DECISIONS.md #182): linked tasks under one grievance, and the history of their hand-offs.
CREATE TABLE IF NOT EXISTS tasks (
  id            bigserial PRIMARY KEY,
  ticket_id     text NOT NULL REFERENCES tickets,
  title         text NOT NULL,
  department_id text NOT NULL REFERENCES departments,  -- the owner now
  status        text NOT NULL DEFAULT 'OPEN',          -- OPEN | IN_PROGRESS | DONE; waiting or ready is worked out from depends_on
  required      boolean NOT NULL DEFAULT true,         -- the grievance stays open until every required task is DONE
  depends_on    bigint[] NOT NULL DEFAULT '{}',        -- tasks of the same grievance that must be DONE first
  days          integer NOT NULL,                      -- time allowed, counted from the moment the task can start
  ready_at      timestamptz,
  due_at        timestamptz,
  progress_at   timestamptz,                           -- last real progress; a hand-off is not progress
  progress_mark bigint NOT NULL DEFAULT 0,             -- the newest task_transfers.id when that progress was made
  note          text,
  stopped_at    timestamptz,                           -- hand-offs were stopped; the coordination cell owns it
  completed_at  timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tasks_ticket ON tasks (ticket_id);
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS progress_mark bigint NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS task_transfers (
  id                 bigserial PRIMARY KEY,
  task_id            bigint NOT NULL REFERENCES tasks ON DELETE CASCADE,
  from_department_id text REFERENCES departments,
  to_department_id   text REFERENCES departments,      -- where the sender wanted it to go
  reason             text NOT NULL,
  outcome            text NOT NULL,                    -- moved | stopped | decided
  ts                 timestamptz NOT NULL DEFAULT now()
);

-- Extension 4 (docs/DECISIONS.md #183): what the evidence check needs to know about a photo. The photo file itself
-- still carries no camera data. Time and position are kept for the office's photos only, never for a citizen's.
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS fingerprint bytea;        -- small grey copy, for comparing pictures
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS phash text;               -- 64-bit summary of it, to find a reused photo fast
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS taken_at timestamptz;     -- from the camera, office photos only
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS lat numeric;              -- ... rounded to about 100 m
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS lon numeric;
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS accuracy_m numeric;       -- how exact the position is, in metres (docs/DECISIONS.md #198)
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS position_source text;    -- NULL | live (read with the capture) | file (written by the camera)
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS location_accuracy_m numeric;
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS quality jsonb;            -- sharpness and brightness
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS evidence jsonb;           -- the report: matched, suspicious, uncertain
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS review text;              -- NULL | pending | accepted | rejected (a person's decision)
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS reviewed_by text;
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS review_note text;
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS reviewed_at timestamptz;
CREATE INDEX IF NOT EXISTS attachments_phash ON attachments (phash) WHERE phash IS NOT NULL;

-- A citizen's photo sent with a dispute (docs/DECISIONS.md #188).
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS dispute_number integer;

-- What an officer should know about, for the bell in the console (docs/DECISIONS.md #193). A row holds the kind
-- and the ticket only: the words shown are made when it is read, so no personal detail is stored here.
CREATE TABLE IF NOT EXISTS officer_notifications (
  id          bigserial PRIMARY KEY,
  ticket_id   text NOT NULL REFERENCES tickets,
  kind        text NOT NULL,                         -- see app/services/officer_notifications.py
  extra       jsonb NOT NULL DEFAULT '{}'::jsonb,    -- e.g. {"level": 2}
  ts          timestamptz NOT NULL DEFAULT now()
);

-- The citizen's answer to a proposed resolution: fixed or not, a rating, and why (docs/DECISIONS.md #200).
CREATE TABLE IF NOT EXISTS resolution_feedback (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  fixed       boolean NOT NULL,
  rating      int NOT NULL CHECK (rating BETWEEN 1 AND 5),
  reason_text text,
  ts          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS resolution_feedback_ticket ON resolution_feedback (ticket_id);
-- What the AI suggests to the officer about a "not fixed" answer: advice only (docs/DECISIONS.md #200).
ALTER TABLE resolution_feedback ADD COLUMN IF NOT EXISTS review jsonb;

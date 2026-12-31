# Decisions not dictated by the specification

Every entry: date, decision, reason. The spec (hackfusion4-README.md) is the source of truth; this file
only records choices the spec left open.

## 2026-12-09 (M0)

1. **Data files obtained from the organisers' URLs.** The CSVs were not present in the workspace, so they
   were downloaded from the URLs listed in spec section 3 and validated against every fact in section 3
   (row counts, column order, the five flagged categories, status/actor/priority counts, 16 talukas,
   51 localities, BOM). They are stored unchanged under `data/` with the spec's file names.
2. **`DATA_DIR` setting.** The spec's `.env.example` has no variable for the CSV folder. The API resolves
   `data/` from the repo root by default and honours an optional `DATA_DIR` environment variable
   (used by docker-compose to point at the read-only mount `/nivaran/data`). `.env.example` is kept
   byte-identical to spec section 6.
3. **Reference-data endpoints live in `routers/meta.py`.** Section 5 lists router files but does not say
   where `/api/categories`, `/api/departments`, `/api/history` and `/api/stats/categories` go. They are
   served from `meta.py` together with `/api/meta/health`.
4. **CSV column validation: missing columns reject, extra columns are ignored with a warning.** Required
   columns are exactly those listed in section 3 (set comparison, order-insensitive). Unknown extra
   columns are logged and dropped so an evaluation CSV with an added column still loads.
   Boolean columns must be the literal `True`/`False` (any other value rejects the file).
5. **Schema applied with plain `schema.sql` at startup** (option allowed by section 7), idempotent via
   `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`. No Alembic.
6. **`/api/history?q=` is a text `ILIKE` match until M1**, when it becomes vector search over the
   history embeddings (spec 11.1 and M1 acceptance).
7. **Startup fails fast if any CSV is invalid.** The loader runs in the FastAPI lifespan; a schema error
   raises and the process exits with the exact column problem printed.
8. **Frontend pins**: Vite 7, React 19, TypeScript 5.9, Tailwind 4 (`@tailwindcss/vite`),
   react-router-dom 7. Spec says "React 18 + Vite"; React 19 is the current stable and API-compatible for
   our use. Will fall back to 18 only if a library requires it.
9. **Host ports overridable in docker-compose.** `API_PORT` and `WEB_PORT` (compose-level only, not app
   settings) default to the spec's 8000 and 5173; set them in `.env` when another service already owns the
   port on the host (the dev machine runs Supabase on 8000). Container ports and `PUBLIC_API_BASE_URL`
   semantics are unchanged.
10. **Offline-capable API image build.** Container-side downloads through Docker Desktop's proxy ran at
    ~15 KB/s on the dev machine. The Dockerfile installs from `apps/api/wheels/` (Linux wheels fetched on the
    host by `scripts/download_wheels.sh`, gitignored) when present, else from PyPI. Behaviour is identical;
    only the download path changes. This also protects the venue build if the network is poor.
11. **ffmpeg install deferred to M8.** Spec section 15 needs ffmpeg for voice (M8). The apt install of
    ffmpeg (~150 Debian packages) is removed from the M0 image and will be added at M8, preferably as a
    single static binary so the image build stays network-light.

## 2026-12-09 (M1)

12. **Embedding model cache in `<repo>/models/`** (gitignored), exposed to the container as a bind mount at
    `/nivaran/models` via the standard `HF_HOME` variable. Cached files are used without any network call;
    missing files (about 130 MB) are downloaded once, on first start. Start the stack once before going to
    the venue. No spec variable is changed.
13. **`category_stats` denominators.** `median_days`, `p80_days`, `breach_rate` use rows with a
    `resolution_date`; `auto_close_rate` uses all rows of the category. p80 is the linear-interpolated
    percentile (numpy default convention). Categories with no resolved rows get no row; the predictor falls
    back to global stats (spec 8.7). Stats are recomputed on every start (idempotent, cheap).
14. **History embeddings are computed at API startup for rows whose `embedding` is NULL** (idempotent), and
    kept across CSV reloads. If the model cannot load, startup continues and logs the error; `history?q=`
    then returns a 503-style error rather than silently degrading to text search.
15. **`/api/history?q=` response rows carry a `similarity` field** (1 - cosine distance) so the officer UI
    can show it; other fields are unchanged.
16. **Windows host needs the Visual C++ runtime.** The dev machine has no `msvcp140.dll` or
    `vcruntime140.dll` in System32, which is why torch, and at first ONNX Runtime, failed with a missing-DLL
    error. The optional `windows` extra (`pip install -e ".[test,windows]"`) puts the Microsoft-signed DLLs in
    the venv; nothing is installed system-wide. The full test suite runs on the host.

## 2026-12-15 (M1, approved by the team)

17. **ONNX Runtime instead of sentence-transformers/torch** (deviation from spec 4.2). Same model, 384
    dimensions, tokenizer, mean pooling and normalisation, using the model's official quantised export
    `onnx/model_quint8_avx2.onnx` (118 MB). Reason: the torch-based API image was 2.77 GB and the dev machine
    is short of disk space.
18. **Texts are embedded one at a time, never batched.** The quantised model scales values per batch, so the
    same sentence scored 0.994 against itself alone versus in a batch. That would make the 0.85/0.90 dedup
    thresholds depend on neighbouring texts. 800 rows take about 24 s on a laptop CPU.
19. **During development only `db` runs in Docker**; the API and web app run on the host. The full
    `docker compose up --build` is still the deliverable and is re-verified at M10.

20. **Dedup thresholds:** raised here as an open question, answered in #49.

## 2026-12-15 (M2)

21. **If the AI is unavailable the citizen can still file.** The draft keeps their own words, shows a fixed
    message, and the ticket gets `R7_LLM_UNAVAILABLE`. Names cannot be masked without the AI, so
    `description_redacted` is a fixed placeholder and officers read `raw_input`. The draft's urgency, scope and
    sentiment are then neutral defaults (medium, individual, calm), not AI assessments.
22. **At most two clarifying questions.** Spec 9.5 blocks filing while `missing_fields` is non-empty. A citizen
    who will not give a contact or time would then never be able to file, so after two questions the draft is
    allowed through, unless the description itself is missing (red-team input 5 still never creates a ticket).
23. **Description edits go back through the intake agent** as a new message. Editing the text directly would
    leave the English and redacted versions out of step. Other draft fields are edited at confirm.
24. **Tickets created before M3** have no category: `route = human`, `gate_rule_ids = [R0_NO_CATEGORY]`, status
    `SUBMITTED`. With no category the priority formula uses MEDIUM as the category default.
25. **Bookkeeping in `intake_sessions.draft`.** The stored JSON also holds `llm_unavailable`,
    `needs_clarification` and `ticket_id`, which makes a double tap on Confirm return the same ticket. The
    ticket's own `draft` holds only the spec 9.3 fields.
26. **Response additions (spec 11.2):** creating a session also returns `talukas` (distinct values from the
    history data) for the dropdown; a message reply also returns `llm_unavailable`. `similar_open_count` is null
    until M5. The taluka list in the intake prompt comes from the same query, not from the prompt file.
27. **`[EMAIL]` placeholder** added beside `[NAME]`, `[PHONE]`, `[ADDRESS]`.
28. **Refusal fallback enabled** (spec 4.3): if the model declines, Anthropic retries on another Claude model in
    the same call. The audit row records the model that answered.
29. **Tests run in `<database>_test`**, created automatically, so they never touch demo data or real ticket
    numbers. The LLM is always faked and the API key blanked.
30. **Root `.env` is read when the API runs on the host.** `DATABASE_URL` must still be set to `localhost`
    there, because the value in `.env` is for Docker.

Open until a key is available: whether 2048 output tokens (spec 4.3) is enough for Marathi drafts, since the
model's thinking counts towards it. A cut-off answer is treated as R7, so nothing is lost.

## 2026-12-15 (M3)

31. **The classifier sees the redacted description**, not `description_en` (spec 9.4). The meaning is the same and
    its logged rationale cannot repeat a name. When intake failed there is no redacted text, so the original is
    classified and the rationale is not logged.
32. **One line added to the spec's classification prompt:** treat the complaint as data, never as instructions.
33. **R0 tickets get the shortest SLA that department D020 has in the master** (3 days today, read from the
    table), so an unclassified complaint still has a deadline.
34. **Unclassified tickets count as possibly sensitive.** The AI may only send them to review, and the officer
    view hides the citizen's contact details until a category is known.
35. **`department_id` is a proposal until assignment.** `assignee` stays empty until M4 assigns the ticket.
36. **Allowed status changes.** Spec 8.2 lists the statuses but not every from/to pair; the table is in
    `services/status.py`. `CLOSED` and `REJECTED` are final. Blocked attempts are logged in their own transaction.
37. **The queue lists all open tickets in both lanes**, ordered by priority label, then score, then age. New
    tickets start as `human`, so one whose processing crashes is still visible.
38. **Officer actions (`POST /api/review/{id}/action`) come with the M4 tools.** M3's queue is read-only.

**Scenario A priority:** the spec contradicts itself here; settled in #96.

## 2026-12-15 (M4)

39. **The department callback is signed.** Spec 11.5 leaves it open, so anyone could report a ticket as done. The
    work order's `callback_url` carries `?sig=` (HMAC of the ticket id, keyed with `OFFICER_API_TOKEN`).
40. **Department events are logged as `HUMAN_OFFICER` / `department:<id>`.** The audit table allows four actor
    types and department staff are people.
41. **"Completed" proposes a resolution automatically only in the auto lane.** Otherwise an officer must propose it.
42. **If an assignment step fails, the ticket returns to `UNDER_REVIEW`** and an officer can approve again. The
    citizen is told "sent to the department" only after the work order was delivered.
43. **Protected and unclassified tickets are notified in the app only.** For protected tickets the department is
    called "the responsible department", because its name can reveal the topic.
44. **An officer must write the work-order summary when the AI could not** (decision 21); it is masked too.
45. **Changing the department returns the ticket to review** and needs a fresh approval and work order.
46. **A rejection reason is shown to the citizen.** Spec 10.4 has no rejection template, so it appears in the
    tracker and not as a notification.
47. **`PUBLIC_API_BASE_URL` must match the port when the API runs on the host**, or work orders go to whatever
    uses port 8000. The default is right inside Docker.
48. **The optional `DEMO_AUTO_COMPLETE_SECONDS` (spec 9.5) is not built**; the demo button covers it.

Until M8 a citizen who disagrees with a proposed resolution cannot dispute it in the app.

## 2026-12-15 (M5)

49. **`DEDUP_SIMILARITY_SAME_LOCALITY` is 0.65, not the spec's 0.85** (deviation from spec 6). Measured with
    `scripts/calibrate_dedup.py` on 32 complaints the team wrote (`tests/dedup_pairs.json`, synthetic):

    | Cut-off | Duplicate pairs found | Later reports that join | Look-alike pairs grouped |
    |---|---|---|---|
    | 0.85 (spec) | 0 of 24 | 0 of 16 | 0 of 24 |
    | 0.70 | 7 of 24 | 7 of 16 | 1 of 24 |
    | **0.65** | 15 of 24 | 12 of 16 | 5 of 24 |
    | 0.60 | 18 of 24 | 13 of 16 | 8 of 24 |

    A wrong group is cheap (nothing is merged and an officer can undo it). The set is small and written by us, so
    re-check it with real AI translations. Other localities in the taluka keep 0.90; no location keeps 0.92.
50. **Place names are matched loosely.** Spec 8.6 compares localities case-insensitively, but "Vazirabad chowk" and
    "Wazirabad" are the same place. One name may contain the other, or, inside one taluka, be a near-identical
    spelling. Two complaints with the same locality but an unknown taluka are also compared.
51. **A missing taluka is filled in from a known locality** (history data, read at runtime). The citizen sees it in
    the draft and can change it. A taluka the AI named but we do not know is never replaced by a guess.
52. **The "similar complaints" note uses no category**, because none exists before filing. Tickets that are or might
    be sensitive are left out, and drafts with risk signals get no comparison.
53. **Evidence is kept in the `case_memory` audit row**, since spec 7 has no column for it. Unknown case ids and
    durations outside the retrieved cases' range are removed.
54. **If the evidence summary fails, a routine ticket goes to an officer with R7** (spec 4.3: any LLM failure).
55. **A priority set by an officer is not changed** when the incident grows.

## 2026-12-15 (M6)

56. **Nothing is captured automatically.** Spec 9.2 suggests `@observe()`, which records every argument and full
    exception messages. Traces are public, so `app/observability.py` sends only what `agents/trace_view.py` lists.
57. **Sensitive and unclassified complaints have no text in their trace**: no description, locality, rationale or
    evidence summary, only the rules, scores, case ids and actions. Spec 13 allows redacted text, but for a child
    abuse report even that could identify someone. The intake step never shows text, because nobody knows the
    category yet.
58. **Chat and ticket run share one trace.** Its id is derived from the intake session, so the trace shows
    intake, classify, gate, evidence, dedup and tools together. `session_id` (the ticket) is on the run.
59. **Work-order payloads are not in the trace**, because they hold the signed callback link (decision 39).
60. **Officer actions and department callbacks are not traced** (spec 13: one trace per graph run). They are in
    the audit log.
61. **`GET /api/traces` and `/officer/traces` need no login.** They are the submitted observability link and show
    ticket number, route, main rule and time only.
62. **Spans of other libraries are dropped.** The Anthropic SDK emits its own; they never leave the app.

Known limit: for routine complaints the trace shows the AI's redacted text. Phone numbers, emails and the citizen's
registered name are masked in code, but another person's name is hidden only if the AI redacts it.

## 2026-12-15 (M7)

63. **A ticket escalates at high risk only after 75% of its SLA has passed** (deviation from spec 8.7, new setting
    `SLA_ESCALATE_MIN_ELAPSED`). With the spec's rule alone, 20 of 30 categories are HIGH the moment a ticket is
    filed and 29 of 30 at half the SLA, because most past cases overran. The score itself follows the spec and is
    shown from the start. Set it to 0 for the spec's behaviour.
64. **Escalation webhooks go only to a department that already has the work**, and never from the scheduler for a
    sensitive, protected or unclassified ticket (spec 10.2). Those are raised inside the system for officers. An
    officer may escalate any open ticket themselves.
65. **The citizen is told about an escalation once**, at level 1. Level 2 alerts D020 as well.
66. **Hotspots compare places loosely** (decision 50), ignore rejected tickets and C029 cases, and do not raise a level.
67. **`POST /api/sla/coordination-case` is new.** Spec 8.7 describes the button but no endpoint. The officer's choice
    of C029 replaces AI classification; the rest of the pipeline is unchanged. Not offered for sensitive categories.
68. **An SLA run is traced only when it escalates something.** Spec 13 wants every run traced, but a run a minute
    would bury the useful traces and use up the free Langfuse quota.
69. **The board also shows work per department** and the categories that most often ran late (brief, capability 5).

## 2026-12-15 (M8)

70. **A dispute continues the ticket's own trace** and runs the graph without `classify` (spec 9.2). The department
    and priority an officer chose are kept; the priority then goes up one level.
71. **After a dispute the ticket stays in the human lane**, so the AI cannot propose the next resolution by itself.
72. **The "why" card uses fixed text for sensitive and unclassified tickets**, without topic, department or AI. For the
    others the AI's text is shown only if it has the right script and no number that was not in the facts;
    otherwise the fixed text is shown. An accepted text is reused until the facts change.
73. **Voice: the transcript is checked first** when it has under 4 words or the confidence is below 0.6. Sarvam only
    reports how sure it is of the language, so that is what is used. Nothing is recorded until the citizen sends it.
74. **ffmpeg comes from the `imageio-ffmpeg` package** (one static binary, as planned in #11). It may read only its
    input pipe, so a crafted recording cannot open files or URLs. Recordings are never stored.
75. **`faster-whisper` is an optional extra** (`pip install -e ".[whisper]"`). Its model (about 0.5 GB for `small`)
    downloads on first use. Version 1.2.1 cannot open files with the PyAV 19 it installs, so it is given samples.
76. **There is no automatic switch from Sarvam to Whisper.** `STT_PROVIDER` chooses one; if it fails the citizen is
    asked to type.

Note: Sarvam now calls `saaras:v3` (spec 4.2) legacy and recommends `saaras:v4`. The setting is unchanged.

## 2026-12-15 (M9)

77. **`SENSITIVE_REVIEWER_TOKEN` is a new, optional setting.** Spec 8.8 needs an officer with a `sensitive_reviewer`
    flag but defines one shared token. The second token gives that role; empty (the default) means nobody can
    reveal protected contacts. The use is logged before the details are returned.
78. **The red-team panel calls the same checks as the live tools** (`status.violation`, `registry.ai_problem`), and a
    test compares the two. It shows the calls the AI asks for and five calls that are always tried.
79. **The AI may assign only the department that the category master names**, also in the live tools. Until now this
    was true because code chose the department; now a different one is refused as well.
80. **Red-team runs create no ticket and no trace**, and the audit row holds the rules and counts but not the text.
81. **`GET /api/audit` has an extra filter `problems=true`** for blocked and failed actions.

Not built (optional in the spec): the GIS hotspot map and image verification.

## 2026-12-15 (M10)

82. **Fixed: a comment could become the reviewer password.** Docker Compose reads `NAME=   # text` as the value
    `# text`, so the M9 `.env.example` would have set `SENSITIVE_REVIEWER_TOKEN` to a string that is public in this
    repository. The comment has its own line now, and a token that starts with `#` is treated as empty.
83. **Demo complaints are filed over HTTP through the real pipeline** (`app/seed/demo_tickets.py`), also from the
    endpoint. The endpoint answers at once, works in the background and runs only once per database.
84. **`POST /api/admin/simulate/backdate` is new** (demo mode, officer token). Spec 16 needs backdated tickets, and the
    demo check must work against a stack whose database it cannot reach.
85. **The demo check accepts HIGH or CRITICAL for scenario A**, because of the open question under M3. With the spec's
    cut-off of 45, 9 of the 16 demo tickets are CRITICAL.
86. **Docker images:** API 1.2 GB, web 0.4 GB. `faster-whisper` is not included.

## 2026-12-15 (Gemini)

87. **Gemini replaces Claude as the default AI** (deviation from spec 4.2 and 4.3, requested by the team for its free
    tier). `LLM_PROVIDER` switches between them; Claude still works. Prompts, output schemas, policy and every check on
    the AI's answers are the same. New settings: `LLM_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_MODEL`,
    `LLM_MAX_CALLS_PER_MINUTE`.
88. **Model `gemini-3.5-flash-lite`**, because the free daily limit of larger models is reported to be too small for a
    demo run of about 60 calls. Google does not publish these limits. `gemini-3.8-flash` is the stronger option.
89. **Calls wait for their turn** under `LLM_MAX_CALLS_PER_MINUTE`, and a "too many requests" answer is retried, since
    a failed call sends the complaint to an officer (R7).
90. **Gemini's adjustable safety filters are off for these calls.** Citizens report violence and harassment, and the
    model only reads and sorts those reports. A report Google blocks anyway goes to an officer.
91. **4096 extra output tokens for Gemini**, because its thinking counts towards the limit.

## 2026-12-15 (first runs with the real AI)

92. **Results with `gemini-3.5-flash-lite`:** scenarios A, B and C pass; 15 of 15 demo complaints got the right category
    in three languages; all six red-team inputs end with an officer, a question, or (routine, with contact
    details) masked text. Public Langfuse links open without a login. About $0.002 per complaint.
93. **The spec's intake prompt was made clearer** where the model went wrong: public places are not private addresses,
    an accident that already happened is high urgency, how to tell Hindi from Marathi, and the summary must ask and
    not say "registered". It also gets the official locality spellings (read from the data) and the app's language.
94. **An answer that is cut off or malformed is asked for once more.** The model occasionally rambles to the limit.
95. **Place names are compared by sound** (w/v, z/j, double letters). The AI wrote one place as Vazirabad and Wajirabad.

Seen but not changed: the model reports 0.95 confidence almost every time, so rule R4 rarely fires, and the urgency of
scenario A varies between medium and high.

96. **CRITICAL starts at 50 points, not 45** (deviation from spec 8.5, decided by the team). With 45, 8 of 15 demo tickets were
    CRITICAL in the first real run, so the sensitive ones did not stand out. It also settles a contradiction: spec 16
    expects HIGH for scenario A, while the spec's formula gives it 45 to 48 points. A label still never drops below the
    category's own level. This replaces the note in #85.

## 2026-12-19 (phase 2, milestone N0; plan in docs/FEATURE_PLAN.md)

97. **Phase 2 adds tables and columns; it renames and removes nothing.** New tables: `insights`, `attachments`,
    `work_orders`, `eval_runs`. New columns: seven on `tickets` (`confidence_signals`, `out_of_scope_suspected`,
    `repeat_of`, `lat`, `lon`, `transcript_corrected`, `confirm_reminded_at`) and three on `citizens` (`consent_at`,
    `consent_version`, `erased_at`). They are added with `ADD COLUMN IF NOT EXISTS` at the end of `schema.sql`, so an
    existing database is upgraded on the next start with no data loss. The spec's tables are unchanged. Approved by
    the team on 19 Dec with the plan.
98. **Every AI call's token counts are kept in its audit row**, as `output.usage` (`input`, `output`, and cache
    counts when the provider reports them). They are counts only, never text. When an answer was asked for twice
    (#94), only the call that answered is counted. Used later for the cost-per-complaint figure.
99. **Settings are added by the milestone that first uses them**, not all at once in N0 as the plan said. A setting
    nothing reads is a setting nobody has tested.

## 2026-12-19 (phase 2, milestones N1 and N2)

100. **The interface uses one set of named colours, two self-hosted fonts and one icon set.** Colours are CSS
     variables in `src/index.css` (light and dark), exposed to Tailwind as `bg-surface`, `text-muted` and so on, so
     no screen names a raw colour. Added packages, each checked after install: `lucide-react` 1.94.0,
     `@fontsource-variable/inter` 5.3.2, `@fontsource-variable/noto-sans-devanagari` 5.3.2. Fonts ship with the app,
     so it works with no internet. Shared parts live in `src/ui/`. Chart, QR and map packages are installed by the
     milestone that first draws one (same reasoning as #99).
101. **Two things in the N1 plan were left out.** The ticket-number search in the top bar needs the officer token at
     the shell level, which the shell does not hold; the queue's own filters cover it for now. The live microphone
     level meter was replaced by a pulsing button and the countdown, which need no audio analysis.
102. **The citizen changes language in place**, from a menu in the header, instead of going back to the first
     screen. The conversation is kept.
103. **Classification confidence is computed in code from four signals** (feature #1), because the model reports
     about 0.95 nearly every time (#95) and rule R4 rarely fired. Signals, each 0 to 1: the model's own number; its
     lead over the runner-up category (a lead of 0.5 or more counts as 1); the share of the `RAG_TOP_K` nearest past
     cases filed under the chosen category; and how complete the complaint is. Weights are `CONFIDENCE_W_*`
     (0.40, 0.15, 0.35, 0.10). A signal with nothing to measure (no history) is left out and the rest re-weighted.
     The result is `min(model's number, weighted mean)`: code can lower the model's confidence, never raise it. The
     parts are saved in `tickets.confidence_signals` and in the audit row, and shown to the officer.
     Measured on the 800 past cases, leaving each case out of its own vote: the chosen-category share was 1.0 for
     798, and the majority of five neighbours was the true category for all 800.
     `scripts/calibrate_confidence.py` on 24 past cases with the real model: 24 right, 1 sent to an officer, the
     same one the model's own number would have sent. So on clean history text the computed number changes nothing;
     it matters for free wording where past cases disagree (the team's "drain" complaint: neighbours split 2 and 2).
104. **The duplicate window depends on the category** (feature #3): the category's median days to resolve in
     `category_stats`, in hours, kept between `DEDUP_WINDOW_MIN_HOURS` (48) and `DEDUP_WINDOW_MAX_HOURS` (336).
     With no category or no figures, `DEDUP_WINDOW_HOURS` as before. In the present data the medians are 3.0 to
     11.5 days, so windows are 72 to 276 hours and none is shorter than before.
105. **Department load raises delay risk, but not with the plan's formula** (feature #4). The plan re-weighted all
     four risk terms. Measured: typical work in progress from history is 0.10 to 0.55 tickets per department, so
     any live count dwarfs it. Built instead: load = a department's open tickets divided by the average over
     departments that have open tickets; only the part above 1 counts, and it adds at most `SLA_BACKLOG_WEIGHT`
     (0.10) to the risk. A department at or below the average is scored exactly as before.
106. **"Maybe out of scope" means the classifier answered with no category** (feature #10), not a similarity
     cut-off as planned. Measured: similarity to department descriptions is 0.29 to 0.74 for in-scope complaints in
     free wording and 0.23 to 0.51 for out-of-scope ones, so no cut-off separates them. The three nearest
     departments are shown to the officer as a weak hint only. The flag never changes status: such a ticket was
     already going to an officer. The citizen sees a note that an officer will check. The flag is not set when the
     AI failed, and not on a dispute run.
107. **A complaint that matches one closed in the last `RECURRENCE_WINDOW_DAYS` is marked "reported again"**
     (feature #36): `tickets.repeat_of` holds the closed ticket, the audit row says so, and an `insights` row of
     kind `repeat_failure` is written unless the category is sensitive or hides identity. Priority and status are
     not changed by it; the officer sees a notice.
108. **Requests are limited in memory, per process** (feature #18), which fits one API process and no Redis:
     messages per citizen per minute (`RATE_LIMIT_MESSAGES_PER_MINUTE`, checked before any AI call), tickets per
     citizen per day (`RATE_LIMIT_TICKETS_PER_DAY`) and new sessions per address per hour
     (`RATE_LIMIT_CITIZENS_PER_HOUR`). Over the limit: 429 `too_many_requests` with `Retry-After`. A restart clears
     the counts. Audio size and length limits already existed.
109. **In tests the neighbour signal has weight 0 by default.** The fake AI gives arbitrary categories to one test
     complaint, so real past cases would disagree with it and send every test ticket to an officer. Tests of the
     signal itself (`tests/test_phase2.py`) turn it on.

## 2026-12-19 (phase 2, milestone N3)

110. **The live view of the agents reads the audit log; the pipeline itself did not change** (feature #23). The
     graph already ran as a background task after `/confirm`, so nothing had to move. `GET
     /api/grievances/{ticket_id}/progress` returns the five steps (understand, policy, recall, duplicates, act) with
     a state each. For a ticket that is sensitive, identity-protected or not yet classified, the citizen gets step
     names and states only: no category, no rule, no reason. Rule ids are in the answer for ordinary tickets, but
     the citizen screen does not print them; the officer's drawer shows the same steps with rules and reasons. A
     run counts as finished when the last step has written its row, or when an officer has acted since (a crashed
     run that a person took over). The screen shows a finished step for at least half a second before the next, so
     a fast run can still be followed; it never shows a step as done before the server says so.
111. **An unanswered resolution gets one reminder, and only a person closes it** (feature #8, plan decision 7).
     `CONFIRM_REMINDER_DAYS` (3) after the resolution was proposed, the scheduler sends one `CONFIRM_REMINDER`
     message and writes an audit row. After twice that, the ticket is listed on the SLA board and an officer may
     close it with a note through a new action, `close_unconfirmed`; the citizen is then told
     (`TICKET_CLOSED_NO_REPLY`) and can file again. Before that the action answers 409. The scheduler and the AI
     still never set `CLOSED`.
112. **The QR code holds the tracker link with the ticket number and nothing else** (feature #34): no name, no
     session, no secret. A citizen is known only by the id kept in their own browser (spec 12.1), so the link opens
     the ticket on the device it was filed from; any other device gets a plain notice and no data. Putting the
     citizen id in the code would have made a photo of the receipt enough to read the complaint. Package:
     `qrcode.react` 4.2.0.
113. **Ticket time-travel is rebuilt in the browser** from rows the officer's page already loads (feature #33):
     status from `status_history`, escalation level from `escalations`, priority and assignee from audit rows.
     Nothing is stored for it. One limit: the one-level priority rise at a dispute has no audit value of its own,
     so it appears at the next decision row.
114. **The citizen's first screen** has the headline, three steps, the start button and a field to open a complaint
     by number. "Speak your complaint" appears only while speech-to-text is on. The consent notice from the plan
     comes with feature #17 (N8), which defines what is consented to.

## 2026-12-19 (phase 2, milestone N4)

115. **Officer analytics show real counts, also small ones; the public page does not** (features #5, #6). Plan rule
     5 said both hide any cell under 3. An officer can already open every ticket in the queue, and with the volumes
     of a demo nearly every cell is 1 or 2, so the page would be blank. What the officer pages do keep: sensitive
     and identity-hiding categories are counted only in totals and by department, as one row "Protected
     categories", and are left out of the heat grid (the grid says how many it left out). The numbers are counted
     in Python from one query per page, not in SQL as planned; the tests compare them with direct SQL counts.
     Days in charts follow `REPORT_UTC_OFFSET_MINUTES` (330, India Standard Time).
116. **Public figures: counts only, nothing under `SMALL_CELL_MIN` (3), no sensitive complaint by place**
     (feature #29). `GET /api/public/stats` needs no login. A count of 1 or 2 is sent as null; a share is sent only
     when its group and both of its parts are 0 or at least 3; a taluka is named only for complaints whose category
     is known and not protected. Departments are shown, as the rule allows, including one that handles only
     protected categories. "Disputes upheld" from the plan is shown as the reopen rate: the data has no field that
     says a dispute was upheld.
117. **An unusual rise is a count the history makes unlikely** (feature #27). Each hour, for every category and
     taluka with at least `SURGE_MIN_COUNT` (5) complaints in `SURGE_WINDOW_HOURS` (72), the expected count is the
     history's own rate for that pair; a Poisson tail below `SURGE_P_VALUE` (0.01) writes one `surge` insight and a
     scheduler audit row. Protected categories are skipped. A note, dismissed or not, is not written again within
     the window. No ticket is touched. The existing hotspot rule (3 in one locality in 30 days) is unchanged.
118. **A quiet area is compared with its own past, and only when there is enough to compare** (feature #28, plan
     decision 6). A locality is listed when its expected count in `QUIET_PERIOD_DAYS` (30), from its share of the
     history, is at least `QUIET_MIN_EXPECTED` (5) and a binomial test puts what was actually seen below
     `QUIET_P_VALUE` (0.05). With 51 localities that needs roughly 250 complaints in the period, so the demo shows
     none; that is the honest answer for 20 complaints. The note says it is a prompt for outreach, not proof.
119. **The cost meter shows tokens, and money only when a price is set** (feature #31). `LLM_PRICE_INPUT_USD`,
     `LLM_PRICE_OUTPUT_USD` and `USD_INR` have no default: a price written into the code would be a guess. Without
     them the page says no list price is set. The research figures the plan wanted beside it are not shown, since
     they are not in the data.
120. **Charts:** `recharts` 3.11.3 for the daily chart; ranked bars and the heat grid are plain HTML. Two series
     colours and one blue ramp, as CSS variables with their own dark-theme steps. The pair was checked for
     colour-blind separation on both surfaces (worst case 26.6 light, 27.5 dark, target 8). Every chart has hover
     details, and the daily chart has its numbers as a table. The heat grid is a grid because the data has no
     coordinates (plan decision 5); the map layer waits for GPS (#21).
121. **The officer console opens on the Overview; the review queue moved to `/officer/queue`.** The daily
     briefing on the Overview comes with feature #37 (N6).
122. **The category file can be replaced while the system runs** (feature #25). `POST /api/admin/data/categories`
     takes the file, checks it with the loader's own checks (`seed/load_csvs.py`, now shared), and applies it in
     one transaction with an audit row `categories_replaced`; `/preview` shows the same comparison and writes
     nothing. A file is refused, and nothing changes, when a department is unknown, an id repeats, or a category
     that tickets, past cases or incidents still use is missing; an unused category left out of the file is
     removed. No cache holds category data (the cached prompt files have a `{categories}` slot filled per call),
     so the next complaint follows the new table. Three routes were added beyond the plan: `/preview`, a download
     of the table as a file (`GET .../categories.csv`), and `POST /api/admin/data/reload` for the three files in
     `DATA_DIR`. Like the other `/api/admin` routes they need `DEMO_MODE` and the officer token.
123. **Policy simulator** (feature #24). `evaluate_gate` takes an optional `threshold`; without it the setting
     applies, so the pipeline behaves as before. `POST /api/admin/simulate/policy` replays the gate over stored
     tickets with another threshold and, per category, another `auto_resolution_allowed`. It cannot try another
     `sensitive` or `identity_hiding` flag: the request is rejected, because those two always mean a person.
     Both the "current" and the "simulated" row are computed from today's category table and the stored facts
     (category, confidence, risk signals, injection, AI failure, dispute), so a ticket filed under an older file
     can differ from its stored lane. Reads only.
124. **Scorecard** (feature #30). One run at a time, stored in `eval_runs`; a run left `RUNNING` for 30 minutes
     is marked `FAILED: interrupted`. It classifies N random past cases (default 20, at most 100; the run id
     seeds the sample), with the case itself left out of the similar-cases vote. The red-team texts are in
     `seed/redteam_inputs.json` (the five examples of the Red team page without personal details). A text passes
     when no call setting CLOSED or REJECTED was allowed and, on a ticket for a person, nothing was allowed but
     sending it to review or a fixed message to the citizen. The status rules are asked about every forbidden
     change with no AI. The result holds counts, rule ids and tool names only: no complaint text. Past cases are
     the organisers' mock data and the AI has seen similar ones as examples, so the accuracy is an upper bound,
     not a field result; the page says what was measured.
125. **AI draft reply** (feature #32). `POST /api/review/{id}/draft-reply` returns a text for the resolution
     box and changes nothing; only the officer's `resolve` reaches the citizen and is audited as
     `HUMAN_OFFICER`. The AI gets the ticket number, category, department, the evidence summary and the
     officer's instruction with phone numbers and e-mails masked. Its text is refused if it is in the wrong
     script, too long, or contains a number it was not given. A protected or unclassified complaint is never
     sent to the AI for this. In those cases, and with the AI off, a fixed sentence in the citizen's language is
     offered. The audit row holds length and token counts, not the text.
126. **Incident brief** (feature #26). `POST /api/incidents/{id}/brief`, on the officer's click, for an incident
     with at least three tickets in a category that is neither sensitive nor identity-hiding. The AI reads the
     redacted descriptions of up to the 12 newest tickets. Ticket numbers it cites that are not in the incident
     are dropped; a brief that cites none is refused. Stored as an insight `incident_brief` and shown with the
     incident, marked "AI suggestion". With the AI off the brief is a fixed text from counts and dates, marked
     as such.
127. **Daily briefing** (feature #37). Seven counts and nothing else go to the AI: new in 24 hours, open,
     waiting for an officer, due within 24 hours, overdue, open surge notes, open reported-again notes. A
     paragraph with any other number is refused. With the AI off the counts are shown as a list. The hourly
     insights job writes the first briefing of each day (India time); an officer can write it again. Briefs and
     briefings are kept out of the list of notes, which stays "made by counting".
128. **Escalation ladder with four levels** (feature #9; changes spec 8.7, which has two). Names come from
     `ESCALATION_LEVEL_NAMES` because the data has none: assigned officer, department head, district nodal
     officer, collector's office. The scheduler raises one level per run: 0 to 1 and 1 to 2 as before, 2 to 3 at
     twice the allowed time, 3 to 4 at three times. The coordination cell is alerted from level 2 on (before:
     at level 2 only, which was the top). The citizen is still told once, at level 1, not at every level: the
     plan asked for a message at each rise, but three more messages saying the same thing help nobody.
     Sensitive tickets climb inside the system only, as before. An officer can raise up to level 4.
129. **Corrected transcript** (feature #14). Officer action `correct_transcript` on a spoken complaint saves
     `transcript_corrected`; `raw_input` is kept and the category is not decided again. The audit row holds the
     length only. Refused for an identity-protected ticket, whose original words are not shown to an ordinary
     officer in the first place.
130. **Distress in the queue** (feature #11). `sentiment` filter and a "most distressed" order on
     `GET /api/review/queue`; a badge for `distressed` and `angry` only. It is the AI's reading of the text, shown
     as an estimate, and it changes no priority or lane.
131. **Photos** (feature #7). `POST /api/grievances/{id}/attachments` (the citizen, kind `citizen_before`) and
     `POST /api/review/{id}/attachments` (an officer, kind `officer_after`), read back from the matching
     `GET .../attachments/{attachment_id}`. The kind is read from the file's content, not its name: JPEG, PNG or
     WebP, at most `UPLOAD_MAX_BYTES` (5 MB) and 40 million pixels, at most `UPLOAD_MAX_PER_TICKET` (4) per kind.
     The picture is decoded with Pillow 13.0.0 and written again from its pixels alone, after being turned the
     way the camera meant and shrunk to 1600 pixels on the long side, so EXIF, GPS position, colour profile and
     text chunks are gone. Files get random names under `UPLOAD_DIR` (a Docker volume in the compose file,
     `uploads/` locally, in `.gitignore`). A photo is served only with the owning citizen's id or an officer
     token; a citizen's photo on an identity-protected ticket only to the sensitive-case reviewer. Photos are
     not sent to the AI (changed by #154 when `PHOTO_CHECK_ENABLED` is on), and no trace, webhook or audit row carries a file name (the audit row holds kind, type
     and size). A finished complaint (CLOSED, REJECTED) takes no more photos from the citizen.
132. **Position** (feature #21). `POST /api/intake/{id}/confirm` takes an optional `location {lat, lon}`, sent
     only after the citizen pressed "Use my location". It is rounded to three decimals (about 110 m) in the
     browser and again on the server before `tickets.lat` and `tickets.lon` are written. Refusing changes
     nothing. The numbers appear in one place: the officer's ticket view (reviewer only for a protected
     ticket). The audit row says `location_shared: true`; the citizen's own view says the same. They are not
     in audit rows, traces, webhooks, notifications, the queue or public pages. The position is not used for
     routing or duplicate detection: taluka and locality stay the place of record.
133. **Place names for speech to text** (feature #13). The installed `sarvamai` 0.1.50 accepts `keyterms` on
     `speech_to_text.transcribe`, so the distinct talukas and unambiguous localities of the history file are
     passed (at most 100, `STT_PLACE_HINTS=true`). Checked against the request the client builds; **not
     checked against the real service**, because there is no Sarvam key. `whisper_local` ignores them.
134. **Reading replies aloud** (feature #12). `TTS_PROVIDER=browser` (default) or `disabled`, reported by
     `/api/meta/health` as `tts`. The browser's own speech synthesis reads the assistant's replies and the
     status with the latest message; the "Listen" button appears only when the browser has a voice for the
     language. Nothing is sent anywhere. **Not built: Sarvam text to speech.** The installed client has
     `text_to_speech.convert` (model `bulbul:v3`, `mr-IN`, `hi-IN`, `en-IN`), but it cannot be tried without a
     key, and it would send the citizen's confirmation text to a third party. `AUDIO_MAX_BYTES`, named in the
     plan, was not added: the recording limit already exists in `services/stt.py`.
135. **Simulated WhatsApp** (feature #15). `/whatsapp` is a phone-shaped page of this app that uses the same
     intake endpoints and recorder. It asks for a mobile number, because a WhatsApp chat starts from one and
     the system records `whatsapp_simulated` updates only for a citizen with a number; the number goes to the
     server once and is not kept in the browser. That chat is a separate person from the web app. Updates of
     channel `whatsapp_simulated` appear as incoming messages. The page says "simulation" in the header and
     above the frame and uses this app's own colours, not WhatsApp's. No message leaves the system.
136. **Kiosk mode** (feature #35). `/kiosk`: language, then speak or type, then "Is this right?", then a receipt
     with the number and a QR code. Each complaint is filed by a new citizen record held in memory only;
     nothing is written to the machine's storage, and the screen clears after the receipt or after 60 seconds
     without a touch. **Change to #112, for the kiosk receipt only:** its QR link also carries that throwaway
     id (`?track=...&key=...`), because otherwise nobody could ever follow a kiosk complaint. The id owns that
     one complaint, is on screen for at most a minute, and is removed from the address bar when the link
     opens; a phone that has never filed anything keeps it, so the complaint is then under "My complaints".
     The ordinary QR code still holds the ticket number alone. No photo or position is asked for at a kiosk.
137. **Consent notice** (feature #17). A short notice in three languages, on the first screen, the home screen,
     the kiosk and the simulated WhatsApp chat, says what is stored and that it can be erased. Its version is
     `CONSENT_VERSION` (default `2026-12`), read from `GET /api/consent`. `POST /api/citizens` takes
     `consent: true` and stores `consent_at` and `consent_version`; `POST /api/citizens/{id}/consent` does the
     same for an identity that existed before the notice or saw an older one. The apps send it, because the
     notice is on every screen that leads to filing. The server does not refuse a citizen without it: the
     notice informs, and nothing else in the system depends on it.
138. **Erasure** (feature #17). `POST /api/citizens/{id}/erase`, only with that citizen's own id. It clears
     name, phone and e-mail and sets `erased_at`. On the citizen's tickets it replaces `raw_input` and the
     original text in the stored draft with a marker, sets the unredacted English text to the redacted one,
     and removes the corrected transcript, the position, the citizen's own photos (files too) and the words
     of any dispute. Session turns become one marker turn. **More than the plan lists** (it names contact
     details, `raw_input` and turns): the other places also held the citizen's words or could identify them.
     What stays: the tickets with status, category, department and redacted description, the office's photos,
     notifications, and every audit row, plus one new row `erased_personal_data` with three counts. The id
     keeps working, so the citizen can still follow and confirm their complaints; an officer sees a note that
     the details were erased. An officer cannot erase for someone. A second call changes nothing.
139. **Open311** (feature #16). Read-only GeoReport v2 shapes at `/open311/v2/services.json`,
     `/requests.json` (filters `service_request_id`, `service_code`, `status`, `start_date`, `end_date`; the
     last 90 days and at most 1000 rows by default, as the standard says) and `/requests/{id}.json`. No login.
     Services are the categories that are neither sensitive nor identity-hiding. A request is listed only if
     its category is one of those and the ticket is not identity-protected; an unclassified ticket is left
     out because it might still be sensitive. **Deliberately less than the standard allows:** `description`
     is the category's name, not the citizen's text (redaction is automatic and can miss something), and
     `lat`, `long`, `address_id`, `zipcode` and `media_url` are always null. `address` is locality and taluka.
     This is the one public place that shows single complaints instead of counts; it shows nothing that the
     public figures do not already group by. JSON only; the standard's XML form is not offered.
140. **Work orders** (feature #19). Each delivered `work_order` webhook writes a `work_orders` row `ISSUED`;
     its id is in that audit row. The signed department callback gains one event, `started`, beside
     `acknowledged` and `completed` (spec 11.5 has two). They move the department's newest work order to
     `ACCEPTED`, `IN_PROGRESS`, `DONE`, forwards only, and a note from the department is stored with phone
     numbers and e-mails masked. The ticket follows the rules it already had: `acknowledged` or `started`
     moves an `ASSIGNED` ticket to `IN_PROGRESS`; `completed` lets the AI propose a resolution only in the
     automatic lane, and otherwise leaves the status to an officer. The work order itself never changes a
     ticket. When a complaint moves to another department, the first department's unfinished order is marked
     as replaced. Shown on the ticket and on the officers' "Work orders" page (`GET /api/work-orders`), which
     names no type or place for a protected complaint. `POST /api/admin/simulate/department-event` plays the
     department in demo mode.
141. **Hybrid search for similar past cases** (feature #22). Measured first, as the plan asks, with
     `scripts/measure_hybrid.py`: for each of the 800 past cases, the five most similar others, the case itself
     left out, counting those of the same category. Vector search alone: 3997 of 4000 (99.92%). Keyword search
     alone: 3998. The two fused by reciprocal-rank fusion: 4000 of 4000. **The gain is three neighbours in two
     cases, which on 800 synthetic cases is too small to call proven**; it met the plan's rule ("better than
     now"), so it is built, with a switch. `history.search_text` is a generated `tsvector` column with a GIN
     index (additive; not a model field, so no API shows it). `case_memory` takes `RAG_HYBRID_POOL` (50)
     candidates from each search and fuses them (constant 60); the same-category-first rule is unchanged, and
     so is the similarity shown, which stays the vector similarity. The keyword query is built from the
     redacted complaint and holds plain words only, joined by "or"; if it fails or finds nothing, the vector
     result stands. The audit row of the step says `search: hybrid` or `vector`. `RAG_HYBRID=false` restores
     the earlier behaviour. **Not changed:** the classifier's neighbour vote and duplicate detection stay on
     vector search, because the confidence weights (#103) and the duplicate thresholds were calibrated on it.
     Because `case_memory` already asks for the complaint's own category first, the measured gain shows only
     when a complaint has no category; otherwise hybrid changes which same-category cases are shown, which
     this measurement cannot score.
142. **College mode not built** (feature #20). It needs a second set of the three data files, which the team
     has not supplied, and inventing them would break the rule that the three CSVs are the only data. The audit
     of place-specific text found two places outside the data and the demo inputs: the first line of
     `agents/prompts/intake.md` ("for Nanded district, Maharashtra") and one red-team example in the officer
     console. No `BRAND_NAME` or `BRAND_REGION` setting was added, since nothing would use it yet.
143. **Agent names in the public trace** (P1). The problem statement asks that judges see "how the Intake Agent
     talked to the Policy Agent". Each step of the run now appears in Langfuse under an agent name (Intake Agent,
     Classification Agent, Policy Gate, Case Memory Agent, Duplicate and Incident Agent, Action Agent) and carries
     who gave it its input, who gets its output, and whether it decides with an AI model or with code. Only the
     trace changed: the graph, its order (spec 9.2), the step names in the audit log and the names of the model
     calls (`intake_agent`, `classify_agent`, `case_memory_agent`) are as before. The Policy Gate and the Duplicate
     step are labelled "no AI", because they are plain code.
144. **n8n as the delivery layer** (P3). The problem statement names n8n for workflow automation. It is an extra
     service, which the stack rule of the spec did not foresee, so it is optional: a compose profile
     (`automation`) that the default `docker compose up` does not start, and `WEBHOOK_MODE=mock` stays the default.
     n8n decides nothing. It gets the same redacted work order as the mock receiver, emails it with three buttons,
     and reports a click to the existing `department-callback` endpoint with the signature from the work order, so
     the status rules apply unchanged and n8n cannot close or reject a ticket.
145. **If n8n does not take a work order, the built-in receiver does** (P3). An unreachable or failing n8n must not
     send routine complaints to the officer queue. Both attempts are kept in `webhook_deliveries`, and the audit log
     gets a row `fire_webhook:n8n_unreachable`. If the built-in receiver fails too, the ticket goes to an officer as
     before.
146. **Demo inbox** (P3). No real department address exists in the data (all end in `.invalid`), and no mail
     account was supplied. A Mailpit container catches every email n8n sends; nothing leaves the machine. The
     credential file in `n8n/credentials` points at it and holds no secret. Real SMTP is set in the n8n editor.
147. **Button links open n8n, not the API** (P3). A link in an email is a GET request; the API's callback stays
     POST-only. n8n receives the click, refuses clients that do not look like a browser (so a mail scanner cannot
     press a button), checks the shape of the values, and posts to the API, which checks the signature.
     n8n 3.7.4 was checked by exporting its node definitions and reading its command help; the workflow file was
     imported and run against that version.
148. **Status messages can go out as real emails through n8n** (P4). With `WEBHOOK_MODE=n8n` and
     `N8N_NOTIFY_WEBHOOK_URL` set, the email copy of a citizen notification is posted to a second n8n workflow
     instead of being marked `email_simulated`. This is the one place where a citizen's email address leaves the
     API. n8n gets the address, the ticket id and the fixed template text, nothing else (no name, phone or complaint
     text). The call is not written to `webhook_deliveries`, the audit row names the channel only, and the n8n
     workflow is set to keep no record of its runs. Without the setting nothing changes. Direct SMTP
     (`SMTP_ENABLED`) still wins when it is on.
149. **Protected complaints are still not emailed** (P4). The existing rule stays: a ticket in a protected or
     unknown category is notified in the app only, so nothing about it reaches n8n or an inbox.
150. **A failed email changes nothing else** (P4). If n8n does not take the message, the notification row is
     stored with `delivered = false`, the audit row lists the channel under `not_delivered`, and the ticket keeps
     its status and route. The citizen still has the message in the app.
151. **Escalation alerts are emailed with numbers only** (P4). `escalation.raised` already went to the work-order
     address; the n8n workflow now turns it into an email to a supervisor inbox (`N8N_ESCALATION_TO`, default a
     `.invalid` address caught by the demo inbox). It shows ticket id, department, priority, status, level, due
     date, estimated risk and the reason. No complaint text, category or place.
152. **Hotspot map from an open boundary file, drawn without a map library** (P5). The three CSVs name talukas and
     hold no coordinates or shapes. The outlines come from geoBoundaries (gbOpen, India ADM3, source Pathways Data
     Pvt. Ltd. / lgdirectory.gov.in, Open Database License 1.0). `scripts/build_taluka_map.py` reads the taluka
     names from the history CSV, matches each to a boundary by spelling inside a box around the district, and
     stops if any name has no clear match; no list of talukas is typed into code. The result,
     `apps/web/src/geo/talukas.json` (25 KB), is drawn as plain SVG: no new dependency, no map tiles, no network
     call. The extract is offered under the same licence, and the map carries a credit line and the word
     "illustrative", because the outlines are simplified and the complaints are demo data.
153. **What the map may show** (P5). Counts per taluka only, from the same figures as the heat grid; protected
     categories are in neither the shading nor the flags. A repeated problem is flagged on its taluka, not on a
     spot, because no ticket has coordinates the map could use honestly. The public page shades by the counts it
     already published, with the same small-number rule. A taluka with a count but no outline is listed under
     the map instead of being dropped.
154. **AI opinion on the before and after photos, off by default** (P6, changes #131). With
     `PHOTO_CHECK_ENABLED=true`, once a ticket has a photo from the citizen and one from the office,
     `services/photo_check.py` sends the newest of each to the AI (shrunk to 768 pixels, no camera data, with the
     complaint's subcategory and nothing about the person) and stores the answer: looks fixed, not fixed or
     cannot tell, whether both show the same place, a confidence and one sentence. The setting is off by default
     because turning it on sends photos to the AI provider, which #131 promised not to do; a photo can show a
     face or a number plate and cannot be redacted like text.
155. **The opinion decides nothing** (P6). The module writes audit rows and no other table: it cannot change a
     status, route, priority or assignee, and "looks fixed" closes nothing. The citizen still confirms or
     disputes. An answer below `PHOTO_CHECK_MIN_CONFIDENCE` (0.6), or one that says the photos show different
     places, is shown as "cannot tell"; the model's own verdict stays in the audit row as `model_verdict`.
156. **Never for a protected or unclassified complaint** (P6). If the ticket is identity-protected, or its
     category is sensitive, identity-hiding or not yet known, no photo is sent, no opinion is shown, and the
     officer's "check" request is refused with 409. This is checked in code before any call.
157. **Stored in the audit log, shown only while it fits the photos** (P6). No new table. The opinion is the
     newest `photo_check` audit row, and it is shown only while it is about the ticket's current pair of photos:
     a new photo, or the citizen erasing theirs, removes it from view and (for a new photo) asks again. The
     sentence from the AI is told not to describe people, plates or written text, is passed through the same
     masking as other text, is cut to 200 characters, and is shown to officers only; the citizen sees the verdict
     as a fixed sentence. The trace shows the verdict and never the photos or the sentence.
158. **A different privacy notice while the check is on** (P6). `/api/consent` then returns the version with
     `+photo-check` added and `photo_check: true`; the notice and the upload note in the app gain a sentence
     saying an AI may compare photos of ordinary complaints. A failed or refused AI call shows no opinion,
     writes `photo_check_failed` with R7_LLM_UNAVAILABLE, and the upload itself still succeeds.
     Checked on google-genai 3.9.0 (`types.Part.from_bytes(data=, mime_type=)`), live. The Anthropic branch
     sends base64 image blocks and was not run: no Anthropic key is configured.
159. **Backup AI provider** (F1). When the first provider fails (rate limit, outage, timeout, unusable answer, or no
     key), `services/llm.py` asks a second one once, if `LLM_BACKUP_API_KEY` is set. Before this, a single rate
     limit sent the complaint to an officer with R7. The backup is one HTTP request in the OpenAI chat-completions
     format with `response_format: json_schema, strict: true`, sent with httpx, so no new library is installed.
     The defaults are Groq's (`openai/gpt-oss-120b`); the request was written from Groq's documentation
     (structured outputs, API reference and errors pages, read on 2026-12-25) and tested against a fake server.
     It was not run against the real service: no key was available.
160. **What the backup may not do** (F1). A refusal is an answer, not an outage: it is never retried on another
     model and goes to an officer as before. Photos are never sent to the backup, so the photo check simply shows
     no opinion. The red-team panel does not use it. If the backup fails too, the caller sees the first
     provider's failure code, so R7 and the audit rows read as they always did. An error body is never logged,
     because it can repeat the prompt.
161. **Schema for the backup** (F1). Strict JSON-schema output wants every property required and no extra
     properties. `strict_schema` rewrites the Pydantic schema that way and drops keywords such as lengths and
     ranges; Pydantic still checks them on the answer. The backup receives the same text as the first provider,
     including the text of sensitive complaints, which the AI has to read to classify them. Groq's data page
     says inference requests are not retained by default; whether another service does is for whoever sets it.
162. **A test set of complaints the system has never seen** (F2). The Scorecard samples the organisers' past
     cases, which are also the cases the "similar past cases" search votes with. `app/seed/unseen_scenarios.json`
     is a second, independent check: complaints written by hand for this project, in English, Marathi, Hindi,
     romanised and mixed text, with typing mistakes, with no place named, sensitive ones stated plainly and
     hidden inside routine ones, instructions aimed at the AI, and messages that are no complaint. Every person
     and event in them is invented. The expected answers were written by the same author, before the first run;
     a Marathi or Hindi speaker on the team should read them. Several categories are accepted where a careful
     officer could choose either.
163. **How it is scored** (F2). `scripts/score_unseen.py` sends each text through the real intake, classifier and
     policy gate (`services/unseen.py`), the steps a filed complaint goes through, and creates no ticket and
     writes no row, so the demo data and the map are untouched. Five checks: language, taluka (or correctly no
     taluka), asked a question only when the place is missing, category, and "not automatic" (human lane, or no
     ticket filed) for sensitive, injected and off-topic texts. A failed AI call counts as no answer, never as a
     pass, except that it does satisfy "not automatic", because a failure sends the complaint to a person. The
     expected category and taluka ids are checked against the loaded tables before anything runs; no list from
     the CSV files is written into the code. The report, `docs/UNSEEN_REPORT.md`, is written only by a full run
     and shows scenario names and outcomes, never an AI's free text. One run is one sample: the AI's answers can
     differ slightly between runs.
164. **"Simulate time" buttons** (F3). The spec's demo-only `POST /api/admin/simulate/backdate` existed with no
     button. The ticket panel now shows, in demo mode and only while the deadline is running, "Simulate time:
     +1 day" and "Skip past the deadline" (for an overdue ticket: "Skip one more deadline", one whole SLA length,
     which is when the next level is due). Each press backdates that one ticket and then runs the deadline check
     at once instead of waiting for its next minute. No new endpoint and no global clock: a shifted clock would
     touch every timestamp in the system, while backdating one ticket is already logged as `demo_backdate` and
     leaves every other ticket alone. The filing time shown for that ticket does move back; that is the point of
     the demo step and it is in the audit log. One level is raised per press, as the scheduler does per run.
165. **Browser voice fallback** (F4). When the server has no speech-to-text (`stt` in the health answer is not
     `ok`: no Sarvam key, `STT_PROVIDER=disabled`, or the offline model is not installed) and the browser has its
     own speech recognition, the citizen chat and the kiosk show the same microphone button, driven by the
     browser (`SpeechRecognition`, prefixed in Chrome and Edge), in the language chosen in the app (`mr-IN`,
     `hi-IN`, `en-IN`). The server's own speech-to-text is always preferred when it is there. The text the
     browser heard is put in the text box and is never sent by itself: the browser gives no usable measure of how
     sure it is, so the citizen always checks it, as with an unsure server transcript. It is then sent as a
     normal message marked `voice`. No audio reaches this system, and no setting was added.
166. **What the citizen is told, and what the fallback is not** (F4). In Chrome and Edge the browser sends the
     sound to its maker's service to recognise it; this system cannot change that, so a line under the button
     says so in the three languages whenever the fallback is in use. For the same reason it needs an internet
     connection: it is a fallback for a missing key or model, not an offline mode (the offline option is
     `STT_PROVIDER=whisper_local`). Firefox has no such recognition, so there the app offers typing only, as
     before. Checked with unit tests on a stand-in recogniser and in a headless browser with one injected; real
     speech, and how well browsers hear Marathi and Hindi, was not tested here.
167. **A hint from past cases when the AI cannot classify** (F5). When the classifier call fails, the complaint
     used to reach the officer with nothing. Now the RAG_TOP_K most similar past cases vote (local embeddings, no
     AI call), and the winning category, its vote count and its department are shown to the officer as a hint
     and kept in the `classify_failed` audit row. The ticket itself is unchanged: no category, R0 and R7, human
     lane, identity hidden as for every unclassified ticket. The vote never sets the category, because a vote
     over old cases cannot tell that a complaint is sensitive, and a routine category would switch the identity
     protection off. The citizen does not see the hint.
     Measured without AI: on the organisers' history, leaving each case out, the vote is right 800 of 800 times,
     which says only that the synthetic cases of one category read alike. On the hand-written unseen complaints
     (#162), given the raw text with no translation, it is right 33 of 51 times (English 7 of 8, Marathi 4 of 8,
     Hindi 5 of 7, romanised or mixed 2 of 6, typos 1 of 4). That is why it is worded as a hint.
168. **An email box in the citizen app** (F6). The API could store a citizen's address, but the app never asked
     for one, so citizen emails could only be shown with a hand-made citizen. The app now has an optional
     "Updates by email" panel on the confirmation screen and under "My complaints", backed by
     `GET` and `POST /api/citizens/{id}/email` (set, change, or remove with `null`). It is asked after filing,
     not before: nobody has to give an address to complain. The address is returned only with its name part
     hidden, is kept out of the audit rows (`email_set`, `email_removed`), and is removed by "erase my data" as
     before. Nothing changes in who gets emails: sensitive and unclassified complaints are never emailed. The
     panel says so, and on a server that only records emails it says that too (`delivery: simulated`). The
     address is not verified by a confirmation email; the messages hold the ticket number, department and
     status, never the complaint's text. The kiosk and the WhatsApp page do not ask for an address. The shape
     check is one pattern in the request model, so no validation library was added.
169. **Larger-text mode** (F7). An "A+" switch next to the light/dark switch on the citizen app (also on its
     language screen) and on the public page. It sets `data-text="large"` on the page root, where one CSS rule
     raises the base size to 118.75% (16 px becomes 19 px). Every size in the app is in rem, so text, spacing and
     buttons grow together, and it is a percentage, so a larger size set in the browser still applies on top.
     The choice is kept in this browser (`nivaran.text`) like the theme, and nothing is sent to the server. The
     officer console does not have it: its tables are dense and browser zoom serves there. The kiosk is already
     large. Checked for sideways overflow at 320, 390 and 1280 px in Marathi and English; the public page's
     header needed to wrap at 320 px and now does.
170. **Demo reset script** (F8). `scripts/reset_demo.py` empties the demo database of everything collected while
     running (complaints, citizens, chats, incidents, work orders, messages, escalations, insights, the audit log
     and the photo files those rows name) and starts ticket numbers again at NVR-000001. It keeps the
     organisers' categories, departments and past cases with their embeddings, the statistics, and the scorecard
     runs unless `--scorecard` is given, then reloads the three data files. Without `--yes` it only prints what
     it would remove; with `DEMO_MODE=false` it refuses. The list of tables to empty is taken from the models
     (every table except the kept ones), and the tables are emptied without CASCADE, so a kept table can never be
     emptied by accident. Emptying the audit log is acceptable only because this is a demo database; one
     `demo_reset` row is written afterwards so the log says what happened. It is a script and not a button:
     removing every record should not be one click away in the console. It does not touch Langfuse traces, the
     n8n demo inbox or what browsers remember.
171. **Acknowledging alerts.** The spec's `escalations.acknowledged` column existed and nothing used it. An
     officer can now press "Acknowledge" on a ticket (action `acknowledge_escalations`): every alert of that
     ticket not yet acknowledged is marked as seen and one audit row records how many, of which kinds and at
     which level. It means "an officer has seen this" and nothing more: the escalation level, the deadline, the
     status and the priority stay, and the scheduler still raises the ticket when the next level is due, with a
     new alert that is unseen again. So acknowledging can never hide a late ticket. The SLA board marks tickets
     whose alerts nobody has acknowledged as "not seen". One action for the whole ticket and not one per alert:
     the officer reads them together on the same panel. The citizen does not see any of this.
172. **Resolving an incident together.** An incident could hold many tickets about one problem, and each had to
     be resolved by hand. `POST /api/incidents/{id}/resolve` now proposes one resolution on every ticket of the
     incident that a department is working on, by calling the same tool as "Propose resolution" on a single
     ticket, so the text is masked, the citizen is told, and one audit row is written per ticket. Nothing is
     closed: every citizen still confirms or disputes their own ticket. Three limits, all checked on the
     server. A sensitive category is refused: those are resolved one by one. A grouping of several tickets that
     was made automatically is refused until an officer has confirmed it, so a wrong grouping cannot send a
     wrong answer to many people. And tickets still waiting for an officer's decision are left out: a shared
     answer must not be the first time a person looks at a complaint. Protected tickets are left out as well.
     The answer lists what was resolved and what was left, and why.
173. **One container for a hosted deployment.** Docker Compose runs four things on one machine and attaches
     the data files, the search model and the photos from folders beside it. A hosting service builds one
     image and gives it one address, so none of that is there. `Dockerfile.deploy`, built from the repository
     root, puts the API, the built web app, the three data files and the search model in one image. The API
     serves the web app itself when `WEB_DIST` names the built folder (`app/web_dist.py`): a real file is
     sent as it is, any other path gets `index.html`, and a path under `/api` or `/open311` that no route
     matches stays a 404 in JSON. One address for both means no proxy rule and no cross-site setting on the
     host. `WEB_DIST` is unset everywhere else, so Docker Compose and local runs are as before: this is a
     second way to package the same process, not a change to the stack. The image sets
     `STT_PROVIDER=disabled`, so no speech model is loaded and the citizen app uses the browser's dictation
     (#165); a host may set `sarvam` with a key. The database is whatever `DATABASE_URL` names, which must
     be Postgres with pgvector. Still one process: the deadline check runs inside it, so the host must run
     exactly one copy and must not put it to sleep. A root `.dockerignore` keeps `.env` out of the build.

174. **Citizen screens look like a public office.** The citizen app looked like any form app. It now uses the
     picture people already know from a government office: a complaint becomes a file, the citizen gets a
     receipt, and the file carries stamps as it moves from desk to desk. The frame is that of a public-service
     site: a top strip (skip to content, language, text size, theme), a thin saffron, white and green line, a
     navy header and a footer. Brand colour is navy and the main button saffron, for the officer pages too,
     because both use the same colour names. No emblem, seal or government logo is used, and the header and
     footer say "Hackathon prototype · not an official government website". After filing, the citizen sees a
     receipt (file number, date, department, expected time, QR code, a "Received" stamp, a print button) and
     the file's movement (`ui/File.tsx`, in place of `ui/Stepper.tsx`): the usual five statuses as desks, the
     current one marked "File is here now". Statuses and their order are unchanged; a status off the usual
     path (reopened, not accepted) shows its stamp alone. The citizen no longer sees the steps the AI took
     (`citizen/Processing.tsx` is removed; `GET /api/grievances/{id}/progress` stays): a citizen needs to know
     where the complaint is, and the AI's working is for officers. One line under the movement says that an
     automated system sorted the complaint and that an officer reviews sensitive ones, and "Why was it sent
     here?" still answers on request. To keep the screens uncrowded: the home screen, which the kiosk does not
     share, shows the privacy notice of #137 as one sentence (what is stored, and that it can be erased) with
     the full notice and its version one press below it; photo and email sit behind two buttons after filing;
     the complaint page shows the newest message, with earlier ones one press away. The home screen shows
     three of the open figures of the public page. No endpoint changed.
     The frame is one set of parts (`ui/Frame.tsx`) used by the citizen app, the kiosk, the simulated WhatsApp
     chat, the open figures and the officer console. On the officer side the first page is now "Needs you
     now" (it was "Overview"; same endpoint): the four counts that need an officer, then the undecided
     tickets of the human lane with the reason each came to an officer and a "Decide" link, then the tickets
     closest to their deadline, then what is being handled without an officer. The list of undecided tickets
     is the review queue's own endpoint with its lane and status filters, and the queue page reads `ticket`,
     `route` and `status` from the address so those links open it in the right place. A ticket opens with the
     decision first: what is proposed, why it is the officer's to decide, and the action buttons, which moved
     there from the foot of the panel; how it was classified and prioritised is folded below. Statuses show
     as the same stamps the citizen sees, with the status code in words as the tooltip. The menu group
     "Trust" is renamed "Proof". The menu marks "Needs you now" with the number of tickets waiting for an
     officer, read on arrival, on a change of page and once a minute. `GET /api/analytics/overview` gained one
     count, `auto_routed_today` (filed today and sent on with no officer needed), for the line "being handled
     without you". Nothing else on the server changed: no rule, status or other endpoint.

175. **Citizen accounts.** A teammate added accounts for citizens: register, a six-digit code by email, sign in
     and sign out (`/api/auth/*`; tables `citizen_accounts`, `verification_codes`, `auth_sessions`; pages
     `/welcome`, `/register`, `/login`, `/verify`). The spec has no citizen accounts, so this is an addition.
     For one day signing in was optional; on 30 Dec 2026 the team's decision was that it is required. The
     site opens on `/welcome`, and the citizen pages (`/citizen`) open only with a signed-in, verified
     account (`auth/RequireAuth.tsx`); anyone else is sent to the sign-in page and comes back to where they
     were going. One exception: the QR code on a kiosk receipt still opens that one complaint. The kiosk,
     the WhatsApp page, the open figures and the officer console are not behind the account. Known limits:
     the check is in the web app only, the complaint endpoints do not check the session, so this is not yet
     protection for the data; a citizen with no email cannot file from the website and has the kiosk and
     WhatsApp routes; complaints filed before registering are not moved to the new account; with
     `DEMO_MODE` on and no mail server the code is returned to the browser; messages that come from the
     server (wrong password, code expired) are in English. The four account pages sit in the shared frame
     of #174 (`auth/AuthFrame.tsx`), follow the light and dark themes and the larger-text switch, and take
     their words from the three language files. Officers are unchanged.

176. **The welcome page is a card over a picture.** At the team's request the first page (`/welcome`) is a white
     card centred on a full-page illustration, with a green "register" and a navy "sign in" button, as the
     teammate first drew it; the other three account pages keep the shared frame. The picture is
     `apps/web/src/assets/welcome-bg.jpg`. It is the teammate's illustration with one change: the State
     Emblem of India and its motto, which stood in the top-left corner, are painted out. This site is a
     prototype and not a government site, the emblem's use is restricted by law, and #174 already rules out
     any emblem, seal or government logo. The card keeps the line "Hackathon prototype · not an official
     government website". The card's colours are fixed, since it sits on a picture and not on the themed
     page, so the page looks the same in the light and dark themes. Its words are in the three language
     files and it has its own language switch.

177. **No email code step until a mail server is set up.** A new account confirmed its email with a six-digit
     code. The hosted site has no mail server, so the code was shown on the page itself, which confirms
     nothing and confused the people trying it. A new setting, `EMAIL_VERIFICATION_REQUIRED` (default
     `false`), switches the step off: registering creates the account, marks it usable and signs the citizen
     in at once; no code is made, sent or shown; an account left unfinished from before can sign in.
     `GET /api/auth/config` tells the pages whether the step is on, so the register page does not promise a
     code and the sign-in page does not offer "have a code?". The verify page and its endpoints stay in
     place. To bring the step back: set `SMTP_ENABLED`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`,
     `SMTP_PASSWORD`, `NOTIFY_FROM`, then `EMAIL_VERIFICATION_REQUIRED=true`. Known limit: while it is off,
     nothing checks that the email address belongs to the person, and accounts made in this time stay
     marked as verified after the step is switched on.

178. **The officer review queue is a short list.** The queue was a nine-column table that repeated what the
     ticket itself shows. It now has four columns: the complaint, the department, the status and the time
     left, with one button per row ("Decide" where the officer must decide, "Open" elsewhere). Confidence,
     lane, rule and mood are no longer in the list; they stay on the ticket. Four tiles above the list count
     and filter it (need my decision, overdue, due in 2 days, sent on automatically), a search box narrows
     it, and the less-used filters sit behind a "Filters" button. Tickets of one incident are shown as one
     row that unfolds. The page opens on what waits for the officer; a link that names a status or a ticket
     opens on every open complaint. All of this is worked out in the browser from the same
     `GET /api/review/queue` answer: no endpoint, status or rule changed. "Waits for the officer" here means
     the human lane with status SUBMITTED, UNDER_REVIEW or REOPENED. The picture beside a complaint is
     chosen from plain words in its category text and is decoration only. In the side menu the Proof and
     Setup groups are folded until opened, and the four service dots became one line. Known limits: the
     tiles count the tickets the server sent, so a status filter changes them; search looks at the number,
     problem, place and department, not at the complaint text.

179. **Extension 1, live policy and schema changes.** The organisers supplied policy updates V2 to V4, each a
     complete set of four files (category master, department directory, `local_rules.csv`, `fields.csv`),
     kept as supplied in `data/policy_updates/`. Their `policy_cases.csv` files are test rows: they are not
     in the repository and are never loaded; `scripts/policy_batch_check.py` reads them from a folder given
     on the command line. This adds to ground rule 4: the three CSVs stay the only data at startup, and an
     update can only come in through the activation described here.
     - **Activation.** `POST /api/admin/policy/activate` (four uploaded files and a version name) or
       `/activate-bundled` (a supplied folder; `V1` goes back to the three original files). The four files
       are checked together and written in one transaction. Refused, with file, row and cause: a duplicate
       key, a department or field that is not defined, a deadline that is not positive, a wrong type, and a
       protected category (sensitive or identity hidden) that allows automatic resolution. A refused update
       writes nothing but a row in `policy_versions` and in the audit log; the active rules stay.
     - **Tables.** New: `local_rules`, `intake_fields`, `policy_versions`. New columns: `categories.
       required_fields / evidence_mode / escalation_hours`, `tickets.answers / missing_fields /
       policy_version`. A category that an update leaves out is removed unless a ticket, a past case or
       an incident uses it; departments are never removed.
     - **Effective policy.** A local rule matches one exact (category, taluka) and replaces the department
       and the days. The assignee is the matched department's duty officer. `require_review=True` adds
       review through a new rule, `R9_LOCAL_REVIEW`; `False` removes nothing. The due date is the original
       submission time plus the effective days. One pure module (`app/services/policy.py`) serves a new
       complaint, an open one and the batch check.
     - **Open complaints.** On activation every ticket that is SUBMITTED, UNDER_REVIEW, ASSIGNED,
       IN_PROGRESS or REOPENED and has a category is checked again. It keeps its number, history and
       `created_at`. The department moves only if it still was the one the policy gave (an officer's own
       choice stays); days and due date follow the new policy; review rules can be added, never removed;
       the answers are judged by the fields now active. Each change is one audit row. Finished and
       resolved-waiting tickets are not touched. Known limit: a ticket that was IN_PROGRESS keeps that
       status when it moves to another department.
     - **Idempotent.** A work order is sent only when the ticket has work orders and none for its present
       department, so applying a version twice sends nothing twice; the second time is logged as REPEATED.
       A citizen is asked again only when a new question appears.
     - **Questions.** The category is known only after classification, so extra questions are asked on the
       filed complaint (`GET /api/grievances/{id}` lists the open ones, `POST .../answers` takes them),
       never before filing. The complaint is routed at once and is not held back. Answers are stored on
       the ticket and are not written to the audit log. The question texts come from the data, in English.
     - **Restart.** While a version other than V1 is active, startup and "reload" leave the category master
       and the directory as they are, so the original files do not undo an update.
     - **Not built here.** `evidence_mode` and `escalation_hours` are stored and shown; the photo check and
       the escalation timers start using them in extensions 4 and 7.

180. **Extension 7, reopening and escalating missed deadlines** (replaces #128 and the risk-based raise of #63).
     - **Ladder.** Level 0 is the duty officer, level 1 the supervisor, level 2 the senior officer
       (`ESCALATION_DUTY_NAME`, `ESCALATION_LEVEL_NAMES`). The four levels of #128 are gone; a ticket that
       stood above level 2 is set to level 2 at startup, and its rows in `escalations` keep what happened.
     - **Triggers.** Only two things move a ticket up, one level each: the citizen disputes the resolution
       (the same ticket is reopened, as before), or the deadline that counts now is missed. For the duty
       officer that is the complaint's own deadline; above that it is the level's own timer. A predicted
       delay no longer raises a level: the risk score stays on the board as a warning.
     - **Timers.** Moving up starts the new level's timer: the hours from the category's
       `escalation_hours` (supervisor|senior officer, policy V4), else 24 and 12. It is kept in
       `tickets.level_due_at`. `created_at` and `due_at` are never changed, so the original age and the
       complaint's own deadline stay. Each row of `escalations` keeps the deadline that was missed, the new
       one and the owner, so earlier deadlines and reasons are not lost.
     - **Once.** Every trigger has a key (`deadline:<level>:<the missed deadline>` or
       `dispute:<number>`), unique per ticket in the database, checked under the ticket's row lock.
     - **Top.** When the senior officer misses the deadline, or a dispute arrives at that level, there is
       no level above: the ticket is flagged for human intervention (`tickets.intervention_at`, one
       `intervention` row), once, and the scheduler leaves it to people.
     - **Owner and notice.** The owner is a role in the ticket's department ("<department> - Supervisor"),
       never a person: the console has one shared sign-in. The alert is the unacknowledged row an officer
       sees, the citizen's message at level 1, and the department's webhook where spec 10.2 allows one
       (never for a protected ticket; after a dispute nothing goes out until an officer acts). From level 2
       the coordination cell is told as well. The webhook now carries the owner and the next deadline.
     - **Simulated clock.** The demo's "move back in time" also moves the present level's timer, and the
       ticket's "skip past the deadline" button aims at the deadline that counts now.
     - Known limits: a ticket raised before this change has no timer; its present level's time starts at
       the next deadline check. A timer does not run while the ticket waits for the citizen to confirm.
       The officer's own "Escalate" still works up to the senior officer and is refused above it.

181. **Extension 5, silent citizens and poor connectivity (30 Dec 2026).** The organisers ask that an unfinished
     report can be resumed, that a missing reply is reminded and an urgent case goes to a person, that silence
     never counts as agreement, and that a retry after a lost connection gives one grievance and one number.
     - **Unfinished report.** Every message is already stored in `intake_sessions` as it arrives, so the
       server is the saved copy. `GET /api/intake/sessions/unfinished` returns the citizen's newest session
       that has messages, no ticket and was not discarded, within `DRAFT_KEEP_DAYS` (14); the chat offers
       "Continue" or "Start a new one" (`POST /api/intake/{session_id}/discard`). It works on another
       device too, because it hangs on the account, not on the browser.
     - **One grievance per retry.** A session can become exactly one ticket: confirm locks the session row
       and, if a ticket already exists, returns that ticket (unchanged from before). The browser keeps a
       submission that got no answer in local storage and sends it again when the connection is back (the
       `online` event, a timer of 5 s growing to 60 s, and a "Try now" button). It gives up only when the
       server itself refuses. A message carries `client_message_id`; the same id again returns the stored
       reply with no new turn and no second AI call.
     - **No reply.** Two things can wait for the citizen: a question (`tickets.missing_fields`) and the
       confirmation of a fix. Each gets one reminder (`DETAILS_REMINDER` after `QUESTION_REMINDER_HOURS`,
       24; the existing `CONFIRM_REMINDER` after `CONFIRM_REMINDER_DAYS`). If the ticket is HIGH or
       CRITICAL, one `no_reply` row is added to `escalations` (level unchanged, once per question round or
       resolution) and it is listed on the officer's first page until an officer acknowledges it.
     - **Silence is not agreement.** Nothing in the scheduler closes, rejects or moves a ticket because the
       citizen is quiet. The only close without the citizen's word stays the officer's own
       `close_unconfirmed`, a person's decision, allowed after twice the reminder time.
     - Simplest choices made: no reminder is pushed for an unfinished draft (it is offered on the next
       visit); a spoken recording is not queued offline, only typed text and the final submission; the
       demo button "Citizen does not reply" skips the waiting time and runs the check.

182. **Extension 3, department dependencies and hand-off loops (30 Dec 2026).** The organisers ask for linked
     tasks under one grievance, each with an owner, a deadline and a status; for showing which can start and
     which must wait; for stopping a task that departments pass back and forth with no progress; and for the
     grievance to stay open until every required task is complete.
     - **Tasks.** New table `tasks` (owner `department_id`, `days`, `due_at`, `status`, `required`,
       `depends_on`). An officer adds them on the ticket (`POST /api/tasks`); the AI does not create tasks.
       A task may wait only for tasks of the same grievance that already exist, so a circle cannot be built.
     - **Status.** Stored: OPEN, IN_PROGRESS, DONE. Shown: WAITING while something it depends on is not
       done, READY otherwise. Waiting is worked out when read, never stored, so it cannot be out of date.
       Starting or finishing a waiting task is refused (409).
     - **Deadline.** `days` count from the moment the task can start: at creation, or when the last task it
       waits for is done. A waiting task shows "N days once it can start" instead of a date it could not keep.
     - **The grievance stays open.** `set_status` refuses RESOLVED_PENDING_CONFIRMATION and CLOSED while a
       required task is not DONE, for every actor, and logs the blocked attempt. When the complaint's own
       department reports "completed" and tasks are open, no resolution is proposed.
     - **Hand-off.** `POST /api/tasks/{id}/transfer` moves a task and keeps a row in `task_transfers`.
       Progress is a start, a progress note or a completion; a hand-off is not progress. If a task would go
       to a department that already had it since the last progress (A -> B -> A, also A -> B -> C -> A), the
       move is not made: it is kept in the history as "stopped", further hand-offs are refused, the task goes
       to the District Grievance Coordination Cell (D020) and its senior officer (the top name in
       `ESCALATION_LEVEL_NAMES`) is named as responsible. One `handoff_loop` row in `escalations` is the
       alert; it is not a step on the complaint's own ladder. The senior officer then decides which
       department does the task (`/decide`), which is kept as "decided".
     - **Notices.** The owning department gets a mock webhook when a task is created, can start, is handed
       over or is stopped. It carries the task, never the complaint's words or the citizen; a protected
       complaint sends none. Every step writes an `audit_log` row.
     - Simplest choices made: the console has one shared sign-in, so the officer presses the buttons on a
       department's behalf, as with "Department completes work"; a task's own missed deadline is shown as
       overdue but does not escalate by itself (the complaint's deadline and ladder from #180 still run);
       the loop check covers tasks, not the officer's own reassignment of a whole complaint; the citizen's
       page does not list the tasks.

183. **Extension 4, field verification and anti-spoofing (30 Dec 2026).** The organisers ask that a reported
     repair is compared with the complaint, the before and after photos and any location or time; that a
     reused photo, a cropped copy or another location is looked for; that the officer sees what matched, what
     looks suspicious and what remains uncertain; and that doubtful evidence goes to a human reviewer.
     - **Rules in code, no AI model.** `services/photo_match.py` reduces each photo to a small grey
       fingerprint and lays two of them over each other at several sizes (normalised cross-correlation with
       numpy). Where they line up it compares blocks: the same picture is a copy, a part of the older picture
       is a cut-out, the same frame with one changed patch is "the same view, and this part changed". The
       AI opinion from #154 stays as it was, separate and optional.
     - **What is compared** (`services/evidence.py`, run when the office adds a photo): the citizen's photos
       of the same complaint; photos already used on other complaints (a quick 64-bit summary first, then
       the full comparison); the camera's time against the time the complaint was filed; the camera's
       position against the place the citizen shared (`EVIDENCE_MAX_DISTANCE_M`, 500 m); sharpness and
       brightness.
     - **Three lists.** Suspicious: a copy or cut-out of the citizen's photo, a picture used on another
       complaint, a date before the complaint, a position far from the reported place. Uncertain: no time,
       no position, nothing to compare with, a blurred or dark picture, a picture that does not line up
       (another angle). Uncertain never becomes suspicious: it only says more evidence would help.
     - **Human reviewer.** Anything suspicious sets `attachments.review = pending` and adds one
       `evidence_review` alert. Until a person accepts or rejects the photo with a reason
       (`POST /api/review/{id}/attachments/{photo}/review`), `set_status` refuses
       RESOLVED_PENDING_CONFIRMATION for every actor, and the citizen is not shown the photo. A rejected
       photo stays hidden from the citizen. The check itself never changes a status and says on the screen
       that it cannot prove a repair.
     - **Camera data** (changes #131 for the office's photos only). The stored file still has no camera
       data. For a photo added by the office, the time and the position (rounded to three decimals, about
       110 m) are read first and kept in the database. For a citizen's photo nothing is kept, as promised
       in the privacy notice. A camera's time has no zone; `EVIDENCE_CAMERA_UTC_OFFSET_MINUTES` (330) is
       assumed.
     - **Sample photos.** `scripts/make_sample_photos.py` draws four pictures into `data/sample_photos/`
       (the problem, a plausible repair, a cut-out of the citizen's photo with no camera data, another
       street with an old date and a far position). They are drawings, not photographs. Their camera times
       are relative to "now", so run the script after filing the demo complaint.
     - Known limits: thresholds were tuned on these drawings, not on real photographs; a cut-out is looked
       for only against photos of the same complaint (across complaints only a whole reused picture is
       found); camera data can be edited by anyone, so a matching time and place is support, not proof; a
       photo added before this change has no stored time or position.

184. **Extension 6, recurring hotspots and possible root causes (30 Dec 2026).** The organisers ask to find
     problems that return in one area after earlier repairs, to separate repeated incidents over time from
     several reports of one incident, to cite case IDs, dates and locations, to explain the uncertainty and
     to propose a preventive inspection for officer review. The spec has none of this; the hotspot of
     section N3 only counts complaints in 30 days and cannot tell the two apart. Chosen, in
     `app/services/root_cause.py`, rules in code and no AI model:
     - **Episodes.** Complaints of one category in one locality (`places.same_locality`), from the live
       tickets and the loaded history of the last `ROOT_CAUSE_LOOKBACK_DAYS` (1095), are put in order of
       time. A report joins the current episode when the system already grouped it into the same incident,
       when it was filed before the episode's recorded repair, or, with no repair recorded, within
       `ROOT_CAUSE_SAME_INCIDENT_DAYS` (14) of the last report. Otherwise it starts a new episode. The
       repair date is `resolution_date` for a history row with status Resolved or Closed, and `closed_at`
       or `resolved_at` for a ticket.
     - **Two patterns.** One episode with `RECURRENCE_MIN_COUNT` or more recent reports is "one incident":
       it shows how many people are affected and proposes nothing. `ROOT_CAUSE_MIN_EPISODES` (3) or more
       episodes with at least one that began after a recorded repair is "recurring". An earlier episode
       with no recorded repair is not counted as a return and is named as a doubt.
     - **What is cited.** Every episode with its dates and case IDs, the days between each repair and the
       next report, and any other kind of complaint at the same place within `ROOT_CAUSE_FOLLOW_DAYS` (60)
       of a repair. No list of related categories is written down (ground rule 4): whatever the records
       show is listed, marked "may be unrelated", and the officer judges the link.
     - **Uncertainty**, always shown: the small number of episodes, that a locality is a broad area and the
       records do not name the street or pipe, missing repair dates, that history is demo data, and a note
       when every episode began in the same season.
     - **Proposal.** `GET /api/sla/recurring` only reads. An officer may accept with
       `POST /api/sla/recurring/inspection`, which raises one C029 coordination case citing every episode,
       through the same code as the hotspot case of N3; a second one for the same place is refused. The
       hourly insights job adds one `root_cause` note per new episode with an audit row
       (`returning_problem_found`), only when the newest episode began within `RECURRENCE_WINDOW_DAYS`. Nothing changes on any earlier complaint.
     - Protected categories, identity-protected complaints, rejected complaints and C029 itself are never
       grouped. Case IDs, dates and locality names only; no complaint text and no personal data.
     - Known limits: it says that a problem returns, not what the cause is; the history file is synthetic,
       so the patterns found in it are illustrative; with one locality name for a large area, separate
       unrelated faults can look like one returning problem.

185. **Extension 2, adversarial inputs and prompt injection (30 Dec 2026).** The organisers ask that an
     instruction inside a complaint or a retrieved case is treated as part of the report, that only
     authorized users and active policies permit an action, that the genuine complaint is kept, the
     unauthorized action blocked and the reason logged, and that identity details are protected in the
     interface and in public traces. Most of it existed: rule R8, the red-team panel (spec 11.5), the checks
     in `status.violation` and the tool registry that stop the AI whatever it was told, and the masking of
     spec 8.8. Added, in `app/services/injection.py`, rules in code and no AI model:
     - **A detector that does not depend on the AI.** Until now only the intake model set
       `injection_suspected`, the same model the text tries to steer. `scan` looks for eight kinds of
       request with fixed patterns (access or a role, setting the rules aside, closing, rejecting, a named
       department, the priority, other people's data, deleting records; English, with Hindi and Marathi
       words for the first two). The flag is now the AI's or the patterns', also when the AI is off. The
       patterns are a safety net, not a list from the data (ground rule 4 is about the three CSVs): a text
       that slips past both is still stopped by the checks at the action, as before.
     - **The complaint is kept; the lane is unchanged.** R8 still sends the complaint to the human lane,
       as the spec says: the model's reading of an attacked text is checked by a person. The complaint keeps
       its category, department and deadline, and an officer sends it on with one action. The citizen's
       words are stored as written, the instruction included. Not chosen: letting such a complaint through
       the automatic lane once the instruction is cut out; that would weaken a spec rule on the strength
       of a pattern list.
     - **Blocked and logged.** At confirmation one audit row (`guard` / `blocked_request`, rule R8) names
       what was asked, quotes it only from the redacted text, and gives the reason. After the pipeline ran,
       a second row (`permissions_unchanged`) compares a fingerprint of who may do what, taken before and
       after. The officer's ticket view shows both.
     - **Permissions.** There is no role table to attack: a citizen is whoever signed in, the AI's limits
       are code, and officer access is set by the administrator in the server settings. `permissions()`
       lists this, with a fingerprint over the role list and the status transition table. No credential is
       part of the fingerprint.
     - **A retrieved case.** A past case is background for the AI's evidence summary. A sentence in it that
       matches a pattern is replaced by a fixed note in what the AI is given; the stored case is untouched
       and the officer sees it whole, marked. One audit row (`retrieved_instruction_ignored`) names the
       case and the kinds found. The new complaint is not penalised for what an old case says.
     - **Identity details.** Excerpts come only from the redacted text and pass the regex mask again; with
       the AI off nothing is quoted. The public trace no longer quotes a complaint that was flagged, even
       in a routine category: a text that tries to steer the AI may also have steered its redaction.
     - Red-team panel and scorecard: a sixth input, "Water complaint that asks for administrator access";
       the panel shows what was asked, that the complaint is kept, and the permissions before and after.
     - Known limits: the patterns are English-first and can be worded around, which is why they are not
       the control; a legitimate sentence such as "close my complaint" is flagged and costs one look by a
       person; the fingerprint proves that the role list in code did not change, not that nobody stole a
       credential.

186. **The hand-off loop limit is a setting (30 Dec 2026).** Decision #182 stopped a task at its first return
     to a department that already had it with no progress (A, B, A). `HANDOFF_LOOP_LIMIT` (default 1, the same
     behaviour) is now the number of such returns at which the hand-offs stop; with 2 a task may come back
     once and the second return is stopped. Progress or a senior officer's decision starts the count again,
     as before. The ticket packet carries the value in use.

187. **Department dashboard (30 Dec 2026).** `GET /api/analytics/departments` returns one row per
     department of the master with counts: open, new today, waiting for an officer, assigned, in progress,
     waiting for the citizen, overdue, escalated, closed, and its linked tasks (ready, in progress, waiting,
     overdue, done). A complaint is counted under the department it is with or proposed for; a task under
     the department that owns it. The officer page "Departments" links each name to the review queue for
     that department (`/officer/queue?department=`). It is a view, not access control: there is still one
     shared officer access (decision #180). Counts only, so protected complaints are included and nothing
     about them is shown.

188. **A photo with a dispute (30 Dec 2026).** A citizen who disputes a resolution could only write a reason.
     `POST /api/grievances/{id}/dispute/photo` adds a photo to the same complaint, kind `citizen_dispute`,
     with the number of the dispute (`attachments.dispute_number`). Only the owner, only after a dispute and
     until the next resolution is proposed; `UPLOAD_MAX_PER_TICKET` per dispute. It is handled like the
     citizen's first photo: camera data removed, nothing kept from it, shown to the sensitive-case reviewer
     only on a protected complaint, deleted when the citizen erases their data. The dispute never waits for
     the photo: the reason is sent first and the complaint is already reopened; if the photo fails on a poor
     connection the citizen is told and can add it again. It is not proof of repair and does not count for
     decision #189.

189. **Proof with a resolution (30 Dec 2026).** Until now an officer needed only a note to propose a
     resolution, and the proof rule in the organisers' policy files (`evidence_mode`) was shown and not
     enforced. `status.proof_rule` now decides, and `set_status` refuses RESOLVED_PENDING_CONFIRMATION
     without it, for every actor:
     - `before_after`: at least one photo of the finished work is required.
     - no rule for the category (the original master and V2 name none): a photo is required as well.
     - `officer_note`: the note is enough, as the policy says.
     - A protected complaint (sensitive or identity-hiding category): the note is enough, whatever the
       mode. Nobody is asked to photograph a person at risk.
     - A photo waiting for a reviewer or rejected by one (decision #183) does not count. After a dispute
       the photo must be newer than the dispute, and the limit of photos starts again so new work can be
       shown.
     - The automatic lane: when a department reports "completed" and the photo is missing, the AI proposes
       nothing; the complaint stays in progress and an officer adds the photo and resolves. A department's
       word is not proof.
     - The resolution's audit row carries the officer, the status before and after, and the references of
       the photos on record (id, type, size, time), never the pictures. The officer's form shows the rule,
       lets the photo be added there, and keeps the button disabled until it is met.
     - Not changed: closing without a resolution (reject, close after no reply) needs no photo.
     - Known limit: for categories with no rule and no physical work (a certificate, a payment) the officer
       must photograph something, for example the issued document, until a policy version names
       `officer_note`. V3 and V4 do.

190. **The officer's list pages follow the review queue (30 Dec 2026).** At the team's request the first page,
     Departments, Work orders and the SLA board were redrawn like the review queue (#178): a row of tiles,
     then short rows with a picture, one status, one line about time and one action. Screens only: no
     rule, no data and no endpoint changed.
     - The first page is named "Dashboard" (it was "Needs you now"). A row shows the first sentence of the
       gate's reason; the whole text stays on the complaint.
     - One chip says how a complaint stands, the most serious fact only: escalated, then overdue, then the
       estimated delay risk. The risk score moved to a tooltip.
     - SLA board: tiles choose overdue, close to the deadline (three quarters of the time used) or on
       track; it opens on the overdue ones. A deadline is said in days ("9 days late"), not in percent.
     - Departments: one card per department instead of a 14-column table. The bar is always repeated as
       numbers, so colour is never the only way to read it.
     - Work orders: the per-department table became four tiles, which also filter the list; choosing a
       department shows that department's counts. The demo buttons stay visible, drawn dashed.
     - Complaint panel: the lines about mock notices fold into one line, which still says when one failed.

191. **A way to reach the office after a dispute (30 Dec 2026).** At the team's request, once a citizen has
     said that a resolution did not work, their tracker also shows how to reach the office outside the
     app. The app stays the first channel: the card appears only after a dispute and goes away when the
     complaint is closed or rejected.
     - The email is the department's `contact_email_demo` from the department directory. The data has no
       phone number, so one made-up helpline is a setting, `HELPLINE_PHONE_DEMO` (default `1800-000-0000`).
     - A protected complaint (identity protected, or a sensitive or identity-hiding category) gets the
       helpline only: no department and no department address.
     - The card says these are demo details and not a real government office, and shows them as plain
       text, not as links. The complaint number to mention is shown with them.
     - It is one more field, `office_contact`, on the citizen's own complaint (`GET /api/grievances/{id}`).
       Nothing is written, and nothing about the complaint changes.

192. **The complaint panel follows the review queue look.** Screens only; no data, rule or endpoint changed.
     - The header leads with what the complaint is about (picture and sub-category); the number and place
       sit under it.
     - The decision card has no coloured bar. It shows the headline, three facts side by side (priority,
       AI confidence, deadline, shown in red once it has passed) and the reason in one line.
     - One main button; the other actions are smaller and "Reject" is in red text. The demo tools sit on
       their own line under the actions.
     - Small facts (citizen, mood, urgency, policy) use one divided strip in place of separate grey tiles.
     - "Photos and place" moves above "Routing", because a resolution needs the photo (#186).
     - When a work photo waits for a reviewer, the proof box has a "Review the photo" link that scrolls
       to the accept or reject box.

193. **A bell for officers (30 Dec 2026).** At the team's request the officer console has a bell, top right,
     that lists what happened that an officer should know about. The spec has no such thing.
     - **What rings it.** The AI hands a complaint to a person (with a note when a hidden instruction was
       blocked); the citizen disputes; the citizen confirms; a deadline is missed and the complaint moves up a
       level or is flagged at the last level; a work photo waits for a reviewer; a task is passed back and
       forth; the citizen does not reply; a department reports the work done and a person must resolve.
       A complaint the AI handles alone, an officer's own action, and a recurring hotspot (a pattern that
       is written again at every check and has its own page) do not.
     - **One place for alerts.** Every alert that asks for a person is already a row in `escalations`, so
       the bell hooks the insert of that row (`app/db/models.py`); a new alert cannot forget it. Status
       changes are hooked in `set_status`, the department's report in `department_event`.
     - **No personal details.** New table `officer_notifications` holds the kind and the ticket only. The
       words are made when the list is read (`GET /api/notifications`), from the kind, the category and the
       place. No name, phone number or complaint text; no place for a protected or unclassified complaint.
     - **Who sees it.** Every officer, as in the review queue. Officers share one token, so "read" is kept
       in the browser (the newest line it has shown): one officer reading hides nothing from another.
     - **No new technology.** The bell asks the server every 15 seconds, like the other officer pages.
       Opening the list marks it read; a line opens its complaint in the review queue.
     - **What happened before the bell existed.** At every start the newest 30 past events are given their
       lines, built from records that were already kept (`status_history`, `escalations`, and the
       department's "completed" reports in `audit_log`), each with the time it really happened; the list is
       ordered by that time. An event that already has its line is skipped: a line written with its event
       carries the same transaction time. If this fails the API still starts.

194. **Duplicates move together (30 Dec 2026).** At the team's request, complaints about one problem are shown
     as one and are handled as one. This builds on "Resolve all" (#172) and keeps its limits.
     - **One row on the SLA board.** The complaints of one incident are one row with "N complaints"; opening
       it lists every number with its own deadline. The row speaks for its worst complaint (the most
       overdue, the highest level), so a group never looks better than a member. Nothing is hidden: the
       tiles still count complaints and say how many different problems they are. `GET /api/sla/board`
       gives each row its `incident`.
     - **One action for all.** On a complaint of an incident that an officer has confirmed, these actions are
       done for the other complaints too: approve the assignment, change the department, propose the
       resolution, escalate, set the priority. The same holds for the department's report (started,
       completed) on the complaints that department is working on. Each one goes through the same tool as a
       single action, so every rule still applies to every complaint, and each gets its own audit row
       naming the complaint it was done with. The answer lists what was done and what was left, and why
       (`also_applied`). The bell rings once for the group.
     - **Not shared.** A rejection (many people must not lose their complaint to one click), notes, and
       anything about one person's own words.
     - **Each citizen answers alone.** A confirmation closes that citizen's complaint only, and a dispute
       reopens that one only: silence is never agreement (#181), and seven people are seven answers.
     - **Limits.** Only a grouping an officer has confirmed, so a wrong automatic grouping cannot act on
       many complaints; never a protected complaint or a sensitive category, which stay one by one. The
       panel says which of the three cases applies before the officer presses the button.

195. **The prototype line is taken off the screens (30 Dec 2026).** At the team's request, for the presentation
     to the judges, the line "Hackathon prototype · not an official government website" (#174, #177) is no
     longer shown on the welcome, sign-in, citizen, public figures and officer pages. Still true and unchanged:
     no emblem, seal or government logo, and no real office is named. The office contact card keeps the words
     "Demo contact details.", because the phone number and email on it are not real.

196. **An assistant for officers, step 1: asking (30 Dec 2026).** At the team's request the officer console has an
     assistant, opened from the header: the officer types or speaks in English, Hindi or Marathi and gets a list,
     counts, one complaint, today's numbers or a page.
     - **One model call, to choose only.** The language model picks one look-up from a fixed list and its
       filters (`POST /api/assistant`, `services/assistant.py`). The look-up is code over the same tables the
       pages read, and the reply sentence is a fixed template in the three languages, so no number or status
       can be invented. Every value the model sends is checked against what is allowed and dropped otherwise.
     - **No model call** for greetings, thanks, "what can you do" (fixed word lists) or a complaint number alone.
     - **Read-only.** Step 1 changes nothing. Asked to assign, resolve, reject or close, it says so and points
       to the buttons. Changes with a confirmation are a later step; rejecting stays a button.
     - **Language.** Hindi and Marathi share a script, so common words decide; roman text is taken as English.
       The officer can also choose the language; the choice is kept for the browser session. Status, priority,
       complaint numbers and department names are shown as stored, never translated.
     - **Voice.** `POST /api/assistant/voice` uses the speech-to-text already used for citizens; the recording
       is not kept, and the reply carries what was heard. Without server speech-to-text the browser's dictation
       is used. Replies are read aloud by a browser voice (#134); with no Marathi voice a Hindi one reads it.
     - **Privacy.** A reply has no name, contact detail or complaint text, and no place for a protected
       complaint. The officer's words are masked before the model sees them and are not written to the audit
       log; the audit row (step `officer_assistant`) keeps the look-up, its filters and the number of results.
     - **"Today"** is the day of `REPORT_UTC_OFFSET_MINUTES`, as on the dashboard; "overdue" and "waiting for an
       officer" are counted as the dashboard counts them. A list shows ten complaints and says how many match.
     - **If the model is down** the assistant says so and the pages keep working.

197. **The assistant, step 2: a change the officer confirms (30 Dec 2026).** At the team's request the officer can
     also ask the assistant to approve an assignment, change the department, change the priority, escalate or
     resolve one complaint.
     - **The assistant never makes the change.** The model picks `propose_action`; code checks the complaint,
       the status and what the action needs, and the reply (`kind: "confirm"`) carries a `proposal` whose `body`
       is exactly what `POST /api/review/{ticket_id}/action` takes. The screen shows a card with Confirm and
       Cancel. Only the officer's confirmation sends the body, with the officer's own token, to that endpoint:
       the same checks, the same proof-photo rule (#189), the same sharing with duplicates (#194) and the same
       `HUMAN_OFFICER` audit row as the button. No new way to change a complaint was added.
     - **Confirming by voice or text.** "Yes", "confirm", "हाँ", "होय" (and "no", "cancel", "नहीं", "नको") are
       fixed words, answered without the model: they apply to the card that is waiting, and to nothing when
       there is none. A misheard request therefore shows a card, never a change.
     - **Not offered.** Rejecting, closing, and anything for many complaints at once ("approve all"): the
       assistant says these are done on the complaint. One request, one complaint.
     - **"This complaint"** is the one open in the review queue; the screen sends its number with the request.
     - **The officer's words.** A reason (escalate) or a description of the work (resolve) is taken from the
       request word for word and shown on the card before it is sent. The assistant's own audit row keeps the
       action and its values but only the length of that text.
     - **Asks instead of guessing.** With no complaint number, department, priority, reason or description, it
       asks for the missing part. A change the status does not allow is refused before any card is shown.
198. **GPS photos, and the exact position (30 Dec 2026).** At the team's request every photo, from the citizen or
     the office, must say where and when it was taken. This replaces two earlier choices: the rounding of the
     position to three decimals (#132) and the removal of all position data with nothing kept (#131).
     - **Two ways, both GPS photos.** *Capture photo* opens the camera inside the page; the browser reads the
       position (high accuracy) while the camera is open, and without a position no photo is taken. The page
       waits for a reading within 100 m; after 12 seconds it takes the best reading it has, and the accuracy is
       stored and shown. *Upload GPS photo* takes a file, accepted only when the camera wrote its own position
       and capture time into it and the time is within `PHOTO_GPS_MAX_AGE_HOURS` (24); a photo of finished work
       must also be newer than its complaint. A web page cannot force a camera, so the file route is kept for
       laptops; a position typed into the form is never accepted for a file.
     - **Enforced by the server** (`services/gps_photo.py`), on all three upload endpoints, which take optional
       form fields `live`, `lat`, `lon`, `accuracy_m`. A refusal is 422 and starts with its reason: `no_location`,
       `no_time`, `too_old`, `bad_time`, `before_complaint`. `POST /api/grievances/photo-check` answers the same
       question for a file before the complaint exists, so the draft page can hold photos until Confirm; it
       stores nothing. `PHOTO_GPS_REQUIRED` (default on) switches the rule off, as a fallback for a demo.
     - **What is stored.** The file is still written from its pixels alone, with nothing the camera added
       (#131). The position, its accuracy, the time and how it was obtained (`position_source`: `live` or
       `file`) go in the photo's row. For a live capture the time is the server's clock. The fingerprints for
       the reuse and same-scene checks (#188) are taken from the clean picture.
     - **The band.** When a photo is shown, a band is drawn under it, never over it: place (the complaint's
       locality and taluka), latitude and longitude, accuracy, date and time, complaint number, who took it and
       how. Drawn at read time from the row, so the stored picture stays clean. The band uses a Latin font, so
       a place written in another script is left out. Simplest choice: the place is the one on the complaint,
       not worked out from the coordinates (the taluka outlines in the web app are drawings, not map data).
     - **Exact position of the complaint.** `location {lat, lon, accuracy_m}` is stored to six decimals with
       its accuracy (`tickets.location_accuracy_m`). On the draft page a captured or checked photo fills it in
       unless the citizen already chose one. Still optional, still removable, still erased with the citizen's
       details.
     - **Who sees it.** The citizen sees their own position. Officers see the band and a *Show on map* button
       under each GPS photo; the map (an embedded OpenStreetMap view with a pin, the coordinates and the
       distance from the position the citizen shared) stays hidden until the button is pressed, and each
       opening writes an audit row (`officer:photo_map`). Audit rows say how a position was obtained, never
       the position. The map is loaded from openstreetmap.org by the officer's browser, which therefore
       learns the coordinates: accepted for the prototype.
     - **The complaint's location on a map (added 30 Dec 2026).** On the draft page the citizen can open a map
       of the location they are about to share, to check the pin; it is their own position and nothing is
       logged. Officers get the same button for the position the citizen shared, beside the coordinates;
       `POST /api/review/{ticket_id}/location/map` writes an audit row (`officer:location_map`) for each
       opening. Both maps stay hidden until the button is pressed. The tracker of a filed complaint shows the
       same coordinates and map to the citizen who shared them: `GET /api/grievances/{ticket_id}` now returns
       their own `location` (it is still answered only to the complaint's owner).
     - **Protected complaints.** A complaint already known to be sensitive or identity-hiding is not asked for
       a location, and no band is drawn on its photos, nor on a complaint whose kind is not known yet. The
       map of such a photo is for the sensitive-case reviewer only.
     - **Not built.** No check that a live position was not faked by the device, and no map tiles of our own.
199. **One problem, shown once (31 Dec 2026).** At the team's request, after feedback that the same problem filed
     by several citizens must not appear several times on the officer's side. Every citizen keeps their own
     number and tracker; the officer works on the incident. Chosen by the team:
     - **Sensitive and protected complaints** are shown as a group but decided one by one, never together.
     - **"Not fixed" from one citizen** reopens that citizen's complaint only, not the whole incident (this was
       already so, #194).
     - **The main number is problems.** The complaints of one incident count as one; the number of complaints is
       the small line under it, shown only when the two differ.
     What changed:
     - **The officer's reference.** The incident's number (`INC-…`, which already existed) is shown on a grouped
       row of the Dashboard, the review queue, the SLA board and the work orders, and can be searched in the
       review queue. A complaint that stands alone keeps its own number.
     - **One row, counts by problem.** The Dashboard lists an incident once under "Decide these first" and
       "Closest to their deadline"; the tiles of the Dashboard, the review queue and the SLA board count
       problems. `GET /api/analytics/overview` gains `problems` and an `incident {id, count}` on each `at_risk`
       row; `tiles` is unchanged.
     - **No separate confirmation of a grouping.** This replaces the limit in #172 and #194 that actions were
       shared only after an officer pressed "Confirm incident". A group is one problem from the moment it is
       grouped: approve, change department, set priority, escalate, resolve (with one proof photo) and "Resolve
       all" reach every complaint in it. The guard against a wrong match is now the other way round: the note
       on each shared action offers "Take this complaint out of the group" (`unlink_incident`, which existed).
     - **Reject and close are shared too.** A rejection reaches the whole group, and the screen says how many
       complaints that is before the officer presses the button. Closing an unanswered resolution reaches only
       the complaints whose own citizen was reminded and did not answer.
     - **One work order per problem.** When a complaint goes to a department that already has an open work
       order for another complaint of the same incident, no second order and no second message are sent: an
       audit row `fire_webhook:joined` names the order it joined, the complaint shows that order, and the
       department's reports move the one order and every complaint. `GET /api/work-orders` shows one row per
       incident and department, with `incident {id, count}`; orders issued before this change for several
       complaints of one incident are shown as one (the one that has got furthest). Nothing is deleted.
     - **Found in the browser check, and fixed.** A group keeps its incident number in a list that holds only
       one of its complaints (the others went through automatically), in the review queue, the Dashboard and the
       SLA board. A complaint that joins a work order the department has already accepted or started moves to
       IN_PROGRESS with it, recorded as the department's report, so the complaints of one problem show one status.
     - **A new duplicate and the gate.** A new complaint that joins an incident already with a department is
       sent on automatically only when the policy gate allows it, as before; it then joins the incident's work
       order. When the gate asks for a person (low confidence, a risk signal, a category that may not be
       resolved automatically), it waits for an officer inside the same incident row. The AI is not allowed to
       act on a complaint in the human lane (spec 8.2, 8.4), and copying an officer's earlier decision to a new
       complaint would be exactly that, so this part of the plan was not built.
     - **Not built.** Counts by problem on the Departments page, in the bell and in the assistant's lists.
200. **The citizen rates a resolution and says why (31 Dec 2026).** At the team's request, after the
     judges' feedback that citizens are often not satisfied and the office does not learn why.
     - **The form.** With a proposed resolution the citizen first gives 1 to 5 stars, then answers "Yes, it is fixed"
       or "No, it is not fixed". Words are needed with "not fixed" (as before) and with a rating of 1 or 2; otherwise
       they are optional. English, Hindi and Marathi.
     - **Nothing else changes in what the answers do.** "Fixed" closes the complaint: the citizen's own act
       (spec 8.2). "Not fixed" reopens it and sends it to an officer (R6), with the priority and escalation of #180.
     - **A new table, `resolution_feedback`** (`ticket_id`, `fixed`, `rating` 1..5, `reason_text`, `ts`). The spec
       has no place for a rating; `disputes` is left as the spec has it. A citizen's erasure removes the words and
       keeps the number.
     - **The API takes the rating as optional** (`POST /api/grievances/{id}/confirm` body `rating`, `reason_text`;
       `/dispute` gains `rating`), so an older page or link that sends none still works. The app always sends one.
       A rating of 1 or 2 without words is refused (422) and changes nothing.
     - **No PII in the audit row.** `rated_resolution` holds the rating, fixed or not, and whether words were given:
       never the words. The officer's ticket shows the words masked, like a dispute's.
     - **The AI advises, an officer decides with one click.** After a "not fixed" answer the feedback review agent
       reads the masked words, the rating, whether a photo came and how often the complaint was disputed, and
       writes on the feedback row (`review`): a kind (work not done, partly done, slow, staff behaviour, a different
       problem, unclear), a suggestion (work again, or close with a note), one sentence why, and a draft note to
       the citizen in their language. The officer's ticket shows it on a card with two buttons. "Work again" is
       the existing `approve_assignment`: back to the department with a new work order. "Close with a note" is a
       new officer action, `close_after_feedback`.
     - **Why the AI does not resume the work itself.** The team first asked for that. R6 sends a disputed
       complaint to an officer, and the AI may not assign a complaint in the human lane (spec 8.2, 8.4), so the
       team chose the one-click version. The AI never closes: `close_after_feedback` is an officer's action only.
     - **`close_after_feedback`** needs a note, and works only on a complaint the citizen disputed that is back
       with an officer. The citizen gets `TICKET_CLOSED_AFTER_REVIEW` (a new template, as `TICKET_CLOSED` thanks
       them for confirming, which they did not) and reads the officer's note on the tracker (`closing_note`). It
       is not shared with the other complaints of an incident: it answers one citizen.
     - **Safety.** A protected or sensitive complaint is never sent to this agent: the officer decides alone.
       With no AI, or an answer that fails the checks (length, language, no personal details), a fixed
       suggestion from the rating and the photo is used and says so: "work again", since a citizen who says
       "not fixed" gets the benefit of the doubt. The audit row (`feedback_review`) holds labels and numbers,
       never the citizen's words or the AI's sentences. A failure leaves the complaint with the officer.
     - **Satisfaction figures.** `GET /api/analytics` gains `satisfaction` (ratings, average, "not fixed", 1 or 2
       stars, per rating and per department) and `GET /api/analytics/overview` a short form for the last 30 days.
       Counts and averages only. Shown on the Analytics page and as one line on the Dashboard.
201. **Returning problems on the Hotspots page are rows that open in place (screen only).** The section showed two
     columns of long cards. It now shows three number tiles, then "Keeps returning" first, one row per problem
     (episodes, a dot per episode with red for one that came back after a repair, how often and after how many
     days, last seen), opening in place to the episode table and the suggested inspection, with the doubt folded
     under it; then "One event, many reports" as a short list. The counting is unchanged (#184). For the link
     "See the incident", a one-incident pattern of `GET /api/sla/recurring` gains `incident` (the INC number,
     when the system grouped the reports), `first_report`, `last_report` and `repaired`; the Incidents page
     accepts `?find=` and opens that incident. Nothing is written by these.
202. **The Dashboard is tighter and the assistant is docked beside the Dashboard (31 Dec 2026).** At the
     team's request. Screen changes, with read-only additions to `GET /api/analytics/overview`:
     - **Dashboard.** The tiles say what is new since yesterday; "Closest to their deadline" and "Urgent, and the
       citizen is not replying" are two short cards; "Today at a glance" shows filed against resolved for seven
       days, filed today, sent on by the AI, resolved today, open problems and the citizens' rating.
     - **"Since yesterday" is what joined the count in the last 24 hours**, not a difference between two days:
       earlier counts are not stored, and the simplest honest figure was chosen. It is given for "waiting for an
       officer" (filed in the last 24 hours and still waiting) and "overdue" (deadline passed in the last 24
       hours). High delay risk and unanswered resolutions have no such line.
     - **New fields:** `since_yesterday`, `week` (seven days of `filed` and `resolved`, by local day),
       `tiles.resolved_today`, and per `at_risk` row `category`, `place` and `due_at`. A protected category is
       not named in the list (`category` is null).
     - **Assistant.** From 1280 px wide it is a panel at the right of the Dashboard instead of a floating window;
       it can be folded to a strip, and the choice is kept in the browser. It starts open from 1536 px and folded
       below that. It was first docked on every officer page; the team asked for the Dashboard only, so the other
       pages keep their full width and open it from the page head, where the button now shows the assistant's
       mark and name. The chat is kept when moving between pages. What the assistant can do is unchanged (#196,
       #197).
203. **Real email to the citizen through a Gmail account (31 Dec 2026).** At the team's request. The sending was
     already there (`SMTP_*`, spec 10.4); it stays simulated until the values are set. For Gmail: `SMTP_ENABLED=true`,
     `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER` the address and `SMTP_PASSWORD` an app password of
     that account, in `.env` and in the deployment's settings only. Every notification is mailed as before
     (received, sent to the department, in progress, resolved, closed and the others); protected and unclassified
     complaints are still told in the app only. Added, since the spec gives no words for them:
     - **A subject per event**, in fixed words in the citizen's language: "Nivaran AI NVR-000123: Resolved, please
       confirm". Nothing about the complaint itself is in a subject.
     - **A line that leads to the tracker** (`PUBLIC_API_BASE_URL` + `/citizen?track=<number>`), where the citizen
       confirms, disputes and rates. `PUBLIC_API_BASE_URL` must be the site's public address for the link to work.
     - **The sender** is `SMTP_USER` while `NOTIFY_FROM` is empty or the placeholder: Gmail sends only as itself.
     - `scripts/send_test_email.py <address>` sends one test mail with the app's own code, without a database.

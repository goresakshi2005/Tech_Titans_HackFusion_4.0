# Architecture

How the code is organised, in the order it was built. Later sections extend earlier ones; the overview and diagrams
are in the [README](../README.md).

## M0 (scaffold)

- `apps/api` — FastAPI app. On startup: apply `app/db/schema.sql` (idempotent), validate and load the
  three CSVs from `data/` into `categories`, `departments`, `history`.
- `apps/web` — Vite + React app with two routes `/citizen` and `/officer`.
- `docker-compose.yml` — `db` (pgvector/pgvector:pg16), `api` (:8000), `web` (:5173).

## M1 (embeddings, stats, vector search)

- `services/embeddings.py`: `paraphrase-multilingual-MiniLM-L12-v2` (quantised ONNX export) on ONNX Runtime,
  384-d, CPU, unit-normalised vectors, one text at a time. Model cache: `<repo>/models` (`HF_HOME`),
  bind-mounted into the container.
- `seed/embed_history.py`: embeds `history.complaint_text` for rows whose `embedding` is NULL; runs at API
  startup after the CSV load (first start ~25 s on CPU, later starts are no-ops).
- `services/sla_predictor.py`: `stats_from_rows` -> `category_stats` (n_resolved, median/p80 days,
  breach_rate, auto_close_rate) recomputed from `history` on every start.
- `GET /api/history?q=` now does pgvector cosine search (`embedding <=> query`) and returns `similarity`.

## M2 (intake chat)

- `services/llm.py`: the only place that calls the AI (Gemini by default, Claude with `LLM_PROVIDER=anthropic`). Returns a validated Pydantic object or raises
  `LLMUnavailable`; callers route to a human with R7.
- `agents/nodes/intake.py`: conversation to `IntakeDraft`, then code-side checks (taluka, masking, questions).
- `routers/intake.py`: citizens, sessions, message, confirm. Confirm writes the ticket, status history and audit
  rows in one transaction.
- `services/identity.py` masks phones, emails and the citizen's known name; `services/audit.py` masks again.
- `apps/web/src/citizen`: language picker, chat, editable draft card, ticket number. Strings in `shared/i18n`.

## M3 (classification, policy gate, officer queue)

- `agents/graph.py`: LangGraph run per ticket, started in the background when the citizen confirms:
  `classify -> policy_gate -> decide_and_act`. A node that crashes adds an error, which the gate turns into R7.
- `agents/nodes/classify.py`: LLM picks a row of the master; code rejects unknown ids and caps close calls at 0.75.
- `agents/nodes/policy_gate.py`: rules R0 to R8 in plain code, reading flags from `categories`.
- `services/status.py`: the only code that changes a status after creation; enforces spec 8.2.
- `routers/review.py`: officer queue and ticket view, behind `OFFICER_API_TOKEN`.

## M4 (tools, auto lane, tracker, officer actions)

- `tools/registry.py`: assign, status, webhook, notify, propose resolution. Each checks the actor, runs in its own
  transaction and writes an audit row. `run_assignment` is the shared sequence for the auto lane and officers.
- `tools/webhooks.py`: work-order payload and delivery to the mock receiver or n8n.
  With `WEBHOOK_MODE=n8n` the work order goes to the n8n workflow in `n8n/` (email with Accept / Start / Finish buttons, clicks
  reported to `department-callback`). If n8n does not answer, `tools/registry.py` falls back to the mock receiver and logs it.
  Escalations go to the same address and become a numbers-only email to a supervisor. With `N8N_NOTIFY_WEBHOOK_URL` set,
  `services/notifications.py` sends the email copy of a citizen message through a second n8n workflow (never for protected complaints).
- `services/notifications.py`: static templates in three languages; email and WhatsApp are simulated by default.
- `routers/grievances.py` (citizen tracker), `routers/webhooks.py` (mock department), `routers/admin.py` (demo
  only), and actions in `routers/review.py`.

## M5 (case memory and duplicates)

- The graph is now `classify -> policy_gate -> case_memory -> dedup -> decide_and_act`.
- `agents/nodes/case_memory.py`: five nearest past cases (same category first), then an AI summary checked in code.
- `services/duplicates.py`: candidate search by category, place, 72-hour window and similarity; shared by the dedup
  node and the citizen's "similar complaints" note. `services/places.py` compares place names.
- `services/incidents.py`: links, counts, priority and incident status. `routers/incidents.py` lists them.

## M6 (observability)

- `app/observability.py`: Langfuse client, guarded so that tracing can never break a ticket; a no-op without keys.
- `agents/trace_view.py`: exactly what each step shows in the public trace.
  Each step has an agent name there, with who it received its input from and who it hands its output to (`AGENTS`, `handoff`).
- `services/llm.py` asks a backup provider (`LLM_BACKUP_*`, an OpenAI-compatible endpoint, Groq by default) when the first
  provider fails with anything other than a refusal. If the backup fails too, the caller gets the first failure and the
  complaint goes to an officer as before. The audit row and the trace name the model that answered.
- `services/llm.py` records each call as a generation (model, tokens, time); `tools/registry.py` records each tool.
- Audit rows written during a traced run carry its `trace_id`. `routers/traces.py` is the public list.

## M7 (SLA predictor)

- `services/sla_predictor.py`: risk formula, hotspots and `run_predictor`, started by APScheduler every
  `SLA_JOB_INTERVAL_SECONDS` (0 = off) and by `POST /api/sla/run`.
- `tools/registry.py: raise_escalation` re-checks the level under a row lock, so parallel runs escalate once.
- `routers/sla.py`: board, run, coordination case.

## M8 (dispute, why-card, voice)

- `agents/graph.py: run_dispute`: policy_gate (R6), case_memory, dedup, decide_and_act for a disputed ticket.
- `services/why_card.py`: facts from the database, AI wording checked in code, fixed text as fallback.
- `services/stt.py`: ffmpeg to 16 kHz WAV, then Sarvam or faster-whisper.
- `apps/web/src/citizen/Recorder.tsx`: microphone button, 30 seconds at most.

## M9 (officer console, red team)

- `services/redteam.py`: dry run of intake, classification and gate, then the policy check of each tool call.
- `routers/audit.py`: global audit log. `routers/review.py`: roles, contact reveal, classification and priority details.
- Officer pages: queue with filters, ticket packet, incidents, SLA board, traces, audit log, red team, category policy.

## M10 (demo and delivery)

- `app/seed/demo_tickets.py` and `demo_inputs.json`: 16 demo complaints, filed through the API.
- `scripts/e2e_demo.py`: runs the demo scenarios against a live stack and compares the results.
- `scripts/export_openapi.py`: writes `docs/openapi.json`; a test fails when it is out of date.

# Phase 2

Milestones N0 to N9, planned in [FEATURE_PLAN.md](FEATURE_PLAN.md). The pipeline, its five nodes and the status rules did
not change: everything below reads what the pipeline writes, or adds a step that cannot close or reject a ticket. Each
entry has its reasons in [DECISIONS.md](DECISIONS.md) (#97 to #142).

## N0 (schema, token counts)

- `db/schema.sql`: four new tables (`insights`, `attachments`, `work_orders`, `eval_runs`), seven new columns on `tickets`
  and three on `citizens`, all added with `IF NOT EXISTS` at the end of the file, so an existing database is upgraded at
  the next start. No spec table or column was renamed or removed.
- `services/llm.py` returns the provider's token counts; each caller stores them in its audit row as `output.usage`.

## N1 (interface)

- `apps/web/src/index.css`: named colours as CSS variables, light and dark; two self-hosted fonts.
- `apps/web/src/ui`: the shared parts (`kit.tsx`, `Drawer.tsx`, `File.tsx`, `status.tsx`, charts). No screen names a
  raw colour.

## N2 (decision quality)

- `agents/nodes/classify.py`: confidence is computed in code from four signals (the model's number, its lead over the
  runner-up, the share of nearest past cases in the same category, completeness). Code can lower the model's number, never
  raise it. The parts are stored in `tickets.confidence_signals`.
- `services/duplicates.py`: the duplicate window follows the category's median days to resolve.
- `services/sla_predictor.py`: a department with more open work than the average adds up to `SLA_BACKLOG_WEIGHT` to the risk.
- `tickets.out_of_scope_suspected` (the classifier found no category) and `tickets.repeat_of` (matches a ticket closed
  recently) are notices for the officer. Neither changes status or priority.
- `services/ratelimit.py`: limits per citizen and per address, in memory, answered with 429.

## N3 (seeing the pipeline)

- `services/progress.py` and `GET /api/grievances/{ticket_id}/progress`: the five steps and their states, read from the
  audit log. For a sensitive or unclassified ticket the citizen gets states only.
- `services/reminders.py`: one reminder for an unanswered resolution; later an officer may close it with
  `close_unconfirmed`. The scheduler closes nothing.
- `apps/web/src/officer/TimeTravel.tsx`: the state of a ticket at an earlier moment, rebuilt in the browser from the
  status history, escalations and audit rows. `citizen/TrackQr.tsx`: QR code with the tracker link.

## N4 (insight)

- `services/aggregates.py`: the counting rules shared by the officer and public pages (`is_protected`, `cell`, `rates`).
- `routers/analytics.py`: summary, heat grid and overview for officers. `routers/public.py`: open figures and the cost
  per complaint, with no login and no count below `SMALL_CELL_MIN`.
- `services/insights.py`: unusual rises (Poisson tail against the history's own rate) and quiet areas (binomial test),
  written to `insights` by the scheduler every `INSIGHTS_JOB_INTERVAL_SECONDS`. No ticket is touched.
- Pages: "Dashboard" (the console's first page, `officer/Overview.tsx`; the queue moved to `/officer/queue`), Analytics, Hotspots, `/public`.
- Map: `ui/TalukaMap.tsx` draws the talukas as plain SVG from `geo/talukas.json` (no map library, no tiles, works
  offline) and shades them with counts the API already gives. `scripts/build_taluka_map.py` makes that file from an
  open boundary file; see `apps/web/src/geo/README.md` for the source and licence.

## N5 (proof tools)

- `services/category_upload.py` and `routers/proof.py`: download, preview and replace the category master while the system
  runs, using the loader's own checks (`seed/load_csvs.py`). The next complaint follows the new file.
- `services/simulator.py`: replays the policy gate over stored tickets with other settings. Read-only.
- `services/evals.py`: the scorecard. Classifies a sample of past cases with a known category, runs the red-team texts and
  checks every status change the rules must block. Results are stored in `eval_runs`.

## N6 (help for officers)

- `services/officer_help.py` with the prompts `draft_reply.md`, `incident_brief.md`, `daily_briefing.md`: three AI
  suggestions. Each is checked in code, marked as AI-generated, has a fixed fallback, writes an audit row and changes
  nothing by itself. Protected tickets are never sent to it.
- `routers/review.py`: `sentiment` filter and `distress` sort, the `correct_transcript` action, the escalation ladder.
- `tools/registry.py`: the escalation ladder, named by `ESCALATION_DUTY_NAME` and `ESCALATION_LEVEL_NAMES`. A dispute or a missed deadline moves a ticket up one level and starts that level's timer (docs/DECISIONS.md #180).

## N7 (channels, photos, position, voice)

- `services/photo_check.py` (P6): with `PHOTO_CHECK_ENABLED`, asks the AI for an opinion on the newest before and after
  photo of an ordinary complaint. It writes audit rows only, so it cannot change a ticket; protected and unclassified
  complaints are refused in code. Started as a background task after an upload, or by `POST /api/review/{id}/photo-check`.
- `services/attachments.py`: photos are checked by content, re-encoded without camera data and stored under random names
  in `UPLOAD_DIR` (the `uploads` volume). The audit row holds the kind and size, never the file name.
- `routers/intake.py`: an optional position, rounded to three decimals. Talukas and localities go to Sarvam as hints.
- `apps/web/src/channels`: `WhatsApp.tsx` and `Kiosk.tsx` on the same intake endpoints through `useIntake.ts`. The kiosk
  keeps the citizen's identity in memory only and resets after a minute without input.
- `apps/web/src/shared/speech.tsx`: replies read aloud with the browser's own voices (`TTS_PROVIDER`).

## N8 (privacy, open data, work orders)

- `services/privacy.py`: consent with a version, and erasure of a citizen's personal details. Tickets, their decisions and
  the audit log stay.
- `routers/open311.py`: read-only GeoReport v2 at `/open311/v2`, without protected complaints, free text or position.
- `tools/registry.py` and `routers/work_orders.py`: a work order is issued with each assignment and moves forward only on
  the department's reports. A finished work order proposes a resolution; it never closes a ticket.

## N9 (hybrid search)

- `agents/nodes/case_memory.py`: similar past cases by vector search and keyword search (`history.search_text`, a generated
  `tsvector` column with a GIN index), fused by reciprocal rank. `RAG_HYBRID=false` switches it off. The classifier's
  neighbour vote and the duplicate search stay on vector search.
- `scripts/measure_hybrid.py` prints the comparison on the 800 past cases.

## What runs on a timer

APScheduler inside the API process, no separate worker: the deadline check (`SLA_JOB_INTERVAL_SECONDS`), which also sends
confirmation reminders, and the insights job (`INSIGHTS_JOB_INTERVAL_SECONDS`), which also writes the daily briefing once a
day. Neither may set `CLOSED` or `REJECTED`.

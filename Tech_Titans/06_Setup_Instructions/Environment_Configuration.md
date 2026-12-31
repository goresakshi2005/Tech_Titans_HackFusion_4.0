# Environment configuration

All settings are environment variables. For Docker they go in a file named `.env` next to `docker-compose.yml`
(`01_Source_Code/Other_Files/`). Start from `.env.example`, which lists every setting with a safe default:

```
cp .env.example .env
```

**Never put a real key, password or token in the repository.** `.env` is ignored by Git. This document and
`.env.example` contain names and examples only.

## The few you must set

| Setting | What it is | Example |
|---|---|---|
| `OFFICER_API_TOKEN` | The password of the officer console. Choose a long word. The default `change-me` must be replaced | `a-long-secret-word` |
| `GEMINI_API_KEY` | Key for the AI that understands and classifies complaints. Free at aistudio.google.com/api-keys. Without it every complaint goes to an officer unclassified | (your key) |
| `DATABASE_URL` | Where the database is. Docker Compose sets it for you | `postgresql+psycopg://nivaran:nivaran@db:5432/nivaran` |
| `PUBLIC_API_BASE_URL` | The address people use to open the app. Used for mock work orders and for the link in emails | `http://localhost:8000` |

## Features that need an outside account

Each of these is optional. Without the key the feature is switched off or simulated, and the app says so.

| Setting | Feature | Without it |
|---|---|---|
| `GEMINI_API_KEY (or `LLM_PROVIDER=anthropic` with `ANTHROPIC_API_KEY`)` | AI intake, classification, summaries, suggestions | Complaints go to an officer; fixed texts are used |
| `LLM_BACKUP_API_KEY, LLM_BACKUP_BASE_URL, LLM_BACKUP_MODEL` | A second AI provider when the first one fails | No backup |
| `LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL` | A public trace of every complaint | No traces; the audit log still records every step |
| `SARVAM_API_KEY, STT_PROVIDER` | Speech to text on the server | Chrome and Edge use the browser's own recognition |
| `SMTP_ENABLED, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD` | Real emails to citizens. For Gmail: `true`, `smtp.gmail.com`, `587`, the Gmail address, and an **app password** of that account | Emails are recorded as simulated |
| `WEBHOOK_MODE=n8n, N8N_WEBHOOK_URL, N8N_NOTIFY_WEBHOOK_URL` | Work orders and escalations as emails with buttons, through n8n | A built-in mock department receives them |
| `SENSITIVE_REVIEWER_TOKEN` | A second officer login that may reveal protected contact details | Nobody can reveal them |

## Behaviour and thresholds (all have working defaults)

| Setting | Meaning | Default |
|---|---|---|
| `LLM_PROVIDER, GEMINI_MODEL, LLM_MODEL, LLM_EFFORT_DEFAULT` | Which AI provider and model | `gemini`, `gemini-3.5-flash-lite` |
| `LLM_MAX_CALLS_PER_MINUTE` | Keeps the app under the provider's free limit; 0 = no limit | `12` |
| `GATE_CONFIDENCE_THRESHOLD` | Below this confidence a complaint goes to an officer (rule R4) | `0.80` |
| `CONFIDENCE_W_MODEL, _MARGIN, _NEIGHBOURS, _COMPLETE` | The four parts of the confidence score | `0.40, 0.15, 0.35, 0.10` |
| `RAG_TOP_K, RAG_HYBRID` | How many similar past cases are looked up, and whether keyword search is added to vector search | `5`, `true` |
| `EMBEDDING_MODEL, EMBEDDING_DIM` | The local search model (runs on the CPU, no key) | `paraphrase-multilingual-MiniLM-L12-v2`, `384` |
| `DEDUP_SIMILARITY_SAME_LOCALITY, DEDUP_SIMILARITY_SAME_TALUKA, DEDUP_WINDOW_HOURS` | When two complaints are treated as one incident | `0.65`, `0.90`, `72` |
| `SLA_RISK_ESCALATE_AT, SLA_ESCALATE_MIN_ELAPSED, SLA_JOB_INTERVAL_SECONDS` | Deadline warnings and how often they are checked | `0.80`, `0.75`, `60` |
| `ESCALATION_DUTY_NAME, ESCALATION_LEVEL_NAMES` | Who each escalation level stands for (Extension 7) | Duty officer; Supervisor, Senior officer |
| `RECURRENCE_WINDOW_DAYS, RECURRENCE_MIN_COUNT` | When a place counts as a hotspot | `30`, `3` |
| `ROOT_CAUSE_LOOKBACK_DAYS, ROOT_CAUSE_MIN_EPISODES, ROOT_CAUSE_SAME_INCIDENT_DAYS, ROOT_CAUSE_FOLLOW_DAYS` | Returning problems and possible root causes (Extension 6) | `1095`, `3`, `14`, `60` |
| `CONFIRM_REMINDER_DAYS, QUESTION_REMINDER_HOURS, DRAFT_KEEP_DAYS` | Reminders to a silent citizen, and how long an unfinished report is kept (Extension 5) | `3`, `24`, `14` |
| `HANDOFF_LOOP_LIMIT` | How often departments may pass a task back before it is stopped (Extension 3) | `1` |
| `PHOTO_GPS_REQUIRED, PHOTO_GPS_MAX_AGE_HOURS, EVIDENCE_MAX_DISTANCE_M, EVIDENCE_CAMERA_UTC_OFFSET_MINUTES` | Checks on a repair photo (Extension 4) | `true`, `24`, `500`, `330` |
| `PHOTO_CHECK_ENABLED` | AI opinion on before and after photos; sends photos of ordinary complaints to the AI provider | `false` |
| `UPLOAD_DIR, UPLOAD_MAX_BYTES, UPLOAD_MAX_PER_TICKET` | Where photos are kept and their limits | `uploads`, 5 MB, `4` |
| `RATE_LIMIT_MESSAGES_PER_MINUTE, RATE_LIMIT_TICKETS_PER_DAY, RATE_LIMIT_CITIZENS_PER_HOUR` | Abuse limits; 0 switches one off | `30`, `30`, `120` |
| `SMALL_CELL_MIN` | Open figures hide any count smaller than this | `3` |
| `SURGE_*, QUIET_*, INSIGHTS_JOB_INTERVAL_SECONDS` | Notes on unusual rises and quiet areas | see `.env.example` |
| `EMAIL_VERIFICATION_REQUIRED` | Ask for a six-digit email code before the first sign-in. Needs the `SMTP_` values | `false` |
| `LANGFUSE_TRACES_PUBLIC` | Whether traces can be opened without a Langfuse login | `true` |
| `STT_PLACE_HINTS, TTS_PROVIDER, WHISPER_MODEL_SIZE` | Voice details | `true`, `browser`, `small` |
| `CONSENT_VERSION, HELPLINE_PHONE_DEMO, REPORT_UTC_OFFSET_MINUTES` | Privacy notice version, the demo helpline number, local time for reports | `2026-12`, `1800-000-0000`, `330` |
| `DEMO_MODE` | Enables the demo buttons (simulate time, load demo data) | `true` |
| `API_PORT, WEB_PORT, N8N_PORT, MAILPIT_PORT` | Ports on your computer, if the usual ones are taken | `8000`, `5173`, `5678`, `8025` |
| `DATA_DIR` | Folder with the three CSV files. Docker sets it; set it yourself when running without Docker | `01_Source_Code/Database/data` |

## For a hosted deployment

The live site runs as one container (`Other_Files/Dockerfile.deploy`) on Google Cloud Run with a hosted PostgreSQL.
There the same variables are entered in the host's settings page, never in a file:
`DATABASE_URL`, `GEMINI_API_KEY`, the Langfuse keys, a new `OFFICER_API_TOKEN`, `PUBLIC_API_BASE_URL` (the public
address) and, for real emails, the `SMTP_` values.

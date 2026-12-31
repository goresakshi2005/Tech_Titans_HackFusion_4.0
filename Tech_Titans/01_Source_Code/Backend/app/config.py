"""Application settings. Every name here is a variable from spec section 6 (.env.example),
plus DATA_DIR (docs/DECISIONS.md #2). Thresholds are never inlined elsewhere: read them from here."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", ".env"), env_file_encoding="utf-8", extra="ignore")

    # --- database ---
    DATABASE_URL: str = "postgresql+psycopg://nivaran:nivaran@db:5432/nivaran"
    DATA_DIR: Path = Field(default=REPO_ROOT / "data")
    # Photos on tickets (docs/DECISIONS.md #131). A Docker volume in the compose file.
    UPLOAD_DIR: Path = Field(default=REPO_ROOT / "uploads")
    # A built web app for the API to serve itself, in a one-container deployment (docs/DECISIONS.md #173). Unset: off.
    WEB_DIST: Path | None = None
    UPLOAD_MAX_BYTES: int = 5_000_000
    UPLOAD_MAX_PER_TICKET: int = 4  # per kind: before (citizen) and after (officer)
    # AI opinion on the before and after photos (docs/DECISIONS.md #154). Off by default: when it is on, the photos of
    # an ordinary complaint are sent to the AI provider. Never for a protected complaint. It never changes a status.
    PHOTO_CHECK_ENABLED: bool = False
    PHOTO_CHECK_MIN_CONFIDENCE: float = 0.6  # below this the opinion shown is "cannot tell"
    # Extension 4 (docs/DECISIONS.md #183): the evidence check on a photo of finished work.
    # GPS photos (docs/DECISIONS.md #198): a photo is accepted only with a position, read live or from the file.
    PHOTO_GPS_REQUIRED: bool = True
    PHOTO_GPS_MAX_AGE_HOURS: int = 24  # an uploaded file must have been taken within this time
    EVIDENCE_MAX_DISTANCE_M: int = 500  # further than this from the reported place counts as another location
    EVIDENCE_CAMERA_UTC_OFFSET_MINUTES: int = 330  # a camera writes local time with no zone; India is UTC+5:30

    # --- LLM ---
    LLM_PROVIDER: Literal["gemini", "anthropic"] = "gemini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    ANTHROPIC_API_KEY: str = ""
    LLM_MODEL: str = "claude-opus-5-5"  # the Anthropic model
    LLM_EFFORT_DEFAULT: str = "low"
    LLM_MAX_CALLS_PER_MINUTE: int = 0  # 0 = no limit; free tiers refuse calls above theirs
    # A second provider that answers when the first one fails (docs/DECISIONS.md #159). Any service with an
    # OpenAI-compatible chat endpoint and JSON-schema output; the defaults are Groq's. Off while the key is empty.
    LLM_BACKUP_API_KEY: str = ""
    LLM_BACKUP_BASE_URL: str = "https://api.groq.com/openai/v1"
    LLM_BACKUP_MODEL: str = "openai/gpt-oss-120b"
    LLM_BACKUP_REASONING_EFFORT: str = "low"  # empty = do not send the field (for services that reject it)

    # --- speech to text ---
    STT_PROVIDER: Literal["sarvam", "whisper_local", "disabled"] = "sarvam"
    SARVAM_API_KEY: str = ""
    SARVAM_STT_MODEL: str = "saaras:v3"
    STT_PLACE_HINTS: bool = True  # give Sarvam the place names from the history file as key terms (docs/DECISIONS.md #133)
    # Reading replies aloud. `browser`: the citizen's browser speaks, if it has a voice for the language.
    TTS_PROVIDER: Literal["browser", "disabled"] = "browser"
    WHISPER_MODEL_SIZE: str = "small"

    # --- embeddings ---
    EMBEDDING_MODEL: str = "paraphrase-multilingual-MiniLM-L12-v2"
    EMBEDDING_DIM: int = 384

    # --- policy / agents ---
    GATE_CONFIDENCE_THRESHOLD: float = 0.80
    # How much each signal counts towards the computed confidence (docs/DECISIONS.md #103).
    CONFIDENCE_W_MODEL: float = 0.40
    CONFIDENCE_W_MARGIN: float = 0.15
    CONFIDENCE_W_NEIGHBOURS: float = 0.35
    CONFIDENCE_W_COMPLETE: float = 0.10
    RAG_TOP_K: int = 5
    # Similar past cases: vector search fused with a keyword search (docs/DECISIONS.md #141). false = vector search alone.
    RAG_HYBRID: bool = True
    RAG_HYBRID_POOL: int = 50  # candidates taken from each of the two searches before they are fused
    DEDUP_SIMILARITY_SAME_LOCALITY: float = 0.65  # measured, docs/DECISIONS.md #49
    DEDUP_SIMILARITY_SAME_TALUKA: float = 0.90
    DEDUP_WINDOW_HOURS: int = 72  # for a complaint without a category, or a category without history
    DEDUP_WINDOW_MIN_HOURS: int = 48  # the window follows the category's usual time to fix, within these limits
    DEDUP_WINDOW_MAX_HOURS: int = 336
    RECURRENCE_WINDOW_DAYS: int = 30
    # Days after a proposed resolution before the citizen is reminded once. After twice that an officer may close it.
    CONFIRM_REMINDER_DAYS: int = 3
    # Extension 5 (docs/DECISIONS.md #181): hours before a citizen is reminded of an unanswered question, and days an
    # unfinished report is offered for resuming.
    QUESTION_REMINDER_HOURS: int = 24
    # How many times a task may come back, with no progress, to a department that already had it. At this number the
    # hand-offs stop and a senior officer decides (docs/DECISIONS.md #186). 1 = stopped at the first return (A -> B -> A).
    HANDOFF_LOOP_LIMIT: int = Field(default=1, ge=1)
    DRAFT_KEEP_DAYS: int = 14
    # A made-up helpline number, shown to a citizen whose complaint was reopened (docs/DECISIONS.md #191). The data
    # has no phone number, and this is not a real office: the screen says so.
    HELPLINE_PHONE_DEMO: str = "1800-000-0000"
    # Insight (docs/DECISIONS.md #115 to #119).
    SMALL_CELL_MIN: int = 3  # a public count below this is not shown
    REPORT_UTC_OFFSET_MINUTES: int = 330  # day boundaries in charts: India Standard Time
    INSIGHTS_JOB_INTERVAL_SECONDS: int = 3600  # 0 switches the job off
    SURGE_WINDOW_HOURS: int = 72
    SURGE_MIN_COUNT: int = 5
    SURGE_P_VALUE: float = 0.01
    QUIET_PERIOD_DAYS: int = 30
    QUIET_MIN_EXPECTED: float = 5.0
    QUIET_P_VALUE: float = 0.05
    # List prices of the model in use, per million tokens. Unset: the cost meter shows tokens only.
    LLM_PRICE_INPUT_USD: float | None = None
    LLM_PRICE_OUTPUT_USD: float | None = None
    USD_INR: float | None = None
    RECURRENCE_MIN_COUNT: int = 3
    # Extension 6 (docs/DECISIONS.md #184): a problem that returns after repairs, as opposed to one much-reported incident.
    ROOT_CAUSE_LOOKBACK_DAYS: int = 1095  # how far back complaints and history are read
    ROOT_CAUSE_MIN_EPISODES: int = 3  # separate episodes at one place before it is called recurring
    ROOT_CAUSE_SAME_INCIDENT_DAYS: int = 14  # an unrepaired problem reported again within this time is the same incident
    ROOT_CAUSE_FOLLOW_DAYS: int = 60  # another kind of complaint this soon after a repair is cited beside it
    SLA_RISK_ESCALATE_AT: float = 0.80
    SLA_ESCALATE_MIN_ELAPSED: float = 0.75  # share of the SLA that must have passed, docs/DECISIONS.md #63
    SLA_JOB_INTERVAL_SECONDS: int = 60  # 0 switches the job off
    # Who an escalation level stands for. Not in the data, so a setting (docs/DECISIONS.md #128). JSON list in .env.
    # Level 0 is the duty officer; each name here is one level above (docs/DECISIONS.md #180).
    ESCALATION_DUTY_NAME: str = "Duty officer"
    ESCALATION_LEVEL_NAMES: list[str] = ["Supervisor", "Senior officer"]
    SLA_BACKLOG_WEIGHT: float = 0.10  # most that an overloaded department adds to a ticket's risk

    # --- abuse limits (per API process; 0 switches one off) ---
    RATE_LIMIT_MESSAGES_PER_MINUTE: int = 30  # per citizen
    RATE_LIMIT_TICKETS_PER_DAY: int = 30  # per citizen
    RATE_LIMIT_CITIZENS_PER_HOUR: int = 120  # per network address

    # --- observability ---
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_BASE_URL: str = "https://cloud.langfuse.com"
    LANGFUSE_TRACES_PUBLIC: bool = True

    # --- actions ---
    WEBHOOK_MODE: Literal["mock", "n8n"] = "mock"
    N8N_WEBHOOK_URL: str = ""
    N8N_NOTIFY_WEBHOOK_URL: str = ""  # n8n workflow that emails the citizen; empty keeps email simulated (docs/DECISIONS.md #148)
    PUBLIC_API_BASE_URL: str = "http://localhost:8000"
    SMTP_ENABLED: bool = False
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    NOTIFY_FROM: str = "nivaran-demo@example.invalid"
    # Citizen accounts: ask for the six-digit email code before the first sign-in. Off until a mail server is set
    # up; while off, a new account is signed in at once (docs/DECISIONS.md #177).
    EMAIL_VERIFICATION_REQUIRED: bool = False

    # --- demo ---
    DEMO_MODE: bool = True
    # The version of the privacy notice shown before filing; stored with each citizen who saw it (docs/DECISIONS.md #137).
    CONSENT_VERSION: str = "2026-12"
    OFFICER_API_TOKEN: str = "change-me"
    SENSITIVE_REVIEWER_TOKEN: str = ""  # officer who may reveal protected contacts; empty = nobody

    @property
    def consent_version(self) -> str:
        """The notice a citizen agrees to. It is a different notice when photos may be read by the AI."""
        return self.CONSENT_VERSION + ("+photo-check" if self.PHOTO_CHECK_ENABLED else "")

    @property
    def llm_key(self) -> str:
        return self.GEMINI_API_KEY if self.LLM_PROVIDER == "gemini" else self.ANTHROPIC_API_KEY

    @property
    def llm_model(self) -> str:
        return self.GEMINI_MODEL if self.LLM_PROVIDER == "gemini" else self.LLM_MODEL

    @field_validator("OFFICER_API_TOKEN", "SENSITIVE_REVIEWER_TOKEN")
    @classmethod
    def _real_token(cls, value: str) -> str:
        """Docker Compose reads `NAME=   # comment` as the value "# comment", which would be a public password."""
        value = value.strip()
        return "" if value.startswith("#") else value


settings = Settings()

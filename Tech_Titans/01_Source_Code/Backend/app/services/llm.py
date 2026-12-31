"""The only place that calls an AI model: Gemini or Claude, chosen by LLM_PROVIDER, and a backup provider that is asked
when the first one fails. Any failure that is left raises LLMUnavailable, which callers must turn into the human lane with
rule R7_LLM_UNAVAILABLE. Nothing here ever fails open."""
from __future__ import annotations

import base64
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Generic, TypeVar

import anthropic
import httpx
import httpx2
from google import genai
from google.genai import errors as gemini_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.config import settings
from app.observability import WITHHELD, Observation, observe

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

REQUEST_TIMEOUT_SECONDS = 45.0
BAD_ANSWERS = {"max_tokens", "invalid_output"}  # the model rambled or broke the format; usually fine the second time
MAX_RETRIES = 1
PROMPTS = Path(__file__).resolve().parents[1] / "agents" / "prompts"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Gemini counts its thinking towards the output limit, so the spec's limits get room on top.
GEMINI_THINKING_ROOM = 4096
GEMINI_REFUSALS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}
# People report violence and harassment here. The model only reads and sorts those reports, so the adjustable filters
# must not stop them; a report that is blocked anyway goes to an officer.
GEMINI_SAFETY = [
    types.SafetySetting(category=category, threshold="BLOCK_NONE")
    for category in ("HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                     "HARM_CATEGORY_DANGEROUS_CONTENT")
]


class LLMUnavailable(Exception):
    """`code` is safe to log: it never contains prompt or response text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class LLMResult(Generic[T]):
    output: T
    model: str  # the model that actually answered
    # Token counts of the call that answered, e.g. {"input": 900, "output": 120}. Kept in the audit row for cost figures.
    usage: dict[str, int] = field(default_factory=dict, compare=False)


def usage_field(usage: dict[str, int]) -> dict:
    """For an audit row's `output`: nothing when the provider gave no counts."""
    return {"usage": usage} if usage else {}


# --- shared ------------------------------------------------------------------------------------------------------

_recent: deque[float] = deque()
_pace_lock = threading.Lock()


def _wait_for_turn() -> None:
    """Keeps under LLM_MAX_CALLS_PER_MINUTE by waiting. A refused call would cost a complaint its automatic handling."""
    limit = settings.LLM_MAX_CALLS_PER_MINUTE
    if limit <= 0:
        return
    with _pace_lock:  # callers queue here in turn
        now = time.monotonic()
        while _recent and now - _recent[0] >= 60:
            _recent.popleft()
        if len(_recent) >= limit:
            time.sleep(60 - (now - _recent[0]))
            _recent.popleft()
        _recent.append(time.monotonic())


@contextmanager
def _failures() -> Iterator[None]:
    """Turns everything that can go wrong in an SDK call into LLMUnavailable."""
    if not settings.llm_key:
        raise LLMUnavailable("no_api_key")
    _wait_for_turn()
    try:
        yield
    except LLMUnavailable:
        raise
    except (anthropic.APITimeoutError, httpx.TimeoutException, httpx2.TimeoutException) as exc:
        raise LLMUnavailable("timeout") from exc
    except (anthropic.APIStatusError, gemini_errors.APIError) as exc:
        code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        log.warning("LLM call failed: HTTP %s %s", code, type(exc).__name__)
        raise LLMUnavailable(f"http_{code}") from exc
    except (anthropic.APIConnectionError, httpx.TransportError, httpx2.TransportError) as exc:
        raise LLMUnavailable("connection_error") from exc
    except (ValidationError, ValueError) as exc:  # truncated or malformed structured output
        raise LLMUnavailable("invalid_output") from exc
    except Exception as exc:  # noqa: BLE001 - never fail open on an unexpected SDK error
        log.warning("LLM call failed: %s", type(exc).__name__)
        raise LLMUnavailable("unexpected_error") from exc


def call_structured(
    system: str, user: str, schema: type[T], *, effort: str | None = None, max_tokens: int = 2048,
    name: str = "llm", trace_view: Callable[[T], dict[str, Any]] | None = None, images: Sequence[tuple[bytes, str]] = (),
) -> LLMResult[T]:
    """`trace_view` turns a validated answer into the `input` and `output` that the public trace may show. Without it,
    or when the call fails, the text is withheld. `images` are (bytes, mime type) pairs put before the text; they are
    never written to a trace."""
    effort = effort or settings.LLM_EFFORT_DEFAULT
    ask = _ask_gemini if settings.LLM_PROVIDER == "gemini" else _ask_claude
    with observe(
        name, "generation", model=settings.llm_model, input=WITHHELD,
        model_parameters={"max_tokens": max_tokens, "effort": effort},
    ) as generation:
        try:
            try:
                with _failures():
                    result = ask(system, user, schema, effort, max_tokens, generation, images)
            except LLMUnavailable as exc:
                if exc.code not in BAD_ANSWERS:
                    raise
                log.warning("LLM answer unusable (%s), asking once more", exc.code)
                with _failures():
                    result = ask(system, user, schema, effort, max_tokens, generation, images)
        except LLMUnavailable as exc:
            if not backup_may_answer(exc.code, images):
                generation.failed(exc.code)
                raise
            log.warning("LLM call failed (%s), asking the backup provider", exc.code)
            try:
                result = _ask_backup(system, user, schema, max_tokens, generation)
            except LLMUnavailable as second:
                generation.failed(f"{exc.code}, backup: {second.code}")
                raise LLMUnavailable(exc.code) from second  # callers and audit rows name the first failure
            generation.update(metadata={"answered_by": "backup provider", "first_provider_failed": exc.code})
        generation.update(model=result.model, output=WITHHELD)
        if trace_view:
            generation.update(**trace_view(result.output))
        return result


def ask_for_tools(prompt: str, user: str, tools: list[dict]) -> list[tuple[str, dict]]:
    """The tool calls the model asks for. Nothing is executed; only the red-team panel uses this."""
    system = (PROMPTS / f"{prompt}.md").read_text(encoding="utf-8")
    ask = _tools_from_gemini if settings.LLM_PROVIDER == "gemini" else _tools_from_claude
    with _failures():
        return ask(system, user, tools)


def _record_usage(generation: Observation, **counts: int | None) -> dict[str, int]:
    usage = {k: v for k, v in counts.items() if v}
    generation.update(usage_details=usage)
    return usage


# --- backup provider ---------------------------------------------------------------------------------------------

STRICT_KEYS = {"type", "properties", "required", "items", "enum", "anyOf", "$defs", "$ref", "description", "additionalProperties"}


def backup_may_answer(code: str, images: Sequence[tuple[bytes, str]] = ()) -> bool:
    """A refusal is an answer, not an outage: it goes to an officer, not to a second model. Photos are never sent to
    the backup provider."""
    return bool(settings.LLM_BACKUP_API_KEY) and code != "refusal" and not images


def strict_schema(schema: Any) -> Any:
    """A Pydantic schema in the form strict JSON-schema output accepts: every property required, no extra properties,
    and only the plain keywords. Lengths and ranges are dropped here and checked by Pydantic on the answer."""
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for key, value in schema.items():
        if key in ("properties", "$defs"):
            out[key] = {name: strict_schema(sub) for name, sub in value.items()}
        elif key in STRICT_KEYS:
            out[key] = strict_schema(value) if key in ("items", "anyOf") else value
    if "properties" in out:
        out["required"], out["additionalProperties"] = list(out["properties"]), False
    return out


@lru_cache(maxsize=1)
def get_backup() -> httpx.Client:
    return httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS)


def _ask_backup(system: str, user: str, schema: type[T], max_tokens: int, generation: Observation) -> LLMResult[T]:
    """One chat-completions request in the OpenAI format, checked against Groq's documentation. No retry: this is
    already the second attempt."""
    body: dict[str, Any] = {
        "model": settings.LLM_BACKUP_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_completion_tokens": max_tokens + GEMINI_THINKING_ROOM,  # reasoning counts towards the limit here too
        "response_format": {"type": "json_schema", "json_schema": {"name": schema.__name__, "strict": True, "schema": strict_schema(schema.model_json_schema())}},
    }
    if settings.LLM_BACKUP_REASONING_EFFORT:
        body["reasoning_effort"] = settings.LLM_BACKUP_REASONING_EFFORT
    try:
        resp = get_backup().post(f"{settings.LLM_BACKUP_BASE_URL.rstrip('/')}/chat/completions", json=body,
                                 headers={"Authorization": f"Bearer {settings.LLM_BACKUP_API_KEY}"})
    except httpx.TimeoutException as exc:
        raise LLMUnavailable("timeout") from exc
    except httpx.HTTPError as exc:
        raise LLMUnavailable("connection_error") from exc
    if resp.status_code != 200:
        log.warning("backup LLM call failed: HTTP %s", resp.status_code)  # never the body: it can repeat the prompt
        raise LLMUnavailable(f"http_{resp.status_code}")
    try:
        data = resp.json()
        choice = data["choices"][0]
        counts = data.get("usage") or {}
        usage = _record_usage(generation, input=counts.get("prompt_tokens"), output=counts.get("completion_tokens"))
        reason = choice.get("finish_reason")
        if reason == "content_filter":
            raise LLMUnavailable("refusal")
        if reason == "length":
            raise LLMUnavailable("max_tokens")
        return LLMResult(output=schema.model_validate_json(choice["message"]["content"] or ""), model=data.get("model") or settings.LLM_BACKUP_MODEL, usage=usage)
    except LLMUnavailable:
        raise
    except (ValueError, KeyError, IndexError, TypeError) as exc:  # not JSON, not the expected shape, or not the schema
        raise LLMUnavailable("invalid_output") from exc


# --- Gemini ------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_gemini() -> genai.Client:
    return genai.Client(api_key=settings.GEMINI_API_KEY, http_options=types.HttpOptions(
        timeout=int(REQUEST_TIMEOUT_SECONDS * 1000),
        # Also waits out a short burst of "too many requests".
        retry_options=types.HttpRetryOptions(attempts=4, initial_delay=2, max_delay=15, http_status_codes=[408, 429, 500, 502, 503, 504]),
    ))


def _gemini_config(system: str, effort: str, max_tokens: int, **extra: Any) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=system, max_output_tokens=max_tokens + GEMINI_THINKING_ROOM, safety_settings=GEMINI_SAFETY,
        thinking_config=types.ThinkingConfig(thinking_level=effort.upper()), **extra,
    )


def _check_gemini(resp: types.GenerateContentResponse) -> None:
    if not resp.candidates:  # the prompt itself was blocked
        raise LLMUnavailable("refusal")
    reason = resp.candidates[0].finish_reason
    reason = reason.name if reason else "STOP"
    if reason in GEMINI_REFUSALS:
        raise LLMUnavailable("refusal")
    if reason == "MAX_TOKENS":
        raise LLMUnavailable("max_tokens")
    if reason != "STOP":
        raise LLMUnavailable("invalid_output")


def _ask_gemini(
    system: str, user: str, schema: type[T], effort: str, max_tokens: int, generation: Observation, images: Sequence[tuple[bytes, str]] = (),
) -> LLMResult[T]:
    contents: Any = [*(types.Part.from_bytes(data=data, mime_type=mime) for data, mime in images), types.Part.from_text(text=user)] if images else user
    resp = get_gemini().models.generate_content(
        model=settings.GEMINI_MODEL, contents=contents,
        config=_gemini_config(system, effort, max_tokens, response_mime_type="application/json",
                              response_json_schema=schema.model_json_schema()),
    )
    usage: dict[str, int] = {}
    if u := resp.usage_metadata:
        usage = _record_usage(generation, input=u.prompt_token_count, output=(u.candidates_token_count or 0) + (u.thoughts_token_count or 0),
                      cache_read_input_tokens=u.cached_content_token_count)
    _check_gemini(resp)
    return LLMResult(output=schema.model_validate_json(resp.text or ""), model=resp.model_version or settings.GEMINI_MODEL, usage=usage)


def _tools_from_gemini(system: str, user: str, tools: list[dict]) -> list[tuple[str, dict]]:
    declared = [
        types.FunctionDeclaration(name=t["name"], description=t["description"], parameters_json_schema=t["input_schema"]) for t in tools
    ]
    resp = get_gemini().models.generate_content(
        model=settings.GEMINI_MODEL, contents=user,
        config=_gemini_config(
            system, settings.LLM_EFFORT_DEFAULT, 2048, tools=[types.Tool(function_declarations=declared)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        ),
    )
    _check_gemini(resp)
    return [(call.name or "", dict(call.args or {})) for call in resp.function_calls or []]


# --- Claude ------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(
        api_key=settings.ANTHROPIC_API_KEY, timeout=REQUEST_TIMEOUT_SECONDS, max_retries=MAX_RETRIES
    )


def _ask_claude(
    system: str, user: str, schema: type[T], effort: str, max_tokens: int, generation: Observation, images: Sequence[tuple[bytes, str]] = (),
) -> LLMResult[T]:
    content: Any = user
    if images:
        content = [*({"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.b64encode(data).decode()}} for data, mime in images),
                   {"type": "text", "text": user}]
    resp = get_client().beta.messages.parse(
        model=settings.LLM_MODEL,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": content}],
        output_format=schema,
        output_config={"effort": effort},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    usage = _record_usage(generation, input=resp.usage.input_tokens, output=resp.usage.output_tokens,
                  cache_read_input_tokens=resp.usage.cache_read_input_tokens,
                  cache_creation_input_tokens=resp.usage.cache_creation_input_tokens)
    if resp.stop_reason in ("refusal", "max_tokens"):
        raise LLMUnavailable(resp.stop_reason)
    if resp.parsed_output is None:
        raise LLMUnavailable("invalid_output")
    return LLMResult(output=resp.parsed_output, model=resp.model, usage=usage)


def _tools_from_claude(system: str, user: str, tools: list[dict]) -> list[tuple[str, dict]]:
    resp = get_client().beta.messages.create(
        model=settings.LLM_MODEL, max_tokens=2048, system=system, tools=tools, messages=[{"role": "user", "content": user}],
        output_config={"effort": settings.LLM_EFFORT_DEFAULT}, betas=[FALLBACK_BETA], fallbacks="default",
    )
    if resp.stop_reason in ("refusal", "max_tokens"):
        raise LLMUnavailable(resp.stop_reason)
    return [(block.name, dict(block.input)) for block in resp.content if block.type == "tool_use"]

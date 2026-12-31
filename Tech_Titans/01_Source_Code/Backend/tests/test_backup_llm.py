"""The backup AI provider: asked only when the first provider fails, never after a refusal and never with photos.
If it fails too, the caller sees the first failure, so the complaint goes to an officer as before. No network."""
from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel, Field

from app.agents.schemas import Classification, IntakeDraft
from app.services import llm


class Out(BaseModel):
    word: str
    score: float | None = Field(default=None, ge=0, le=1)


def answer(content='{"word": "ok", "score": 0.5}', finish="stop", model="backup-model-1") -> dict:
    return {"id": "c1", "object": "chat.completion", "model": model, "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}}


@pytest.fixture
def providers(monkeypatch):
    """`seen = providers(first, backup)`: `first` is the first provider's failure code (None = it answers);
    `backup` handles the backup's HTTP request. Returns the requests the backup received."""
    def install(first: str | None, backup=lambda r: httpx.Response(200, json=answer())) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def primary(system, user, schema, effort, max_tokens, generation, images=()):
            if first:
                raise llm.LLMUnavailable(first)
            return llm.LLMResult(output=schema(word="first"), model="first-model")

        def wrapped(request):
            seen.append(request)
            return backup(request)

        client = httpx.Client(transport=httpx.MockTransport(wrapped))
        monkeypatch.setattr(llm.settings, "LLM_PROVIDER", "gemini")
        monkeypatch.setattr(llm.settings, "GEMINI_API_KEY", "first-key")
        monkeypatch.setattr(llm.settings, "LLM_MAX_CALLS_PER_MINUTE", 0)
        monkeypatch.setattr(llm.settings, "LLM_BACKUP_API_KEY", "backup-key")
        monkeypatch.setattr(llm, "_ask_gemini", primary)
        monkeypatch.setattr(llm, "get_backup", lambda: client)
        return seen

    return install


def test_backup_is_not_asked_while_the_first_provider_answers(providers):
    seen = providers(None)
    assert llm.call_structured("SYS", "USER", Out).model == "first-model" and seen == []


@pytest.mark.parametrize("code", ["http_429", "http_503", "timeout", "connection_error", "invalid_output", "max_tokens"])
def test_backup_answers_when_the_first_provider_fails(providers, code):
    seen = providers(code)
    result = llm.call_structured("SYS", "USER", Out, max_tokens=1024)
    assert result.output == Out(word="ok", score=0.5) and result.model == "backup-model-1"  # audit rows name the model that answered
    assert result.usage == {"input": 11, "output": 7}
    request, = seen
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions" and request.headers["authorization"] == "Bearer backup-key"
    body = json.loads(request.content)
    assert body["model"] == llm.settings.LLM_BACKUP_MODEL and body["reasoning_effort"] == "low"
    assert body["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]
    assert body["max_completion_tokens"] == 1024 + llm.GEMINI_THINKING_ROOM and "max_tokens" not in body
    assert body["response_format"]["type"] == "json_schema" and body["response_format"]["json_schema"]["strict"] is True
    schema = body["response_format"]["json_schema"]["schema"]
    assert schema["required"] == ["word", "score"] and schema["additionalProperties"] is False
    assert "minimum" not in json.dumps(schema) and "default" not in json.dumps(schema)


def test_no_key_for_the_first_provider_still_reaches_the_backup(providers, monkeypatch):
    seen = providers(None)
    monkeypatch.setattr(llm.settings, "GEMINI_API_KEY", "")
    assert llm.call_structured("SYS", "USER", Out).model == "backup-model-1" and len(seen) == 1


def test_a_refusal_is_never_retried_elsewhere(providers):
    seen = providers("refusal")
    with pytest.raises(llm.LLMUnavailable, match="refusal"):
        llm.call_structured("SYS", "USER", Out)
    assert seen == []


def test_photos_are_never_sent_to_the_backup(providers):
    seen = providers("http_429")
    with pytest.raises(llm.LLMUnavailable, match="http_429"):
        llm.call_structured("SYS", "USER", Out, images=[(b"\xff\xd8", "image/jpeg")])
    assert seen == []


def test_without_a_backup_key_nothing_changes(providers, monkeypatch):
    seen = providers("http_429")
    monkeypatch.setattr(llm.settings, "LLM_BACKUP_API_KEY", "")
    with pytest.raises(llm.LLMUnavailable, match="http_429"):
        llm.call_structured("SYS", "USER", Out)
    assert seen == []


def _slow(request):
    raise httpx.ReadTimeout("slow", request=request)


@pytest.mark.parametrize("backup", [
    lambda r: httpx.Response(429, json={"error": {"message": "USER repeated here", "type": "invalid_request_error"}}),
    lambda r: httpx.Response(200, json=answer(content="not json")),
    lambda r: httpx.Response(200, json=answer(content='{"word": "ok", "score": 7}')),  # outside the range Pydantic checks
    lambda r: httpx.Response(200, json=answer(content='{"word": "o', finish="length")),
    lambda r: httpx.Response(200, json=answer(content="", finish="content_filter")),
    lambda r: httpx.Response(200, json={"unexpected": True}),
    lambda r: httpx.Response(200, text="<html>"),
    _slow,
])
def test_when_both_fail_the_caller_sees_the_first_failure(providers, backup, caplog):
    seen = providers("http_503", backup)
    with pytest.raises(llm.LLMUnavailable) as exc:
        llm.call_structured("SYS", "USER", Out)
    assert exc.value.code == "http_503" and len(seen) == 1  # one attempt, no loop
    assert "USER" not in caplog.text  # the error body can repeat the prompt; it is never logged


def test_effort_field_can_be_left_out(providers, monkeypatch):
    seen = providers("timeout")
    monkeypatch.setattr(llm.settings, "LLM_BACKUP_REASONING_EFFORT", "")
    monkeypatch.setattr(llm.settings, "LLM_BACKUP_BASE_URL", "http://localhost:11434/v1/")
    llm.call_structured("SYS", "USER", Out)
    assert "reasoning_effort" not in json.loads(seen[0].content) and str(seen[0].url) == "http://localhost:11434/v1/chat/completions"


@pytest.mark.parametrize("schema", [IntakeDraft, Classification])
def test_real_schemas_become_strict(schema):
    def walk(node):  # `node` is one schema, never a map of names to schemas
        assert set(node) <= llm.STRICT_KEYS, set(node) - llm.STRICT_KEYS
        if "properties" in node:
            assert node["required"] == list(node["properties"]) and node["additionalProperties"] is False
        for child in [*node.get("properties", {}).values(), *node.get("$defs", {}).values(), *node.get("anyOf", [])]:
            walk(child)
        if isinstance(node.get("items"), dict):
            walk(node["items"])
    strict = llm.strict_schema(schema.model_json_schema())
    walk(strict)
    assert set(strict["properties"]) == set(schema.model_fields)


def test_ticket_is_filed_by_the_backup_and_the_audit_row_names_its_model(client, db, providers):
    """End to end through the real pipeline nodes: the first provider is down for every call."""
    from sqlalchemy import select

    from app.db.models import AuditLog, Ticket
    from tests.test_graph import category, draft

    replies = [draft(), category("C001")]

    def backup(request):
        body = json.loads(request.content)
        name = body["response_format"]["json_schema"]["name"]
        reply = next((r for r in replies if type(r).__name__ == name), None)
        if reply is None:
            return httpx.Response(500, json={"error": {"message": "x", "type": "server_error"}})
        return httpx.Response(200, json=answer(content=reply.model_dump_json(), model="backup-model-1"))

    providers("http_429", backup)
    headers = {"X-Citizen-Id": client.post("/api/citizens", json={}).json()["citizen_id"]}
    session = client.post("/api/intake/sessions", json={}, headers=headers).json()["session_id"]
    client.post(f"/api/intake/{session}/message", json={"text": "There is a big pothole on the main road in Vazirabad, Nanded."}, headers=headers)
    ticket_id = client.post(f"/api/intake/{session}/confirm", json={}, headers=headers).json()["ticket_id"]
    db.expire_all()
    ticket = db.get(Ticket, ticket_id)
    assert ticket.category_id == "C001"
    models = {r.step: r.model for r in db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.model.is_not(None)))}
    assert models.get("classify") == "backup-model-1"

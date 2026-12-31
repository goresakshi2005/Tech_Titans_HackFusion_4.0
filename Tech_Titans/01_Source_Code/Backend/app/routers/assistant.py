"""The officer's assistant (docs/DECISIONS.md #196): ask the console in words, typed or spoken."""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.db.session import get_db
from app.routers.review import require_officer
from app.services import assistant, stt

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

Language = Literal["auto", "en", "hi", "mr"]


class Turn(BaseModel):
    """An earlier request of this conversation, as the reply named it: the tool, its arguments and what was shown."""
    model_config = ConfigDict(extra="ignore")
    tool: str = Field(max_length=40)
    args: dict = Field(default_factory=dict)
    shown: list[str] = Field(default_factory=list, max_length=assistant.SHOWN)


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=assistant.MAX_TEXT)
    language: Language = "auto"
    history: list[Turn] = Field(default_factory=list, max_length=8)
    current_ticket: str | None = Field(default=None, max_length=20, description="The complaint open on the officer's screen, if any.")


@router.post("")
def ask(body: Ask, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """One request in English, Hindi or Marathi; one reply in the same language. The reply is written by code from a
    read-only look-up: a list, counts, one complaint, today's numbers or a page to open. Nothing is changed, and no
    name, contact detail or complaint text is returned. Asked for a change, the reply is `kind: "confirm"` with a
    `proposal`: its `body` is what `POST /api/review/{ticket_id}/action` takes, to be sent only when the officer
    confirms. "Yes" or "no" comes back as `kind: "answer"`."""
    reply = assistant.answer(db, body.text, role=role, language=body.language, history=[t.model_dump() for t in body.history], current=body.current_ticket)
    db.commit()
    return reply


VOICE_BODY = {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["audio"], "properties": {
        "audio": {"type": "string", "format": "binary", "description": "webm, ogg, mp4 or wav, at most 30 seconds"},
        "language": {"type": "string", "enum": ["auto", "en", "hi", "mr"]},
        "history": {"type": "string", "description": "The same list as the typed request takes, as JSON text."},
        "current_ticket": {"type": "string"}}}}}}}


@router.post("/voice", openapi_extra=VOICE_BODY)
async def ask_by_voice(request: Request, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """The same, spoken: the recording is turned into text by this system's speech-to-text and is not kept. `heard`
    in the reply is the text that was understood."""
    async with request.form(max_files=1, max_fields=4, max_part_size=stt.MAX_BYTES) as form:
        upload = form.get("audio")
        if not isinstance(upload, UploadFile):
            raise HTTPException(422, "send the recording as the file field 'audio'")
        audio = await upload.read(stt.MAX_BYTES + 1)
        language = form.get("language") if form.get("language") in ("en", "hi", "mr") else "auto"
        current = str(form.get("current_ticket") or "")[:20] or None
        try:
            history = [Turn.model_validate(t).model_dump() for t in json.loads(str(form.get("history") or "[]"))][:8]
        except (ValueError, TypeError):
            history = []
    if len(audio) > stt.MAX_BYTES:
        raise HTTPException(413, "the recording is too large")
    words = assistant.TEXT[language if language != "auto" else "en"]
    try:
        heard = stt.transcribe(audio, keyterms=assistant.keyterms(db))
    except stt.BadAudio:
        return {"language": language if language != "auto" else "en", "heard": None, "tool": None, "kind": "text", "text": words["unheard"], "total": 0}
    except stt.STTUnavailable:
        return {"language": language if language != "auto" else "en", "heard": None, "tool": None, "kind": "text", "text": words["no_voice"], "total": 0}
    reply = assistant.answer(db, heard.text, role=role, language=language, history=history, by_voice=True, current=current)
    db.commit()
    return reply

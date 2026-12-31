"""Structured outputs of the LLM calls (spec 9.3)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Language = Literal["en", "hi", "mr"]
Urgency = Literal["low", "medium", "high"]


class IntakeDraft(BaseModel):
    language: Language
    description_en: str
    description_original: str
    description_redacted: str
    category_guess: str
    taluka: str | None
    locality: str | None
    urgency: Urgency
    affected_scope: Literal["individual", "street", "locality", "village_or_ward"]
    sentiment: Literal["calm", "frustrated", "angry", "distressed"]
    risk_signals: list[
        Literal["threat_to_life", "violence", "self_harm", "child_involved", "harassment", "medical_emergency"]
    ]
    injection_suspected: bool
    missing_fields: list[Literal["location", "description", "time", "contact"]]
    clarifying_question: str | None
    confirmation_summary: str


class StoredDraft(IntakeDraft):
    """IntakeDraft plus the bookkeeping kept in intake_sessions.draft. Never sent to the LLM."""

    llm_unavailable: bool = False
    needs_clarification: bool = False
    ticket_id: str | None = None

    def intake_draft(self) -> IntakeDraft:
        return IntakeDraft(**self.model_dump(include=set(IntakeDraft.model_fields)))


class CategoryAlternative(BaseModel):
    category_id: str
    confidence: float


class Classification(BaseModel):
    category_id: str | None
    confidence: float
    rationale: str
    alternatives: list[CategoryAlternative]


class EvidenceSummary(BaseModel):
    summary: str
    typical_resolution_days: float | None
    cited_case_ids: list[str]
    confidence: Literal["low", "medium", "high"]


class WhyCard(BaseModel):
    text: str


class PhotoCheck(BaseModel):
    """The AI's opinion on a before photo and an after photo. Advice for a human; it decides nothing."""
    verdict: Literal["looks_fixed", "not_fixed", "cannot_tell"]
    same_place: Literal["yes", "no", "unclear"]
    confidence: float = Field(ge=0, le=1)
    note: str = Field(max_length=400)


class DraftReply(BaseModel):
    text: str


class FeedbackReview(BaseModel):
    """What the AI makes of a citizen's "not fixed" answer. Advice for an officer; it changes nothing."""
    kind: Literal["work_not_done", "partly_done", "slow", "staff_behaviour", "different_problem", "unclear"]
    suggestion: Literal["work_again", "close_with_note"]
    reason: str
    note: str


class IncidentBrief(BaseModel):
    likely_cause: str
    affected_area: str
    suggested_action: str
    cited_ticket_ids: list[str]


class Briefing(BaseModel):
    text: str

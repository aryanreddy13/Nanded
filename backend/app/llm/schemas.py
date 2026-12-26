"""Structured outputs for every LLM call. Fields carry decision summaries, never chain-of-thought."""
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.models import Priority

Lang = Literal["mr", "hi", "en"]


class IntakeDraftLLM(BaseModel):
    category_id: str | None = None
    other_category_ids: list[str] = Field(default_factory=list)
    description: str
    taluka: str | None = None
    locality: str | None = None
    urgency: Literal["low", "medium", "high", "critical"] = "medium"
    missing_details: list[str] = Field(default_factory=list)
    language: Lang = "en"
    confidence: float = Field(ge=0, le=1)
    summary_en: str = Field(default="", max_length=200)
    english_text: str = Field(default="", max_length=2500)
    sentiment: Literal["calm", "frustrated", "distressed", "angry"] = "calm"


class TranslatedLinesLLM(BaseModel):
    """The same lines, in the same order, in the language asked for."""
    lines: list[str]


class FollowUpLLM(BaseModel):
    question: str


class AuditLLM(BaseModel):
    category_id: str
    department_id: str
    priority: Priority
    sensitive: bool
    confidence: float = Field(ge=0, le=1)
    reasoning_summary: str = Field(max_length=500)


class DuplicateJudgeLLM(BaseModel):
    same_issue: bool
    confidence: float = Field(ge=0, le=1)
    reasoning_summary: str = Field(max_length=500)


class ClosureConsistencyLLM(BaseModel):
    addresses_complaint: bool
    paperwork_only: bool
    confidence: float = Field(ge=0, le=1)
    reasoning_summary: str = Field(max_length=500)


class ReplyDraftLLM(BaseModel):
    text: str
    language: Lang


class AgentActionLLM(BaseModel):
    action: Literal["close", "route", "request_info", "escalate", "none"]
    target_id: str | None = None
    reasoning_summary: str = Field(max_length=500)
    confidence: float = Field(ge=0, le=1)


class SevakReplyLLM(BaseModel):
    """Short plain Sevak AI answer grounded strictly in active domain CSVs and app rules."""
    intent: Literal["help", "catalog", "status", "complaint", "emergency", "unsure"]
    reply: str = Field(max_length=700)
    confidence: float = Field(ge=0, le=1)
    reasoning_summary: str = Field(default="", max_length=250)

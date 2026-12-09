"""Ledger record schemas (RULE-5). AI actions carry model, confidence and the policy rule applied."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AIRecord(BaseModel):
    actor: Literal["AI_SYSTEM"]
    model: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    timestamp: datetime
    reasoning_summary: str = Field(max_length=500)
    tool: str = Field(min_length=1)
    record_id: str = Field(min_length=1)
    policy_rule: str | None
    decision: str = Field(min_length=1)


class HumanRecord(BaseModel):
    actor: Literal["HUMAN"]
    user_id: str = Field(min_length=1)
    timestamp: datetime
    tool: str = Field(min_length=1)
    record_id: str = Field(min_length=1)
    decision: str = Field(min_length=1)
    note: str | None = None

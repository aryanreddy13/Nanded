"""Strict Pydantic request/response schemas for Sarvam voice integration."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator


LangCode = Literal["hi", "mr", "en"]


class HealthOut(BaseModel):
    status: Literal["ok"]
    backend_reachable: bool
    domain: str | None = None


class VoiceDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interaction_id: str = Field(min_length=1, max_length=128)
    complaint_ref: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=2000)
    language: LangCode = "en"
    draft_id: str | None = Field(default=None, max_length=100)

    @field_validator("draft_id", mode="before")
    @classmethod
    def _normalize_empty_draft_id(cls, v):
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            return s if s else None
        return v

    @field_validator("interaction_id", "complaint_ref", "text")
    @classmethod
    def _strip_non_empty(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("value must not be blank")
        return s


class CategoryInfo(BaseModel):
    category_id: str
    label: str
    confidence: float


class LocationInfo(BaseModel):
    taluka: str | None = None
    locality: str | None = None
    out_of_jurisdiction: bool = False
    allow_unverified_location: bool = False
    detected_place: str | None = None


class VoiceDraftOut(BaseModel):
    draft_id: str
    language: str
    ready_to_confirm: bool
    missing_details: list[str]
    follow_up: str | None
    reply_text: str
    category_suggestion: CategoryInfo | None = None
    location: LocationInfo
    emergency: bool = False
    emergency_banner: str | None = None
    protected_case: bool = False


class VoiceSubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interaction_id: str = Field(min_length=1, max_length=128)
    complaint_ref: str = Field(min_length=1, max_length=64)
    draft_id: str | None = Field(default=None, max_length=100)
    confirm: StrictBool
    allow_unverified_location: bool = False

    @field_validator("draft_id", mode="before")
    @classmethod
    def _normalize_empty_draft_id(cls, v):
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            return s if s else None
        return v

    @field_validator("interaction_id", "complaint_ref")
    @classmethod
    def _strip_non_empty(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("value must not be blank")
        return s


class VoiceSubmitOut(BaseModel):
    grievance_id: str
    status: str
    registration_success: bool
    resubmission: bool = False
    protected_case: bool = False
    case_token: str | None = None

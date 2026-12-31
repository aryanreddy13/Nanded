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
    user_identifier: str | None = Field(default=None, max_length=256)  # Sarvam's, for finding the call again; kept only as HMAC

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


class SameCase(BaseModel):
    grievance_id: str
    people: int | None = None


class Registered(BaseModel):
    grievance_id: str
    status: str
    joined: bool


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
    same_case: SameCase | None = None  # read out: may this be the same problem? The caller answers same, I need help, or different
    registered: Registered | None = None  # the caller joined a case or got one of their own: nothing is left to submit
    resume_code: str | None = None  # for continuing in a new call if this one breaks off; None: that is not possible


def draft_out(data: dict, language: str) -> VoiceDraftOut:
    """What the agent gets to know of the backend's draft."""
    cat_raw, loc_raw = data.get("category_suggestion"), data.get("location") or {}
    return VoiceDraftOut(
        draft_id=str(data["draft_id"]),
        language=str(data.get("language") or language),
        ready_to_confirm=bool(data.get("ready_to_confirm")),
        missing_details=[str(x) for x in (data.get("missing_details") or [])],
        follow_up=data.get("follow_up"),
        reply_text=str(data.get("reply_text") or ""),
        category_suggestion=CategoryInfo(
            category_id=str(cat_raw["category_id"]),
            label=str(cat_raw["label"]),
            confidence=float(cat_raw["confidence"]),
        ) if isinstance(cat_raw, dict) and cat_raw.get("category_id") else None,
        location=LocationInfo(
            taluka=loc_raw.get("taluka"),
            locality=loc_raw.get("locality"),
            out_of_jurisdiction=bool(data.get("out_of_jurisdiction")),
            allow_unverified_location=bool(data.get("allow_unverified_location")),
            detected_place=data.get("detected_place"),
        ),
        emergency=bool(data.get("emergency")),
        emergency_banner=data.get("emergency_banner"),
        protected_case=bool(data.get("shield")),
    )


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

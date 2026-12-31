"""Strict Pydantic request/response schemas for Sarvam voice integration."""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator, model_validator


LangCode = Literal["hi", "mr", "en"]
AnswerValue = StrictBool | StrictInt | StrictStr


class HealthOut(BaseModel):
    status: Literal["ok"]
    backend_reachable: bool
    domain: str | None = None


class VoiceDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interaction_id: str = Field(min_length=1, max_length=128)
    complaint_ref: str = Field(min_length=1, max_length=64)
    text: str = Field(default="", max_length=2000)
    language: LangCode = "en"
    draft_id: str | None = Field(default=None, max_length=100)
    user_identifier: str | None = Field(default=None, max_length=256)  # Sarvam's, for finding the call again; kept only as HMAC
    answers: dict[str, AnswerValue] | None = Field(default=None, max_length=50)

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

    @field_validator("text", mode="before")
    @classmethod
    def _strip_text(cls, v):
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _require_text_or_answers(self):
        if not self.text and not self.answers:
            raise ValueError("value must not be blank")
        return self


class VoiceAnswersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interaction_id: str = Field(min_length=1, max_length=128)
    complaint_ref: str = Field(min_length=1, max_length=64)
    draft_id: str | None = Field(default=None, max_length=100)
    language: LangCode = "en"
    answers: dict[str, AnswerValue] = Field(min_length=1, max_length=50)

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


class CategoryInfo(BaseModel):
    category_id: str
    label: str
    confidence: float


class LocationInfo(BaseModel):
    taluka: str | None = None
    locality: str | None = None
    place_text: str = ""
    out_of_jurisdiction: bool = False
    outside_area: bool = False
    allow_unverified_location: bool = False
    detected_place: str | None = None


class LocationChoice(BaseModel):
    id: str
    label: str
    group: str = ""


class PolicyOption(BaseModel):
    value: str
    label: dict[str, str] = {}


class PolicyQuestion(BaseModel):
    id: str
    type: str
    prompt: dict[str, str] = {}
    low: int | None = None
    high: int | None = None
    options: list[PolicyOption] = []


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
    description: str = ""
    ready_to_confirm: bool
    missing_details: list[str]
    follow_up: str | None
    reply_text: str
    category_suggestion: CategoryInfo | None = None
    location: LocationInfo
    supervisor_review_permitted: bool = False
    supervisor_review_reason: str | None = None
    location_choices: list[LocationChoice] = []
    questions: list[PolicyQuestion] = []
    asking: str | None = None
    answers: dict[str, Any] = {}
    emergency: bool = False
    emergency_banner: str | None = None
    protected_case: bool = False
    same_case: SameCase | None = None  # read out: may this be the same problem? The caller answers same, I need help, or different
    registered: Registered | None = None  # the caller joined a case or got one of their own: nothing is left to submit
    resume_code: str | None = None  # for continuing in a new call if this one breaks off; None: that is not possible


class VoiceSubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interaction_id: str = Field(min_length=1, max_length=128)
    complaint_ref: str = Field(min_length=1, max_length=64)
    draft_id: str | None = Field(default=None, max_length=100)
    confirm: StrictBool
    allow_unverified_location: bool = False
    language: LangCode | None = None
    answers: dict[str, AnswerValue] | None = Field(default=None, max_length=50)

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
    grievance_id: str | None = None
    status: str
    registration_success: bool
    resubmission: bool = False
    protected_case: bool = False
    case_token: str | None = None
    description: str | None = None
    missing_details: list[str] = []
    follow_up: str | None = None
    reply_text: str | None = None
    supervisor_review_permitted: bool = False
    supervisor_review_reason: str | None = None
    location: LocationInfo | None = None
    location_choices: list[LocationChoice] = []
    questions: list[PolicyQuestion] = []
    asking: str | None = None


_MAX_LOCATION_CHOICES = 25


def extract_location_choices(data: dict) -> list[LocationChoice]:
    """Return service-area location choices (plus any ambiguous candidates) without flooding voice prompts."""
    raw = [o for o in (data.get("taluka_options") or []) if isinstance(o, dict) and o.get("id")]
    if not raw:
        return []
    if len(raw) <= _MAX_LOCATION_CHOICES:
        return [LocationChoice(id=str(o["id"]), label=str(o.get("label") or o["id"]), group=str(o.get("group") or "")) for o in raw]

    # places.options() places leading ambiguous district matches first, then the contiguous portal home group, then 300+ state talukas.
    group_counts: dict[str, int] = {}
    home_group: str | None = None
    for o in raw[:30]:
        grp = str(o.get("group") or "")
        if not grp:
            continue
        group_counts[grp] = group_counts.get(grp, 0) + 1
        if group_counts[grp] >= 3:
            home_group = grp
            break

    selected: list[dict] = []
    seen_home = False
    for o in raw:
        grp = str(o.get("group") or "")
        if home_group is None:
            selected.append(o)
        elif grp == home_group:
            seen_home = True
            selected.append(o)
        elif not seen_home:
            selected.append(o)
        else:
            break
        if len(selected) >= _MAX_LOCATION_CHOICES:
            break
    return [LocationChoice(id=str(o["id"]), label=str(o.get("label") or o["id"]), group=str(o.get("group") or "")) for o in selected]


def extract_questions(data: dict) -> list[PolicyQuestion]:
    out: list[PolicyQuestion] = []
    for q in data.get("questions") or []:
        if not isinstance(q, dict) or not q.get("id"):
            continue
        opts = [
            PolicyOption(value=str(o["value"]), label={str(k): str(v) for k, v in (o.get("label") or {}).items()})
            for o in (q.get("options") or [])
            if isinstance(o, dict) and "value" in o
        ]
        out.append(
            PolicyQuestion(
                id=str(q["id"]),
                type=str(q.get("type") or "text"),
                prompt={str(k): str(v) for k, v in (q.get("prompt") or {}).items()},
                low=q.get("low"),
                high=q.get("high"),
                options=opts,
            )
        )
    return out


def supervisor_review_status(data: dict) -> tuple[bool, str | None]:
    """Explicit supervisor-review eligibility aligned strictly with backend policy flags."""
    loc = data.get("location") or {}
    if data.get("outside_area"):
        return True, "outside_service_area"
    if data.get("allow_unverified_location") and not loc.get("taluka"):
        return True, "unrecognised_location" if data.get("out_of_jurisdiction") else "unverified_location"
    return False, None


def format_question_prompt(q: PolicyQuestion, lang: str) -> str:
    base = q.prompt.get(lang) or q.prompt.get("en") or q.id
    if q.options:
        opts = ", ".join(o.label.get(lang) or o.label.get("en") or o.value for o in q.options)
        return f"{base} ({opts})"
    if q.type == "integer" and q.low is not None and q.high is not None:
        return f"{base} ({q.low}-{q.high})"
    return base


def _loc_info(data: dict) -> LocationInfo:
    loc_raw = data.get("location") or {}
    return LocationInfo(
        taluka=loc_raw.get("taluka"),
        locality=loc_raw.get("locality"),
        place_text=str(data.get("place_text") or ""),
        out_of_jurisdiction=bool(data.get("out_of_jurisdiction")),
        outside_area=bool(data.get("outside_area")),
        allow_unverified_location=bool(data.get("allow_unverified_location")),
        detected_place=data.get("detected_place"),
    )


def _invalid_answer_msg(questions: list[PolicyQuestion], invalid_fields: list[str], lang: str) -> tuple[str, str | None]:
    target = next((q for q in questions if q.id in invalid_fields), questions[0] if questions else None)
    q_text = format_question_prompt(target, lang) if target else ", ".join(invalid_fields)
    msg = {
        "en": f"Please provide a valid answer for: {q_text}",
        "hi": f"कृपया इसके लिए सही उत्तर दें: {q_text}",
        "mr": f"कृपया या प्रश्नासाठी योग्य उत्तर द्या: {q_text}",
    }.get(lang, f"Please provide a valid answer for: {q_text}")
    return msg, (target.id if target else (invalid_fields[0] if invalid_fields else None))


def draft_out(data: dict, language: str, *, invalid_fields: list[str] | None = None) -> VoiceDraftOut:
    """What the agent gets to know of the backend's draft."""
    cat_raw = data.get("category_suggestion")
    lang = str(data.get("language") or language)
    sup_ok, sup_reason = supervisor_review_status(data)
    questions = extract_questions(data)
    follow_up = data.get("follow_up")
    reply_text = str(data.get("reply_text") or "")
    asking = data.get("asking")

    if invalid_fields:
        msg, ask_id = _invalid_answer_msg(questions, invalid_fields, lang)
        follow_up = msg
        reply_text = msg
        asking = ask_id or asking

    return VoiceDraftOut(
        draft_id=str(data["draft_id"]),
        language=lang,
        description=str(data.get("description") or ""),
        ready_to_confirm=bool(data.get("ready_to_confirm")),
        missing_details=[str(x) for x in (data.get("missing_details") or [])],
        follow_up=follow_up,
        reply_text=reply_text,
        category_suggestion=CategoryInfo(
            category_id=str(cat_raw["category_id"]),
            label=str(cat_raw["label"]),
            confidence=float(cat_raw["confidence"]),
        ) if isinstance(cat_raw, dict) and cat_raw.get("category_id") else None,
        location=_loc_info(data),
        supervisor_review_permitted=sup_ok,
        supervisor_review_reason=sup_reason,
        location_choices=extract_location_choices(data),
        questions=questions,
        asking=asking,
        answers=dict(data.get("answers") or {}),
        emergency=bool(data.get("emergency")),
        emergency_banner=data.get("emergency_banner"),
        protected_case=bool(data.get("shield")),
    )


def needs_info_submit_out(
    data: dict,
    language: str,
    *,
    allow_unverified_requested: bool = False,
    invalid_fields: list[str] | None = None,
) -> VoiceSubmitOut:
    """Structured non-error response when more information or policy confirmation is needed before registration."""
    lang = str(data.get("language") or language)
    sup_ok, sup_reason = supervisor_review_status(data)
    loc = _loc_info(data)
    choices = extract_location_choices(data)
    questions = extract_questions(data)
    asking = data.get("asking")

    if invalid_fields:
        msg, ask_id = _invalid_answer_msg(questions, invalid_fields, lang)
        asking = ask_id or asking
    elif questions and not data.get("emergency"):
        q = questions[0]
        asking = asking or q.id
        q_text = format_question_prompt(q, lang)
        if allow_unverified_requested and sup_ok:
            msg = {
                "en": f"Before submitting this for supervisor review, please answer: {q_text}",
                "hi": f"पर्यवेक्षक समीक्षा के लिए भेजने से पहले कृपया यह जानकारी दें: {q_text}",
                "mr": f"पर्यवेक्षक तपासणीसाठी पाठवण्यापूर्वी कृपया या प्रश्नाचे उत्तर द्या: {q_text}",
            }.get(lang, f"Before submitting this for supervisor review, please answer: {q_text}")
        else:
            msg = {
                "en": f"Please answer this required question before submitting: {q_text}",
                "hi": f"शिकायत दर्ज करने से पहले कृपया यह आवश्यक जानकारी दें: {q_text}",
                "mr": f"तक्रार सादर करण्यापूर्वी कृपया या आवश्यक प्रश्नाचे उत्तर द्या: {q_text}",
            }.get(lang, f"Please answer this required question before submitting: {q_text}")
    elif allow_unverified_requested and not sup_ok:
        base = str(data.get("follow_up") or data.get("reply_text") or "").strip()
        msg = {
            "en": f"Supervisor review without a valid service-area location is not permitted under current policy for this draft. {base}".strip(),
            "hi": f"इस शिकायत के लिए अभी बिना मान्य सेवा क्षेत्र स्थान के पर्यवेक्षक समीक्षा की अनुमति नहीं है। {base}".strip(),
            "mr": f"या तक्रारीसाठी अद्याप वैध सेवा क्षेत्र ठिकाणाशिवाय पर्यवेक्षक तपासणीस परवानगी नाही. {base}".strip(),
        }.get(lang, base)
    elif sup_ok and not allow_unverified_requested and not loc.taluka:
        place = loc.detected_place or ""
        if place:
            msg = {
                "en": f"{place} is outside the configured Nanded service area. Please choose an available Nanded taluka, or confirm if you want to submit this for supervisor review.",
                "hi": f"{place} नांदेड़ सेवा क्षेत्र के बाहर है। कृपया उपलब्ध नांदेड़ तालुका चुनें, या बताएं कि क्या आप इसे पर्यवेक्षक समीक्षा के लिए जमा करना चाहते हैं।",
                "mr": f"{place} हे नांदेड सेवा क्षेत्राबाहेर आहे. कृपया उपलब्ध नांदेड तालुका निवडा, किंवा पर्यवेक्षक तपासणीसाठी सादर करायचे असल्यास पुष्टी करा.",
            }.get(lang, str(data.get("follow_up") or data.get("reply_text") or ""))
        else:
            msg = str(data.get("follow_up") or data.get("reply_text") or "")
    else:
        msg = str(data.get("follow_up") or data.get("reply_text") or "")

    return VoiceSubmitOut(
        grievance_id=None,
        status="NEEDS_MORE_INFO",
        registration_success=False,
        resubmission=False,
        protected_case=bool(data.get("shield")),
        case_token=None,
        description=str(data.get("description") or ""),
        missing_details=[str(x) for x in (data.get("missing_details") or [])],
        follow_up=msg,
        reply_text=msg,
        supervisor_review_permitted=sup_ok,
        supervisor_review_reason=sup_reason,
        location=loc,
        location_choices=choices,
        questions=questions,
        asking=asking,
    )

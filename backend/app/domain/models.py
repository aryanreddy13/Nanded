"""Typed domain configuration. Every value here is read from config/ or data/, never hard-coded."""
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class Priority(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Category(_Frozen):
    category_id: str
    category: str
    subcategory: str
    responsible_department_id: str
    responsible_department: str
    default_assignee: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    default_priority: Priority
    auto_resolution_allowed: bool
    policy_note: str = ""
    required_fields: tuple[str, ...] = ()  # intake questions of the active policy (app/rules)
    evidence_mode: str | None = None  # before_after | officer_note; None: the original evidence rules
    escalation_hours: tuple[int, int] | None = None  # at supervisor and at senior officer level
    require_review: bool = False  # a local rule wants a person to decide here
    rework_sla_days: int | None = None  # after a reopening; None: the domain's default


class Department(_Frozen):
    department_id: str
    department_name: str
    service_scope: str
    jurisdiction_type: str
    jurisdiction_talukas: list[str]
    contact_email_demo: str
    contact_channel: str
    mock_webhook_id: str
    is_real_contact: bool


class LocalRule(_Frozen):
    """What a policy changes for one category in one taluka."""
    department_id: str
    sla_days: int
    require_review: bool


class FieldDef(_Frozen):
    """One extra question about a complaint."""
    field_id: str
    prompt: str
    type: str  # text | integer | boolean | enum
    low: int | None = None
    high: int | None = None
    options: tuple[str, ...] = ()


class Officer(_Frozen):
    officer_id: str
    name: str
    department_id: str
    jurisdiction_talukas: list[str]
    qualifications: list[str]
    max_load: int
    level: int
    supervisor_id: str | None = None


class Locality(_Frozen):
    taluka: str
    locality: str
    lat: float
    lon: float
    synthetic: bool


class Place(_Frozen):
    """A taluka of the state a citizen may name. Only the domain's own talukas have officers here."""
    id: str  # the name, with its district when several districts have a taluka of that name
    name: str
    name_mr: str
    district: str
    district_mr: str
    aliases: list[str] = []
    needs_cue: list[str] = []  # forms that are also ordinary words
    lat: float | None = None  # roughly its main town; for the map
    lon: float | None = None


class EscalationLevel(_Frozen):
    level: int
    role: str


class DuplicateConfig(_Frozen):
    """Duplicate narrowing and FCAW thresholds (plan Global Constraints)."""
    h3_resolution: int = 8
    suggest_threshold: float = 0.75      # >= : suggest without the LLM judge
    judge_threshold: float = 0.60        # [judge, suggest): LLM judge, then suggest for a human
    max_suggestions: int = 3


class ClosureConfig(_Frozen):
    """Closure verification (spec 5.8). Paperwork phrases mark notes that describe forwarding, not fixing."""
    geo_tolerance_km: float = 2.0
    fast_closure_fraction: float = 0.25  # closed in under this share of the category's median days = too fast
    paperwork_phrases: tuple[str, ...] = ()
    min_feedback_cases: int = 3


class WatchdogConfig(_Frozen):
    interval_s: int = 60
    progress_pause_hours: int = 24
    workload_ratio: float = 0.8          # officer open/max_load at or above this -> reassignment suggestion
    p_miss_reassign: float = 0.5         # breach probability at or above this -> reassignment suggestion
    delay_blend_weight: float = 0.5      # p_miss_blended = w * KM p_miss + (1 - w) * FCAW delay_risk


class RecurrenceConfig(_Frozen):
    window_days: int = 180
    min_cases: int = 3     # separate cases of one problem in one taluka before an alert
    horizon_days: int = 30


class DomainConfig(_Frozen):
    name: str
    location_levels: list[str]
    categories: dict[str, Category]
    departments: dict[str, Department]
    officers: dict[str, Officer]
    localities: list[Locality]
    escalation_chain: list[EscalationLevel]
    cadence: dict
    working_hours: tuple[int, int] = (9, 18)
    utc_offset_minutes: int = 330  # local time for working hours / daily digests (IST); fixed offset, no tzdata
    dispute_window_hours: int
    rework_sla_days: int = Field(default=3, ge=1, le=365)  # after a reopening, when the policy names no number
    audit_sample_rate: float
    require_supervisor_for_reassign: bool
    min_confidence: float = 0.7
    vulnerable_site_keywords: list[str] = []
    coordination_department_id: str | None = None
    place_aliases: dict[str, list[str]] = {}
    places: list[Place] = []
    recurrence: RecurrenceConfig = RecurrenceConfig()
    area_name: dict[str, str] = {}  # what the portal covers, per language
    precedent_similarity_floor: float = 0.35
    precedent_similarity_floor_by_embedder: dict[str, float] = {}
    duplicates: DuplicateConfig = DuplicateConfig()
    watchdog: WatchdogConfig = WatchdogConfig()
    closure: ClosureConfig = ClosureConfig()

    def similarity_floor(self, embedder: str | None) -> float:
        return float(self.precedent_similarity_floor_by_embedder.get(embedder or "", self.precedent_similarity_floor))
    history_path: Path
    policy_version: int = 1  # 1: the CSV files as shipped; later ones come from the database (app/rules)
    policy_digest: str = ""
    local_rules: dict[tuple[str, str], LocalRule] = {}
    fields: dict[str, FieldDef] = {}
    reserve_officers: dict[str, Officer] = {}  # staff of departments that only a later policy has
    policy_updates: Path | None = None  # folder with supplied updates (V2, V3, ...)

    def rule(self, category_id: str | None, taluka: str | None) -> Category | None:
        """The category as it applies in this taluka: a local rule replaces department and deadline, and can add a
        review. It can never take a protection away."""
        cat = self.categories.get(category_id or "")
        local = self.local_rules.get((category_id, taluka)) if cat else None
        if local is None:
            return cat
        dep = self.departments[local.department_id]
        return cat.model_copy(update={"responsible_department_id": dep.department_id, "responsible_department": dep.department_name,
                                      "default_assignee": f"{dep.department_name} - Duty Officer (Demo)", "sla_days": local.sla_days,
                                      "require_review": local.require_review})
    root: Path

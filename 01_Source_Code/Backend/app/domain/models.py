"""Typed domain configuration. Every value here is read from config/ or data/, never hard-coded."""
from collections.abc import Iterable
from enum import StrEnum
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    escalation_hours: tuple[int, int] | None = None  # for the supervisor; the second number is from when there was a level above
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
    """One login. Each department is one account under its own ID and name; above them there is one supervisor. No persons."""
    officer_id: str
    name: str
    department_id: str
    jurisdiction_talukas: list[str]
    max_load: int  # open cases that count as fully busy: a figure for the delay estimate, never a limit
    level: int  # 1: a department, 2: the supervisor
    head_of_talukas: tuple[str, ...] = ()  # the map of all departments


SUPERVISOR_LEVEL = 2


class AccountsConfig(_Frozen):
    supervisor_id: str = Field(default="SUPERVISOR", pattern=r"^[A-Z]+$")
    supervisor_name: str = "Supervisor"
    capacity: int = Field(default=45, ge=1)
    # What is typed at the login. supervisor_first: the supervisor has the first number and every department the one after its
    # own (D001 supervisor, D002 the department D001 ...). department: the department's own ID.
    login_ids: Literal["supervisor_first", "department"] = "supervisor_first"

    def login_id(self, account: str, departments: Iterable[str]) -> str:
        if self.login_ids == "department":
            return account
        if account == self.supervisor_id:
            return min(departments, default=account)
        head = account.rstrip("0123456789")
        digits = account[len(head):]
        return f"{head}{int(digits) + 1:0{len(digits)}d}" if digits else account


class AssignmentWeights(_Frozen):
    """What counts how much when departments are compared. Together 1; whether a department may act in the place is no
    weight but a condition (app/core/ranking.py)."""
    category: float = Field(default=0.45, ge=0)
    asset: float = Field(default=0.25, ge=0)
    history: float = Field(default=0.20, ge=0)
    workload: float = Field(default=0.10, ge=0)

    @model_validator(mode="after")
    def _together_one(self):
        if abs(self.category + self.asset + self.history + self.workload - 1) > 1e-6:
            raise ValueError("the weights must add up to 1")
        return self


class AssignmentProfile(_Frozen):
    """Weights of their own for some kinds of problem."""
    categories: tuple[str, ...] = Field(min_length=1)
    weights: AssignmentWeights


class AssignmentConfig(_Frozen):
    """Which department gets a new complaint, and what it may do with it (app/core/ranking.py, app/core/handover.py)."""
    version: int = Field(default=1, ge=1)  # raised with every change of the weights; kept with each recommendation
    weights: AssignmentWeights = AssignmentWeights()
    profiles: dict[str, AssignmentProfile] = {}
    min_score: float = Field(default=25, ge=0, le=100)  # below it no department counts as found
    other_category: float = Field(default=0.6, ge=0, le=1)  # what another possible category counts, beside the first one
    unsure_goes_to: Literal["supervisor", "department"] = "supervisor"  # low confidence, or departments that contradict each other
    accept_hours: int = Field(default=24, ge=1)
    max_transfers: int = Field(default=3, ge=1)
    assessment_hours: int = Field(default=8, ge=1)  # for the departments the supervisor asked
    dispute_hours: int = Field(default=24, ge=1)  # after that the authority hears of a dispute about the owner
    proposal_from: int = Field(default=3, ge=2)  # as many equal corrections become a proposal

    @model_validator(mode="after")
    def _once(self):
        named = [c for p in self.profiles.values() for c in p.categories]
        if len(named) != len(set(named)):
            raise ValueError("a kind of problem can have one weight profile only")
        return self

    def profile_of(self, category_id: str) -> str:
        return next((n for n, p in self.profiles.items() if category_id in p.categories), "default")

    def weights_for(self, category_id: str) -> AssignmentWeights:
        return next((p.weights for p in self.profiles.values() if category_id in p.categories), self.weights)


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


class SameProblemConfig(_Frozen):
    """One case for one problem, however often and by however many citizens it is reported (app/core/same_problem.py)."""
    join_radius_m: int = Field(default=500, ge=50)
    cell_resolution: int = Field(default=9, ge=7, le=10)  # of the map cell kept instead of the phone's position
    urgent_reply_hours: int = Field(default=4, ge=1)  # the department's time to answer "it is urgent"
    urgent_every_hours: int = Field(default=24, ge=1)  # one such request per citizen and case, unless there is a new fact
    many_cases: int = Field(default=5, ge=1)  # new cases from one phone; more are accepted and grouped for the supervisor
    many_cases_hours: int = Field(default=24, ge=1)
    disaster_reporters: int = Field(default=5, ge=2)  # different citizens
    disaster_hours: int = Field(default=2, ge=1)
    max_area_m: int = Field(default=30_000, ge=100)  # how far the supervisor can widen an area incident
    drafts_per_session: int = Field(default=60, ge=5)
    drafts_minutes: int = Field(default=60, ge=1)
    message_batch: int = Field(default=100, ge=1)  # messages to followers written at once


class ClosureConfig(_Frozen):
    """Closure verification (spec 5.8). Paperwork phrases mark notes that describe forwarding, not fixing."""
    geo_tolerance_km: float = 2.0
    fast_closure_fraction: float = 0.25  # closed in under this share of the category's median days = too fast
    paperwork_phrases: tuple[str, ...] = ()
    min_feedback_cases: int = 3
    # Who answers an officer's report first. citizen: they approve or refuse it and the supervisor gets the final report;
    # supervisor: whatever the checks do not pass waits for the supervisor before the citizen is asked.
    approval: Literal["citizen", "supervisor"] = "citizen"


class VerificationConfig(_Frozen):
    """Asking the citizen after a repair, and the checks of the photos (Extension 04). The citizen has
    `dispute_window_hours` to answer; silence never closes a case."""
    reminder_hours: tuple[int, ...] = (24, 48)  # after the citizen was asked
    urgent_priorities: tuple[Priority, ...] = (Priority.CRITICAL,)  # a person checks at once, without waiting for the citizen
    inspection_days: int = Field(default=2, ge=1)
    clock_tolerance_minutes: int = Field(default=15, ge=0)  # clocks of phones are not exact
    min_side_px: int = Field(default=240, ge=1)
    min_contrast: float = Field(default=8.0, ge=0)
    min_sharpness: float = Field(default=15.0, ge=0)
    same_photo_correlation: float = Field(default=0.985, gt=0, le=1)
    crop_correlation: float = Field(default=0.95, gt=0, le=1)
    same_view_correlation: float = Field(default=0.6, gt=0, le=1)
    low_quality_table: float = Field(default=30.0, gt=0)  # mean of the JPEG quantisation table: above it, strongly compressed
    editors: tuple[str, ...] = ()  # programs that change pictures, as they write themselves into a photo
    findings: dict[str, Literal["FLAGGED", "MANUAL_REVIEW_REQUIRED", "INSUFFICIENT_EVIDENCE", "NOTE"]] = {}  # replaces the defaults of app/evidence/checks.py

    @model_validator(mode="after")
    def _growing(self):
        if any(h <= 0 for h in self.reminder_hours) or list(self.reminder_hours) != sorted(set(self.reminder_hours)):
            raise ValueError("reminder_hours must grow, starting above 0")
        return self


class WatchdogConfig(_Frozen):
    interval_s: int = 60
    progress_pause_hours: int = 24
    workload_ratio: float = 0.8          # open cases / capacity at or above this: the supervisor is told
    p_miss_reassign: float = 0.5         # breach probability at or above this -> the supervisor is told
    delay_blend_weight: float = 0.5      # p_miss_blended = w * KM p_miss + (1 - w) * FCAW delay_risk


class RelevanceWeights(_Frozen):
    category: float = Field(default=0.45, ge=0)
    asset: float = Field(default=0.30, ge=0)
    authority: float = Field(default=0.15, ge=0)
    history: float = Field(default=0.10, ge=0)

    @model_validator(mode="after")
    def _whole(self):
        if abs(self.category + self.asset + self.authority + self.history - 1) > 0.001:
            raise ValueError("the relevance weights must add up to 1")
        return self


class WorkKind(_Frozen):
    """What a kind of work (a category) is done on, and which other work normally comes before it."""
    assets: tuple[str, ...] = ()
    after: tuple[str, ...] = ()


class TaskConfig(_Frozen):
    """Department tasks (config/<domain>/department_tasks.yaml)."""
    weights: RelevanceWeights = RelevanceWeights()
    min_score: float = Field(default=0.40, ge=0, le=1)
    max_departments: int = Field(default=5, ge=1)
    named_only: float = Field(default=0.4, ge=0, le=1)  # an asset that is named, but not as damaged
    unchanged_returns: int = Field(default=1, ge=1)  # hand-backs without progress until a loop is declared
    unchanged_transfers: int = Field(default=3, ge=2)  # hand-offs in a row without progress until a loop is declared
    min_note: int = Field(default=15, ge=1)  # letters a finding needs
    finding_kinds: tuple[str, ...] = ()  # what an officer can report as found; a text without one is only a remark
    finding_words: tuple[str, ...] = ()  # things one can find on the spot, besides the assets and the damage words
    min_new_words: int = Field(default=3, ge=1)  # words a finding needs that nobody used for this case before
    written_findings: int = Field(default=2, ge=0)  # findings in words that count per round; photos and facts always do
    damage_words: tuple[str, ...] = ()
    place_words: tuple[str, ...] = ()  # words that make an asset only a landmark: "near the road"
    work: dict[str, WorkKind] = {}

    @model_validator(mode="after")
    def _order(self):
        unknown = {a for w in self.work.values() for a in w.after} - set(self.work)
        if unknown:
            raise ValueError(f"work.after names unknown kinds of work: {sorted(unknown)}")
        try:
            tuple(TopologicalSorter({k: w.after for k, w in self.work.items()}).static_order())
        except CycleError as e:
            raise ValueError(f"work.after goes in a circle: {e.args[1]}") from e
        return self


class RecurrenceConfig(_Frozen):
    window_days: int = 180
    min_cases: int = 3     # separate cases of one problem in one taluka before an alert
    horizon_days: int = 30


class HotspotConfig(_Frozen):
    """Extension 06 configurable thresholds & Blast Radius formula weights (never hard-coded in logic)."""
    dedup_window_hours: int = Field(default=72, ge=1)
    dedup_distance_km: float = Field(default=0.25, gt=0)
    recurrence_min_incidents: int = Field(default=2, ge=2)
    recurrence_window_days: int = Field(default=365, ge=1)
    min_incident_gap_days: int = Field(default=7, ge=1)
    blast_r_min_km: float = Field(default=0.5, gt=0)
    blast_k: float = Field(default=0.25, ge=0)
    w_proximity: float = Field(default=0.35, ge=0)
    w_severity: float = Field(default=0.30, ge=0)
    w_connectivity: float = Field(default=0.20, ge=0)
    w_temporal: float = Field(default=0.15, ge=0)

    @model_validator(mode="after")
    def _weights_sum(self):
        total = self.w_proximity + self.w_severity + self.w_connectivity + self.w_temporal
        if abs(total - 1.0) > 0.001:
            raise ValueError(f"blast radius weights must sum to 1.0, got {total}")
        return self


class PriorityWeights(_Frozen):
    """Set by the people who wrote the policy; not derived from data."""
    sla_violation: float = Field(default=0.25, ge=0)
    severity: float = Field(default=0.20, ge=0)
    public_impact: float = Field(default=0.15, ge=0)
    disputes: float = Field(default=0.10, ge=0)
    recurrence: float = Field(default=0.10, ge=0)
    hotspot: float = Field(default=0.10, ge=0)
    dependency_delay: float = Field(default=0.05, ge=0)
    escalations: float = Field(default=0.05, ge=0)

    @model_validator(mode="after")
    def _whole(self):
        if abs(sum(self.model_dump().values()) - 1) > 0.001:
            raise ValueError("the priority weights must add up to 1")
        return self


Points = Annotated[float, Field(ge=0, le=100)]


class AdaptivePriorityConfig(_Frozen):
    """The priority that is worked out again while a case is open (app/core/priority.py). Every part is 0 to 100."""
    weights: PriorityWeights = PriorityWeights()
    levels: tuple[Points, Points, Points] = (25, 50, 75)  # from here on Medium, High, Critical
    violation_points: tuple[Points, ...] = Field(default=(12, 30, 55, 80), min_length=1)  # for 1, 2, 3 ... missed deadlines
    overdue_points: Points = 20  # more, when a deadline has been over for as long as it was
    dispute_points: tuple[Points, ...] = Field(default=(60, 100), min_length=1)
    citizens_share: float = Field(default=0.6, ge=0, le=1)  # public impact: people affected; the rest is a vulnerable site
    recurrence_full: int = Field(default=3, ge=1)  # earlier separate incidents in the place for 100 points
    min_change: float = Field(default=1.0, gt=0)  # smaller changes between two events are not written down

    @model_validator(mode="after")
    def _growing(self):
        for name in ("levels", "violation_points", "dispute_points"):
            v = getattr(self, name)
            if list(v) != sorted(v):
                raise ValueError(f"{name} must grow")
        return self


class EscalationConfig(_Frozen):
    """Handing a case one level up when a deadline is missed or the citizen rejects the repair (app/core/escalation.py)."""
    supervisor_hours: int = Field(default=48, ge=1)  # when the policy names no escalation_hours for the category
    first_response_hours: int = Field(default=24, ge=1)  # until a person has answered, counted from the submission
    authority: str = "District authority"  # who is told when the highest level missed its deadline too


class ConnectivityWeights(_Frozen):
    """How much each share counts for the distance of a department from the centre. Set by experts, not derived from data."""
    involvement: float = Field(default=0.30, ge=0)
    shared: float = Field(default=0.25, ge=0)
    dependency: float = Field(default=0.25, ge=0)
    handoff: float = Field(default=0.20, ge=0)

    @model_validator(mode="after")
    def _whole(self):
        if abs(self.involvement + self.shared + self.dependency + self.handoff - 1) > 0.001:
            raise ValueError("the connectivity weights must add up to 1")
        return self


class TalukaMapConfig(_Frozen):
    """The Taluka Head's map of departments (app/core/taluka_map.py)."""
    weights: ConnectivityWeights = ConnectivityWeights()
    inner: Points = 75  # from here on the inner orbit
    middle: Points = 40  # from here on the middle one
    windows: tuple[int, ...] = Field(default=(30, 90, 180, 365), min_length=1)  # days one may choose
    window_days: int = 180
    full_share: float = Field(default=0.5, gt=0, le=1)  # this share of a department's own work gives 100 points
    min_incidents: int = Field(default=3, ge=1)  # fewer separate incidents: no score
    resolved_weight: float = Field(default=0.5, ge=0, le=1)  # a dependency that is dealt with counts this much
    shared_days: int = Field(default=7, ge=1)  # problems at one spot belong together when this close in time
    min_shared: int = Field(default=2, ge=1)  # spots, when no person has linked the cases
    min_handoffs: int = Field(default=2, ge=1)
    history_days: int = Field(default=60, ge=1)  # closed cases of the past at one place, this close in time
    min_history: int = Field(default=2, ge=1)
    asset_work: dict[str, str] = {}  # kind of infrastructure -> the kind of work (category) that looks after it
    cache_seconds: int = Field(default=60, ge=0)

    @model_validator(mode="after")
    def _fits(self):
        if self.window_days not in self.windows or not self.middle < self.inner:
            raise ValueError("taluka_map: window_days must be one of windows, and middle below inner")
        return self


class DomainConfig(_Frozen):
    name: str
    location_levels: list[str]
    categories: dict[str, Category]
    always_sensitive: tuple[str, ...] = ()  # names of categories treated as sensitive whatever a list says; survives policy updates
    questions_off: tuple[str, ...] = ()  # questions a policy may name that are never put to a citizen; survives policy updates
    departments: dict[str, Department]
    officers: dict[str, Officer]  # the accounts: one for each department, and the supervisor
    accounts: AccountsConfig = AccountsConfig()
    assignment: AssignmentConfig = AssignmentConfig()
    localities: list[Locality]
    escalation_chain: list[EscalationLevel]
    cadence: dict
    working_hours: tuple[int, int] = (9, 18)
    utc_offset_minutes: int = 330  # local time for working hours / daily digests (IST); fixed offset, no tzdata
    dispute_window_hours: int  # how long the citizen is waited for before a person checks the repair
    rework_sla_days: int = Field(default=3, ge=1, le=365)  # after a reopening, when the policy names no number
    audit_sample_rate: float
    require_supervisor_for_reassign: bool
    min_confidence: float = 0.7
    vulnerable_site_keywords: list[str] = []
    coordination_department_id: str | None = None
    place_aliases: dict[str, list[str]] = {}
    places: list[Place] = []
    recurrence: RecurrenceConfig = RecurrenceConfig()
    hotspots: HotspotConfig = HotspotConfig()
    tasks: TaskConfig = TaskConfig()
    area_name: dict[str, str] = {}  # what the portal covers, per language
    precedent_similarity_floor: float = 0.35
    precedent_similarity_floor_by_embedder: dict[str, float] = {}
    duplicates: DuplicateConfig = DuplicateConfig()
    same_problem: SameProblemConfig = SameProblemConfig()
    watchdog: WatchdogConfig = WatchdogConfig()
    closure: ClosureConfig = ClosureConfig()
    verification: VerificationConfig = VerificationConfig()
    adaptive_priority: AdaptivePriorityConfig = AdaptivePriorityConfig()
    escalation: EscalationConfig = EscalationConfig()
    taluka_map: TalukaMapConfig = TalukaMapConfig()

    def similarity_floor(self, embedder: str | None) -> float:
        return float(self.precedent_similarity_floor_by_embedder.get(embedder or "", self.precedent_similarity_floor))
    history_path: Path
    policy_version: int = 1  # 1: the CSV files as shipped; later ones come from the database (app/rules)
    policy_digest: str = ""
    local_rules: dict[tuple[str, str], LocalRule] = {}
    fields: dict[str, FieldDef] = {}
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

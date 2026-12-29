"""SQLModel tables. Grievance records are never merged or deleted (RULE-4)."""
from datetime import date, datetime, timezone
from enum import StrEnum

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class GrievanceStatus(StrEnum):
    # No REJECTED state exists: AI never rejects a grievance (RULE-3).
    SUBMITTED = "SUBMITTED"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    PROVISIONALLY_CLOSED = "PROVISIONALLY_CLOSED"
    CLOSED = "CLOSED"
    REOPENED = "REOPENED"
    HUMAN_REVIEW = "HUMAN_REVIEW"


class SeedMeta(SQLModel, table=True):
    """Fingerprint of the history CSV last seeded, so changed (unseen) data is reloaded."""
    domain: str = Field(primary_key=True)
    history_sha256: str
    seeded_at: datetime = Field(default_factory=utcnow)


class SeedCategory(SQLModel, table=True):
    category_id: str = Field(primary_key=True)
    category: str
    subcategory: str
    responsible_department_id: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    default_priority: str
    auto_resolution_allowed: bool


class SeedDepartment(SQLModel, table=True):
    department_id: str = Field(primary_key=True)
    department_name: str


class SeedOfficer(SQLModel, table=True):
    officer_id: str = Field(primary_key=True)
    department_id: str = Field(index=True)
    level: int
    max_load: int


class OfficerCredential(SQLModel, table=True):
    """Login password (salted scrypt hash). An officer without a row cannot log in."""
    domain: str = Field(primary_key=True)
    officer_id: str = Field(primary_key=True)
    password_hash: str


class HistoricalCase(SQLModel, table=True):
    grievance_id: str = Field(primary_key=True)
    complaint_text: str
    category_id: str = Field(index=True)
    category: str
    subcategory: str
    department_id: str = Field(index=True)
    broad_location_taluka: str = Field(index=True)
    broad_location_locality: str
    submission_date: date
    resolution_date: date | None = None
    status: str
    resolution_text: str = ""
    citizen_feedback: str = ""
    priority: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    resolution_actor: str
    ai_auto_closed: bool
    data_origin: str = ""


class Grievance(SQLModel, table=True):
    id: str = Field(primary_key=True)  # "NS-000001"
    domain: str
    category_id: str | None = Field(default=None, index=True)  # None only when the LLM was down; a human categorises
    department_id: str | None = Field(default=None, index=True)
    officer_id: str | None = Field(default=None, index=True)
    description: str
    description_redacted: str
    summary_en: str | None = None
    english_text: str | None = None
    sentiment: str | None = None
    language: str
    taluka: str
    locality: str | None = None
    location_status: str = "VERIFIED"  # VERIFIED | UNVERIFIED (outside configured jurisdiction)
    lat: float | None = None
    lon: float | None = None
    h3_cell: str | None = Field(default=None, index=True)
    same_issue_fp: str | None = Field(default=None, index=True)   # category + place + time window
    same_person_fp: str | None = Field(default=None, index=True)  # + citizen HMAC: resubmission detection
    urgency: str = "medium"
    priority: str
    priority_score: float | None = None
    p_miss: float | None = None        # blended SLA-breach probability (recommendation, RULE-7)
    eta_low: date | None = None
    eta_high: date | None = None
    closure_risk: float | None = None  # FCAW closure_risk of the latest closure report (recommendation)
    sla_started_at: datetime | None = None  # no longer written; see app/core/rework.py restore()
    signals_json: str | None = None         # pipeline-time FCAW inputs not recomputable later (signal cache)
    closure_checks_json: str | None = None  # latest ClosureChecks (signal cache: closure_risk)
    intake_confidence: float | None = None
    status: GrievanceStatus = Field(default=GrievanceStatus.SUBMITTED, index=True)
    sensitive: bool = False
    identity_hiding: bool = False
    emergency: bool = False
    shield_token_hash: str | None = None
    citizen_hmac: str | None = Field(default=None, index=True)
    incident_id: str | None = Field(default=None, index=True)
    submitted_at: datetime = Field(default_factory=utcnow)
    due_at: datetime  # the original deadline; reopening never moves it
    rework_due_at: datetime | None = None  # deadline of the newest ReworkDeadline; set: the case was reopened
    closed_at: datetime | None = None
    policy_version: int | None = None  # the policy whose rules this case follows; None: from before policies had versions
    answers_json: str | None = None    # answers to the policy's extra questions, by field


class PolicyVersion(SQLModel, table=True):
    """One applied update, whole and unchanged for ever. The keys make the database refuse a version, or the same
    contents, a second time."""
    __table_args__ = (UniqueConstraint("domain", "digest", name="uq_policy_digest"),)
    domain: str = Field(primary_key=True)
    version: int = Field(primary_key=True)
    digest: str
    files_json: str
    summary_json: str = "{}"
    applied_by: str
    applied_at: datetime = Field(default_factory=utcnow)


class ActivePolicy(SQLModel, table=True):
    """Which version is in force. Changed in the same transaction as everything that follows from it."""
    domain: str = Field(primary_key=True)
    version: int
    digest: str


class PolicyAttempt(SQLModel, table=True):
    """Every update somebody sent, also the refused ones."""
    id: int | None = Field(default=None, primary_key=True)
    domain: str = Field(index=True)
    version: int
    result: str  # applied | rejected | duplicate
    detail_json: str = "[]"
    digest: str | None = None
    by: str
    at: datetime = Field(default_factory=utcnow)


class PolicyChange(SQLModel, table=True):
    """What one version changed in one open case. One row per case and version, so nothing is done twice."""
    grievance_id: str = Field(primary_key=True)
    version: int = Field(primary_key=True)
    old_department_id: str | None = None
    new_department_id: str | None = None
    old_officer_id: str | None = None
    new_officer_id: str | None = None
    old_due_at: datetime
    new_due_at: datetime
    asks_json: str = "[]"
    by: str
    at: datetime = Field(default_factory=utcnow)


class StatusEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    from_status: str | None = None
    to_status: str
    actor: str  # AI_SYSTEM | HUMAN | CITIZEN
    user_id: str | None = None
    note: str = ""
    at: datetime = Field(default_factory=utcnow)


class Incident(SQLModel, table=True):
    id: str = Field(primary_key=True)
    created_at: datetime = Field(default_factory=utcnow)
    created_by: str


class DupLabel(SQLModel, table=True):
    """A human duplicate verdict (a < b by ID), kept for threshold calibration."""
    id: int | None = Field(default=None, primary_key=True)
    a: str = Field(index=True)
    b: str = Field(index=True)
    label: bool
    score: float | None = None
    reviewer: str
    at: datetime = Field(default_factory=utcnow)


class ReviewItem(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True)  # dup|low_confidence|closure|supervisor|reassign|sensitive
    grievance_id: str = Field(index=True)
    related_id: str | None = None
    reason: str
    payload_json: str = "{}"
    state: str = Field(default="open", index=True)  # open|approved|rejected|info_requested (still waiting for a person)|superseded
    decided_by: str | None = None
    decided_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)


class WorkOrder(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    officer_id: str
    instructions: str
    created_by: str
    created_at: datetime = Field(default_factory=utcnow)
    ended_at: datetime | None = None  # the case went to another officer
    dedup_key: str | None = Field(default=None, unique=True)  # set by a policy update: one order per case and version


class OutboxMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    channel: str
    recipient_ref: str
    template: str
    body_redacted: str
    grievance_id: str | None = Field(default=None, index=True)
    tier: str = "Low"
    created_at: datetime = Field(default_factory=utcnow)
    delivered: bool = False
    attempts: int | None = None
    failed: bool | None = None
    last_error: str | None = None
    delivered_at: datetime | None = None


class LedgerEntry(SQLModel, table=True):
    seq: int = Field(primary_key=True)
    record_json: str
    prev_hash: str
    hash: str = Field(index=True)
    created_at: datetime = Field(default_factory=utcnow)


class Evidence(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    officer_id: str
    report_id: int | None = Field(default=None, index=True)  # the closure report it came with
    sha256: str = Field(index=True)
    phash: str | None = None
    taken_at: datetime | None = None
    lat: float | None = None
    lon: float | None = None
    uploaded_at: datetime = Field(default_factory=utcnow)


class CitizenPhoto(SQLModel, table=True):
    """A photo sent with a complaint. No case yet: the complaint has not been sent."""
    id: str = Field(primary_key=True)
    session_id: str = Field(index=True)
    grievance_id: str | None = Field(default=None, index=True)
    lat: float | None = None
    lon: float | None = None
    accuracy_m: float | None = None
    captured_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)


class EmergencyAlert(SQLModel, table=True):
    """That an alert was sent, never who or where (RULE-6): those go only into the email."""
    id: int | None = Field(default=None, primary_key=True)
    session_id: str = Field(index=True)
    state: str  # sent | failed | cancelled
    sent_to: str = ""  # services, comma separated
    kind: str | None = None  # emergency | sos | sos_update | sos_cancel
    cancelled: bool | None = None
    created_at: datetime = Field(default_factory=utcnow)


class ClosureReport(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    officer_id: str
    action_text: str
    created_at: datetime = Field(default_factory=utcnow)


class ReworkDeadline(SQLModel, table=True):
    """One reopening and the deadline of the work to be done again. The primary key makes the database itself refuse a
    second deadline for the same reopening. Rows are only ever added."""
    grievance_id: str = Field(primary_key=True)
    round: int = Field(primary_key=True)  # 1 for the first reopening
    opened_at: datetime
    due_at: datetime
    sla_days: int
    policy_version: int | None = None  # the policy the days came from
    opened_by: str


class CaseReport(SQLModel, table=True):
    """The final report email of one closing of a case."""
    grievance_id: str = Field(primary_key=True)
    closed_at: str = Field(primary_key=True)
    tries: int = 0
    sent: bool = False


class ClosureFingerprint(SQLModel, table=True):
    """SHA-256 of a closure report's case, officer, note and photos. The primary key makes the database itself refuse
    the same report twice, even when two copies arrive at the same moment."""
    sha256: str = Field(primary_key=True)
    grievance_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=utcnow)


class Alert(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True)
    grievance_id: str | None = Field(default=None, index=True)
    checkpoint: str | None = None
    tier: str = "Low"
    message: str
    acknowledged_by: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class CheckpointFired(SQLModel, table=True):
    """Watchdog idempotency: each SLA checkpoint fires once per grievance."""
    grievance_id: str = Field(primary_key=True)
    checkpoint: str = Field(primary_key=True)  # remind | workload | escalate; "rework<n>:" before it for a reopened round
    fired_at: datetime


class WatchdogState(SQLModel, table=True):
    """Cadence bookkeeping per grievance, in watchdog clock time (demo clocks may run ahead of the OS clock)."""
    grievance_id: str = Field(primary_key=True)
    last_reminder_at: datetime | None = None
    reminders_sent: int = 0


class Draft(SQLModel, table=True):
    id: str = Field(primary_key=True)
    session_id: str = Field(index=True)
    language: str = "en"
    payload_json: str = "{}"
    confirmed: bool = False
    grievance_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class CallbackSession(SQLModel, table=True):
    id: str = Field(primary_key=True)
    citizen_hmac: str = Field(index=True)
    language: str = "mr"
    draft_id: str | None = None
    grievance_id: str | None = None
    state: str = "queued"  # queued | drafting | confirmed
    created_at: datetime = Field(default_factory=utcnow)

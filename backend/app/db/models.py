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
    officer_id: str | None = Field(default=None, index=True)  # the login of the department that has the case: its ID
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
    anonymous: bool = False  # the citizen's choice; see app/core/anonymity.py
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
    escalation_level: int | None = None  # None: never handed up; see CaseStanding
    adaptive_score: float | None = None  # the newest PriorityEntry.score
    # Which department has the case and how it got it (app/core/handover.py). None is "no" in rows from before.
    assigned_at: datetime | None = Field(default=None, index=True)  # when the department that has it now got it
    accepted_at: datetime | None = None  # None and assigned: it still waits for the department to accept
    transfers: int | None = 0  # from one department to another, by a department
    transfer_final: bool | None = False  # the supervisor chose the department: it can only accept
    chosen_department_id: str | None = None  # people decided this against the master; a policy update leaves it there
    ai_unsure: bool | None = False  # the department is asked to check whether the case is theirs
    ranking_json: str | None = None  # the best departments when it was assigned (a recommendation)
    # The same problem reported by several citizens (app/core/same_problem.py). Never set on confidential cases.
    area_cell: str | None = Field(default=None, index=True)  # the map cell the phone was in; never the position itself (RULE-6)
    main_case_id: str | None = Field(default=None, index=True)  # the case everybody follows; None: this one is a main case
    link_kind: str | None = None  # same: linked by the supervisor | help: needs help themself | still: still a problem at their place
    closed_with: str | None = None  # the main case whose approval closed this one too


class CaseFollower(SQLModel, table=True):
    """Another citizen with the same problem. They follow the case's number; no complaint of their own is made for it."""
    __table_args__ = (UniqueConstraint("grievance_id", "citizen_hmac"),)
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    citizen_hmac: str = Field(index=True)  # "case:NS-000001" for a linked complaint whose citizen left no number
    joined_at: datetime = Field(default_factory=utcnow)
    language: str = "en"
    words: str | None = None  # their own, redacted; for the department only
    needs_help: bool = False
    own_case_id: str | None = None


class CitizenUpdate(SQLModel, table=True):
    """What a citizen adds to a case that is there already. Redacted, dated and never thrown away."""
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    by: str  # "citizen:1a2b3c4d", as in the audit log
    follower_id: int | None = None  # None: the citizen who reported it first
    kind: str  # repeat: the same complaint sent again | details | urgent
    reason: str | None = None  # of an urgent one: danger | worse | near_site | other
    text: str
    language: str = "en"
    at: datetime
    urgent: bool = Field(default=False, index=True)  # the department has to answer
    emergency: bool = False
    reply_by: datetime | None = None
    answer: str | None = None
    answered_at: datetime | None = None
    answered_by: str | None = None
    told_at: datetime | None = None  # when the supervisor heard that nobody answered
    draft_id: str | None = Field(default=None, index=True)
    photos_json: str | None = None
    moved_to: str | None = None  # the citizen said it is a different problem: the case made of it


class AreaIncident(SQLModel, table=True):
    """The supervisor says that a case is about a whole area. Only they start and end it."""
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    title: str
    radius_m: int
    started_by: str
    started_at: datetime
    ended_by: str | None = None
    ended_at: datetime | None = None


class CaseTransfer(SQLModel, table=True):
    """One wish of a department to hand a case to another one, or a decision of the supervisor. Only the state changes."""
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    from_department_id: str | None = None
    to_department_id: str
    from_category_id: str | None = None
    to_category_id: str | None = None
    reason: str  # redacted; for the departments and the supervisor, never for the citizen
    by: str
    at: datetime
    state: str = Field(index=True)  # done | asked (the supervisor decides) | refused | decided
    why: str | None = None  # why the supervisor has to decide: confidential | returned | limit
    decided_by: str | None = None
    decided_at: datetime | None = None
    note: str | None = None


class DepartmentAssessment(SQLModel, table=True):
    """What one department says about a complaint whose owner is not clear. One row for each department, answered once."""
    __table_args__ = (UniqueConstraint("grievance_id", "department_id"),)
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    department_id: str = Field(index=True)
    question: str
    asked_by: str
    asked_at: datetime
    due_at: datetime
    verdict: str | None = None  # owner | part | not_ours
    finding: str | None = None  # redacted, like the two below
    evidence: str | None = None
    action: str | None = None
    after_json: str = "[]"  # departments whose work has to be done first
    answered_by: str | None = None
    answered_at: datetime | None = None
    closed_at: datetime | None = Field(default=None, index=True)  # the supervisor decided
    dispute_at: datetime | None = None  # when the supervisor was told that departments contradict each other or are late
    authority_at: datetime | None = None


class CitizenQuestion(SQLModel, table=True):
    """Something a person needs to know from the citizen. Redacted both ways."""
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    question: str
    asked_by: str
    asked_at: datetime
    answer: str | None = None
    answered_at: datetime | None = None


class RoutingDecision(SQLModel, table=True):
    """What the supervisor decided about a complaint nobody could place, beside what the AI had thought. The words stay
    with the complaint. It counts as an earlier case once the department has accepted it (app/core/learning.py)."""
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    by: str
    at: datetime
    cause: str | None = None
    predictions_json: str = "[]"
    category_id: str | None = None
    department_id: str
    secondary_json: str = "[]"
    assessments_json: str = "[]"
    differs: bool = False
    reason: str = ""
    feedback: str | None = None
    fits: bool = True  # False: no kind of problem in the list really fits
    new_kind: str | None = None
    weights_version: int = 1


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
    kind: str = Field(index=True)  # dup | closure | unidentified | transfer; older ones: low_confidence, supervisor, sensitive, reassign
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
    ended_at: datetime | None = None  # the case went to another department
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
    claimed_at: datetime | None = None  # a server is sending it since then; no other one does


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
    lon: float | None = None  # lat, lon and taken_at: as the officer's device or form reported them
    uploaded_at: datetime = Field(default_factory=utcnow)
    cycle_id: int | None = Field(default=None, index=True)  # VerificationCycle
    stage: str | None = None  # before | after | document; None: from before photos had a stage
    media_type: str | None = None
    width: int | None = None
    height: int | None = None
    photo_lat: float | None = None  # what the photo file itself says; it can be missing or changed
    photo_lon: float | None = None
    photo_taken_at: datetime | None = None
    device: str | None = None
    software: str | None = None


class CitizenPhoto(SQLModel, table=True):
    """A photo sent with a complaint. No case yet: the complaint has not been sent."""
    id: str = Field(primary_key=True)
    session_id: str = Field(index=True)
    grievance_id: str | None = Field(default=None, index=True)
    lat: float | None = None
    lon: float | None = None
    accuracy_m: float | None = None
    captured_at: datetime | None = None
    phash: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class DetailRequest(SQLModel, table=True):
    """An officer asked to see the details of an anonymous citizen. One row for each officer and case; never removed."""
    grievance_id: str = Field(primary_key=True)
    officer_id: str = Field(primary_key=True)
    reason: str
    at: datetime = Field(default_factory=utcnow)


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


class CycleState(StrEnum):
    # open
    AWAITING_CITIZEN_CONFIRMATION = "AWAITING_CITIZEN_CONFIRMATION"
    VERIFICATION_REQUIRED = "VERIFICATION_REQUIRED"  # a supervisor has to look, whatever the citizen says
    CITIZEN_UNRESPONSIVE = "CITIZEN_UNRESPONSIVE"
    FIELD_VERIFICATION = "FIELD_VERIFICATION"  # an officer is sent to look
    MORE_EVIDENCE_NEEDED = "MORE_EVIDENCE_NEEDED"  # the officer has to send a better report
    # ended
    CITIZEN_CONFIRMED = "CITIZEN_CONFIRMED"
    CITIZEN_REJECTED = "CITIZEN_REJECTED"
    SUPERVISOR_APPROVED = "SUPERVISOR_APPROVED"
    SUPERVISOR_REJECTED = "SUPERVISOR_REJECTED"
    SUPERSEDED = "SUPERSEDED"  # a newer report took its place


class VerificationCycle(SQLModel, table=True):
    """One reported repair (ClosureReport) and how it was verified. A rejected repair gets a new cycle of the same
    grievance; the old one stays as it ended."""
    __table_args__ = (UniqueConstraint("grievance_id", "number", name="uq_verification_cycle"),)
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    number: int
    report_id: int | None = Field(default=None, index=True)
    officer_id: str | None = Field(default=None, index=True)  # who reported the repair
    state: str = Field(index=True)
    opened_at: datetime
    asked_at: datetime | None = None  # the citizen's time runs from here
    asks: int = 0  # asked again after a supervisor accepted the report
    reminders_sent: int = 0
    last_reminder_at: datetime | None = None
    unresponsive_at: datetime | None = None
    escalated_at: datetime | None = None
    result: str | None = None  # of the evidence checks: PASS | FLAGGED | INSUFFICIENT_EVIDENCE | MANUAL_REVIEW_REQUIRED
    policy_version: int | None = None
    ended_at: datetime | None = None
    ended_by: str | None = None


class CitizenAnswer(SQLModel, table=True):
    """What the citizen said about one reported repair. The key makes the database refuse a second answer."""
    cycle_id: int = Field(primary_key=True)
    grievance_id: str = Field(index=True)
    answer: str  # ACCEPTED | REJECTED
    reason: str = ""  # redacted
    by: str
    at: datetime


class EvidenceCheck(SQLModel, table=True):
    """The verification report of one cycle as it was made, a recommendation (RULE-7). Rows are only ever added."""
    id: int | None = Field(default=None, primary_key=True)
    cycle_id: int = Field(index=True)
    grievance_id: str = Field(index=True)
    result: str
    report_json: str
    at: datetime = Field(default_factory=utcnow)


class FieldVerification(SQLModel, table=True):
    """What an inspection on the spot found. The work itself is a department task (Extension 03) of its own kind."""
    task_id: str = Field(primary_key=True)
    cycle_id: int = Field(index=True)
    grievance_id: str = Field(index=True)
    assigned_by: str
    assigned_at: datetime
    outcome: str | None = None  # RESOLVED | NOT_RESOLVED | INCONCLUSIVE | NOT_NEEDED (the cycle ended before)
    note: str = ""
    recorded_by: str | None = None
    recorded_at: datetime | None = None


class VerificationEvent(SQLModel, table=True):
    """The history of a cycle. Rows are only ever added."""
    id: int | None = Field(default=None, primary_key=True)
    cycle_id: int = Field(index=True)
    grievance_id: str = Field(index=True)
    kind: str  # submitted | checked | asked | reminder | unresponsive | escalated | answered | inspection | inspected | decided | more_evidence | ended
    state: str  # of the cycle afterwards
    actor: str  # HUMAN | AI_SYSTEM | CITIZEN
    user_id: str | None = None
    note: str = ""
    at: datetime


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


class EscalationEvent(SQLModel, table=True):
    """What one trigger (a dispute, a missed deadline) led to. The key is processed once: the database refuses it a second
    time, whichever server is asking. Rows are only ever added."""
    __table_args__ = (UniqueConstraint("grievance_id", "key", name="uq_escalation_trigger"),)
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    key: str  # dispute:<round> | rework:<round> | original | level:<event id>
    trigger: str = Field(index=True)  # dispute | original_sla | rework_sla | supervisor_sla | senior_sla | rejected | first_response
    outcome: str  # moved | recorded (the case was already higher up) | human_intervention
    from_level: int
    to_level: int
    from_officer_id: str | None = None
    to_officer_id: str | None = None
    department_id: str | None = Field(default=None, index=True)
    reason: str  # redacted
    missed_due_at: datetime | None = None  # the deadline that was missed
    old_due_at: datetime | None = None  # escalation deadline before and after
    new_due_at: datetime | None = None
    hours: int | None = None
    policy_version: int | None = None
    at: datetime = Field(index=True)


class CaseStanding(SQLModel, table=True):
    """Where a case stands that was handed up: the level, who answers for it there, and until when."""
    grievance_id: str = Field(primary_key=True)
    level: int
    owner_id: str | None = None
    due_at: datetime | None = Field(default=None, index=True)  # None: nobody is above, a person has to step in
    event_id: int | None = None  # the EscalationEvent that gave this deadline
    human_at: datetime | None = Field(default=None, index=True)  # human intervention required since


class ProcessingTask(SQLModel, table=True):
    """One of the independent checks of a new complaint and what came out of it. Written together with the complaint, so
    that a server that stops loses none. `attempts` tells whose result counts: only the newest attempt may store one."""
    grievance_id: str = Field(primary_key=True)
    kind: str = Field(primary_key=True)  # classification | priority | location | duplicates | assignment
    state: str = Field(default="queued", index=True)  # queued | running | done | failed
    attempts: int = 0
    tries: int = 0  # since a person last asked for it; decides when to give up
    queued_at: datetime
    not_before: datetime | None = None  # the next attempt
    lease_until: datetime | None = None  # after it another server may take over
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None  # the kind of error only: its text can hold what a citizen wrote
    result_json: str | None = None


class FirstResponse(SQLModel, table=True):
    """Until when a person has to answer a complaint, and who did. Counted from the submission; nothing moves it."""
    grievance_id: str = Field(primary_key=True)
    due_at: datetime = Field(index=True)
    responded_at: datetime | None = Field(default=None, index=True)
    responded_by: str | None = None
    how: str | None = None  # the kind of action
    missed_at: datetime | None = None  # handed up since then, once


class PriorityEntry(SQLModel, table=True):
    """One calculation of the adaptive priority. Rows are only ever added."""
    __table_args__ = (UniqueConstraint("grievance_id", "seq", name="uq_priority_seq"),)
    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(index=True)
    seq: int
    score: float
    previous_score: float | None = None
    level: str  # what the score alone would give
    priority: str  # the case's level after it; never below the category's or an earlier one
    components_json: str
    weights_json: str
    points: float = 0.0  # taken off by a person, with the evidence in `reason`
    trigger: str
    reason: str
    actor: str  # HUMAN | AI_SYSTEM
    user_id: str | None = None
    policy_version: int | None = None
    at: datetime = Field(index=True)


class TaskStatus(StrEnum):
    PENDING = "PENDING"  # nothing to wait for, but nobody owns it yet
    READY = "READY"
    IN_PROGRESS = "IN_PROGRESS"
    BLOCKED = "BLOCKED"  # waits for a prerequisite
    COMPLETED = "COMPLETED"
    ESCALATED = "ESCALATED"  # sent back and forth: the supervisor decides who does it


class DepartmentTask(SQLModel, table=True):
    """What one department does for a grievance. The grievance stays one record with its own number; a task is never a
    second grievance. Rows are never deleted: a task that is not needed becomes optional."""
    id: str = Field(primary_key=True)  # <grievance>-T<number>
    grievance_id: str = Field(index=True)
    number: int
    category_id: str  # the kind of work, from the Category Master: it brings department, days and qualification
    department_id: str = Field(index=True)
    officer_id: str | None = Field(default=None, index=True)
    description: str
    mandatory: bool = True
    primary: bool = False
    kind: str | None = Field(default=None, index=True)  # field_verification: an inspection; None: work
    follows_case: bool = False  # the primary task has the officer of the case until it is handed to another department
    status: str = Field(index=True)
    version: int = 1  # goes up with every change; an older page cannot overwrite a newer change
    relevance_json: str | None = None  # the score at planning time, a recommendation
    created_by: str
    created_at: datetime = Field(default_factory=utcnow)
    due_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    escalated_to: str | None = None
    escalated_at: datetime | None = None
    escalation_reason: str | None = None


class TaskDependency(SQLModel, table=True):
    """`task_id` can start only when `prerequisite_id` is completed. Checked for circles before it is written."""
    task_id: str = Field(primary_key=True)
    prerequisite_id: str = Field(primary_key=True)
    grievance_id: str = Field(index=True)


class TaskTransfer(SQLModel, table=True):
    """Every hand-off between departments, also one that was stopped. Rows are only ever added."""
    id: int | None = Field(default=None, primary_key=True)
    task_id: str = Field(index=True)
    grievance_id: str = Field(index=True)
    from_department_id: str
    to_department_id: str
    from_officer_id: str | None = None
    to_officer_id: str | None = None
    reason: str
    findings: str | None = None
    finding: str | None = None  # the kind of finding, from the configuration; without one the text is only a remark
    progress: bool = False  # something new was learned or done since the hand-off before
    case_event_id: int | None = None  # the newest entry in the history of the case at that moment: what comes later is news
    outcome: str  # moved | stopped (a loop) | decided (by the supervisor)
    by: str
    at: datetime = Field(default_factory=utcnow)


class TaskEvent(SQLModel, table=True):
    """The history of a task: every step, who made it and when. Rows are only ever added."""
    id: int | None = Field(default=None, primary_key=True)
    task_id: str = Field(index=True)
    grievance_id: str = Field(index=True)
    kind: str  # created | assigned | status | progress | transfer | escalated | decided | edited
    from_status: str | None = None
    to_status: str | None = None
    actor: str  # HUMAN | AI_SYSTEM
    user_id: str | None = None
    note: str = ""
    finding: str | None = None  # the kind of finding the note reports
    photo_id: int | None = None  # TaskEvidence
    progress: bool = False  # a new finding or a new photo
    at: datetime = Field(default_factory=utcnow)


class TaskEvidence(SQLModel, table=True):
    """A photo an officer added to a task. The file stays in the evidence store; the hashes show whether it is new."""
    id: int | None = Field(default=None, primary_key=True)
    task_id: str = Field(index=True)
    grievance_id: str = Field(index=True)
    officer_id: str
    sha256: str = Field(index=True)
    phash: str
    at: datetime = Field(default_factory=utcnow)


class TaskRequest(SQLModel, table=True):
    """Requests already carried out, so that one sent again does nothing a second time."""
    key: str = Field(primary_key=True)
    digest: str
    outcome: str = ""
    at: datetime = Field(default_factory=utcnow)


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
    area_cell: str | None = None  # the map cell of the phone, for finding the same problem nearby; never its position
    confirmed: bool = False
    grievance_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class CallbackSession(SQLModel, table=True):
    id: str = Field(primary_key=True)
    citizen_hmac: str = Field(index=True)
    language: str = "mr"
    draft_id: str | None = None
    grievance_id: str | None = None
    state: str = "queued"  # queued | drafting | asked (a case about the same problem was read out) | apart (it is another problem) | confirmed
    same_id: str | None = None  # the case that was read out
    created_at: datetime = Field(default_factory=utcnow)


class SecurityEvent(SQLModel, table=True):
    """Security audit log for Extension 02: suspicious content detections and denied actions."""
    id: int | None = Field(default=None, primary_key=True)
    event_kind: str = Field(index=True)  # SUSPICIOUS_CONTENT_DETECTED | UNAUTHORIZED_ACTION_DENIED | TOOL_CALL_DENIED
    category: str = Field(index=True)
    grievance_id: str | None = Field(default=None, index=True)
    task_id: str | None = None
    source: str = Field(index=True)  # complaint | retrieved_case | ocr | department_comment | api | ai_tool
    attempted_action: str | None = None
    blocked: bool = True
    reason: str
    actor_id: str | None = None
    actor_role: str | None = None
    processing_continued: bool = True
    dedup_key: str | None = Field(default=None, unique=True)
    created_at: datetime = Field(default_factory=utcnow)


class SubmissionIdempotency(SQLModel, table=True):
    """Extension 05: guarantees retries with the same idempotency key return the original grievance ID."""
    idempotency_key: str = Field(primary_key=True)
    grievance_id: str = Field(index=True)
    owner_ref: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class InfrastructureAsset(SQLModel, table=True):
    """Extension 06: real or synthetic infrastructure asset (pipeline, road, drain, transformer)."""
    id: str = Field(primary_key=True)
    domain: str = Field(index=True)
    kind: str = Field(index=True)  # water_pipeline | drainage | road | electrical | facility
    name: str
    taluka: str = Field(index=True)
    locality: str | None = None
    lat: float | None = None
    lon: float | None = None
    synthetic: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class AssetConnection(SQLModel, table=True):
    """Extension 06: explicit connectivity between infrastructure assets (never invented)."""
    from_asset_id: str = Field(primary_key=True)
    to_asset_id: str = Field(primary_key=True)
    relation: str = "CONNECTED_TO"
    source: str = "configured"
    verified: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class InspectionRecommendation(SQLModel, table=True):
    """Extension 06: preventive inspection recommendation requiring authorised officer approval."""
    id: int | None = Field(default=None, primary_key=True)
    domain: str = Field(index=True)
    hotspot_id: str = Field(index=True)
    root_cause: str
    department_id: str = Field(index=True)
    supporting_grievance_ids_json: str = "[]"
    suggested_scope: str
    reason: str
    status: str = Field(default="pending", index=True)  # pending | approved | rejected | info_requested
    decided_by: str | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    task_id: str | None = None  # Extension 03 DepartmentTask created on approval
    policy_version: int = 1
    created_at: datetime = Field(default_factory=utcnow)

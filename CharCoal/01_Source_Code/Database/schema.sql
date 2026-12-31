-- Nyaya Setu SQLite Schema (DDL Only — zero PII or operational rows)
-- Tables exported: 59

-- table: activepolicy
CREATE TABLE activepolicy (
	domain VARCHAR NOT NULL, 
	version INTEGER NOT NULL, 
	digest VARCHAR NOT NULL, 
	PRIMARY KEY (domain)
);

-- table: alert
CREATE TABLE alert (
	id INTEGER NOT NULL, 
	kind VARCHAR NOT NULL, 
	grievance_id VARCHAR, 
	checkpoint VARCHAR, 
	tier VARCHAR NOT NULL, 
	message VARCHAR NOT NULL, 
	acknowledged_by VARCHAR, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: areaincident
CREATE TABLE areaincident (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	title VARCHAR NOT NULL, 
	radius_m INTEGER NOT NULL, 
	started_by VARCHAR NOT NULL, 
	started_at DATETIME NOT NULL, 
	ended_by VARCHAR, 
	ended_at DATETIME, 
	PRIMARY KEY (id)
);

-- table: assetconnection
CREATE TABLE assetconnection (
	from_asset_id VARCHAR NOT NULL, 
	to_asset_id VARCHAR NOT NULL, 
	relation VARCHAR NOT NULL, 
	source VARCHAR NOT NULL, 
	verified BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (from_asset_id, to_asset_id)
);

-- table: callbacksession
CREATE TABLE callbacksession (
	id VARCHAR NOT NULL, 
	citizen_hmac VARCHAR NOT NULL, 
	language VARCHAR NOT NULL, 
	draft_id VARCHAR, 
	grievance_id VARCHAR, 
	state VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, "same_id" VARCHAR, 
	PRIMARY KEY (id)
);

-- table: casefollower
CREATE TABLE casefollower (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	citizen_hmac VARCHAR NOT NULL, 
	joined_at DATETIME NOT NULL, 
	language VARCHAR NOT NULL, 
	words VARCHAR, 
	needs_help BOOLEAN NOT NULL, 
	own_case_id VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (grievance_id, citizen_hmac)
);

-- table: casereport
CREATE TABLE casereport (
	grievance_id VARCHAR NOT NULL, 
	closed_at VARCHAR NOT NULL, 
	tries INTEGER NOT NULL, 
	sent BOOLEAN NOT NULL, 
	PRIMARY KEY (grievance_id, closed_at)
);

-- table: casestanding
CREATE TABLE casestanding (
	grievance_id VARCHAR NOT NULL, 
	level INTEGER NOT NULL, 
	owner_id VARCHAR, 
	due_at DATETIME, 
	event_id INTEGER, 
	human_at DATETIME, 
	PRIMARY KEY (grievance_id)
);

-- table: casetransfer
CREATE TABLE casetransfer (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	from_department_id VARCHAR, 
	to_department_id VARCHAR NOT NULL, 
	from_category_id VARCHAR, 
	to_category_id VARCHAR, 
	reason VARCHAR NOT NULL, 
	"by" VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	state VARCHAR NOT NULL, 
	why VARCHAR, 
	decided_by VARCHAR, 
	decided_at DATETIME, 
	note VARCHAR, 
	PRIMARY KEY (id)
);

-- table: checkpointfired
CREATE TABLE checkpointfired (
	grievance_id VARCHAR NOT NULL, 
	checkpoint VARCHAR NOT NULL, 
	fired_at DATETIME NOT NULL, 
	PRIMARY KEY (grievance_id, checkpoint)
);

-- table: citizenanswer
CREATE TABLE citizenanswer (
	cycle_id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	answer VARCHAR NOT NULL, 
	reason VARCHAR NOT NULL, 
	"by" VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (cycle_id)
);

-- table: citizenphoto
CREATE TABLE citizenphoto (
	id VARCHAR NOT NULL, 
	session_id VARCHAR NOT NULL, 
	grievance_id VARCHAR, 
	created_at DATETIME NOT NULL, "lat" FLOAT, "lon" FLOAT, "accuracy_m" FLOAT, "captured_at" DATETIME, "phash" VARCHAR, 
	PRIMARY KEY (id)
);

-- table: citizenquestion
CREATE TABLE citizenquestion (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	question VARCHAR NOT NULL, 
	asked_by VARCHAR NOT NULL, 
	asked_at DATETIME NOT NULL, 
	answer VARCHAR, 
	answered_at DATETIME, 
	PRIMARY KEY (id)
);

-- table: citizenupdate
CREATE TABLE citizenupdate (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	"by" VARCHAR NOT NULL, 
	follower_id INTEGER, 
	kind VARCHAR NOT NULL, 
	reason VARCHAR, 
	text VARCHAR NOT NULL, 
	language VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	urgent BOOLEAN NOT NULL, 
	emergency BOOLEAN NOT NULL, 
	reply_by DATETIME, 
	answer VARCHAR, 
	answered_at DATETIME, 
	answered_by VARCHAR, 
	told_at DATETIME, 
	draft_id VARCHAR, 
	photos_json VARCHAR, 
	moved_to VARCHAR, 
	PRIMARY KEY (id)
);

-- table: closurefingerprint
CREATE TABLE closurefingerprint (
	sha256 VARCHAR NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (sha256)
);

-- table: closurereport
CREATE TABLE closurereport (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	officer_id VARCHAR NOT NULL, 
	action_text VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: departmentassessment
CREATE TABLE departmentassessment (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	department_id VARCHAR NOT NULL, 
	question VARCHAR NOT NULL, 
	asked_by VARCHAR NOT NULL, 
	asked_at DATETIME NOT NULL, 
	due_at DATETIME NOT NULL, 
	verdict VARCHAR, 
	finding VARCHAR, 
	evidence VARCHAR, 
	action VARCHAR, 
	after_json VARCHAR NOT NULL, 
	answered_by VARCHAR, 
	answered_at DATETIME, 
	closed_at DATETIME, 
	dispute_at DATETIME, 
	authority_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (grievance_id, department_id)
);

-- table: departmenttask
CREATE TABLE departmenttask (
	id VARCHAR NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	number INTEGER NOT NULL, 
	category_id VARCHAR NOT NULL, 
	department_id VARCHAR NOT NULL, 
	officer_id VARCHAR, 
	description VARCHAR NOT NULL, 
	mandatory BOOLEAN NOT NULL, 
	"primary" BOOLEAN NOT NULL, 
	follows_case BOOLEAN NOT NULL, 
	status VARCHAR NOT NULL, 
	version INTEGER NOT NULL, 
	relevance_json VARCHAR, 
	created_by VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	due_at DATETIME NOT NULL, 
	started_at DATETIME, 
	completed_at DATETIME, 
	escalated_to VARCHAR, 
	escalated_at DATETIME, 
	escalation_reason VARCHAR, "kind" VARCHAR, 
	PRIMARY KEY (id)
);

-- table: detailrequest
CREATE TABLE detailrequest (
	grievance_id VARCHAR NOT NULL, 
	officer_id VARCHAR NOT NULL, 
	reason VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (grievance_id, officer_id)
);

-- table: draft
CREATE TABLE draft (
	id VARCHAR NOT NULL, 
	session_id VARCHAR NOT NULL, 
	language VARCHAR NOT NULL, 
	payload_json VARCHAR NOT NULL, 
	confirmed BOOLEAN NOT NULL, 
	grievance_id VARCHAR, 
	created_at DATETIME NOT NULL, "area_cell" VARCHAR, 
	PRIMARY KEY (id)
);

-- table: duplabel
CREATE TABLE duplabel (
	id INTEGER NOT NULL, 
	a VARCHAR NOT NULL, 
	b VARCHAR NOT NULL, 
	label BOOLEAN NOT NULL, 
	score FLOAT, 
	reviewer VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: emergencyalert
CREATE TABLE emergencyalert (
	id INTEGER NOT NULL, 
	session_id VARCHAR NOT NULL, 
	state VARCHAR NOT NULL, 
	sent_to VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, "kind" VARCHAR, "cancelled" BOOLEAN, 
	PRIMARY KEY (id)
);

-- table: escalationevent
CREATE TABLE escalationevent (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	"key" VARCHAR NOT NULL, 
	"trigger" VARCHAR NOT NULL, 
	outcome VARCHAR NOT NULL, 
	from_level INTEGER NOT NULL, 
	to_level INTEGER NOT NULL, 
	from_officer_id VARCHAR, 
	to_officer_id VARCHAR, 
	department_id VARCHAR, 
	reason VARCHAR NOT NULL, 
	missed_due_at DATETIME, 
	old_due_at DATETIME, 
	new_due_at DATETIME, 
	hours INTEGER, 
	policy_version INTEGER, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_escalation_trigger UNIQUE (grievance_id, "key")
);

-- table: evidence
CREATE TABLE evidence (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	officer_id VARCHAR NOT NULL, 
	sha256 VARCHAR NOT NULL, 
	phash VARCHAR, 
	taken_at DATETIME, 
	lat FLOAT, 
	lon FLOAT, 
	uploaded_at DATETIME NOT NULL, "report_id" INTEGER, "cycle_id" INTEGER, "stage" VARCHAR, "media_type" VARCHAR, "width" INTEGER, "height" INTEGER, "photo_lat" FLOAT, "photo_lon" FLOAT, "photo_taken_at" DATETIME, "device" VARCHAR, "software" VARCHAR, 
	PRIMARY KEY (id)
);

-- table: evidencecheck
CREATE TABLE evidencecheck (
	id INTEGER NOT NULL, 
	cycle_id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	result VARCHAR NOT NULL, 
	report_json VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: fieldverification
CREATE TABLE fieldverification (
	task_id VARCHAR NOT NULL, 
	cycle_id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	assigned_by VARCHAR NOT NULL, 
	assigned_at DATETIME NOT NULL, 
	outcome VARCHAR, 
	note VARCHAR NOT NULL, 
	recorded_by VARCHAR, 
	recorded_at DATETIME, 
	PRIMARY KEY (task_id)
);

-- table: firstresponse
CREATE TABLE firstresponse (
	grievance_id VARCHAR NOT NULL, 
	due_at DATETIME NOT NULL, 
	responded_at DATETIME, 
	responded_by VARCHAR, 
	how VARCHAR, 
	missed_at DATETIME, 
	PRIMARY KEY (grievance_id)
);

-- table: grievance
CREATE TABLE grievance (
	id VARCHAR NOT NULL, 
	domain VARCHAR NOT NULL, 
	category_id VARCHAR, 
	department_id VARCHAR, 
	officer_id VARCHAR, 
	description VARCHAR NOT NULL, 
	description_redacted VARCHAR NOT NULL, 
	summary_en VARCHAR, 
	sentiment VARCHAR, 
	language VARCHAR NOT NULL, 
	taluka VARCHAR NOT NULL, 
	locality VARCHAR, 
	lat FLOAT, 
	lon FLOAT, 
	h3_cell VARCHAR, 
	urgency VARCHAR NOT NULL, 
	priority VARCHAR NOT NULL, 
	priority_score FLOAT, 
	status VARCHAR(20) NOT NULL, 
	sensitive BOOLEAN NOT NULL, 
	identity_hiding BOOLEAN NOT NULL, 
	shield_token_hash VARCHAR, 
	citizen_hmac VARCHAR, 
	incident_id VARCHAR, 
	submitted_at DATETIME NOT NULL, 
	due_at DATETIME NOT NULL, 
	closed_at DATETIME, "english_text" VARCHAR, "same_issue_fp" VARCHAR, "same_person_fp" VARCHAR, "intake_confidence" FLOAT, "p_miss" FLOAT, "eta_low" DATE, "eta_high" DATE, "closure_risk" FLOAT, "sla_started_at" DATETIME, "signals_json" VARCHAR, "closure_checks_json" VARCHAR, "location_status" VARCHAR, "emergency" BOOLEAN, "policy_version" INTEGER, "answers_json" VARCHAR, "rework_due_at" DATETIME, "escalation_level" INTEGER, "adaptive_score" FLOAT, "anonymous" BOOLEAN, "assigned_at" DATETIME, "accepted_at" DATETIME, "transfers" INTEGER, "transfer_final" BOOLEAN, "chosen_department_id" VARCHAR, "ai_unsure" BOOLEAN, "ranking_json" VARCHAR, "area_cell" VARCHAR, "main_case_id" VARCHAR, "link_kind" VARCHAR, "closed_with" VARCHAR, 
	PRIMARY KEY (id)
);

-- table: historicalcase
CREATE TABLE historicalcase (
	grievance_id VARCHAR NOT NULL, 
	complaint_text VARCHAR NOT NULL, 
	category_id VARCHAR NOT NULL, 
	category VARCHAR NOT NULL, 
	subcategory VARCHAR NOT NULL, 
	department_id VARCHAR NOT NULL, 
	broad_location_taluka VARCHAR NOT NULL, 
	broad_location_locality VARCHAR NOT NULL, 
	submission_date DATE NOT NULL, 
	resolution_date DATE, 
	status VARCHAR NOT NULL, 
	resolution_text VARCHAR NOT NULL, 
	citizen_feedback VARCHAR NOT NULL, 
	priority VARCHAR NOT NULL, 
	sla_days INTEGER NOT NULL, 
	sensitive BOOLEAN NOT NULL, 
	identity_hiding BOOLEAN NOT NULL, 
	resolution_actor VARCHAR NOT NULL, 
	ai_auto_closed BOOLEAN NOT NULL, 
	data_origin VARCHAR NOT NULL, 
	PRIMARY KEY (grievance_id)
);

-- table: incident
CREATE TABLE incident (
	id VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	created_by VARCHAR NOT NULL, 
	PRIMARY KEY (id)
);

-- table: infrastructureasset
CREATE TABLE infrastructureasset (
	id VARCHAR NOT NULL, 
	domain VARCHAR NOT NULL, 
	kind VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	taluka VARCHAR NOT NULL, 
	locality VARCHAR, 
	lat FLOAT, 
	lon FLOAT, 
	synthetic BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: inspectionrecommendation
CREATE TABLE inspectionrecommendation (
	id INTEGER NOT NULL, 
	domain VARCHAR NOT NULL, 
	hotspot_id VARCHAR NOT NULL, 
	root_cause VARCHAR NOT NULL, 
	department_id VARCHAR NOT NULL, 
	supporting_grievance_ids_json VARCHAR NOT NULL, 
	suggested_scope VARCHAR NOT NULL, 
	reason VARCHAR NOT NULL, 
	status VARCHAR NOT NULL, 
	decided_by VARCHAR, 
	decided_at DATETIME, 
	decision_note VARCHAR, 
	task_id VARCHAR, 
	policy_version INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: ledgerentry
CREATE TABLE ledgerentry (
	seq INTEGER NOT NULL, 
	record_json VARCHAR NOT NULL, 
	prev_hash VARCHAR NOT NULL, 
	hash VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (seq)
);

-- table: officercredential
CREATE TABLE officercredential (
	domain VARCHAR NOT NULL, 
	officer_id VARCHAR NOT NULL, 
	password_hash VARCHAR NOT NULL, 
	PRIMARY KEY (domain, officer_id)
);

-- table: outboxmessage
CREATE TABLE outboxmessage (
	id INTEGER NOT NULL, 
	channel VARCHAR NOT NULL, 
	recipient_ref VARCHAR NOT NULL, 
	template VARCHAR NOT NULL, 
	body_redacted VARCHAR NOT NULL, 
	grievance_id VARCHAR, 
	tier VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	delivered BOOLEAN NOT NULL, "attempts" INTEGER, "failed" BOOLEAN, "last_error" VARCHAR, "delivered_at" DATETIME, "claimed_at" DATETIME, 
	PRIMARY KEY (id)
);

-- table: policyattempt
CREATE TABLE policyattempt (
	id INTEGER NOT NULL, 
	domain VARCHAR NOT NULL, 
	version INTEGER NOT NULL, 
	result VARCHAR NOT NULL, 
	detail_json VARCHAR NOT NULL, 
	digest VARCHAR, 
	"by" VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: policychange
CREATE TABLE policychange (
	grievance_id VARCHAR NOT NULL, 
	version INTEGER NOT NULL, 
	old_department_id VARCHAR, 
	new_department_id VARCHAR, 
	old_officer_id VARCHAR, 
	new_officer_id VARCHAR, 
	old_due_at DATETIME NOT NULL, 
	new_due_at DATETIME NOT NULL, 
	asks_json VARCHAR NOT NULL, 
	"by" VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (grievance_id, version)
);

-- table: policyversion
CREATE TABLE policyversion (
	domain VARCHAR NOT NULL, 
	version INTEGER NOT NULL, 
	digest VARCHAR NOT NULL, 
	files_json VARCHAR NOT NULL, 
	summary_json VARCHAR NOT NULL, 
	applied_by VARCHAR NOT NULL, 
	applied_at DATETIME NOT NULL, 
	PRIMARY KEY (domain, version), 
	CONSTRAINT uq_policy_digest UNIQUE (domain, digest)
);

-- table: priorityentry
CREATE TABLE priorityentry (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	seq INTEGER NOT NULL, 
	score FLOAT NOT NULL, 
	previous_score FLOAT, 
	level VARCHAR NOT NULL, 
	priority VARCHAR NOT NULL, 
	components_json VARCHAR NOT NULL, 
	weights_json VARCHAR NOT NULL, 
	points FLOAT NOT NULL, 
	"trigger" VARCHAR NOT NULL, 
	reason VARCHAR NOT NULL, 
	actor VARCHAR NOT NULL, 
	user_id VARCHAR, 
	policy_version INTEGER, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_priority_seq UNIQUE (grievance_id, seq)
);

-- table: processingtask
CREATE TABLE processingtask (
	grievance_id VARCHAR NOT NULL, 
	kind VARCHAR NOT NULL, 
	state VARCHAR NOT NULL, 
	attempts INTEGER NOT NULL, 
	tries INTEGER NOT NULL, 
	queued_at DATETIME NOT NULL, 
	not_before DATETIME, 
	lease_until DATETIME, 
	started_at DATETIME, 
	finished_at DATETIME, 
	error VARCHAR, 
	result_json VARCHAR, 
	PRIMARY KEY (grievance_id, kind)
);

-- table: reviewitem
CREATE TABLE reviewitem (
	id INTEGER NOT NULL, 
	kind VARCHAR NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	related_id VARCHAR, 
	reason VARCHAR NOT NULL, 
	payload_json VARCHAR NOT NULL, 
	state VARCHAR NOT NULL, 
	decided_by VARCHAR, 
	decided_at DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: reworkdeadline
CREATE TABLE reworkdeadline (
	grievance_id VARCHAR NOT NULL, 
	round INTEGER NOT NULL, 
	opened_at DATETIME NOT NULL, 
	due_at DATETIME NOT NULL, 
	sla_days INTEGER NOT NULL, 
	policy_version INTEGER, 
	opened_by VARCHAR NOT NULL, 
	PRIMARY KEY (grievance_id, round)
);

-- table: routingdecision
CREATE TABLE routingdecision (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	"by" VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	cause VARCHAR, 
	predictions_json VARCHAR NOT NULL, 
	category_id VARCHAR, 
	department_id VARCHAR NOT NULL, 
	secondary_json VARCHAR NOT NULL, 
	assessments_json VARCHAR NOT NULL, 
	differs BOOLEAN NOT NULL, 
	reason VARCHAR NOT NULL, 
	feedback VARCHAR, 
	fits BOOLEAN NOT NULL, 
	new_kind VARCHAR, 
	weights_version INTEGER NOT NULL, 
	PRIMARY KEY (id)
);

-- table: securityevent
CREATE TABLE securityevent (
	id INTEGER NOT NULL, 
	event_kind VARCHAR NOT NULL, 
	category VARCHAR NOT NULL, 
	grievance_id VARCHAR, 
	task_id VARCHAR, 
	source VARCHAR NOT NULL, 
	attempted_action VARCHAR, 
	blocked BOOLEAN NOT NULL, 
	reason VARCHAR NOT NULL, 
	actor_id VARCHAR, 
	actor_role VARCHAR, 
	processing_continued BOOLEAN NOT NULL, 
	dedup_key VARCHAR, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (dedup_key)
);

-- table: seedcategory
CREATE TABLE seedcategory (
	category_id VARCHAR NOT NULL, 
	category VARCHAR NOT NULL, 
	subcategory VARCHAR NOT NULL, 
	responsible_department_id VARCHAR NOT NULL, 
	sla_days INTEGER NOT NULL, 
	sensitive BOOLEAN NOT NULL, 
	identity_hiding BOOLEAN NOT NULL, 
	default_priority VARCHAR NOT NULL, 
	auto_resolution_allowed BOOLEAN NOT NULL, 
	PRIMARY KEY (category_id)
);

-- table: seeddepartment
CREATE TABLE seeddepartment (
	department_id VARCHAR NOT NULL, 
	department_name VARCHAR NOT NULL, 
	PRIMARY KEY (department_id)
);

-- table: seedmeta
CREATE TABLE seedmeta (
	domain VARCHAR NOT NULL, 
	history_sha256 VARCHAR NOT NULL, 
	seeded_at DATETIME NOT NULL, 
	PRIMARY KEY (domain)
);

-- table: seedofficer
CREATE TABLE seedofficer (
	officer_id VARCHAR NOT NULL, 
	department_id VARCHAR NOT NULL, 
	level INTEGER NOT NULL, 
	max_load INTEGER NOT NULL, 
	PRIMARY KEY (officer_id)
);

-- table: statusevent
CREATE TABLE statusevent (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	from_status VARCHAR, 
	to_status VARCHAR NOT NULL, 
	actor VARCHAR NOT NULL, 
	user_id VARCHAR, 
	note VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: submissionidempotency
CREATE TABLE submissionidempotency (
	idempotency_key VARCHAR NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	owner_ref VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (idempotency_key)
);

-- table: taskdependency
CREATE TABLE taskdependency (
	task_id VARCHAR NOT NULL, 
	prerequisite_id VARCHAR NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	PRIMARY KEY (task_id, prerequisite_id)
);

-- table: taskevent
CREATE TABLE taskevent (
	id INTEGER NOT NULL, 
	task_id VARCHAR NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	kind VARCHAR NOT NULL, 
	from_status VARCHAR, 
	to_status VARCHAR, 
	actor VARCHAR NOT NULL, 
	user_id VARCHAR, 
	note VARCHAR NOT NULL, 
	progress BOOLEAN NOT NULL, 
	at DATETIME NOT NULL, "finding" VARCHAR, "photo_id" INTEGER, 
	PRIMARY KEY (id)
);

-- table: taskevidence
CREATE TABLE taskevidence (
	id INTEGER NOT NULL, 
	task_id VARCHAR NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	officer_id VARCHAR NOT NULL, 
	sha256 VARCHAR NOT NULL, 
	phash VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: taskrequest
CREATE TABLE taskrequest (
	"key" VARCHAR NOT NULL, 
	digest VARCHAR NOT NULL, 
	outcome VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY ("key")
);

-- table: tasktransfer
CREATE TABLE tasktransfer (
	id INTEGER NOT NULL, 
	task_id VARCHAR NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	from_department_id VARCHAR NOT NULL, 
	to_department_id VARCHAR NOT NULL, 
	from_officer_id VARCHAR, 
	to_officer_id VARCHAR, 
	reason VARCHAR NOT NULL, 
	findings VARCHAR, 
	progress BOOLEAN NOT NULL, 
	outcome VARCHAR NOT NULL, 
	"by" VARCHAR NOT NULL, 
	at DATETIME NOT NULL, "finding" VARCHAR, "case_event_id" INTEGER, 
	PRIMARY KEY (id)
);

-- table: verificationcycle
CREATE TABLE verificationcycle (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	number INTEGER NOT NULL, 
	report_id INTEGER, 
	officer_id VARCHAR, 
	state VARCHAR NOT NULL, 
	opened_at DATETIME NOT NULL, 
	asked_at DATETIME, 
	asks INTEGER NOT NULL, 
	reminders_sent INTEGER NOT NULL, 
	last_reminder_at DATETIME, 
	unresponsive_at DATETIME, 
	escalated_at DATETIME, 
	result VARCHAR, 
	policy_version INTEGER, 
	ended_at DATETIME, 
	ended_by VARCHAR, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_verification_cycle UNIQUE (grievance_id, number)
);

-- table: verificationevent
CREATE TABLE verificationevent (
	id INTEGER NOT NULL, 
	cycle_id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	kind VARCHAR NOT NULL, 
	state VARCHAR NOT NULL, 
	actor VARCHAR NOT NULL, 
	user_id VARCHAR, 
	note VARCHAR NOT NULL, 
	at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

-- table: watchdogstate
CREATE TABLE watchdogstate (
	grievance_id VARCHAR NOT NULL, 
	last_reminder_at DATETIME, 
	reminders_sent INTEGER NOT NULL, 
	PRIMARY KEY (grievance_id)
);

-- table: workorder
CREATE TABLE workorder (
	id INTEGER NOT NULL, 
	grievance_id VARCHAR NOT NULL, 
	officer_id VARCHAR NOT NULL, 
	instructions VARCHAR NOT NULL, 
	created_by VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, "ended_at" DATETIME, "dedup_key" VARCHAR, 
	PRIMARY KEY (id)
);

-- index: ix_alert_grievance_id
CREATE INDEX ix_alert_grievance_id ON alert (grievance_id);

-- index: ix_alert_kind
CREATE INDEX ix_alert_kind ON alert (kind);

-- index: ix_areaincident_grievance_id
CREATE INDEX ix_areaincident_grievance_id ON areaincident (grievance_id);

-- index: ix_callbacksession_citizen_hmac
CREATE INDEX ix_callbacksession_citizen_hmac ON callbacksession (citizen_hmac);

-- index: ix_casefollower_citizen_hmac
CREATE INDEX ix_casefollower_citizen_hmac ON casefollower (citizen_hmac);

-- index: ix_casefollower_grievance_id
CREATE INDEX ix_casefollower_grievance_id ON casefollower (grievance_id);

-- index: ix_casestanding_due_at
CREATE INDEX ix_casestanding_due_at ON casestanding (due_at);

-- index: ix_casestanding_human_at
CREATE INDEX ix_casestanding_human_at ON casestanding (human_at);

-- index: ix_casetransfer_grievance_id
CREATE INDEX ix_casetransfer_grievance_id ON casetransfer (grievance_id);

-- index: ix_casetransfer_state
CREATE INDEX ix_casetransfer_state ON casetransfer (state);

-- index: ix_citizenanswer_grievance_id
CREATE INDEX ix_citizenanswer_grievance_id ON citizenanswer (grievance_id);

-- index: ix_citizenphoto_grievance_id
CREATE INDEX ix_citizenphoto_grievance_id ON citizenphoto (grievance_id);

-- index: ix_citizenphoto_session_id
CREATE INDEX ix_citizenphoto_session_id ON citizenphoto (session_id);

-- index: ix_citizenquestion_grievance_id
CREATE INDEX ix_citizenquestion_grievance_id ON citizenquestion (grievance_id);

-- index: ix_citizenupdate_draft_id
CREATE INDEX ix_citizenupdate_draft_id ON citizenupdate (draft_id);

-- index: ix_citizenupdate_grievance_id
CREATE INDEX ix_citizenupdate_grievance_id ON citizenupdate (grievance_id);

-- index: ix_citizenupdate_urgent
CREATE INDEX ix_citizenupdate_urgent ON citizenupdate (urgent);

-- index: ix_closurefingerprint_grievance_id
CREATE INDEX ix_closurefingerprint_grievance_id ON closurefingerprint (grievance_id);

-- index: ix_closurereport_grievance_id
CREATE INDEX ix_closurereport_grievance_id ON closurereport (grievance_id);

-- index: ix_departmentassessment_closed_at
CREATE INDEX ix_departmentassessment_closed_at ON departmentassessment (closed_at);

-- index: ix_departmentassessment_department_id
CREATE INDEX ix_departmentassessment_department_id ON departmentassessment (department_id);

-- index: ix_departmentassessment_grievance_id
CREATE INDEX ix_departmentassessment_grievance_id ON departmentassessment (grievance_id);

-- index: ix_departmenttask_department_id
CREATE INDEX ix_departmenttask_department_id ON departmenttask (department_id);

-- index: ix_departmenttask_grievance_id
CREATE INDEX ix_departmenttask_grievance_id ON departmenttask (grievance_id);

-- index: ix_departmenttask_kind
CREATE INDEX "ix_departmenttask_kind" ON "departmenttask" ("kind");

-- index: ix_departmenttask_officer_id
CREATE INDEX ix_departmenttask_officer_id ON departmenttask (officer_id);

-- index: ix_departmenttask_status
CREATE INDEX ix_departmenttask_status ON departmenttask (status);

-- index: ix_draft_session_id
CREATE INDEX ix_draft_session_id ON draft (session_id);

-- index: ix_duplabel_a
CREATE INDEX ix_duplabel_a ON duplabel (a);

-- index: ix_duplabel_b
CREATE INDEX ix_duplabel_b ON duplabel (b);

-- index: ix_emergencyalert_session_id
CREATE INDEX ix_emergencyalert_session_id ON emergencyalert (session_id);

-- index: ix_escalationevent_at
CREATE INDEX ix_escalationevent_at ON escalationevent (at);

-- index: ix_escalationevent_department_id
CREATE INDEX ix_escalationevent_department_id ON escalationevent (department_id);

-- index: ix_escalationevent_grievance_id
CREATE INDEX ix_escalationevent_grievance_id ON escalationevent (grievance_id);

-- index: ix_escalationevent_trigger
CREATE INDEX ix_escalationevent_trigger ON escalationevent ("trigger");

-- index: ix_evidence_cycle_id
CREATE INDEX "ix_evidence_cycle_id" ON "evidence" ("cycle_id");

-- index: ix_evidence_grievance_id
CREATE INDEX ix_evidence_grievance_id ON evidence (grievance_id);

-- index: ix_evidence_report_id
CREATE INDEX "ix_evidence_report_id" ON "evidence" ("report_id");

-- index: ix_evidence_sha256
CREATE INDEX ix_evidence_sha256 ON evidence (sha256);

-- index: ix_evidencecheck_cycle_id
CREATE INDEX ix_evidencecheck_cycle_id ON evidencecheck (cycle_id);

-- index: ix_evidencecheck_grievance_id
CREATE INDEX ix_evidencecheck_grievance_id ON evidencecheck (grievance_id);

-- index: ix_fieldverification_cycle_id
CREATE INDEX ix_fieldverification_cycle_id ON fieldverification (cycle_id);

-- index: ix_fieldverification_grievance_id
CREATE INDEX ix_fieldverification_grievance_id ON fieldverification (grievance_id);

-- index: ix_firstresponse_due_at
CREATE INDEX ix_firstresponse_due_at ON firstresponse (due_at);

-- index: ix_firstresponse_responded_at
CREATE INDEX ix_firstresponse_responded_at ON firstresponse (responded_at);

-- index: ix_grievance_area_cell
CREATE INDEX "ix_grievance_area_cell" ON "grievance" ("area_cell");

-- index: ix_grievance_assigned_at
CREATE INDEX "ix_grievance_assigned_at" ON "grievance" ("assigned_at");

-- index: ix_grievance_category_id
CREATE INDEX ix_grievance_category_id ON grievance (category_id);

-- index: ix_grievance_citizen_hmac
CREATE INDEX ix_grievance_citizen_hmac ON grievance (citizen_hmac);

-- index: ix_grievance_department_id
CREATE INDEX ix_grievance_department_id ON grievance (department_id);

-- index: ix_grievance_h3_cell
CREATE INDEX ix_grievance_h3_cell ON grievance (h3_cell);

-- index: ix_grievance_incident_id
CREATE INDEX ix_grievance_incident_id ON grievance (incident_id);

-- index: ix_grievance_main_case_id
CREATE INDEX "ix_grievance_main_case_id" ON "grievance" ("main_case_id");

-- index: ix_grievance_officer_id
CREATE INDEX ix_grievance_officer_id ON grievance (officer_id);

-- index: ix_grievance_same_issue_fp
CREATE INDEX "ix_grievance_same_issue_fp" ON "grievance" ("same_issue_fp");

-- index: ix_grievance_same_person_fp
CREATE INDEX "ix_grievance_same_person_fp" ON "grievance" ("same_person_fp");

-- index: ix_grievance_status
CREATE INDEX ix_grievance_status ON grievance (status);

-- index: ix_historicalcase_broad_location_taluka
CREATE INDEX ix_historicalcase_broad_location_taluka ON historicalcase (broad_location_taluka);

-- index: ix_historicalcase_category_id
CREATE INDEX ix_historicalcase_category_id ON historicalcase (category_id);

-- index: ix_historicalcase_department_id
CREATE INDEX ix_historicalcase_department_id ON historicalcase (department_id);

-- index: ix_infrastructureasset_domain
CREATE INDEX ix_infrastructureasset_domain ON infrastructureasset (domain);

-- index: ix_infrastructureasset_kind
CREATE INDEX ix_infrastructureasset_kind ON infrastructureasset (kind);

-- index: ix_infrastructureasset_taluka
CREATE INDEX ix_infrastructureasset_taluka ON infrastructureasset (taluka);

-- index: ix_inspectionrecommendation_department_id
CREATE INDEX ix_inspectionrecommendation_department_id ON inspectionrecommendation (department_id);

-- index: ix_inspectionrecommendation_domain
CREATE INDEX ix_inspectionrecommendation_domain ON inspectionrecommendation (domain);

-- index: ix_inspectionrecommendation_hotspot_id
CREATE INDEX ix_inspectionrecommendation_hotspot_id ON inspectionrecommendation (hotspot_id);

-- index: ix_inspectionrecommendation_status
CREATE INDEX ix_inspectionrecommendation_status ON inspectionrecommendation (status);

-- index: ix_ledgerentry_hash
CREATE INDEX ix_ledgerentry_hash ON ledgerentry (hash);

-- index: ix_outboxmessage_grievance_id
CREATE INDEX ix_outboxmessage_grievance_id ON outboxmessage (grievance_id);

-- index: ix_policyattempt_domain
CREATE INDEX ix_policyattempt_domain ON policyattempt (domain);

-- index: ix_priorityentry_at
CREATE INDEX ix_priorityentry_at ON priorityentry (at);

-- index: ix_priorityentry_grievance_id
CREATE INDEX ix_priorityentry_grievance_id ON priorityentry (grievance_id);

-- index: ix_processingtask_state
CREATE INDEX ix_processingtask_state ON processingtask (state);

-- index: ix_reviewitem_grievance_id
CREATE INDEX ix_reviewitem_grievance_id ON reviewitem (grievance_id);

-- index: ix_reviewitem_kind
CREATE INDEX ix_reviewitem_kind ON reviewitem (kind);

-- index: ix_reviewitem_state
CREATE INDEX ix_reviewitem_state ON reviewitem (state);

-- index: ix_routingdecision_grievance_id
CREATE INDEX ix_routingdecision_grievance_id ON routingdecision (grievance_id);

-- index: ix_securityevent_category
CREATE INDEX ix_securityevent_category ON securityevent (category);

-- index: ix_securityevent_event_kind
CREATE INDEX ix_securityevent_event_kind ON securityevent (event_kind);

-- index: ix_securityevent_grievance_id
CREATE INDEX ix_securityevent_grievance_id ON securityevent (grievance_id);

-- index: ix_securityevent_source
CREATE INDEX ix_securityevent_source ON securityevent (source);

-- index: ix_seedofficer_department_id
CREATE INDEX ix_seedofficer_department_id ON seedofficer (department_id);

-- index: ix_statusevent_grievance_id
CREATE INDEX ix_statusevent_grievance_id ON statusevent (grievance_id);

-- index: ix_submissionidempotency_grievance_id
CREATE INDEX ix_submissionidempotency_grievance_id ON submissionidempotency (grievance_id);

-- index: ix_taskdependency_grievance_id
CREATE INDEX ix_taskdependency_grievance_id ON taskdependency (grievance_id);

-- index: ix_taskevent_grievance_id
CREATE INDEX ix_taskevent_grievance_id ON taskevent (grievance_id);

-- index: ix_taskevent_task_id
CREATE INDEX ix_taskevent_task_id ON taskevent (task_id);

-- index: ix_taskevidence_grievance_id
CREATE INDEX ix_taskevidence_grievance_id ON taskevidence (grievance_id);

-- index: ix_taskevidence_sha256
CREATE INDEX ix_taskevidence_sha256 ON taskevidence (sha256);

-- index: ix_taskevidence_task_id
CREATE INDEX ix_taskevidence_task_id ON taskevidence (task_id);

-- index: ix_tasktransfer_grievance_id
CREATE INDEX ix_tasktransfer_grievance_id ON tasktransfer (grievance_id);

-- index: ix_tasktransfer_task_id
CREATE INDEX ix_tasktransfer_task_id ON tasktransfer (task_id);

-- index: ix_verificationcycle_grievance_id
CREATE INDEX ix_verificationcycle_grievance_id ON verificationcycle (grievance_id);

-- index: ix_verificationcycle_officer_id
CREATE INDEX ix_verificationcycle_officer_id ON verificationcycle (officer_id);

-- index: ix_verificationcycle_report_id
CREATE INDEX ix_verificationcycle_report_id ON verificationcycle (report_id);

-- index: ix_verificationcycle_state
CREATE INDEX ix_verificationcycle_state ON verificationcycle (state);

-- index: ix_verificationevent_cycle_id
CREATE INDEX ix_verificationevent_cycle_id ON verificationevent (cycle_id);

-- index: ix_verificationevent_grievance_id
CREATE INDEX ix_verificationevent_grievance_id ON verificationevent (grievance_id);

-- index: ix_workorder_dedup_key
CREATE UNIQUE INDEX "ix_workorder_dedup_key" ON "workorder" ("dedup_key");

-- index: ix_workorder_grievance_id
CREATE INDEX ix_workorder_grievance_id ON workorder (grievance_id);

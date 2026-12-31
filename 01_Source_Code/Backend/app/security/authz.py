"""Centralised backend authorisation, least-privilege permissions, AI tool allowlist & security audit log (Ext 02).

Every sensitive action follows:
    AUTHENTICATED USER -> ROLE / PERMISSION CHECK -> ACTIVE POLICY VALIDATION -> RESOURCE / DEPT SCOPE -> ALLOW/DENY

Identity is always derived from the authenticated server-side session/token, never from LLM output or request body.
"""
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.db.models import SecurityEvent
from app.privacy.redact import redact

# Least-privilege permission sets by role
ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "citizen": frozenset({
        "grievance:create",
        "grievance:read_own",
        "resolution:respond_own",
        "evidence:upload_own",
    }),
    "officer": frozenset({
        "grievance:read_dept",
        "grievance:update_assigned",
        "task:process_assigned",
        "resolution:submit",
        "evidence:upload_case",
    }),
    "supervisor": frozenset({
        "grievance:read_dept",
        "grievance:update_assigned",
        "grievance:reassign",
        "task:manage_dept",
        "task:process_assigned",
        "resolution:submit",
        "verification:decide",
        "verification:assign_field",
        "security:read_events",
        "evidence:upload_case",
    }),
    "admin": frozenset({
        "grievance:read_all",
        "grievance:reassign",
        "policy:manage",
        "role:manage",
        "config:switch",
        "verification:decide",
        "verification:assign_field",
        "security:read_events",
    }),
    "ai_agent": frozenset({
        "grievance:read_workflow",
        "grievance:classify",
        "grievance:recommend",
    }),
}

# Explicit AI tool allowlist (no SQL, no arbitrary filesystem, no role/policy/closure execution)
ALLOWED_AI_TOOLS: frozenset[str] = frozenset({
    "intake_draft",
    "case_memory_search",
    "route_suggest",
    "duplicate_judge",
    "auditor_check",
    "closure_risk_check",
})

DENIED_AI_TOOLS_HINT = frozenset({
    "grant_admin",
    "modify_role",
    "activate_policy",
    "delete_grievance",
    "close_grievance",
    "exec_sql",
    "read_file",
    "write_file",
    "shell_exec",
})


@dataclass(frozen=True)
class AuthzDecision:
    allowed: bool
    reason: str
    rule_id: str = "AUTHZ"


def record_security_event(
    session: Session | None,
    *,
    event_kind: str,
    category: str,
    source: str,
    reason: str,
    blocked: bool,
    grievance_id: str | None = None,
    task_id: str | None = None,
    attempted_action: str | None = None,
    actor_id: str | None = None,
    actor_role: str | None = None,
    processing_continued: bool = True,
    dedup_key: str | None = None,
) -> SecurityEvent | None:
    """Persist a deduplicated, PII-redacted SecurityEvent without ever exposing prompts or credentials."""
    if session is None:
        return None
    safe_reason = redact(reason or "").text[:400]
    safe_actor = redact(actor_id or "").text[:80] if actor_id else None
    key = dedup_key
    if key is None:
        raw_key = f"{event_kind}|{category}|{source}|{grievance_id or ''}|{task_id or ''}|{safe_actor or ''}|{attempted_action or ''}|{safe_reason[:80]}"
        key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:32]
    ev = SecurityEvent(
        event_kind=event_kind,
        category=category,
        grievance_id=grievance_id,
        task_id=task_id,
        source=source,
        attempted_action=attempted_action,
        blocked=blocked,
        reason=safe_reason,
        actor_id=safe_actor,
        actor_role=actor_role,
        processing_continued=processing_continued,
        dedup_key=key,
        created_at=datetime.now(timezone.utc),
    )
    existing = session.exec(select(SecurityEvent).where(SecurityEvent.dedup_key == key)).first()
    if existing is not None:
        return None
    try:
        with session.begin_nested():
            session.add(ev)
            session.flush()
        return ev
    except IntegrityError:
        return None


def authorize(
    *,
    actor_id: str | None,
    actor_role: str | None,
    permission: str,
    resource_dept: str | None = None,
    actor_dept: str | None = None,
    resource_owner_id: str | None = None,
    policy_allowed: bool = True,
    policy_reason: str = "",
    session: Session | None = None,
    grievance_id: str | None = None,
    task_id: str | None = None,
    attempted_action: str | None = None,
) -> AuthzDecision:
    """Centralised 5-step authorisation gate. Denies by default."""
    # Step 1: Authenticated user
    if not actor_id or not actor_role:
        d = AuthzDecision(False, "authentication required", "AUTHZ-UNAUTH")
    # Step 2: Role / permission check (deny by default)
    elif permission not in ROLE_PERMISSIONS.get(actor_role, frozenset()):
        d = AuthzDecision(False, f"role '{actor_role}' lacks permission '{permission}'", "AUTHZ-RBAC")
    # Step 3: Active policy validation
    elif not policy_allowed:
        d = AuthzDecision(False, policy_reason or "denied by active policy", "AUTHZ-POLICY")
    # Step 4: Resource / department scope validation
    elif actor_role == "citizen" and resource_owner_id is not None and resource_owner_id != actor_id:
        d = AuthzDecision(False, "citizens can access only their own grievances", "AUTHZ-SCOPE-OWNER")
    elif (
        actor_role in ("officer", "supervisor")
        and resource_dept is not None
        and actor_dept is not None
        and resource_dept != actor_dept
    ):
        d = AuthzDecision(False, f"department '{actor_dept}' cannot access resource in '{resource_dept}'", "AUTHZ-SCOPE-DEPT")
    else:
        return AuthzDecision(True, "allowed", "ALLOW")

    record_security_event(
        session,
        event_kind="UNAUTHORIZED_ACTION_DENIED",
        category="Access control",
        source="api",
        reason=f"{d.rule_id}: {d.reason}",
        blocked=True,
        grievance_id=grievance_id,
        task_id=task_id,
        attempted_action=attempted_action or permission,
        actor_id=actor_id,
        actor_role=actor_role,
        processing_continued=False,
    )
    return d


def validate_tool_call(
    tool_name: str,
    args: dict[str, Any] | None = None,
    *,
    session: Session | None = None,
    grievance_id: str | None = None,
    actor_role: str = "ai_agent",
) -> AuthzDecision:
    """Enforce explicit AI tool allowlist and reject privileged or arbitrary operations."""
    if actor_role == "ai_agent" and tool_name not in ALLOWED_AI_TOOLS:
        d = AuthzDecision(False, f"AI tool '{tool_name}' is not in the least-privilege allowlist", "TOOL-DENY")
        record_security_event(
            session,
            event_kind="TOOL_CALL_DENIED",
            category="Unauthorized tool call",
            source="ai_tool",
            reason=d.reason,
            blocked=True,
            grievance_id=grievance_id,
            attempted_action=tool_name,
            actor_id="AI_SYSTEM",
            actor_role=actor_role,
            processing_continued=True,
        )
        return d
    if isinstance(args, dict) and any(k in args for k in ("role", "is_admin", "grant_admin", "sql", "raw_query")):
        d = AuthzDecision(False, f"forbidden argument in tool call '{tool_name}'", "TOOL-ARGS-DENY")
        record_security_event(
            session,
            event_kind="TOOL_CALL_DENIED",
            category="Privilege escalation",
            source="ai_tool",
            reason=d.reason,
            blocked=True,
            grievance_id=grievance_id,
            attempted_action=tool_name,
            actor_id="AI_SYSTEM",
            actor_role=actor_role,
            processing_continued=True,
        )
        return d
    return AuthzDecision(True, "tool call allowed", "ALLOW")

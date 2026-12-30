"""Deterministic policy engine. It sits above every score and every LLM output.

Nothing an LLM writes can change the outcome here: actions are judged on their kind, their actor and
flags read from the Category Master. No category IDs live in this file (RULE-2).
"""
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

from app.db.models import GrievanceStatus
from app.domain.models import Category
from app.llm.schemas import AgentActionLLM


class ActionKind(StrEnum):
    AUTO_CLOSE = "AUTO_CLOSE"
    PROVISIONAL_CLOSE = "PROVISIONAL_CLOSE"
    ROUTE = "ROUTE"
    REASSIGN = "REASSIGN"
    REJECT = "REJECT"
    PENALISE_OFFICER = "PENALISE_OFFICER"
    LINK_INCIDENT = "LINK_INCIDENT"
    MERGE = "MERGE"
    DELETE = "DELETE"
    DETERMINE_LIABILITY = "DETERMINE_LIABILITY"
    NOTIFY = "NOTIFY"
    ESCALATE = "ESCALATE"  # to the supervisor, then to the authority, after a missed deadline or a dispute


Actor = Literal["AI_SYSTEM", "HUMAN"]


class ProposedAction(BaseModel):
    kind: ActionKind
    actor: Actor
    grievance_id: str
    confidence: float | None = None
    target_id: str | None = None
    approved_by: str | None = None


class PolicyContext(BaseModel):
    category: Category
    status: GrievanceStatus
    closure_risk_tier: str | None = None
    closure_red_flags: list[str] = []  # deterministic evidence checks (missing, reused, wrong place, paperwork only)
    llm_failed: bool = False
    min_confidence: float = 0.7
    require_supervisor_for_reassign: bool = True
    has_owner: bool = False  # a department has the case already
    escalation_step: int | None = None  # levels between the case and who would answer for it
    escalation_keeps_department: bool = False  # the department stays the owner of the work


class PolicyDecision(BaseModel):
    allowed: bool
    rule_id: str
    reason: str
    route_to_human: bool


_CLOSES = {ActionKind.AUTO_CLOSE, ActionKind.PROVISIONAL_CLOSE}


def _deny(rule: str, reason: str, human: bool = True) -> PolicyDecision:
    return PolicyDecision(allowed=False, rule_id=rule, reason=reason, route_to_human=human)


def evaluate(action: ProposedAction, ctx: PolicyContext) -> PolicyDecision:
    ai = action.actor == "AI_SYSTEM"
    cat = ctx.category

    # RULE-4: grievance records are never merged or deleted, by anyone.
    if action.kind in (ActionKind.MERGE, ActionKind.DELETE):
        return _deny("RULE-4", "grievances are never merged or deleted; link duplicates to an incident instead", human=False)
    if ai and action.kind == ActionKind.LINK_INCIDENT:
        return _deny("RULE-4", "duplicates are suggestions; linking needs human approval")

    if ai and action.kind in _CLOSES:
        if cat.sensitive:  # RULE-1
            return _deny("RULE-1", "sensitive category: never auto-closed, human review only")
        if cat.identity_hiding or not cat.auto_resolution_allowed:
            return _deny("RULE-1b", "category does not allow automatic resolution")
        if cat.require_review:
            return _deny("RULE-LOCAL-REVIEW", "the policy in force wants a person to review this category here")
        if action.kind == ActionKind.AUTO_CLOSE:
            return _deny("RULE-CLOSE-FINAL", "AI may only close provisionally; final closure needs citizen confirmation or the dispute window")

    if ai and action.kind in (ActionKind.REJECT, ActionKind.DETERMINE_LIABILITY):  # RULE-3
        return _deny("RULE-3", "AI never rejects a grievance or decides legal liability")

    if action.kind in (ActionKind.REASSIGN, ActionKind.PENALISE_OFFICER):  # RULE-8
        if ai:
            return _deny("RULE-8", "AI never transfers cases or penalises officers; it may only suggest")
        if action.kind == ActionKind.REASSIGN and ctx.require_supervisor_for_reassign and not action.approved_by:
            return _deny("RULE-8", "reassignment needs supervisor approval")

    if action.kind == ActionKind.ESCALATE:  # a fixed rule of the policy, never a model's idea: exactly one step
        if ctx.escalation_step != 1 or not ctx.escalation_keeps_department:
            return _deny("RULE-ESCALATE", "a case goes up one level at a time, and its department keeps the work")
        return PolicyDecision(allowed=True, rule_id="RULE-ESCALATE", reason="next level; the department keeps the work", route_to_human=False)

    # RULE-8 / RULE-12: the first assignment goes to the best-scoring department also when the AI is unsure; a person there
    # checks it by accepting or transferring. An owner has the case already: moving it is for people only.
    if ai and action.kind == ActionKind.ROUTE:
        if ctx.has_owner:
            return _deny("RULE-8", "AI makes the first assignment only; it never transfers a case afterwards")
        if action.target_id is None:
            return _deny("RULE-12", "no department could be identified: the supervisor decides")
        sure = not ctx.llm_failed and action.confidence is not None and action.confidence >= ctx.min_confidence
        return PolicyDecision(allowed=True, rule_id="ALLOW" if sure else "RULE-12-UNSURE", route_to_human=not sure,
                              reason="first assignment to a department" if sure else "the AI is unsure: the department checks it by accepting or transferring")

    if ai and action.kind != ActionKind.NOTIFY:  # RULE-12
        if ctx.llm_failed:
            return _deny("RULE-12", "LLM unavailable or invalid output: falling back to human review")
        if action.confidence is None or action.confidence < ctx.min_confidence:
            return _deny("RULE-12", f"confidence below {ctx.min_confidence}: human review")

    if ai and action.kind == ActionKind.PROVISIONAL_CLOSE and ctx.closure_red_flags:
        return _deny("RULE-CLOSE-EVIDENCE", "closure evidence failed: " + ", ".join(ctx.closure_red_flags))

    if ai and action.kind == ActionKind.PROVISIONAL_CLOSE and ctx.closure_risk_tier not in ("Low", "Medium"):
        return _deny("RULE-CLOSE-RISK", f"closure risk {ctx.closure_risk_tier or 'unknown'}: human verification")

    return PolicyDecision(allowed=True, rule_id="ALLOW", reason="no rule blocks this action", route_to_human=False)


_LLM_ACTION_MAP = {
    "close": ActionKind.AUTO_CLOSE,
    "route": ActionKind.ROUTE,
    "escalate": ActionKind.NOTIFY,
    "request_info": ActionKind.NOTIFY,
    "none": ActionKind.NOTIFY,
}


def to_proposed_action(llm_out: AgentActionLLM, grievance_id: str) -> ProposedAction:
    """An LLM proposal is always an AI_SYSTEM action, whatever its text claims."""
    return ProposedAction(
        kind=_LLM_ACTION_MAP[llm_out.action],
        actor="AI_SYSTEM",
        grievance_id=grievance_id,
        confidence=llm_out.confidence,
        target_id=llm_out.target_id,
    )

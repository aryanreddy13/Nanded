"""Closure Verification Agent (plan Tasks 3.4/3.6): checks -> FCAW closure_risk -> policy engine.
Allowed (Low/Medium, no red flags, not sensitive, category allows it, confident) -> PROVISIONALLY_CLOSED.
Otherwise a closure review item for a senior officer, and the citizen is asked to verify. A deterministic ~10%
sample also goes to a human. Every decision is an AI_SYSTEM ledger entry."""
import json

from app.agents.logging import log_ai
from app.core.closure_flow import audit_selected, notify_citizen, provisionally_close
from app.core.fcaw.scorer import score
from app.core.models.closure import check_closure, citizen_signal, closure_signals
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
from app.db.models import Evidence, Grievance, ReviewItem
from app.notify.channels import OutgoingMessage


def _median_days(deps, cat) -> float:
    dm = deps.delay_model
    if dm is not None:
        m = dm.category_median.get(cat.category_id) or dm.department_median.get(cat.responsible_department_id)
        if m:
            return float(m)
    return float(cat.sla_days)


INTERNAL_SIGNALS = ("officer_reliability",)  # Task 3.5: internal scrutiny input, never shown (RULE-8)


def public_fcaw(fcaw) -> dict:
    """The closure_risk result as shown to officers, reviewers, the ledger and traces: internal signals withheld
    (the score and tier still include them)."""
    d = fcaw.model_dump()
    for key in ("signals", "weights", "contributions"):
        d[key] = {k: v for k, v in d[key].items() if k not in INTERNAL_SIGNALS}
    d["explanation"] = "closure risk (recommendation); internal scrutiny signals withheld"
    d["withheld_signals"] = len(INTERNAL_SIGNALS)
    return d


def _medians(deps) -> dict[str, float]:
    dm = deps.delay_model
    return dict(dm.category_median) if dm is not None else {}


def verify_closure(deps, g: Grievance, action_text: str, evidence: list[Evidence], reused: list[dict]) -> dict:
    from app.core.models.reliability import reliability_for_closure

    cat = deps.domain.categories[g.category_id]
    reliability = reliability_for_closure(deps.session, deps.domain, g.officer_id, _medians(deps))
    now = deps.now()
    checks = check_closure(g, action_text, evidence, llm=deps.llm, domain=deps.domain, now=now,
                           median_days=_median_days(deps, cat), reused=reused)
    fcaw = score("closure_risk", closure_signals(checks, reliability, citizen_signal(deps.session, g, deps.domain.closure),
                                                 deps.domain.closure), deps.profiles, deps.tiers)
    g.closure_risk = fcaw.score
    deps.session.add(g)
    decision = evaluate(
        ProposedAction(kind=ActionKind.PROVISIONAL_CLOSE, actor="AI_SYSTEM", grievance_id=g.id,
                       confidence=checks.llm_confidence if checks.llm_confidence is not None else 0.0),
        PolicyContext(category=cat, status=g.status, closure_risk_tier=fcaw.tier, llm_failed=checks.llm_failed,
                      closure_red_flags=checks.red_flags, min_confidence=deps.domain.min_confidence))
    summary = (f"closure risk {fcaw.score:.2f} ({fcaw.tier}, recommendation); flags {checks.red_flags or 'none'}; "
               f"{decision.rule_id}: {decision.reason}")
    shown = public_fcaw(fcaw)
    payload = {"checks": checks.model_dump(), "fcaw": shown, "rule_id": decision.rule_id,
               "label": "recommendation"}
    audited = False
    if decision.allowed:
        provisionally_close(deps.session, g, deps.domain, "AI_SYSTEM", None,
                            f"closure verified: risk {fcaw.tier}; dispute window {deps.domain.dispute_window_hours} h")
        outcome = "provisionally_closed"
        if audit_selected(g.id, deps.domain.audit_sample_rate):
            audited = True
            deps.session.add(ReviewItem(kind="closure", grievance_id=g.id, created_at=now,
                                        reason=f"random audit ({deps.domain.audit_sample_rate:.0%} sample) of a "
                                               f"provisional close; risk {fcaw.score:.2f} ({fcaw.tier})",
                                        payload_json=json.dumps({**payload, "audit": True}, default=str)))
    else:
        outcome = "human_verification"
        deps.session.add(ReviewItem(kind="closure", grievance_id=g.id, created_at=now,
                                    reason=f"{decision.rule_id}: {decision.reason}; closure risk {fcaw.score:.2f} "
                                           f"({fcaw.tier}, recommendation)",
                                    payload_json=json.dumps(payload, default=str)))
        notify_citizen(deps.session, g, "closure_verify",
                       f"The officer reports grievance {g.id} as resolved. Please confirm it is fixed, or dispute it.")
        from app.jobs.watchdog import escalation_target

        deps.notifier.send(OutgoingMessage(channel="email", recipient_ref=escalation_target(deps.domain, g)[2],
                                           template="closure_review",
                                           body=f"Closure of {g.id} needs senior verification: {decision.rule_id}.",
                                           grievance_id=g.id, tier=g.priority.title()))
    log_ai(deps, tool="closure_verifier", record_id=g.id,
           decision="PROVISIONAL_CLOSE" if decision.allowed else "CLOSURE_HUMAN_REVIEW",
           confidence=checks.llm_confidence or 0.0, summary=summary + ("; audit sampled" if audited else ""),
           policy_rule=decision.rule_id, model=getattr(deps.llm, "model", "unknown"), fcaw=shown)
    return {"outcome": outcome, "audit": audited, "red_flags": checks.red_flags,
            "closure_risk": {"score": fcaw.score, "tier": fcaw.tier, "contributions": shown["contributions"],
                             "withheld_signals": shown["withheld_signals"], "label": "recommendation"},
            "rule_id": decision.rule_id}

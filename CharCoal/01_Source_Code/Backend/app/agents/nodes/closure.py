"""Closure Verification Agent (plan Tasks 3.4/3.6): checks -> FCAW closure_risk -> policy engine.
With `closure.approval: citizen` the officer's report goes to the citizen, who approves or refuses it; the checks are
recorded as recommendations. The rest holds for `supervisor`, and where no citizen can answer:
Allowed (Low/Medium, no red flags, not sensitive, category allows it, confident) -> PROVISIONALLY_CLOSED.
Otherwise a closure review item for the supervisor, and the citizen is asked to verify. A deterministic ~10%
sample also goes to a human. Every decision is an AI_SYSTEM ledger entry."""
import json

from app.agents.logging import log_ai
from app.api.human import log_human
from app.core import citizen_photos, closure_flow, tasks
from app.core.closure_flow import audit_selected, citizen_ref, notify_citizen, provisionally_close
from app.core.models.closure import check_closure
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


def verify_closure(deps, g: Grievance, action_text: str, evidence: list[Evidence], reused: list[dict],
                   photo=None, photo_model: str = "") -> dict:
    from app.core.fcaw.signals import SignalCache, public_fcaw

    cat = deps.domain.rule(g.category_id, g.taluka)
    now = deps.now()
    checks = check_closure(g, action_text, evidence, llm=deps.llm, domain=deps.domain, now=now,
                           median_days=_median_days(deps, cat), reused=reused, photo=photo,
                           evidence_mode=cat.evidence_mode, before=len(citizen_photos.of_case(deps.session, g.id)))
    if photo:
        log_ai(deps, tool="photo_check", record_id=g.id, model=photo_model, confidence=photo.confidence or 0.0,
               decision="PHOTO_SHOWS_PROBLEM" if photo.still_shows else "PHOTO_CHECK_FAILED" if photo.failed else "NO_FINDING",
               summary=f"{photo.checked} photos read, {photo.failed} failed; "
                       f"{f'still shows: {photo.still_shows}' if photo.still_shows else 'reported problem not recognised'}",
               policy_rule="RULE-7")
    g.closure_checks_json = checks.model_dump_json()
    deps.session.add(g)
    cache = SignalCache(deps.session, deps.domain, deps.profiles, deps.tiers, delay_model=deps.delay_model, now=now)
    fcaw = cache.score_case("closure_risk", g.id)  # evidence, citizen, reliability, speed: the shared signal cache
    g.closure_risk = fcaw.score
    deps.session.add(g)
    ask = closure_flow.citizen_first(deps.domain) and citizen_ref(g) is not None and not cat.require_review
    decision = evaluate(  # the officer's own claim, for the citizen to judge; or the system's, on the strength of its checks
        ProposedAction(kind=ActionKind.PROVISIONAL_CLOSE, actor="HUMAN" if ask else "AI_SYSTEM", grievance_id=g.id,
                       confidence=checks.llm_confidence if checks.llm_confidence is not None else 0.0),
        PolicyContext(category=cat, status=g.status, closure_risk_tier=fcaw.tier, llm_failed=checks.llm_failed,
                      closure_red_flags=checks.red_flags, min_confidence=deps.domain.min_confidence))
    if decision.allowed:
        tasks.hold(deps.session, g.id)
    if decision.allowed and tasks.pending(deps.session, g.id):  # planned while this report was being checked
        decision = decision.model_copy(update={"allowed": False, "rule_id": "RULE-TASKS-OPEN", "reason": "departments still have work to do", "route_to_human": True})
    summary = (f"closure risk {fcaw.score:.2f} ({fcaw.tier}, recommendation); flags {checks.red_flags or 'none'}; "
               f"{decision.rule_id}: {decision.reason}")
    shown = public_fcaw(fcaw)
    payload = {"checks": checks.model_dump(), "fcaw": shown, "rule_id": decision.rule_id,
               "label": "recommendation"}
    audited = False
    if decision.allowed:
        if ask:
            provisionally_close(deps.session, g, deps.domain, "HUMAN", g.officer_id, "the officer reported the work as done; the citizen is asked to approve it", now)
            log_human(deps.session, g.officer_id, "closure_report", g.id, "SENT_TO_CITIZEN", None)
        else:
            provisionally_close(deps.session, g, deps.domain, "AI_SYSTEM", None,
                                f"closure verified: risk {fcaw.tier}; dispute window {deps.domain.dispute_window_hours} h", now)
        outcome = "provisionally_closed"
        if not ask and audit_selected(g.id, deps.domain.audit_sample_rate):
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
        notify_citizen(deps.session, g, "closure_verify")
        from app.jobs.watchdog import escalation_target

        deps.notifier.send(OutgoingMessage(channel="email", recipient_ref=escalation_target(deps.domain, g)[2],
                                           template="closure_review",
                                           body=f"Closure of {g.id} needs the supervisor's verification: {decision.rule_id}.",
                                           grievance_id=g.id, tier=g.priority.title()))
    log_ai(deps, tool="closure_verifier", record_id=g.id,
           decision="CLOSURE_CHECKED" if decision.allowed and ask else "PROVISIONAL_CLOSE" if decision.allowed else "CLOSURE_HUMAN_REVIEW",
           confidence=checks.llm_confidence or 0.0, summary=summary + ("; audit sampled" if audited else ""),
           policy_rule=decision.rule_id, model=getattr(deps.llm, "model", "unknown"), fcaw=shown)
    return {"outcome": outcome, "audit": audited, "red_flags": checks.red_flags,
            "closure_risk": {"score": fcaw.score, "tier": fcaw.tier, "contributions": shown["contributions"],
                             "withheld_signals": shown["withheld_signals"], "label": "recommendation"},
            "photo_check": photo.model_dump() if photo else None, "rule_id": decision.rule_id}

"""LangGraph pipeline: policy_guard -> case_memory -> router -> duplicates -> auditor -> dispatch.

Deterministic code decides; the LLM is consulted only by the auditor (and never for shielded cases). The best-scoring
department gets the complaint (app/core/ranking.py) and checks it by accepting or transferring it, also when the AI is
unsure. When no department can be identified the supervisor chooses one. Nothing is closed or rejected here (RULE-12).
"""
import json

from langgraph.graph import END, StateGraph
from sqlmodel import func, select

from app.core.dates import ist
from app.core import handover, learning, ranking
from app.agents.deps import Deps
from app.agents.logging import log_ai
from app.agents.places import is_outside
from app.agents.state import GrievanceState
from app.core.auditor import audit
from app.core.priority import highest
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
from app.core.routing import RouteInput, route
from app.core.fcaw.scorer import score
from app.core.models.delay import blend_p_miss, delay_risk_signals
from app.core.models.duplicates import assess, distinct_citizens, fingerprint, match_text
from app.db.models import Alert, Draft, Grievance, GrievanceStatus, OutboxMessage, ReviewItem, StatusEvent
from app.llm.schemas import DuplicateJudgeLLM
from app.notify.channels import OutgoingMessage
from app.notify.graph import trigger_notify
from app.notify.updates import announce
from app.security.authz import record_security_event
from app.security.detector import PROMPT_GUARD_CLAUSE, detect_suspicious, wrap_untrusted

JUDGE_SYSTEM = ("You compare two citizen grievances (English renderings, personal data already redacted). "
                "Answer whether they describe the SAME physical issue at the same place, not merely the same "
                "kind of issue. Reply in the JSON schema." + PROMPT_GUARD_CLAUSE)

OPEN_STATES = (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)


def _set_status(deps: Deps, g: Grievance, to: GrievanceStatus, note: str) -> None:
    if g.status != to:
        deps.session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=to, actor="AI_SYSTEM", note=note))
        g.status = to
    deps.session.add(g)


def _review(deps: Deps, g: Grievance, kind: str, reason: str, payload: dict | None = None,
            related_id: str | None = None) -> None:
    deps.session.add(ReviewItem(kind=kind, grievance_id=g.id, related_id=related_id, reason=reason,
                                payload_json=json.dumps(payload or {}, default=str)))


def _open_load(deps: Deps) -> dict[str, int]:
    rows = deps.session.exec(
        select(Grievance.officer_id, func.count()).where(Grievance.officer_id.is_not(None), Grievance.status.in_(OPEN_STATES))
        .group_by(Grievance.officer_id)
    ).all()
    return {officer: n for officer, n in rows}


def _store_signals(g: Grievance, **values) -> None:
    """Persist pipeline-time FCAW inputs the shared signal cache cannot recompute later (Task 3.1)."""
    import json

    stored = json.loads(g.signals_json or "{}")
    stored.update(values)
    g.signals_json = json.dumps(stored)


def _estimate_delay(deps: Deps, g: Grievance, cat, officer_id: str | None, precedents: list[dict]) -> str:
    """KM breach probability blended with the FCAW delay_risk score; stored on the grievance (a recommendation).
    Returns a short ledger note, empty when no delay model is loaded."""
    if deps.delay_model is None:
        return ""
    now = deps.now()
    days_open = max(0.0, (now - _aware(g.submitted_at)).total_seconds() / 86400)
    est = deps.delay_model.predict(cat.category_id, days_open, cat.sla_days, g.submitted_at)
    officer = deps.domain.officers.get(officer_id) if officer_id else None
    load = (_open_load(deps).get(officer_id, 0), officer.max_load) if officer else None
    scored = [p for p in precedents if p.get("resolution_days") is not None]
    breached = (sum(1 for p in scored if p["resolution_days"] > p["sla_days"]), len(scored)) if scored else None
    sig = delay_risk_signals(deps.delay_model, cat, load, days_open, breached)
    missing = [n for n, absent in (("current_workload", load is None), ("similar_cases", breached is None)) if absent]
    risk = score("delay_risk", sig, deps.profiles, deps.tiers, missing=missing)
    _store_signals(g, precedents_breached=list(breached) if breached else None)
    g.p_miss = round(blend_p_miss(est.p_miss, risk.score, deps.domain.watchdog.delay_blend_weight), 4)
    g.eta_low, g.eta_high = est.eta_low, est.eta_high
    return f"; delay p_miss {g.p_miss:.2f} (KM {est.p_miss:.2f}, risk {risk.score:.2f}), ETA {est.eta_low}..{est.eta_high}"


def _aware(t):
    from datetime import timezone

    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def find_duplicates(deps: Deps, g: Grievance) -> list:
    """Suggested duplicates of a case. Stores nothing but what the security check notices."""
    if g.same_issue_fp is None:
        fingerprint(g, deps.domain)
        deps.session.add(g)
        deps.session.flush()

    def judge(a: Grievance, b: Grievance) -> DuplicateJudgeLLM:
        text_a = match_text(a)
        text_b = match_text(b)
        for src_g, src_t in ((a, text_a), (b, text_b)):
            det = detect_suspicious(src_t, source="retrieved_case")
            for m in det.matches:
                record_security_event(
                    deps.session,
                    event_kind="SUSPICIOUS_CONTENT_DETECTED",
                    category=m.category,
                    source="retrieved_case",
                    reason=f"{m.reason} (matched: {m.matched})",
                    blocked=False,
                    grievance_id=g.id,
                    attempted_action="duplicate_judge",
                    processing_continued=True,
                )
        pair = f"{wrap_untrusted('GRIEVANCE_A', text_a)}\n{wrap_untrusted('GRIEVANCE_B', text_b)}"
        return deps.llm.structured(JUDGE_SYSTEM, pair, DuplicateJudgeLLM)

    return assess(deps.session, g, deps.domain, deps.dup_embedder(), deps.profiles, deps.tiers,
                  judge=None if g.sensitive else judge)


def record_duplicates(deps: Deps, g: Grievance, found: list) -> str:
    """Suggest duplicates to a human (RULE-4: never links). Sensitive pairs: pattern alert to the protected department,
    no LLM judge, no text (RULE-1, RULE-6). Returns the decision."""
    sugg = [o for o in found if o.outcome == "suggest"]
    alerts = [o for o in found if o.outcome == "pattern_alert"]
    for o in sugg:
        _review(deps, g, "dup", f"possible duplicate of {o.candidate_id} (FCAW {o.fcaw.score:.2f}, recommendation)",
                {"candidate_id": o.candidate_id, "fcaw": o.fcaw.model_dump(),
                 "judge": o.judge.model_dump() if o.judge else None, "label": "recommendation"},
                related_id=o.candidate_id)
    if alerts:
        ids = ", ".join(o.candidate_id for o in alerts)
        deps.session.add(Alert(kind="pattern", grievance_id=g.id, tier="Critical",
                               message=f"pattern alert for {g.department_id}: {g.id} relates to protected case(s) "
                                       f"{ids}; review together (no text shared)"))
    if sugg:
        decision = "SUGGEST_DUPLICATE"
        summary = "suggested for human review: " + ", ".join(f"{o.candidate_id} ({o.fcaw.score:.2f})" for o in sugg)
    elif alerts:
        decision, summary = "PATTERN_ALERT", f"{len(alerts)} related protected case(s); alert to {g.department_id}"
    else:
        decision, summary = "NEW_INCIDENT", "no duplicate candidate above threshold"
    top = max((o.fcaw for o in found), key=lambda f: f.score, default=None)
    log_ai(deps, tool="duplicates", record_id=g.id, decision=decision,
           confidence=top.score if top else 0.0, summary=summary,
           policy_rule="RULE-1" if alerts and not sugg else ("RULE-4" if sugg else None),
           fcaw=top.model_dump() if top else None)
    return decision


def _load(deps: Deps) -> dict[str, float]:
    """Open cases of each department as a share of what it can do."""
    from app.jobs.watchdog import open_load

    return {d: n / o.max_load for d, n in open_load(deps.session).items() if (o := deps.domain.officers.get(d))}


def _floor(deps: Deps) -> float:
    return deps.domain.similarity_floor(getattr(deps.case_memory, "embedder_name", None))


def guesses_of(deps: Deps, g: Grievance) -> list[ranking.Guess]:
    """What the assistant thought while the citizen described the problem, kept with the draft."""
    row = deps.session.exec(select(Draft).where(Draft.grievance_id == g.id)).first()
    if row is None:
        return []
    d = json.loads(row.payload_json)
    first, sure = d.get("category_suggestion") or d.get("category_guess"), d.get("category_suggestion") is not None
    rejected = set(d.get("rejected_categories") or ())
    # An unsure guess is kept without its confidence: it was below the minimum
    top = [ranking.Guess(category_id=first["category_id"], confidence=first.get("confidence", 1.0) if sure else deps.domain.min_confidence)] if first else []
    base = top[0].confidence if top else deps.domain.min_confidence
    return [x for x in [*top, *(ranking.Guess(category_id=c, confidence=base, first=False) for c in d.get("other_guesses") or ())] if x.category_id not in rejected]


def assign(deps: Deps, g: Grievance, top: ranking.Ranked, rows: list[dict], *, unsure: str | None, confidence: float, rule: str) -> None:
    """The first assignment. The department checks it: it accepts the case or transfers it."""
    g.ranking_json, g.ai_unsure = json.dumps(rows), unsure is not None
    handover.give(deps.session, deps.domain, g, top.department_id, deps.now(), actor="AI_SYSTEM", user=None, note=f"sent to {top.department_name}")
    if deps.notifier is not None:
        deps.notifier.notify_assignment(g)
        if handover.confidential(g):
            tell_supervisor(deps, g, f"Confidential case {g.id} was sent to {top.department_name}")
    log_ai(deps, tool="dispatch", record_id=g.id, decision="ASSIGN_UNSURE" if unsure else "ASSIGN", confidence=confidence,
           summary=f"assigned to {top.department_id}, due {ist(g.due_at):%Y-%m-%d}" + (f"; the AI is unsure ({unsure}), the department checks it" if unsure else "")
           + (f"; recommendation: {ranking.in_words(rows)}" if rows else ""), policy_rule=rule)
    if deps.notifier is not None:
        announce(deps.session, deps.domain, g, "assigned", now=deps.now())


def tell_supervisor(deps: Deps, g: Grievance, text: str) -> None:
    deps.session.add(Alert(kind="confidential", grievance_id=g.id, tier="Critical", message=text, created_at=deps.now()))
    deps.notifier.send(OutgoingMessage(channel="email", recipient_ref=f"officer:{deps.domain.accounts.supervisor_id}", template="confidential_case",
                                       body=text + ". Open the case to read it.", grievance_id=g.id, tier=(g.priority or "LOW").title()))


def unidentified(deps: Deps, g: Grievance, reason: str, rows: list[dict], rule: str, cause: str = "no_category") -> None:
    """No department could be found, or a person has to choose it: the supervisor does, with the weak guesses to help."""
    _set_status(deps, g, GrievanceStatus.HUMAN_REVIEW, "the supervisor chooses the department")
    g.ranking_json = json.dumps(rows)
    _review(deps, g, "unidentified", reason, {"ranking": rows, "cause": cause, "label": "recommendation"})
    if deps.notifier is not None:
        deps.notifier.send(OutgoingMessage(channel="email", recipient_ref=f"officer:{deps.domain.accounts.supervisor_id}", template="unidentified",
                                           body=f"Complaint {g.id} needs you: {reason}. Open it under Uncategorised complaints.", grievance_id=g.id, tier=(g.priority or "LOW").title()))
    log_ai(deps, tool="dispatch", record_id=g.id, decision="UNIDENTIFIED", confidence=0.0,
           summary=f"to the supervisor: {reason}" + (f"; recommendation: {ranking.in_words(rows)}" if rows else ""), policy_rule=rule)


def place_without_category(deps: Deps, g: Grievance, again: list[ranking.Guess], failed: bool) -> bool:
    """A complaint nobody could put into a category: its words and earlier cases may still show the department. The kind of
    problem the department scored best for is given to it then. False: the supervisor has to choose."""
    guesses = guesses_of(deps, g) or again
    hits = deps.case_memory.similar(g.english_text or g.description_redacted, k=5) if deps.case_memory else []
    ranked = ranking.rank(deps.domain, g, guesses, [*hits, *learning.precedents(deps.session, deps.case_memory, g)], _floor(deps), _load(deps))
    top, rows = ranking.winner(deps.domain, ranked), ranking.shown(ranked)
    if top is None:
        why = "the AI is not available and neither the words nor earlier cases show a department" if failed else "no department fits well enough"
        unidentified(deps, g, why, rows, "RULE-12", "ai_unavailable" if failed else "no_category")
        return False
    if deps.domain.assignment.unsure_goes_to == "supervisor":
        why = "the AI is not available; the words point to " if failed else "the kind of problem is not clear; the best guess is "
        unidentified(deps, g, why + top.department_name, rows, "RULE-12", "ai_unavailable" if failed else "low_confidence" if guesses else "no_category")
        return False
    secret = any((c := deps.domain.rule(x.category_id, g.taluka)) and (c.sensitive or c.identity_hiding) for x in guesses)
    handover.new_kind(deps.session, deps.domain, g, top.category_id)
    if secret:  # it may be one of the protected subjects: it stays confidential until people know better
        g.sensitive = g.identity_hiding = True
    assign(deps, g, top, rows, unsure="the kind of problem was not clear", confidence=top.score, rule="RULE-12-UNSURE")
    return True


def build_graph(deps: Deps, leave_out: frozenset[str] = frozenset()):
    def g_of(state) -> Grievance:
        return deps.session.get(Grievance, state["grievance_id"])

    def policy_guard(state: GrievanceState) -> GrievanceState:
        g = g_of(state)
        cat = deps.domain.rule(g.category_id, g.taluka)
        if cat is None:  # an earlier step looks for a department without it (place_without_category)
            unidentified(deps, g, "the kind of problem is not known", [], "RULE-12")
            return {"stop": True, "decision": "UNIDENTIFIED"}
        det = detect_suspicious(f"{g.description_redacted or ''}\n{g.english_text or ''}", source="complaint")
        for m in det.matches:
            record_security_event(
                deps.session,
                event_kind="SUSPICIOUS_CONTENT_DETECTED",
                category=m.category,
                source="complaint",
                reason=f"{m.reason} (matched: {m.matched})",
                blocked=False,
                grievance_id=g.id,
                attempted_action="complaint_submission",
                processing_continued=True,
            )
        if det.flagged:
            log_ai(deps, tool="security_detector", record_id=g.id, decision="SUSPICIOUS_CONTENT_DETECTED",
                   confidence=1.0,
                   summary=f"{len(det.matches)} suspicious pattern(s) flagged for review; genuine grievance processing continued",
                   policy_rule="EXT02-WARN")
        g.department_id = cat.responsible_department_id  # Category Master is the routing source
        if cat.sensitive:
            log_ai(deps, tool="policy_guard", record_id=g.id, decision="SHIELD_ON", confidence=1.0,
                   summary=f"sensitive category {cat.category_id}: shield on, no AI reads it, locked to {cat.responsible_department_id}",
                   policy_rule="RULE-1")
            return {"shielded": True, "stop": False}
        log_ai(deps, tool="policy_guard", record_id=g.id, decision="POLICY_OK", confidence=1.0,
               summary=f"category {cat.category_id} allows the AI routing path", policy_rule=None)
        return {"shielded": False, "stop": False}

    def case_memory(state: GrievanceState) -> GrievanceState:
        g = g_of(state)
        hits = [] if state.get("shielded") else deps.case_memory.similar(g.english_text or g.description_redacted, k=5)
        log_ai(deps, tool="case_memory", record_id=g.id, decision="PRECEDENTS_FOUND",
               confidence=hits[0].similarity if hits else 0.0,
               summary=("shielded: precedent search skipped" if state.get("shielded")
                        else f"{len(hits)} precedents: " + ", ".join(h.grievance_id for h in hits)),
               policy_rule="RULE-1" if state.get("shielded") else None)
        return {"precedents": [h.model_dump() for h in hits]}

    def router(state: GrievanceState) -> GrievanceState:
        g = g_of(state)
        cat = deps.domain.rule(g.category_id, g.taluka)
        r = route(RouteInput(category=cat, taluka=g.taluka, description=g.description_redacted, urgency=g.urgency,
                             distinct_citizens=distinct_citizens(deps.session, g, deps.domain),
                             now=g.submitted_at),
                  deps.domain, deps.profiles, deps.tiers)
        g.priority_score, g.due_at = r.priority_fcaw.score, r.due_at
        delay_note = _estimate_delay(deps, g, cat, r.officer_id, state.get("precedents", []))
        deps.session.add(g)
        deps.session.flush()  # holds the database from here to the next commit
        deps.session.refresh(g, ["priority"])  # the adaptive priority may have been worked out meanwhile: never lower it
        g.priority = highest(r.priority.value, g.priority)
        log_ai(deps, tool="router", record_id=g.id, decision="ROUTE_PROPOSED", confidence=g.intake_confidence or 0.0,
               summary=r.reason + f"; priority {r.priority.value} ({r.priority_fcaw.explanation})" + delay_note,
               policy_rule=None, fcaw=r.priority_fcaw.model_dump())
        return {"route": r.model_dump(mode="json")}

    def duplicates(state: GrievanceState) -> GrievanceState:
        g = g_of(state)
        found = find_duplicates(deps, g)
        record_duplicates(deps, g, found)
        return {"duplicates": [o.model_dump(mode="json") for o in found]}

    def auditor(state: GrievanceState) -> GrievanceState:
        g = g_of(state)
        if state.get("shielded"):
            log_ai(deps, tool="auditor", record_id=g.id, decision="AUDIT_SKIPPED", confidence=1.0,
                   summary="shielded case: no LLM audit; people of the protected department decide", policy_rule="RULE-1")
            return {"audit": None}
        from app.core.models.case_memory import Precedent
        from app.core.routing import RouteResult

        cat = deps.domain.rule(g.category_id, g.taluka)
        result = audit(text=g.description_redacted, category=cat, taluka=g.taluka, route=RouteResult(**state["route"]),
                       classifier_conf=g.intake_confidence or 0.0,
                       precedents=[Precedent(**p) for p in state.get("precedents", [])], llm=deps.llm,
                       calibrator=deps.calibrator, domain=deps.domain, profiles=deps.profiles, tiers=deps.tiers,
                       similarity_floor=deps.domain.similarity_floor(getattr(deps.case_memory, "embedder_name", None)))
        _store_signals(g, routing_confidence={k: v for k, v in result.routing_fcaw.signals.items()
                                              if k not in result.routing_fcaw.dropped_signals})
        deps.session.add(g)
        decision = "AUDIT_FAILED" if result.llm_failed else ("AUDIT_AGREE" if result.agree else "AUDIT_DISAGREE")
        log_ai(deps, tool="auditor", record_id=g.id, decision=decision, confidence=result.confidence,
               summary=result.reason + (f"; {result.reasoning_summary}" if result.reasoning_summary else ""),
               policy_rule="RULE-12" if result.llm_failed else None, model=getattr(deps.llm, "model", "unknown"),
               fcaw=result.routing_fcaw.model_dump())
        return {"audit": result.model_dump(mode="json")}

    def dispatch(state: GrievanceState) -> GrievanceState:
        g = g_of(state)
        cat = deps.domain.rule(g.category_id, g.taluka)
        shielded, a = bool(state.get("shielded")), state.get("audit") or {}
        from app.core.models.case_memory import Precedent

        precedents = [] if shielded else [Precedent(**p) for p in state.get("precedents", [])]
        learnt = [] if shielded else learning.precedents(deps.session, deps.case_memory, g)
        ranked = ranking.rank(deps.domain, g, guesses_of(deps, g), [*precedents, *learnt], _floor(deps), _load(deps))
        rows = [] if shielded else ranking.shown(ranked)
        if is_outside(deps.domain, g.taluka):  # no department's area
            return _to_supervisor(g, f"{g.taluka} is outside {deps.domain.area_name.get('en', 'this portal')}", rows, "OUT_OF_JURISDICTION", "outside")
        if cat.require_review:
            return _to_supervisor(g, f"policy V{deps.domain.policy_version} wants a person to review {cat.category_id} in {g.taluka}", rows, "RULE-LOCAL-REVIEW", "policy")
        top = ranking.winner(deps.domain, ranked)
        doubt = None if shielded else a.get("reason") if a.get("needs_review") else \
            f"{max(ranked, key=lambda x: x.score).department_name} scored higher" if any(x.score > top.score for x in ranked) else None
        contradicted = {"category", "department"} & set(a.get("disagreements") or ()) or (doubt and not a.get("needs_review"))
        # The AI's own two readings count. The mixed figure of the auditor also falls when the earlier cases found are about
        # something else, which says nothing against a kind of problem the citizen confirmed: that only gets the mark.
        readings = [g.intake_confidence, ((a.get("routing_fcaw") or {}).get("signals") or {}).get("auditor_agreement")]
        unclear = not shielded and not a.get("llm_failed") and (contradicted or min((x for x in readings if x is not None), default=1.0) < deps.domain.min_confidence)
        if unclear and deps.domain.assignment.unsure_goes_to == "supervisor":  # a known kind of problem does not wait for a second check that failed
            return _to_supervisor(g, doubt or f"the AI is not sure ({min(x for x in readings if x is not None):.0%})", rows, "RULE-12", "conflict" if contradicted else "low_confidence")
        verdict = evaluate(
            ProposedAction(kind=ActionKind.ROUTE, actor="AI_SYSTEM", grievance_id=g.id, confidence=1.0 if shielded else a.get("confidence"), target_id=top.department_id),
            PolicyContext(category=cat, status=g.status, llm_failed=bool(a.get("llm_failed")), min_confidence=deps.domain.min_confidence, has_owner=g.officer_id is not None))
        if not verdict.allowed:
            log_ai(deps, tool="dispatch", record_id=g.id, decision="NOT_ASSIGNED", confidence=0.0, summary=verdict.reason, policy_rule=verdict.rule_id)
            return {"decision": "NOT_ASSIGNED"}
        assign(deps, g, top, rows, unsure=doubt or (verdict.reason if verdict.route_to_human else None), confidence=1.0 if shielded else a.get("confidence") or 0.0,
               rule="RULE-1" if shielded else "RULE-12-UNSURE" if doubt else verdict.rule_id)
        return {"decision": "ASSIGN"}

    def _to_supervisor(g: Grievance, reason: str, rows: list[dict], rule: str, cause: str) -> GrievanceState:
        unidentified(deps, g, reason, rows, rule, cause)
        return {"decision": "UNIDENTIFIED"}

    def notify(state: GrievanceState) -> GrievanceState:
        """Prepare queued outbox count for the LangGraph notification subgraph (dispatched non-blockingly post-commit)."""
        gid = state["grievance_id"]
        queued = deps.session.exec(
            select(func.count()).select_from(OutboxMessage).where(
                OutboxMessage.grievance_id == gid, OutboxMessage.delivered == False  # noqa: E712
            )
        ).one()
        return {"notifications": {"queued": int(queued or 0), "mode": "async_langgraph"}}

    graph = StateGraph(GrievanceState)
    for name, fn in [("policy_guard", policy_guard), ("case_memory", case_memory), ("router", router),
                     ("duplicates", duplicates), ("auditor", auditor), ("dispatch", dispatch), ("notify", notify)]:
        if name not in leave_out:
            graph.add_node(name, fn)
    graph.set_entry_point("policy_guard")
    graph.add_conditional_edges("policy_guard", lambda s: "notify" if s.get("stop") else "next",
                                {"notify": "notify", "next": "case_memory"})
    graph.add_edge("case_memory", "router")
    if "duplicates" in leave_out:  # its result decides nothing about the assignment
        graph.add_edge("router", "auditor")
    else:
        graph.add_edge("router", "duplicates")
        graph.add_edge("duplicates", "auditor")
    graph.add_edge("auditor", "dispatch")
    graph.add_edge("dispatch", "notify")
    graph.add_edge("notify", END)
    return graph.compile()


def run_pipeline(deps: Deps, grievance_id: str, leave_out: frozenset[str] = frozenset()) -> GrievanceState:
    """`leave_out`: {"duplicates"} when that check runs beside this one (app/core/processing.py)."""
    result = build_graph(deps, leave_out).invoke({"grievance_id": grievance_id})
    deps.session.commit()
    trigger_notify(deps.notify_dispatcher, grievance_id)
    return result

"""Citizen 'Why' card (transparency) and Officer Copilot (draft reply, never auto-sent)."""
from app.agents.i18n import status_name, t
from app.domain.models import DomainConfig
from app.llm.base import LLMError
from app.llm.schemas import ReplyDraftLLM
from app.privacy.redact import redact


def why_card(g, domain: DomainConfig, case_memory=None, lang: str = "en") -> dict:
    dep = domain.departments.get(g.department_id) if g.department_id else None
    cat = domain.categories.get(g.category_id) if g.category_id else None
    dep_name = dep.department_name if dep else (g.department_id or "Coordination")

    if g.sensitive:
        routed_because = t("why_sensitive", lang, department=dep_name)
    elif cat:
        routed_because = t("why_matched", lang, category=f"{cat.category} / {cat.subcategory}", department=dep_name,
                           days=cat.sla_days, taluka=g.taluka)
    else:
        routed_because = t("why_uncategorised", lang, department=dep_name)

    top_precedents: list[dict] = []
    if case_memory is not None and not g.sensitive and g.category_id is not None:
        hits = case_memory.similar(g.english_text or g.description_redacted, k=5)
        for h in hits:
            h_cat = domain.categories.get(h.category_id)
            if h_cat and h_cat.sensitive:
                continue  # RULE-6: never surface sensitive precedents
            top_precedents.append({
                "id": h.grievance_id,
                "category_id": h.category_id,
                "resolution_days": h.resolution_days,
                "outcome": h.outcome,
            })
            if len(top_precedents) >= 3:
                break

    eta_low = g.eta_low.isoformat() if g.eta_low else g.submitted_at.date().isoformat()
    eta_high = g.eta_high.isoformat() if g.eta_high else g.due_at.date().isoformat()
    return {
        "grievance_id": g.id,
        "language": g.language,
        "department": dep_name,
        "routed_because": routed_because,
        "top_precedents": top_precedents,
        "eta_range": [eta_low, eta_high],
        "label": "recommendation",  # RULE-7
    }


def copilot_reply(g, domain: DomainConfig, llm) -> dict:
    dep = domain.departments.get(g.department_id) if g.department_id else None
    dep_name = dep.department_name if dep else (g.department_id or "Department")
    safe_summary = redact(g.summary_en or g.description_redacted).text  # RULE-6: never raw text
    prompt = (
        f"Draft a concise, polite status update for citizen in language '{g.language}' (mr/hi/en). "
        f"Do not include PII or promises of legal liability. Case {g.id}, status {g.status.value}, department {dep_name}."
    )
    fallback = False
    try:
        out = llm.structured(prompt, safe_summary, ReplyDraftLLM)
        draft_text = redact(out.text).text
    except LLMError:
        fallback = True
        draft_text = t("ivr_status", g.language, grievance_id=g.id, status=status_name(g.status.value, g.language))

    return {
        "grievance_id": g.id,
        "language": g.language,
        "draft_text": draft_text,
        "fallback": fallback,
        "sent": False,  # RULE-8: officer must review and send themselves
        "label": "recommendation",  # RULE-7
    }

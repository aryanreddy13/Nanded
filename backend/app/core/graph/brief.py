"""One-page permanent-fix brief for a root cause, citing case IDs (template fallback on LLMError)."""
from app.llm.base import LLMError, LLMProvider
from app.llm.schemas import ReplyDraftLLM


def permanent_fix_brief(rc: dict, llm: LLMProvider) -> str:
    cids = ", ".join(rc["case_ids"][:10])
    depts = ", ".join(rc["departments_involved"]) or "Coordination"
    summary = (
        f"Asset/location: {rc['asset_or_location']}. "
        f"Cases ({len(rc['case_ids'])}): {cids}. "
        f"Distinct affected citizens: {rc['distinct_citizens']}. "
        f"Recurrence count: {rc['recurrence']}. Departments: {depts}."
    )
    prompt = (
        "Write a concise <= 1-page markdown 'Permanent Fix Brief' for municipal/campus leadership. "
        "Cite the exact case IDs provided. Propose structural remediation, owner department, and verification check. "
        "Do not invent facts or decide legal liability."
    )
    try:
        out = llm.structured(prompt, summary, ReplyDraftLLM)
        text = out.text.strip()
        if any(cid in text for cid in rc["case_ids"][:3]):
            return text
    except LLMError:
        pass
    return (
        f"### Permanent Fix Brief: {rc['asset_or_location']}\n"
        f"- **Recommendation** (FCAW root-cause score {rc['fcaw']['score']:.2f}, {rc['fcaw']['tier']})\n"
        f"- **Cited Cases:** {cids}\n"
        f"- **Affected Citizens (distinct):** {rc['distinct_citizens']} · **Recurrence:** {rc['recurrence']}\n"
        f"- **Departments:** {depts}\n"
        f"- **Recommended Action:** Conduct joint site inspection, execute permanent repair, and verify with geo-tagged photo evidence.\n"
    )

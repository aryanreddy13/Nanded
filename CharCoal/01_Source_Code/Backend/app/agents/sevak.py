"""Sevak: citizen informational & triage assistant built with LangGraph and the configured LLMProvider.

Safety & compliance invariants:
- `redact()` runs before any inspection or LLM call (RULE-6).
- Sensitive/uncategorised cases show NOTHING in chat without a verified `case_token` (or refuse if no token exists).
- `case_token` is received in a dedicated masked field and NEVER enters chat text, LLM prompts, ledger, or Langfuse.
- Danger to life shows 108/112; the chat endpoint alerts the services by itself and says what came of it (`ALERT`).
- Categories, departments, and SLA days come strictly from DomainConfig CSVs (RULE-2, RULE-11) and are marked demo data.
- Ledger (`RULE-5`) logs ONLY status lookups, emergency guidance, and LLM fallback using a hashed session ref.
- LLM failures fall back to a fixed Register / Track / SOS menu (`RULE-12`).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Literal, TypedDict

from langgraph.graph import END, StateGraph
from sqlmodel import Session, select

from app.core.dates import ist
from app.agents.i18n import status_name
from app.agents.logging import log_ai
from app.agents.nodes.intake import _cat_label
from app.domain.models import DomainConfig
from app.db.models import Grievance, StatusEvent
from app.llm.base import LLMError, LLMProvider
from app.llm.schemas import SevakReplyLLM
from app.notify import emergency as em
from app.observability.tracing import span
from app.privacy.identity import hmac_identity
from app.privacy.redact import redact

log = logging.getLogger("nyaya.sevak")

MAX_MESSAGE_CHARS = 500
MAX_TOKEN_CHARS = 100
SESSION_RATE_LIMIT = 15
GLOBAL_RATE_LIMIT = 120
RATE_WINDOW_S = 60.0

_GID_RE = re.compile(r"\b(NS-\d{4,8})\b", re.I)

ALERT = {  # added to the emergency answer: what came of the alert
    "sent": {"en": "An alert has been sent to the emergency contacts.", "hi": "आपातकालीन संपर्कों को सूचना भेज दी गई है।", "mr": "आपत्कालीन संपर्कांना सूचना पाठवली आहे."},
    "not_sent": {"en": "The alert could not be sent, so please call.", "hi": "सूचना नहीं भेजी जा सकी, इसलिए कृपया कॉल करें।", "mr": "सूचना पाठवता आली नाही, म्हणून कृपया कॉल करा."},
}
_MSG = {
    "emergency": {
        "en": "Danger to life detected. Call 108 (ambulance) or 112 (police) now.",
        "hi": "जान का खतरा लग रहा है। अभी 108 (एम्बुलेंस) या 112 (पुलिस) पर कॉल करें।",
        "mr": "जीवास धोका असल्याचे दिसते. आत्ताच 108 (रुग्णवाहिका) किंवा 112 (पोलीस) वर कॉल करा.",
    },
    "fallback": {
        "en": "Assistant is busy right now. Use the menu below to register a complaint or track one. In an emergency, call 108 or 112.",
        "hi": "सहायक अभी उपलब्ध नहीं है। नीचे दिए विकल्पों से शिकायत दर्ज करें या स्थिति देखें। आपात स्थिति में 108 या 112 पर कॉल करें।",
        "mr": "सहाय्यक सध्या उपलब्ध नाही. खालील मेनूमधून तक्रार नोंदवा किंवा स्थिती पहा. आपत्कालीन परिस्थितीत 108 किंवा 112 वर कॉल करा.",
    },
    "not_found": {
        "en": "No complaint matches {gid}. Check the number or open the Track tab.",
        "hi": "{gid} नंबर की कोई शिकायत नहीं मिली। नंबर जांचें या ट्रैक टैब खोलें।",
        "mr": "{gid} क्रमांकाची तक्रार सापडली नाही. क्रमांक तपासा किंवा ट्रॅक टॅब उघडा.",
    },
    "no_token_case": {
        "en": "Status cannot be shown in chat for this case ({gid}) because it has no private access token.",
        "hi": "इस मामले ({gid}) की स्थिति चैट में नहीं दिखाई जा सकती क्योंकि इसका निजी केस टोकन नहीं है।",
        "mr": "या प्रकरणाची ({gid}) स्थिती चॅटमध्ये दाखवता येत नाही कारण त्याचा खाजगी टोकन उपलब्ध नाही.",
    },
    "token_needed": {
        "en": "Complaint {gid} is confidential. Enter your private case token in the masked field below to view its status.",
        "hi": "शिकायत {gid} गोपनीय है। स्थिति देखने के लिए नीचे दिए गए गुप्त बॉक्स में अपना निजी केस टोकन डालें।",
        "mr": "तक्रार {gid} गोपनीय आहे. स्थिती पाहण्यासाठी खालील सुरक्षित बॉक्समध्ये तुमचा खाजगी केस टोकन टाका.",
    },
    "token_invalid": {
        "en": "That private case token does not match {gid}. No case details can be shown.",
        "hi": "यह निजी केस टोकन {gid} से मेल नहीं खाता। कोई जानकारी नहीं दिखाई जा सकती।",
        "mr": "हा खाजगी केस टोकन {gid} शी जुळत नाही. कोणतीही माहिती दाखवता येत नाही.",
    },
    "status_ok": {
        "en": "Complaint {gid}: {status}. Department: {dept}. Category standard SLA (demo data): {sla} — target deadline {due}, not a guaranteed resolution date.",
        "hi": "शिकायत {gid}: {status}। विभाग: {dept}। श्रेणी मानक समय सीमा (डेमो डेटा): {sla} — लक्षित तिथि {due} (समाधान की पक्की तारीख नहीं)।",
        "mr": "तक्रार {gid}: {status}. विभाग: {dept}. वर्गवारी मानक मुदत (डेमो डेटा): {sla} — अपेक्षित तारीख {due} (ही निश्चित निवारण तारीख नाही).",
    },
    "status_ok_shield": {
        "en": "Protected complaint {gid}: {status}. Department: {dept}. Target deadline {due} (not a guaranteed resolution date). Sensitive text stays hidden.",
        "hi": "गोपनीय शिकायत {gid}: {status}। विभाग: {dept}। लक्षित तिथि {due} (निश्चित तारीख नहीं)। संवेदनशील विवरण छिपा रहता है।",
        "mr": "गोपनीय तक्रार {gid}: {status}. विभाग: {dept}. अपेक्षित तारीख {due} (निश्चित तारीख नाही). संवेदनशील मजकूर लपवलेला राहतो.",
    },
    "rework_due": {
        "en": "It was reopened: the work to be done again is due {due}. The original deadline has not changed.",
        "hi": "यह शिकायत फिर से खोली गई है: दोबारा किए जाने वाले काम की समय सीमा {due} है। मूल समय सीमा नहीं बदली है।",
        "mr": "ही तक्रार पुन्हा उघडली आहे: पुन्हा करायच्या कामाची मुदत {due} आहे. मूळ मुदत बदललेली नाही.",
    },
    "register_hint": {
        "en": "Would you like to register this problem? Tap the Register button below to carry your text to the form — you will review and confirm before sending.",
        "hi": "क्या आप यह समस्या दर्ज करना चाहते हैं? नीचे 'दर्ज करें' बटन दबाएं, आपका विवरण फॉर्म में जाएगा — आप जांचकर खुद पुष्टि करेंगे।",
        "mr": "तुम्हाला ही समस्या नोंदवायची आहे का? खालील 'नोंदवा' बटण दाबा, तुमचा मजकूर फॉर्ममध्ये जाईल — तुम्ही तपासून स्वतः पुष्टी कराल.",
    },
}


class SevakThrottle:
    """Thread-safe per-session + global sliding-window rate limiter (in memory, per process)."""

    def __init__(self, session_limit: int = SESSION_RATE_LIMIT, global_limit: int = GLOBAL_RATE_LIMIT,
                 window_s: float = RATE_WINDOW_S) -> None:
        self.session_limit = session_limit
        self.global_limit = global_limit
        self.window_s = window_s
        self._sessions: dict[str, list[float]] = {}
        self._all: list[float] = []
        self._lock = threading.Lock()

    def allow(self, session_key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_s
        with self._lock:
            self._all = [t for t in self._all if t > cutoff]
            if len(self._all) >= self.global_limit:
                return False
            self._sessions = {k: [t for t in ts if t > cutoff] for k, ts in self._sessions.items()}
            self._sessions = {k: ts for k, ts in self._sessions.items() if ts}
            mine = self._sessions.get(session_key, [])
            if len(mine) >= self.session_limit:
                return False
            mine.append(now)
            self._sessions[session_key] = mine
            self._all.append(now)
            return True


class SevakState(TypedDict, total=False):
    session_ref: str
    lang: Literal["mr", "hi", "en"]
    redacted_text: str
    grievance_id: str | None
    case_token: str | None
    is_emergency: bool
    intent: str
    reply: str
    actions: list[str]
    carry_text: str | None
    needs_token: bool
    token_invalid: bool
    status_restricted: bool
    emergency: bool
    fallback: bool
    status_card: dict | None


def _session_ref(session_id: str, secret: str) -> str:
    raw = hmac.new(secret.encode(), f"sevak-session:{session_id}".encode(), hashlib.sha256).hexdigest()
    return f"session:{raw[:16]}"


def _verify_token(token: str, stored_hash: str) -> bool:
    digest = hashlib.sha256(token.encode()).hexdigest()
    return hmac.compare_digest(digest, stored_hash)


def _domain_catalog_prompt(domain: DomainConfig, lang: str) -> str:
    """Sent with every question, so nothing in it is said twice: free AI plans count every word a minute."""
    everywhere = {t for d in domain.departments.values() for t in d.jurisdiction_talukas}

    def names(c) -> str:
        label, plain = _cat_label(c, domain, lang), f"{c.category} / {c.subcategory}"
        return label if label == plain else f"{label} ({plain})"

    def area(d) -> str:
        return "all talukas" if everywhere <= set(d.jurisdiction_talukas) else ", ".join(d.jurisdiction_talukas)

    cats = "\n".join(f"- {c.category_id}: {names(c)}; {c.responsible_department_id}; {c.sla_days} days{'; sensitive' if c.sensitive else ''}"
                     for c in sorted(domain.categories.values(), key=lambda x: x.category_id))
    depts = "\n".join(f"- {d.department_id}: {d.department_name}; {d.service_scope}; {area(d)}" for d in sorted(domain.departments.values(), key=lambda x: x.department_id))
    return (
        "You are Sevak, a concise helper for the Nyaya Setu grievance portal. "
        f"Reply in plain {lang} ({'Marathi' if lang == 'mr' else 'Hindi' if lang == 'hi' else 'English'}), 1-4 short sentences max.\n"
        "STRICT RULES:\n"
        "1. Source of truth is ONLY the demo data below. Say clearly '(demo data)' when citing categories, departments, or SLA days.\n"
        "2. Never invent facts, categories, departments, SLA numbers, or officer names. If unsure or outside data, say you are not sure.\n"
        "3. Never promise a resolution date. Only state standard category SLA days as a target.\n"
        "4. Never reject a complaint or close a case; AI cannot reject grievances.\n"
        "5. Never ask for phone/Aadhaar/passwords. Never emit URLs, emails, or webhooks.\n"
        "6. How to use app: tabs are Register (type/speak/photo + confirm), Track (status via complaint ID + confirm/dispute closure), Missed Call (callback workflow), Sevak (Q&A + status check). In an emergency tell them to call 108 or 112 at once; there is no SOS button.\n"
        "7. Intent rules: 'complaint' if citizen describes a local issue to report; 'emergency' if danger to life/safety; 'catalog' for categories/departments/SLAs; 'help' for how to use the app; 'status' if asking about tracking; 'unsure' if out of scope.\n"
        f"\nActive portal domain: {domain.name} (demo data)\n"
        f"Categories (demo data), each with its department and SLA days:\n{cats}\n"
        f"Departments (demo data), each with its work and area; name them, never their D numbers:\n{depts}\n"
    )


def _format_due(g: Grievance) -> str:
    return ist(g.due_at).strftime("%Y-%m-%d")


def _rework_line(g: Grievance, lang: str) -> str:
    return " " + _MSG["rework_due"][lang].format(due=f"{ist(g.rework_due_at):%Y-%m-%d}") if g.rework_due_at else ""


def _rework_iso(g: Grievance) -> str | None:
    return ist(g.rework_due_at).isoformat() if g.rework_due_at else None


def run_sevak_chat(
    *,
    session: Session,
    domain: DomainConfig,
    llm: LLMProvider,
    secret: str,
    session_id: str,
    message: str,
    language: Literal["mr", "hi", "en"] = "en",
    grievance_id: str | None = None,
    case_token: str | None = None,
) -> dict:
    """Execute the Sevak LangGraph workflow and commit any RULE-5 ledger entries."""
    lang = language if language in ("mr", "hi", "en") else "en"
    sref = _session_ref(session_id, secret)

    def _log(tool: str, record_id: str, decision: str, summary: str, *, policy_rule: str | None = None, confidence: float = 1.0) -> None:
        deps_ns = SimpleNamespace(session=session, now=lambda: datetime.now(timezone.utc))
        log_ai(
            deps_ns, tool=tool, record_id=record_id, decision=decision,
            confidence=confidence, model=getattr(llm, "model", "unknown"),
            summary=summary, policy_rule=policy_rule,
        )

    def intake_guard(state: SevakState) -> SevakState:
        cleaned = redact(message.strip()).text
        hit = _GID_RE.search(cleaned)
        gid = (grievance_id.strip().upper() if grievance_id and grievance_id.strip() else (hit.group(1).upper() if hit else None))
        urgent = em.is_emergency(cleaned)
        return {
            "session_ref": sref,
            "lang": lang,
            "redacted_text": cleaned,
            "grievance_id": gid,
            "is_emergency": urgent,
            "actions": [],
            "emergency": False,
            "fallback": False,
            "needs_token": False,
            "token_invalid": False,
            "status_restricted": False,
        }

    def emergency_node(state: SevakState) -> SevakState:
        _log("sevak_emergency", state["session_ref"], "EMERGENCY_GUIDANCE",
             "danger to life detected in Sevak; shown 108/112",
             policy_rule="EMERGENCY_GUIDANCE")
        session.commit()
        return {
            "intent": "emergency",
            "emergency": True,
            "actions": ["sos", "call_108", "call_112"],
            "reply": _MSG["emergency"][lang],
            "carry_text": None,
        }

    def status_node(state: SevakState) -> SevakState:
        gid = state["grievance_id"] or ""
        g = session.get(Grievance, gid)
        if g is None:
            _log("sevak_status", gid or state["session_ref"], "STATUS_NOT_FOUND", "complaint id not found via Sevak")
            session.commit()
            return {"intent": "status", "reply": _MSG["not_found"][lang].format(gid=gid), "actions": ["track"]}

        if g.sensitive or g.category_id is None:
            if not g.shield_token_hash:
                _log("sevak_status", g.id, "STATUS_NO_TOKEN",
                     "status withheld in chat: no private token on uncategorised/protected case",
                     policy_rule="RULE-6")
                session.commit()
                return {
                    "intent": "status",
                    "status_restricted": True,
                    "needs_token": False,
                    "grievance_id": g.id,
                    "reply": _MSG["no_token_case"][lang].format(gid=g.id),
                }
            if not case_token or not case_token.strip():
                _log("sevak_status", g.id, "STATUS_TOKEN_REQUIRED",
                     "protected status requested without case token; nothing disclosed",
                     policy_rule="RULE-6")
                session.commit()
                return {
                    "intent": "status",
                    "needs_token": True,
                    "token_invalid": False,
                    "grievance_id": g.id,
                    "reply": _MSG["token_needed"][lang].format(gid=g.id),
                }
            if not _verify_token(case_token.strip(), g.shield_token_hash):
                _log("sevak_status", g.id, "STATUS_TOKEN_DENIED",
                     "invalid case token supplied; status withheld",
                     policy_rule="RULE-6")
                session.commit()
                return {
                    "intent": "status",
                    "needs_token": True,
                    "token_invalid": True,
                    "grievance_id": g.id,
                    "reply": _MSG["token_invalid"][lang].format(gid=g.id),
                }
            dep = domain.departments.get(g.department_id or "")
            dept_label = dep.department_name if dep else "Assigned Department"
            st_label = status_name(g.status.value, lang)
            due = _format_due(g)
            events = session.exec(select(StatusEvent).where(StatusEvent.grievance_id == g.id).order_by(StatusEvent.id)).all()
            _log("sevak_status", g.id, "STATUS_VIEWED_VERIFIED",
                 "protected status checked with verified token (text/PII stays masked)",
                 policy_rule="RULE-6")
            session.commit()
            return {
                "intent": "status",
                "grievance_id": g.id,
                "needs_token": False,
                "reply": _MSG["status_ok_shield"][lang].format(gid=g.id, status=st_label, dept=dept_label, due=due) + _rework_line(g, lang),
                "actions": ["track"],
                "status_card": {
                    "grievance_id": g.id,
                    "status": g.status.value,
                    "status_label": st_label,
                    "department": dept_label,
                    "due_at": ist(g.due_at).isoformat(),
                    "rework_due_at": _rework_iso(g),
                    "sensitive": True,
                    "history": [{"to": e.to_status, "status_label": status_name(e.to_status, lang), "at": ist(e.at).isoformat()} for e in events],
                },
            }

        cat = domain.rule(g.category_id, g.taluka)
        dep = domain.departments.get(g.department_id or "")
        dept_label = dep.department_name if dep else "Department"
        st_label = status_name(g.status.value, lang)
        sla = f"{cat.sla_days}d" if cat else "standard"
        due = _format_due(g)
        events = session.exec(select(StatusEvent).where(StatusEvent.grievance_id == g.id).order_by(StatusEvent.id)).all()
        _log("sevak_status", g.id, "STATUS_VIEWED", "standard grievance status checked in Sevak")
        session.commit()
        return {
            "intent": "status",
            "grievance_id": g.id,
            "reply": _MSG["status_ok"][lang].format(gid=g.id, status=st_label, dept=dept_label, sla=sla, due=due) + _rework_line(g, lang),
            "actions": ["track"],
            "status_card": {
                "grievance_id": g.id,
                "status": g.status.value,
                "status_label": st_label,
                "category": _cat_label(cat, domain, lang) if cat else None,
                "department": dept_label,
                "taluka": g.taluka,
                "due_at": ist(g.due_at).isoformat(),
                    "rework_due_at": _rework_iso(g),
                "sensitive": False,
                "history": [{"to": e.to_status, "status_label": status_name(e.to_status, lang), "at": ist(e.at).isoformat()} for e in events],
            },
        }

    def llm_node(state: SevakState) -> SevakState:
        system = _domain_catalog_prompt(domain, lang)
        with span("sevak.llm", input={"lang": lang, "domain": domain.name}, trace_key=state["session_ref"]):
            try:
                out = llm.structured(system, state["redacted_text"], SevakReplyLLM, timeout_s=10.0)
            except LLMError:
                return {"fallback": True}
        if out.intent == "emergency":
            return {"intent": "emergency", "emergency": True}
        actions: list[str] = []
        carry: str | None = None
        reply = out.reply.strip()
        if out.intent == "complaint":
            actions = ["register"]
            carry = state["redacted_text"]
            if not reply:
                reply = _MSG["register_hint"][lang]
        elif out.intent == "status":
            actions = ["track"]
        return {"intent": out.intent, "reply": reply, "actions": actions, "carry_text": carry, "fallback": False}

    def fallback_node(state: SevakState) -> SevakState:
        _log("sevak_fallback", state["session_ref"], "FALLBACK_MENU",
             "LLM unavailable; returned fixed Register/Track/SOS menu",
             policy_rule="RULE-12", confidence=0.0)
        session.commit()
        return {
            "intent": "fallback",
            "fallback": True,
            "reply": _MSG["fallback"][lang],
            "actions": ["register", "track", "sos"],
            "carry_text": None,
        }

    def route_after_intake(state: SevakState) -> str:
        if state.get("is_emergency"):
            return "emergency"
        if state.get("grievance_id"):
            return "status"
        return "llm"

    def route_after_llm(state: SevakState) -> str:
        if state.get("fallback"):
            return "fallback"
        if state.get("emergency"):
            return "emergency"
        return END

    g = StateGraph(SevakState)
    g.add_node("intake_guard", intake_guard)
    g.add_node("emergency", emergency_node)
    g.add_node("status", status_node)
    g.add_node("llm", llm_node)
    g.add_node("fallback", fallback_node)
    g.set_entry_point("intake_guard")
    g.add_conditional_edges("intake_guard", route_after_intake, {"emergency": "emergency", "status": "status", "llm": "llm"})
    g.add_edge("emergency", END)
    g.add_edge("status", END)
    g.add_conditional_edges("llm", route_after_llm, {"fallback": "fallback", "emergency": "emergency", END: END})
    g.add_edge("fallback", END)

    res = g.compile().invoke({})
    return {
        "reply": res.get("reply") or _MSG["fallback"][lang],
        "language": lang,
        "intent": res.get("intent", "unsure"),
        "actions": res.get("actions", []),
        "carry_text": res.get("carry_text"),
        "grievance_id": res.get("grievance_id"),
        "needs_token": bool(res.get("needs_token")),
        "token_invalid": bool(res.get("token_invalid")),
        "status_restricted": bool(res.get("status_restricted")),
        "emergency": bool(res.get("emergency")),
        "fallback": bool(res.get("fallback")),
        "status_card": res.get("status_card"),
        "demo_data": True,
    }

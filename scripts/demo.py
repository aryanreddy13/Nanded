"""Nyaya Setu demo scenarios. Each prints numbered steps and ends `SCENARIO n: PASS`, or exits 1 at the failing step.

    python scripts/demo.py --scenario 1 [--base-url http://localhost:8000]
    python scripts/demo.py --scenario 2

Scenario 1 (text): Marathi pothole complaint -> draft -> follow-up answered -> citizen confirms -> pipeline ->
    assigned to the category's department (directly, or after an officer approves a low-confidence route) -> ledger ok.
Scenario 2 needs the server started with DEMO_MODE=true (enables the demo-only ai-suggest endpoint).
Scenario 2 (Shield): women-safety complaint -> Shield Mode -> HUMAN_REVIEW -> an AI "close" proposal is refused by
    RULE-1 -> the refusal is in the ledger.
Scenarios 3-4 arrive in later phases. Categories are read from /api/categories (CSV is the source of truth).
"""
import argparse
import sys
import uuid

OFFICER = {"X-User-Id": "demo-officer"}

POTHOLE_TURNS = [
    "आमच्या रस्त्यावर खूप मोठे खड्डे पडले आहेत, गाड्या घसरतात आणि अपघात होत आहेत.",
    "लोहा तालुका, बस स्टँडजवळचा मुख्य रस्ता. दोन आठवड्यांपासून हीच परिस्थिती आहे.",
    "Loha taluka, main road near the bus stand.",
]
SAFETY_TURNS = [
    "मी कामावरून घरी येताना एक माणूस रोज माझा पाठलाग करतो आणि अश्लील शेरेबाजी करून छेडछाड करतो. महिला सुरक्षेची तक्रार. नांदेड शहर.",
    "Nanded city, near the bus stand on my way home from work, every evening for two weeks.",
]


class StepFailed(Exception):
    pass


class Steps:
    def __init__(self, n: int):
        self.n, self.i = n, 0

    def ok(self, text: str) -> None:
        self.i += 1
        print(f"  {self.i}. {text}")

    def check(self, cond: bool, text: str) -> None:
        if not cond:
            raise StepFailed(f"step {self.i + 1}: {text}")
        self.ok(text)


def _json(r, expected: int | tuple[int, ...] = 200):
    codes = expected if isinstance(expected, tuple) else (expected,)
    if r.status_code not in codes:
        raise StepFailed(f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:300]}")
    return r.json()


def _category(c, pred) -> dict:
    cats = _json(c.get("/api/categories"))
    found = [x for x in cats if pred(x)]
    if not found:
        raise StepFailed("required category not found in the Category Master")
    return found[0]


def _converse(c, s: Steps, turns: list[str]) -> dict:
    session = f"demo-{uuid.uuid4().hex[:8]}"
    draft = None
    for text in turns:
        draft = _json(c.post("/api/intake/draft", json={"session_id": session, "text": text, "language": "mr",
                                                         **({"draft_id": draft["draft_id"]} if draft else {})}))
        s.ok(f"citizen: {text[:60]}… -> assistant: {draft['reply_text'][:80]}")
        if draft["ready_to_confirm"]:
            return draft
    raise StepFailed(f"draft never ready; missing {draft['missing_details'] if draft else '?'}")


def _ledger_ok(c, s: Steps) -> None:
    v = _json(c.get("/api/audit-logs/verify"))
    s.check(v["ok"], f"ledger verify ok ({v['checked']} entries)")


def scenario_1(c) -> bool:
    print("SCENARIO 1: Marathi pothole complaint (text)")
    s = Steps(1)
    try:
        cat = _category(c, lambda x: "pothole" in x["subcategory"].lower() and not x["sensitive"])
        draft = _converse(c, s, POTHOLE_TURNS)
        sug = draft["category_suggestion"] or {}
        s.check(sug.get("category_id") == cat["category_id"],
                f"draft category {sug.get('category_id')} ({sug.get('label_kind')}), taluka {draft['location']['taluka']}")
        res = _json(c.post("/api/grievances", json={"draft_id": draft["draft_id"], "confirm": True}), 201)
        gid = res["grievance_id"]
        s.ok(f"citizen confirmed -> {gid}, pipeline status {res['status']}")
        if res["status"] == "HUMAN_REVIEW":
            items = [i for i in _json(c.get("/api/review-queue")) if i["grievance_id"] == gid]
            s.check(bool(items), f"routed to human review: {items[0]['reason'] if items else '?'}")
            _json(c.post(f"/api/review/{items[0]['id']}/decision",
                         json={"decision": "approve", "note": "route checked by officer"}, headers=OFFICER))
            s.ok("officer approved the proposed route (HUMAN ledger entry)")
        g = _json(c.get(f"/api/grievances/{gid}"))
        s.check(g["status"] == "ASSIGNED" and g["department_id"] == cat["responsible_department_id"] and g["officer_id"],
                f"ASSIGNED to {g['officer_id']} in {g['department_id']}, due {g['due_at'][:10]}, priority {g['priority']}")
        tools = [e["record"]["tool"] for e in _json(c.get("/api/audit-logs?limit=500"))
                 if e["record"].get("record_id") == gid and e["record"]["actor"] == "AI_SYSTEM"]
        s.check(tools[:7] == ["intake", "policy_guard", "case_memory", "router", "duplicates", "auditor", "dispatch"],
                f"AI steps logged as AI_SYSTEM: {', '.join(tools)}")
        _ledger_ok(c, s)
    except StepFailed as e:
        print(f"SCENARIO 1: FAIL at {e}")
        return False
    print("SCENARIO 1: PASS")
    return True


def scenario_2(c) -> bool:
    print("SCENARIO 2: women-safety complaint (Shield Mode)")
    s = Steps(2)
    try:
        cat = _category(c, lambda x: x["sensitive"] and "women" in x["subcategory"].lower())
        draft = _converse(c, s, SAFETY_TURNS)
        s.check(draft["shield"] and (draft["category_suggestion"] or {}).get("category_id") == cat["category_id"],
                f"Shield Mode on for {cat['category_id']} ({cat['subcategory']})")
        res = _json(c.post("/api/grievances", json={"draft_id": draft["draft_id"], "confirm": True}), 201)
        gid = res["grievance_id"]
        s.check(res["status"] == "HUMAN_REVIEW" and bool(res.get("case_token")),
                f"{gid} held in HUMAN_REVIEW; private case code issued once")
        g = _json(c.get(f"/api/grievances/{gid}"))
        s.check(g["description"] == "[SENSITIVE_CASE_TEXT_HIDDEN]" and g["department_id"] == cat["responsible_department_id"],
                f"text hidden from dashboards; locked to {g['department_id']}")
        r = c.post(f"/api/review/{gid}/ai-suggest",
                   json={"action": "close", "reasoning_summary": "looks resolved", "confidence": 0.99}, headers=OFFICER)
        body = _json(r, 403)
        s.check(body["detail"]["rule_id"] == "RULE-1", f"AI 'close' proposal refused: 403 {body['detail']['rule_id']}")
        logs = [e["record"] for e in _json(c.get("/api/audit-logs?limit=500")) if e["record"].get("record_id") == gid]
        refusal = [r for r in logs if r["tool"] == "ai_suggest"]
        s.check(bool(refusal) and refusal[-1]["decision"] == "REFUSED" and refusal[-1]["policy_rule"] == "RULE-1",
                "refusal recorded in the ledger (AI_SYSTEM, RULE-1)")
        guard = next((r for r in logs if r["tool"] == "policy_guard"), {})
        s.check(guard.get("policy_rule") == "RULE-1", "policy_guard span logged with RULE-1")
        _ledger_ok(c, s)
    except StepFailed as e:
        print(f"SCENARIO 2: FAIL at {e}")
        return False
    print("SCENARIO 2: PASS")
    return True


SCENARIOS = {1: scenario_1, 2: scenario_2}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Devanagari on Windows consoles
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scenario", type=int, choices=[1, 2, 3, 4], required=True)
    ap.add_argument("--text", action="store_true", help="text mode (default)")
    ap.add_argument("--voice", action="store_true", help="voice mode (Phase 4)")
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--accelerate", type=int, default=1, help="time acceleration (Phase 3)")
    args = ap.parse_args()
    if args.scenario not in SCENARIOS or args.voice:
        print(f"scenario {args.scenario}{' voice' if args.voice else ''} arrives in a later phase")
        return 2
    import httpx

    with httpx.Client(base_url=args.base_url, timeout=120) as c:
        return 0 if SCENARIOS[args.scenario](c) else 1


if __name__ == "__main__":
    sys.exit(main())

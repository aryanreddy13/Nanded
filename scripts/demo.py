"""Nyaya Setu demo scenarios. Each prints numbered steps and ends `SCENARIO n: PASS`, or exits 1 at the failing step.

    python scripts/demo.py --scenario 1 [--base-url http://localhost:8000]
    python scripts/demo.py --scenario 2

Scenario 1 (text): Marathi pothole complaint -> draft -> follow-up answered -> citizen confirms -> pipeline ->
    sent to the category's department (directly, or by the supervisor when the AI is not sure) -> the department accepts,
    closes with photo evidence -> low closure risk -> provisional close -> citizen confirms -> auto-resolved -> ledger ok.
Scenario 2 needs the server started with DEMO_MODE=true (enables the demo-only ai-suggest endpoint).
Scenario 2 (Shield): women-safety complaint -> Shield Mode -> straight to the protected department -> an AI "close" proposal is refused by
    RULE-1 -> the refusal is in the ledger.
Scenario 3 needs DEMO_MODE=true too (the watchdog tick may move the demo clock forward).
Scenario 3 (duplicates + delays): Hindi and English reports of the same issue (one dup_group of the test set) from
    two citizens -> duplicate suggestion -> reviewer links them to one incident (records kept separate) -> the demo
    clock advances in steps -> reminder -> the supervisor hears that nobody accepted it -> escalation before the SLA breach -> ledger ok.
Scenario 4 (suspicious closure): a test-set complaint is assigned -> minutes later the department closes it with a photo
    GPS-tagged ~15 km from the complaint -> closure risk High, evidence red flags -> senior verification queue, not
    closed -> the citizen disputes -> automatic reopen, the department keeps the work, priority up, rework deadline -> ledger ok.
Departments and the supervisor log in with the password in OFFICER_PASSWORD (set it first: cd backend; python -m app.set_password --all).
Categories are read from /api/categories (CSV is the source of truth).
"""
import argparse
import json
import os
import struct
import sys
import uuid
import zlib
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

TEST_SET = Path(__file__).resolve().parents[1] / "data" / "test" / "multilingual_complaints.json"

SUPERVISOR = "SUPERVISOR"
CITIZEN_PHONE = "9876500001"

POTHOLE_TURNS = [
    "आमच्या रस्त्यावर खूप मोठे खड्डे पडले आहेत, गाड्या घसरतात आणि अपघात होत आहेत.",
    "लोहा तालुका, बस स्टँडजवळचा मुख्य रस्ता. दोन आठवड्यांपासून हीच परिस्थिती आहे.",
    "Loha taluka, main road near the bus stand.",
]
SAFETY_TURNS = [
    "मी कामावरून घरी येताना एक माणूस रोज माझा पाठलाग करतो आणि अश्लील शेरेबाजी करून छेडछाड करतो. महिला सुरक्षेची तक्रार. नांदेड शहर.",
    "Nanded city, near the bus stand on my way home from work, every evening for two weeks.",
]


def png(seed: int, size: int = 32) -> bytes:
    """A small grayscale PNG (stdlib only): a stand-in for an officer's site photo."""
    rows = b"".join(b"\x00" + bytes((x * 7 + y * 3 + seed * 11) % 256 for x in range(size)) for y in range(size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _close(c, s: "Steps", g: dict, text: str, photo: bytes, lat=None, lon=None, taken_at=None) -> dict:
    form = {"officer_id": g["officer_id"], "action_text": text,
            "taken_at": taken_at or datetime.now(timezone.utc).isoformat()}
    if lat is not None:
        form.update(lat=str(lat), lon=str(lon))
    r = _json(c.post(f"/api/grievances/{g['grievance_id']}/closure-report", data=form,
                     files=[("files", ("site.png", photo, "image/png"))], headers=_login(c, g["officer_id"])))
    risk = r["closure_risk"]
    s.ok(f"department {g['officer_id']} closure report + photo (sha256 {r['evidence'][0][:12]}) -> closure risk "
         f"{risk['score']:.2f} {risk['tier']} ({risk['label']}), flags {r['red_flags'] or 'none'}")
    return r


_TOKENS: dict[tuple[int, str], dict] = {}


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


def _login(c, officer_id: str = SUPERVISOR) -> dict:
    """Bearer header of a logged-in department (default: the supervisor), one login per account and server."""
    key = (id(c), officer_id)
    if key not in _TOKENS:
        r = _json(c.post("/api/auth/login", json={"officer_id": officer_id,
                                                  "password": os.environ.get("OFFICER_PASSWORD") or "unset"}))
        _TOKENS[key] = {"Authorization": f"Bearer {r['token']}"}
    return _TOKENS[key]


def _demo_citizen(c) -> dict:
    """In DEMO_MODE the server logs in a made-up citizen, who closes a case without a code from a phone. Otherwise the
    demo files with CITIZEN_PHONE, and closing works only while no Twilio login is set up."""
    r = c.post("/api/auth/citizen/demo")
    return {"Authorization": f"Bearer {r.json()['token']}"} if r.status_code == 200 else {}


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


def _checked(c, res: dict) -> dict:
    """The complaint is saved at once and checked in the background: wait until it has gone to a department or to the supervisor."""
    end = time.monotonic() + 120
    while res["status"] == "SUBMITTED" and time.monotonic() < end:
        time.sleep(0.2)
        res["status"] = _json(c.get(f"/api/grievances/{res['grievance_id']}"))["status"]
    return res


def _placed(c, s: Steps, gid: str, status: str, category_id: str) -> None:
    """Where the AI is not sure, the complaint waits for the supervisor, who chooses the department."""
    if status == "ASSIGNED":
        return
    row = next((x for x in _json(c.get("/api/unidentified", headers=_login(c))) if x["grievance_id"] == gid), None)
    s.check(row is not None, f"waits under Uncategorised complaints: {row['reason'] if row else '?'}")
    cat = _category(c, lambda x: x["category_id"] == category_id)
    _json(c.patch(f"/api/grievances/{gid}/assign", headers=_login(c),
                  json={"department_id": cat["responsible_department_id"], "category_id": category_id, "note": "read and checked by the supervisor"}))
    s.ok(f"the supervisor sent it to {cat['responsible_department_id']} (HUMAN ledger entry)")


def _accept(c, s: Steps, g: dict) -> None:
    r = _json(c.post(f"/api/grievances/{g['grievance_id']}/accept", json={}, headers=_login(c, g["officer_id"])))
    s.check(r["status"] == "IN_PROGRESS", f"{g['officer_id']} accepted it: {r['status']}")


def scenario_1(c) -> bool:
    print("SCENARIO 1: Marathi pothole complaint (text)")
    s = Steps(1)
    try:
        cat = _category(c, lambda x: "pothole" in x["subcategory"].lower() and not x["sensitive"])
        draft = _converse(c, s, POTHOLE_TURNS)
        sug = draft["category_suggestion"] or {}
        s.check(sug.get("category_id") == cat["category_id"],
                f"draft category {sug.get('category_id')} ({sug.get('label_kind')}), taluka {draft['location']['taluka']}")
        me = _demo_citizen(c)
        res = _json(c.post("/api/grievances", json={"draft_id": draft["draft_id"], "confirm": True,
                                                    "phone": CITIZEN_PHONE}, headers=me), 201)
        _checked(c, res)
        gid = res["grievance_id"]
        s.ok(f"citizen confirmed -> {gid}, pipeline status {res['status']}")
        _placed(c, s, gid, res["status"], cat["category_id"])
        g = _json(c.get(f"/api/grievances/{gid}"))
        s.check(g["status"] == "ASSIGNED" and g["department_id"] == cat["responsible_department_id"] and g["officer_id"],
                f"ASSIGNED to {g['department_id']}, due {g['due_at'][:10]}, priority {g['priority']}")
        tools = [e["record"]["tool"] for e in _json(c.get("/api/audit-logs?limit=500", headers=_login(c)))
                 if e["record"].get("record_id") == gid and e["record"]["actor"] == "AI_SYSTEM"]
        core_tools = [x for x in tools if x not in ("emergency_check", "notify", "notify_dispatch", "recurrence", "priority", "duplicates")]  # these run beside the others
        s.check(core_tools[:6] == ["intake", "policy_guard", "case_memory", "router", "auditor", "dispatch"] and "duplicates" in tools,
                f"AI steps logged as AI_SYSTEM: {', '.join(tools)}")
        _accept(c, s, g)
        r = _close(c, s, g, "खड्डे डांबराने भरले आणि रस्ता रोलरने दाबला. Potholes filled with asphalt and rolled.", png(1))
        s.check(r["outcome"] == "provisionally_closed",
                f"provisionally closed by policy ({r['rule_id']}); citizen notified to confirm or dispute"
                + ("; also in the random audit sample" if r["audit"] else ""))
        done = _json(c.post(f"/api/grievances/{gid}/confirm", json={"phone": CITIZEN_PHONE, "feedback": "Satisfied"},
                             headers=me))
        s.check(done["status"] == "CLOSED", f"citizen confirmed the fix -> {done['status']}: auto-resolved")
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
        res = _checked(c, _json(c.post("/api/grievances", json={"draft_id": draft["draft_id"], "confirm": True}), 201))
        gid = res["grievance_id"]
        s.check(res["status"] == "ASSIGNED" and bool(res.get("case_token")),
                f"{gid} went straight to the protected department; private case code issued once")
        g = _json(c.get(f"/api/grievances/{gid}"))
        s.check(g["description"] == "[SENSITIVE_CASE_TEXT_HIDDEN]" and g["department_id"] == cat["responsible_department_id"],
                f"text hidden from dashboards; locked to {g['department_id']}")
        r = c.post(f"/api/review/{gid}/ai-suggest",
                   json={"action": "close", "reasoning_summary": "looks resolved", "confidence": 0.99}, headers=_login(c))
        body = _json(r, 403)
        s.check(body["detail"]["rule_id"] == "RULE-1", f"AI 'close' proposal refused: 403 {body['detail']['rule_id']}")
        logs = [e["record"] for e in _json(c.get("/api/audit-logs?limit=500", headers=_login(c))) if e["record"].get("record_id") == gid]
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


def dup_pair(sensitive_ids: set[str]) -> tuple[dict, dict]:
    """The first non-sensitive test-set dup_group with both a Hindi and an English report."""
    groups: dict[str, dict[str, dict]] = {}
    for item in json.loads(TEST_SET.read_text(encoding="utf-8")):
        if item["dup_group"] and item["category_id"] not in sensitive_ids:
            groups.setdefault(item["dup_group"], {})[item["lang"]] = item
    for g in groups.values():
        if "hi" in g and "en" in g:
            return g["hi"], g["en"]
    raise StepFailed("test set has no hi+en duplicate group")


def _submit_assigned(c, s: Steps, item: dict, phone: str) -> str:
    turns = [item["text"], f"{item['taluka']} taluka, {item['locality']}"]
    draft = _converse(c, s, turns)
    res = _checked(c, _json(c.post("/api/grievances", json={"draft_id": draft["draft_id"], "confirm": True, "phone": phone}), 201))
    gid = res["grievance_id"]
    _placed(c, s, gid, res["status"], item["category_id"])
    g = _json(c.get(f"/api/grievances/{gid}"))
    s.check(g["status"] == "ASSIGNED" and bool(g["officer_id"]),
            f"{item['lang']} report -> {gid} ASSIGNED to {g['officer_id']}, due {g['due_at'][:16]}; breach risk "
            f"{g['delay']['p_miss']}, ETA {g['delay']['eta_low']}..{g['delay']['eta_high']} ({g['delay']['label']})")
    return gid


def scenario_3(c, step_hours: float = 6.0) -> bool:
    print("SCENARIO 3: duplicate reports + SLA watchdog (accelerated clock)")
    s = Steps(3)
    try:
        sensitive = {x["category_id"] for x in _json(c.get("/api/categories")) if x["sensitive"]}
        hi, en = dup_pair(sensitive)
        s.ok(f"test-set group {hi['dup_group']} ({hi['category_id']}, {hi['locality']}, {hi['taluka']})")
        first = _submit_assigned(c, s, hi, "9876500011")
        second = _submit_assigned(c, s, en, "9876500022")
        dups = [i for i in _json(c.get("/api/review-queue?kind=dup", headers=_login(c)))
                if {i["grievance_id"], i["payload"].get("candidate_id")} == {first, second}]
        s.check(bool(dups), f"duplicate suggested for a human: {dups[0]['reason'] if dups else 'none'}")
        _json(c.post(f"/api/review/{dups[0]['id']}/decision", json={"decision": "approve", "note": "same issue"},
                     headers=_login(c)))
        inc = [i for i in _json(c.get("/api/incidents", headers=_login(c))) if first in i["grievance_ids"] and second in i["grievance_ids"]]
        s.check(bool(inc) and inc[0]["distinct_citizens"] == 2,
                f"reviewer linked both to {inc[0]['incident_id'] if inc else '?'}: 2 distinct citizens, records kept separate")
        g = _json(c.get(f"/api/grievances/{first}"))
        s.check(_json(c.get(f"/api/grievances/{second}"))["grievance_id"] == second and g["incident_id"],
                f"{first} and {second} keep their own IDs and history")
        due = datetime.fromisoformat(g["due_at"].replace("Z", "+00:00"))
        seen = {"reminder": None, "unaccepted": None, "escalation": None}
        clock = None
        for _ in range(int(24 * 40 / step_hours)):
            t = _json(c.post("/api/admin/watchdog/tick", json={"advance_hours": step_hours}, headers=_login(c)))
            clock = datetime.fromisoformat(str(t["clock"]).replace("Z", "+00:00"))
            if clock.tzinfo is None:
                clock = clock.replace(tzinfo=due.tzinfo)
            alerts = [a for a in _json(c.get("/api/alerts", headers=_login(c))) if a["grievance_id"] == first]
            if seen["reminder"] is None and any(a["kind"] == "reminder" for a in alerts):
                seen["reminder"] = clock
            if seen["unaccepted"] is None and any(a["kind"] == "not_accepted" and a["checkpoint"] == "supervisor" for a in alerts):
                seen["unaccepted"] = clock
            esc = [a for a in alerts if a["kind"] == "escalation"]
            if esc and seen["escalation"] is None:
                seen["escalation"] = clock
                break
        s.check(seen["reminder"] is not None, f"reminder to the department at {seen['reminder']:%Y-%m-%d %H:%M} (demo clock)"
                if seen["reminder"] else "reminder never fired")
        s.check(seen["unaccepted"] is not None and _json(c.get(f"/api/grievances/{first}"))["officer_id"] == g["officer_id"],
                f"the supervisor was told at {seen['unaccepted']:%Y-%m-%d %H:%M} that nobody accepted it; the AI moved nothing"
                if seen["unaccepted"] else "the supervisor was never told that nobody accepted it")
        s.check(seen["escalation"] is not None and seen["escalation"] < due,
                f"escalated before the breach: {esc[0]['message']}" if seen["escalation"] else "never escalated")
        _ledger_ok(c, s)
    except StepFailed as e:
        print(f"SCENARIO 3: FAIL at {e}")
        return False
    print("SCENARIO 3: PASS")
    return True


LOCALITIES = Path(__file__).resolve().parents[1] / "data" / "district" / "locality_coords.csv"


def locality_latlon(taluka: str, locality: str) -> tuple[float, float]:
    import csv

    with LOCALITIES.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["taluka"] == taluka and row["locality"] == locality:
                return float(row["lat"]), float(row["lon"])
    raise StepFailed(f"no coordinates for {locality}, {taluka}")


def single_item(cats: list[dict]) -> dict:
    """A test-set complaint with a mapped locality in a category that allows automatic resolution."""
    ok = {x["category_id"] for x in cats if not x["sensitive"] and x.get("auto_resolution_allowed", True)}
    for item in json.loads(TEST_SET.read_text(encoding="utf-8")):
        if not item["dup_group"] and not item.get("wrong_route") and item["category_id"] in ok and item["locality"]:
            return item
    raise StepFailed("test set has no suitable single complaint")


def scenario_4(c) -> bool:
    print("SCENARIO 4: suspicious closure -> the citizen is asked -> citizen dispute -> automatic reopen")
    s = Steps(4)
    phone = "9876500044"
    try:
        item = single_item(_json(c.get("/api/categories")))
        s.ok(f"test-set complaint {item['id']} ({item['category_id']}, {item['locality']}, {item['taluka']}, {item['lang']})")
        gid = _submit_assigned(c, s, item, phone)
        g = _json(c.get(f"/api/grievances/{gid}"))
        lat, lon = locality_latlon(item["taluka"], item["locality"])
        _accept(c, s, g)
        r = _close(c, s, g, "Work completed, issue resolved.", png(4), lat=lat + 0.135, lon=lon)
        s.check(r["outcome"] == "provisionally_closed" and r["closure_risk"]["tier"] in ("High", "Critical") and "geo_mismatch" in r["red_flags"],
                f"the checks noted {r['red_flags']}, risk {r['closure_risk']['tier']} (recommendation); the citizen decides")
        g = _json(c.get(f"/api/grievances/{gid}"))
        s.check(g["status"] == "PROVISIONALLY_CLOSED", f"{gid} is {g['status']}: open until the citizen approves")
        d = _json(c.post(f"/api/grievances/{gid}/dispute", json={"phone": phone, "reason": "Nothing was repaired here."}))
        s.check(d["status"] == "REOPENED" and d["officer_id"] == g["officer_id"],
                f"citizen disputed -> {d['status']}, {d['officer_id']} keeps the work, priority {g['priority']} -> {d['priority']}, "
                f"rework due {str(d['rework_due_at'])[:16]}")
        s.check(d["due_at"] == g["due_at"], f"the original deadline stays {str(d['due_at'])[:16]}")
        _ledger_ok(c, s)
    except StepFailed as e:
        print(f"SCENARIO 4: FAIL at {e}")
        return False
    print("SCENARIO 4: PASS")
    return True


SCENARIOS = {1: scenario_1, 2: scenario_2, 3: scenario_3, 4: scenario_4}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Devanagari on Windows consoles
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scenario", type=int, choices=[1, 2, 3, 4], required=True)
    ap.add_argument("--text", action="store_true", help="text mode (default)")
    ap.add_argument("--voice", action="store_true", help="voice mode (Phase 4)")
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--accelerate", type=int, default=21600,
                    help="scenario 3: simulated seconds per watchdog step (default 21600 = 6 h)")
    args = ap.parse_args()
    if args.scenario not in SCENARIOS or args.voice:
        print(f"scenario {args.scenario}{' voice' if args.voice else ''} arrives in a later phase")
        return 2
    import httpx

    with httpx.Client(base_url=args.base_url, timeout=120) as c:
        if args.scenario == 3:
            return 0 if scenario_3(c, step_hours=max(0.25, args.accelerate / 3600)) else 1
        return 0 if SCENARIOS[args.scenario](c) else 1


if __name__ == "__main__":
    sys.exit(main())

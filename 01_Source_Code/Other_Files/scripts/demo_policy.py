"""Extension 01, live policy and schema changes, against a real server process that is started once and never restarted.

    backend/.venv/Scripts/python scripts/demo_policy.py                      # runs every step on a private database and ends PASS
    backend/.venv/Scripts/python scripts/demo_policy.py --prepare data/policy_demo.db
        # only makes a database with the existing complaint in it, to go through the steps by hand in the website
        # (OFFICER_PASSWORD must be set; it becomes the password of every officer in that database)

Set REDIS_URL to run the first form with a shared Redis cache. No model is called and no message leaves the computer.
Officers and citizens are made up."""
import argparse
import hashlib
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUPPLIED, BACKEND = ROOT / "new files", ROOT / "backend"
FILES = ("grievance_category_master.csv", "department_directory.csv", "local_rules.csv", "fields.csv")
CASE, PHONE = "NND-2026-000123", "9876500001"
SUBMITTED = datetime(2026, 1, 1, 4, 30, tzinfo=timezone.utc)  # 10 in the morning in Nanded
QUIET = ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "RESEND_API_KEY", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "CASE_REPORT_EMAIL",
         "PAGERDUTY_ROUTING_KEY", "SUPERVISOR_EMAIL", "OFFICER_EMAIL", "EMERGENCY_AMBULANCE_EMAIL", "EMERGENCY_POLICE_EMAIL", "TWILIO_ACCOUNT_SID",
         "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID")  # whatever .env has: nothing real is contacted
passed = 0


def made_up_citizen() -> dict:
    """The login of a citizen who does not exist, signed with the secret of the script's own private server. No real server takes it."""
    sys.path.insert(0, str(BACKEND))
    from app.citizen_auth import make_citizen_token

    return {"Authorization": f"Bearer {make_citizen_token('0000000000', os.environ['HMAC_SECRET'])[0]}"}


def ok(what: str, true: bool, seen: object = "") -> None:
    global passed
    print(f"   {'PASS' if true else 'FAIL'}  {what}" + (f"  [{seen}]" if seen != "" else ""))
    if not true:
        raise SystemExit(f"\nEXTENSION 01 DEMO: FAIL at: {what}")
    passed += 1


def prepare(db: Path) -> None:
    """A database as V1 left it: one complaint of 1 January, with its history, owner, work order and audit record."""
    sys.path.insert(0, str(BACKEND))
    os.environ["DATABASE_URL"] = f"sqlite:///{db.as_posix()}"
    from sqlmodel import Session

    from app.config import get_settings
    from app.core.models.duplicates import fingerprint
    from app.db.models import Grievance, GrievanceStatus, StatusEvent, WorkOrder
    from app.db.session import get_engine, init_db
    from app.domain.loader import load_domain
    from app.ledger import chain
    from app.ledger.records import HumanRecord
    from app.privacy.identity import hmac_identity
    from app.set_password import main as passwords

    settings = get_settings()
    engine, domain = get_engine(settings), load_domain("district", settings.repo_root)
    init_db(engine)
    cat = domain.rule("C001", "Nanded")
    with Session(engine) as s:
        g = Grievance(id=CASE, domain="district", category_id="C001", department_id=cat.responsible_department_id,
                      description="Large pothole on the main road, two-wheelers are slipping", description_redacted="Large pothole on the main road, two-wheelers are slipping",
                      english_text="Large pothole on the main road, two-wheelers are slipping", summary_en="Large pothole on the main road", language="en",
                      taluka="Nanded", locality="Main road, Nanded", priority=cat.default_priority.value, priority_score=0.5, sensitive=False, identity_hiding=False,
                      status=GrievanceStatus.ASSIGNED, officer_id="D001", assigned_at=SUBMITTED + timedelta(hours=2), citizen_hmac=hmac_identity(PHONE, settings.hmac_secret),
                      submitted_at=SUBMITTED, due_at=SUBMITTED + timedelta(days=cat.sla_days), policy_version=1)
        fingerprint(g, domain)
        s.add(g)
        s.add(StatusEvent(grievance_id=CASE, from_status=None, to_status="SUBMITTED", actor="CITIZEN", note="citizen confirmed draft", at=SUBMITTED))
        s.add(StatusEvent(grievance_id=CASE, from_status="SUBMITTED", to_status="ASSIGNED", actor="HUMAN", user_id="SUPERVISOR", note="assigned to D001", at=SUBMITTED + timedelta(hours=2)))
        s.add(WorkOrder(grievance_id=CASE, officer_id="D001", created_by="SUPERVISOR", created_at=SUBMITTED + timedelta(hours=2), instructions="Inspect and repair"))
        s.commit()
        chain.append(s, HumanRecord(actor="HUMAN", user_id="SUPERVISOR", timestamp=SUBMITTED + timedelta(hours=2), tool="assign", record_id=CASE, decision="ASSIGNED", note="D001"))
        s.commit()
    engine.dispose()
    passwords(["--all"], settings)


def source_hash() -> str:
    h = hashlib.sha256()
    for p in sorted([*(BACKEND / "app").rglob("*.py"), *(ROOT / "config").rglob("*.yaml"), *(ROOT / "data").rglob("*.csv")]):
        h.update(p.read_bytes())
    return h.hexdigest()


def run() -> None:
    import httpx
    from sqlalchemy import create_engine, text

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "policy_demo.db"
        os.environ |= {k: "" for k in QUIET} | {"OFFICER_PASSWORD": secrets.token_urlsafe(16), "HMAC_SECRET": secrets.token_hex(16), "LLM_PROVIDER": "fake", "EMBEDDER": "hash",
                                               "VISION_PROVIDER": "off", "DEMO_MODE": "false", "WATCHDOG_ENABLED": "false", "DOMAIN": "district"}
        prepare(db)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        log = open(Path(tmp) / "server.log", "w", encoding="utf-8")
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=BACKEND, env=dict(os.environ), stdout=log, stderr=log)
        code = source_hash()
        eng = create_engine(f"sqlite:///{db.as_posix()}")

        def sql(q: str, **p) -> list[tuple]:
            with eng.connect() as conn:
                return [tuple(r) for r in conn.execute(text(q), p)]

        try:
            c = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60)
            for _ in range(120):
                try:
                    if c.get("/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.5)
            token = c.post("/api/auth/login", json={"officer_id": "SUPERVISOR", "password": os.environ["OFFICER_PASSWORD"]}).json()["token"]
            boss = {"Authorization": f"Bearer {token}"}
            case = lambda: c.get(f"/api/grievances/{CASE}").json()  # noqa: E731
            day = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00")).date().isoformat()  # noqa: E731

            def send(version: int, master: Path | None = None, what: str = "apply", headers=boss) -> httpx.Response:
                files = [("files", (n, (master if master and n == FILES[0] else SUPPLIED / f"V{version}" / n).read_bytes(), "text/csv")) for n in FILES]
                return c.post(f"/api/admin/policy/{what}", data={"version": version}, files=files, headers=headers)

            print(f"Server process {server.pid} is running.\n\n1. The existing complaint under V1")
            g = v1 = case()
            ok("complaint ID", g["grievance_id"] == CASE, CASE)
            ok("submitted on 1 January 2026", day(g["submitted_at"]) == "2026-01-01")
            ok("Public Works Department, due after 5 days", g["department_name"]["en"] == "Public Works Department" and day(g["due_at"]) == "2026-01-06", day(g["due_at"]))
            ok("status and history", g["status"] == "ASSIGNED" and len(g["history"]) == 2, " > ".join(h["to"] for h in g["history"]))

            print("\n2. V2 is applied while the server runs")
            ok("nobody but a supervisor can do it", send(2, headers={}).status_code == 401 and c.get("/api/admin/policy").status_code == 401)
            p = send(2, what="preview").json()
            c001 = next(x for x in p["differences"]["categories"] if x["category_id"] == "C001")
            ok("the preview shows old and new", c001["sla_days"] == [5, 4] and c001["fields_added"] == ["landmark"], " to ".join(c001["department"]) + ", 5 to 4 days, + landmark")
            ok("the preview changes nothing", case() == v1)
            r = send(2)
            ok("V2 is applied", r.status_code == 200 and r.json()["result"] == "applied", f"{r.json().get('cases_changed')} open case changed")
            g = case()
            ok("same ID, same submission time", g["grievance_id"] == CASE and g["submitted_at"] == v1["submitted_at"])
            ok("now with the Road Inspection Cell", g["department_name"]["en"] == "Road Inspection Cell", f"{g['department_id']}, account {g['officer_id']}")
            ok("due 5 January, counted from 1 January and not from today", day(g["due_at"]) == "2026-01-05", day(g["due_at"]))
            ok("the citizen is asked only for the landmark", [q["id"] for q in g["questions"]] == ["landmark"], g["questions"][0]["prompt"]["en"])
            ok("everything given before is kept", all(g[k] == v1[k] for k in ("description", "taluka", "locality", "status", "category_id")) and g["history"][:2] == v1["history"])
            a = c.post(f"/api/grievances/{CASE}/answers", json={"phone": PHONE, "answers": {"landmark": "Opposite the bus stand"}})
            ok("the citizen adds the landmark and nothing else is asked", a.status_code == 200 and case()["questions"] == [])

            print("\n3. A new pothole complaint")
            d = c.post("/api/intake/draft", json={"session_id": "demo", "language": "en", "text": "Deep pothole on the station road in Nanded, a bike fell yesterday"}).json()
            if not d["category_suggestion"]:
                d = c.post("/api/intake/draft", json={"session_id": "demo", "language": "en", "draft_id": d["draft_id"], "text": "C001"}).json()
            ok("is asked for the landmark at once", [q["id"] for q in d["questions"]] == ["landmark"] and not d["ready_to_confirm"])
            d = c.post("/api/intake/answers", json={"session_id": "demo", "language": "en", "draft_id": d["draft_id"], "answers": {"landmark": "Railway station"}}).json()
            new = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": "9876500002"})
            ok("is accepted", new.status_code == 201, new.json().get("grievance_id", new.text))
            for _ in range(150):  # the checks run beside the answer
                n = c.get(f"/api/grievances/{new.json()['grievance_id']}").json()
                if n["status"] != "SUBMITTED":
                    break
                time.sleep(0.2)
            days = (datetime.fromisoformat(n["due_at"]) - datetime.fromisoformat(n["submitted_at"])).days
            ok("follows V2: Road Inspection Cell, 4 days", n["department_id"] == "D021" and days == 4 and n["policy_version"] == 2)

            print("\n4. The same V2 a second time")
            count = lambda: [sql(f"SELECT count(*) FROM {t}")[0][0] for t in ("workorder", "policyversion", "policychange", "statusevent", "alert", "outboxmessage")]  # noqa: E731
            before = count()
            r = send(2)
            ok("is recognised and does nothing", r.json()["result"] == "duplicate" and count() == before, f"work orders, versions, changes, events, alerts, messages: {before}")
            ok("one open work order for the complaint", sql("SELECT count(*) FROM workorder WHERE grievance_id=:g AND ended_at IS NULL", g=CASE) == [(1,)])

            print("\n5. Broken updates")
            state = case()
            for bad in sorted((SUPPLIED / "invalid_V3").glob("*.csv")):
                r = send(3, bad)
                why = r.json()["detail"]["problems"][0]
                ok(f"{bad.name} is refused", r.status_code == 422 and case() == state and count() == before, f"{why['file']} row {why['row']}: {why['message']}")
            ok("V2 is still in force", c.get("/api/admin/policy", headers=boss).json()["active"] == 2)
            ok("V4 before V3 is refused", send(4).status_code == 422)

            print("\n6. V3, then V4")
            for v, due, asks in ((3, "2026-01-03", []), (4, "2026-01-04", ["days_seen"])):
                ok(f"V{v} is applied", send(v).json().get("result") == "applied")
                g = case()
                ok(f"the complaint follows V{v}", g["policy_version"] == v and day(g["due_at"]) == due and [q["id"] for q in g["questions"]] == asks, f"due {due}, asks {', '.join(asks)}")
            o = c.get("/api/admin/policy", headers=boss).json()
            ok("the history has every version, who applied it and when", [x["version"] for x in o["versions"]] == [4, 3, 2, 1] and all(x["applied_by"] and x["applied_at"] for x in o["versions"]))
            ok("refused and repeated updates are on record", [a["result"] for a in o["attempts"]][::-1] == ["applied", "duplicate", *["rejected"] * 5, "applied", "applied"])
            old = c.get("/api/admin/policy/versions/2", headers=boss).json()
            ok("V2 can still be read", next(x for x in old["categories"] if x["category_id"] == "C001")["sla_days"] == 4)
            print("      " + "\n      ".join(h["note"] for h in g["history"] if "policy V" in h["note"]))

            print("\n7. Afterwards")
            ok("the same server process, never restarted", server.poll() is None, server.pid)
            ok("no code, configuration or data file changed", source_hash() == code)
            ok("the audit chain is intact", c.get("/api/audit-logs/verify").json()["ok"])
            print(f"      cache: {o['cache']}\n\nEXTENSION 01 DEMO: PASS ({passed} checks)")
        finally:
            server.terminate()
            server.wait(10)
            eng.dispose()
            log.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prepare", metavar="DATABASE", help="only make a database for going through the steps in the website")
    args = ap.parse_args()
    if args.prepare:
        target = Path(args.prepare) if Path(args.prepare).is_absolute() else ROOT / args.prepare
        if target.exists():
            sys.exit(f"{target} exists already; choose another name")
        if not os.environ.get("OFFICER_PASSWORD"):
            sys.exit("set OFFICER_PASSWORD first; it becomes the password of every department in this database")
        target.parent.mkdir(parents=True, exist_ok=True)
        prepare(target)
        print(f"{target} is ready, with complaint {CASE}")
    else:
        run()

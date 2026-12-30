"""Extension 07, one complaint from its first deadline to human intervention, against a real server process.

    backend/.venv/Scripts/python scripts/demo_escalation.py    # every step on a private database; ends PASS

A citizen reports a water leakage, disputes the repair, and then two officers in turn miss their deadline. Everything goes
through the same addresses as the website and the app. Only the demo clock moves (DEMO_MODE), never the computer's.
No model is called and no message leaves the computer. Officers and the citizen are made up."""
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from demo import png
from demo_policy import BACKEND, QUIET, prepare

BOSS = "D001-O1"  # the Taluka Head runs the demo clock; not part of the case
TEXT = "The water pipeline is leaking on the main road near the bus stand in Nanded taluka since two days, drinking water is wasted"
passed = 0


def ok(what: str, true: bool, seen: object = "") -> None:
    global passed
    print(f"   {'PASS' if true else 'FAIL'}  {what}" + (f"  [{seen}]" if seen != "" else ""))
    if not true:
        raise SystemExit(f"\nEXTENSION 07 DEMO: FAIL at: {what}")
    passed += 1


def when(t: str) -> datetime:
    d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def india(t: str) -> str:
    return when(t).astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %H:%M IST")


def run() -> None:
    import httpx

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "escalation_demo.db"
        os.environ |= {k: "" for k in QUIET} | {"OFFICER_PASSWORD": secrets.token_urlsafe(16), "HMAC_SECRET": secrets.token_hex(16), "LLM_PROVIDER": "fake", "EMBEDDER": "hash",
                                               "VISION_PROVIDER": "off", "DEMO_MODE": "true", "WATCHDOG_ENABLED": "false", "DOMAIN": "district", "EVIDENCE_DIR": str(Path(tmp) / "evidence")}
        prepare(db)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        log = open(Path(tmp) / "server.log", "w", encoding="utf-8")
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=BACKEND, env=dict(os.environ), stdout=log, stderr=log)

        def sql(q: str, *p) -> list[tuple]:
            con = sqlite3.connect(db)
            try:
                return con.execute(q, p).fetchall()
            finally:
                con.close()

        try:
            c = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60)
            for _ in range(120):
                try:
                    if c.get("/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.5)
            keys: dict[str, dict] = {}

            def who(officer: str) -> dict:
                if officer not in keys:
                    r = c.post("/api/auth/login", json={"officer_id": officer, "password": os.environ["OFFICER_PASSWORD"]})
                    keys[officer] = {"Authorization": f"Bearer {r.json()['token']}"}
                return keys[officer]

            citizen = {"Authorization": f"Bearer {c.post('/api/auth/citizen/demo').json()['token']}"}
            print(f"Server process {server.pid} is running.\n\n1. A citizen reports a water leakage")
            draft = None
            for text in (TEXT, "Nanded taluka, main road near the bus stand, since two days"):
                draft = c.post("/api/intake/draft", json={"session_id": "demo-ext07", "text": text, "language": "en", **({"draft_id": draft["draft_id"]} if draft else {})}, headers=citizen).json()
                if draft["ready_to_confirm"]:
                    break
            filed = c.post("/api/grievances", json={"draft_id": draft["draft_id"], "confirm": True}, headers=citizen).json()
            gid, proof = filed["grievance_id"], {"case_token": filed.get("case_token")}  # a complaint nobody has sorted yet is answered with its private code
            for _ in range(150):  # the checks run beside the answer
                first = c.get(f"/api/grievances/{gid}").json()
                if first["status"] != "SUBMITTED":
                    break
                time.sleep(0.2)
            if first["status"] != "ASSIGNED":  # without a model a person reads the complaint and chooses among the officers the server offers
                item = next(i for i in c.get("/api/review-queue", headers=who(BOSS)).json() if i["grievance_id"] == gid)
                people = c.get(f"/api/grievances/{gid}/assignees?category_id=C003", headers=who(BOSS)).json()["officers"]
                duty = next(o["officer_id"] for o in people if o.get("level", 1) == 1)
                c.post(f"/api/review/{item['id']}/decision", json={"decision": "approve", "category_id": "C003", "officer_id": duty, "note": "route checked"}, headers=who(BOSS))
                first = c.get(f"/api/grievances/{gid}").json()
            duty = first["officer_id"]
            view = lambda: c.get(f"/api/grievances/{gid}/escalation", headers=who(BOSS)).json()  # noqa: E731
            told = lambda: sql("SELECT recipient_ref, template, count(*) FROM outboxmessage WHERE grievance_id=? GROUP BY 1, 2 ORDER BY 1, 2", gid)  # noqa: E731
            tick = lambda hours=0: c.post("/api/admin/watchdog/tick", json={"advance_hours": hours} if hours else {}, headers=who(BOSS))  # noqa: E731
            ok("the complaint has a duty officer of level 1", first["status"] == "ASSIGNED" and view()["level"] == 1, f"{gid}, {duty}")
            ok("its original deadline comes from the active policy", view()["deadlines"][0]["kind"] == "original", india(first["due_at"]))

            tick()  # the regular pass that runs every few minutes
            ok("its first priority score is stored", len(view()["priority_history"]) == 1, view()["priority"]["score"])

            print("\n2. The officer reports the repair; the citizen has not said yes")
            c.post(f"/api/grievances/{gid}/closure-report", headers=who(duty), data={"officer_id": duty, "action_text": "Replaced the damaged pipe section and tested the pressure", "stages": "after"}, files=[("files", ("site.png", png(7), "image/png"))])
            for i in c.get("/api/review-queue?kind=closure", headers=who(BOSS)).json():
                if i["grievance_id"] == gid:
                    c.post(f"/api/review/{i['id']}/decision", json={"decision": "approve", "note": "report checked"}, headers=who(BOSS))
            now = c.get(f"/api/grievances/{gid}").json()
            ok("it waits for the citizen", now["status"] == "PROVISIONALLY_CLOSED", now["status"])

            print("\n3. The citizen disputes the repair")
            before = view()["priority"]
            dispute = lambda: c.post(f"/api/grievances/{gid}/dispute", json={**proof, "reason": "Water is still leaking at the same place"}, headers=citizen)  # noqa: E731
            r = dispute()
            again = c.get(f"/api/grievances/{gid}").json()
            one = view()
            ok("the same complaint is open again", r.status_code == 200 and again["status"] == "REOPENED" and again["grievance_id"] == gid, gid)
            ok("ownership went up one level, to the supervisor", one["level"] == 2 and one["officer_id"] != duty, f"{duty} -> {one['officer_id']}")
            ok("the priority was worked out again and rose", one["priority"]["score"] > before["score"], f"{before['score']} -> {one['priority']['score']} {one['priority']['level']}")
            ok("a new deadline, and the original one is still there", when(one["due_at"]) > when(first["submitted_at"]) and again["due_at"] == first["due_at"], india(one["due_at"]))
            ok("the supervisor and the citizen were told", any(one["officer_id"] in t[0] for t in told()) and any(t[0].startswith("citizen:") for t in told()))
            ok("a second dispute of the same repair changes nothing", dispute().status_code == 409 and view()["escalations"] == 1)

            print("\n4. The clock passes the supervisor's deadline")
            clock = when(tick().json()["clock"])
            tick((when(one["due_at"]) - clock).total_seconds() / 3600 + 0.1)
            two = view()
            ok("ownership went up once more, to the senior officer", two["level"] == 3 and two["officer_id"] not in (duty, one["officer_id"]), f"{one['officer_id']} -> {two['officer_id']}")
            ok("the priority rose again", two["priority"]["score"] > one["priority"]["score"], f"{one['priority']['score']} -> {two['priority']['score']} {two['priority']['level']}")
            ok("the senior officer has a deadline and a message", when(two["due_at"]) > when(one["due_at"]) and any(two["officer_id"] in t[0] for t in told()), india(two["due_at"]))
            tick()  # the ordinary reminders of the original deadline, each sent once
            sent = told()
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda _: tick(), range(4)))
            ok("four more passes at once: no second escalation, no second message", view()["escalations"] == two["escalations"] == 2 and told() == sent)

            print("\n5. The clock passes the senior officer's deadline")
            clock = when(tick().json()["clock"])
            tick((when(two["due_at"]) - clock).total_seconds() / 3600 + 0.1)
            end = view()
            ok("there is no higher level: human intervention is required", bool(end["human_intervention"]) and end["level"] == 3 and end["officer_id"] == two["officer_id"], end["authority"])
            ok("it is shown as critical", end["priority"]["priority"] == "CRITICAL" and any(x["grievance_id"] == gid and x["human_since"] for x in c.get("/api/escalations?bucket=human", headers=who(BOSS)).json()["cases"]), end["priority"]["score"])
            ok("the district authority was told once", sum(t[2] for t in told() if t[0].startswith("role:")) == 1)
            sent = told()
            tick(24)
            ok("a day later nothing is repeated", view()["events"] == end["events"] and [t for t in told() if t[0].startswith("role:")] == [t for t in sent if t[0].startswith("role:")])

            print("\n6. One complaint, one complete history")
            last = c.get(f"/api/grievances/{gid}").json()
            ok("number, submission and original deadline never changed", all(last[k] == first[k] for k in ("grievance_id", "submitted_at", "due_at")) and last["history"][:len(first["history"])] == first["history"])
            ok("three owners in order", [o["level"] for o in end["owners"]] == [1, 2, 3], " -> ".join(o["officer_id"] for o in end["owners"]))
            ok("every deadline is kept", len(end["deadlines"]) >= 3, ", ".join(f"{d['kind']} {india(d['due_at'])}" for d in end["deadlines"]))
            ok("every score is kept with its reason", all(p["reason"] and p["components"] and p["weights"] for p in end["priority_history"]), " -> ".join(str(p["score"]) for p in end["priority_history"]))
            ok("the citizen sees the stage and no figures about officers", last["stage"]["level"] == "authority" and "score" not in str(last["stage"]), ", ".join(t["what"] for t in last["stage"]["times"]))
            ok("the audit ledger is intact", c.get("/api/audit-logs/verify", headers=who(BOSS)).json()["ok"])
            print("\n   Timeline of", gid)
            for e in end["events"]:
                print(f"   {india(e['at'])}  {e['trigger']:<15} {e['outcome']:<19} level {e['from_level']} -> {e['to_level']}  {e['from_officer_id']} -> {e['to_officer_id']}")
            print(f"\nEXTENSION 07 DEMO: PASS ({passed} checks)")
        finally:
            server.terminate()
            server.wait(10)
            log.close()


if __name__ == "__main__":
    run()

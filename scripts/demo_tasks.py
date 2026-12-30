"""Extension 03, department tasks, dependencies and hand-off loops, against a real server process.

    backend/.venv/Scripts/python scripts/demo_tasks.py    # every step on a private database; ends PASS

The burst pipeline of the brief: Water Supply repairs it, Electricity inspects the streetlight at the same time, Public Works
repairs the road afterwards. No model is called and no message leaves the computer. Officers and citizens are made up."""
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from demo_policy import BACKEND, CASE, QUIET, prepare

TEXT = "The water pipeline burst and damaged the road. The streetlight beside it is not working."
WATER, LIGHT, ROAD = (f"{CASE}-T{n}" for n in (1, 2, 3))
BOSS, SENIOR = "D001-O1", "D020-O1"
passed = 0


def ok(what: str, true: bool, seen: object = "") -> None:
    global passed
    print(f"   {'PASS' if true else 'FAIL'}  {what}" + (f"  [{seen}]" if seen != "" else ""))
    if not true:
        raise SystemExit(f"\nEXTENSION 03 DEMO: FAIL at: {what}")
    passed += 1


def run() -> None:
    import httpx

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "tasks_demo.db"
        os.environ |= {k: "" for k in QUIET} | {"OFFICER_PASSWORD": secrets.token_urlsafe(16), "HMAC_SECRET": secrets.token_hex(16), "LLM_PROVIDER": "fake", "EMBEDDER": "hash",
                                               "VISION_PROVIDER": "off", "DEMO_MODE": "false", "WATCHDOG_ENABLED": "false", "DOMAIN": "district"}
        prepare(db)
        with sqlite3.connect(db) as con:
            con.execute("UPDATE grievance SET category_id='C003', department_id='D002', officer_id='D002-O2', description=?, description_redacted=?, english_text=?, summary_en=?", (TEXT,) * 4)
        con.close()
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

            board = lambda: {t["id"]: t for t in c.get(f"/api/grievances/{CASE}/tasks", headers=who(BOSS)).json()["tasks"]}  # noqa: E731
            state = lambda: [t["status"] for t in board().values()]  # noqa: E731
            mails = lambda template, to: sql("SELECT count(*) FROM outboxmessage WHERE template=? AND recipient_ref=?", template, f"officer:{to}")[0][0]  # noqa: E731

            def act(tid: str, what: str, officer: str, request_id: str | None = None, version: int | None = None, **body) -> httpx.Response:
                return c.post(f"/api/tasks/{tid}/{what}", headers=who(officer), json={"request_id": request_id or uuid4().hex, "version": version or board()[tid]["version"], **body})

            before = c.get(f"/api/grievances/{CASE}").json()
            print(f"Server process {server.pid} is running.\n\n1. The system suggests departments; a supervisor decides")
            s = c.get(f"/api/grievances/{CASE}/tasks/suggestion", headers=who(BOSS)).json()
            ok("three departments, with their relevance, as a recommendation", len(s["departments"]) == 3 and "recommend" in s["label"].lower(), ", ".join(f"{d['department_name']} {d['score']:.0%}" for d in s["departments"]))
            ok("the road is suggested after the pipeline", next(d for d in s["departments"] if d["category_id"] == "C001")["after"] == ["C003"])
            ok("nothing was created by itself", board() == {})
            item = lambda key, cat, text, *after: {"key": key, "category_id": cat, "description": text, "after": list(after)}  # noqa: E731
            plan = lambda items, officer=BOSS, **kw: c.post(f"/api/grievances/{CASE}/tasks", json={"request_id": uuid4().hex, "tasks": items, **kw}, headers=who(officer))  # noqa: E731
            r = plan([item("a", "C003", "Repair the pipeline", "b"), item("b", "C001", "Repair the road", "a")])
            ok("a plan in which two tasks wait for each other is refused", r.status_code == 422 and board() == {}, r.json()["detail"]["message"])
            ok("an ordinary officer cannot plan", plan([item("a", "C003", "Repair the pipeline")], "D002-O2").status_code == 403)
            r = plan([item("w", "C003", "Repair the burst pipeline"), item("l", "C009", "Inspect the streetlight"), item("r", "C001", "Repair the damaged road", "w")])
            ok("one complaint, three tasks", r.status_code == 201 and sql("SELECT count(*) FROM grievance")[0][0] == 1, ", ".join(board()))

            print("\n2. Side by side, and one after another")
            ok("water and streetlight can start at once, the road waits", state() == ["READY", "READY", "BLOCKED"], " / ".join(state()))
            ok("the blocked task names what it waits for", [w["department_name"]["en"] for w in board()[ROAD]["waiting_for"]] == ["Water Supply Department"])
            road_officer = board()[ROAD]["officer_id"]
            r = act(ROAD, "status", road_officer, status="IN_PROGRESS")
            ok("the road cannot be started early", r.status_code == 409, r.json()["detail"]["message"])

            print("\n3. The case cannot close early")
            r = c.post(f"/api/grievances/{CASE}/closure-report", headers=who("D002-O2"), data={"officer_id": "D002-O2", "action_text": "Pipeline repaired and tested"})
            ok("the closure report is refused", r.status_code == 409, r.json()["detail"]["message"] if isinstance(r.json()["detail"], dict) else r.json()["detail"])

            print("\n4. The pipeline is repaired, the road becomes ready by itself")
            act(WATER, "status", "D002-O2", status="IN_PROGRESS")
            ok("completed", act(WATER, "status", "D002-O2", status="COMPLETED", note="Pipe replaced, pressure tested for one hour").status_code == 200)
            ok("the road is ready", board()[ROAD]["status"] == "READY")
            ok("its officer was told once", mails("task_ready", road_officer) == 1, road_officer)

            print("\n5. The streetlight goes back and forth")
            home, first = board()[LIGHT]["department_id"], board()[LIGHT]["officer_id"]
            r = act(LIGHT, "transfer", BOSS, to_department_id="D001", reason="The pole stands in the road work")
            ok("the first hand-over is allowed", r.json()["outcome"] == "moved")
            act(LIGHT, "progress", board()[LIGHT]["officer_id"], finding="cause",
                note="Opened the pole: the cable under the road is intact, the lamp driver has failed")
            r = act(LIGHT, "transfer", BOSS, to_department_id=home, reason="The lamp itself is faulty")
            ok("back again with a new finding is no loop", r.json()["outcome"] == "moved")
            empty = "In view of the circumstances explained above it is submitted that suitable action may kindly be taken by the office concerned at the earliest"
            r = act(LIGHT, "progress", first, finding="condition", note=empty)
            ok("a long note that reports nothing is kept but does not count", r.json()["outcome"] == "noted")
            v, same = board()[LIGHT]["version"], uuid4().hex
            with ThreadPoolExecutor(4) as pool:
                out = list(pool.map(lambda _: act(LIGHT, "transfer", BOSS, same, v, to_department_id="D001", reason="Please take it"), range(4)))
            ok("sent back again without anything new: stopped", {r.json().get("outcome") for r in out} == {"escalated"} and board()[LIGHT]["status"] == "ESCALATED", board()[LIGHT]["escalation_reason"])
            ok("the same request sent four times at once counted once", len(board()[LIGHT]["transfers"]) == 3 and sql("SELECT count(*) FROM alert WHERE kind='task_loop'")[0][0] == 1)
            ok("the senior officer was told once", mails("task_loop", SENIOR) == 1, SENIOR)
            r = act(LIGHT, "transfer", BOSS, to_department_id="D008", reason="Somebody else then")
            ok("nobody can hand it on now", r.status_code == 409, r.json()["detail"]["message"])
            ok("another supervisor cannot decide", act(LIGHT, "resolve", BOSS, department_id=home, note="Electricity does it").status_code == 403)
            ok("the senior officer decides", act(LIGHT, "resolve", SENIOR, department_id=home, officer_id=first, note="Electricity replaces the lamp driver").json()["outcome"] == "decided")

            print("\n6. Everything finished: the usual closure takes over")
            for tid in (LIGHT, ROAD):
                officer = board()[tid]["officer_id"]
                act(tid, "status", officer, status="IN_PROGRESS")
                ok(f"{tid} completed", act(tid, "status", officer, status="COMPLETED", note="Work finished and checked on the spot").status_code == 200)
            ok("the case itself is still open", c.get(f"/api/grievances/{CASE}").json()["status"] in ("ASSIGNED", "IN_PROGRESS"))
            r = c.post(f"/api/grievances/{CASE}/closure-report", headers=who("D002-O2"), data={"officer_id": "D002-O2", "action_text": "Pipeline repaired and tested, road and light done"})
            ok("now the closure report is accepted", r.status_code == 200, r.json().get("outcome"))
            after = c.get(f"/api/grievances/{CASE}").json()
            ok("number, submission and original deadline never changed", all(after[k] == before[k] for k in ("grievance_id", "submitted_at", "due_at")) and after["history"][:2] == before["history"])
            ok("the audit ledger is intact", c.get("/api/audit-logs/verify", headers=who(BOSS)).json()["ok"])
            print(f"\nEXTENSION 03 DEMO: PASS ({passed} checks)")
        finally:
            server.terminate()
            server.wait(10)
            log.close()


if __name__ == "__main__":
    run()

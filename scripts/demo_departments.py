"""Departments instead of officers, against a real server process: a complaint goes straight to a department, which accepts or transfers it.

    backend/.venv/Scripts/python scripts/demo_departments.py               # every step on a private database; ends PASS
    backend/.venv/Scripts/python scripts/demo_departments.py --keep 8010   # afterwards the server stays, to look at it in the website
        # (VITE_API_BASE=http://localhost:8010; every login has the password in OFFICER_PASSWORD, which must be set then)

No model is called: a stand-in with fixed answers takes the place of the AI. No message leaves the computer, the citizens are made up."""
import argparse
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from demo_policy import BACKEND, QUIET

PHONE, BOSS = "9876500001", "SUPERVISOR"
passed = 0


def ok(what: str, true: bool, seen: object = "") -> None:
    global passed
    print(f"   {'PASS' if true else 'FAIL'}  {what}" + (f"  [{seen}]" if seen != "" else ""), flush=True)
    if not true:
        raise SystemExit(f"\nDEMO: FAIL at: {what}")
    passed += 1


WORDS = (("follows me", "C017"), ("flood", "C027"), ("pothole", "C001"), ("pipe", "C003"))  # what the stand-in for the AI recognises


def server_app():
    """The usual server with the stand-in instead of a model (started by run() in its own process)."""
    sys.path.insert(0, str(BACKEND))
    from app.config import get_settings
    from app.domain.loader import load_domain
    from app.llm.fake import FakeLLM
    from app.llm.schemas import AuditLLM, ClosureConsistencyLLM, IntakeDraftLLM
    from app.main import create_app

    domain = load_domain("district", get_settings().repo_root)
    known = lambda text: next((c for w, c in WORDS if w in text), None)  # noqa: E731

    def read(system: str, user: str) -> IntakeDraftLLM:
        c = known(user)
        return IntakeDraftLLM(category_id=c, description=user, taluka="Loha" if "Loha" in user else "Nanded" if "Nanded" in user else None, language="en",
                              confidence=0.93 if c else 0.2, summary_en=domain.categories[c].subcategory if c else "unclear problem", sentiment="frustrated")

    def audit(system: str, user: str) -> AuditLLM:
        c = domain.categories[known(user) or "C001"]
        return AuditLLM(category_id=c.category_id, department_id=c.responsible_department_id, priority=c.default_priority.value, sensitive=c.sensitive, confidence=0.95, reasoning_summary="fits the text")

    return create_app(get_settings(), seed=True, llm=FakeLLM({IntakeDraftLLM: read, AuditLLM: audit, ClosureConsistencyLLM: [
        ClosureConsistencyLLM(addresses_complaint=True, paperwork_only=False, confidence=0.9, reasoning_summary="the repair fits the complaint")]}))


@contextmanager
def served(keep: int | None):
    """A server process on a private database: its client, a way to read the database, the logins and the process."""
    import httpx

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "departments_demo.db"
        password = os.environ.get("OFFICER_PASSWORD") if keep else secrets.token_urlsafe(16)
        if not password:
            raise SystemExit("set OFFICER_PASSWORD first")
        os.environ |= {k: "" for k in QUIET} | {
            "OFFICER_PASSWORD": password, "HMAC_SECRET": secrets.token_hex(16), "LLM_PROVIDER": "fake", "EMBEDDER": "hash", "VISION_PROVIDER": "off", "DEMO_MODE": "true",
            "WATCHDOG_ENABLED": "false", "DOMAIN": "district", "REDIS_URL": "", "DATABASE_URL": f"sqlite:///{db.as_posix()}"}
        port = keep
        if not port:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
        log = open(Path(tmp) / "server.log", "w", encoding="utf-8")
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "demo_departments:server_app", "--factory", "--app-dir", str(Path(__file__).parent), "--port", str(port)], cwd=BACKEND, env=dict(os.environ), stdout=log, stderr=log)

        def sql(q: str, *p) -> list[tuple]:
            con = sqlite3.connect(db)
            try:
                return con.execute(q, p).fetchall()
            finally:
                con.close()

        try:
            c = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60)
            for _ in range(240):
                try:
                    if c.get("/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.5)
            subprocess.run([sys.executable, "-m", "app.set_password", "--all"], cwd=BACKEND, env=dict(os.environ), check=True, stdout=log, stderr=log)
            keys: dict[str, dict] = {}

            def who(account: str) -> dict:
                if account not in keys:
                    r = c.post("/api/auth/login", json={"officer_id": account, "password": password})
                    keys[account] = {"Authorization": f"Bearer {r.json()['token']}"}
                return keys[account]

            yield c, sql, who, server, port
        except (Exception, SystemExit):
            log.flush()
            print("\n".join(Path(log.name).read_text(encoding="utf-8", errors="replace").splitlines()[-15:]))
            raise
        finally:
            server.terminate()
            server.wait(10)
            log.close()


def run(keep: int | None) -> None:
    with served(keep) as (c, sql, who, server, port):
        citizen = {"Authorization": f"Bearer {c.post('/api/auth/citizen/demo').json()['token']}"}
        case = lambda gid, by=BOSS: c.get(f"/api/grievances/{gid}", headers=who(by)).json()  # noqa: E731
        public = lambda gid: c.get(f"/api/grievances/{gid}").json()  # noqa: E731

        codes: dict[str, str | None] = {}  # the private code of a case that is linked to no phone number

        def file(text: str, place: str) -> dict:
            """The complaint of a citizen, from the conversation to the department or the supervisor."""
            session, draft = uuid4().hex, None
            for said in (text, place):
                draft = c.post("/api/intake/draft", json={"session_id": session, "text": said, "language": "en", **({"draft_id": draft["draft_id"]} if draft else {})}).json()
            begun = time.perf_counter()
            r = c.post("/api/grievances", json={"draft_id": draft["draft_id"], "confirm": True, "phone": PHONE, "allow_unverified_location": True}, headers=citizen)
            ok("the citizen has the number at once", r.status_code == 201, f"{r.json().get('grievance_id')} after {time.perf_counter() - begun:.2f} s")
            gid = r.json()["grievance_id"]
            codes[gid] = r.json().get("case_token")
            for _ in range(300):
                if sql("SELECT count(*) FROM processingtask WHERE grievance_id=? AND kind='assignment' AND state='done'", gid)[0][0]:
                    break
                time.sleep(0.2)
            return case(gid)

        print(f"Server process {server.pid} is running on port {port}.\n\n1. The accounts")
        accounts = c.get("/api/accounts").json()
        ok("one login for the supervisor and one for each department", len(accounts) == 21 and [a["login_id"] for a in accounts[:2]] == ["D001", "D002"], f"{accounts[0]['login_id']} {accounts[0]['name']}, {accounts[1]['login_id']} {accounts[1]['name']}")

        print("\n2. A complaint goes straight to the department with the highest score")
        g = file("There is a big pothole on the road near the bus stand and vehicles slip", "Loha")
        gid, first, due = g["grievance_id"], g["department_id"], g["due_at"]
        ok("sent without a person in between", g["status"] == "ASSIGNED" and g["handover"]["waiting"], g["department_name"]["en"])
        ok("the best three are kept with score and reasons, as a recommendation", 1 <= len(g["handover"]["ranking"]) <= 3 and all(x["reasons"] for x in g["handover"]["ranking"]), ", ".join(f"{x['department_name']} {x['score']:.0f}" for x in g["handover"]["ranking"]))
        ok("another department does not see the case", c.get(f"/api/grievances/{gid}", headers=who("D007")).json().get("description", "") != g["description"])

        print("\n3. It belongs somewhere else: the department transfers it")
        r = c.post(f"/api/grievances/{gid}/transfer", headers=who(first), json={"department_id": "D002", "category_id": "C003", "reason": "A leaking pipe under the road is the cause"})
        ok("transferred without asking the supervisor", r.json().get("state") == "done", r.json())
        g = case(gid)
        ok("same number, same submission and same deadline", g["department_id"] == "D002" and g["due_at"] == due, due[:10])
        seen = public(gid)
        ok("the citizen sees where it is, without the internal reason", seen["department_name"]["en"].startswith("Water") and "leaking pipe" not in str(seen))
        r = c.post(f"/api/grievances/{gid}/transfer", headers=who("D002"), json={"department_id": first, "category_id": "C001", "reason": "The road surface is the problem"})
        ok("sending it back needs the supervisor", r.json().get("state") == "asked", r.json().get("why"))
        r = c.patch(f"/api/grievances/{gid}/assign", headers=who(BOSS), json={"department_id": "D002", "category_id": "C003", "note": "The pipe comes first"})
        ok("the supervisor decides", r.status_code == 200 and case(gid)["handover"]["final"], case(gid)["department_name"]["en"])
        ok("then it can only be accepted", c.post(f"/api/grievances/{gid}/transfer", headers=who("D002"), json={"department_id": "D005", "category_id": "C009", "reason": "Somebody else then"}).status_code == 409)

        print("\n4. Accept, repair, and the citizen decides")
        with ThreadPoolExecutor(4) as pool:
            out = list(pool.map(lambda _: c.post(f"/api/grievances/{gid}/accept", headers=who("D002"), json={}).status_code, range(4)))
        ok("accepted once, however often it is pressed", case(gid)["status"] == "IN_PROGRESS" and sql("SELECT count(*) FROM statusevent WHERE grievance_id=? AND to_status='IN_PROGRESS'", gid)[0][0] == 1, out)
        r = c.post(f"/api/grievances/{gid}/closure-report", headers=who("D002"), data={"officer_id": "D002", "action_text": "The leaking pipe was replaced and the road above it was filled and rolled"},
                   files=[("files", ("site.png", _photo(), "image/png"))])
        ok("the department reports the repair", r.status_code == 200, r.json().get("outcome"))
        if r.json()["outcome"] != "provisionally_closed":
            r = c.post(f"/api/grievances/{gid}/verification/decision", headers=who(BOSS), json={"decision": "approve", "note": "Seen the photo and the place"})
            print(f"         the supervisor looked at it first: {r.status_code}")
        else:
            r = c.post(f"/api/grievances/{gid}/confirm", json={"feedback": "Fixed"}, headers=citizen)
            ok("the citizen confirms", r.json().get("status") == "CLOSED")
        ok("the case is closed", case(gid)["status"] == "CLOSED")

        print("\n5. Nobody clearly owns it: Uncategorised Complaints")
        g = file("Something strange and loud happens there at night and nobody knows whom to ask", "Nanded")
        gid = g["grievance_id"]
        rows = {x["grievance_id"]: x for x in c.get("/api/unidentified", headers=who(BOSS)).json()}
        ok("it waits for the supervisor, and is neither rejected nor given to anybody", gid in rows and g["status"] == "HUMAN_REVIEW" and not g["officer_id"], rows.get(gid, {}).get("cause"))
        ok("with the time left of the 24 hours", bool(rows[gid]["first_response"]["due_at"]), rows[gid]["first_response"]["due_at"][:16])
        ok("a department cannot open this list", c.get("/api/unidentified", headers=who("D001")).status_code == 403)
        r = c.post(f"/api/grievances/{gid}/assessments", headers=who(BOSS), json={"department_ids": ["D001", "D005"], "question": "Is this your work?"})
        ok("two departments are asked at the same time", r.status_code == 200, r.status_code)
        with ThreadPoolExecutor(2) as pool:
            out = list(pool.map(lambda x: c.post(f"/api/grievances/{gid}/assessments/answer", headers=who(x[0]), json=x[1]).status_code, [
                ("D001", {"verdict": "part", "finding": "A loose cover on our road rattles", "evidence": "Site visit", "action": "Fix the cover", "after": ["D005"]}),
                ("D005", {"verdict": "owner", "finding": "The transformer is overloaded", "evidence": "Load reading", "action": "Replace it", "after": []})]))
        found = next(x for x in c.get("/api/unidentified", headers=who(BOSS)).json() if x["grievance_id"] == gid)["assessments"]
        ok("both answers stand, neither overwrote the other", out == [200, 200] and {a["verdict"] for a in found["asked"]} == {"owner", "part"})
        ok("one owner and one helper are recommended", found["recommended"]["primary"] == "D005" and found["recommended"]["secondary"] == ["D001"], found["recommended"]["reason"])
        r = c.post(f"/api/grievances/{gid}/ask-citizen", headers=who(BOSS), json={"question": "Is it near the transformer?"})
        asked = public(gid)["asked_by_department"]
        ok("the citizen is asked for a detail and sees the question", r.status_code == 200 and len(asked) == 1 and not asked[0]["answered"])
        ok("nobody else can answer", c.post(f"/api/grievances/{gid}/ask-citizen/{asked[0]['id']}/answer", json={"answer": "No"}, headers=citizen).status_code == 403)
        r = c.post(f"/api/grievances/{gid}/ask-citizen/{asked[0]['id']}/answer", json={"answer": "Yes, right beside it", "case_token": codes[gid]})
        ok("the answer is not shown on the public page", r.status_code == 200 and "right beside" not in str(public(gid)), r.text[:150])
        r = c.patch(f"/api/grievances/{gid}/assign", headers=who(BOSS), json={
            "department_id": "D005", "category_id": "C009", "note": "Electricity owns the transformer",
            "secondary": [{"category_id": "C001", "department_id": "D001", "description": "Fix the loose cover on the road", "after_primary": True}]})
        ok("the supervisor names the owner and the helper", r.status_code == 200, r.text[:120] if r.status_code != 200 else "")
        board = c.get(f"/api/grievances/{gid}/tasks", headers=who(BOSS)).json()["tasks"]
        ok("one complaint with two linked tasks, the second waits for the first", len(board) == 2 and [t["status"] for t in board][1] == "BLOCKED", ", ".join(t["id"] for t in board))
        ok("the decision is kept for learning", sql("SELECT count(*) FROM routingdecision WHERE grievance_id=?", gid)[0][0] == 1)

        print("\n6. A women's-safety complaint stays confidential")
        g = file("A man follows me and harasses me every evening on my way home, women's safety", "Nanded")
        ok("sent straight to the protected department", g["sensitive"] and bool(g["officer_id"]), g["department_name"]["en"])
        ok("no other department reads it", "harasses" not in c.get(f"/api/grievances/{g['grievance_id']}", headers=who("D001")).text)
        r = c.post(f"/api/grievances/{g['grievance_id']}/transfer", headers=who(g["officer_id"]), json={"department_id": "D001", "category_id": "C001", "reason": "Not ours at all"})
        ok("a transfer needs the supervisor", r.json().get("state") == "asked", r.json().get("why"))
        ok("the audit ledger is intact", c.get("/api/audit-logs/verify", headers=who(BOSS)).json()["ok"])
        print(f"\nDEPARTMENTS DEMO: PASS ({passed} checks)", flush=True)
        if keep:
            file("The water pipe is leaking and there is no water in our street", "Loha")
            file("Something odd is lying near the old building and it worries us", "Loha")
            print(f"The server stays on port {port} until this program is stopped.", flush=True)
            server.wait()


def _photo() -> bytes:
    from demo import png

    return png(3)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, metavar="PORT")
    run(ap.parse_args().keep)

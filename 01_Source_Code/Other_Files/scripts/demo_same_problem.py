"""Fifty citizens and one flood, against a real server process: one case, one number, and only the first citizen approves.

    backend/.venv/Scripts/python scripts/demo_same_problem.py               # every step on a private database; ends PASS
    backend/.venv/Scripts/python scripts/demo_same_problem.py --keep 8010   # afterwards the server stays, to look at it in the website
        # (VITE_API_BASE=http://localhost:8010; every login has the password in OFFICER_PASSWORD, which must be set then)

No model is called: a stand-in with fixed answers takes the place of the AI. No message leaves the computer, the citizens are made up."""
import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import demo_departments as base
from demo_departments import BOSS, ok, served

TEXT = "The street is flooded after the rain near the bus stand in Loha"
SPOT = {"lat": 18.9560, "lon": 77.1190}
LANGS = ("en", "hi", "mr")


def run(keep: int | None) -> None:
    with served(keep) as (c, sql, who, server, port):
        phone = lambda n: f"98765{n:05d}"  # noqa: E731
        public = lambda gid: c.get(f"/api/grievances/{gid}").json()  # noqa: E731
        cases = lambda: sql("SELECT count(*) FROM grievance")[0][0]  # noqa: E731

        def draft(n: int, text: str = TEXT, **more) -> dict:
            s = uuid4().hex
            d = c.post("/api/intake/draft", json={"session_id": s, "text": text, "language": "en", **SPOT, **more}).json()
            return {"session_id": s, "draft_id": d["draft_id"], "phone": phone(n), "language": LANGS[n % 3]}

        print(f"Server process {server.pid} is running on port {port}.\n\n1. One citizen reports the flood")
        empty, me = cases(), draft(0)
        ok("no case to join yet", c.post("/api/intake/same", json=me | {"language": "en"}).json()["match"] is None)
        r = c.post("/api/grievances", json={"draft_id": me["draft_id"], "confirm": True, "phone": phone(0), "allow_unverified_location": True})
        gid = r.json()["grievance_id"]
        for _ in range(300):
            if sql("SELECT count(*) FROM processingtask WHERE grievance_id=? AND kind='assignment' AND state='done'", gid)[0][0]:
                break
            time.sleep(0.2)
        first = c.get(f"/api/grievances/{gid}", headers=who(BOSS)).json()
        dept, due = first["officer_id"], first["due_at"]
        ok("one person reported this", first["people"] == 1 and bool(dept), f"{gid}, {first['department_name']['en']}, due {due[:10]}")

        print("\n2. The same citizen reports it again")
        for _ in range(3):
            again = draft(0)
            m = c.post("/api/intake/same", json=again | {"language": "en"}).json()["match"]
            c.post(f"/api/grievances/{gid}/updates", json={"kind": "details", "text": "The water is still there", "phone": phone(0), "language": "en"})
        ok("their own case is shown", m["kind"] == "mine" and m["grievance_id"] == gid, m["text"])
        ok("no second case and still one person", cases() == empty + 1 and public(gid)["people"] == 1)

        print("\n3. Forty-nine others report it, forty-six of them join with one tap")
        with ThreadPoolExecutor(8) as pool:
            drafts = list(pool.map(draft, range(1, 50)))
        m = c.post("/api/intake/same", json=drafts[0] | {"language": "en"}).json()["match"]
        ok("the case is offered, without a word of the first citizen", m["kind"] == "area" and m["grievance_id"] == gid and m["choices"] == ["same", "help", "different"], m["text"])
        begun = time.perf_counter()
        with ThreadPoolExecutor(16) as pool:
            out = list(pool.map(lambda d: c.post(f"/api/grievances/{gid}/join", json=d).status_code, drafts[:46]))
        ok("all of them at the same moment", set(out) == {201}, f"{time.perf_counter() - begun:.1f} s")
        ok("joining twice counts once", not c.post(f"/api/grievances/{gid}/join", json=drafts[0]).json()["joined"] and public(gid)["people"] == 47, f"{public(gid)['people']} people")
        ok("still one case, with the same deadline", cases() == empty + 1 and public(gid)["due_at"] == due)
        rows = str([sql(f"SELECT * FROM {t}") for t in ("casefollower", "grievance", "draft")])
        ok("no position and no phone number is stored", not any(x in rows for x in ("18.956", "77.119", *(phone(n) for n in range(50)))))
        ok("the supervisor was told that many people report it", sql("SELECT count(*) FROM alert WHERE grievance_id=? AND kind='area_incident'", gid)[0][0] == 1,
           sql("SELECT message FROM alert WHERE grievance_id=? AND kind='area_incident'", gid)[0][0])

        print("\n4. Three of them need help themselves")
        own = [c.post(f"/api/grievances/{gid}/help", json=d).json() for d in drafts[46:]]
        ids = {x["grievance_id"] for x in own}
        ok("three urgent cases of their own beside the main case", len(ids) == 3 and gid not in ids and all("112" in x["banner"] and "108" in x["banner"] for x in own), ", ".join(sorted(ids)))
        queue = c.get("/api/grievances?sort=people", headers=who(BOSS)).json()
        ok("they stand at the top of the list, above the case with the most people", {x["grievance_id"] for x in queue[:3]} == ids and queue[3]["grievance_id"] == gid)
        ok("50 people reported this", public(gid)["people"] == 50)

        print("\n5. The supervisor makes it an area incident")
        r = c.post("/api/area-incidents", headers=who(dept), json={"grievance_id": gid, "title": "Flood in Loha", "radius_m": 1500})
        ok("a department cannot", r.status_code == 403)
        r = c.post("/api/area-incidents", headers=who(BOSS), json={"grievance_id": gid, "title": "Flood in Loha", "radius_m": 1500})
        near = c.post("/api/area-incidents/near", json={**SPOT, "language": "mr"}).json()
        ok("people nearby see it on the home page", r.status_code == 201 and [x["grievance_id"] for x in near] == [gid], near and near[0]["people_text"])
        ok("people far away do not", c.post("/api/area-incidents/near", json={"lat": 19.75, "lon": 77.95, "language": "en"}).json() == [])

        print("\n6. The department reports the work, and only the first citizen approves")
        c.post(f"/api/grievances/{gid}/accept", headers=who(dept), json={})
        r = c.post(f"/api/grievances/{gid}/closure-report", headers=who(dept), data={"officer_id": dept, "action_text": "The flooded street was pumped dry and the drain beside it was opened"},
                   files=[("files", ("site.png", base._photo(), "image/png"))])
        if r.json().get("outcome") != "provisionally_closed":
            r = c.post(f"/api/grievances/{gid}/verification/decision", headers=who(BOSS), json={"decision": "approve", "note": "Seen the photo and the place"})
        ok("the work is reported", public(gid)["status"] == "PROVISIONALLY_CLOSED", r.text[:160] if public(gid)["status"] != "PROVISIONALLY_CLOSED" else "")
        r = c.post(f"/api/grievances/{gid}/confirm", json={"phone": phone(5), "feedback": "Fine"})
        ok("a follower's approval is refused", r.status_code == 403 and r.json()["detail"]["code"] == "first_citizen_only", r.json()["detail"]["message"])
        ok("and changed nothing", public(gid)["status"] == "PROVISIONALLY_CLOSED")
        r = c.post(f"/api/grievances/{gid}/confirm", json={"phone": phone(0), "feedback": "Dry again"})
        ok("the first citizen approves", r.status_code == 200 and public(gid)["status"] == "CLOSED")
        told = dict(sql("SELECT recipient_ref, count(*) FROM outboxmessage WHERE grievance_id=? AND template IN ('citizen_closed', 'follower_closed') GROUP BY recipient_ref", gid))
        ok("all 50 are told once", len(told) == 50 and set(told.values()) == {1}, len(told))
        ok("the three who need help keep their open cases", all(public(x)["status"] != "CLOSED" for x in ids))
        ok("the audit ledger is intact", c.get("/api/audit-logs/verify", headers=who(BOSS)).json()["ok"])
        print(f"\nSAME PROBLEM DEMO: PASS ({base.passed} checks)", flush=True)
        if keep:
            for n, text in ((60, "A big pothole on the main road of Loha"), (61, "The water pipe is leaking in our street in Loha")):
                d = draft(n, text)
                g = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": phone(n), "allow_unverified_location": True}).json()["grievance_id"]
                time.sleep(2)
                for k in range(3):
                    c.post(f"/api/grievances/{g}/join", json={"phone": phone(70 + k + n), "language": "en"})
                c.post(f"/api/grievances/{g}/updates", json={"kind": "urgent", "reason": "worse", "text": "It got much worse since yesterday", "phone": phone(n), "language": "en"})
            print(f"The server stays on port {port} until this program is stopped.", flush=True)
            server.wait()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, metavar="PORT")
    run(ap.parse_args().keep)

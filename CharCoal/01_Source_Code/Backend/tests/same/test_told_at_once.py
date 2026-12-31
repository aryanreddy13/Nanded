"""A citizen's new words reach the department within seconds, and one slow answer of the AI holds nobody else up."""
import threading

import pytest
from fastapi.testclient import TestClient

from tests.auth import ANON, auth
from tests.same.helpers import FIRST, audits, portal, post, reads, send


def news(c, who, after=0):
    return c.get("/api/officers/me/tasks", params={"after": after}, headers=auth(who)).json()


@pytest.fixture
def ctx(tmp_path):
    app = portal(tmp_path, reads("C001", text="Potholes on the main road of Loha"), audits())
    with TestClient(app, headers=auth("SUPERVISOR")) as c:
        yield c, app


@pytest.mark.parametrize("what, body, kind", [
    ("updates", {"kind": "details", "text": "It is deeper now"}, "citizen_update"),
    ("updates", {"kind": "urgent", "reason": "worse", "text": "It is twice as big"}, "citizen_urgent"),
    ("remind", {}, "citizen_reminder"),
])
def test_the_department_of_the_case_is_told_of_what_the_citizen_does_and_nobody_else(ctx, what, body, kind):
    c, _ = ctx
    gid = send(c).json()["grievance_id"]
    before = news(c, "D001")["latest"]
    assert post(c, gid, what, phone=FIRST, **body).status_code in (200, 201)
    told = news(c, "D001", before)
    assert [(t["kind"], t["grievance_id"]) for t in told["tasks"]] == [(kind, gid)]
    assert news(c, "D001", told["latest"])["tasks"] == []  # once
    assert news(c, "D002")["tasks"] == []


def test_the_server_answers_others_while_the_ai_reads_a_complaint(tmp_path):
    client, answered = {}, []

    def slow(system, user):
        other = threading.Thread(target=lambda: answered.append(client["c"].get("/health").status_code), daemon=True)
        other.start()
        other.join(5)
        held.append(other.is_alive())
        return reads("C001", text="Potholes on the main road of Loha")(system, user)

    held = []
    with TestClient(portal(tmp_path, slow, audits())) as c:
        client["c"] = c
        assert c.post("/api/intake/draft", json={"session_id": "s", "text": "Potholes on the main road of Loha"}, headers=ANON).status_code == 200
        assert held == [False] and answered == [200]
        sid = c.post("/api/ivr/missed-call", json={"phone": FIRST}, headers=ANON).json()["session_id"]
        assert c.post(f"/api/ivr/callback/{sid}/turn", data={"text": "Potholes on the main road of Loha again"}, headers=ANON).status_code == 200
        assert held == [False, False] and answered == [200, 200]

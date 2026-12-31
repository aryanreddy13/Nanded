"""The voice agent reads out a case about the same problem before it submits a complaint."""
from pathlib import Path

import httpx
from sqlmodel import Session, select

from app.db.models import CaseFollower, Grievance
from voice_integration.same import number_in
from voice_integration.tests.test_voice_integration import HEADERS, _run_with_backend

TEXT = "No drinking water for three days in Mukhed"


async def tell(client, call, text, **more):
    r = await client.post("/voice/draft", headers=HEADERS, json={"interaction_id": call, "complaint_ref": "c1", "text": text, "language": "en", **more})
    assert r.status_code == 200, r.text
    return r.json()


async def submit(client, call):
    r = await client.post("/voice/submit", headers=HEADERS, json={"interaction_id": call, "complaint_ref": "c1", "confirm": True})
    assert r.status_code == 200, r.text
    return r.json()


def cases(backend):
    with Session(backend.state.engine) as s:
        return s.exec(select(Grievance).order_by(Grievance.id)).all(), s.exec(select(CaseFollower)).all()


def run(tmp_path: Path, talk):
    async def check(client: httpx.AsyncClient, backend):
        await tell(client, "first", TEXT)
        await talk(client, backend, (await submit(client, "first"))["grievance_id"])
    _run_with_backend(tmp_path, check)


def test_same_joins_with_the_callers_number(tmp_path):
    async def talk(client, backend, gid):
        n = len(cases(backend)[0])
        asked = await tell(client, "call2", TEXT, user_identifier="+919876500002")
        assert asked["ready_to_confirm"] is False and asked["same_case"]["grievance_id"] == gid
        assert "reported this" in asked["reply_text"] and "Say same, I need help, or different" in asked["reply_text"]
        done = await tell(client, "call2", "same", user_identifier="+919876500002")
        assert done["registered"] == {"grievance_id": gid, "status": done["registered"]["status"], "joined": True}
        rows, followers = cases(backend)
        assert len(rows) == n and len(followers) == 1 and "9876500002" not in str(followers)
        assert (await submit(client, "call2"))["grievance_id"] == gid  # an agent that submits all the same makes no second case
        assert len(cases(backend)[0]) == n
    run(tmp_path, talk)


def test_a_call_without_a_number_is_asked_for_one(tmp_path):
    async def talk(client, backend, gid):
        await tell(client, "call2", TEXT)
        asked = await tell(client, "call2", "same")
        assert "ten-digit mobile number" in asked["reply_text"] and not cases(backend)[1]
        assert (await tell(client, "call2", "98765 00002"))["registered"]["grievance_id"] == gid
        assert len(cases(backend)[1]) == 1
    run(tmp_path, talk)


def test_help_needs_no_number_and_different_is_registered(tmp_path):
    async def talk(client, backend, gid):
        await tell(client, "call2", TEXT)
        helped = await tell(client, "call2", "I need help")
        own = next(g for g in cases(backend)[0] if g.id == helped["registered"]["grievance_id"])
        assert (own.main_case_id, own.link_kind, own.emergency) == (gid, "help", True) and helped["emergency"] and "112" in helped["reply_text"]
        await tell(client, "call3", TEXT)
        apart = await tell(client, "call3", "it is different")
        assert apart["ready_to_confirm"] and apart["same_case"] is None
        assert (await submit(client, "call3"))["grievance_id"] not in (gid, own.id)
    run(tmp_path, talk)


def test_numbers_as_they_are_said():
    assert number_in("it is 98765 00002") == number_in("९८७६५ ००००२") == number_in("+91 98765-00002") == "9876500002"
    assert number_in("same") is None and number_in("12345") is None

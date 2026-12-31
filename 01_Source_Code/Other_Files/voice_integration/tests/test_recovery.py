"""Interrupted calls: found again, proved, continued once, and never submitted or shown to anybody else.

Own database, own Redis (a stand-in, and with REDIS_SERVER also a real one) and a stand-in for the SMS check: no real
message, call or account is used."""
import asyncio
import json
import os
import re
import time
import sys

import fakeredis
import httpx
import pytest
from sqlmodel import Session, select

from voice_integration.tests.test_voice_integration import HEADERS, TEST_KEY, _make_fake_llm

from app.config import Settings
from app.db.models import Draft, Grievance, LedgerEntry
from app.main import create_app
from voice_integration.app import create_voice_app
from voice_integration.config import VoiceSettings

PHONE, OTHER = "+919876543210", "+919812345678"
POTHOLE, NO_PLACE = "Big pothole near Station Road Nanded", "There is a big pothole"


class Sms:
    """In place of Twilio."""
    def __init__(self):
        self.sent = []

    def send(self, phone):
        self.sent.append(phone)

    def matches(self, phone, code):
        return code == "246810" and phone in self.sent


class World:
    def __init__(self, client, backend, voice, redis, sms):
        self.client, self.backend, self.voice, self.redis, self.sms = client, backend, voice, redis, sms

    async def post(self, path, **body):
        return await self.client.post(f"/voice/{path}", json=body, headers=HEADERS)

    async def draft(self, call, ref="C1", text=POTHOLE, phone=PHONE, **more):
        r = await self.post("draft", interaction_id=call, complaint_ref=ref, text=text, user_identifier=phone, **more)
        assert r.status_code == 200, r.text
        return r.json()

    async def recover(self, step, call, phone=PHONE, **more):
        r = await self.post(f"recovery/{step}", interaction_id=call, user_identifier=phone, **more)
        assert r.status_code == 200, r.text
        return r.json()

    async def resume(self, call, choice=1, ref="R1", language="en"):
        return await self.post("recovery/resume", interaction_id=call, complaint_ref=ref, choice=choice, language=language)

    async def go_on(self, call, words, phone=PHONE, ref="R1", language="English", **more):
        r = await self.post("recovery/continue", interaction_id=call, user_identifier=phone, complaint_ref=ref, description=words,
                            language=language, **more)
        assert r.status_code == 200, r.text
        return r.json()

    async def submit(self, call, ref):
        return await self.post("submit", interaction_id=call, complaint_ref=ref, confirm=True)

    def rows(self, model):
        with Session(self.backend.state.engine) as s:
            return s.exec(select(model)).all()

    async def records(self):
        """All but the counters of wrong codes and of SMS, which name no complaint and end by themselves."""
        return [k for k in await self.stored() if ":fail:" not in k and ":sms:" not in k]

    async def stored(self):
        out = []
        for k in await self.redis.keys("*"):
            kind = await self.redis.type(k)
            value = {"hash": self.redis.hgetall, "set": self.redis.smembers, "string": self.redis.get}[kind]
            out.append(f"{k} {await value(k)}")
        return out


def run(tmp_path, go, redis=None, **settings):
    backend = create_app(settings=Settings(domain="district", database_url=f"sqlite:///{(tmp_path / 'v.db').as_posix()}", hmac_secret="t" * 40,
                                           llm_provider="fake", embedder="bm25", demo_mode=False, watchdog_enabled=False,
                                           langfuse_public_key=None, langfuse_secret_key=None,
                                           sarvam_config_path=tmp_path / "none.json"), seed=True, llm=_make_fake_llm())

    async def main():
        store = redis or fakeredis.FakeAsyncRedis(decode_responses=True)
        async with backend.router.lifespan_context(backend):
            sms = backend.state.verifier = Sms()
            voice = create_voice_app(VoiceSettings(_env_file=None, api_key=TEST_KEY, backend_url="http://backend.local", rate_limit_requests=1000,
                                                   binding_store_path=tmp_path / "bindings.json", **settings),
                                     transport=httpx.ASGITransport(app=backend), redis=store)
            async with voice.router.lifespan_context(voice), httpx.AsyncClient(transport=httpx.ASGITransport(app=voice), base_url="http://voice") as c:
                await go(World(c, backend, voice, store, sms))

    asyncio.run(main())


def test_a_call_that_broke_off_is_continued_after_proof_and_a_new_permission(tmp_path):
    async def go(w):
        first = await w.draft("call-1", text=NO_PLACE)
        assert re.fullmatch(r"\d{8}", first["resume_code"]) and "taluka" in first["missing_details"]
        found = await w.recover("check", "call-2")
        assert found["status"] == "offer" and "pothole" not in str(found).lower() and first["draft_id"] not in str(found)
        assert (await w.resume("call-2")).status_code == 403  # the caller's number alone opens nothing
        ok = await w.recover("verify", "call-2", code=first["resume_code"])
        assert ok["status"] == "verified" and [c["choice"] for c in ok["complaints"]] == [1]
        back = (await w.resume("call-2")).json()
        assert back["status"] == "resumed" and back["draft_id"] == first["draft_id"] and not back["ready_to_confirm"]
        now = await w.draft("call-2", "R1", "near Station Road Nanded pothole")
        assert now["draft_id"] == first["draft_id"] and now["ready_to_confirm"]
        assert w.rows(Grievance) == []  # nothing is registered by itself
        assert (await w.submit("call-1", "C1")).status_code in (403, 404)  # a yes from the old call no longer counts
        assert (await w.post("submit", interaction_id="call-2", complaint_ref="R1", confirm=False)).status_code == 400
        done = await w.submit("call-2", "R1")
        assert done.status_code == 200 and len(w.rows(Grievance)) == 1
        assert await w.records() == []
        assert (await w.recover("check", "call-3"))["status"] == "none"
    run(tmp_path, go)


# What Sarvam puts into User Identifier: the number on an incoming call, by its documentation nothing on an outgoing one,
# and online the random name of the session.
@pytest.mark.parametrize("first, second", [
    (PHONE, PHONE), ("", ""), ("5e0d7a52-6a0f-4a43-9d5e-0f4b7a1c9e11", "0b7ce0de-3b7e-4c47-9d0c-6c1f7f1f2a10"),
    ("nyaya-abcdefgh12345678", "nyaya-zyxwvuts87654321"), (PHONE, "nyaya-zyxwvuts87654321"), ("", PHONE)],
    ids=["incoming", "outgoing callback", "website", "app", "incoming, then app", "callback, then incoming"])
def test_every_channel_needs_the_code_and_a_new_yes(tmp_path, first, second):
    async def go(w):
        d = await w.draft("old", phone=first)
        found = await w.recover("check", "new", second)
        assert found["status"] in ("offer", "ask_code", "none") and found["complaints"] == [] and "Nanded" not in str(found)
        assert (await w.resume("new")).status_code == 403
        assert (await w.recover("verify", "new", second, code=d["resume_code"]))["status"] == "verified"
        assert (await w.resume("new")).json()["needs_new_permission"] is True
        assert w.rows(Grievance) == []
        assert (await w.submit("new", "R1")).status_code == 200 and await w.records() == []
    run(tmp_path, go)


def test_a_call_that_breaks_off_even_after_the_summary_registers_nothing(tmp_path):
    async def go(w):
        d = await w.draft("call-1")
        assert d["ready_to_confirm"]
        await asyncio.sleep(1.3)  # the caller is gone; the time runs out
        assert w.rows(Grievance) == [] and await w.records() == []
        assert not [x for x in w.rows(Draft) if x.confirmed]
    run(tmp_path, go, recovery_ttl_s=1)


def test_nothing_points_to_a_finished_complaint_from_any_call(tmp_path, redis=None):
    async def go(w):
        one, two = await w.draft("call-1", "C1"), await w.draft("call-1", "C2", "No drinking water in Mukhed")
        for c in ("call-2", "call-3"):
            await w.recover("verify", c, code=one["resume_code"])
        await w.resume("call-2", 1, "R1")
        assert (await w.submit("call-2", "R1")).status_code == 200
        left = " ".join(await w.records())
        assert one["draft_id"] not in left and two["draft_id"] in left  # the other one can still be continued
        assert (await w.resume("call-3", 1, "R1")).status_code == 409
        assert (await w.resume("call-3", 2, "R2")).status_code == 200
        assert (await w.post("recovery/discard", interaction_id="call-3", complaint_ref="R2")).status_code == 200
        assert await w.records() == []
    run(tmp_path, go, redis)


def test_only_what_is_needed_is_kept_and_no_number_or_complaint_text(tmp_path):
    async def go(w):
        first = await w.draft("call-1", text=POTHOLE + " my number is 9876543210", language="hi")
        await w.recover("check", "call-2")
        kept = " ".join(await w.stored())
        for secret in ("9876543210", "pothole", "Station", "call-1", "call-2", first["resume_code"]):
            assert secret not in kept, secret
        assert first["draft_id"] in kept and '"complaint_ref": "C1"' in kept and '"language": "hi"' in kept and '"stage": "confirm"' in kept
        assert all([0 < await w.redis.ttl(k) <= 86_400 for k in await w.redis.keys("*")])
    run(tmp_path, go)


def test_after_the_time_is_over_nothing_is_left_but_the_draft_itself(tmp_path):
    async def go(w):
        first = await w.draft("call-1")
        await asyncio.sleep(0.6)
        await w.draft("call-1", text="water")  # activity starts the time again
        await asyncio.sleep(0.6)
        assert (await w.recover("check", "call-2"))["status"] == "offer"
        await asyncio.sleep(1.2)
        assert (await w.recover("check", "call-3"))["status"] == "none"
        assert (await w.recover("verify", "call-3", code=first["resume_code"]))["status"] == "wrong"
        assert await w.stored() == [] or all("fail" in k for k in await w.stored())
        assert [d.id for d in w.rows(Draft)] == [first["draft_id"]]
    run(tmp_path, go, recovery_ttl_s=1)


def test_somebody_else_learns_and_gets_nothing(tmp_path):
    async def go(w):
        code = (await w.draft("call-1"))["resume_code"]
        assert (await w.recover("check", "call-2", OTHER))["status"] == "none"
        assert (await w.recover("send-code", "call-2", OTHER))["status"] == "unavailable" and w.sms.sent == []
        assert (await w.recover("verify", "call-2", OTHER, code=code))["status"] == "wrong"  # overheard: another phone may not use it
        for _ in range(4):
            assert (await w.recover("verify", "call-2", OTHER, code="00000000"))["status"] == "wrong"
        assert (await w.recover("verify", "call-2", OTHER, code=code))["status"] == "locked"
        assert (await w.resume("call-2")).status_code == 403
        assert (await w.client.post("/voice/recovery/check", json={"interaction_id": "x"})).status_code == 401
    run(tmp_path, go)


def test_guessing_is_stopped_across_calls(tmp_path):
    async def go(w):
        code = (await w.draft("call-1"))["resume_code"]
        for i in range(30):
            await w.recover("verify", f"guess-{i}", None, code="00000000")
        assert (await w.recover("verify", "fresh", None, code=code))["status"] == "locked"
    run(tmp_path, go)


def test_online_sessions_have_no_caller_and_use_the_code(tmp_path):
    async def go(w):
        code = (await w.draft("web-1", phone="nyaya-abcdefgh12345678"))["resume_code"]
        found = await w.recover("check", "web-2", "nyaya-abcdefgh12345678")
        assert found["status"] == "ask_code" and found["methods"] == ["resume_code"]  # says nothing about whether there is one
        assert await w.recover("check", "web-3", "nyaya-another-one") == found
        spoken = f"{code[:4]} {code[4:]}".translate(str.maketrans("0123456789", "०१२३४५६७८९"))
        assert (await w.recover("verify", "web-2", None, code=spoken))["status"] == "verified"
        assert (await w.resume("web-2")).json()["status"] == "resumed"
    run(tmp_path, go)


def test_without_the_resume_code_an_sms_to_the_calling_phone_proves_it(tmp_path):
    async def go(w):
        await w.draft("call-1")
        assert (await w.recover("verify", "call-2", code="246810"))["status"] == "wrong"  # none was sent yet
        assert (await w.recover("send-code", "call-2"))["status"] == "sent" and w.sms.sent == ["9876543210"]
        assert (await w.recover("verify", "call-2", code="111111"))["status"] == "wrong"
        ok = await w.recover("verify", "call-2", code="246 810")
        assert ok["status"] == "verified" and "token" not in str(ok)
    run(tmp_path, go)


def test_several_unfinished_complaints_are_chosen_from(tmp_path):
    async def go(w):
        one = await w.draft("call-1", "C1")
        two = await w.draft("call-1", "C2", "No drinking water in Mukhed")
        assert one["resume_code"] == two["resume_code"]  # one code for the whole call
        ok = await w.recover("verify", "call-2", code=one["resume_code"])
        assert [(c["choice"], c["place"]) for c in ok["complaints"]] == [(1, "Station Road, Nanded"), (2, "Main Bazaar, Mukhed")]
        assert (await w.resume("call-2", 2, "R2")).json()["draft_id"] == two["draft_id"]
        assert (await w.resume("call-2", 1, "R1")).json()["draft_id"] == one["draft_id"]
        assert (await w.resume("call-2", 3, "R3")).status_code == 422
        for ref in ("R1", "R2"):
            assert (await w.submit("call-2", ref)).status_code == 200
        assert len(w.rows(Grievance)) == 2
    run(tmp_path, go)


def test_the_new_call_may_be_in_another_language(tmp_path):
    async def go(w):
        code = (await w.draft("call-1", text=NO_PLACE, language="en"))["resume_code"]
        hi = await w.recover("verify", "call-2", code=code, language="hi")
        assert re.search(r"[ऀ-ॿ]", hi["reply_text"])
        back = (await w.resume("call-2", language="mr")).json()
        assert back["language"] == "mr" and re.search(r"[ऀ-ॿ]", back["reply_text"])
    run(tmp_path, go)


def test_many_attempts_at_once_continue_it_once_and_register_it_once(tmp_path):
    async def go(w):
        first = await w.draft("call-1")
        calls = [f"call-{i}" for i in range(2, 8)]
        for c in calls:
            assert (await w.recover("verify", c, code=first["resume_code"]))["status"] == "verified"
        got = await asyncio.gather(*(w.resume(c) for c in calls))
        won = [c for c, r in zip(calls, got) if r.status_code == 200]
        assert len(won) == 1 and sorted(r.status_code for r in got) == [200] + [409] * 5
        assert (await w.resume(won[0])).json()["draft_id"] == first["draft_id"]  # the same request sent again is no second one
        sent = await asyncio.gather(*(w.submit(won[0], "R1") for _ in range(5)), w.submit("call-1", "C1"))
        assert {r.json()["grievance_id"] for r in sent[:5]} == {w.rows(Grievance)[0].id} and sent[5].status_code in (403, 404)
        assert len(w.rows(Grievance)) == 1
    run(tmp_path, go)


def test_a_complaint_registered_meanwhile_is_not_continued(tmp_path):
    async def go(w):
        first = await w.draft("call-1")
        await w.recover("verify", "call-2", code=first["resume_code"])
        # Registered, but the voice service never heard the answer.
        r = await w.voice.state.http.post("/api/grievances", json={"draft_id": first["draft_id"], "confirm": True})
        assert r.status_code == 201
        back = (await w.resume("call-2")).json()
        assert back["status"] == "already_registered" and back["draft_id"] is None
        assert len(w.rows(Grievance)) == 1 and (await w.recover("check", "call-3"))["status"] == "none"
    run(tmp_path, go)


def test_protected_complaints_are_never_kept_for_recovery(tmp_path):
    async def go(w):
        plain = await w.draft("call-1", "C1", text="something is wrong")
        assert plain["resume_code"]
        hidden = await w.draft("call-1", "C1", "It is harassment, a safety matter")
        assert hidden["protected_case"] and hidden["resume_code"] is None
        assert (await w.recover("check", "call-2"))["status"] == "none"
        assert (await w.recover("verify", "call-2", code=plain["resume_code"]))["status"] == "wrong"
        assert not [k for k in await w.stored() if hidden["draft_id"] in k]
        assert (await w.submit("call-1", "C1")).json()["protected_case"]  # registering it works as before
    run(tmp_path, go)


def test_what_nobody_could_classify_yet_is_not_described(tmp_path):
    async def go(w):
        code = (await w.draft("call-1", text="something is wrong"))["resume_code"]
        ok = await w.recover("verify", "call-2", code=code)
        assert ok["complaints"][0]["subject"] is None and ok["complaints"][0]["place"] is None
    run(tmp_path, go)


def test_giving_up_removes_only_the_temporary_state(tmp_path):
    async def go(w):
        first = await w.draft("call-1")
        assert (await w.post("recovery/discard", interaction_id="call-2", choice=1)).status_code == 403
        await w.recover("verify", "call-2", code=first["resume_code"])
        assert (await w.post("recovery/discard", interaction_id="call-2", choice=1)).json()["status"] == "discarded"
        assert (await w.recover("check", "call-3"))["status"] == "none" and (await w.resume("call-2")).status_code == 403
        assert await w.records() == []
        await w.draft("call-4", "C1")
        assert (await w.post("recovery/discard", interaction_id="call-4", complaint_ref="C1")).json()["status"] == "discarded"
        assert (await w.recover("check", "call-5"))["status"] == "none" and len(w.rows(Draft)) == 2
    run(tmp_path, go)


def test_the_citizen_says_what_it_was_about_and_goes_on_without_a_code(tmp_path):
    async def go(w):
        first = await w.draft("call-1", text=NO_PLACE)
        back = await w.go_on("call-2", "My call was cut, it was about the pothole", language="")  # Sarvam had no language yet
        assert back["status"] == "resumed" and back["draft_id"] == first["draft_id"] and "taluka" in back["missing_details"]
        assert back["needs_new_permission"] is True and w.rows(Grievance) == []
        assert (await w.go_on("call-2", "My call was cut, it was about the pothole"))["draft_id"] == first["draft_id"]  # sent twice
        assert (await w.submit("call-1", "C1")).status_code in (403, 404)
        assert (await w.draft("call-2", "R1", "near Station Road Nanded pothole"))["ready_to_confirm"]
        assert (await w.submit("call-2", "R1")).status_code == 200 and len(w.rows(Grievance)) == 1 and await w.records() == []
        assert (await w.go_on("call-3", "the pothole again"))["status"] == "none"
        assert any("continue_match" in e.record_json and "othole" not in e.record_json for e in w.rows(LedgerEntry))
    run(tmp_path, go)


def test_other_words_another_phone_or_no_phone_find_nothing(tmp_path):
    async def go(w):
        await w.draft("call-1")
        for words, phone in (("No drinking water in Mukhed", PHONE), ("a big pothole in Mukhed", PHONE), ("the pothole", OTHER)):
            got = await w.go_on("call-2", words, phone)
            assert got["status"] == "none" and got["draft_id"] is None and "othole" not in str(got) and "Station" not in str(got)
        assert (await w.go_on("web-1", "the pothole", "nyaya-abcdefgh12345678"))["status"] == "ask_code"
        assert (await w.go_on("call-3", "the pothole"))["status"] == "resumed"  # and it is still there for the citizen
    run(tmp_path, go)


def test_without_any_words_the_agent_asks_and_tells_nothing(tmp_path):
    async def go(w):
        await w.draft("call-1")
        for words in ("", "my call was cut"):
            got = await w.go_on("call-2", words)
            assert got["status"] == "ask_more" and "othole" not in str(got) and "Nanded" not in str(got)
        assert (await w.go_on("call-2", "मेरे यहां गड्डे की शिकायत थी", language="Hindi"))["status"] == "resumed"
    run(tmp_path, go)


def test_of_several_the_place_or_the_time_decides(tmp_path):
    async def go(w):
        near = await w.draft("call-1", "C1", POTHOLE)
        open_ = await w.draft("call-1", "C2", NO_PLACE)
        water = await w.draft("call-1", "C3", "No drinking water in Mukhed")
        assert (await w.go_on("call-2", "the water one", ref="R1"))["draft_id"] == water["draft_id"]
        got = await w.go_on("call-2", "the pothole", ref="R2")
        assert got["status"] == "ask_more" and "Station" not in str(got)
        assert (await w.go_on("call-2", "the pothole near Station Road Nanded", ref="R2"))["draft_id"] == near["draft_id"]
        assert (await w.go_on("call-2", "the other pothole", ref="R3"))["draft_id"] == open_["draft_id"]
    run(tmp_path, go)


def test_the_time_of_the_call_decides_between_equal_ones(tmp_path):
    async def go(w):
        await w.draft("call-1", "C1", POTHOLE)
        two = await w.draft("call-2", "C1", NO_PLACE)
        key = w.voice.state.recovery.key("call", w.voice.state.recovery.mac("call", "call-1"))
        for k, v in (await w.redis.hgetall(key)).items():
            if k.startswith("d:"):
                await w.redis.hset(key, k, json.dumps(json.loads(v) | {"at": time.time() - 20 * 3600}))
        assert (await w.go_on("call-3", "the pothole"))["status"] == "ask_more"
        assert (await w.go_on("call-3", "the pothole", hours_ago=0))["draft_id"] == two["draft_id"]
    run(tmp_path, go)


def test_guessing_a_description_is_limited_and_a_protected_matter_never_found(tmp_path):
    async def go(w):
        await w.draft("call-1")
        assert (await w.go_on("call-9", "it was about harassment"))["status"] == "none"
        for _ in range(5):
            await w.go_on("call-2", "No drinking water in Mukhed")
        assert (await w.go_on("call-2", "the pothole"))["status"] == "locked"
        await w.draft("call-3", "C1", "It is harassment, a safety matter", OTHER)
        assert (await w.go_on("call-4", "it was about harassment", OTHER))["status"] == "none"
    run(tmp_path, go)


def test_danger_to_life_is_not_held_up_by_looking_for_an_old_complaint(tmp_path):
    async def go(w):
        await w.draft("call-1")
        got = await w.go_on("call-2", "the pothole, cardiac arrest")
        assert got["status"] == "urgent" and got["draft_id"] is None
    run(tmp_path, go)


def test_many_calls_at_once_continue_it_once_by_description(tmp_path):
    async def go(w):
        await w.draft("call-1")
        got = [r["status"] for r in await asyncio.gather(*(w.go_on(f"call-{i}", "the pothole") for i in range(2, 7)))]
        assert got.count("resumed") == 1 and set(got) == {"resumed", "none"}
    run(tmp_path, go)


def test_it_is_kept_for_a_day(tmp_path):
    async def go(w):
        await w.draft("call-1")
        assert all([86_000 < await w.redis.ttl(k) <= 86_400 for k in await w.redis.keys("*")])
    run(tmp_path, go)


@pytest.mark.parametrize("broken", ["down", "not set up"])
def test_without_redis_complaints_work_as_before(tmp_path, broken):
    server = fakeredis.FakeServer()
    server.connected = False
    redis = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)

    async def go(w):
        if broken == "not set up":
            w.voice.state.recovery.redis = None
        first = await w.draft("call-1")
        assert first["resume_code"] is None and first["ready_to_confirm"]
        assert (await w.recover("check", "call-2"))["status"] == "unavailable"
        assert (await w.recover("verify", "call-2", code="12345678"))["status"] == "unavailable"
        assert (await w.resume("call-2")).status_code == 503
        assert (await w.go_on("call-2", "the pothole"))["status"] == "unavailable"
        done = (await w.submit("call-1", "C1")).json()
        t = await w.post("track", interaction_id="call-1", grievance_id=done["grievance_id"], language="en", confirmed=True)
        assert done["registration_success"] and t.json()["outcome"] == "found"
    run(tmp_path, go, redis)


def test_drafts_without_the_new_field_work_as_before(tmp_path):
    async def go(w):
        r = await w.post("draft", interaction_id="old", complaint_ref="C1", text=POTHOLE)  # the tool as Sarvam has it today
        assert r.status_code == 200 and (await w.submit("old", "C1")).status_code == 200
    run(tmp_path, go)


@pytest.mark.skipif(not os.environ.get("REDIS_SERVER"), reason="REDIS_SERVER does not name a redis-server program")
def test_a_real_redis_is_left_clean(tmp_path):
    from redis.asyncio import Redis
    from tests.rules.real_redis import RealRedis
    from tests.rules.test_two_servers import free_port
    server = RealRedis(free_port())
    try:
        test_nothing_points_to_a_finished_complaint_from_any_call(tmp_path, Redis.from_url(server.url, decode_responses=True))
    finally:
        server.stop()


@pytest.mark.skipif(not os.environ.get("REDIS_SERVER"), reason="REDIS_SERVER does not name a redis-server program")
def test_the_same_on_a_real_redis(tmp_path):
    from redis.asyncio import Redis
    from tests.rules.real_redis import RealRedis
    from tests.rules.test_two_servers import free_port
    server = RealRedis(free_port())
    redis = Redis.from_url(server.url, decode_responses=True)
    try:
        async def go(w):
            first = await w.draft("call-1")
            for c in ("a", "b", "c"):
                await w.recover("verify", c, code=first["resume_code"])
            got = await asyncio.gather(*(w.resume(c) for c in ("a", "b", "c")))
            assert sorted(r.status_code for r in got) == [200, 409, 409]
            server.stop()
            again = await w.draft("call-9", "C1")
            assert again["resume_code"] is None and (await w.submit("call-9", "C1")).status_code == 200
        run(tmp_path, go, redis)
    finally:
        server.stop()

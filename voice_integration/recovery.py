"""Interrupted calls: continue an unfinished complaint in a new call.

Redis holds, for 24 hours after the last activity, only pointers to the backend's draft and where the conversation
stood: no complaint text, no phone number, no code (those only as keyed HMAC). The complaint itself stays in the backend.

The caller's number only finds a call; it proves nothing, because it can be forged. So the citizen says what the complaint
was about (`/continue`), and it goes on only if that fits a complaint this phone left open; until then nothing is told.
Without a number (online) the citizen gives the resume code of the earlier call.
Consent is never kept: a continued draft is confirmed again. Protected complaints are never kept here at all.

Every key ends by itself. If Redis is away, registering and tracking work as before and nothing can be continued."""
import asyncio
import hashlib
import hmac
import json
import logging
import re
import time
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from redis.asyncio import Redis
from redis.exceptions import RedisError

from voice_integration.schemas import LangCode, VoiceDraftOut, draft_out
from voice_integration.security import hash_session_key, short_log_id

log = logging.getLogger("nyaya.voice_integration")
PREFIX = "nyaya:tmp:voice"  # beside the backend's own temporary state
TRIES_PER_CALL, TRIES_IN_ALL, TRIES_WINDOW_S = 5, 30, 600
SMS_PER_CALL, MAX_SHOWN = 2, 5
PAUSE_S = 15.0  # after a failure Redis is left alone this long, so that a citizen never waits for it at every sentence
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_SAY = {
    "offer": ("You may have an unfinished complaint from an earlier call. Do you want to continue it, or start a new one?",
              "हो सकता है कि पिछली कॉल की आपकी एक शिकायत अधूरी हो। क्या आप उसे जारी रखना चाहते हैं, या नई शिकायत करना चाहते हैं?",
              "मागील कॉलमधील तुमची एखादी तक्रार अपूर्ण असू शकते. ती पुढे सुरू ठेवायची आहे, की नवीन तक्रार करायची आहे?"),
    "ask_code": ("If an earlier call was cut off, tell me its eight-digit resume code. Otherwise we start a new complaint.",
                 "अगर पिछली कॉल बीच में कट गई थी, तो उसका आठ अंकों का कोड बताइए। नहीं तो हम नई शिकायत शुरू करते हैं।",
                 "मागील कॉल मध्येच तुटला असेल, तर त्याचा आठ अंकी कोड सांगा. नाहीतर आपण नवीन तक्रार सुरू करू."),
    "none": ("Let us start with your complaint.", "चलिए, आपकी शिकायत शुरू करते हैं।", "चला, तुमची तक्रार सुरू करूया."),
    "unavailable": ("I cannot continue an earlier call right now. We can start a new complaint.",
                    "अभी पिछली कॉल जारी नहीं की जा सकती। हम नई शिकायत शुरू कर सकते हैं।",
                    "आत्ता मागील कॉल पुढे सुरू ठेवता येत नाही. आपण नवीन तक्रार सुरू करू शकतो."),
    "found": ("I found your unfinished complaint.", "आपकी अधूरी शिकायत मिल गई।", "तुमची अपूर्ण तक्रार सापडली."),
    "ask_more": ("Please tell me what that complaint was about and where the problem is.",
                 "कृपया बताइए कि वह शिकायत किस बारे में थी और समस्या कहाँ है।",
                 "कृपया सांगा, ती तक्रार कशाबद्दल होती आणि समस्या कुठे आहे."),
    "several": ("Please tell me the place, and about how many hours ago you called.",
                "कृपया जगह बताइए, और यह भी कि आपने लगभग कितने घंटे पहले कॉल किया था।",
                "कृपया ठिकाण सांगा, आणि साधारण किती तासांपूर्वी कॉल केला होता तेही सांगा."),
    "nothing": ("I could not find an unfinished complaint like that. Let us register it now.",
                "ऐसी कोई अधूरी शिकायत नहीं मिली। चलिए, इसे अभी दर्ज करते हैं।",
                "अशी अपूर्ण तक्रार सापडली नाही. चला, ती आता नोंदवूया."),
    "urgent": ("If anyone is in danger, call 112 now.", "अगर किसी की जान को खतरा है, तो अभी 112 पर कॉल करें।",
               "कोणाच्या जिवाला धोका असल्यास आत्ता 112 वर कॉल करा."),
    "sent": ("I have sent a code by SMS to the phone you are calling from. Please read it to me.",
             "जिस फ़ोन से आप कॉल कर रहे हैं, उस पर एसएमएस से कोड भेजा है। कृपया उसे पढ़कर बताइए।",
             "तुम्ही ज्या फोनवरून कॉल करत आहात त्यावर एसएमएसने कोड पाठवला आहे. कृपया तो वाचून सांगा."),
    "wrong": ("That code does not match. Please say it once more, one digit at a time.",
              "यह कोड मेल नहीं खाता। कृपया एक-एक अंक करके फिर से बताइए।", "हा कोड जुळत नाही. कृपया एकेक अंक पुन्हा सांगा."),
    "locked": ("The code was wrong too many times. Let us start a new complaint.",
               "कोड कई बार गलत बताया गया। चलिए, नई शिकायत शुरू करते हैं।", "कोड अनेक वेळा चुकला. चला, नवीन तक्रार सुरू करूया."),
    "verified": ("Thank you. Which complaint do you want to continue?", "धन्यवाद। आप कौन सी शिकायत जारी रखना चाहते हैं?",
                 "धन्यवाद. तुम्हाला कोणती तक्रार पुढे सुरू ठेवायची आहे?"),
    "already_registered": ("That complaint is already registered. You can track it with its number.",
                           "वह शिकायत पहले ही दर्ज हो चुकी है। आप उसके नंबर से उसकी स्थिति जान सकते हैं।",
                           "ती तक्रार आधीच नोंदवली आहे. तिच्या क्रमांकाने तुम्ही स्थिती पाहू शकता."),
    "discarded": ("That is removed. We can start a new complaint.", "वह हटा दी गई है। हम नई शिकायत शुरू कर सकते हैं।",
                  "ती काढून टाकली आहे. आपण नवीन तक्रार सुरू करू शकतो."),
}


def say(what: str, language: str) -> str:
    return _SAY[what][("en", "hi", "mr").index(language)]


class Away(Exception):
    """Redis is not there, or is not set up."""


def caller_number(identifier: str | None) -> str | None:
    """The ten digits of an Indian mobile number in Sarvam's caller identity, else None (an online session, a hash)."""
    if not re.fullmatch(r"[+\d\s()-]{10,20}", identifier or ""):
        return None
    digits = re.sub(r"\D", "", identifier)
    digits = digits[2:] if len(digits) == 12 and digits.startswith("91") else digits[1:] if len(digits) == 11 and digits[0] == "0" else digits
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else None


def kind_of(identifier: str | None) -> str:
    """For the log: what Sarvam sent as the caller's identity, without the identity itself."""
    v = identifier or ""
    return "none" if not v else "phone" if caller_number(v) else "unfilled" if "@" in v or "{" in v else "session" if v.startswith("nyaya-") else "other"


class RecoveryStore:
    """call:<c>    what one call left unfinished: a field per draft, and `caller`
    caller:<p>  the calls of one phone       code:<k>  the call a resume code belongs to
    offer:<c>   what the new call <c> has proved to be the citizen's own, in the order it was read out
    offered:<draft>  the calls with an offer that names this draft
    fail:<c>, fail:all, sms:<c>  counters        <c>, <p>, <k> are HMACs"""

    def __init__(self, redis: Redis | None, secret: str, ttl_s: int):
        self.redis, self.ttl = redis, ttl_s
        self._secret = hmac.new(secret.encode(), b"voice-recovery-v1", hashlib.sha256).digest()
        self._away_until = 0.0

    def mac(self, kind: str, value: str) -> str:
        return hmac.new(self._secret, f"{kind}\0{value}".encode(), hashlib.sha256).hexdigest()[:40]

    def key(self, kind: str, value: str) -> str:
        return f"{PREFIX}:{kind}:{value}"

    def code_of(self, interaction_id: str) -> str:
        """Always the same for one call, so it need not be stored; nobody can work it out without the server's secret."""
        n = int.from_bytes(hmac.new(self._secret, b"code\0" + interaction_id.encode(), hashlib.sha256).digest()[:8], "big")
        return f"{n % 10**8:08d}"

    async def _do(self, work):
        if self.redis is None or time.monotonic() < self._away_until:
            raise Away
        try:
            return await work(self.redis)
        except (RedisError, OSError, asyncio.TimeoutError) as e:
            self._away_until = time.monotonic() + PAUSE_S
            log.warning("voice_recovery redis=%s", type(e).__name__)
            raise Away from e

    async def save(self, interaction_id: str, draft_id: str, item: dict, number: str | None) -> str | None:
        """Keep where this complaint stands. Returns the resume code of the call, or None if nothing could be kept."""
        call, code = self.mac("call", interaction_id), self.code_of(interaction_id)
        call_key, code_key = self.key("call", call), self.key("code", self.mac("code", code))

        async def work(r: Redis):
            if not await r.set(code_key, call, ex=self.ttl, nx=True) and await r.get(code_key) != call:  # the same digits belong to another call that is still open
                return None
            async with r.pipeline(transaction=True) as p:
                p.hset(call_key, mapping={f"d:{draft_id}": json.dumps(item), "code": self.mac("code", code)})
                p.set(code_key, call, ex=self.ttl)
                if number:
                    phone = self.mac("phone", number)
                    p.hset(call_key, "caller", phone)
                    p.sadd(self.key("caller", phone), call)
                    p.expire(self.key("caller", phone), self.ttl)
                p.expire(call_key, self.ttl)
                await p.execute()
            return code
        try:
            return await self._do(work)
        except Away:
            return None

    async def remove(self, interaction_id: str, draft_id: str) -> None:
        """Registered, cancelled or protected: no longer to be continued."""
        await self.finish(self.mac("call", interaction_id), draft_id)

    async def finish(self, call: str, draft_id: str) -> None:
        """Take out this complaint and everything that points to it, in whichever call."""
        try:
            await self.claim(call, draft_id)
            await self._do(lambda r: self._forget_offers(r, draft_id))
            await self.tidy(call)
        except Away:
            pass  # it ends by itself, and a registered draft is refused by the backend

    async def _forget_offers(self, r: Redis, draft_id: str) -> None:
        where = self.key("offered", draft_id)
        for name in [self.key("offer", c) for c in await r.smembers(where)]:
            async def blank(p, name=name):
                raw = await p.get(name)
                p.multi()
                if raw:  # the other choices keep their numbers
                    left = [("", "") if d == draft_id else (c, d) for c, d in json.loads(raw)]
                    p.set(name, json.dumps(left), keepttl=True) if any(d for _, d in left) else p.delete(name)
            await r.transaction(blank, name)
        await r.delete(where)

    async def tidy(self, call: str) -> None:
        """A call with nothing left to continue: its code and its caller no longer lead anywhere, so they go too."""
        name = self.key("call", call)

        async def drop(p):
            fields = await p.hgetall(name)
            p.multi()
            if not any(k.startswith("d:") for k in fields):
                p.delete(name)
                if "code" in fields:
                    p.delete(self.key("code", fields["code"]))
                if "caller" in fields:
                    p.srem(self.key("caller", fields["caller"]), call)
        await self._do(lambda r: r.transaction(drop, name))

    async def claim(self, call: str, draft_id: str) -> dict | None:
        """Take one unfinished complaint out. Of many who try at once exactly one gets it."""
        name = self.key("call", call)

        async def work(r: Redis):
            async with r.pipeline(transaction=True) as p:
                p.hget(name, f"d:{draft_id}")
                p.hdel(name, f"d:{draft_id}")
                raw, taken = await p.execute()
            return json.loads(raw) if taken else None
        return await self._do(work)

    async def put_back(self, call: str, draft_id: str, item: dict) -> None:
        async def work(r: Redis):
            async with r.pipeline(transaction=True) as p:
                p.hset(self.key("call", call), f"d:{draft_id}", json.dumps(item))
                p.expire(self.key("call", call), self.ttl)
                await p.execute()
        try:
            await self._do(work)
        except Away:
            pass

    async def _items(self, r: Redis, call: str) -> list[tuple[str, str, dict]]:
        fields = await r.hgetall(self.key("call", call))
        return [(call, k[2:], json.loads(v)) for k, v in fields.items() if k.startswith("d:")]

    async def of_caller(self, number: str) -> list[tuple[str, str, dict]]:
        async def work(r: Redis):
            calls = await r.smembers(self.key("caller", self.mac("phone", number)))
            return [i for c in calls for i in await self._items(r, c)]
        return await self._do(work)

    async def of_code(self, code: str, number: str | None) -> list[tuple[str, str, dict]]:
        async def work(r: Redis):
            call = await r.get(self.key("code", self.mac("code", code)))
            if not call:
                return []
            owner = await r.hget(self.key("call", call), "caller")
            if owner and number and not hmac.compare_digest(owner, self.mac("phone", number)):
                return []  # a code somebody else overheard
            return await self._items(r, call)
        return await self._do(work)

    async def may_try(self, interaction_id: str) -> bool:
        """Counts this attempt first, so that attempts made at the same moment cannot slip past."""
        async def work(r: Redis):
            mine, everyone = self.key("fail", self.mac("call", interaction_id)), self.key("fail", "all")
            async with r.pipeline(transaction=True) as p:
                for k, ttl in ((mine, self.ttl), (everyone, TRIES_WINDOW_S)):
                    p.set(k, 0, ex=ttl, nx=True)
                    p.incr(k)
                _, a, _, b = await p.execute()
            return a <= TRIES_PER_CALL and b <= TRIES_IN_ALL
        return await self._do(work)

    async def was_right(self) -> None:
        await self._do(lambda r: r.decr(self.key("fail", "all")))  # a right code is no guess

    async def count_sms(self, interaction_id: str) -> int:
        async def work(r: Redis):
            k = self.key("sms", self.mac("call", interaction_id))
            async with r.pipeline(transaction=True) as p:
                p.set(k, 0, ex=self.ttl, nx=True)
                p.incr(k)
                return (await p.execute())[1]
        return await self._do(work)

    async def sms_was_sent(self, interaction_id: str) -> bool:
        return bool(await self._do(lambda r: r.exists(self.key("sms", self.mac("call", interaction_id)))))

    async def offer(self, interaction_id: str, items: list[tuple[str, str]] | None = None) -> list[list[str]] | None:
        k = self.key("offer", self.mac("call", interaction_id))
        if items is not None:
            async def write(r: Redis):
                async with r.pipeline(transaction=True) as p:
                    p.set(k, json.dumps(items), ex=self.ttl)
                    for _, d in items:
                        p.sadd(self.key("offered", d), self.mac("call", interaction_id))
                        p.expire(self.key("offered", d), self.ttl)
                    await p.execute()
            await self._do(write)
        raw = await self._do(lambda r: r.get(k))
        return json.loads(raw) if raw else None


def open_redis(url: str) -> Redis | None:
    return Redis.from_url(url, decode_responses=True, socket_timeout=0.5, socket_connect_timeout=0.5) if url.strip() else None


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    interaction_id: str = Field(min_length=1, max_length=128)
    language: LangCode = "en"

    @field_validator("language", mode="before")
    @classmethod
    def _any_spelling(cls, v):
        """Sarvam's own variable says "Hindi"; the agent's is empty until the first complaint tool has answered."""
        return spoken_language(v) or "en"


def spoken_language(v) -> str | None:
    return {"hi": "hi", "mr": "mr", "ma": "mr", "en": "en"}.get(str(v or "").strip().lower()[:2])


class CheckIn(_In):
    user_identifier: str | None = Field(default=None, max_length=256)


class ContinueIn(CheckIn):
    language: LangCode | None = None  # None: the language of the description
    complaint_ref: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=2000)
    hours_ago: float | None = Field(default=None, ge=0, le=48)

    @field_validator("language", mode="before")
    @classmethod
    def _any_spelling(cls, v):
        return spoken_language(v)

    @field_validator("hours_ago", mode="before")
    @classmethod
    def _maybe_said(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class VerifyIn(CheckIn):
    code: str = Field(min_length=1, max_length=40)

    @field_validator("code")
    @classmethod
    def _only_digits(cls, v: str) -> str:
        return re.sub(r"\D", "", v.translate(_DIGITS))


class ResumeIn(CheckIn):
    complaint_ref: str = Field(min_length=1, max_length=64)
    choice: int = Field(ge=1, le=MAX_SHOWN)


class DiscardIn(_In):
    choice: int | None = Field(default=None, ge=1, le=MAX_SHOWN)
    complaint_ref: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _one(self):
        if (self.choice is None) == (not self.complaint_ref):
            raise ValueError("send either choice or complaint_ref")
        return self


class Unfinished(BaseModel):
    choice: int
    subject: str | None  # None while nobody could classify it: it might be a protected matter
    place: str | None
    stage: Literal["collecting", "confirm"]
    missing_details: list[str]


class RecoveryOut(BaseModel):
    status: Literal["offer", "ask_code", "none", "unavailable", "sent", "wrong", "locked", "verified", "discarded"]
    reply_text: str
    methods: list[Literal["resume_code", "sms"]] = []
    complaints: list[Unfinished] = []


class ResumeOut(BaseModel):
    status: Literal["resumed", "already_registered", "ask_more", "none", "ask_code", "locked", "urgent", "unavailable"]
    draft_id: str | None = None
    complaint_ref: str
    reply_text: str
    language: str
    ready_to_confirm: bool = False
    missing_details: list[str] = []
    follow_up: str | None = None
    needs_new_permission: bool = True
    resume_code: str | None = None
    draft: VoiceDraftOut | None = None


async def ask_backend(client: httpx.AsyncClient, path: str, body: dict) -> httpx.Response:
    try:
        return await client.post(path, json=body)
    except httpx.TimeoutException as e:
        raise HTTPException(504, "existing backend timed out") from e
    except httpx.RequestError as e:
        raise HTTPException(502, "existing backend is unreachable") from e


def make_recovery_router(dependencies: list) -> APIRouter:
    router = APIRouter(prefix="/voice/recovery", dependencies=dependencies)

    def store(request: Request) -> RecoveryStore:
        return request.app.state.recovery

    def out(status: str, language: str, **more) -> RecoveryOut:
        return RecoveryOut(status=status, reply_text=say(status, language), **more)

    async def read(request: Request, draft_id: str, item: dict, language: str) -> httpx.Response:
        """The draft as the backend has it, in this language. 409: it is registered already."""
        return await ask_backend(request.app.state.http, "/api/intake/answers",
                                 {"session_id": item["backend_session"], "draft_id": draft_id, "language": language, "answers": {}})

    @router.post("/check", response_model=RecoveryOut)
    async def check(body: CheckIn, request: Request) -> RecoveryOut:
        """At the start of a call. Says at most that there may be something, never what."""
        number = caller_number(body.user_identifier)
        logging.getLogger("uvicorn.error").info("voice_recovery check caller=%s", kind_of(body.user_identifier))
        try:
            if not number:
                await store(request).offer(body.interaction_id)  # is Redis there?
                return out("ask_code", body.language, methods=["resume_code"])
            found = await store(request).of_caller(number)
        except Away:
            return out("unavailable", body.language)
        return out("offer", body.language, methods=["resume_code", "sms"]) if found else out("none", body.language)

    @router.post("/send-code", response_model=RecoveryOut)
    async def send_code(body: CheckIn, request: Request) -> RecoveryOut:
        """An SMS to the calling phone, only if that phone left something unfinished. Uses the citizen login's own check."""
        number = caller_number(body.user_identifier)
        try:
            if not number or not await store(request).of_caller(number) or await store(request).count_sms(body.interaction_id) > SMS_PER_CALL:
                return out("unavailable", body.language)
        except Away:
            return out("unavailable", body.language)
        r = await ask_backend(request.app.state.http, "/api/auth/citizen/code", {"phone": number})
        log.info("voice_recovery sms status=%d", r.status_code)
        return out("sent" if r.status_code == 202 else "unavailable", body.language)

    @router.post("/verify", response_model=RecoveryOut)
    async def verify(body: VerifyIn, request: Request) -> RecoveryOut:
        """Eight digits: the resume code of the earlier call. Fewer: the code from the SMS."""
        st, number = store(request), caller_number(body.user_identifier)
        try:
            if not await st.may_try(body.interaction_id):
                return out("locked", body.language)
            if len(body.code) == 8:
                found = await st.of_code(body.code, number)
            elif number and 4 <= len(body.code) <= 7 and await st.sms_was_sent(body.interaction_id):
                r = await ask_backend(request.app.state.http, "/api/auth/citizen", {"phone": number, "code": body.code})
                found = await st.of_caller(number) if r.status_code == 200 else []  # the login it returns is not used
            else:
                found = []
            if not found:
                return out("wrong", body.language)
            await st.was_right()
            found = sorted(found, key=lambda i: i[2]["at"])[-MAX_SHOWN:]
            answers = await asyncio.gather(*(read(request, d, i, body.language) for _, d, i in found))
            shown, offered = [], []
            for (call, draft_id, item), r in zip(found, answers):
                draft = r.json() if r.status_code == 200 else None
                if draft is None or draft.get("shield"):
                    if draft or r.status_code in (404, 409):  # registered, gone or protected since
                        await st.finish(call, draft_id)
                    continue
                cat, loc = draft.get("category_suggestion"), draft.get("location") or {}
                place = ", ".join(x for x in (loc.get("locality"), loc.get("taluka")) if x) or draft.get("detected_place") or None if cat else None
                offered.append((call, draft_id))
                shown.append(Unfinished(choice=len(offered), subject=cat["label"] if cat else None, stage=item["stage"], missing_details=item["missing"],
                                        place=place))
            if offered:
                await st.offer(body.interaction_id, offered)
        except Away:
            return out("unavailable", body.language)
        return out("verified", body.language, complaints=shown) if shown else out("none", body.language)

    async def chosen(request: Request, interaction_id: str, choice: int) -> tuple[str, str]:
        try:
            offered = await store(request).offer(interaction_id)
        except Away:
            raise HTTPException(503, "an earlier call cannot be continued right now") from None
        if offered is None:
            raise HTTPException(403, "verify the citizen first")
        if choice > len(offered):
            raise HTTPException(422, "there is no complaint with this choice")
        call, draft_id = offered[choice - 1]
        if not draft_id:
            raise HTTPException(409, "this complaint is finished")
        return call, draft_id

    @router.post("/resume", response_model=ResumeOut)
    async def resume(body: ResumeIn, request: Request) -> ResumeOut:
        """Move one unfinished complaint to this call. It is not submitted: the summary and the permission are asked for anew."""
        call, draft_id = await chosen(request, body.interaction_id, body.choice)
        return await take_over(request, body, call, draft_id)

    async def take_over(request: Request, body: ResumeIn | ContinueIn, call: str, draft_id: str) -> ResumeOut:
        st, registry, locks = store(request), request.app.state.registry, request.app.state.session_locks
        new = hash_session_key(body.interaction_id, body.complaint_ref)
        registered = ResumeOut(status="already_registered", complaint_ref=body.complaint_ref, language=body.language,
                               reply_text=say("already_registered", body.language), needs_new_permission=False)
        async with locks.get(new), locks.get(f"draft:{draft_id}"):  # also held by every turn and submit of this draft
            now = registry.get_by_draft(draft_id)
            if now and now.submitted:
                await st.finish(call, draft_id)
                return registered
            here = registry.get_by_session(new)
            if here and here.draft_id != draft_id:
                raise HTTPException(409, "this complaint_ref is in use; send a new one")
            mine = now is not None and now.session_key == new  # the same request sent again
            try:
                item = await st.claim(st.mac("call", body.interaction_id) if mine else call, draft_id)
            except Away:
                raise HTTPException(503, "an earlier call cannot be continued right now") from None
            if mine and item is None:
                item = {"backend_session": now.backend_session or now.session_key}
            if item is None:
                raise HTTPException(409, "this complaint is being continued in another call, or its time is over")
            try:
                r = await read(request, draft_id, item, body.language)
            except HTTPException:
                await st.put_back(call, draft_id, item)
                raise
            if r.status_code == 409:
                await st.finish(call, draft_id)
                return registered
            if r.status_code != 200:
                if r.status_code >= 500:
                    await st.put_back(call, draft_id, item)
                raise HTTPException(404 if r.status_code == 404 else 502, "the unfinished complaint could not be read")
            data = r.json()
            if data.get("shield"):
                await st.finish(call, draft_id)
                raise HTTPException(409, "this complaint cannot be continued by phone; start a new one")
            draft = draft_out(data, body.language)
            registry.move(draft_id, new, item["backend_session"], language=draft.language)
            draft.resume_code = await keep(st, body.interaction_id, body.complaint_ref, item["backend_session"], draft, body.user_identifier, item.get("origin"))
        try:
            await st.tidy(call)  # the earlier call, unless it left another complaint
        except Away:
            pass
        log.info("voice_recovery resumed tag=%s ready=%s", short_log_id(new), draft.ready_to_confirm)
        return ResumeOut(status="resumed", draft_id=draft_id, complaint_ref=body.complaint_ref, language=draft.language, reply_text=draft.reply_text,
                         ready_to_confirm=draft.ready_to_confirm, missing_details=draft.missing_details, follow_up=draft.follow_up,
                         resume_code=draft.resume_code, draft=draft)

    @router.post("/continue", response_model=ResumeOut)
    async def continue_by_words(body: ContinueIn, request: Request) -> ResumeOut:
        """The caller says what the unfinished complaint was about. One that this phone left open and that fits goes on here."""
        st, registry, number = store(request), request.app.state.registry, caller_number(body.user_identifier)
        logging.getLogger("uvicorn.error").info("voice_recovery continue caller=%s", kind_of(body.user_identifier))

        def tell(status: str, words: str | None = None, language: str | None = None) -> ResumeOut:
            lang = language or body.language or "en"
            return ResumeOut(status=status, complaint_ref=body.complaint_ref, reply_text=say(words or status, lang), language=lang)

        def in_language(language: str) -> ContinueIn:
            return body.model_copy(update={"language": body.language or language})

        here = registry.get_by_session(hash_session_key(body.interaction_id, body.complaint_ref))
        if here and here.backend_session and not here.submitted:  # the same request sent again
            return await take_over(request, in_language("en"), st.mac("call", body.interaction_id), here.draft_id)
        if not number:
            return tell("ask_code")
        try:
            if not await st.may_try(body.interaction_id):
                return tell("locked", "nothing")
            this = st.mac("call", body.interaction_id)
            left = {d: (call, item) for call, d, item in await st.of_caller(number) if call != this}
            if not left:
                await st.was_right()  # nothing to guess
                return tell("none", "nothing")
            latest = sorted(left, key=lambda d: left[d][1]["at"])[-20:]
            r = await ask_backend(request.app.state.http, "/api/intake/match", {
                "text": body.description, "language": body.language, "hours_ago": body.hours_ago,
                "drafts": [{"draft_id": d, "session_id": left[d][1]["backend_session"], "age_h": max(0.0, (time.time() - left[d][1]["at"]) / 3600)}
                           for d in latest]})
            if r.status_code != 200:
                return tell("unavailable")
            got = r.json()
            if got["status"] != "match":
                if got["status"] in ("urgent", "unavailable"):
                    await st.was_right()
                return {"several": lambda: tell("ask_more", "several", got["language"]), "unclear": lambda: tell("ask_more", None, got["language"]),
                        "none": lambda: tell("none", "nothing", got["language"])}.get(got["status"], lambda: tell(got["status"], None, got["language"]))()
            await st.was_right()
            ready = in_language(got["language"])
            try:
                out_ = await take_over(request, ready, left[got["draft_id"]][0], got["draft_id"])
            except HTTPException as e:
                if e.status_code == 409 and "in use" not in str(e.detail):  # another call was quicker, or it is gone
                    return tell("none", "nothing", got["language"])
                raise
        except Away:
            return tell("unavailable")
        if out_.status == "resumed":
            out_.reply_text = f"{say('found', out_.language)} {out_.reply_text}".strip()
        return out_

    @router.post("/discard", response_model=RecoveryOut)
    async def discard(body: DiscardIn, request: Request) -> RecoveryOut:
        """The citizen does not want to continue. Only the temporary state goes; no draft or grievance is deleted."""
        st = store(request)
        if body.choice is not None:
            call, draft_id = await chosen(request, body.interaction_id, body.choice)
            await st.finish(call, draft_id)
        else:
            binding = request.app.state.registry.get_by_session(hash_session_key(body.interaction_id, body.complaint_ref))
            if binding:
                await st.remove(body.interaction_id, binding.draft_id)
        return out("discarded", body.language)

    return router


async def keep(st: RecoveryStore, interaction_id: str, complaint_ref: str, backend_session: str, draft: VoiceDraftOut,
               user_identifier: str | None, origin: str | None = None) -> str | None:
    """After every turn: where this complaint stands. Protected complaints are taken out instead."""
    if draft.protected_case:
        await st.remove(interaction_id, draft.draft_id)
        return None
    return await st.save(interaction_id, draft.draft_id, {
        "origin": origin or st.mac("call", interaction_id), "complaint_ref": complaint_ref, "backend_session": backend_session,
        "language": draft.language, "stage": "confirm" if draft.ready_to_confirm else "collecting", "missing": draft.missing_details,
        "at": time.time()}, caller_number(user_identifier))

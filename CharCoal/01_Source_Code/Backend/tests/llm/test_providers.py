import types
import pytest

from app.config import Settings
from app.llm.base import LLMError
from app.llm.factory import get_llm
from app.llm.fake import FakeLLM
from app.llm.gemini import GeminiProvider
from app.llm.openai_provider import OpenAIProvider
from app.llm.schemas import AgentActionLLM, AuditLLM


def _audit(**kw):
    base = dict(category_id="C001", department_id="D001", priority="HIGH", sensitive=False, confidence=0.9,
                reasoning_summary="pothole on road")
    base.update(kw)
    return AuditLLM(**base)


def test_fake_returns_scripted_in_order():
    fake = FakeLLM({AuditLLM: [_audit(), _audit(confidence=0.4)]})
    assert fake.structured("s", "u", AuditLLM).confidence == 0.9
    assert fake.structured("s", "u", AuditLLM).confidence == 0.4
    assert fake.calls[0]["user"] == "u"


def test_fake_callable_and_error():
    fake = FakeLLM({AuditLLM: lambda system, user: _audit(reasoning_summary=user)})
    assert fake.structured("s", "hello", AuditLLM).reasoning_summary == "hello"
    with pytest.raises(LLMError):
        FakeLLM({}, raise_error=LLMError("quota")).structured("s", "u", AuditLLM)


def test_fake_without_script_raises_llmerror():
    with pytest.raises(LLMError):
        FakeLLM({}).structured("s", "u", AgentActionLLM)


class _Boom(Exception):
    pass


class _OpenAIStub:
    """Mimics client.chat.completions.create; behaviour chosen per test."""

    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.kw = kw
        b = self.behaviour
        if isinstance(b, Exception):
            raise b
        from types import SimpleNamespace

        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=b, refusal=None))])


@pytest.mark.parametrize("behaviour", [_Boom("429 rate limit"), TimeoutError("timed out"), "{bad json", '{"category_id": "C001"}'])
def test_openai_errors_raise_llmerror(behaviour):
    p = OpenAIProvider(model="gpt-test", client=_OpenAIStub(behaviour))
    with pytest.raises(LLMError):
        p.structured("s", "u", AuditLLM)


def test_openai_success_uses_json_schema():
    stub = _OpenAIStub(_audit().model_dump_json())
    out = OpenAIProvider(model="gpt-test", client=stub).structured("sys", "usr", AuditLLM)
    assert out.department_id == "D001"
    assert stub.kw["response_format"]["type"] == "json_schema"
    assert stub.kw["model"] == "gpt-test"


def test_groq_429_over_3s_raises_immediately_without_sleeping():
    from types import SimpleNamespace
    from app.llm.groq_provider import GroqProvider

    class _429(Exception):
        status_code = 429
        response = SimpleNamespace(headers={"retry-after": "12"})

    slept = []
    p = GroqProvider(model="openai/gpt-oss-120b", client=_OpenAIStub(_429("rate limit")), sleep=slept.append)
    with pytest.raises(LLMError, match="rate_limit_busy"):
        p.structured("s", "u", AuditLLM)
    assert slept == []


def test_groq_gpt_oss_passes_reasoning_effort_low_and_max_tokens():
    from app.llm.groq_provider import GroqProvider

    stub = _OpenAIStub(_audit().model_dump_json())
    p = GroqProvider(model="openai/gpt-oss-120b", client=stub, reasoning_effort="low", max_tokens=350)
    p.structured("sys", "usr", AuditLLM)
    assert stub.kw.get("reasoning_effort") == "low"
    assert stub.kw.get("max_tokens") == 350


class _GeminiStub:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.models = self

    def generate_content(self, **kw):
        b = self.behaviour
        if isinstance(b, Exception):
            raise b
        from types import SimpleNamespace

        return SimpleNamespace(text=b)


@pytest.mark.parametrize("behaviour", [_Boom("429 RESOURCE_EXHAUSTED"), TimeoutError(), "{bad json"])
def test_gemini_errors_raise_llmerror(behaviour):
    with pytest.raises(LLMError):
        GeminiProvider(model="gemini-test", client=_GeminiStub(behaviour)).structured("s", "u", AuditLLM)


def test_factory_selects_provider():
    assert get_llm(Settings(llm_provider="fake", hmac_secret="t")).name == "fake"
    assert isinstance(get_llm(Settings(llm_provider="openai", llm_model="m", hmac_secret="t", openai_api_key="k")), OpenAIProvider)
    with pytest.raises(ValueError):
        get_llm(Settings(llm_provider="nope", hmac_secret="t"))


def test_factory_ignores_model_from_another_provider():
    from app.config import Settings
    from app.llm.factory import get_llm, model_for

    assert model_for("gemini", "gpt-5.4-mini") == "gemini-2.5-flash"
    assert model_for("gemini", "gemini-2.5-pro") == "gemini-2.5-pro"
    assert model_for("openai", "gemini-2.5-flash") == "gpt-5.4-mini"
    assert model_for("openai", "gpt-5.4") == "gpt-5.4"
    llm = get_llm(Settings(hmac_secret="t", llm_provider="gemini", llm_model="gpt-5.4-mini", gemini_api_key="k"))
    assert llm.model == "gemini-2.5-flash"


class _RL(Exception):
    status_code = 429

    def __init__(self, code="rate_limit_exceeded", retry_after=None):
        super().__init__(code)
        self.body = {"error": {"code": code}} if code else None
        self.response = types.SimpleNamespace(headers={"retry-after": retry_after} if retry_after else {})


class _Completions:
    def __init__(self, errors):
        self.errors, self.calls = list(errors), 0

    def create(self, **kw):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        msg = types.SimpleNamespace(content='{"question": "Which taluka?"}', refusal=None)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


def _provider(errors, **kw):
    from app.llm.openai_provider import OpenAIProvider

    comp = _Completions(errors)
    client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=comp))
    sleeps = []
    return OpenAIProvider(model="m", client=client, sleep=sleeps.append, **kw), comp, sleeps


def test_llm_backoff_on_rate_limit_then_succeeds():
    from app.llm.schemas import FollowUpLLM

    p, comp, sleeps = _provider([_RL(), _RL()])
    assert p.structured("s", "u", FollowUpLLM).question == "Which taluka?"
    assert comp.calls == 3 and len(sleeps) == 2 and sleeps[1] > sleeps[0]


def test_llm_backoff_honours_retry_after():
    from app.llm.schemas import FollowUpLLM

    p, _, sleeps = _provider([_RL(retry_after="7")])
    p.structured("s", "u", FollowUpLLM)
    assert sleeps == [7.0]


def test_llm_insufficient_quota_not_retried():
    from app.llm.base import LLMError
    from app.llm.schemas import FollowUpLLM

    p, comp, sleeps = _provider([_RL(code="insufficient_quota")])
    with pytest.raises(LLMError):
        p.structured("s", "u", FollowUpLLM)
    assert comp.calls == 1 and sleeps == []


def test_llm_gives_up_after_max_retries():
    from app.llm.base import LLMError
    from app.llm.schemas import FollowUpLLM

    p, comp, _ = _provider([_RL()] * 10, max_retries=2)
    with pytest.raises(LLMError):
        p.structured("s", "u", FollowUpLLM)
    assert comp.calls == 3


def test_identical_calls_served_from_cache():
    from app.llm.schemas import FollowUpLLM

    p, comp, _ = _provider([])
    a = p.structured("s", "u", FollowUpLLM)
    b = p.structured("s", "u", FollowUpLLM)
    assert comp.calls == 1 and a == b
    p.structured("s", "other", FollowUpLLM)
    assert comp.calls == 2


def test_failures_are_not_cached():
    from app.llm.base import LLMError
    from app.llm.schemas import FollowUpLLM

    p, comp, _ = _provider([RuntimeError("boom")])
    with pytest.raises(LLMError):
        p.structured("s", "u", FollowUpLLM)
    p.structured("s", "u", FollowUpLLM)
    assert comp.calls == 2


def test_cache_is_bounded():
    from app.llm.schemas import FollowUpLLM

    p, comp, _ = _provider([], cache_size=2)
    for u in ("a", "b", "c", "a"):
        p.structured("s", u, FollowUpLLM)
    assert comp.calls == 4  # "a" was evicted

import pytest

import app.observability.tracing as tracing


def test_span_noop_without_keys(monkeypatch):
    monkeypatch.setattr(tracing, "get_langfuse", lambda: None)
    with tracing.span("router", input={"text": "hello"}) as s:
        s.update(output={"ok": True})  # must not raise


def test_span_skipped_when_dropped(monkeypatch):
    calls = []

    class FakeClient:
        def start_as_current_observation(self, **kw):
            calls.append(kw)
            raise AssertionError("span must not be created")

    monkeypatch.setattr(tracing, "get_langfuse", lambda: FakeClient())
    monkeypatch.setattr(tracing, "langfuse_mask", lambda data: tracing.DROPPED)
    before = tracing.dropped_count()
    with tracing.span("router", input={"text": "x"}) as s:
        s.update(output={"ok": True})
    assert calls == []
    assert tracing.dropped_count() == before + 1


def test_span_sends_masked_input(monkeypatch):
    seen = {}

    class FakeSpan:
        def update(self, **kw):
            seen["update"] = kw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class FakeClient:
        def start_as_current_observation(self, **kw):
            seen["start"] = kw
            return FakeSpan()

    monkeypatch.setattr(tracing, "get_langfuse", lambda: FakeClient())
    with tracing.span("router", input={"text": "call 9876543210", "lat": 19.0}) as s:
        s.update(output={"decision": "ROUTE"})
    assert "9876543210" not in str(seen["start"]) and "lat" not in str(seen["start"]["input"])
    assert seen["update"]["output"] == {"decision": "ROUTE"}


def _params(attrs):
    from types import SimpleNamespace

    return SimpleNamespace(spans={"s1": SimpleNamespace(attributes=attrs, instrumentation_scope_name="openai")})


def test_otel_mask_redacts_string_attributes_and_drops_gps():
    from langfuse.types import MaskOtelSpansResult

    res = tracing.mask_otel_spans(params=_params({
        "gen_ai.prompt.0.content": "My name is Ravi Patil, call 9876543210",
        "langfuse.observation.metadata.lat": "19.15",
        "gen_ai.usage.input_tokens": 12,
    }))
    assert isinstance(res, MaskOtelSpansResult)
    patch = res.span_patches["s1"]
    assert "9876543210" not in str(patch.set_attributes) and "Ravi" not in str(patch.set_attributes)
    assert "langfuse.observation.metadata.lat" in patch.delete_attributes


def test_otel_mask_leaves_clean_spans_unpatched():
    res = tracing.mask_otel_spans(params=_params({"gen_ai.usage.input_tokens": 12, "note": "road broken"}))
    assert "s1" not in res.span_patches


def test_otel_mask_raises_on_failure_so_batch_is_dropped(monkeypatch):
    import pytest

    monkeypatch.setattr(tracing, "langfuse_mask", lambda data: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(RuntimeError):
        tracing.mask_otel_spans(params=_params({"a": "call 9876543210"}))


class _FakeObs:
    def __init__(self, client):
        self.client = client

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def update(self, **kw):
        pass


class _FakeClient:
    def __init__(self):
        self.observations, self.public_calls = [], 0

    @staticmethod
    def create_trace_id(*, seed=None):
        import hashlib

        return hashlib.sha256(seed.encode()).hexdigest()[:32]

    def start_as_current_observation(self, **kw):
        self.observations.append(kw)
        return _FakeObs(self)

    def set_current_trace_as_public(self):
        self.public_calls += 1


@pytest.fixture
def fake_lf(monkeypatch):
    from app.observability import tracing

    client = _FakeClient()
    monkeypatch.setattr(tracing, "get_langfuse", lambda: client)
    return client


def test_spans_of_one_grievance_share_one_trace(fake_lf, monkeypatch):
    from app.observability import tracing

    monkeypatch.setattr(tracing, "_public_traces", lambda: False)
    for name in ("intake", "policy_guard", "dispatch"):
        with tracing.span(name, input={"grievance_id": "NS-000001"}, trace_key="NS-000001"):
            pass
    with tracing.span("intake", input={"grievance_id": "NS-000002"}, trace_key="NS-000002"):
        pass
    ids = [o["trace_context"]["trace_id"] for o in fake_lf.observations]
    assert len(set(ids[:3])) == 1 and ids[3] != ids[0] and len(ids[0]) == 32
    assert fake_lf.public_calls == 0


def test_public_flag_marks_trace_public(fake_lf, monkeypatch):
    from app.observability import tracing

    monkeypatch.setattr(tracing, "_public_traces", lambda: True)
    with tracing.span("dispatch", input={"grievance_id": "NS-1"}, trace_key="NS-1"):
        pass
    assert fake_lf.public_calls == 1


def test_span_without_trace_key_has_no_trace_context(fake_lf):
    from app.observability import tracing

    with tracing.span("smoke", input={"x": 1}):
        pass
    assert fake_lf.observations[0].get("trace_context") is None


def test_log_ai_groups_by_record_id(fake_lf, monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from sqlmodel import Session, SQLModel, create_engine

    from app.agents.logging import log_ai
    from app.observability import tracing

    monkeypatch.setattr(tracing, "_public_traces", lambda: False)
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        deps = SimpleNamespace(session=s, now=lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
        for tool in ("router", "auditor"):
            log_ai(deps, tool=tool, record_id="NS-000009", decision="X", confidence=0.5, summary="s", policy_rule=None)
    ids = {o["trace_context"]["trace_id"] for o in fake_lf.observations}
    assert len(ids) == 1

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

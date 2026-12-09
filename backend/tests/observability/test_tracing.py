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

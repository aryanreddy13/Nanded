import app.privacy.mask as mask_mod
from app.privacy.mask import DROPPED, langfuse_mask


def test_mask_nested_redaction():
    data = {"input": {"messages": ["call me at 9876543210", {"email": "x@y.com"}]}, "n": 3}
    out = langfuse_mask(data=data)
    flat = str(out)
    assert "9876543210" not in flat and "x@y.com" not in flat
    assert "[PHONE]" in flat and "[EMAIL]" in flat
    assert out["n"] == 3


def test_mask_strips_gps_and_raw_fields():
    data = {"lat": 19.1, "lon": 77.3, "taluka": "Loha", "audio": b"xx", "attachment": "file.jpg", "raw_prompt": "p"}
    out = langfuse_mask(data=data)
    assert out == {"taluka": "Loha"}


def test_mask_strips_gps_nested():
    out = langfuse_mask(data={"case": {"latitude": 19.1, "longitude": 77.3, "gps": "19.1,77.3", "locality": "Loha Town"}})
    assert out == {"case": {"locality": "Loha Town"}}


def test_mask_fails_closed_on_error(monkeypatch):
    def boom(_):
        raise RuntimeError("presidio down")

    monkeypatch.setattr(mask_mod, "redact", boom)
    assert langfuse_mask(data={"text": "hello"}) == DROPPED


def test_mask_blocks_residual_pii(monkeypatch):
    class Identity:
        def __init__(self, t):
            self.text = t

    monkeypatch.setattr(mask_mod, "redact", lambda t: Identity(t))
    assert langfuse_mask(data={"text": "call 9876543210"}) == DROPPED


def test_mask_plain_string():
    assert "[PHONE]" in langfuse_mask(data="call 9876543210")


def test_coarsen_location_returns_nearest_taluka():
    from pathlib import Path

    from app.domain.loader import load_domain
    from app.privacy.mask import coarsen_location

    d = load_domain("district", Path(__file__).resolve().parents[3])
    loha = next(l for l in d.localities if l.locality == "Loha Town")
    assert coarsen_location(loha.lat + 0.001, loha.lon - 0.001, d) == "Loha"

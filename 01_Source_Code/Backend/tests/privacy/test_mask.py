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


def test_mask_walks_pydantic_models_dataclasses_and_sets():
    from dataclasses import dataclass

    from pydantic import BaseModel

    class Draft(BaseModel):
        description: str
        lat: float

    @dataclass
    class Note:
        text: str

    out = langfuse_mask(data={"draft": Draft(description="My name is Ravi Patil", lat=19.1),
                              "note": Note(text="My name is Sunita Rao"), "tags": {"Mr Anil Kale"}})
    flat = str(out)
    assert "Ravi" not in flat and "Sunita" not in flat and "Anil" not in flat
    assert "lat" not in out["draft"]


def test_mask_unknown_object_fails_closed():
    class Opaque:
        def __str__(self):
            return "My name is Ravi Patil"

    assert langfuse_mask(data={"x": Opaque()}) == DROPPED


def test_mask_returns_copy_and_leaves_agent_data_intact():
    agent_state = {"description": "call 9876543210", "nested": {"text": "Mr Anil Kale"}}
    out = langfuse_mask(data=agent_state)
    assert agent_state == {"description": "call 9876543210", "nested": {"text": "Mr Anil Kale"}}
    assert "9876543210" not in str(out)


def test_app_startup_allowlists_domain_places(tmp_path):
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from app.privacy import redact as redact_mod

    with TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}", hmac_secret="t"))):
        assert {"Loha", "Ravi", "Shivaji Nagar"} <= redact_mod._place_allowlist

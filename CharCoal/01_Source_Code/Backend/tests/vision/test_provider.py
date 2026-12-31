from app.config import REPO_ROOT, Settings
from app.vision.base import VisionError
from app.vision.factory import get_vision

import pytest


def settings(**kw):
    return Settings(hmac_secret="t", llm_provider="fake", **kw)


def test_off_by_default():
    assert Settings.model_fields["vision_provider"].default == "off"
    assert get_vision(settings(vision_provider="off")) is None


def test_unknown_provider_is_refused():
    with pytest.raises(ValueError, match="VISION_PROVIDER"):
        get_vision(settings(vision_provider="cloud"))


def test_missing_weights_raise_vision_error_and_never_download(monkeypatch):
    from app.vision.siglip import SiglipVision

    v = SiglipVision(REPO_ROOT / "models" / "vision")
    monkeypatch.setattr(v, "_load_backbone", lambda: (_ for _ in ()).throw(OSError("no weights")))
    with pytest.raises(VisionError, match="get_vision_model"):
        v.read(b"x", "district")

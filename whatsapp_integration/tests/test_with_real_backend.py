"""The same conversations against the real backend code, on a private database, with a scripted AI and no network."""
import httpx
import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Grievance
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from app.main import create_app
from whatsapp_integration.tests.test_whatsapp_integration import PHONE, World, pin


def _read(system: str, user: str) -> IntakeDraftLLM:
    low = user.lower()
    private = "harass" in low
    placed = "nanded" in low
    return IntakeDraftLLM(language="en", category_id="C017" if private else "C001", description="reported problem in the city", taluka="Nanded" if placed else None, locality=None,
                          summary_en="a problem", english_text="a problem in the city", urgency="high", sentiment="calm", confidence=0.95, missing_details=[] if placed else ["taluka"])


@pytest.fixture
def real(tmp_path):
    app = create_app(Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}", hmac_secret="t", llm_provider="fake", embedder="hash", demo_mode=False),
                     seed=True, llm=FakeLLM({IntakeDraftLLM: _read}))
    from fastapi.testclient import TestClient
    with TestClient(app):
        w = World(tmp_path, backend=httpx.ASGITransport(app))
        w.db = lambda: Session(app.state.engine)
        yield w


def test_register_repeat_and_track(real):
    real.run("1", "there is a very big pothole on the main road")
    assert "taluka" in real.sent[-1]["text"].lower()
    out = real.say(pin(real))
    assert "YES" in out and "Nanded" in out
    out = real.say("yes")
    assert "NS-000001" in out
    with real.db() as s:
        g, = s.exec(select(Grievance)).all()
        assert g.category_id == "C001" and g.taluka == "Nanded" and g.citizen_hmac and PHONE not in g.citizen_hmac
    out = real.say("NS-000001")
    assert "*NS-000001*" in out and "Nanded" in out and "Target date" in out


def test_a_confidential_complaint_from_yes_to_status_with_its_code(real):
    assert "confidential" in real.say("1", "a man harasses women near the school in Nanded")
    real.run("yes")
    code = real.sent[-1]["text"].split("*")[1]
    with real.db() as s:
        g, = s.exec(select(Grievance)).all()
        assert g.sensitive and g.citizen_hmac is None and g.shield_token_hash and code not in g.shield_token_hash
    assert "private code" in real.say("NS-000001")
    assert "not right" in real.say("nonsense")
    assert "NS-000001" in real.say(code) and code not in real.disk()


def test_hinglish_is_accepted_by_the_real_backend(real):
    assert "HAAN" in real.say("hinglish", "1", "Nanded mein sadak par bada gadda hai, bahut kharab")
    assert "NS-000001" in real.say("haan")

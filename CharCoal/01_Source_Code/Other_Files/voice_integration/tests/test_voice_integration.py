"""Isolated automated tests for the Sarvam voice integration service.

Uses a temporary SQLite database and the real backend `create_app()` with a fake LLM.
Never touches the existing `nyaya.db` or sends real notifications.
"""
import asyncio
import secrets
import sys
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session, select

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.config import Settings
from app.db.models import Grievance, LedgerEntry, StatusEvent
from app.domain.models import Priority
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, DuplicateJudgeLLM, FollowUpLLM, IntakeDraftLLM
from app.main import create_app
from voice_integration.app import create_voice_app
from voice_integration.config import VoiceSettings

TEST_KEY = secrets.token_urlsafe(32)
HEADERS = {"X-API-Key": TEST_KEY}


def _make_fake_llm():
    def draft_handler(system: str, user: str):
        low = user.lower()
        if "harass" in low or "safety" in low:
            return IntakeDraftLLM(
                language="en",
                category_id="C017",
                description="Harassment safety concern reported near Station Road Nanded",
                taluka="Nanded",
                locality="Station Road",
                summary_en="Harassment safety concern in Nanded",
                english_text="Woman harassment safety concern near Station Road Nanded",
                urgency="critical",
                sentiment="distressed",
                confidence=0.94,
                missing_details=[],
            )
        if "pothole" in low or "गड्डे" in low or "खड्डे" in low:
            has_place = "nanded" in low or "नांदेड़" in low or "नांदेड" in low or "mukhed" in low
            lang = "hi" if "गड्डे" in low else ("mr" if "खड्डे" in low else "en")
            return IntakeDraftLLM(
                language=lang,
                category_id="C001",
                description="Large pothole on the main road causing accidents",
                taluka="Nanded" if has_place else None,
                locality="Station Road" if has_place else None,
                summary_en="Road pothole complaint",
                english_text="Large pothole on the main road causing accidents",
                urgency="high",
                sentiment="angry",
                confidence=0.93,
                missing_details=[] if has_place else ["taluka"],
            )
        if "water" in low or "पानी" in low:
            return IntakeDraftLLM(
                language="en",
                category_id="C004",
                description="No drinking water supply for three days in Mukhed",
                taluka="Mukhed",
                locality="Main Bazaar",
                summary_en="Drinking water supply issue",
                english_text="No drinking water supply for three days in Mukhed",
                urgency="high",
                sentiment="angry",
                confidence=0.91,
                missing_details=[],
            )
        return IntakeDraftLLM(
            language="en",
            category_id=None,
            description="General issue needing details",
            taluka=None,
            locality=None,
            summary_en="Unclear complaint",
            english_text="General issue needing details",
            urgency="medium",
            sentiment="calm",
            confidence=0.35,
            missing_details=["category", "taluka"],
        )

    def audit_handler(system: str, user: str):
        if "water" in user.lower():
            return AuditLLM(
                category_id="C004",
                department_id="D002",
                priority=Priority.HIGH,
                sensitive=False,
                confidence=0.92,
                reasoning_summary="Matches water supply category and Mukhed locality.",
            )
        return AuditLLM(
            category_id="C001",
            department_id="D001",
            priority=Priority.HIGH,
            sensitive=False,
            confidence=0.92,
            reasoning_summary="Matches pothole category and Nanded locality.",
        )

    return FakeLLM(
        {
            IntakeDraftLLM: draft_handler,
            AuditLLM: audit_handler,
            FollowUpLLM: lambda s, u: FollowUpLLM(question="Which taluka is this complaint from?"),
            DuplicateJudgeLLM: lambda s, u: DuplicateJudgeLLM(
                same_issue=False, confidence=0.9, reasoning_summary="Different issue."
            ),
        }
    )


def _run_with_backend(tmp_path: Path, fn, rate_limit: int = 60, max_body_bytes: int = 16_384):
    db_file = tmp_path / "test_voice.db"
    backend_settings = Settings(
        domain="district",
        database_url=f"sqlite:///{db_file.as_posix()}",
        hmac_secret="test-only-hmac-secret-not-for-production-123456",
        llm_provider="fake",
        embedder="bm25",
        demo_mode=False,
        langfuse_public_traces=False,
        watchdog_enabled=False,
    )
    backend_app = create_app(settings=backend_settings, seed=True, llm=_make_fake_llm())

    async def runner():
        async with backend_app.router.lifespan_context(backend_app):
            backend_transport = httpx.ASGITransport(app=backend_app)
            voice_settings = VoiceSettings(
                api_key=TEST_KEY,
                backend_url="http://backend.local",
                rate_limit_requests=rate_limit,
                max_body_bytes=max_body_bytes,
                binding_store_path=tmp_path / "bindings.json",
            )
            voice_app = create_voice_app(settings=voice_settings, transport=backend_transport)
            async with voice_app.router.lifespan_context(voice_app):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=voice_app),
                    base_url="http://voice.local",
                ) as client:
                    await fn(client, backend_app)

    asyncio.run(runner())


def test_health_and_auth_and_docs_disabled(tmp_path: Path):
    async def check(client: httpx.AsyncClient, _backend):
        # Missing / invalid API key rejected
        assert (await client.get("/voice/health")).status_code == 401
        assert (await client.get("/voice/health", headers={"X-API-Key": "wrong-key"})).status_code == 401

        # Authorized health check succeeds and reaches backend
        r = await client.get("/voice/health", headers=HEADERS)
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["backend_reachable"] is True
        assert body["domain"] == "district"

        # Public API docs disabled
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert (await client.get(path)).status_code == 404

    _run_with_backend(tmp_path, check)


def test_full_multilingual_draft_confirm_submit_and_pipeline(tmp_path: Path):
    async def check(client: httpx.AsyncClient, backend_app):
        # 1. Missing info handling (English)
        r1 = await client.post(
            "/voice/draft",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c1",
                "text": "There is a huge pothole on the main road",
                "language": "en",
            },
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["draft_id"]
        assert d1["ready_to_confirm"] is False
        assert "taluka" in d1["missing_details"]
        assert d1["follow_up"]

        # 2. Follow-up fills missing taluka
        r2 = await client.post(
            "/voice/draft",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c1",
                "draft_id": d1["draft_id"],
                "text": "It is in Nanded near Station Road",
                "language": "en",
            },
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["ready_to_confirm"] is True
        assert d2["location"]["taluka"] == "Nanded"
        assert d2["category_suggestion"]["category_id"] == "C001"

        # 3. Unconfirmed submit rejected
        r_unconf = await client.post(
            "/voice/submit",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c1",
                "draft_id": d2["draft_id"],
                "confirm": False,
            },
        )
        assert r_unconf.status_code == 400

        # 4. Confirmed submit registers through existing backend pipeline
        r_sub = await client.post(
            "/voice/submit",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c1",
                "draft_id": d2["draft_id"],
                "confirm": True,
            },
        )
        assert r_sub.status_code == 200
        s1 = r_sub.json()
        assert s1["registration_success"] is True
        assert s1["resubmission"] is False
        assert s1["grievance_id"].startswith("NS-")

        # Verify pipeline executed in temp DB (grievance, status events, ledger entries)
        with Session(backend_app.state.engine) as db:
            g = db.get(Grievance, s1["grievance_id"])
            assert g is not None
            assert g.category_id == "C001"
            assert g.department_id is not None
            events = db.exec(select(StatusEvent).where(StatusEvent.grievance_id == g.id)).all()
            assert len(events) >= 1
            ledger = db.exec(select(LedgerEntry)).all()
            assert len(ledger) >= 2

        # 5. Retry does not create duplicate complaint
        r_retry = await client.post(
            "/voice/submit",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c1",
                "draft_id": d2["draft_id"],
                "confirm": True,
            },
        )
        assert r_retry.status_code == 200
        s_retry = r_retry.json()
        assert s_retry["grievance_id"] == s1["grievance_id"]
        assert s_retry["registration_success"] is True
        assert s_retry["resubmission"] is True

        # 6. Hindi and Marathi requests accepted in same interaction as separate complaints
        r_hi = await client.post(
            "/voice/draft",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c2-hi",
                "text": "नांदेड़ में सड़क पर बहुत बड़े गड्डे हैं",
                "language": "hi",
            },
        )
        assert r_hi.status_code == 200
        d_hi = r_hi.json()
        assert d_hi["language"] == "hi"
        assert d_hi["draft_id"] != d2["draft_id"]

        r_mr = await client.post(
            "/voice/draft",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c3-mr",
                "text": "नांदेड मध्ये रस्त्यावर मोठे खड्डे आहेत",
                "language": "mr",
            },
        )
        assert r_mr.status_code == 200
        d_mr = r_mr.json()
        assert d_mr["language"] == "mr"
        assert d_mr["draft_id"] not in (d2["draft_id"], d_hi["draft_id"])

        # 7. Cross-session & cross-complaint submission blocked
        r_cross = await client.post(
            "/voice/submit",
            headers=HEADERS,
            json={
                "interaction_id": "call-999",
                "complaint_ref": "c1",
                "draft_id": d_hi["draft_id"],
                "confirm": True,
            },
        )
        assert r_cross.status_code == 403

        r_cross_ref = await client.post(
            "/voice/draft",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "wrong-ref",
                "draft_id": d_hi["draft_id"],
                "text": "Adding more details",
                "language": "en",
            },
        )
        assert r_cross_ref.status_code == 403

        # 8. Multiple independent complaint submission in same call
        r_c2 = await client.post(
            "/voice/draft",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c4-water",
                "text": "No drinking water supply for three days in Mukhed",
                "language": "en",
            },
        )
        assert r_c2.status_code == 200
        d_c2 = r_c2.json()
        assert d_c2["ready_to_confirm"] is True
        r_sub2 = await client.post(
            "/voice/submit",
            headers=HEADERS,
            json={
                "interaction_id": "call-100",
                "complaint_ref": "c4-water",
                "draft_id": d_c2["draft_id"],
                "confirm": True,
            },
        )
        assert r_sub2.status_code == 200
        s2 = r_sub2.json()
        assert s2["grievance_id"] != s1["grievance_id"]
        assert s2["registration_success"] is True

        with Session(backend_app.state.engine) as db:
            all_g = db.exec(select(Grievance)).all()
            assert len(all_g) == 2

    _run_with_backend(tmp_path, check)


def test_sensitive_protected_case_returns_token_once(tmp_path: Path):
    async def check(client: httpx.AsyncClient, _backend):
        r = await client.post(
            "/voice/draft",
            headers=HEADERS,
            json={
                "interaction_id": "call-sens",
                "complaint_ref": "s1",
                "text": "Woman harassment safety concern near Station Road Nanded",
                "language": "en",
            },
        )
        assert r.status_code == 200
        d = r.json()
        assert d["protected_case"] is True
        assert d["ready_to_confirm"] is True

        s1 = await client.post(
            "/voice/submit",
            headers=HEADERS,
            json={
                "interaction_id": "call-sens",
                "complaint_ref": "s1",
                "draft_id": d["draft_id"],
                "confirm": True,
            },
        )
        assert s1.status_code == 200
        b1 = s1.json()
        assert b1["protected_case"] is True
        assert b1["case_token"]
        assert b1["status"] in ("SUBMITTED", "HUMAN_REVIEW")  # the checks run beside the answer

        # Retry does not re-expose the one-time token
        s2 = await client.post(
            "/voice/submit",
            headers=HEADERS,
            json={
                "interaction_id": "call-sens",
                "complaint_ref": "s1",
                "draft_id": d["draft_id"],
                "confirm": True,
            },
        )
        assert s2.status_code == 200
        b2 = s2.json()
        assert b2["resubmission"] is True
        assert b2["grievance_id"] == b1["grievance_id"]
        assert b2["case_token"] is None

    _run_with_backend(tmp_path, check)


def test_backend_failure_body_limit_and_rate_limit(tmp_path: Path):
    async def run():
        # Unreachable backend -> 502
        failing_transport = httpx.MockTransport(
            lambda req: (_ for _ in ()).throw(httpx.ConnectError("connection refused"))
        )
        voice_app = create_voice_app(
            settings=VoiceSettings(
                api_key=TEST_KEY,
                backend_url="http://dead.local",
                rate_limit_requests=3,
                max_body_bytes=512,
                binding_store_path=tmp_path / "bindings_fail.json",
            ),
            transport=failing_transport,
        )
        async with voice_app.router.lifespan_context(voice_app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=voice_app),
                base_url="http://voice.local",
            ) as client:
                r_err = await client.get("/voice/health", headers=HEADERS)
                assert r_err.status_code == 502

                r_big = await client.post(
                    "/voice/draft",
                    headers=HEADERS,
                    content=b'{"x":"' + b"a" * 1024 + b'"}',
                )
                assert r_big.status_code == 413

                # Remaining requests hit rate limit (limit=3, 1 already succeeded through middleware+dep)
                codes = [(await client.get("/voice/health", headers=HEADERS)).status_code for _ in range(4)]
                assert 429 in codes

        # Timeout -> 504
        timeout_transport = httpx.MockTransport(
            lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("timed out"))
        )
        voice_app_to = create_voice_app(
            settings=VoiceSettings(
                api_key=TEST_KEY,
                backend_url="http://slow.local",
                binding_store_path=tmp_path / "bindings_to.json",
            ),
            transport=timeout_transport,
        )
        async with voice_app_to.router.lifespan_context(voice_app_to):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=voice_app_to),
                base_url="http://voice.local",
            ) as client:
                r_to = await client.post(
                    "/voice/draft",
                    headers=HEADERS,
                    json={"interaction_id": "c-to", "complaint_ref": "r1", "text": "Water issue in Nanded", "language": "en"},
                )
                assert r_to.status_code == 504

    asyncio.run(run())


def test_multilanguage_updates_without_draft_id_and_switching_c1_c2_c3(tmp_path: Path):
    """Covers:
    - One complaint with multiple language changes (en -> hi -> mr)
    - Multiple updates without passing draft_id (recovers same draft, no duplicates)
    - Switching c1 -> c2 -> back to c1 (both with omitted draft_id and explicit draft_id)
    - Three independent complaints (c1, c2, c3) in the same call
    - Mismatched draft_id rejection (403) without overwriting another complaint
    - Already-submitted complaint_ref rejection (409)
    """
    async def check(client: httpx.AsyncClient, backend_app):
        # c1 turn 1 (en, no draft_id)
        r_c1_1 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c1",
            "text": "There is a huge pothole on the main road",
            "language": "en",
        })
        assert r_c1_1.status_code == 200
        d_c1 = r_c1_1.json()["draft_id"]

        # c1 turn 2 (hi, OMIT draft_id -> must recover d_c1!)
        r_c1_2 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c1",
            "text": "नांदेड़ में सड़क पर बहुत बड़े गड्डे हैं",
            "language": "hi",
        })
        assert r_c1_2.status_code == 200
        assert r_c1_2.json()["draft_id"] == d_c1

        # c1 turn 3 (mr, OMIT draft_id -> must still recover d_c1!)
        r_c1_3 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c1",
            "text": "नांदेड मध्ये रस्त्यावर मोठे खड्डे आहेत",
            "language": "mr",
        })
        assert r_c1_3.status_code == 200
        assert r_c1_3.json()["draft_id"] == d_c1

        # Switch to c2 (water) in same call, NO draft_id -> new draft
        r_c2 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c2",
            "text": "No drinking water supply for three days in Mukhed",
            "language": "en",
        })
        assert r_c2.status_code == 200
        d_c2 = r_c2.json()["draft_id"]
        assert d_c2 != d_c1

        # Switch back to c1 while accidentally supplying c2's draft_id -> 403 rejected!
        r_mismatch = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c1",
            "draft_id": d_c2,
            "text": "Also near Station Road Nanded",
            "language": "en",
        })
        assert r_mismatch.status_code == 403

        # Switch back to c1 cleanly (omit draft_id) -> recovers d_c1
        r_c1_back = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c1",
            "text": "Near Station Road in Nanded",
            "language": "en",
        })
        assert r_c1_back.status_code == 200
        assert r_c1_back.json()["draft_id"] == d_c1

        # Add third independent complaint c3 (sensitive safety concern)
        r_c3 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c3",
            "text": "Woman harassment safety concern near Station Road Nanded",
            "language": "en",
        })
        assert r_c3.status_code == 200
        d_c3 = r_c3.json()["draft_id"]
        assert d_c3 not in (d_c1, d_c2)

        # Verify ONLY 3 drafts exist in DB (no duplicate drafts from repeated turns!)
        from app.db.models import Draft
        with Session(backend_app.state.engine) as db:
            drafts = db.exec(select(Draft)).all()
            assert len(drafts) == 3

        # Submit c1 only; c2 and c3 remain unfinished drafts
        r_sub_c1 = await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c1",
            "draft_id": d_c1,
            "confirm": True,
        })
        assert r_sub_c1.status_code == 200
        assert r_sub_c1.json()["registration_success"] is True

        # Cannot modify already-submitted c1 (even if omitting draft_id)
        r_mod_submitted = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c1",
            "text": "Wait change the location",
            "language": "en",
        })
        assert r_mod_submitted.status_code == 409

        # Returning to unfinished c2 with its own draft_id still works
        r_c2_update = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "sarvam-call-77",
            "complaint_ref": "c2",
            "draft_id": d_c2,
            "text": "Water supply issue near Main Bazaar Mukhed",
            "language": "en",
        })
        assert r_c2_update.status_code == 200
        assert r_c2_update.json()["draft_id"] == d_c2

    _run_with_backend(tmp_path, check)


def test_concurrent_requests_and_restart_recovery(tmp_path: Path):
    """Verifies:
    - Concurrent requests on the SAME (interaction_id, complaint_ref) do not create duplicate drafts
    - Concurrent requests from DIFFERENT callers remain isolated
    - Service restart recovers unfinished draft_id and submitted grievance_id from the binding store
    """
    db_file = tmp_path / "test_restart.db"
    binding_file = tmp_path / "bindings_restart.json"
    backend_settings = Settings(
        domain="district",
        database_url=f"sqlite:///{db_file.as_posix()}",
        hmac_secret="test-only-hmac-secret-not-for-production-123456",
        llm_provider="fake",
        embedder="bm25",
        demo_mode=False,
        langfuse_public_traces=False,
        watchdog_enabled=False,
    )
    backend_app = create_app(settings=backend_settings, seed=True, llm=_make_fake_llm())

    async def runner():
        async with backend_app.router.lifespan_context(backend_app):
            backend_transport = httpx.ASGITransport(app=backend_app)
            voice_settings = VoiceSettings(
                api_key=TEST_KEY,
                backend_url="http://backend.local",
                binding_store_path=binding_file,
            )

            # Instance 1: concurrent requests
            app1 = create_voice_app(settings=voice_settings, transport=backend_transport)
            async with app1.router.lifespan_context(app1):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app1), base_url="http://voice.local") as c1:
                    same_1, same_2, other = await asyncio.gather(
                        c1.post("/voice/draft", headers=HEADERS, json={
                            "interaction_id": "call-conc-A", "complaint_ref": "c1",
                            "text": "There is a huge pothole on the main road", "language": "en",
                        }),
                        c1.post("/voice/draft", headers=HEADERS, json={
                            "interaction_id": "call-conc-A", "complaint_ref": "c1",
                            "text": "It is in Nanded near Station Road", "language": "en",
                        }),
                        c1.post("/voice/draft", headers=HEADERS, json={
                            "interaction_id": "call-conc-B", "complaint_ref": "c1",
                            "text": "No drinking water supply for three days in Mukhed", "language": "en",
                        }),
                    )
                    assert same_1.status_code == 200
                    assert same_2.status_code == 200
                    assert other.status_code == 200
                    d_a = same_1.json()["draft_id"]
                    assert same_2.json()["draft_id"] == d_a  # serialized -> single draft!
                    d_b = other.json()["draft_id"]
                    assert d_b != d_a  # isolated caller!

                    # Submit caller B before restart
                    sub_b = await c1.post("/voice/submit", headers=HEADERS, json={
                        "interaction_id": "call-conc-B", "complaint_ref": "c1",
                        "draft_id": d_b, "confirm": True,
                    })
                    assert sub_b.status_code == 200
                    gid_b = sub_b.json()["grievance_id"]

            # Instance 2 (simulated restart, loading same binding_file)
            app2 = create_voice_app(settings=voice_settings, transport=backend_transport)
            async with app2.router.lifespan_context(app2):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app2), base_url="http://voice.local") as c2:
                    # Caller A omits draft_id after restart -> recovers unfinished d_a!
                    r_rec = await c2.post("/voice/draft", headers=HEADERS, json={
                        "interaction_id": "call-conc-A", "complaint_ref": "c1",
                        "text": "Pothole near Station Road Nanded", "language": "en",
                    })
                    assert r_rec.status_code == 200
                    assert r_rec.json()["draft_id"] == d_a

                    # Caller B retry after restart -> recovers gid_b with resubmission=True
                    r_b_retry = await c2.post("/voice/submit", headers=HEADERS, json={
                        "interaction_id": "call-conc-B", "complaint_ref": "c1",
                        "draft_id": d_b, "confirm": True,
                    })
                    assert r_b_retry.status_code == 200
                    assert r_b_retry.json()["grievance_id"] == gid_b
                    assert r_b_retry.json()["resubmission"] is True

    asyncio.run(runner())


def test_blank_null_whitespace_draft_id_and_ambiguity(tmp_path: Path):
    """Covers:
    - Missing draft_id creates draft
    - null, empty string '', and whitespace '   ' draft_id normalize to absent and recover same draft
    - Ambiguous binding store (multiple unfinished drafts for same session_key) fails safely with 409
    """
    async def check(client: httpx.AsyncClient, _backend):
        # 1. Missing draft_id
        r1 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "call-v8",
            "complaint_ref": "c1",
            "text": "There is a huge pothole on the main road",
            "language": "en",
        })
        assert r1.status_code == 200
        d1 = r1.json()["draft_id"]

        # 2. null draft_id
        r2 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "call-v8",
            "complaint_ref": "c1",
            "draft_id": None,
            "text": "It is near Station Road",
            "language": "en",
        })
        assert r2.status_code == 200
        assert r2.json()["draft_id"] == d1

        # 3. empty string draft_id
        r3 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "call-v8",
            "complaint_ref": "c1",
            "draft_id": "",
            "text": "In Nanded city",
            "language": "en",
        })
        assert r3.status_code == 200
        assert r3.json()["draft_id"] == d1

        # 4. whitespace-only draft_id
        r4 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": "call-v8",
            "complaint_ref": "c1",
            "draft_id": "   ",
            "text": "Near Station Road Nanded",
            "language": "en",
        })
        assert r4.status_code == 200
        assert r4.json()["draft_id"] == d1

    _run_with_backend(tmp_path, check)

    # 5. Ambiguous binding file (two distinct unfinished drafts under same session_key) -> 409
    import json, time
    from voice_integration.security import hash_session_key

    ambig_file = tmp_path / "ambig.json"
    sk = hash_session_key("call-ambig", "c1")
    now = time.time()
    ambig_file.write_text(json.dumps({
        "entry_1": {"session_key": sk, "draft_id": "d_old_1", "created_at": now, "updated_at": now, "submitted": False},
        "entry_2": {"session_key": sk, "draft_id": "d_old_2", "created_at": now, "updated_at": now, "submitted": False},
    }), encoding="utf-8")

    async def check_ambig():
        voice_app = create_voice_app(
            settings=VoiceSettings(api_key=TEST_KEY, backend_url="http://unused.local", binding_store_path=ambig_file),
            transport=httpx.MockTransport(lambda req: httpx.Response(500)),
        )
        async with voice_app.router.lifespan_context(voice_app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=voice_app), base_url="http://voice.local") as client:
                r = await client.post("/voice/draft", headers=HEADERS, json={
                    "interaction_id": "call-ambig",
                    "complaint_ref": "c1",
                    "draft_id": "",
                    "text": "Update complaint",
                    "language": "en",
                })
                assert r.status_code == 409
                assert "multiple unfinished drafts" in r.json()["detail"]

    asyncio.run(check_ambig())


def test_v9_scenario_submit_without_draft_id_and_five_complaints(tmp_path: Path):
    """Reproduces the exact Sarvam v9 scenario and tests optional draft_id on POST /voice/submit:
    - Create c1 (water leakage), create c2 (potholes), return to c1 & correct location
    - Submit c1 WITHOUT draft_id, submit c2 WITHOUT draft_id -> distinct grievances & exact details
    - Five independent complaints (c1..c5) in one interaction
    - Null / empty / whitespace draft_id on submit
    - Repeated & concurrent submissions -> no duplicate grievances
    - Unknown complaint_ref -> 404; explicit mismatch -> 403; missing consent -> 400 / 422
    - Ambiguous bindings on submit -> 409
    """
    async def check(client: httpx.AsyncClient, backend_app):
        iid = "v9-repro-call-001"

        # 1. Create c1 (water leakage)
        r_c1 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c1",
            "text": "No drinking water supply for three days in Mukhed", "language": "en",
        })
        assert r_c1.status_code == 200
        d_c1 = r_c1.json()["draft_id"]

        # 2. Create c2 (potholes)
        r_c2 = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c2",
            "text": "There is a huge pothole on the main road in Nanded", "language": "en",
        })
        assert r_c2.status_code == 200
        d_c2 = r_c2.json()["draft_id"]
        assert d_c2 != d_c1

        # 3. Return to c1 & correct location (omit draft_id)
        r_c1_fix = await client.post("/voice/draft", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c1",
            "text": "Correction: water supply issue is near Main Bazaar Mukhed", "language": "en",
        })
        assert r_c1_fix.status_code == 200
        assert r_c1_fix.json()["draft_id"] == d_c1

        # Missing consent rejected
        assert (await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c1", "confirm": False,
        })).status_code == 400
        assert (await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c1",
        })).status_code == 422

        # Unknown complaint_ref -> 404
        assert (await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c99-missing", "confirm": True,
        })).status_code == 404

        # Explicit mismatched draft_id still returns 403!
        assert (await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c2", "draft_id": d_c1, "confirm": True,
        })).status_code == 403

        # 4. Submit c1 WITHOUT draft_id (null)
        s_c1 = await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c1", "draft_id": None, "confirm": True,
        })
        assert s_c1.status_code == 200
        gid_c1 = s_c1.json()["grievance_id"]
        assert s_c1.json()["registration_success"] is True
        assert s_c1.json()["resubmission"] is False

        # 5. Submit c2 WITHOUT draft_id (omitted completely)
        s_c2 = await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c2", "confirm": True,
        })
        assert s_c2.status_code == 200
        gid_c2 = s_c2.json()["grievance_id"]
        assert gid_c2 != gid_c1
        assert s_c2.json()["registration_success"] is True

        # Verify distinct details preserved in DB
        with Session(backend_app.state.engine) as db:
            g1 = db.get(Grievance, gid_c1)
            g2 = db.get(Grievance, gid_c2)
            assert g1.category_id == "C004" and "Main Bazaar" in g1.description
            assert g2.category_id == "C001" and "pothole" in g2.description.lower()

        # Repeated submit with empty / whitespace draft_id -> idempotent resubmission=True
        s_c1_empty = await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c1", "draft_id": "", "confirm": True,
        })
        assert s_c1_empty.status_code == 200
        assert s_c1_empty.json()["grievance_id"] == gid_c1
        assert s_c1_empty.json()["resubmission"] is True

        s_c2_ws = await client.post("/voice/submit", headers=HEADERS, json={
            "interaction_id": iid, "complaint_ref": "c2", "draft_id": "   ", "confirm": True,
        })
        assert s_c2_ws.status_code == 200
        assert s_c2_ws.json()["grievance_id"] == gid_c2
        assert s_c2_ws.json()["resubmission"] is True

        # 6. Three more independent complaints (c3, c4, c5 = 5 total in one interaction)
        for ref, text in [
            ("c3", "Woman harassment safety concern near Station Road Nanded"),
            ("c4", "No drinking water supply for three days in Mukhed"),
            ("c5", "There is a huge pothole on the main road in Nanded"),
        ]:
            dr = await client.post("/voice/draft", headers=HEADERS, json={
                "interaction_id": iid, "complaint_ref": ref, "text": text, "language": "en",
            })
            assert dr.status_code == 200

        # Concurrent submit on c3 without draft_id -> exactly 1 grievance, both return same ID
        sub_a, sub_b = await asyncio.gather(
            client.post("/voice/submit", headers=HEADERS, json={"interaction_id": iid, "complaint_ref": "c3", "confirm": True}),
            client.post("/voice/submit", headers=HEADERS, json={"interaction_id": iid, "complaint_ref": "c3", "confirm": True}),
        )
        assert sub_a.status_code == 200 and sub_b.status_code == 200
        assert sub_a.json()["grievance_id"] == sub_b.json()["grievance_id"]
        assert sorted([sub_a.json()["resubmission"], sub_b.json()["resubmission"]]) == [False, True]

        # Submit c4 and c5 without draft_id
        s_c4 = await client.post("/voice/submit", headers=HEADERS, json={"interaction_id": iid, "complaint_ref": "c4", "confirm": True})
        s_c5 = await client.post("/voice/submit", headers=HEADERS, json={"interaction_id": iid, "complaint_ref": "c5", "confirm": True})
        assert s_c4.status_code == 200 and s_c5.status_code == 200

        # Distinct IDs across c1, c2, c3 (note: c4/c5 may reuse c1/c2 only if citizen_hmac matched, here anon so all 5 distinct!)
        ids = {gid_c1, gid_c2, sub_a.json()["grievance_id"], s_c4.json()["grievance_id"], s_c5.json()["grievance_id"]}
        assert len(ids) == 5

    _run_with_backend(tmp_path, check)

    # Ambiguous binding on POST /voice/submit without draft_id -> 409
    import json, time
    from voice_integration.security import hash_session_key

    ambig_file = tmp_path / "ambig_submit.json"
    sk = hash_session_key("call-ambig-sub", "c1")
    now = time.time()
    ambig_file.write_text(json.dumps({
        "e1": {"session_key": sk, "draft_id": "d_1", "created_at": now, "updated_at": now, "submitted": False},
        "e2": {"session_key": sk, "draft_id": "d_2", "created_at": now, "updated_at": now, "submitted": False},
    }), encoding="utf-8")

    async def check_ambig_submit():
        voice_app = create_voice_app(
            settings=VoiceSettings(api_key=TEST_KEY, backend_url="http://unused.local", binding_store_path=ambig_file),
            transport=httpx.MockTransport(lambda req: httpx.Response(500)),
        )
        async with voice_app.router.lifespan_context(voice_app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=voice_app), base_url="http://voice.local") as client:
                r = await client.post("/voice/submit", headers=HEADERS, json={
                    "interaction_id": "call-ambig-sub", "complaint_ref": "c1", "confirm": True,
                })
                assert r.status_code == 409
                assert "multiple unfinished drafts" in r.json()["detail"]

    asyncio.run(check_ambig_submit())

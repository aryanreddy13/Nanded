"""Lightweight FastAPI adapter for Sarvam Voice Agents (Samvaad).

Proxies exclusively to the existing Nyaya Setu backend APIs on 127.0.0.1:8000.
Does not touch nyaya.db directly or duplicate business logic.
"""
import logging
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, status

from voice_integration.config import VoiceSettings, get_voice_settings
from voice_integration.schemas import (
    CategoryInfo,
    HealthOut,
    LocationInfo,
    VoiceDraftIn,
    VoiceDraftOut,
    VoiceSubmitIn,
    VoiceSubmitOut,
)
from voice_integration.security import (
    BodySizeLimitMiddleware,
    DraftRegistry,
    SessionLockPool,
    SlidingWindowRateLimiter,
    hash_session_key,
    short_log_id,
    verify_api_key,
)
from voice_integration.mobile_voice import make_mobile_voice_router
from voice_integration.tracking import make_tracking_router

# Log only metadata (status, latency, anonymized tag). Never log complaints, phone numbers, tokens, or API keys.
log = logging.getLogger("nyaya.voice_integration")


def _check_rate_limit(request: Request) -> None:
    limiter: SlidingWindowRateLimiter = request.app.state.rate_limiter
    client_ip = request.client.host if request.client else "unknown"
    if not limiter.allow(client_ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="rate limit exceeded",
        )


def _backend_error_detail(resp: httpx.Response, fallback: str) -> str:
    try:
        data = resp.json()
    except ValueError:
        return fallback
    detail = data.get("detail")
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict):
        inner = detail.get("detail") or detail.get("message")
        if isinstance(inner, str):
            return inner
    return fallback


def create_voice_app(
    settings: VoiceSettings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    cfg = settings or get_voice_settings()
    base_url = cfg.backend_url.rstrip("/")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        timeout = httpx.Timeout(cfg.backend_timeout_s, connect=cfg.backend_connect_timeout_s)
        async with httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport) as client:
            app.state.http = client
            yield

    app = FastAPI(
        title="Nyaya Setu Voice Integration",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.rate_limiter = SlidingWindowRateLimiter(cfg.rate_limit_requests, cfg.rate_limit_window_s)
    app.state.registry = DraftRegistry(store_path=cfg.binding_store_path, ttl_s=cfg.binding_ttl_s)
    app.state.session_locks = SessionLockPool()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=cfg.max_body_bytes)

    auth_deps = [Depends(verify_api_key), Depends(_check_rate_limit)]

    @app.get("/voice/health", response_model=HealthOut, dependencies=auth_deps)
    async def voice_health(request: Request) -> HealthOut:
        t0 = time.perf_counter()
        client: httpx.AsyncClient = request.app.state.http
        try:
            resp = await client.get("/health")
        except httpx.RequestError as exc:
            log.warning("voice_health backend_error=%s latency_ms=%.1f", type(exc).__name__, (time.perf_counter() - t0) * 1000)
            raise HTTPException(status_code=502, detail="existing backend is unreachable") from exc

        if resp.status_code != 200:
            log.warning("voice_health backend_status=%d latency_ms=%.1f", resp.status_code, (time.perf_counter() - t0) * 1000)
            raise HTTPException(status_code=502, detail="existing backend returned an error")

        data = resp.json()
        log.info("voice_health status=200 latency_ms=%.1f", (time.perf_counter() - t0) * 1000)
        return HealthOut(status="ok", backend_reachable=True, domain=data.get("domain"))

    @app.post("/voice/draft", response_model=VoiceDraftOut, dependencies=auth_deps)
    async def voice_draft(body: VoiceDraftIn, request: Request) -> VoiceDraftOut:
        t0 = time.perf_counter()
        session_key = hash_session_key(body.interaction_id, body.complaint_ref)
        tag = short_log_id(session_key)
        registry: DraftRegistry = request.app.state.registry
        locks: SessionLockPool = request.app.state.session_locks

        async with locks.get(session_key):
            effective_draft_id = body.draft_id
            recovered = False
            existing_for_session = registry.get_by_session(session_key)

            if effective_draft_id:
                binding, state = registry.get_for_session(session_key, effective_draft_id)
                if state == "mismatch":
                    log.warning("voice_draft tag=%s status=403 reason=cross_session_draft", tag)
                    raise HTTPException(
                        status_code=403,
                        detail=(
                            "draft_id belongs to a different interaction or complaint_ref; "
                            "omit draft_id to resume or create the draft for this complaint_ref"
                        ),
                    )
                if binding and binding.submitted:
                    log.warning("voice_draft tag=%s status=409 reason=already_submitted", tag)
                    raise HTTPException(
                        status_code=409,
                        detail="draft already submitted; use a new complaint_ref for a new complaint",
                    )
                if (
                    existing_for_session is not None
                    and existing_for_session.draft_id != effective_draft_id
                ):
                    if existing_for_session.submitted:
                        log.warning("voice_draft tag=%s status=409 reason=complaint_ref_submitted", tag)
                        raise HTTPException(
                            status_code=409,
                            detail="complaint_ref is already submitted; use a new complaint_ref for a new complaint",
                        )
                    log.warning("voice_draft tag=%s status=409 reason=session_has_other_draft", tag)
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "a different unfinished draft already exists for this complaint_ref; "
                            "omit draft_id or pass the matching draft_id to continue it"
                        ),
                    )
            elif existing_for_session is not None:
                if registry.is_ambiguous(session_key):
                    log.warning("voice_draft tag=%s status=409 reason=ambiguous_drafts", tag)
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "multiple unfinished drafts exist for this complaint_ref; "
                            "provide the explicit draft_id to continue safely"
                        ),
                    )
                if existing_for_session.submitted:
                    log.warning("voice_draft tag=%s status=409 reason=complaint_ref_submitted", tag)
                    raise HTTPException(
                        status_code=409,
                        detail="complaint_ref is already submitted; use a new complaint_ref for a new complaint",
                    )
                effective_draft_id = existing_for_session.draft_id
                recovered = True

            payload: dict = {
                "session_id": session_key,
                "text": body.text,
                "language": body.language,
                "is_voice": True,
            }
            if effective_draft_id:
                payload["draft_id"] = effective_draft_id

            client: httpx.AsyncClient = request.app.state.http
            try:
                resp = await client.post("/api/intake/draft", json=payload)
            except httpx.TimeoutException as exc:
                log.warning("voice_draft tag=%s status=504 latency_ms=%.1f", tag, (time.perf_counter() - t0) * 1000)
                raise HTTPException(status_code=504, detail="existing backend timed out") from exc
            except httpx.RequestError as exc:
                log.warning("voice_draft tag=%s status=502 error=%s", tag, type(exc).__name__)
                raise HTTPException(status_code=502, detail="existing backend is unreachable") from exc

            if resp.status_code != 200:
                detail = _backend_error_detail(resp, "failed to process draft")
                mapped = resp.status_code if resp.status_code in (400, 404, 409, 422) else 502
                log.warning("voice_draft tag=%s status=%d latency_ms=%.1f", tag, mapped, (time.perf_counter() - t0) * 1000)
                raise HTTPException(status_code=mapped, detail=detail)

            data = resp.json()
            draft_id = str(data.get("draft_id") or "")
            if not draft_id:
                raise HTTPException(status_code=502, detail="backend did not return a draft_id")

            if not registry.bind(session_key, draft_id):
                raise HTTPException(status_code=403, detail="draft binding conflict")

        cat_raw = data.get("category_suggestion")
        cat = (
            CategoryInfo(
                category_id=str(cat_raw["category_id"]),
                label=str(cat_raw["label"]),
                confidence=float(cat_raw["confidence"]),
            )
            if isinstance(cat_raw, dict) and cat_raw.get("category_id")
            else None
        )
        loc_raw = data.get("location") or {}
        loc = LocationInfo(
            taluka=loc_raw.get("taluka"),
            locality=loc_raw.get("locality"),
            out_of_jurisdiction=bool(data.get("out_of_jurisdiction")),
            allow_unverified_location=bool(data.get("allow_unverified_location")),
            detected_place=data.get("detected_place"),
        )
        out = VoiceDraftOut(
            draft_id=draft_id,
            language=str(data.get("language") or body.language),
            ready_to_confirm=bool(data.get("ready_to_confirm")),
            missing_details=[str(x) for x in (data.get("missing_details") or [])],
            follow_up=data.get("follow_up"),
            reply_text=str(data.get("reply_text") or ""),
            category_suggestion=cat,
            location=loc,
            emergency=bool(data.get("emergency")),
            emergency_banner=data.get("emergency_banner"),
            protected_case=bool(data.get("shield")),
        )
        log.info(
            "voice_draft tag=%s status=200 recovered=%s ready=%s emergency=%s protected=%s latency_ms=%.1f",
            tag,
            recovered,
            out.ready_to_confirm,
            out.emergency,
            out.protected_case,
            (time.perf_counter() - t0) * 1000,
        )
        return out

    @app.post("/voice/submit", response_model=VoiceSubmitOut, dependencies=auth_deps)
    async def voice_submit(body: VoiceSubmitIn, request: Request) -> VoiceSubmitOut:
        t0 = time.perf_counter()
        if body.confirm is not True:
            raise HTTPException(status_code=400, detail="explicit caller confirmation is required (confirm: true)")

        session_key = hash_session_key(body.interaction_id, body.complaint_ref)
        tag = short_log_id(session_key)
        registry: DraftRegistry = request.app.state.registry
        locks: SessionLockPool = request.app.state.session_locks

        async with locks.get(session_key):
            resolved = False
            if body.draft_id is None:
                if registry.is_ambiguous(session_key):
                    log.warning("voice_submit tag=%s status=409 reason=ambiguous_drafts", tag)
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "multiple unfinished drafts exist for this complaint_ref; "
                            "provide the explicit draft_id to submit safely"
                        ),
                    )
                binding = registry.get_by_session(session_key)
                if binding is None:
                    log.warning("voice_submit tag=%s status=404 reason=no_draft_for_session", tag)
                    raise HTTPException(
                        status_code=404,
                        detail="no draft found for this interaction and complaint reference",
                    )
                effective_draft_id = binding.draft_id
                resolved = True
            else:
                binding, state = registry.get_for_session(session_key, body.draft_id)
                if state == "mismatch":
                    log.warning("voice_submit tag=%s status=403 reason=cross_session_draft", tag)
                    raise HTTPException(status_code=403, detail="draft does not belong to this interaction and complaint reference")
                if state == "unbound":
                    log.warning("voice_submit tag=%s status=403 reason=unbound_draft", tag)
                    raise HTTPException(status_code=403, detail="draft is not registered to this interaction and complaint reference")
                effective_draft_id = body.draft_id

            if binding and binding.submitted and binding.grievance_id:
                log.info("voice_submit tag=%s status=200 resolved=%s resubmission=true cached=true", tag, resolved)
                return VoiceSubmitOut(
                    grievance_id=binding.grievance_id,
                    status=binding.grievance_status or "SUBMITTED",
                    registration_success=True,
                    resubmission=True,
                    protected_case=binding.protected_case,
                    case_token=None,
                )

            client: httpx.AsyncClient = request.app.state.http
            payload = {
                "draft_id": effective_draft_id,
                "confirm": True,
                "allow_unverified_location": body.allow_unverified_location,
            }
            try:
                resp = await client.post("/api/grievances", json=payload)
            except httpx.TimeoutException as exc:
                log.warning("voice_submit tag=%s status=504 latency_ms=%.1f", tag, (time.perf_counter() - t0) * 1000)
                raise HTTPException(status_code=504, detail="existing backend timed out") from exc
            except httpx.RequestError as exc:
                log.warning("voice_submit tag=%s status=502 error=%s", tag, type(exc).__name__)
                raise HTTPException(status_code=502, detail="existing backend is unreachable") from exc

            if resp.status_code in (200, 201):
                data = resp.json()
                gid = str(data.get("grievance_id") or "")
                if not gid:
                    raise HTTPException(status_code=502, detail="backend did not return a grievance_id")
                g_status = str(data.get("status") or "SUBMITTED")
                resub = bool(data.get("resubmission"))
                case_token = data.get("case_token")
                protected = bool(case_token)
                registry.mark_submitted(session_key, effective_draft_id, gid, g_status, protected_case=protected)
                log.info(
                    "voice_submit tag=%s status=%d resolved=%s resubmission=%s protected=%s latency_ms=%.1f",
                    tag,
                    resp.status_code,
                    resolved,
                    resub,
                    protected,
                    (time.perf_counter() - t0) * 1000,
                )
                return VoiceSubmitOut(
                    grievance_id=gid,
                    status=g_status,
                    registration_success=True,
                    resubmission=resub,
                    protected_case=protected,
                    case_token=case_token,
                )

            if resp.status_code == 409:
                data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                detail = data.get("detail") if isinstance(data, dict) else {}
                if isinstance(detail, dict) and detail.get("grievance_id"):
                    gid = str(detail["grievance_id"])
                    registry.mark_submitted(session_key, effective_draft_id, gid, "ALREADY_SUBMITTED")
                    log.info("voice_submit tag=%s status=200 resolved=%s resubmission=true backend_409=true", tag, resolved)
                    return VoiceSubmitOut(
                        grievance_id=gid,
                        status="ALREADY_SUBMITTED",
                        registration_success=True,
                        resubmission=True,
                        protected_case=False,
                        case_token=None,
                    )
                msg = _backend_error_detail(resp, "draft cannot be submitted yet")
                log.warning("voice_submit tag=%s status=409 latency_ms=%.1f", tag, (time.perf_counter() - t0) * 1000)
                raise HTTPException(status_code=409, detail=msg)

            msg = _backend_error_detail(resp, "failed to submit grievance")
            mapped = resp.status_code if resp.status_code in (400, 404, 422) else 502
            log.warning("voice_submit tag=%s status=%d latency_ms=%.1f", tag, mapped, (time.perf_counter() - t0) * 1000)
            raise HTTPException(status_code=mapped, detail=msg)

    app.include_router(
        make_tracking_router(
            backend_base_url=base_url,
            api_key=cfg.api_key,
            transport=transport,
        ),
        dependencies=[Depends(_check_rate_limit)],
    )
    app.include_router(make_mobile_voice_router())

    return app

"""Lightweight FastAPI adapter for Sarvam Voice Agents (Samvaad).

Proxies exclusively to the existing Nyaya Setu backend APIs on 127.0.0.1:8000.
Does not touch nyaya.db directly or duplicate business logic.
"""
import logging
import time
from contextlib import AsyncExitStack, asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, status

from voice_integration.config import VoiceSettings, get_voice_settings
from voice_integration.mobile_voice import make_mobile_voice_router
from voice_integration.recovery import RecoveryStore, keep, kind_of, make_recovery_router, open_redis
from voice_integration.same import SameProblem
from voice_integration.schemas import (
    HealthOut,
    VoiceAnswersIn,
    VoiceDraftIn,
    VoiceDraftOut,
    VoiceSubmitIn,
    VoiceSubmitOut,
    draft_out,
    needs_info_submit_out,
    supervisor_review_status,
)
from voice_integration.security import (
    BodySizeLimitMiddleware,
    DraftBinding,
    DraftRegistry,
    SessionLockPool,
    SlidingWindowRateLimiter,
    hash_session_key,
    short_log_id,
    verify_api_key,
)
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


async def _post_backend(client: httpx.AsyncClient, path: str, payload: dict, tag: str, op: str, t0: float) -> httpx.Response:
    try:
        return await client.post(path, json=payload)
    except httpx.TimeoutException as exc:
        log.warning("%s tag=%s status=504 latency_ms=%.1f", op, tag, (time.perf_counter() - t0) * 1000)
        raise HTTPException(status_code=504, detail="existing backend timed out") from exc
    except httpx.RequestError as exc:
        log.warning("%s tag=%s status=502 error=%s", op, tag, type(exc).__name__)
        raise HTTPException(status_code=502, detail="existing backend is unreachable") from exc


async def _apply_answers(
    client: httpx.AsyncClient,
    backend_session: str,
    draft_id: str,
    language: str,
    answers: dict,
    tag: str,
    op: str,
    t0: float,
) -> tuple[int, dict, list[str]]:
    """Read or update dynamic policy answers through /api/intake/answers. Handles invalid 422 answers cleanly."""
    resp = await _post_backend(
        client,
        "/api/intake/answers",
        {"session_id": backend_session, "draft_id": draft_id, "language": language, "answers": answers},
        tag,
        op,
        t0,
    )
    if resp.status_code == 200:
        return 200, resp.json(), []
    if resp.status_code == 422 and answers:
        try:
            detail = resp.json().get("detail")
            fields = [str(x) for x in detail.get("fields", [])] if isinstance(detail, dict) else []
        except ValueError:
            fields = []
        reread = await _post_backend(
            client,
            "/api/intake/answers",
            {"session_id": backend_session, "draft_id": draft_id, "language": language, "answers": {}},
            tag,
            op,
            t0,
        )
        if reread.status_code == 200:
            return 422, reread.json(), fields
        return reread.status_code, {}, fields
    return resp.status_code, (resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}), []


def _resolve_existing_binding(
    registry: DraftRegistry,
    session_key: str,
    requested_draft_id: str | None,
    tag: str,
    op: str,
) -> tuple[DraftBinding | None, str, bool]:
    """Validate ownership of an existing draft for /voice/answers and /voice/submit."""
    resolved = False
    if requested_draft_id is None:
        if registry.is_ambiguous(session_key):
            log.warning("%s tag=%s status=409 reason=ambiguous_drafts", op, tag)
            raise HTTPException(
                status_code=409,
                detail=(
                    "multiple unfinished drafts exist for this complaint_ref; "
                    "provide the explicit draft_id to continue safely"
                ),
            )
        binding = registry.get_by_session(session_key)
        if binding is None:
            log.warning("%s tag=%s status=404 reason=no_draft_for_session", op, tag)
            raise HTTPException(
                status_code=404,
                detail="no draft found for this interaction and complaint reference",
            )
        return binding, binding.draft_id, True

    binding, state = registry.get_for_session(session_key, requested_draft_id)
    if state == "mismatch":
        log.warning("%s tag=%s status=403 reason=cross_session_draft", op, tag)
        raise HTTPException(status_code=403, detail="draft does not belong to this interaction and complaint reference")
    if state == "unbound":
        log.warning("%s tag=%s status=403 reason=unbound_draft", op, tag)
        raise HTTPException(status_code=403, detail="draft is not registered to this interaction and complaint reference")
    return binding, requested_draft_id, resolved


def create_voice_app(
    settings: VoiceSettings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    redis=None,
) -> FastAPI:
    cfg = settings or get_voice_settings()
    base_url = cfg.backend_url.rstrip("/")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        timeout = httpx.Timeout(cfg.backend_timeout_s, connect=cfg.backend_connect_timeout_s)
        async with httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport) as client:
            app.state.http = client
            yield
        if app.state.recovery.redis is not None:
            await app.state.recovery.redis.aclose()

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
    app.state.same = SameProblem()
    app.state.recovery = RecoveryStore(redis if redis is not None else open_redis(cfg.redis_url), cfg.api_key, cfg.recovery_ttl_s)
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

        async with locks.get(session_key), AsyncExitStack() as held:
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

            if effective_draft_id:  # also held while another call takes this draft over
                await held.enter_async_context(locks.get(f"draft:{effective_draft_id}"))
                if registry.get_for_session(session_key, effective_draft_id)[1] == "mismatch":
                    raise HTTPException(status_code=403, detail="this complaint was continued in another call")

            backend_session = session_key
            if effective_draft_id:
                known = registry.get_by_draft(effective_draft_id)
                if known and known.backend_session:  # continued from an earlier call
                    backend_session = known.backend_session

            client: httpx.AsyncClient = request.app.state.http
            same: SameProblem = request.app.state.same
            if effective_draft_id and body.text and (said := await same.answer(client, backend_session, effective_draft_id, body.text, body.language, body.user_identifier)):
                if said.registered:
                    registry.mark_submitted(session_key, effective_draft_id, said.registered.grievance_id, said.registered.status)
                    await request.app.state.recovery.remove(body.interaction_id, effective_draft_id)
                return said

            invalid_fields: list[str] = []
            if body.text:
                payload: dict = {
                    "session_id": backend_session,
                    "text": body.text,
                    "language": body.language,
                    "is_voice": True,
                }
                if effective_draft_id:
                    payload["draft_id"] = effective_draft_id

                resp = await _post_backend(client, "/api/intake/draft", payload, tag, "voice_draft", t0)
                if resp.status_code != 200:
                    detail = _backend_error_detail(resp, "failed to process draft")
                    mapped = resp.status_code if resp.status_code in (400, 404, 409, 422) else 502
                    log.warning("voice_draft tag=%s status=%d latency_ms=%.1f", tag, mapped, (time.perf_counter() - t0) * 1000)
                    raise HTTPException(status_code=mapped, detail=detail)

                data = resp.json()
                draft_id = str(data.get("draft_id") or "")
                if not draft_id:
                    raise HTTPException(status_code=502, detail="backend did not return a draft_id")
                if body.answers:
                    ans_status, ans_data, invalid_fields = await _apply_answers(
                        client, backend_session, draft_id, body.language, body.answers, tag, "voice_draft", t0
                    )
                    if ans_status in (200, 422) and ans_data:
                        data = ans_data
            else:
                if not effective_draft_id:
                    raise HTTPException(status_code=404, detail="no draft found for this interaction and complaint reference")
                draft_id = effective_draft_id
                ans_status, data, invalid_fields = await _apply_answers(
                    client, backend_session, draft_id, body.language, body.answers or {}, tag, "voice_draft", t0
                )
                if ans_status == 409:
                    raise HTTPException(status_code=409, detail="draft already submitted; use a new complaint_ref for a new complaint")
                if ans_status not in (200, 422) or not data:
                    mapped = ans_status if ans_status in (400, 404, 422) else 502
                    raise HTTPException(status_code=mapped, detail="failed to update policy answers")

            out = draft_out(data, body.language, invalid_fields=invalid_fields or None)
            if not registry.bind(session_key, draft_id, language=out.language):
                raise HTTPException(status_code=403, detail="draft binding conflict")
            out = await same.ask(client, backend_session, out, body.language, body.user_identifier)
            out.resume_code = await keep(request.app.state.recovery, body.interaction_id, body.complaint_ref,
                                         backend_session, out, body.user_identifier)

        logging.getLogger("uvicorn.error").info("voice_draft caller=%s resumable=%s", kind_of(body.user_identifier), out.resume_code is not None)
        log.info(
            "voice_draft tag=%s status=200 recovered=%s ready=%s emergency=%s protected=%s ooj=%s latency_ms=%.1f",
            tag,
            recovered,
            out.ready_to_confirm,
            out.emergency,
            out.protected_case,
            out.location.out_of_jurisdiction or out.location.outside_area,
            (time.perf_counter() - t0) * 1000,
        )
        return out

    @app.post("/voice/answers", response_model=VoiceDraftOut, dependencies=auth_deps)
    async def voice_answers(body: VoiceAnswersIn, request: Request) -> VoiceDraftOut:
        t0 = time.perf_counter()
        session_key = hash_session_key(body.interaction_id, body.complaint_ref)
        tag = short_log_id(session_key)
        registry: DraftRegistry = request.app.state.registry
        locks: SessionLockPool = request.app.state.session_locks

        async with locks.get(session_key), AsyncExitStack() as held:
            binding, effective_draft_id, _ = _resolve_existing_binding(registry, session_key, body.draft_id, tag, "voice_answers")
            await held.enter_async_context(locks.get(f"draft:{effective_draft_id}"))
            if registry.get_for_session(session_key, effective_draft_id)[1] != "ok":
                raise HTTPException(status_code=403, detail="this complaint was continued in another call")
            if binding and binding.submitted:
                raise HTTPException(status_code=409, detail="draft already submitted; use a new complaint_ref for a new complaint")

            backend_session = binding.backend_session if binding and binding.backend_session else session_key
            client: httpx.AsyncClient = request.app.state.http
            ans_status, data, invalid_fields = await _apply_answers(
                client, backend_session, effective_draft_id, body.language, body.answers, tag, "voice_answers", t0
            )
            if ans_status == 409:
                raise HTTPException(status_code=409, detail="draft already submitted; use a new complaint_ref for a new complaint")
            if ans_status not in (200, 422) or not data:
                mapped = ans_status if ans_status in (400, 404, 422) else 502
                raise HTTPException(status_code=mapped, detail="failed to save policy answers")

            out = draft_out(data, body.language, invalid_fields=invalid_fields or None)
            registry.bind(session_key, effective_draft_id, language=out.language)
            out = await request.app.state.same.ask(client, backend_session, out, body.language, None)
            out.resume_code = await keep(request.app.state.recovery, body.interaction_id, body.complaint_ref,
                                         backend_session, out, None)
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

        async with locks.get(session_key), AsyncExitStack() as held:
            binding, effective_draft_id, resolved = _resolve_existing_binding(
                registry, session_key, body.draft_id, tag, "voice_submit"
            )
            await held.enter_async_context(locks.get(f"draft:{effective_draft_id}"))
            if registry.get_for_session(session_key, effective_draft_id)[1] != "ok":
                raise HTTPException(status_code=403, detail="this complaint was continued in another call")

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
            lang = body.language or (binding.language if binding and binding.language in ("hi", "mr", "en") else "en")
            backend_session = binding.backend_session if binding and binding.backend_session else session_key

            ans_status, cur_data, invalid_fields = await _apply_answers(
                client, backend_session, effective_draft_id, lang, body.answers or {}, tag, "voice_submit", t0
            )
            if ans_status == 422 and cur_data:
                return needs_info_submit_out(
                    cur_data,
                    lang,
                    allow_unverified_requested=body.allow_unverified_location,
                    invalid_fields=invalid_fields,
                )

            if ans_status == 200 and cur_data:
                cur_lang = str(cur_data.get("language") or lang)
                if not cur_data.get("emergency") and cur_data.get("questions"):
                    log.info("voice_submit tag=%s status=200 needs_info=questions", tag)
                    return needs_info_submit_out(
                        cur_data,
                        cur_lang,
                        allow_unverified_requested=body.allow_unverified_location,
                    )
                if not cur_data.get("ready_to_confirm"):
                    sup_ok, _ = supervisor_review_status(cur_data)
                    other_missing = [
                        m for m in (cur_data.get("missing_details") or []) if m in ("category", "description")
                    ]
                    if cur_data.get("emergency"):
                        allow_unverified_submit = bool(body.allow_unverified_location and sup_ok)
                    else:
                        allow_unverified_submit = bool(
                            body.allow_unverified_location
                            and sup_ok
                            and cur_data.get("allow_unverified_location")
                            and not other_missing
                        )
                    if not allow_unverified_submit:
                        log.info("voice_submit tag=%s status=200 needs_info=missing sup_ok=%s", tag, sup_ok)
                        return needs_info_submit_out(
                            cur_data,
                            cur_lang,
                            allow_unverified_requested=body.allow_unverified_location,
                        )

            payload = {
                "draft_id": effective_draft_id,
                "confirm": True,
                "allow_unverified_location": body.allow_unverified_location,
                "different": request.app.state.same.apart(effective_draft_id),
            }
            resp = await _post_backend(client, "/api/grievances", payload, tag, "voice_submit", t0)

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
                await request.app.state.recovery.remove(body.interaction_id, effective_draft_id)
                sup_ok, sup_reason = supervisor_review_status(cur_data) if cur_data else (False, None)
                out_draft = draft_out(cur_data, lang) if cur_data else None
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
                    description=out_draft.description if out_draft else None,
                    supervisor_review_permitted=sup_ok,
                    supervisor_review_reason=sup_reason,
                    location=out_draft.location if out_draft else None,
                )

            if resp.status_code == 409:
                data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                detail = data.get("detail") if isinstance(data, dict) else {}
                if isinstance(detail, dict) and detail.get("grievance_id"):
                    gid = str(detail["grievance_id"])
                    registry.mark_submitted(session_key, effective_draft_id, gid, "ALREADY_SUBMITTED")
                    await request.app.state.recovery.remove(body.interaction_id, effective_draft_id)
                    log.info("voice_submit tag=%s status=200 resolved=%s resubmission=true backend_409=true", tag, resolved)
                    return VoiceSubmitOut(
                        grievance_id=gid,
                        status="ALREADY_SUBMITTED",
                        registration_success=True,
                        resubmission=True,
                        protected_case=False,
                        case_token=None,
                    )
                if isinstance(detail, dict) and (detail.get("missing_details") or detail.get("code") == "questions"):
                    _, latest, _ = await _apply_answers(
                        client, backend_session, effective_draft_id, lang, {}, tag, "voice_submit", t0
                    )
                    fallback = latest or cur_data or {
                        "missing_details": detail.get("missing_details") or [],
                        "questions": detail.get("questions") or [],
                        "reply_text": detail.get("message") or detail.get("detail") or "",
                        "follow_up": detail.get("message") or detail.get("detail") or "",
                    }
                    log.info("voice_submit tag=%s status=200 needs_info=backend_409", tag)
                    return needs_info_submit_out(
                        fallback,
                        lang,
                        allow_unverified_requested=body.allow_unverified_location,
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
    app.include_router(make_recovery_router(auth_deps))

    return app

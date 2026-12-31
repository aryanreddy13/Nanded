"""The WhatsApp service: takes signed webhooks from OpenWA, answers through it, and asks the backend over HTTP only."""
import asyncio
import json
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request

from whatsapp_integration.config import WhatsAppSettings, get_whatsapp_settings
from whatsapp_integration.flows import Flow
from whatsapp_integration.messages import is_urgent
from whatsapp_integration.openwa_client import OpenWAClient, OpenWAError
from whatsapp_integration.security import (BodySizeLimitMiddleware, IdempotencyCache, SlidingWindowRateLimiter, hash_chat_id, is_sender_allowed,
                                           parse_allowed_numbers, should_ignore_message, signature_ok)
from whatsapp_integration.session_store import SessionStore

log = logging.getLogger("nyaya.whatsapp")  # never a number, a text, a place, a code or a key


def create_whatsapp_app(settings: WhatsAppSettings | None = None, backend_transport: httpx.AsyncBaseTransport | None = None,
                        openwa_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    cfg = settings or get_whatsapp_settings()
    allowed = parse_allowed_numbers(cfg.wa_allowed_numbers)
    store = SessionStore(cfg.wa_store_path, cfg.wa_session_ttl_s, cfg.wa_location_ttl_s)
    repeats, limiter = IdempotencyCache(), SlidingWindowRateLimiter(cfg.wa_messages_per_minute)
    queues: dict[str, asyncio.Queue] = {}
    running: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        openwa = OpenWAClient(cfg.openwa_base_url, cfg.openwa_api_key, openwa_transport)
        timeout = httpx.Timeout(cfg.wa_backend_timeout_s, connect=5.0)
        async with httpx.AsyncClient(base_url=cfg.wa_backend_url.rstrip("/"), timeout=timeout, transport=backend_transport) as backend:
            app.state.backend, app.state.openwa = backend, openwa
            app.state.flow = Flow(cfg, backend, openwa, store)
            yield
            if running:
                await asyncio.wait(running, timeout=10)
        await openwa.aclose()

    app = FastAPI(title="Nyaya Setu WhatsApp", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=cfg.wa_max_body_bytes)
    app.state.running = running

    async def answer(chat: str) -> None:
        """One chat's messages one after the other, in the order they came; other chats do not wait for them."""
        queue = queues[chat]
        while not queue.empty():
            msg = queue.get_nowait()

            async def say(text: str) -> None:
                try:
                    await app.state.openwa.send_text(cfg.openwa_session_id, msg.get("chatId") or msg["from"], text)
                except OpenWAError as e:  # what was filed stays filed; the citizen can ask for the status
                    log.warning("whatsapp reply_not_sent status=%s", e.status)

            try:
                await app.state.flow.handle(msg, say)
            except Exception as e:  # the type only: a message could quote the citizen
                log.error("whatsapp message failed: %s", type(e).__name__)
        del queues[chat]

    @app.get("/wa/health")
    async def health(request: Request) -> dict:
        async def backend_ok() -> bool:
            try:
                return (await request.app.state.backend.get("/health", timeout=5.0)).status_code == 200
            except httpx.HTTPError:
                return False

        backend, gateway = await asyncio.gather(backend_ok(), request.app.state.openwa.health())
        return {"status": "ok" if backend and gateway else "degraded", "backend_reachable": backend, "openwa_reachable": gateway,
                "session_configured": bool(cfg.openwa_session_id and cfg.openwa_api_key), "webhook_hmac_enabled": bool(cfg.openwa_webhook_secret),
                "allowlist_active": True, "allowlist_count": len(allowed)}

    @app.post("/webhook/openwa")
    async def webhook(request: Request) -> dict:
        body = await request.body()
        if not signature_ok(body, request.headers.get("X-OpenWA-Signature"), cfg.openwa_webhook_secret):
            raise HTTPException(401, "invalid signature")
        try:
            event = json.loads(body)
            name, msg = event.get("event"), event.get("data")
        except (ValueError, AttributeError):
            raise HTTPException(400, "not a webhook event") from None
        if name != "message.received":
            return {"status": "ok"}
        if not isinstance(msg, dict) or event.get("sessionId") != cfg.openwa_session_id or should_ignore_message(msg):
            return {"status": "ignored"}
        if not is_sender_allowed(msg, allowed):  # nothing about this chat is kept
            return {"status": "ignored"}
        if repeats.seen(request.headers.get("X-OpenWA-Idempotency-Key"), str(msg.get("id") or "") or None):
            return {"status": "duplicate"}
        chat = hash_chat_id(msg.get("chatId") or msg["from"], cfg.openwa_webhook_secret)
        if not limiter.allow(chat) and not is_urgent(str(msg.get("body") or "")[:4096]):  # help is never held up by a limit
            return {"status": "limited"}
        # OpenWA waits 10 seconds and then sends again, the AI can take longer: so the answer comes on its own.
        if chat in queues:
            queues[chat].put_nowait(msg)
        else:
            queues[chat] = asyncio.Queue()
            queues[chat].put_nowait(msg)
            task = asyncio.create_task(answer(chat))
            running.add(task)
            task.add_done_callback(running.discard)
        return {"status": "accepted"}

    return app

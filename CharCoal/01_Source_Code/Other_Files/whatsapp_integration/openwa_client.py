"""The few calls to the OpenWA gateway that are needed. Errors carry a status only: never a number, a text or the key."""
from urllib.parse import quote

import httpx

MAX_TEXT = 4096


class OpenWAError(Exception):
    def __init__(self, what: str, status: int | None = None) -> None:
        super().__init__(f"{what}: {status or 'not reachable'}")
        self.status = status


class OpenWAClient:
    def __init__(self, base_url: str, api_key: str, transport: httpx.AsyncBaseTransport | None = None, timeout_s: float = 20.0) -> None:
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), headers={"X-API-Key": api_key} if api_key else {},
                                       timeout=httpx.Timeout(timeout_s, connect=5.0), transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(self, what: str, method: str, path: str, timeout: float | None = None, **kw) -> httpx.Response:
        if timeout:
            kw["timeout"] = timeout
        try:
            r = await self._http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise OpenWAError(what) from e
        if not r.is_success:
            raise OpenWAError(what, r.status_code)
        return r

    async def health(self) -> bool:
        try:
            await self._call("health", "GET", "/api/health", timeout=5.0)
            return True
        except OpenWAError:
            return False

    async def send_text(self, session_id: str, chat_id: str, text: str) -> None:
        """Never tried again by itself: a message whose answer got lost may have arrived."""
        await self._call("send_text", "POST", f"/api/sessions/{quote(session_id, safe='')}/messages/send-text",
                         json={"chatId": chat_id, "text": text[:MAX_TEXT], "linkPreview": False})

    async def media(self, session_id: str, chat_id: str, message_id: str) -> bytes:
        """A photo that was too large to come with the message."""
        path = "/".join(quote(x, safe="") for x in (chat_id, message_id))
        return (await self._call("media", "GET", f"/api/sessions/{quote(session_id, safe='')}/messages/{path}/media")).content

    async def list_sessions(self) -> list[dict]:
        return (await self._call("list_sessions", "GET", "/api/sessions")).json()

    async def create_session(self, name: str) -> dict:
        return (await self._call("create_session", "POST", "/api/sessions", json={"name": name})).json()

    async def start_session(self, session_id: str) -> dict:
        return (await self._call("start_session", "POST", f"/api/sessions/{quote(session_id, safe='')}/start", timeout=120.0)).json()

    async def register_webhook(self, session_id: str, url: str, secret: str, events: list[str]) -> dict:
        """One webhook for this address: an existing one gets the new secret instead of a second one beside it."""
        path = f"/api/sessions/{quote(session_id, safe='')}/webhooks"
        body = {"url": url, "events": events, "secret": secret}
        mine = [w for w in (await self._call("list_webhooks", "GET", path)).json() if w.get("url") == url]
        if mine:
            return (await self._call("update_webhook", "PUT", f"{path}/{quote(mine[0]['id'], safe='')}", json={**body, "active": True})).json()
        return (await self._call("register_webhook", "POST", path, json=body)).json()

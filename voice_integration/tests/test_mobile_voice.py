"""Isolated tests for the shared server-side Sarvam voice session router."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi import FastAPI

from voice_integration.mobile_voice import make_mobile_voice_router

FAKE_KEY = "sk-test-secret-do-not-expose-123456"


class MobileVoiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = TemporaryDirectory()
        self.cfg_path = Path(self.tmp.name) / "seva-sathi.json"
        self.cfg_path.write_text(json.dumps({
            "orgId": "org-1",
            "workspaceId": "ws-1",
            "appId": "app-1",
            "apiKey": FAKE_KEY,
            "sessionPath": "orgs/org-1/workspaces/ws-1/apps/app-1/url",
            "sessionMethod": "GET",
            "appVersion": 20,
        }), encoding="utf-8")
        self.seen = []
        self.mode = "ok"

        async def upstream(req: httpx.Request):
            self.seen.append(req)
            if self.mode == "echo":
                return httpx.Response(200, json={"url": f"wss://sarvam.test/?k={FAKE_KEY}", "reference_id": "r1"})
            if self.mode == "auth_fail":
                return httpx.Response(401, json={"error": {"data": {"details": "Invalid API key format."}}})
            return httpx.Response(200, json={"url": "wss://sarvam.test/ws/call", "reference_id": "ref-123"})

        app = FastAPI()
        app.include_router(make_mobile_voice_router(
            config_path=self.cfg_path,
            transport=httpx.MockTransport(upstream),
        ))
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://voice.test",
        )
        self.addAsyncCleanup(self.client.aclose)
        self.addCleanup(self.tmp.cleanup)

    async def test_session_html_and_single_use_signed_url(self):
        st = await self.client.get("/voice/mobile/status")
        self.assertEqual(st.status_code, 200)
        self.assertTrue(st.json()["configured"])

        created = await self.client.post("/voice/mobile/session", json={"language": "hi"})
        self.assertEqual(created.status_code, 200)
        data = created.json()
        sid = data["session_id"]
        self.assertIn(f"/voice/mobile/call/{sid}", data["call_url"])
        self.assertNotIn(FAKE_KEY, created.text)

        page = await self.client.get(f"/voice/mobile/call/{sid}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("सेवा साथी", page.text)
        self.assertIn("server.event.user_interrupt", page.text)
        self.assertIn("createAnalyser", page.text)
        self.assertNotIn("window.location.reload", page.text)
        self.assertNotIn(FAKE_KEY, page.text)
        self.assertNotIn("X-API-Key", page.text)

        signed = await self.client.get(f"/voice/mobile/call/{sid}/signed-url")
        self.assertEqual(signed.status_code, 200)
        ws_url = signed.json()["url"]
        self.assertTrue(ws_url.startswith("wss://sarvam.test/ws/call?"))
        self.assertIn("user_identifier_type=custom", ws_url)
        self.assertIn("interaction_type=call", ws_url)
        self.assertIn("user_identifier=nyaya-", ws_url)
        self.assertEqual(len(self.seen), 1)
        self.assertEqual(self.seen[0].headers["x-api-key"], FAKE_KEY)
        self.assertEqual(self.seen[0].url.params["version"], "20")  # the same agent version as phone calls
        self.assertEqual(self.seen[0].url.path, "/api/app-runtime/orgs/org-1/workspaces/ws-1/apps/app-1/url")

        # Single-use: second request after success is blocked
        again = await self.client.get(f"/voice/mobile/call/{sid}/signed-url")
        self.assertEqual(again.status_code, 403)
        self.assertEqual(len(self.seen), 1)

        # Second consecutive call gets a fresh session and connects cleanly
        s2 = (await self.client.post("/voice/mobile/session", json={"language": "en"})).json()["session_id"]
        self.assertNotEqual(s2, sid)
        signed2 = await self.client.get(f"/voice/mobile/call/{s2}/signed-url")
        self.assertEqual(signed2.status_code, 200)
        self.assertEqual(len(self.seen), 2)

    async def test_upstream_auth_failure_does_not_burn_session(self):
        self.mode = "auth_fail"
        sid = (await self.client.post("/voice/mobile/session", json={"language": "en"})).json()["session_id"]
        r1 = await self.client.get(f"/voice/mobile/call/{sid}/signed-url")
        self.assertEqual(r1.status_code, 502)
        self.assertEqual(r1.json()["error_code"], "sarvam_auth_failed")
        self.assertNotIn(FAKE_KEY, r1.text)

        # Because upstream failed, session was NOT marked used; once fixed it succeeds!
        self.mode = "ok"
        r2 = await self.client.get(f"/voice/mobile/call/{sid}/signed-url")
        self.assertEqual(r2.status_code, 200)

    async def test_key_echo_blocked(self):
        self.mode = "echo"
        sid = (await self.client.post("/voice/mobile/session", json={"language": "en"})).json()["session_id"]
        res = await self.client.get(f"/voice/mobile/call/{sid}/signed-url")
        self.assertEqual(res.status_code, 502)
        self.assertNotIn(FAKE_KEY, res.text)
        self.mode = "ok"

    async def test_languages_and_unknown_session(self):
        for lang, word in (("en", "Seva Sathi"), ("mr", "कॉल सुरू करा"), ("hi", "कॉल शुरू करें")):
            sid = (await self.client.post("/voice/mobile/session", json={"language": lang})).json()["session_id"]
            page = await self.client.get(f"/voice/mobile/call/{sid}")
            self.assertEqual(page.status_code, 200)
            self.assertIn(word, page.text)
        self.assertEqual((await self.client.get("/voice/mobile/call/does-not-exist")).status_code, 404)

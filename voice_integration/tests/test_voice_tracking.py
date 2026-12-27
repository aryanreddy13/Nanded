"""Run from the repository root with python -m unittest discover -s voice_integration/tests -p test_voice_tracking.py"""
import asyncio
import unittest
import httpx
from fastapi import FastAPI
from voice_integration.tracking import make_tracking_router

KEY = "isolated-test-only"
ID = "NS-000003"
BASE = {"interaction_id":"example-session", "language":"en", "grievance_id": ID, "confirmed":True}

class TrackingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sent = []
        self.row = dict(grievance_id=ID, status="HUMAN_REVIEW", category_id="C012",
                        sensitive=False, description="PRIVATE", history=["PRIVATE"],
                        officer_id="PRIVATE", case_token="PRIVATE", priority="PRIVATE")
        self.code = 200
        async def upstream(request):
            self.sent.append(request)
            if self.code == "timeout":
                raise httpx.ReadTimeout("PRIVATE")
            if self.code == "offline":
                raise httpx.ConnectError("PRIVATE")
            if self.code == "html":
                return httpx.Response(200, text="PRIVATE")
            return httpx.Response(self.code, json=self.row)
        app = FastAPI()
        app.include_router(make_tracking_router(
            backend_base_url="http://backend.test/", api_key=KEY,
            transport=httpx.MockTransport(upstream)))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                        base_url="http://voice.test")
        self.addAsyncCleanup(self.client.aclose)

    async def send(self, key=KEY, **overrides):
        response = await self.client.post("/voice/track", json={**BASE, **overrides},
            headers={"X-API-Key":key} if key else {})
        self.assertNotIn("PRIVATE",response.text)
        return response

    async def test_auth(self):
        for key in (None,"bad"):
            self.assertEqual((await self.send(key)).status_code,401)
        self.assertFalse(self.sent)

    async def test_read_only_minimal(self):
        response = await self.send()
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["cache-control"],"no-store")
        self.assertEqual(set(response.json()),{"outcome","status","reply_text"})
        self.assertEqual(response.json()["outcome"],"found")
        self.assertEqual(response.json()["status"],"HUMAN_REVIEW")
        self.assertEqual(len(self.sent),1)
        req=self.sent[0]
        self.assertEqual((req.method,str(req.url)),("GET","http://backend.test/api/grievances/"+ID))
        self.assertNotIn("x-api-key",req.headers)
        self.assertNotIn("authorization",req.headers)

    async def test_statuses_and_languages(self):
        for status in ("SUBMITTED","ASSIGNED","IN_PROGRESS","PROVISIONALLY_CLOSED",
                       "CLOSED","REOPENED","HUMAN_REVIEW"):
            self.row["status"]=status
            replies=set()
            for lang in ("hi","mr","en"):
                result=(await self.send(language=lang,interaction_id=status+lang)).json()
                self.assertEqual(result["status"],status)
                replies.add(result["reply_text"])
            self.assertEqual(len(replies),3)

    async def test_digits(self):
        for value in ("NS ०००००३","n s - 0 0 0 0 0 3","NS000003","000003"):
            self.assertEqual((await self.send(grievance_id=value)).json()["outcome"],"found")
            self.assertEqual(self.sent[-1].url.path,"/api/grievances/"+ID)

    async def test_bad_inputs(self):
        for value in ("NS-3","NS-000000","NS-000003/why","NS-000003 NS-000004","NS-OOO003",""):
            self.assertEqual((await self.send(grievance_id=value,interaction_id="bad-"+value)).json()["outcome"],"invalid_id")
        for kwargs in ({"confirmed":False},{"confirmed":"false"},{"confirmed":"False"},{"confirmed":"FALSE"},
                       {"confirmed":" false "},{"confirmed":"yes"},{"confirmed":"no"},{"confirmed":"1"},
                       {"confirmed":"0"},{"confirmed":1},{"confirmed":0},{"confirmed":None},{"confirmed":""},
                       {"confirmed":"   "},{"confirmed":"random"},
                       {"language":"xx"},{"interaction_id":" "},{"phone":"PRIVATE"}):
            self.assertEqual((await self.send(**kwargs)).status_code,422)
        self.assertFalse(self.sent)

    async def test_confirmed_exact_string_true(self):
        for i, val in enumerate(("true", "True", "TRUE", " true ")):
            res = await self.send(confirmed=val, interaction_id=f"bool-str-{i}")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["outcome"], "found")
            self.assertEqual(res.json()["status"], "HUMAN_REVIEW")
        self.assertEqual(len(self.sent), 4)

    async def test_hidden_unknown_identical(self):
        self.code=404
        unknown=await self.send()
        self.assertEqual(unknown.json()["outcome"],"unavailable")
        self.code=200
        standard=self.row.copy()
        for edits in ({"sensitive":True},{"category_id":None},{"sensitive":None},
                      {"protected_case":True},{"category_id":" "},{"sensitive":"false"}):
            self.row={**standard,**edits}
            result=await self.send(interaction_id=str(edits))
            self.assertEqual(result.json(),unknown.json())
            self.assertEqual(result.status_code,unknown.status_code)
        del self.row["sensitive"]
        self.assertEqual((await self.send()).json(),unknown.json())

    async def test_mismatched_or_unknown_upstream(self):
        for key,value in (("grievance_id","NS-000005"),("status","PRIVATE"),("status",[])):
            original=self.row[key]
            self.row[key]=value
            self.assertEqual((await self.send()).status_code,502)
            self.row[key]=original

    async def test_network_errors(self):
        for code,expected in (("timeout",504),("offline",502),("html",502),(500,502),(302,502)):
            self.code=code
            self.assertEqual((await self.send()).status_code,expected)

    async def test_limits_and_separation(self):
        attempts=await asyncio.gather(*(self.send() for i in range(6)))
        self.assertEqual(sorted(x.status_code for x in attempts),[200]*5+[429])
        self.assertEqual((await self.send(interaction_id="separate")).status_code,200)

    async def test_body_limit_and_method(self):
        self.assertEqual((await self.send(extra="X"*17000)).status_code,413)
        self.assertEqual((await self.client.get("/voice/track")).status_code,405)
        self.assertFalse(self.sent)

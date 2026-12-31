import unittest
import httpx
from fastapi import FastAPI, Depends
from voice_integration.tracking import make_tracking_router


class TrackingDiagnosticTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.key = "SECRET-KEY"
        self.good = {"grievance_id":"NS-000003", "interaction_id":"private-session",
                     "language":"hi", "confirmed":True}
        self.requests = []
        self.log = "uvicorn.error"
        async def service(request):
            self.requests.append(request)
            return httpx.Response(200, json={"grievance_id":"NS-000003",
                "category_id":"C012", "sensitive":False, "status":"HUMAN_REVIEW"})
        self.router = make_tracking_router(backend_base_url="http://test.local",
            api_key=self.key, transport=httpx.MockTransport(service))
        self.client = self.build_client([])

    def build_client(self, deps):
        app = FastAPI()
        app.include_router(self.router, dependencies=deps)
        client = httpx.AsyncClient(base_url="http://voice.local",
            transport=httpx.ASGITransport(app=app), headers={"X-API-Key":self.key})
        self.addAsyncCleanup(client.aclose)
        return client

    async def check_bad(self, expected, client=None, **kwargs):
        with self.assertLogs(self.log, level="WARNING") as log:
            res = await (client or self.client).post("/voice/track", **kwargs)
        self.assertEqual(res.status_code,422)
        text = " ".join(log.output)
        self.assertIn("voice_track_422",text)
        self.assertIn(expected,text)
        for value in ("private","NS-000003",self.key,"SECRET","unknownKey"):
            self.assertNotIn(value,text)
        self.assertEqual(self.requests,[])

    async def test_types_and_no_secrets(self):
        for field,value,expected in [
            ("confirmed","yes","confirmed:bool_type:str"),
            ("confirmed","no","confirmed:bool_type:str"),
            ("confirmed",1,"confirmed:bool_type:int"),
            ("confirmed",0,"confirmed:bool_type:int"),
            ("confirmed",None,"confirmed:bool_type:null"),
            ("confirmed","","confirmed:bool_type:str"),
            ("confirmed","false","confirmed:not_confirmed:bool"),
            ("confirmed","False","confirmed:not_confirmed:bool"),
            ("confirmed","1","confirmed:bool_type:str"),
            ("interaction_id","  ","interaction_id:string_too_short:str"),
            ("language","private","language:literal_error:str"),
            ("interaction_id",None,"interaction_id:string_type:null"),
            ("unknownKey","SECRET","extra:extra_forbidden:str"),
            ("confirmed",False,"confirmed:not_confirmed:bool"),
        ]:
            await self.check_bad(expected,json={**self.good, field:value})
        await self.check_bad("interaction_id:missing:absent",json={
            k:v for k,v in self.good.items() if k!="interaction_id"})

    async def test_confirmed_string_true_allowed(self):
        with self.assertNoLogs(self.log, level="WARNING"):
            res = await self.client.post("/voice/track", json={**self.good, "confirmed": "true"})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["outcome"], "found")
        self.assertEqual(len(self.requests), 1)

    async def test_malformed_and_nested(self):
        await self.check_bad("body:json_invalid",content=b"private invalid json")
        await self.check_bad("body:model_type:str",json="private")
        await self.check_bad("extra:extra_forbidden:object",json={"unknownKey":self.good})

    async def test_unexpected_dependency(self):
        async def require_example(unknownKey: str):
            pass
        await self.check_bad("stage=dependency",client=self.build_client([Depends(require_example)]),json=self.good)

    async def test_valid_and_bad_prefix(self):
        with self.assertNoLogs(self.log, level="WARNING"):
            for prefix,expected in (("NS","found"),("ANS","invalid_id")):
                res=await self.client.post("/voice/track",json={**self.good,"grievance_id":prefix+"-000003"})
                self.assertEqual(res.status_code,200)
                self.assertEqual(res.json()["outcome"],expected)
            denied=await self.client.post("/voice/track",json={},headers={"X-API-Key":"invalid"})
            self.assertEqual(denied.status_code,401)
        self.assertEqual(len(self.requests),1)

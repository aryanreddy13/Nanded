import pytest


def test_categories_lists_30_with_flags(client):
    body = client.get("/api/categories").json()
    assert len(body) == 30
    assert {"category_id", "sensitive", "identity_hiding", "sla_days", "auto_resolution_allowed"} <= set(body[0])


def test_departments_lists_20(client):
    body = client.get("/api/departments").json()
    assert len(body) == 20
    assert "contact_email_demo" not in body[0]  # placeholders are never exposed as contacts


def test_history_search(client):
    rows = client.get("/api/grievances/history", params={"q": "pothole"}).json()
    assert rows
    assert all("pothole" in r["complaint_text"].lower() for r in rows)
    assert len(rows) <= 20


def test_history_limit_capped(client):
    rows = client.get("/api/grievances/history", params={"limit": 1000}).json()
    assert len(rows) == 100


def test_audit_verify_empty_ok(client):
    body = client.get("/api/audit-logs/verify").json()
    assert body["ok"] is True


def test_switch_requires_user(client):
    r = client.post("/api/admin/config/switch", params={"domain": "district"})
    assert r.status_code == 400


def test_switch_unknown_domain_400(client):
    r = client.post("/api/admin/config/switch", params={"domain": "../etc"}, headers={"X-User-Id": "admin1"})
    assert r.status_code == 400


def test_switch_logs_human_entry(client):
    r = client.post("/api/admin/config/switch", params={"domain": "district"}, headers={"X-User-Id": "admin1"})
    assert r.status_code == 200
    logs = client.get("/api/audit-logs").json()
    assert logs[-1]["record"]["actor"] == "HUMAN" and logs[-1]["record"]["user_id"] == "admin1"
    assert client.get("/api/audit-logs/verify").json() == {"ok": True, "checked": 1, "first_broken_seq": None}


UNIMPLEMENTED = [
    ("post", "/api/grievances"),
    ("get", "/api/grievances/NS-000001"),
    ("patch", "/api/grievances/NS-000001/assign"),
    ("patch", "/api/grievances/NS-000001/status"),
    ("post", "/api/grievances/NS-000001/closure-report"),
    ("post", "/api/grievances/NS-000001/dispute"),
    ("post", "/api/grievances/NS-000001/confirm"),
    ("post", "/api/intake/draft"),
    ("post", "/api/work-orders"),
    ("get", "/api/review-queue"),
    ("post", "/api/review/1/decision"),
    ("get", "/api/incidents"),
    ("get", "/api/alerts"),
    ("get", "/api/insights/bottlenecks"),
    ("post", "/api/ivr/missed-call"),
]


@pytest.mark.parametrize("method,path", UNIMPLEMENTED)
def test_unimplemented_routes_501(client, method, path):
    r = getattr(client, method)(path)
    assert r.status_code == 501
    assert "phase" in r.json()


def test_health_reports_live_domain(client):
    assert client.get("/health").json()["domain"] == "district"


def test_history_hides_sensitive_text(client):
    sensitive_ids = {c["category_id"] for c in client.get("/api/categories").json() if c["sensitive"]}
    rows = client.get("/api/grievances/history", params={"limit": 100}).json()
    rows += client.get("/api/grievances/history", params={"q": "safety", "limit": 100}).json()
    hidden = [r for r in rows if r["category_id"] in sensitive_ids]
    assert hidden, "expected some sensitive rows in the sample"
    assert all(r["complaint_text"] == "[SENSITIVE_CASE_TEXT_HIDDEN]" and r["resolution_text"] == "" for r in hidden)


def test_placeholder_hmac_secret_refuses_start(tmp_path):
    import pytest as _pytest

    from app.config import Settings
    from app.main import create_app

    with _pytest.raises(RuntimeError, match="HMAC_SECRET"):
        create_app(Settings(database_url=f"sqlite:///{tmp_path / 'x.db'}", hmac_secret="change-me"))

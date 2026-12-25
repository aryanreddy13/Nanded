"""Test helpers: act as a real roster officer. D001-O1 is a district supervisor, D001-O2 a field officer."""
from fastapi.testclient import TestClient

ANON = {"Authorization": ""}  # overrides staff_client's default login
DEFAULT = {"district": "D001-O1", "college": "D101-O1"}


def auth(officer: str = "D001-O1", secret: str = "t", domain: str = "district") -> dict[str, str]:
    from app.auth import make_token

    return {"Authorization": f"Bearer {make_token(officer, domain, secret)}"}


def staff_client(app) -> TestClient:
    """A TestClient logged in as a supervisor of the app's domain."""
    st = app.state.settings
    return TestClient(app, headers=auth(DEFAULT[st.domain], st.hmac_secret, st.domain))

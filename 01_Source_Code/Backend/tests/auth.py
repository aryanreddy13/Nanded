"""Test helpers: act as a department (its ID is its login) or as the supervisor."""
from fastapi.testclient import TestClient

ANON = {"Authorization": ""}  # overrides staff_client's default login
SUPERVISOR = "SUPERVISOR"


def auth(account: str = SUPERVISOR, secret: str = "t", domain: str = "district") -> dict[str, str]:
    from app.auth import make_token

    return {"Authorization": f"Bearer {make_token(account, domain, secret)}"}


def staff_client(app) -> TestClient:
    """A TestClient logged in as the supervisor of the app's domain."""
    st = app.state.settings
    return TestClient(app, headers=auth(SUPERVISOR, st.hmac_secret, st.domain))

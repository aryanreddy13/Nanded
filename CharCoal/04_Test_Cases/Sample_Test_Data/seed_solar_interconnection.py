"""Reproducible script to create minimal multi-department Solar System test cases via the official API."""
import os
import sys
import uuid
import httpx

BASE_URL = os.environ.get("NYAYA_BASE_URL", "http://127.0.0.1:8000")
SUPERVISOR_ID = os.environ.get("NYAYA_SUPERVISOR_ID", "SUPERVISOR")
PASSWORD = os.environ.get("OFFICER_PASSWORD", "Demo@123")


def main() -> int:
    with httpx.Client(base_url=BASE_URL, timeout=15.0) as client:
        login = client.post("/api/auth/login", json={"officer_id": SUPERVISOR_ID, "password": PASSWORD})
        if login.status_code != 200:
            print(f"Login failed ({login.status_code}): {login.text}")
            return 1
        token = login.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        plans = [
            (
                "NS-000014",
                [
                    {"key": "water", "category_id": "C003", "description": "Inspect and repair water pipeline leakage first.", "after": []},
                    {"key": "power", "category_id": "C009", "description": "Check adjacent streetlight feeder isolation.", "after": []},
                    {"key": "road", "category_id": "C002", "description": "Restore excavated footpath surface after water repair.", "after": ["water"]},
                ],
            ),
            (
                "NS-000054",
                [
                    {"key": "drain", "category_id": "C008", "description": "Clear underground sewer/drain blockage under road.", "after": []},
                    {"key": "road2", "category_id": "C001", "description": "Resurface pothole damage once drainage work is done.", "after": ["drain"]},
                ],
            ),
        ]

        for gid, tasks in plans:
            existing = client.get(f"/api/grievances/{gid}/tasks", headers=headers)
            if existing.status_code == 200 and existing.json().get("tasks"):
                print(f"{gid}: already has {len(existing.json()['tasks'])} tasks (skipping).")
                continue
            r = client.post(
                f"/api/grievances/{gid}/tasks",
                headers=headers,
                json={"request_id": uuid.uuid4().hex, "seen": 0, "tasks": tasks},
            )
            print(f"{gid}: POST /tasks -> {r.status_code}")

        m = client.get("/api/taluka/map", headers=headers)
        data = m.json() if m.status_code == 200 else {}
        print(f"GET /api/taluka/map -> {m.status_code}, links={len(data.get('links', []))}, depts={len(data.get('departments', []))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

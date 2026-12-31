"""One-time set-up, safe to run again: session "nyaya-setu", signed webhook, and whatsapp_integration/.env.whatsapp.

    backend/.venv/Scripts/python whatsapp_integration/setup_openwa.py      (Windows)
    backend/.venv/bin/python whatsapp_integration/setup_openwa.py          (Linux, macOS)

Prints no key, no secret and no number. A list of allowed numbers that is there already is kept."""
import asyncio
import csv
import os
import secrets
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from whatsapp_integration.config import ENV_FILE, REPO_ROOT, WhatsAppSettings  # noqa: E402
from whatsapp_integration.openwa_client import OpenWAClient, OpenWAError  # noqa: E402

SESSION = "nyaya-setu"
KEY_FILE = REPO_ROOT.parent / "OpenWA" / "data" / ".api-key"
EVENTS = ["message.received", "session.status"]
RUNNING = {"initializing", "qr_ready", "authenticating", "ready"}


def only_me(path: Path) -> None:
    """chmod 600; Windows ignores that, so there the file's access list is cut down to this user.
    By the account's id, not its name: a PC with the same name as its user would get the access instead of the user."""
    os.chmod(path, 0o600)
    if os.name == "nt":
        tools = Path(os.environ["SystemRoot"]) / "System32"
        who = subprocess.run([tools / "whoami.exe", "/user", "/fo", "csv", "/nh"], check=True, capture_output=True, text=True).stdout
        sid = next(csv.reader([who.strip()]))[1]
        subprocess.run([tools / "icacls.exe", str(path), "/inheritance:r", "/grant:r", f"*{sid}:F"], check=True, capture_output=True)


def write_env(path: Path, values: dict[str, str]) -> None:
    if any("\n" in v or "\r" in v for v in values.values()):
        raise ValueError("a setting contains a line break")
    tmp = path.with_name(path.name + ".tmp")  # ".env.whatsapp.tmp" is git-ignored as well
    tmp.touch(mode=0o600)
    only_me(tmp)  # before the secret goes in
    tmp.write_text("# Written by setup_openwa.py. Secret: never commit or share.\n" + "".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    os.replace(tmp, path)


async def main(key_file: Path = KEY_FILE, env_file: Path = ENV_FILE, transport=None) -> int:
    if not key_file.exists():
        print("OpenWA has not made its key yet. Start it first (npm run start:prod in ../OpenWA).")
        return 1
    key = key_file.read_text(encoding="utf-8").strip()
    old = WhatsAppSettings(_env_file=env_file if env_file.exists() else None)
    client = OpenWAClient(old.openwa_base_url, key, transport)
    try:
        if not await client.health():
            print("OpenWA does not answer. Is it running?")
            return 1
        found = next((s for s in await client.list_sessions() if s.get("name") == SESSION), None)
        session = found or await client.create_session(SESSION)
        print(f"Session {SESSION}: {'found' if found else 'made'}")
        secret = old.openwa_webhook_secret or secrets.token_hex(32)
        # Before the start, so that no first message goes missing, and saved before OpenWA can use the secret.
        write_env(env_file, {
            "OPENWA_BASE_URL": old.openwa_base_url, "OPENWA_API_KEY": key, "OPENWA_SESSION_ID": session["id"], "OPENWA_WEBHOOK_SECRET": secret,
            "WA_BACKEND_URL": old.wa_backend_url, "WA_PORTAL_URL": old.wa_portal_url, "WA_HOST": old.wa_host, "WA_PORT": str(old.wa_port),
            "WA_ALLOWED_NUMBERS": old.wa_allowed_numbers.strip() or "none"})
        await client.register_webhook(session["id"], f"http://127.0.0.1:{old.wa_port}/webhook/openwa", secret, EVENTS)
        print("Webhook: signed and registered")
        if session.get("status") in RUNNING and session.get("engineLoaded", True):
            print("Session: running already")
        else:
            state = await client.start_session(session["id"])
            print(f"Session: started ({state.get('status', 'unknown')})")
    except OpenWAError as e:
        print(f"OpenWA refused: {e}")
        return 1
    finally:
        await client.aclose()
    print("Settings: whatsapp_integration/.env.whatsapp (readable by you only)")
    print("Next: restart the service on port 8002, then scan the QR code in the dashboard, http://localhost:2785")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

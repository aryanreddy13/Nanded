"""Check what Call Me Now needs, against Sarvam's own list of deployments. Read-only there: no call is made.

`--save` writes the agent version, connection and number of the active deployment into the private file, keeps everything
else in it and leaves the file as it was beside it (.bak). Never prints the key."""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.callback import URL, CallbackService  # noqa: E402
from app.config import get_settings  # noqa: E402

args = argparse.ArgumentParser(description=__doc__)
args.add_argument("--save", action="store_true")
args = args.parse_args()
path = get_settings().sarvam_config_path
conf = json.loads(path.read_text(encoding="utf-8-sig"))
base = f"{URL}/app-authoring/v1/orgs/{conf['orgId']}/workspaces/{conf['workspaceId']}/deployments"
with httpx.Client(headers={"X-API-Key": conf["apiKey"]}, timeout=20) as sarvam:
    rows = sarvam.get(base, params={"limit": 50}).raise_for_status().json()["items"]
    rows = [r for r in rows if r["app_id"] == conf["appId"] and r["status"] == "active"]
    if len(rows) != 1:
        sys.exit(f"{len(rows)} active deployments of this agent; expected one")
    live = sarvam.get(f"{base}/{rows[0]['deployment_id']}").raise_for_status().json()
wire = live["connection_configs"]
if len(wire) != 1:
    sys.exit(f"{len(wire)} connections in the deployment; expected one")
wire = wire[0]
number = wire.get("agent_phone_number") or (wire.get("agent_phone_numbers") or wire.get("phone_numbers") or [None])[0]
found = {"connectionId": wire["connection_id"], "agentPhoneNumber": number, "appVersion": live["app_version"]}
print("active deployment:", {**found, "direction": live["channel_direction"]})
for k, v in found.items():
    print(f"  {k}: {'same in the private file' if conf.get(k) == v else 'missing in the private file' if k not in conf else 'DIFFERENT in the private file'}")
if args.save:
    if "outbound" not in live["channel_direction"]:
        sys.exit("the deployment does not allow outbound calls; nothing saved")
    shutil.copy2(path, path.with_suffix(".json.bak"))
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({**conf, **found, "outboundEnabled": conf.get("outboundEnabled", True)}, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    print("saved")
print("Call Me Now:", "ready" if CallbackService(path, Path("unused")).info()["enabled"] else "off")

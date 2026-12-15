# SPDX-License-Identifier: AGPL-3.0-only
"""Run one image through the running app's API and save its result (incl. SAM 2 masks).

Usage: python tools/report_capture_api.py <image> <out_dir> [base_url]
"""
import base64
import json
import sys
import time
import urllib.request
import uuid
from pathlib import Path

src, out = Path(sys.argv[1]), Path(sys.argv[2])
base = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:8765"
out.mkdir(parents=True, exist_ok=True)
boundary = uuid.uuid4().hex
body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{src.name}\"\r\n"
        f"Content-Type: image/png\r\n\r\n").encode() + src.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
req = urllib.request.Request(base + "/api/optics/analyze", data=body,
                             headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
job = json.load(urllib.request.urlopen(req))["job_id"]
started = time.time()
while True:
    state = json.load(urllib.request.urlopen(f"{base}/api/optics/jobs/{job}"))
    if state.get("error"):
        raise SystemExit(state["error"])
    if state.get("result"):
        break
    time.sleep(.5)
result = state["result"]
result["stage_timings"] = state.get("stage_timings")
result["elapsed"] = time.time() - started
for key, m in result.get("augment", {}).get("masks", {}).items():
    (out / f"mask_{key.replace(':', '_')}.png").write_bytes(base64.b64decode(m["png"]))
(out / "api_result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
health = json.load(urllib.request.urlopen(base + "/api/optics/health"))
print("segmenter:", result["augment"]["segmenter"], "| health:", health.get("segmenter"))
print("masks:", {k: (v["bbox"], round(v["score"], 3)) for k, v in result["augment"]["masks"].items()})
print("timings:", result["stage_timings"], "elapsed %.1f s" % result["elapsed"])

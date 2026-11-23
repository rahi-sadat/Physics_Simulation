"""Client for the SAM 2 worker (sam_worker.py beside this file).

The worker runs in a separate Python environment that has SAM 2 and PyTorch. It is
found in this order: $SAM2_PYTHON, the repository's .venv-sam (created by
tools/setup_sam.ps1). It is
started lazily and kept alive. If none exists or it cannot start, callers get None
and the optics view falls back to classical ink segmentation (everything still works).
"""
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[3]  # repository root (backend/domains/optics -> root)
def _find_sam_python():
    if os.environ.get("SAM2_PYTHON"):
        return os.environ["SAM2_PYTHON"]
    for candidate in (
        ROOT / ".venv-sam/Scripts/python.exe",
        ROOT / ".venv-sam/bin/python",
    ):
        if candidate.is_file():
            return str(candidate)
    return str(ROOT / ".venv-sam/Scripts/python.exe")  # reported as missing; SAM is optional


SAM_PYTHON = _find_sam_python()
# A pip-installed sam2 needs no source checkout; SAM2_ROOT is only for a source checkout.
SAM_ROOT = os.environ.get("SAM2_ROOT") or str(ROOT)
SAM_CHECKPOINT = os.environ.get("SAM2_CHECKPOINT", str(ROOT / "models/sam2/sam2.1_hiera_tiny.pt"))


class SamClient:
    def __init__(self):
        self.process = None
        self.lock = threading.Lock()
        self.error = None
        self.device = None

    def _start(self):
        if self.process and self.process.poll() is None:
            return True
        if self.error:
            return False
        if not Path(SAM_PYTHON).is_file():
            self.error = f"SAM 2 Python not found at {SAM_PYTHON}"
            return False
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "SAM2_CHECKPOINT": SAM_CHECKPOINT,
               "PHYS_PARENT_PID": str(os.getpid())}
        self.process = subprocess.Popen(
            [SAM_PYTHON, "-u", str(Path(__file__).with_name("sam_worker.py"))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", env={**env, "SAM2_ROOT": SAM_ROOT}, cwd=SAM_ROOT)
        hello = self._read()
        if not hello or not hello.get("ok"):
            self.error = (hello or {}).get("error", "SAM 2 worker did not start")
            self.process.kill()
            self.process = None
            return False
        self.device = hello.get("device")
        return True

    def _read(self):
        # Skip any library chatter until a JSON line arrives.
        while True:
            line = self.process.stdout.readline()
            if not line:
                return None
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except json.JSONDecodeError:
                    continue

    def masks(self, image, prompts):
        """image: BGR array. prompts: [{id, box, points?, labels?}] -> {id: mask dict} or None."""
        if not prompts:
            return {}
        with self.lock:
            if not self._start():
                return None
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
                path = handle.name
            try:
                cv2.imwrite(path, image)
                self.process.stdin.write(json.dumps({"image": path, "prompts": prompts}) + "\n")
                self.process.stdin.flush()
                reply = self._read()
            except (BrokenPipeError, OSError) as exc:
                self.error = f"SAM 2 worker stopped: {exc}"
                self.process = None
                return None
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass
            if not reply or not reply.get("ok"):
                return None
            return reply["masks"]


SAM = SamClient()

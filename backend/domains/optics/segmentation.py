# SPDX-License-Identifier: AGPL-3.0-only
"""Client for the SAM 2 worker (sam_worker.py beside this file).

The worker runs in a separate Python environment that has SAM 2 and PyTorch. It is
found in this order: $SAM2_PYTHON, the repository's .venv-sam (created by
tools/setup_sam.ps1). It is
started on first use and stopped again after IDLE_SECONDS without work, so its
~3 GB model does not sit in memory beside the circuit and mechanics pipelines
(on an 8 GB machine that starves OCR). If none exists or it cannot start, callers get None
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


# Seconds without a segmentation request after which the worker is stopped.
IDLE_SECONDS = float(os.environ.get("SAM2_IDLE_SECONDS", "180"))


def enough_memory_to_preload(min_gb=12.0):
    """Preloading SAM at startup only pays off when memory is plentiful."""
    try:
        import psutil

        return psutil.virtual_memory().total / 2**30 >= min_gb
    except Exception:
        return False


class SamClient:
    def __init__(self):
        self.process = None
        self.lock = threading.Lock()
        self.error = None
        self.device = None
        self._last_used = 0.0
        self._reaper = None

    def _touch(self):
        import time

        self._last_used = time.monotonic()
        if self._reaper is None or not self._reaper.is_alive():
            self._reaper = threading.Thread(target=self._reap, name="sam-idle", daemon=True)
            self._reaper.start()

    def _reap(self):
        import time

        while True:
            time.sleep(min(30.0, max(1.0, IDLE_SECONDS / 4)))
            with self.lock:
                if self.process is None or self.process.poll() is not None:
                    self.process = None
                    return
                if time.monotonic() - self._last_used >= IDLE_SECONDS:
                    self.stop()
                    return

    def stop(self):
        """Stop the worker and free its memory; the next request starts it again."""
        process, self.process = self.process, None
        if process and process.poll() is None:
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()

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
        self._touch()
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
            self._touch()
            if not reply or not reply.get("ok"):
                return None
            return reply["masks"]


SAM = SamClient()

# SPDX-License-Identifier: AGPL-3.0-only
"""Optics API, copied from optics-sim's standalone app and mounted into the unified server.

Paths keep their original names (/api/optics/*, /library) so the augmented optics
view runs unchanged at /optics/.
"""

import os
import threading
from io import BytesIO

import cv2
import numpy as np
from fastapi import APIRouter, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from ...core.models import model_lease, register_model_release
from .analysis import MODEL, STAGES, analyze, detector
from .jobs import JobStore

router = APIRouter()
jobs = JobStore(limit=1)
register_model_release("optics", detector.cache_clear)


def warm_segmenter():
    """Start the SAM 2 worker in the background so the first upload is not slow.

    Only on machines with memory to spare: elsewhere it starts with the first optics
    figure, and in both cases it stops again when idle.
    """
    from .segmentation import SAM, enough_memory_to_preload

    if os.environ.get("OPTICS_SAM", "1") != "0" and enough_memory_to_preload():

        def warm():
            with SAM.lock:
                SAM._start()

        threading.Thread(target=warm, daemon=True).start()


def leased_analyze(image, progress, bengali=False):
    with model_lease("optics", lambda: progress("received")):
        return analyze(image, progress, bengali)


@router.post("/api/optics/analyze", status_code=202)
async def submit(image: UploadFile, bengali: bool = False):
    try:
        data = await image.read(16 * 1024 * 1024 + 1)
    finally:
        await image.close()
    if len(data) > 16 * 1024 * 1024:
        raise HTTPException(413, "Use an image under 16 MB.")
    try:
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > 20_000_000:
                raise HTTPException(413, "Use an image under 20 megapixels.")
            decoded = cv2.cvtColor(
                np.array(ImageOps.exif_transpose(source).convert("RGB")), cv2.COLOR_RGB2BGR
            )
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(400, "This file could not be decoded as an image.")
    try:
        job = jobs.start(lambda progress: leased_analyze(decoded, progress, bengali), stages=STAGES)
    except OverflowError:
        raise HTTPException(429, "An analysis is already running.")
    return {"job_id": job}


@router.get("/api/optics/jobs/{job_id}")
def get_job(job_id: str):
    try:
        return jobs.get(job_id)
    except KeyError:
        raise HTTPException(404, "Analysis expired or does not exist.")


@router.post("/api/optics/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    try:
        jobs.cancel(job_id)
    except KeyError:
        raise HTTPException(404, "Analysis expired or does not exist.")
    return {"cancelled": True}


@router.get("/api/optics/health")
def health():
    from .segmentation import SAM

    return {
        "checkpoint_present": MODEL.is_file(),
        "checkpoint": MODEL.name,
        "device": "cpu",
        "segmenter": f"SAM 2.1 on {SAM.device}"
        if SAM.device
        else (SAM.error or "SAM 2 starting"),
    }

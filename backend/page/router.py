# SPDX-License-Identifier: AGPL-3.0-only
"""Page library, multi-figure detection, figure crops and phone hand-off."""

import gzip
import json
import secrets
import socket
import threading
import time

import cv2
import numpy as np
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from ..core.preprocess import MAX_BYTES
from .circuit_region import printed_circuit_sample
from .figures import find_figures
from .layout_detector import DETECTOR_API_VERSION, layout_cache_key
from .store import page_bytes, store

router = APIRouter()


async def _read(image: UploadFile) -> bytes:
    data = await image.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, detail={"code": "too_large"})
    return data


async def _ingest(data: bytes, name: str, source: str) -> dict:
    try:
        key = await run_in_threadpool(store.ingest, data, name, source)
    except Exception as exc:
        code = (
            str(exc) if str(exc) in {"too_large", "too_many_pixels", "too_small"} else "undecodable"
        )
        raise HTTPException(415, detail={"code": code}) from exc
    return store.summary(key)


def _doc(doc_id):
    try:
        return store.get(doc_id)
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "expired"}) from exc


def _needs_print_sample(doc, figure):
    # The print-scale sample suppresses paper texture in camera photos. A rendered PDF page is
    # already clean, and shrinking it to that scale would erase thin wires and small labels.
    return bool(figure.get("printed_circuit_crop")) and "pdf" not in doc


def _page_image(doc, index):
    if not 0 <= index < len(doc["pages"]):
        raise HTTPException(404, detail={"code": "invalid_page"})
    raw = np.frombuffer(page_bytes(doc, index), np.uint8)
    return cv2.imdecode(raw, cv2.IMREAD_COLOR)


@router.post("/api/doc")
async def upload_doc(image: UploadFile = File(...)):
    data = await _read(image)
    return await _ingest(data, image.filename or "page", "upload")


@router.get("/api/page-detector")
def page_detector():
    """Allow the browser to distinguish this pipeline from an older running server."""
    from ..core.config import load_config, resolve_path

    settings = load_config().get("page_layout", {})
    files = [
        settings.get("weights", "models/layout/pp-doclayout-plus-l.onnx"),
        settings.get("spec", "models/layout/pp-doclayout-plus-l.yml"),
    ]
    return {
        "detector_version": DETECTOR_API_VERSION,
        "backend": settings.get("backend", "auto"),
        "model_files_present": all(resolve_path(p).is_file() for p in files),
    }


@router.get("/api/doc/{doc_id}")
def doc_summary(doc_id: str):
    _doc(doc_id)
    return store.summary(doc_id)


@router.get("/api/doc/{doc_id}/page/{index}.png")
def page_png(doc_id: str, index: int):
    doc = _doc(doc_id)
    if not 0 <= index < len(doc["pages"]):
        raise HTTPException(404, detail={"code": "invalid_page"})
    return Response(
        page_bytes(doc, index),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/api/doc/{doc_id}/page/{index}/thumb.jpg")
def page_thumb(doc_id: str, index: int):
    doc = _doc(doc_id)
    if not 0 <= index < len(doc["pages"]):
        raise HTTPException(404)
    return Response(
        page_bytes(doc, index, thumbnail=True),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.post("/api/doc/{doc_id}/page/{index}/figures")
async def page_figures(doc_id: str, index: int):
    doc = _doc(doc_id)
    version = layout_cache_key()
    versions = doc.setdefault("figure_versions", {})
    durations = doc.setdefault("detection_seconds", {})
    lock = doc.setdefault("locks", {}).setdefault(index, threading.Lock())

    def run():
        with lock:
            if index in doc["figures"] and versions.get(index) == version:
                return doc["figures"][index], durations[index], True
            started = time.perf_counter()
            figures = find_figures(_page_image(doc, index))
            elapsed = time.perf_counter() - started
            for f in figures:
                f["crop_url"] = f"/api/doc/{doc_id}/page/{index}/figure/{f['id']}.png?v={version}"
                f["prepare_url"] = (
                    f"/api/doc/{doc_id}/page/{index}/figure/{f['id']}/prepare?v={version}"
                )
                if f.get("printed_circuit_crop"):
                    f["analysis_url"] = f["crop_url"] + "&analysis=true"
                f["seconds"] = elapsed
            doc["figures"][index] = figures
            versions[index] = version
            durations[index] = elapsed
            return figures, elapsed, False

    figures, elapsed, cached = await run_in_threadpool(run)
    return {"figures": figures, "detection_seconds": elapsed, "cached": cached,
            "detector_version": DETECTOR_API_VERSION}


@router.get("/api/doc/{doc_id}/page/{index}/figure/{figure_id}.png")
def figure_png(doc_id: str, index: int, figure_id: str, analysis: bool = False):
    doc = _doc(doc_id)
    figures = doc["figures"].get(index) or []
    figure = next((f for f in figures if f["id"] == figure_id), None)
    if figure is None:
        raise HTTPException(404, detail={"code": "unknown_figure"})
    x0, y0, x1, y1 = figure["bbox"]
    page = _page_image(doc, index)
    crop = page[y0:y1, x0:x1]
    if analysis and _needs_print_sample(doc, figure):
        crop = printed_circuit_sample(crop, page.shape[0])
    ok, png = cv2.imencode(".png", crop)
    if not ok:
        raise HTTPException(500, detail={"code": "encode_failed"})
    return Response(
        png.tobytes(), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"}
    )


@router.post("/api/doc/{doc_id}/page/{index}/figure/{figure_id}/prepare")
def prepare_figure(
    doc_id: str,
    index: int,
    figure_id: str,
    domain: str,
    v: str,
    lang: str = "en",
    summary: bool = False,
    retry: bool = False,
):
    from ..app.analysis import run_analysis
    from ..domains import get
    from .suitability import reconstruction_issue

    doc = _doc(doc_id)
    if domain not in {"circuit", "mechanics", "optics"}:
        raise HTTPException(422, detail={"code": "unknown_domain"})
    if str(doc.get("figure_versions", {}).get(index)) != v:
        raise HTTPException(409, detail={"code": "stale_figure"})
    figures = doc["figures"].get(index, [])
    figure = next((f for f in figures if f["id"] == figure_id), None)
    if not figure:
        raise HTTPException(404)
    lang = "bn" if lang == "bn" else "en"
    key = (index, figure_id, domain, lang, v)
    # One lock per figure: different figures of a PDF are analysed side by side,
    # while a repeated request for the same figure waits for the first result.
    with doc.setdefault("prepare_lock", threading.Lock()):
        lock = doc.setdefault("prepare_locks", {}).setdefault(key, threading.Lock())
    with lock:
        cache = doc.setdefault("prepared", {})
        if retry and key in cache and cache[key][0]:
            # "Try again" after a failure: a transient error (OCR out of memory) or
            # a fixed server must get a fresh analysis, not the stored failure.
            del cache[key]
        if key not in cache:
            x, y, r, b = figure["bbox"]
            page = _page_image(doc, index)
            crop = page[y:b, x:r]
            if domain == "circuit" and _needs_print_sample(doc, figure):
                crop = printed_circuit_sample(crop, page.shape[0])
            if domain != "optics" and max(crop.shape[:2]) > 1800:
                scale = 1800 / max(crop.shape[:2])
                crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            started = time.perf_counter()
            result = run_analysis(crop, None, lang, "auto", domain=get(domain))
            analysis_seconds = time.perf_counter() - started
            reason = reconstruction_issue(domain, result)
            payload = (
                gzip.compress(json.dumps(result, allow_nan=False).encode(), compresslevel=1)
                if not reason
                else b""
            )
            needs_values = domain == "circuit" and any(
                part.get("value", {}).get("status") == "assumed"
                for part in result.get("netlist", {}).get("components", [])
                if part.get("type") in {"resistor", "voltage_source", "capacitor"}
            )
            entry = (reason, payload, needs_values, analysis_seconds)
            with doc["prepare_lock"]:  # other figures may be writing the cache now
                while (
                    cache
                    and sum(len(value[1]) for value in cache.values()) + len(payload)
                    > 32 * 1024 * 1024
                ):
                    del cache[next(iter(cache))]
                cache[key] = entry
        else:
            entry = cache[key]
        reason, payload, needs_values, analysis_seconds = entry
    if summary or reason:
        return {
            "state": "review" if reason else "ready",
            "reason": reason,
            "needs_values": needs_values,
            "analysis_seconds": analysis_seconds,
        }
    return Response(payload, media_type="application/json", headers={"Content-Encoding": "gzip"})


# ------------------------------------------------------------------ phone hand-off

_phone: dict[str, dict] = {}
_phone_lock = threading.Lock()
PHONE_TTL = 1800


def _lan_ip() -> str:
    """The address other devices on this Wi-Fi reach us at (no packet is sent)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def _session(token):
    with _phone_lock:
        now = time.monotonic()
        for key, value in list(_phone.items()):
            if now - value["created"] > PHONE_TTL:
                del _phone[key]
        if token not in _phone:
            raise HTTPException(404, detail={"code": "phone_session_expired"})
        return _phone[token]


@router.post("/api/phone/session")
def phone_session(request: Request):
    token = secrets.token_urlsafe(12)
    with _phone_lock:
        _phone[token] = {"created": time.monotonic(), "inbox": []}
    host = request.url.hostname or "127.0.0.1"
    from ..app.lan_guard import public_mode
    from ..app.network import lan_enabled

    if host in {"127.0.0.1", "localhost", "::1"}:
        # Opened on this computer: the phone reaches it over the Wi-Fi address.
        port = request.url.port or 80
        url = f"http://{_lan_ip()}:{port}/phone.html?t={token}"
    else:
        # Opened by address (LAN IP or a public https domain behind a proxy): the
        # phone uses that same address, scheme and port.
        url = f"{request.url.scheme}://{request.url.netloc}/phone.html?t={token}"
    return {
        "token": token,
        "url": url,
        "lan_enabled": lan_enabled() or public_mode(),
        "expires_seconds": PHONE_TTL,
    }


@router.post("/api/phone/{token}/upload")
async def phone_upload(token: str, image: UploadFile = File(...)):
    session = _session(token)
    data = await _read(image)
    summary = await _ingest(data, image.filename or "phone-capture", "phone")
    with _phone_lock:
        session["inbox"].append({"doc_id": summary["doc_id"], "name": summary["name"]})
    return {"received": True, "doc_id": summary["doc_id"]}


@router.get("/api/phone/{token}/inbox")
def phone_inbox(token: str, after: int = 0):
    session = _session(token)
    with _phone_lock:
        items = session["inbox"][after:]
        return {"items": items, "next": after + len(items)}

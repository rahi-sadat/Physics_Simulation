# SPDX-License-Identifier: AGPL-3.0-only
"""One-pass page OCR for mechanics figures (the optics-sim reader).

The whole page is read once by the local RapidOCR models, in this process, at a long
side of about 1450 px. On a laptop CPU this reads a textbook figure in ~3 s and
returns whole labels ("u = 25 m/s", "θ=24°", "L=45cm"). The tiled two-engine hybrid
reader splits one deadline between English and Bangla detection and often returns
nothing for the English labels in time; it remains the fallback when this pass
finds no text or its models are missing.
"""

from functools import lru_cache
import os
from pathlib import Path
import re
from threading import Lock
import time

import cv2
import numpy as np

from ...core import load_config

ROOT = Path(__file__).resolve().parents[3]
LONG_SIDE = 1450
_lock = Lock()


def output_rows(output):
    """(quad, text, score) rows from either RapidOCR output contract."""
    if hasattr(output, "txts"):
        boxes = output.boxes if getattr(output, "boxes", None) is not None else []
        texts = output.txts if output.txts is not None else []
        scores = output.scores if output.scores is not None else []
        return list(zip(boxes, texts, scores))
    if isinstance(output, tuple) and len(output) == 2:
        return output[0] or []
    return output or []


@lru_cache(maxsize=2)
def local_engine(detector, recognizer, classifier, keys, threads):
    """Offline RapidOCR from local model files (as in optics-sim and circuit-sim)."""
    import onnxruntime as ort
    from rapidocr import EngineType, RapidOCR

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        recognizer, sess_options=options, providers=["CPUExecutionProvider"]
    )
    if not session.get_modelmeta().custom_metadata_map.get("character") and not keys:
        # Without embedded characters RapidOCR would try to download a dictionary.
        raise ValueError("Recognizer lacks embedded characters; configure rec_keys_path")
    del session
    params = {
        "Det.model_path": detector,
        "Rec.model_path": recognizer,
        "Cls.model_path": classifier,
        "Det.engine_type": EngineType.ONNXRUNTIME,
        "Rec.engine_type": EngineType.ONNXRUNTIME,
        "Cls.engine_type": EngineType.ONNXRUNTIME,
        "EngineConfig.onnxruntime.intra_op_num_threads": threads,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "EngineConfig.onnxruntime.use_cuda": False,
        "EngineConfig.onnxruntime.use_dml": False,
        "Global.log_level": "warning",
    }
    if keys:
        params["Rec.rec_keys_path"] = keys
    return RapidOCR(params=params)


def model_file(value, name):
    path = Path(os.path.expandvars(os.path.expanduser(str(value or ""))))
    path = path if path.is_absolute() else ROOT / path
    if not value or not path.is_file():
        raise FileNotFoundError(f"Page OCR needs a local {name}; configure ocr.rapidocr.{name}")
    return str(path)


def engine():
    config = load_config()
    cfg = config.get("ocr", {}).get("rapidocr", {})
    threads = os.getenv("CIRCUIT_THREADS") or config.get("inference", {}).get("threads") or 2
    return local_engine(
        model_file(cfg.get("detector"), "detector"),
        model_file(cfg.get("recognizer"), "recognizer"),
        model_file(cfg.get("classifier"), "classifier"),
        model_file(cfg["rec_keys_path"], "rec_keys_path") if cfg.get("rec_keys_path") else None,
        max(1, int(threads)),
    )


# Ceiling/floor hatching read as text ("11111111", "//////"): never a label.
HATCH = re.compile(r"[1lI|/\\]{4,}")


REREAD_BELOW = 0.8
NAMED = re.compile(r"^\s*[A-Za-zμθΘω][\w]*\s*[:=]\s*\S")


def recognise(crop):
    with _lock:
        # RapidOCR keeps call flags on the engine (update_params): pass all three on
        # every call, or this recognition-only read disables detection for the next.
        out = engine()(crop, use_det=False, use_cls=False, use_rec=True)
    # Recognition only: there are no boxes, so read texts/scores directly.
    texts = getattr(out, "txts", None)
    scores = getattr(out, "scores", None)
    if texts is None and isinstance(out, tuple) and out and out[0]:
        texts, scores = [r[-2] for r in out[0]], [r[-1] for r in out[0]]
    if not texts:
        return None
    return str(texts[0]), float(scores[0])


def reread_tail(image, row):
    """Re-read a weak line from each word gap onwards.

    A Bangla caption followed by a Latin label on one line ("দোলকের দৈর্ঘ্য L = 20 cm")
    is detected as a single box; the Latin recogniser then garbles all of it
    ("002= 3201"). Read again from each word start (ink gaps along the line) and keep
    the best reading that contains a number, preferring a named one ("L = 20 cm")
    over its unnamed tail ("= 20 cm"). The box shrinks to the part that was read.
    """
    x0, y0, x1, y1 = (int(round(v)) for v in row["bbox"])
    h, w = image.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    crop = image[y0:y1, x0:x1]
    if crop.size == 0 or y1 - y0 < 8:
        return
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    ink = (gray < min(160, int(gray.mean()) - 40)).any(axis=0)
    gap = max(6, int(0.18 * (y1 - y0)))
    starts, run = [0], 0
    for x, inked in enumerate(ink):
        if not inked:
            run += 1
            continue
        if run >= gap and x > 0:
            starts.append(x)
        run = 0
    best = None
    for start in starts[:8]:
        left = max(0, start - 4)
        read = recognise(crop[:, left:])
        if not read or not re.search(r"\d", read[0]) or read[1] < 0.85:
            continue
        rank = (bool(NAMED.match(read[0])), read[1])
        if best is None or rank > best[0]:
            best = (rank, read, left)
    if best and best[1][1] > row["confidence"]:
        (_, (text, score), left) = best
        row.update(
            text=text,
            confidence=score,
            bbox=[float(x0 + left), float(y0), float(x1), float(y1)],
            engine="rapidocr-page-reread",
        )


def read_unclaimed_labels(image, rows, label_boxes, check=lambda: None):
    """Read each detected text label that no OCR reading accounts for.

    The page pass can propose no text box at all for a short label next to strokes
    ("24°" between an angle arc and a string), while the figure detector has boxed
    it as a label. Recognising that box alone reads it. A label already covered by a
    reading is left alone, so this never second-guesses text the page pass read.
    Appends to rows and returns the added rows.
    """
    h, w = image.shape[:2]
    added = []
    for box in label_boxes:
        check()
        x0, y0, x1, y1 = (float(v) for v in box)
        area = max(1.0, (x1 - x0) * (y1 - y0))

        def covered(row):
            a, b, c, d = row["bbox"]
            ix = max(0.0, min(c, x1) - max(a, x0))
            iy = max(0.0, min(d, y1) - max(b, y0))
            return ix * iy / area

        if any(covered(row) >= 0.3 and row.get("confidence", 0) >= 0.5 for row in rows):
            continue
        pad = max(4, int(0.15 * (y1 - y0)))
        a, b = max(0, int(x0) - pad), max(0, int(y0) - pad)
        c, d = min(w, int(np.ceil(x1)) + pad), min(h, int(np.ceil(y1)) + pad)
        if d - b < 8 or c - a < 6:
            continue
        try:
            read = recognise(image[b:d, a:c])
        except Exception:
            return added
        if not read or read[1] < 0.8:
            continue
        text = read[0].strip()
        if not text or HATCH.fullmatch(text):
            continue
        row = dict(
            text=text,
            bbox=[x0, y0, x1, y1],
            confidence=read[1],
            engine="rapidocr-label",
        )
        rows.append(row)
        added.append(row)
    return added


def read_page(image, *, diagnostics=None, check=lambda: None, **_):
    """Same contract as core.read_text: (rows, notes). Rows carry text, bbox, confidence."""
    diagnostics = diagnostics if diagnostics is not None else {}
    started = time.perf_counter()
    check()
    h, w = image.shape[:2]
    factor = min(2.0, LONG_SIDE / max(h, w))
    resized = cv2.resize(image, None, fx=factor, fy=factor, interpolation=cv2.INTER_LINEAR)
    with _lock:
        # Explicit flags: an earlier recognition-only call left use_det=False on the
        # shared engine, and the next page then returned no text at all.
        output = engine()(resized, use_det=True, use_cls=True, use_rec=True)
    check()
    rows = []
    for quad, text, score in output_rows(output):
        polygon = np.asarray(quad, dtype=float) / factor
        x0, y0 = polygon.min(axis=0)
        x1, y1 = polygon.max(axis=0)
        if not str(text).strip() or HATCH.fullmatch(str(text).strip()):
            continue
        rows.append(
            dict(
                text=str(text),
                bbox=[float(x0), float(y0), float(x1), float(y1)],
                confidence=float(score),
                engine="rapidocr-page",
            )
        )
    for row in rows:
        check()
        if row["confidence"] < REREAD_BELOW and re.search(r"[\d=]", row["text"]):
            reread_tail(image, row)
    diagnostics["engine_readings"] = [dict(r) for r in rows]
    diagnostics.setdefault("stages", []).append(
        dict(
            stage="rapidocr-page",
            status="ready",
            readings=len(rows),
            seconds=time.perf_counter() - started,
        )
    )
    return rows, []

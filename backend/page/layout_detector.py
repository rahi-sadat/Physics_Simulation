# SPDX-License-Identifier: AGPL-3.0-only
"""Offline document-layout inference, separate from physics-domain classification.

PP-DocLayout's exported graph returns class, score and page-space xyxy boxes.
Model/config files are installed explicitly; requests never download weights.
"""

from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
import json
import logging
from pathlib import Path

import cv2
import numpy as np
import yaml

from ..core.config import load_config, resolve_path
from ..core.inference import thread_count

log = logging.getLogger(__name__)
DETECTOR_API_VERSION = 5
FIGURE_KINDS = {"image", "chart", "figure"}
TEXT_KINDS = {
    "text",
    "aside_text",
    "paragraph_title",
    "doc_title",
    "figure_title",
    "header",
    "footer",
    "number",
    "reference",
    "reference_content",
    "footnote",
}


def layout_cache_key():
    """Expire page boxes when model files or relevant inference settings change."""
    cfg = load_config()
    settings = cfg.get("page_layout", {})
    signature = {
        "version": DETECTOR_API_VERSION,
        "layout": settings,
        "detector": cfg.get("detector"),
        "mechanics": cfg.get("mechanics"),
        "ocr": cfg.get("ocr"),
    }
    from .figures import _weights

    paths = [
        resolve_path(settings.get("weights", "models/layout/pp-doclayout-plus-l.onnx")),
        resolve_path(settings.get("spec", "models/layout/pp-doclayout-plus-l.yml")),
    ]
    paths += [_weights(domain)[0] for domain in ("circuit", "optics", "mechanics")]
    signature["files"] = [
        (str(p), p.stat().st_size, p.stat().st_mtime_ns) if p.is_file() else (str(p), None, None)
        for p in paths
    ]
    return hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Region:
    kind: str
    confidence: float
    bbox: tuple[float, float, float, float]


@dataclass
class PageLayout:
    available: bool
    regions: list[Region] = field(default_factory=list)
    source: str = "PP-DocLayout_plus-L"
    warning: str | None = None

    def figures(self, threshold=0.40):
        return [r for r in self.regions if r.kind in FIGURE_KINDS and r.confidence >= threshold]


@lru_cache(maxsize=2)
def _load(model, spec, model_mtime, spec_mtime, threads):
    import onnxruntime as ort

    config = yaml.safe_load(Path(spec).read_text(encoding="utf-8"))
    processors = {p["type"]: p for p in config["Preprocess"]}
    if processors["Resize"].get("keep_ratio", False):
        raise ValueError("Layout model requires the documented fixed-size resize")
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(model, sess_options=options, providers=["CPUExecutionProvider"])
    inputs = {v.name for v in session.get_inputs()}
    if "image" not in inputs or not inputs <= {"image", "im_shape", "scale_factor"}:
        raise ValueError("Unsupported layout ONNX input contract")
    return session, config, processors, inputs


def detect_layout(image, settings=None):
    settings = settings if settings is not None else load_config().get("page_layout", {})
    model = resolve_path(settings.get("weights", "models/layout/pp-doclayout-plus-l.onnx"))
    spec = resolve_path(settings.get("spec", "models/layout/pp-doclayout-plus-l.yml"))
    if not model.is_file() or not spec.is_file():
        return PageLayout(False, warning="layout_model_unavailable")
    try:
        session, config, processors, inputs = _load(
            str(model), str(spec), model.stat().st_mtime_ns, spec.stat().st_mtime_ns, thread_count()
        )
        h, w = image.shape[:2]
        th, tw = processors["Resize"]["target_size"]
        resized = cv2.resize(image, (tw, th), interpolation=processors["Resize"].get("interp", 2))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32)
        normalization = processors.get("NormalizeImage", {})
        if normalization.get("is_scale", True):
            rgb /= 255.0
        if normalization.get("norm_type", "mean_std") != "none":
            rgb = (rgb - np.asarray(normalization.get("mean", [0, 0, 0]), np.float32)) / np.asarray(
                normalization.get("std", [1, 1, 1]), np.float32
            )
        feed = {
            "image": np.ascontiguousarray(rgb.transpose(2, 0, 1)[None]),
            "im_shape": np.asarray([[th, tw]], np.float32),
            "scale_factor": np.asarray([[th / h, tw / w]], np.float32),
        }
        raw = session.run(None, {name: feed[name] for name in inputs})[0]
        if raw.ndim != 2 or raw.shape[1] != 6:
            raise ValueError("Unsupported layout ONNX output contract")
        names = config["label_list"]
        regions = []
        for cls, score, x, y, r, b in raw:
            if not np.isfinite([cls, score, x, y, r, b]).all() or not 0 <= int(cls) < len(names):
                continue
            if score < 0.35:
                continue
            box = (
                max(0.0, float(x)),
                max(0.0, float(y)),
                min(float(w), float(r)),
                min(float(h), float(b)),
            )
            if box[2] - box[0] >= 3 and box[3] - box[1] >= 3:
                regions.append(Region(names[int(cls)], float(score), box))
        return PageLayout(
            True, regions, source=config.get("Global", {}).get("model_name", model.stem)
        )
    except Exception:
        log.exception("Local page-layout inference failed; using the geometric fallback")
        return PageLayout(False, warning="layout_inference_failed")


def detect_page_layout(image, settings=None, check=lambda: None):
    """Retry two overlapping views only when a large page has no figure proposal.

    Every recovery proposal is still produced by the trained layout model. Empty
    views do not fall back to a whole-page figure or to domain keywords.
    """
    settings = settings if settings is not None else load_config().get("page_layout", {})
    result = detect_layout(image, settings)
    threshold = float(settings.get("confidence", 0.40))
    h, w = image.shape[:2]
    if not result.available or result.figures(threshold) or max(h, w) < 1400:
        return result
    vertical = h >= w
    side = h if vertical else w
    extent = round(side * 0.68)
    for start in (0, side - extent):
        check()
        crop = image[start : start + extent] if vertical else image[:, start : start + extent]
        view = detect_layout(crop, settings)
        if not view.available:
            continue
        for region in view.regions:
            if region.kind not in FIGURE_KINDS or region.confidence < max(0.50, threshold):
                continue
            a, b, c, d = region.bbox
            # Reject a proposal cut by an internal tile edge. The overlapping
            # view can supply its complete extent instead.
            low, high = (b, d) if vertical else (a, c)
            if (start > 0 and low < 3) or (start + extent < side and high > extent - 3):
                continue
            dx, dy = (0, start) if vertical else (start, 0)
            result.regions.append(
                Region(region.kind, region.confidence, (a + dx, b + dy, c + dx, d + dy))
            )
    return result

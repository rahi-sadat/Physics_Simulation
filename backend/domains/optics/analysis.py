# SPDX-License-Identifier: AGPL-3.0-only
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from .ocr import local_engine, output_rows
from .optics_text import project_distance_on_axis
from .optics_geometry import OpticalAxis, detect_optical_axis, extract_prism_geometry
from .interface import _ink as ink_mask, fit_interface
from .rays import fit_prism, prism_from_segments, vectorize
from .segmentation import SAM
from .recognition import interface_detection, recover_mirror, recover_optics

ROOT = Path(__file__).resolve().parents[3]  # repository root (backend/domains/optics -> root)
MODEL = Path(os.environ.get("OPTICS_MODEL", ROOT / "models/optics.pt"))
OCR = ROOT / "models/ocr"
TYPES = {
    "convex_lens", "concave_lens", "concave_mirror", "convex_mirror",
    "plane_mirror", "prism_body",
}
STAGES = ("received", "detect", "ocr", "geometry", "associate", "vectorize", "segment", "scene", "done")


@lru_cache(maxsize=1)
def detector():
    if not MODEL.is_file():
        raise FileNotFoundError(MODEL)
    os.environ.setdefault("YOLO_OFFLINE", "true")
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    os.environ.setdefault("YOLO_VERBOSE", "false")
    import torch
    from ultralytics import YOLO

    torch.set_num_threads(4)
    return YOLO(str(MODEL), task="detect")


def detect(image):
    result = detector().predict(image, imgsz=960, conf=0.22, device="cpu", verbose=False)[0]
    rows = [
        {"id": f"d{i}", "kind": result.names[int(cls)], "bbox": box, "confidence": score}
        for i, (box, cls, score) in enumerate(zip(
            result.boxes.xyxy.tolist(), result.boxes.cls.tolist(), result.boxes.conf.tolist()
        ))
    ]
    return recover_mirror(image, recover_optics(image, rows))


@lru_cache(maxsize=1)
def bengali_reader():
    from easyocr import Reader

    directory = OCR / "easyocr"
    if not (directory / "bengali.pth").is_file():
        raise FileNotFoundError("Local Bengali OCR weights are missing")
    return Reader(["bn", "en"], gpu=False, model_storage_directory=str(directory),
                  detector=False, download_enabled=False, verbose=False)


def read_text(image):
    directory = OCR / "rapidocr"
    paths = [directory / name for name in (
        "PP-OCRv6_det_small.onnx", "PP-OCRv6_rec_small.onnx", "ch_ppocr_mobile_v2.0_cls_mobile.onnx"
    )]
    if not all(path.is_file() for path in paths):
        raise FileNotFoundError("Local RapidOCR weights are missing")
    engine = local_engine(*map(str, paths), None, 3)
    factor = min(2, 1450 / max(image.shape[:2]))
    resized = cv2.resize(image, None, fx=factor, fy=factor, interpolation=cv2.INTER_LINEAR)
    rows = []
    # RapidOCR keeps call flags on the (cached, shared) engine: always pass all three.
    output = engine(resized, use_det=True, use_cls=True, use_rec=True)
    for quad, value, confidence in output_rows(output):
        polygon = np.asarray(quad, dtype=float) / factor
        x, y = polygon.min(axis=0)
        right, bottom = polygon.max(axis=0)
        rows.append({"id": f"t{len(rows)}", "text": str(value), "confidence": float(confidence),
                     "bbox": [float(v) for v in (x, y, right, bottom)]})
    return rows


def add_bengali(image, rows):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    reader = bengali_reader()
    for row in rows:
        x, y, right, bottom = [round(v) for v in row["bbox"]]
        results = reader.recognize(
            gray, horizontal_list=[[max(0, x), min(gray.shape[1], right),
                                    max(0, y), min(gray.shape[0], bottom)]],
            free_list=[], detail=1,
        )
        row["alternatives"] = [
            {"text": str(value), "confidence": float(score)} for _, value, score in results
        ]


def midpoint(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def prism_incident_ray(image, element, readings):
    vertices = element.get("vertices")
    if not vertices:
        return
    triangle = np.array([(p["x"], p["y"]) for p in vertices], dtype=np.float32)
    size = float(np.ptp(triangle[:, 0]))
    if size < 20:
        return
    ink = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    channels = image.astype(np.int16)
    colored = np.ptp(channels, axis=2) > 28
    source = element.get("rayOrigin")
    incident_label = next((midpoint(row["bbox"]) for row in readings
                           if "incident ray" in row["text"].lower()), None)
    candidates = []
    for mask in (colored.astype(np.uint8)*255, cv2.Canny(ink, 50, 150)):
        lines = cv2.HoughLinesP(mask, 1, np.pi/360, max(18, round(size*.038)),
                                minLineLength=size*.12, maxLineGap=size*.035)
        if lines is None:
            continue
        for x1, y1, x2, y2 in lines.reshape(-1, 4):
            a, b = np.array([x1, y1], dtype=float), np.array([x2, y2], dtype=float)
            distance = cv2.pointPolygonTest(triangle, tuple(a), True)
            other = cv2.pointPolygonTest(triangle, tuple(b), True)
            if distance > other:
                a, b, distance, other = b, a, other, distance
            if distance > -size*.065 or abs(other) > size*.075:
                continue
            span = b-a
            length = float(np.linalg.norm(span))
            for u, v in zip(triangle, np.roll(triangle, -1, axis=0)):
                edge = v-u
                matrix = np.column_stack((span, -edge))
                if abs(np.linalg.det(matrix)) < .13*length*np.linalg.norm(edge):
                    continue
                t, r = np.linalg.solve(matrix, u-a)
                if not .72 <= t <= 1.32 or not .06 <= r <= .94:
                    continue
                hit = a+t*span
                score = length - 1.5*abs(other)
                if source:
                    score -= np.linalg.norm(a-[source["x"], source["y"]])
                elif incident_label:
                    score -= np.linalg.norm((a+hit)/2-incident_label)
                elif a[0] > hit[0]:
                    score -= size*.45  # Conventional left-to-right diagrams.
                candidates.append((score, a, hit))
        if candidates:
            _, start, hit = max(candidates, key=lambda candidate: candidate[0])
            element["rayOrigin"] = dict(zip(("x", "y"), map(float, start)))
            element["rayTarget"] = dict(zip(("x", "y"), map(float, hit)))
            element["provenance"]["incident_ray"] = "detected source line and prism face"
            return


def geometry(image, detections):
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    bodies = []
    for candidate in sorted(detections, key=lambda d: -d["confidence"]):
        if candidate["kind"] not in TYPES:
            continue
        x, y = midpoint(candidate["bbox"])
        if any(body["kind"] == candidate["kind"] and
               body["bbox"][0] <= x <= body["bbox"][2] and
               body["bbox"][1] <= y <= body["bbox"][3] for body in bodies):
            continue
        bodies.append(candidate)
    centers = [dict(zip(("x", "y"), midpoint(d["bbox"]))) for d in bodies if d["kind"] != "prism_body"]
    axis = detect_optical_axis(gray, centers)
    if len(centers) > 1:
        # Lenses and mirrors of one system share the principal axis. A "lens" that
        # axis never crosses is page texture (a striped cloth or ruled margin under
        # a photographed book): it must not turn one lens into a compound system or
        # block the arrow pairing below. Long stripes can win the axis vote, so the
        # axis is taken through the most confident body alone (bodies are sorted).
        def crossed(line, d):
            x = midpoint(d["bbox"])[0]
            ay = line.start["y"] + (line.end["y"] - line.start["y"]) * x / max(1, width - 1)
            return d["bbox"][1] <= ay <= d["bbox"][3]

        lead = next(d for d in bodies if d["kind"] != "prism_body")
        anchor = detect_optical_axis(gray, [dict(zip(("x", "y"), midpoint(lead["bbox"])))])
        if anchor and crossed(anchor, lead):
            on_axis = [d for d in bodies if d["kind"] == "prism_body" or crossed(anchor, d)]
            if len(on_axis) < len(bodies):
                bodies = on_axis
                centers = [dict(zip(("x", "y"), midpoint(d["bbox"])))
                           for d in bodies if d["kind"] != "prism_body"]
                axis = anchor if len(centers) == 1 else detect_optical_axis(gray, centers)
    # A principal axis touches the bases of both arrows. A long parallel
    # construction ray can otherwise win the Hough vote.
    objects = [d for d in detections if d["kind"] == "object_arrow"]
    images = [d for d in detections if d["kind"] == "image_arrow"]
    axis_source = "hough"
    if len(centers) == 1 and objects and images:
        obj = max(objects, key=lambda d: d["confidence"])["bbox"]
        img = max(images, key=lambda d: d["confidence"])["bbox"]
        pairs = [(a, b) for a in (obj[1], obj[3]) for b in (img[1], img[3])]
        ox, ix = midpoint(obj)[0], midpoint(img)[0]
        if abs(ix-ox) > width*.06:
            a, b = min(pairs, key=lambda pair: abs(pair[0]-pair[1]) +
                       .5*abs((pair[0]+pair[1])/2-centers[0]["y"]))
            arrow_slope = (b-a)/(ix-ox)
            if abs(arrow_slope) < .18:
                y0 = a-arrow_slope*ox
                if not axis or abs(axis.start["y"] + (axis.end["y"]-axis.start["y"])*ox/max(1,width-1)-a) > max(5,height*.025):
                    axis = OpticalAxis({"x":0.0,"y":y0}, {"x":float(width-1),"y":y0+arrow_slope*(width-1)},
                                       float(np.degrees(np.arctan(arrow_slope))))
                    axis_source = "paired arrow bases"
    slope = (axis.end["y"] - axis.start["y"]) / max(1, width - 1) if axis else 0
    elements = []
    for body in bodies:
        x1, y1, x2, y2 = body["bbox"]
        x, box_y = midpoint(body["bbox"])
        y = axis.start["y"] + slope * x if axis else box_y
        if not y1 <= y <= y2:
            y = box_y
        kind = body["kind"]
        item = dict(id=body["id"], kind=kind, x=x, y=y, aperture=y2-y1,
                    slope=slope if kind != "prism_body" else 0, bbox=body["bbox"],
                    provenance={"element": body["id"],
                                "axis": axis_source if axis and y != box_y else "box center"})
        if kind == "prism_body":
            left, top, right, bottom = map(int, (x1, y1, x2, y2))
            crop = gray[top:bottom, left:right]
            if crop.size:
                _, ink = cv2.threshold(crop, 0, 1, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
                if np.count_nonzero(ink) >= 12:
                    prism = extract_prism_geometry(ink)
                    item["vertices"] = [
                        {"x": p["x"] + left, "y": p["y"] + top} for p in prism.vertices
                    ]
            sources = [d for d in detections if d["kind"] == "light_source"]
            if sources:
                source = max(sources, key=lambda d: d["confidence"])
                sx, sy = midpoint(source["bbox"])
                item["rayOrigin"] = {"x": sx, "y": sy}
                item["provenance"]["rayOrigin"] = source["id"]
            elements.append(item)
            continue

        # Prefer the arrow with a base nearest the axis and a tip separated from it.
        def arrow_cost(d):
            ax, _ = midpoint(d["bbox"])
            ay = y + slope * (ax - x)
            return min(abs(ay - d["bbox"][1]), abs(ay - d["bbox"][3])) + (1-d["confidence"]) * height * .1

        for role in ("object_arrow", "image_arrow"):
            arrows = [d for d in detections if d["kind"] == role
                      and not x1 <= midpoint(d["bbox"])[0] <= x2
                      and min(abs(y+slope*(midpoint(d["bbox"])[0]-x)-edge)
                              for edge in (d["bbox"][1], d["bbox"][3])) < max(8, (y2-y1)*.025)]
            if arrows:
                arrow = min(arrows, key=arrow_cost)
                ax, _ = midpoint(arrow["bbox"])
                ay = y + slope * (ax - x)
                tip = max((arrow["bbox"][1], arrow["bbox"][3]), key=lambda edge: abs(edge-ay))
                item[role] = {"x": ax, "height": tip-ay}
                item["provenance"][role] = arrow["id"]
        elements.append(item)
    return {"axis": axis.to_dict() if axis else None, "elements": elements}


def label(text):
    value = unicodedata.normalize("NFKC", text).translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    value = re.sub(r"\s+", "", value).upper()
    if match := re.fullmatch(r"(2)?F[12′'″]?", value):
        return "marker", 2 if match[1] else 1, None
    if match := re.search(r"F[=:]([+-]?\d+(?:\.\d+)?)(MM|CM|M|মিমি|সেমি|মিটার)", value):
        unit = {"মিমি": "mm", "সেমি": "cm", "মিটার": "m"}.get(match[2], match[2].lower())
        return "physical_focal", abs(float(match[1])), unit
    if match := re.search(r"(?<![A-Z])R[=:]([+-]?\d+(?:\.\d+)?)(MM|CM|M|মিমি|সেমি|মিটার)", value):
        # radius of curvature printed on a mirror figure: f = R / 2
        unit = {"মিমি": "mm", "সেমি": "cm", "মিটার": "m"}.get(match[2], match[2].lower())
        return "physical_focal", abs(float(match[1])) / 2, unit
    if match := re.search(r"(?:N([12]?)|Μ)[=:](\d+(?:\.\d+)?)", value):
        role = "incident_index" if match[1] == "1" else "refractive_index"
        return role, float(match[2]), None
    return None


def associate(elements, readings, width):
    # Circuit-Sim's distance/confidence cost with global assignment and a
    # dummy column per label. F and 2F can describe either side of one element.
    rows = []
    for row in readings:
        row["outcome"] = "unmatched"
        parsed = label(row["text"])
        if not parsed:
            parsed = next((p for r in row.get("alternatives", []) if (p := label(r["text"]))), None)
        if parsed:
            rows.append((row, parsed))
    slots = [(e, role, side, order) for e in elements for role, side, order in (
        ("marker", -1, 1), ("marker", 1, 1), ("marker", -1, 2), ("marker", 1, 2),
        ("physical_focal", 0, 0), ("refractive_index", 0, 0), ("incident_index", 0, 0))]
    costs = np.full((len(rows), len(slots) + len(rows)), 1e6)
    for i, (row, (role, value, _)) in enumerate(rows):
        x, y = midpoint(row["bbox"])
        costs[i, len(slots)+i] = .65
        for j, (element, target, side, order) in enumerate(slots):
            dx = x - element["x"]
            dy = y - element["y"] - element["slope"] * dx
            is_prism = element["kind"] == "prism_body"
            if target != role or (role in {"refractive_index", "incident_index"}) != is_prism:
                continue
            if role == "marker" and (dx*side < 5 or value != order or abs(dy) > max(25, element["aperture"]*.32)):
                continue
            costs[i, j] = np.hypot(dx, 2*dy)/width + (1-row["confidence"])*.2
        row["candidates"] = sorted({slots[j][0]["id"] for j in range(len(slots)) if costs[i, j] < .65})
    for i, j in zip(*linear_sum_assignment(costs)):
        if j >= len(slots) or costs[i, j] >= .65:
            continue
        row, (role, value, unit) = rows[i]
        element, _, side, _ = slots[j]
        row.update(outcome="assigned", assigned_to=element["id"], role=role)
        if role == "marker":
            point = dict(zip(("x", "y"), midpoint(row["bbox"])))
            # A label below an object/image base describes that very point.
            # Its text-box centre (especially with a subscript) is offset from
            # the printed dot and must not shift F or 2F away from the arrow.
            for arrow_role in ("object_arrow", "image_arrow"):
                arrow = element.get(arrow_role)
                if arrow and abs(point["x"]-arrow["x"]) < max(3, (row["bbox"][2]-row["bbox"][0])*.5):
                    point["x"] = arrow["x"]
                    point["y"] = element["y"] + element["slope"]*(arrow["x"]-element["x"])
                    if arrow_role == "object_arrow" and value == 1:
                        element["object_at_focus"] = True
                    break
            distance = project_distance_on_axis(
                point, element, float(np.degrees(np.arctan(element["slope"])))
            )
            element.setdefault("focal_markers", []).append({
                "reading": row["id"], "value": abs(distance)/value,
                "side": side,
            })
        else:
            element[role] = {"value": value, "unit": unit, "reading": row["id"]}


def compile_scene(elements, width, height):
    for e in elements:
        if e.get("incident_index"):
            e["n1"] = e["incident_index"]["value"]
        if e["kind"] in {"plane_mirror", "prism_body", "interface", "slab"}:
            continue
        markers = [m["value"] for m in e.get("focal_markers", [])]
        if e.get("object_at_focus") and e.get("object_arrow"):
            e["focal"] = float(abs(e["object_arrow"]["x"]-e["x"])*np.hypot(1, e["slope"]))
            e["provenance"]["focal"] = "object base at the printed focal point"
            continue
        if markers and max(markers) <= min(markers)*1.32:
            e["focal"] = float(np.median(markers))
            e["provenance"]["focal"] = "OCR focal markers"
        elif markers:
            e["focal_conflict"] = True
        obj, img = e.get("object_arrow"), e.get("image_arrow")
        if not obj or not img:
            continue
        side = 1 if obj["x"] < e["x"] else -1
        scale = np.hypot(1, e["slope"])
        u = abs(obj["x"] - e["x"])*scale
        v = (img["x"] - e["x"])*side*scale*(-1 if e["kind"].endswith("mirror") else 1)
        if abs(u+v) < 1 or u < 2 or abs(v) < 2:
            continue
        f = u*v/(u+v)
        converging = e["kind"] in {"convex_lens", "concave_mirror"}
        consistent = not markers or all(abs(abs(f)-m) <= .12*m for m in markers)
        if consistent and (f > 0) == converging and (v > 0) == (obj["height"]*img["height"] < 0):
            e["focal"] = float(abs(f))
            e["provenance"]["focal"] = "Estimated from detected object and image arrows"
    scene = {"version": 1, "width": width, "height": height, "units": "diagram pixels",
             "elements": elements}
    # The augmented canvas currently controls one element. Silently picking the
    # first lens changes a compound optical system into a different problem.
    if len(elements) > 1:
        scene["review_reason"] = (
            "This drawing contains multiple optical elements. "
            "A combined simulation is not supported yet; use a single-element diagram."
        )
    return scene


def interface_scene(image, axis, readings):
    height, width = image.shape[:2]
    text = " ".join(row["text"].lower() for row in readings)
    indices = {int(key): float(value) for key, value in re.findall(r"n\s*([12])\s*=\s*(\d+(?:\.\d+)?)", text)}
    if not axis or not (len(indices) == 2 or "refraction at a plane" in text):
        return None
    y = (axis["start"]["y"] + axis["end"]["y"]) / 2
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    lines = cv2.HoughLinesP(cv2.Canny(gray, 50, 150), 1, np.pi/180, 35,
                            minLineLength=min(width, height)*.09, maxLineGap=12)
    element = {"id":"interface", "kind":"interface", "slope":0, "n1":indices.get(1),
               "n2":indices.get(2), "provenance":{"element":"OCR and Hough boundary"}}
    if lines is None:
        return element
    expected = re.search(r"\bi\s*=\s*(\d+(?:\.\d+)?)", text)
    candidates = []
    for x1,y1,x2,y2 in lines.reshape(-1,4):
        if y1 > y2:
            x1,y1,x2,y2 = x2,y2,x1,y1
        dx, dy = float(x2-x1), float(y2-y1)
        if dy < height*.055 or not y1 < y or abs(y2-y) > height*.12:
            continue
        x = x1 + dx*(y-y1)/dy
        if not 0 <= x < width:
            continue
        incidence = float(np.degrees(np.arctan2(abs(dx),dy)))
        error = abs(incidence-float(expected[1])) if expected else 0
        if error < 14 and incidence > 8:
            candidates.append((np.hypot(dx,dy) - error*width*.008 - abs(y2-y)*2,
                               {"x":float(x1),"y":float(y1)}, {"x":float(x),"y":float(y)}))
    if candidates:
        _, element["rayOrigin"], element["rayTarget"] = max(candidates, key=lambda c:c[0])
    return element


def analyze(image, progress, bengali=False):
    height, width = image.shape[:2]
    report = {"warnings": [], "outcomes": {}}

    def stage(name, key, fn, fallback):
        progress(name, dict(report))
        try:
            result = fn()
            status = "ok"
        except Exception as exc:
            result = fallback
            status = "partial"
            report["warnings"] = [*report["warnings"], f"{name}: {exc}"]
        report[key] = result
        report["outcomes"] = {**report["outcomes"], name: status}
        return result

    detections = stage("detect", "detections", lambda: detect(image), [])
    readings = stage("ocr", "readings", lambda: read_text(image), [])
    if bengali and readings:
        try:
            add_bengali(image, readings)
        except Exception as exc:
            report["warnings"].append(f"Bengali OCR: {exc}")
            report["outcomes"]["ocr"] = "partial"
    geo = stage("geometry", "geometry", lambda: geometry(image, detections), {"elements": []})
    progress("associate", dict(report))
    try:
        associate(geo["elements"], readings, width)
        report["outcomes"]["associate"] = "ok"
    except (ValueError, ArithmeticError) as exc:
        report["warnings"].append(f"association: {exc}")
        report["outcomes"]["associate"] = "partial"
    # Ray vectorizer: every printed line (solid and dashed) as a segment.
    progress("vectorize", dict(report))
    try:
        segments = vectorize(image, [row["bbox"] for row in readings])
        report["outcomes"]["vectorize"] = "ok"
    except (cv2.error, ValueError, np.linalg.LinAlgError) as exc:
        segments = []
        report["warnings"].append(f"ray vectorizer: {exc}")
        report["outcomes"]["vectorize"] = "partial"
    if not geo["elements"]:
        # plane surface: rays, arrowheads and side labels (either direction, TIR, normal incidence)
        try:
            text = " ".join(row["text"] for row in readings)
            interface = fit_interface(image, readings, segments) if interface_detection(image, text, segments) else None
            if not interface:
                interface = interface_scene(image, geo.get("axis"), readings)
            if interface:
                geo["elements"].append(interface)
        except (ValueError, cv2.error, np.linalg.LinAlgError) as exc:
            report["warnings"].append(f"interface geometry: {exc}")
    for element in geo["elements"]:
        if element["kind"] != "prism_body":
            continue
        try:
            refine_prism(element, segments, ink_mask(image, readings))
            if not element.get("rayOrigin") or not element.get("rayTarget"):
                prism_incident_ray(image, element, readings)
        except (cv2.error, np.linalg.LinAlgError, ValueError) as exc:
            report["warnings"].append(f"prism rays: {exc}")
    # SAM 2 masks for the parts the student moves (object, lens/mirror).
    progress("segment", dict(report))
    prompts = sam_prompts(geo["elements"], detections)
    masks = SAM.masks(image, prompts) if prompts and os.environ.get("OPTICS_SAM", "1") != "0" else None
    report["augment"] = {"segments": segments, "masks": masks or {},
                         "segmenter": f"SAM 2.1 ({SAM.device})" if masks is not None and prompts else
                         ("classical (" + (SAM.error or "SAM disabled") + ")" if prompts else "none needed")}
    report["outcomes"]["segment"] = "ok" if masks is not None or not prompts else "partial"
    progress("scene", dict(report))
    report["scene"] = compile_scene(geo["elements"], width, height)
    report["outcomes"] = {**report["outcomes"], "scene": "ok"}
    return report


def refine_prism(element, segments, ink=None):
    """Prism corners from the printed sides, then incident/emergent rays (and n) from the printed rays."""
    if element.get("bbox"):
        corners = prism_from_segments(element["bbox"], segments)
        if corners:
            element["vertices"] = corners
            element["provenance"]["vertices"] = "triangle from printed sides (ray vectorizer)"
    if not element.get("vertices"):
        return
    printed = element.get("refractive_index", {}).get("value")
    fit = fit_prism(element["vertices"], segments, printed, ink)
    if not fit:
        return
    element["rayOrigin"], element["rayTarget"] = fit["rayOrigin"], fit["rayTarget"]
    element["provenance"]["incident_ray"] = (f"printed rays matched by Snell's law "
                                             f"(emergent direction residual {fit['residual_deg']:.2f} deg)")
    element["n2"] = printed or round(fit["n"], 3)
    if fit["fitted_n"]:
        element["provenance"]["n2"] = "fitted to the printed rays (no index printed)"


def sam_prompts(elements, detections):
    """Box prompts for SAM 2: the object arrow and the optical element of each lens/mirror scene."""
    prompts = []
    by_id = {d["id"]: d for d in detections}
    for element in elements:
        if element["kind"] in {"prism_body", "interface", "slab"}:
            continue
        if element.get("bbox"):
            prompts.append({"id": f"{element['id']}:element", "box": element["bbox"],
                            "points": [[element["x"], element["y"]]]})
        obj = by_id.get(element.get("provenance", {}).get("object_arrow"))
        if obj:
            x0, y0, x1, y1 = obj["bbox"]
            prompts.append({"id": f"{element['id']}:object", "box": obj["bbox"],
                            "points": [[(x0 + x1) / 2, y0 + (y1 - y0) * .35]]})
    return prompts








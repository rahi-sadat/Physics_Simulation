# SPDX-License-Identifier: AGPL-3.0-only
"""Memory-only store for uploaded pages (images or PDF pages). Nothing touches disk."""

import math
import threading
import time
import uuid

import cv2

from ..core.pdf import PdfSource, open_pdf, pdf_lock

MAX_DOCS = 12
TTL_SECONDS = 3600
MAX_PDF_PAGES = 24


def _render(pdf, index, side):
    import numpy as np

    with pdf_lock:
        page = pdf[index]
        try:
            w, h = page.get_size()
            bitmap = page.render(scale=min(PDF_DPI / 72, side / max(w, h)))
            try:
                return cv2.cvtColor(np.asarray(bitmap.to_pil().convert("RGB")), cv2.COLOR_RGB2BGR)
            finally:
                bitmap.close()
        finally:
            page.close()


def page_bytes(doc, index, thumbnail=False):
    page = doc["pages"][index]
    field = "thumb" if thumbnail else "png"
    with doc["page_lock"]:
        if field not in page:
            if "pdf" in doc:
                image = _render(doc["pdf"].document, index, 224 if thumbnail else FULL_SIDE)
            else:
                import numpy as np

                image = cv2.imdecode(np.frombuffer(page["png"], np.uint8), cv2.IMREAD_COLOR)
                scale = min(1, 224 / max(image.shape[:2]))
                image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            ok, encoded = cv2.imencode(".jpg" if thumbnail else ".png", image)
            if not ok:
                raise ValueError("undecodable")
            page[field] = encoded.tobytes()
        if field == "png" and "pdf" in doc:
            recent = doc.setdefault("recent_pages", {})
            recent.pop(index, None)
            recent[index] = None
            if len(recent) > 3:
                oldest = next(iter(recent))
                del recent[oldest]
                doc["pages"][oldest].pop("png", None)
        return page[field]


class DocStore:
    def __init__(self):
        self.docs: dict[str, dict] = {}
        self.lock = threading.RLock()

    def _cleanup(self):
        now = time.monotonic()
        for key, doc in list(self.docs.items()):
            if now - doc["touched"] > TTL_SECONDS:
                del self.docs[key]
        while len(self.docs) > MAX_DOCS:
            oldest = min(self.docs, key=lambda k: self.docs[k]["touched"])
            del self.docs[oldest]

    def add(self, name: str, pages: list, source: str = "upload") -> str:
        key = uuid.uuid4().hex[:16]
        encoded = []
        for image in pages:
            ok, png = cv2.imencode(".png", image)
            if not ok:
                raise ValueError("undecodable")
            encoded.append(
                {"png": png.tobytes(), "width": image.shape[1], "height": image.shape[0]}
            )
        return self._register(key, name, source, encoded)

    def ingest(self, data, name, source):
        if not data.startswith(b"%PDF-"):
            return self.add(name, [_decode_full(data)], source)
        source_pdf = PdfSource(data)
        try:
            with pdf_lock:
                pdf = source_pdf.document
                total = len(pdf)
                pages = []
                for index in range(min(total, MAX_PDF_PAGES)):
                    width, height = pdf.get_page_size(index)
                    scale = min(PDF_DPI / 72, FULL_SIDE / max(width, height))
                    if min(width, height) * scale < 8:
                        raise ValueError("too_small")
                    pages.append(
                        dict(width=math.ceil(width * scale), height=math.ceil(height * scale))
                    )
                if not pages:
                    raise ValueError("undecodable")
            return self._register(
                uuid.uuid4().hex[:16], name, source, pages, pdf=source_pdf, total=total
            )
        except Exception:
            source_pdf.close()
            raise

    def _register(self, key, name, source, encoded, **extra):
        with self.lock:
            self.docs[key] = {
                "name": name,
                "source": source,
                "pages": encoded,
                "page_lock": threading.Lock(),
                **extra,
                "figures": {},
                "created": time.time(),
                "touched": time.monotonic(),
            }
            self._cleanup()
        return key

    def get(self, key: str) -> dict:
        with self.lock:
            doc = self.docs[key]
            doc["touched"] = time.monotonic()
            return doc

    def summary(self, key: str) -> dict:
        doc = self.get(key)
        return {
            "doc_id": key,
            "name": doc["name"],
            "source": doc["source"],
            "page_count": len(doc["pages"]),
            "total_pages": doc.get("total", len(doc["pages"])),
            "pages": [
                {
                    "index": i,
                    "width": page["width"],
                    "height": page["height"],
                    "url": f"/api/doc/{key}/page/{i}.png",
                    "thumbnail": f"/api/doc/{key}/page/{i}/thumb.jpg",
                }
                for i, page in enumerate(doc["pages"])
            ],
        }


store = DocStore()


FULL_SIDE = 4200  # figure crops keep small labels readable; layout runs on a 1800 px copy
# Book figures are small on the page; 350 dpi gives OCR printed labels about 30 px tall.
PDF_DPI = 350


def _decode_full(data: bytes, page: int = 0):
    """Like core.preprocess.decode, but keeps up to FULL_SIDE px so crops stay sharp."""
    import io

    import numpy as np
    from PIL import Image, ImageOps

    from ..core.preprocess import MAX_BYTES, MAX_PIXELS

    if len(data) > MAX_BYTES:
        raise ValueError("too_large")
    if data.startswith(b"%PDF-"):
        with open_pdf(data) as document:
            return _render(document, page, FULL_SIDE)
    else:
        if data[4:8] == b"ftyp":
            import pillow_heif

            pillow_heif.register_heif_opener()
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > MAX_PIXELS:
            raise ValueError("too_many_pixels")
        im = ImageOps.exif_transpose(im).convert("RGB")
    if im.width < 8 or im.height < 8:
        raise ValueError("too_small")
    image = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
    ratio = min(1, FULL_SIDE / max(image.shape[:2]))
    if ratio < 1:
        image = cv2.resize(image, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    return image


def decode_pages(data: bytes) -> list:
    """Every page of a PDF (bounded), or the single uploaded image, at full resolution."""
    if data.startswith(b"%PDF-"):
        with open_pdf(data) as document:
            return [
                _render(document, i, FULL_SIDE) for i in range(min(len(document), MAX_PDF_PAGES))
            ]
    return [_decode_full(data)]

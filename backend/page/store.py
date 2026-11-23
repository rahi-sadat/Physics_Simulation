"""Memory-only store for uploaded pages (images or PDF pages). Nothing touches disk."""

import threading
import time
import uuid

import cv2

MAX_DOCS = 12
TTL_SECONDS = 3600
MAX_PDF_PAGES = 24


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
        with self.lock:
            self.docs[key] = {
                "name": name,
                "source": source,
                "pages": encoded,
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
            "pages": [
                {
                    "index": i,
                    "width": page["width"],
                    "height": page["height"],
                    "url": f"/api/doc/{key}/page/{i}.png",
                }
                for i, page in enumerate(doc["pages"])
            ],
        }


store = DocStore()


FULL_SIDE = 3200  # figure crops keep small labels readable; layout runs on a 1800 px copy


def _decode_full(data: bytes, page: int = 0):
    """Like core.preprocess.decode, but keeps up to FULL_SIDE px so crops stay sharp."""
    import io

    import numpy as np
    from PIL import Image, ImageOps

    from ..core.preprocess import MAX_BYTES, MAX_PIXELS

    if len(data) > MAX_BYTES:
        raise ValueError("too_large")
    if data.startswith(b"%PDF-"):
        import pypdfium2

        document = pypdfium2.PdfDocument(data)
        try:
            pdfpage = document[page]
            try:
                width, height = pdfpage.get_size()
                scale = min(250 / 72, FULL_SIDE / max(width, height))
                bitmap = pdfpage.render(scale=scale)
                try:
                    im = bitmap.to_pil().convert("RGB").copy()
                finally:
                    bitmap.close()
            finally:
                pdfpage.close()
        finally:
            document.close()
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
        import pypdfium2

        document = pypdfium2.PdfDocument(data)
        try:
            count = min(len(document), MAX_PDF_PAGES)
        finally:
            document.close()
        return [_decode_full(data, i) for i in range(count)]
    return [_decode_full(data)]

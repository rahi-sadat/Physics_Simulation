# SPDX-License-Identifier: AGPL-3.0-only
"""Serialize PDFium calls, including deferred document cleanup."""

import atexit
import threading
import weakref
from contextlib import contextmanager
from functools import cache

pdf_lock = threading.RLock()


def _close(document):
    with pdf_lock:
        document.close()


@cache
def _open_sources():
    # Register after PDFium has installed its own shutdown handler. Documents
    # still in the page library must close before PDFium releases its globals.
    sources = weakref.WeakSet()

    def close_remaining():
        with pdf_lock:
            for source in list(sources):
                source.close()

    atexit.register(close_remaining)
    return sources


class PdfSource:
    def __init__(self, data):
        import pypdfium2

        with pdf_lock:
            self.document = pypdfium2.PdfDocument(data)
            self.close = weakref.finalize(self, _close, self.document)
            _open_sources().add(self)


@contextmanager
def open_pdf(data):
    with pdf_lock:
        source = PdfSource(data)
        try:
            yield source.document
        finally:
            source.close()

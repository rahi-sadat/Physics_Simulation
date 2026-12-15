# SPDX-License-Identifier: AGPL-3.0-only
"""Living Physics server: the imported circuit + mechanics app (backend.app.main, kept
byte-identical) extended with the optics domain, the page explorer and phone hand-off.

Run: uvicorn backend.app.server:app
"""

from contextlib import asynccontextmanager

from starlette.routing import Mount

from ..domains.optics.router import router as optics_router, warm_segmenter
from ..page.router import router as page_router
from .lan_guard import LanGuard
from .main import app

app.title = "Living Physics"
app.version = "0.3.0"

# New routes must precede the static frontend mounted at "/".
static = [r for r in app.router.routes if isinstance(r, Mount) and r.path in {"", "/"}]
for route in static:
    app.router.routes.remove(route)
app.include_router(optics_router)
app.include_router(page_router)
app.router.routes.extend(static)

app.add_middleware(LanGuard)


@app.middleware("http")
async def revalidate_pages(request, call_next):
    # Pages must never come from a stale browser cache (e.g. an older app that used
    # the same port); hashed /assets files stay cacheable.
    response = await call_next(request)
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache"
    return response

_original_lifespan = app.router.lifespan_context


@asynccontextmanager
async def lifespan(application):
    import sys

    if "pytest" not in sys.modules:  # tests never need the SAM 2 GPU worker
        warm_segmenter()
    async with _original_lifespan(application) as state:
        yield state


app.router.lifespan_context = lifespan

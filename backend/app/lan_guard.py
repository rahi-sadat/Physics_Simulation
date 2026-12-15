# SPDX-License-Identifier: AGPL-3.0-only
"""When the server listens on the LAN (phone hand-off), other devices reach only
the phone capture page and its upload endpoint. Everything else stays local.

A public deployment (PHYSICS_PUBLIC=1, e.g. behind a Cloudflare Tunnel or a cloud proxy)
serves everyone, but never the endpoint that writes student corrections to disk."""

import os
import re

from fastapi.responses import JSONResponse, RedirectResponse

LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}
PHONE_PATHS = re.compile(
    r"^/(phone\.html|assets/[\w.\-]+|fonts/[\w.\-]+|favicon\.svg|api/phone/[\w\-]+/upload)$"
)
# Paths a public deployment refuses: anything that persists data on the server.
PUBLIC_BLOCKED = re.compile(r"^/api/corrections(/|$)")


def public_mode() -> bool:
    return os.environ.get("PHYSICS_PUBLIC", "0") == "1"


class LanGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            if public_mode():
                if PUBLIC_BLOCKED.match(path):
                    response = JSONResponse(
                        status_code=403, content={"detail": {"code": "disabled_in_public_mode"}}
                    )
                    return await response(scope, receive, send)
                return await self.app(scope, receive, send)
            client = (scope.get("client") or ("127.0.0.1", 0))[0]
            if client not in LOCAL and path in {"/", "/index.html"}:
                # A phone that types the address lands on the upload page, not an error.
                response = RedirectResponse("/phone.html", status_code=307)
                return await response(scope, receive, send)
            if client not in LOCAL and not PHONE_PATHS.match(path):
                response = JSONResponse(status_code=403, content={"detail": {"code": "local_only"}})
                return await response(scope, receive, send)
        return await self.app(scope, receive, send)

"""When the server listens on the LAN (phone hand-off), other devices reach only
the phone capture page and its upload endpoint. Everything else stays local."""

import re

from fastapi.responses import JSONResponse

LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}
PHONE_PATHS = re.compile(
    r"^/(phone\.html|assets/[\w.\-]+|fonts/[\w.\-]+|favicon\.svg|api/phone/[\w\-]+/upload)$"
)


class LanGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            client = (scope.get("client") or ("127.0.0.1", 0))[0]
            if client not in LOCAL and not PHONE_PATHS.match(scope.get("path", "")):
                response = JSONResponse(status_code=403, content={"detail": {"code": "local_only"}})
                return await response(scope, receive, send)
        return await self.app(scope, receive, send)

# SPDX-License-Identifier: AGPL-3.0-only
"""Public deployment mode: everyone may use the app, nobody may write to the server."""

import asyncio

from backend.app.lan_guard import LanGuard


def call(path, client_ip, monkeypatch, public):
    monkeypatch.setenv("PHYSICS_PUBLIC", "1" if public else "0")
    reached = []

    async def app(scope, receive, send):
        reached.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b""}

    scope = {"type": "http", "path": path, "method": "GET", "client": (client_ip, 5000), "headers": []}
    asyncio.run(LanGuard(app)(scope, receive, send))
    return sent[0]["status"], bool(reached)


def test_local_only_by_default(monkeypatch):
    assert call("/api/doc", "10.0.0.7", monkeypatch, public=False) == (403, False)
    assert call("/api/doc", "127.0.0.1", monkeypatch, public=False) == (200, True)
    assert call("/phone.html", "10.0.0.7", monkeypatch, public=False) == (200, True)


def test_public_mode_serves_remote_visitors(monkeypatch):
    for path in ("/", "/lab.html", "/lesson-player.html", "/api/health", "/api/doc"):
        assert call(path, "34.120.1.9", monkeypatch, public=True) == (200, True), path


def test_public_mode_never_persists_corrections(monkeypatch):
    for ip in ("34.120.1.9", "127.0.0.1"):
        assert call("/api/corrections", ip, monkeypatch, public=True) == (403, False)
        assert call("/api/corrections/x", ip, monkeypatch, public=True) == (403, False)
    assert call("/api/correctionsfoo", "34.120.1.9", monkeypatch, public=True) == (200, True)


def test_phone_link_uses_the_public_address(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.app.server import app

    monkeypatch.setenv("PHYSICS_PUBLIC", "1")
    client = TestClient(app, base_url="https://physics.example.org")
    body = client.post("/api/phone/session").json()
    assert body["url"].startswith("https://physics.example.org/phone.html?t=")
    assert body["lan_enabled"] is True

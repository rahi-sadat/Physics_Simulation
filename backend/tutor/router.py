# SPDX-License-Identifier: AGPL-3.0-only
"""/api/ask: queue, per-device limits, an answer cache, and a streamed reply.

The reply is newline-delimited JSON, one event per line:
  {"type": "queued", "position": 2}   while waiting for the model
  {"type": "started"}                 the model is answering
  {"type": "text", "text": "..."}     a piece of the answer
  {"type": "done", "cached": false}
  {"type": "error", "code": "..."}
"""

import asyncio
from collections import OrderedDict, deque
import hashlib
import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..app.limits import RateLimiter
from .prompt import build_messages
from .providers import TutorUnavailable, check_status, stream_answer
from .settings import tutor_settings

router = APIRouter()


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=2000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    language: Literal["en", "bn"] = "en"
    domain: str = Field(default="circuit", max_length=20)
    title: str = Field(default="", max_length=200)
    facts: list[str] = Field(default_factory=list, max_length=80)
    history: list[Turn] = Field(default_factory=list, max_length=6)


class TurnQueue:
    """First come, first served; reports each waiter's place in line."""

    def __init__(self):
        self.active = 0
        self.waiting = deque()

    async def wait(self, ticket, slots):
        while True:
            if self.active < slots and self.waiting and self.waiting[0] is ticket:
                self.waiting.popleft()
                self.active += 1
                return
            yield self.waiting.index(ticket) + 1
            await asyncio.sleep(0.5)

    def leave(self, ticket):
        if ticket in self.waiting:
            self.waiting.remove(ticket)

    def release(self):
        self.active -= 1


queue = TurnQueue()
cache: OrderedDict[str, str] = OrderedDict()
limiters: dict[tuple, RateLimiter] = {}


def limiter(name, limit, seconds):
    key = (name, limit, seconds)
    if key not in limiters:
        limiters[key] = RateLimiter(limit, seconds)
    return limiters[key]


def event(**data):
    return json.dumps(data, ensure_ascii=False) + "\n"


@router.get("/api/ask/status")
async def ask_status():
    return await check_status(tutor_settings())


@router.post("/api/ask")
async def ask(body: AskRequest, request: Request):
    cfg = tutor_settings()
    if not cfg["enabled"]:
        raise HTTPException(503, detail={"code": "tutor_disabled"})
    client = request.client.host if request.client else "unknown"
    if not limiter("minute", cfg["questions_per_minute"], 60).allow(client):
        raise HTTPException(429, detail={"code": "tutor_too_fast"})
    if not limiter("day", cfg["questions_per_day"], 86400).allow(client):
        raise HTTPException(429, detail={"code": "tutor_daily_limit"})
    if len(queue.waiting) >= cfg["max_queue"]:
        raise HTTPException(503, detail={"code": "tutor_busy"})

    messages = build_messages(
        body.domain, body.language, body.title, body.facts, body.history, body.question.strip()
    )
    key = None
    if not body.history:
        normalized = " ".join(body.question.lower().split())
        raw = json.dumps([cfg["model"], body.language, body.domain, body.facts, normalized])
        key = hashlib.sha256(raw.encode("utf-8")).hexdigest()

    async def reply():
        if key and key in cache:
            cache.move_to_end(key)
            yield event(type="text", text=cache[key])
            yield event(type="done", cached=True)
            return
        ticket = object()
        queue.waiting.append(ticket)
        try:
            async for position in queue.wait(ticket, max(1, int(cfg["concurrency"]))):
                yield event(type="queued", position=position)
        finally:
            queue.leave(ticket)
        try:
            yield event(type="started")
            answer = []
            async for piece in stream_answer(cfg, messages):
                answer.append(piece)
                yield event(type="text", text=piece)
            text = "".join(answer).strip()
            if key and text:
                cache[key] = text
                while len(cache) > cfg["cache_size"]:
                    cache.popitem(last=False)
            yield event(type="done", cached=False)
        except TutorUnavailable:
            yield event(type="error", code="tutor_unavailable")
        finally:
            queue.release()

    return StreamingResponse(
        reply(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )

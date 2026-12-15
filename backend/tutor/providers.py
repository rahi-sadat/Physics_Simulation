# SPDX-License-Identifier: AGPL-3.0-only
"""Streaming chat clients: Ollama's native API and any OpenAI-compatible endpoint."""

import json
import time

import httpx


class TutorUnavailable(Exception):
    """The model server cannot be reached or refused the request."""


async def stream_answer(cfg, messages):
    """Yield text pieces of the answer as they arrive."""
    if cfg["provider"] == "openai":
        pieces = _openai(cfg, messages)
    else:
        pieces = _ollama(cfg, messages)
    async for piece in pieces:
        yield piece


async def _ollama(cfg, messages):
    body = {
        "model": cfg["model"],
        "messages": messages,
        "stream": True,
        "keep_alive": cfg["keep_alive"],
        "options": {"temperature": cfg["temperature"], "num_predict": cfg["max_tokens"]},
    }
    timeout = httpx.Timeout(cfg["timeout_seconds"], connect=3)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", cfg["url"] + "/api/chat", json=body) as response:
                if response.status_code != 200:
                    await response.aread()
                    raise TutorUnavailable(f"ollama_{response.status_code}")
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        raise TutorUnavailable("ollama_error")
                    piece = (data.get("message") or {}).get("content")
                    if piece:
                        yield piece
                    if data.get("done"):
                        return
    except httpx.HTTPError as exc:
        raise TutorUnavailable(type(exc).__name__) from exc


async def _openai(cfg, messages):
    if not cfg.get("api_key"):
        raise TutorUnavailable("missing_api_key")
    body = {
        "model": cfg["model"],
        "messages": messages,
        "stream": True,
        "max_tokens": cfg["max_tokens"],
        "temperature": cfg["temperature"],
    }
    headers = {"Authorization": "Bearer " + cfg["api_key"]}
    timeout = httpx.Timeout(cfg["timeout_seconds"], connect=5)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST", cfg["url"] + "/chat/completions", json=body, headers=headers
            ) as response:
                if response.status_code != 200:
                    await response.aread()
                    raise TutorUnavailable(f"api_{response.status_code}")
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        return
                    choices = json.loads(payload).get("choices") or [{}]
                    piece = (choices[0].get("delta") or {}).get("content")
                    if piece:
                        yield piece
    except httpx.HTTPError as exc:
        raise TutorUnavailable(type(exc).__name__) from exc


_status_cache = {"at": 0.0, "key": None, "value": None}


async def check_status(cfg):
    """Whether the configured model can answer; cached for a few seconds."""
    key = (cfg["provider"], cfg["url"], cfg["model"], bool(cfg.get("api_key")))
    now = time.monotonic()
    if _status_cache["key"] == key and now - _status_cache["at"] < 10:
        return _status_cache["value"]
    value = {"available": False, "provider": cfg["provider"], "model": cfg["model"], "reason": None}
    if not cfg["enabled"]:
        value["reason"] = "disabled"
    elif cfg["provider"] == "openai":
        value["available"] = bool(cfg.get("api_key"))
        value["reason"] = None if value["available"] else "missing_api_key"
    else:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(2, connect=1)) as client:
                response = await client.get(cfg["url"] + "/api/tags")
            names = {model.get("name", "") for model in response.json().get("models", [])}
            wanted = cfg["model"] if ":" in cfg["model"] else cfg["model"] + ":latest"
            value["available"] = wanted in names or cfg["model"] in names
            value["reason"] = None if value["available"] else "model_missing"
        except (httpx.HTTPError, ValueError):
            value["reason"] = "unreachable"
    _status_cache.update(at=now, key=key, value=value)
    return value

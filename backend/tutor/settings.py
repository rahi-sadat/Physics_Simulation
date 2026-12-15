# SPDX-License-Identifier: AGPL-3.0-only
"""Tutor settings: built-in defaults, an optional `tutor:` section in config.local.yaml,
then environment variables (TUTOR_PROVIDER, TUTOR_URL, TUTOR_MODEL, TUTOR_API_KEY,
TUTOR_ENABLED)."""

import os

from ..core.config import load_config

DEFAULTS = {
    "enabled": True,
    # "ollama": a local Ollama server. "openai": any OpenAI-compatible chat API
    # (OpenAI, Groq, OpenRouter, Gemini's compatible endpoint, vLLM, LM Studio ...).
    "provider": "ollama",
    "url": "http://127.0.0.1:11434",
    "model": "qwen2.5:3b",
    "api_key": None,
    "max_tokens": 400,
    "temperature": 0.3,
    # One answer at a time suits a laptop GPU that also runs the figure reader.
    "concurrency": 1,
    "max_queue": 20,
    "questions_per_minute": 6,
    "questions_per_day": 100,
    "cache_size": 256,
    "timeout_seconds": 120,
    "keep_alive": "10m",
}


def tutor_settings():
    cfg = dict(DEFAULTS)
    cfg.update(load_config().get("tutor") or {})
    for name, key in [
        ("TUTOR_PROVIDER", "provider"),
        ("TUTOR_URL", "url"),
        ("TUTOR_MODEL", "model"),
        ("TUTOR_API_KEY", "api_key"),
    ]:
        if os.getenv(name):
            cfg[key] = os.getenv(name)
    if os.getenv("TUTOR_ENABLED"):
        cfg["enabled"] = os.getenv("TUTOR_ENABLED", "").lower() not in {"0", "false", "no"}
    cfg["provider"] = str(cfg["provider"]).lower()
    cfg["url"] = str(cfg["url"]).rstrip("/")
    return cfg

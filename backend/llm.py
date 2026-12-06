"""Shared Ollama JSON helper with schema validation and single retry."""

import json
import os
import urllib.error
import urllib.request
from typing import Any

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")


def ollama_json(prompt: str, schema_hint: str = "") -> dict[str, Any] | None:
    """Call Ollama /api/generate expecting JSON; retry once on failure, else return None."""
    url = os.environ.get("OLLAMA_URL", OLLAMA_URL).rstrip("/")
    model = os.environ.get("OLLAMA_MODEL", OLLAMA_MODEL)
    full_prompt = f"{prompt}\n\n{schema_hint}".strip() if schema_hint else prompt

    payload = json.dumps(
        {
            "model": model,
            "prompt": full_prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }
    ).encode("utf-8")

    for _ in range(2):
        try:
            req = urllib.request.Request(
                f"{url}/api/generate",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            parsed = json.loads(body["response"])
            if isinstance(parsed, dict):
                return parsed
        except (
            urllib.error.URLError,
            TimeoutError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            OSError,
        ):
            continue

    return None


def ollama_embedding(text: str, model: str = "nomic-embed-text") -> list[float] | None:
    """Call Ollama /api/embeddings and return a float vector, or None on failure."""
    cleaned = text.strip()
    if not cleaned:
        return None

    url = os.environ.get("OLLAMA_URL", OLLAMA_URL).rstrip("/")
    payload = json.dumps({"model": model, "prompt": cleaned}).encode("utf-8")

    for _ in range(2):
        try:
            req = urllib.request.Request(
                f"{url}/api/embeddings",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            vec = body.get("embedding")
            if isinstance(vec, list) and vec and all(isinstance(x, (int, float)) for x in vec):
                return [float(x) for x in vec]
        except (
            urllib.error.URLError,
            TimeoutError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            OSError,
        ):
            continue

    return None

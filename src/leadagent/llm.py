"""Provider-agnostic LLM client.

Uses Anthropic or OpenAI when an API key is present, and falls back to a
deterministic offline provider so the service, tests and CI run with no key.
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx


class LLM(Protocol):
    name: str

    def complete(self, system: str, prompt: str, *, json_mode: bool = False) -> str: ...


@dataclass
class AnthropicLLM:
    api_key: str
    model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")
    name: str = "anthropic"
    timeout: float = 60.0

    def complete(self, system: str, prompt: str, *, json_mode: bool = False) -> str:
        if json_mode:
            prompt += "\n\nRespond with a single valid JSON object and nothing else."
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
            json={"model": self.model, "max_tokens": 1500, "system": system,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])


@dataclass
class OpenAILLM:
    api_key: str
    model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    name: str = "openai"
    timeout: float = 60.0

    def complete(self, system: str, prompt: str, *, json_mode: bool = False) -> str:
        body = {"model": self.model,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = httpx.post(f"{self.base_url}/chat/completions",
                       headers={"Authorization": f"Bearer {self.api_key}"},
                       json=body, timeout=self.timeout)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


@dataclass
class OfflineLLM:
    """Deterministic stand-in. `handler(system, prompt)` returns the reply."""
    handler: Callable[[str, str], str]
    name: str = "offline"

    def complete(self, system: str, prompt: str, *, json_mode: bool = False) -> str:
        return self.handler(system, prompt)


def get_llm(offline_handler: Callable[[str, str], str]) -> LLM:
    if os.getenv("LLM_PROVIDER", "").lower() == "offline":
        return OfflineLLM(offline_handler)
    if key := os.getenv("ANTHROPIC_API_KEY"):
        return AnthropicLLM(key)
    if key := os.getenv("OPENAI_API_KEY"):
        return OpenAILLM(key)
    return OfflineLLM(offline_handler)


def parse_json(text: str) -> dict:
    """Extract the first JSON object from a model reply."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"no JSON object in reply: {text[:200]!r}")
    return json.loads(text[start : end + 1])

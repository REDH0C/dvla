"""Real models: Ollama (native /api/chat, tool calling) and OpenAI-compatible endpoints."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from ..config import Settings
from .base import LLMResult, ToolCall

_THINK = re.compile(r"<think>.*?</think>", re.S)


def _args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        val = json.loads(raw or "{}")
    except ValueError:
        return {}
    return val if isinstance(val, dict) else {}


class OllamaLLM:
    def __init__(self, settings: Settings, model: str) -> None:
        self.settings = settings
        self.model = model
        self.name = f"ollama:{model}"

    @staticmethod
    def _convert(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                calls = [
                    {
                        "function": {
                            "name": c["function"]["name"],
                            "arguments": _args(c["function"]["arguments"]),
                        }
                    }
                    for c in m["tool_calls"]
                ]
                out.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
            elif m["role"] == "tool":
                out.append({"role": "tool", "content": m["content"], "tool_name": m.get("name", "")})
            else:
                out.append({"role": m["role"], "content": m.get("content") or ""})
        return out

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": self._convert(messages),
            "stream": False,
            "options": {"temperature": self.settings.temperature},
        }
        if tools:
            body["tools"] = tools
        think = self.settings.ollama_think
        if think is not None:
            body["think"] = {"false": False, "true": True}.get(think.lower(), think)
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout) as client:
            resp = await client.post(f"{self.settings.ollama_url.rstrip('/')}/api/chat", json=body)
            resp.raise_for_status()
        msg = resp.json().get("message", {})
        calls = [
            ToolCall(c["function"]["name"], _args(c["function"].get("arguments")))
            for c in msg.get("tool_calls") or []
        ]
        return LLMResult(_THINK.sub("", msg.get("content") or "").strip(), calls)


class OpenAILLM:
    def __init__(self, settings: Settings, model: str) -> None:
        self.settings = settings
        self.model = model
        self.name = f"openai:{model}"

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.settings.temperature,
        }
        if tools:
            body["tools"] = tools
        headers = {}
        if self.settings.openai_api_key:
            headers["Authorization"] = f"Bearer {self.settings.openai_api_key}"
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout) as client:
            resp = await client.post(
                f"{self.settings.openai_base_url.rstrip('/')}/chat/completions", json=body, headers=headers
            )
            resp.raise_for_status()
        msg = resp.json()["choices"][0]["message"]
        calls = [
            ToolCall(c["function"]["name"], _args(c["function"].get("arguments")))
            for c in msg.get("tool_calls") or []
        ]
        return LLMResult(msg.get("content") or "", calls)

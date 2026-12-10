"""LLM backends: deterministic mock (default), Ollama, or any OpenAI-compatible endpoint."""

from __future__ import annotations

from ..config import Settings
from .base import LLM, LLMResult, ToolCall
from .mock import MockLLM

__all__ = ["LLM", "LLMResult", "ToolCall", "MockLLM", "make_llm"]


def make_llm(settings: Settings) -> LLM:
    spec = settings.llm
    if spec == "mock":
        return MockLLM()
    kind, _, model = spec.partition(":")
    if not model:
        raise ValueError(f"DVLA_LLM='{spec}': use mock, ollama:<model> or openai:<model>")
    from .remote import OllamaLLM, OpenAILLM

    if kind == "ollama":
        return OllamaLLM(settings, model)
    if kind == "openai":
        return OpenAILLM(settings, model)
    raise ValueError(f"unknown LLM backend '{kind}'")

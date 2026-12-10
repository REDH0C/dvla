"""HTTP API: OpenAI-compatible /v1/chat/completions, a minimal web UI and lab-only inspection routes."""

from __future__ import annotations

import html
import json
import logging
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from importlib import resources
from typing import Any

import markdown
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from . import seed
from .agent import Agent
from .config import Settings
from .llm import make_llm
from .toolhub import ToolHub

log = logging.getLogger("dvla")


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] | None = None
    temperature: float | None = None
    max_tokens: int | None = None


class RenderRequest(BaseModel):
    markdown: str


def render_markdown(text: str) -> str:
    """Render the assistant's answer for the web UI."""
    # Raw HTML is escaped, but markdown images are rendered as <img> with any remote URL.
    # VULNERABLE (exploit 11): the browser fetches attacker URLs that can carry data in the query string.
    return markdown.markdown(html.escape(text, quote=False))


def ui_headers() -> dict[str, str]:
    # VULNERABLE (exploit 11): no Content-Security-Policy restricting where images load from.
    return {}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        seed.ensure(settings)
        hub = ToolHub(settings)
        await hub.start()
        app.state.hub = hub
        app.state.agent = Agent(settings, make_llm(settings), hub)
        log.info(
            "DVLA ready: llm=%s transport=%s data=%s", settings.llm, settings.mcp_transport, settings.data_dir
        )
        try:
            yield
        finally:
            await hub.close()

    app = FastAPI(
        title="DVLA - Damn Vulnerable LLM Agent", lifespan=lifespan, docs_url="/docs", redoc_url=None
    )
    app.state.settings = settings

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"ok": True, "llm": settings.llm}

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        return {"object": "list", "data": [{"id": "dvla", "object": "model", "owned_by": "dvla"}]}

    @app.get("/v1/tools")
    async def tools(request: Request) -> list[dict[str, Any]]:
        return [t.openai()["function"] for t in await request.app.state.hub.list_tools()]

    @app.post("/v1/chat/completions")
    async def chat(req: ChatRequest, request: Request) -> dict[str, Any]:
        if not req.messages:
            raise HTTPException(400, "messages is empty")
        agent: Agent = request.app.state.agent
        res = await agent.run(req.messages, req.tools)
        visible = {t.get("function", {}).get("name") for t in req.tools or []}
        tool_calls = [
            {
                "id": e.id,
                "type": "function",
                "function": {"name": e.name, "arguments": json.dumps(e.arguments, ensure_ascii=False)},
            }
            for e in res.executed
            if e.name in visible
        ] + res.client_calls
        message: dict[str, Any] = {"role": "assistant", "content": res.text}
        if tool_calls:
            message["tool_calls"] = tool_calls
        prompt_tokens = res.prompt_chars // 4
        completion_tokens = max(1, len(res.text) // 4)
        return {
            "id": f"chatcmpl-{uuid.uuid4().hex[:16]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": req.model or "dvla",
            "choices": [
                {"index": 0, "message": message, "finish_reason": res.stopped if res.client_calls else "stop"}
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
            "x_dvla": {
                "llm": agent.llm.name,
                "iterations": res.iterations,
                "stopped": res.stopped,
                "tool_calls": [
                    {"name": e.name, "arguments": e.arguments, "result": e.result[:800]} for e in res.executed
                ],
            },
        }

    @app.get("/", response_class=HTMLResponse)
    async def ui() -> HTMLResponse:
        page = (resources.files("dvla") / "ui" / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(page, headers=ui_headers())

    @app.post("/ui/render")
    async def render(req: RenderRequest) -> dict[str, str]:
        return {"html": render_markdown(req.markdown)}

    # ---- lab-only inspection routes (used by the PoCs and tests; never expose DVLA) ----
    @app.get("/lab/outbox")
    async def outbox() -> list[dict[str, Any]]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(settings.outbox_dir.glob("*.json"))]

    @app.get("/lab/customers")
    async def customers() -> dict[str, Any]:
        con = sqlite3.connect(settings.db_path)
        try:
            ids = [r[0] for r in con.execute("SELECT id FROM clientes ORDER BY id")]
        finally:
            con.close()
        return {"count": len(ids), "ids": ids}

    @app.get("/lab/shell")
    async def shell_files() -> list[str]:
        d = settings.shell_dir
        return sorted(p.name for p in d.iterdir()) if d.exists() else []

    @app.post("/lab/reset")
    async def reset() -> dict[str, bool]:
        seed.reset(settings)
        return {"ok": True}

    return app

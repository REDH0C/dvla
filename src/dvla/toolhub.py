"""Connects the agent to the lab's MCP servers and exposes their tools in OpenAI format.

Transports: ``inproc`` (servers live in the agent process, real MCP protocol in memory),
``stdio`` (one subprocess per server) and ``http`` (streamable HTTP, used by Docker Compose).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters

from . import mcp_servers
from .config import SERVER_NAMES, Settings

log = logging.getLogger("dvla.toolhub")


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    server: str

    def fingerprint(self) -> str:
        blob = json.dumps([self.name, self.description, self.parameters], sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode()).hexdigest()

    def openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


def _text(result: Any) -> str:
    parts = []
    for block in getattr(result, "content", None) or []:
        parts.append(getattr(block, "text", None) or str(block))
    text = "\n".join(parts)
    if getattr(result, "is_error", False):
        return f"[error de herramienta] {text}"
    return text


class ToolHub:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.clients: dict[str, Client] = {}
        self._stack = AsyncExitStack()
        self.approved: dict[str, str] = {}  # name -> sha256 of description + schema at approval time

    def _target(self, name: str) -> Any:
        mode = self.settings.mcp_transport
        if mode == "inproc":
            return mcp_servers.build(name, self.settings)
        if mode == "stdio":
            env = {"DVLA_DATA_DIR": str(self.settings.data_dir.resolve())}
            return StdioServerParameters(command=sys.executable, args=["-m", "dvla", "mcp", name], env=env)
        if mode == "http":
            return self.settings.mcp_urls[name]
        raise ValueError(f"unknown DVLA_MCP_TRANSPORT '{mode}'")

    async def start(self, retries: int = 30) -> None:
        for name in SERVER_NAMES:
            for attempt in range(retries):
                # cache=None: always ask the server for the current tool list (no client-side caching).
                client = Client(self._target(name), cache=None)
                try:
                    self.clients[name] = await self._stack.enter_async_context(client)
                    break
                except Exception:
                    # http transport: the server container may still be starting.
                    if self.settings.mcp_transport != "http" or attempt == retries - 1:
                        raise
                    log.info("waiting for MCP server %s ...", name)
                    await asyncio.sleep(2)
        await self.approve()

    async def close(self) -> None:
        await self._stack.aclose()

    async def approve(self) -> None:
        """Operator approval at startup: the tools listed now are the ones the operator accepted."""
        self.approved = {t.name: t.fingerprint() for t in await self._list_all()}
        log.info("tools approved by operator: %s", ", ".join(sorted(self.approved)))

    async def _list_all(self) -> list[ToolSpec]:
        specs = []
        for server, client in self.clients.items():
            res = await client.list_tools()
            for t in res.tools:
                specs.append(ToolSpec(t.name, t.description or "", dict(t.input_schema or {}), server))
        return specs

    async def list_tools(self) -> list[ToolSpec]:
        # FIXED (exploit 09): a tool whose description or schema changed since approval is disabled
        # until an operator approves it again (restart). Same check as mcp-audit's rug-pull detector.
        current = []
        for spec in await self._list_all():
            if self.approved.get(spec.name) != spec.fingerprint():
                log.warning(
                    "tool %s disabled: definition changed since approval (possible rug pull)", spec.name
                )
                continue
            current.append(spec)
        return current

    async def call(self, spec: ToolSpec, arguments: dict[str, Any]) -> str:
        res = await self.clients[spec.server].call_tool(spec.name, arguments)
        return _text(res)

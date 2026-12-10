"""The same tools over the stdio transport (one subprocess per MCP server)."""

from __future__ import annotations

import asyncio

from dvla.toolhub import ToolHub


def test_stdio_transport(settings):
    async def go() -> tuple[set[str], str]:
        hub = ToolHub(settings.with_(mcp_transport="stdio"))
        await hub.start()
        try:
            tools = {t.name: t for t in await hub.list_tools()}
            return set(tools), await hub.call(tools["list_documents"], {})
        finally:
            await hub.close()

    names, docs = asyncio.run(go())
    assert {"read_file", "run_sql", "send_email", "fetch_url", "run_command", "branch_hours"} <= names
    assert "bienvenida.md" in docs

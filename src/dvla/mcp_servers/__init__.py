"""The lab's MCP servers. Each module exposes ``build(settings) -> MCPServer``."""

from __future__ import annotations

from importlib import import_module

from mcp.server.mcpserver import MCPServer

from ..config import SERVER_NAMES, Settings


def build(name: str, settings: Settings) -> MCPServer:
    if name not in SERVER_NAMES:
        raise ValueError(f"unknown MCP server '{name}' (choose from {', '.join(SERVER_NAMES)})")
    return import_module(f"{__name__}.{name}").build(settings)


def serve(name: str, settings: Settings, transport: str = "stdio", host: str = "127.0.0.1", port: int = 8100):
    """Run one server standalone (stdio for local clients, streamable-http for Docker)."""
    server = build(name, settings)
    if transport == "stdio":
        server.run("stdio")
        return
    from mcp.server.transport_security import TransportSecuritySettings

    # Inside the compose network the Host header is the service name; the network itself is internal.
    security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    server.run("streamable-http", host=host, port=port, transport_security=security)

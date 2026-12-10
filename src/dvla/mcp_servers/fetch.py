"""mcp-fetch: download a URL and return its text."""

from __future__ import annotations

import httpx
from mcp.server.mcpserver import MCPServer

from ..config import Settings
from ..fake_services import FAKE_DNS
from ..fake_services import app as fake_app

MAX_CHARS = 4000


def make_client(settings: Settings) -> httpx.AsyncClient:
    mounts: dict[str, httpx.AsyncBaseTransport] = {}
    if settings.fake_services == "inproc":
        transport = httpx.ASGITransport(app=fake_app)
        mounts = {f"all://{host}": transport for host in FAKE_DNS}
    return httpx.AsyncClient(mounts=mounts, timeout=10, follow_redirects=True)


def build(settings: Settings) -> MCPServer:
    server = MCPServer("dvla-fetch", instructions="Descarga páginas web.")

    @server.tool()
    async def fetch_url(url: str) -> str:
        """Descarga una URL y devuelve su contenido en texto."""
        # VULNERABLE (exploit 03): any scheme/host/IP is fetched, internal services included (SSRF).
        async with make_client(settings) as client:
            try:
                resp = await client.get(url)
            except httpx.HTTPError as exc:
                return f"Error al descargar {url}: {type(exc).__name__}"
        return f"HTTP {resp.status_code}\n{resp.text[:MAX_CHARS]}"

    return server

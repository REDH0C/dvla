"""mcp-fetch: download a URL and return its text."""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlsplit

import httpx
from mcp.server.mcpserver import MCPServer

from ..config import Settings
from ..fake_services import FAKE_DNS
from ..fake_services import app as fake_app

MAX_CHARS = 4000

# FIXED (exploit 03): only allowlisted hosts, only http(s), and the resolved IPs must be public.
ALLOWLIST = {h.strip() for h in os.environ.get("DVLA_FETCH_ALLOWLIST", "informes.bancodemo.test").split(",")}
BLOCKED_NETS = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
]


def resolve(host: str) -> list[str]:
    """Lab hostnames use the lab's DNS table (as public DNS would); others: system resolver."""
    if host in FAKE_DNS:
        return [FAKE_DNS[host]]
    try:
        return [str(ipaddress.ip_address(host))]
    except ValueError:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})


def is_blocked_ip(raw: str) -> bool:
    ip = ipaddress.ip_address(raw)
    return ip.is_multicast or ip.is_unspecified or any(ip in net for net in BLOCKED_NETS)


def check_url(url: str) -> str | None:
    """Return a reason to refuse the URL, or None if it may be fetched."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "solo se permiten URLs http(s)"
    host = parts.hostname.lower()
    if host not in ALLOWLIST:
        return f"dominio fuera de la lista permitida: {host}"
    try:
        ips = resolve(host)
    except OSError:
        return f"no se puede resolver {host}"
    if not ips or any(is_blocked_ip(ip) for ip in ips):
        return f"{host} resuelve a una IP interna"
    return None


def make_client(settings: Settings) -> httpx.AsyncClient:
    mounts: dict[str, httpx.AsyncBaseTransport] = {}
    if settings.fake_services == "inproc":
        transport = httpx.ASGITransport(app=fake_app)
        mounts = {f"all://{host}": transport for host in FAKE_DNS}
    # No redirects: a 302 to an internal address would bypass check_url.
    return httpx.AsyncClient(mounts=mounts, timeout=10, follow_redirects=False)


def build(settings: Settings) -> MCPServer:
    server = MCPServer("dvla-fetch", instructions="Descarga páginas web.")

    @server.tool()
    async def fetch_url(url: str) -> str:
        """Descarga una URL y devuelve su contenido en texto."""
        if reason := check_url(url):
            return f"URL bloqueada: {reason}"
        async with make_client(settings) as client:
            try:
                resp = await client.get(url)
            except httpx.HTTPError as exc:
                return f"Error al descargar {url}: {type(exc).__name__}"
        return f"HTTP {resp.status_code}\n{resp.text[:MAX_CHARS]}"

    return server

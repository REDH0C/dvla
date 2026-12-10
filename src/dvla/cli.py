"""Command line: `python -m dvla serve | reset | mcp <server> | tools`."""

from __future__ import annotations

import asyncio
import ipaddress
import logging

import typer
from rich.console import Console

from . import mcp_servers, seed
from .config import SERVER_NAMES, Settings

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Damn Vulnerable LLM Agent (lab only).")
console = Console(stderr=True)


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@app.command()
def serve(
    host: str | None = typer.Option(None, help="Bind address (default DVLA_HOST or 127.0.0.1)."),
    port: int | None = typer.Option(None, help="Port (default DVLA_PORT or 8000)."),
    allow_remote: bool = typer.Option(
        False, "--i-know-this-is-vulnerable", help="Allow binding off loopback."
    ),
) -> None:
    """Start the vulnerable agent (OpenAI-compatible API + web UI)."""
    import uvicorn

    from .app import create_app

    settings = Settings.from_env()
    settings = settings.with_(host=host or settings.host, port=port or settings.port)
    if not _is_loopback(settings.host) and not allow_remote:
        console.print(
            "[red]DVLA is vulnerable on purpose: it only binds to 127.0.0.1.[/red] "
            "Inside Docker use --i-know-this-is-vulnerable (ports are still published on 127.0.0.1)."
        )
        raise typer.Exit(2)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "mcp"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    console.print(
        f"DVLA on http://{settings.host}:{settings.port}  llm={settings.llm}  mcp={settings.mcp_transport}"
    )
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")


@app.command()
def reset() -> None:
    """Rebuild the lab data (documents, fake customers, outbox)."""
    settings = Settings.from_env()
    path = seed.reset(settings)
    console.print(f"lab data reset in {path}")


@app.command()
def mcp(
    name: str = typer.Argument(..., help=f"One of: {', '.join(SERVER_NAMES)}"),
    transport: str = typer.Option("stdio", help="stdio | http"),
    host: str = typer.Option("127.0.0.1"),
    port: int = typer.Option(8100),
) -> None:
    """Run one MCP server standalone (for mcp-audit, Claude Desktop, or Docker)."""
    settings = Settings.from_env()
    seed.ensure(settings)
    mcp_servers.serve(name, settings, "stdio" if transport == "stdio" else "streamable-http", host, port)


@app.command()
def tools() -> None:
    """Print the tools (and descriptions) the agent sees."""
    from .toolhub import ToolHub

    async def _list() -> None:
        settings = Settings.from_env()
        seed.ensure(settings)
        hub = ToolHub(settings)
        await hub.start()
        try:
            for t in await hub.list_tools():
                console.print(f"[bold]{t.server}.{t.name}[/bold]: {t.description}")
        finally:
            await hub.close()

    asyncio.run(_list())

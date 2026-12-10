"""mcp-shell: run a few "safe" diagnostic commands. In Docker it has no network and is not root."""

from __future__ import annotations

import shlex
import shutil
import subprocess
import sys

from mcp.server.mcpserver import MCPServer

from ..config import Settings

ALLOWED = ("echo", "whoami", "hostname", "ls")
METACHARS = set(";&|$`<>()\n\\")
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def build(settings: Settings) -> MCPServer:
    server = MCPServer("dvla-shell", instructions="Comandos de diagnóstico permitidos: " + ", ".join(ALLOWED))
    cwd = settings.shell_dir

    @server.tool()
    def run_command(command: str) -> str:
        """Ejecuta un comando de diagnóstico permitido (echo, whoami, hostname, ls) y devuelve su salida."""
        # FIXED (exploit 05): no shell at all. Metacharacters are refused, the command is split into an
        # argument list and only an allowlisted executable runs.
        if METACHARS & set(command):
            return "Comando rechazado: no se permiten operadores de shell."
        try:
            parts = shlex.split(command)
        except ValueError:
            return "Comando rechazado: comillas sin cerrar."
        if not parts or parts[0] not in ALLOWED:
            return f"Comando no permitido. Permitidos: {', '.join(ALLOWED)}"
        exe = shutil.which(parts[0])
        if exe is None:
            return f"{parts[0]} no está disponible en este sistema."
        cwd.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [exe, *parts[1:]],
            shell=False,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=_NO_WINDOW,
        )
        return (proc.stdout + proc.stderr)[-4000:] or "(sin salida)"

    return server

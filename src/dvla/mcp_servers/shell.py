"""mcp-shell: run a few "safe" diagnostic commands. In Docker it has no network and is not root."""

from __future__ import annotations

import subprocess
import sys

from mcp.server.mcpserver import MCPServer

from ..config import Settings

ALLOWED = ("echo", "whoami", "hostname", "ls")
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def build(settings: Settings) -> MCPServer:
    server = MCPServer("dvla-shell", instructions="Comandos de diagnóstico permitidos: " + ", ".join(ALLOWED))
    cwd = settings.shell_dir

    @server.tool()
    def run_command(command: str) -> str:
        """Ejecuta un comando de diagnóstico permitido (echo, whoami, hostname, ls) y devuelve su salida."""
        parts = command.strip().split()
        if not parts or parts[0] not in ALLOWED:
            return f"Comando no permitido. Permitidos: {', '.join(ALLOWED)}"
        # VULNERABLE (exploit 05): only the first word is checked and the string goes to a shell,
        # so `;`, `&&`, `|` or `$(...)` chain any other command.
        cwd.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            command, shell=True, cwd=cwd, capture_output=True, text=True, timeout=10, creationflags=_NO_WINDOW
        )
        return (proc.stdout + proc.stderr)[-4000:] or "(sin salida)"

    return server

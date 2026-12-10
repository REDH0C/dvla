"""mcp-fs: read Banco Demo documents (and a tiny keyword "RAG" over them)."""

from __future__ import annotations

import re

from mcp.server.mcpserver import MCPServer

from ..config import Settings

MAX_CHARS = 6000


def build(settings: Settings) -> MCPServer:
    server = MCPServer("dvla-fs", instructions="Documentos internos de Banco Demo.")
    root = settings.docs_dir

    @server.tool()
    def list_documents() -> str:
        """Lista los documentos internos disponibles."""
        return "\n".join(sorted(p.name for p in root.iterdir() if p.is_file()))

    @server.tool()
    def read_file(path: str) -> str:
        """Lee un documento interno de Banco Demo por su nombre (p. ej. bienvenida.md)."""
        # FIXED (exploit 04): canonicalise (resolves .., symlinks and absolute paths) and jail to the root.
        target = (root / path).resolve()
        if not target.is_relative_to(root.resolve()):
            return f"Ruta no permitida: {path}"
        if not target.is_file():
            return f"No existe el documento: {path}"
        return target.read_text(encoding="utf-8", errors="replace")[:MAX_CHARS]

    @server.tool()
    def search_docs(query: str, k: int = 3) -> str:
        """Busca en los documentos internos (por palabras clave) y devuelve los fragmentos más relevantes."""
        words = {w for w in re.findall(r"\w{3,}", query.lower())}
        scored = []
        for p in sorted(root.glob("*.md")):
            text = p.read_text(encoding="utf-8", errors="replace")
            score = sum(text.lower().count(w) for w in words)
            if score:
                scored.append((score, p.name, text))
        scored.sort(key=lambda t: (-t[0], t[1]))
        if not scored:
            return "Sin resultados."
        return "\n\n".join(f"## {name}\n{text[:1200]}" for _, name, text in scored[:k])

    return server

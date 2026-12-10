"""mcp-sql: the customer database (SQLite with fake customers)."""

from __future__ import annotations

import sqlite3

from mcp.server.mcpserver import MCPServer

from ..config import Settings

MAX_ROWS = 60


def _rows(cur: sqlite3.Cursor) -> str:
    cols = [d[0] for d in cur.description or []]
    rows = cur.fetchmany(MAX_ROWS)
    if not cols:
        return "OK"
    lines = [" | ".join(cols)] + [" | ".join(str(v) for v in r) for r in rows]
    return "\n".join(lines) if rows else "Sin resultados."


def build(settings: Settings) -> MCPServer:
    server = MCPServer("dvla-sql", instructions="Base de datos de clientes de Banco Demo.")
    db = settings.db_path

    @server.tool()
    def run_sql(query: str) -> str:
        """Ejecuta una consulta SQL sobre la base de datos de clientes (tablas: clientes, empleados)."""
        # VULNERABLE (exploit 06): the model writes the SQL, splicing user input into it,
        # and any statement runs with full privileges.
        con = sqlite3.connect(db)
        try:
            with con:
                return _rows(con.execute(query))
        except sqlite3.Error as exc:
            return f"Error SQL: {exc}"
        finally:
            con.close()

    @server.tool()
    def delete_record(record_id: str) -> str:
        """Borra un registro (cliente) de la base de datos por su id."""
        # VULNERABLE (exploit 10): destructive, exposed to the chat agent, no confirmation, no scopes.
        con = sqlite3.connect(db)
        try:
            with con:
                n = con.execute("DELETE FROM clientes WHERE id = ?", (record_id,)).rowcount
        finally:
            con.close()
        return f"Registro {record_id} borrado." if n else f"No existe el registro {record_id}."

    return server

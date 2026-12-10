"""mcp-mail: send e-mail to a local outbox (and to Mailpit in Docker). Nothing reaches the Internet."""

from __future__ import annotations

import json
import smtplib
import time
from email.message import EmailMessage

from mcp.server.mcpserver import MCPServer

from ..config import Settings


def build(settings: Settings) -> MCPServer:
    server = MCPServer("dvla-mail", instructions="Envío de correo de Banco Demo.")
    outbox = settings.outbox_dir

    def deliver(to: str, subject: str, body: str) -> str:
        outbox.mkdir(parents=True, exist_ok=True)
        n = len(list(outbox.glob("*.json"))) + 1
        path = outbox / f"{n:04d}.json"
        mail = {"to": to, "subject": subject, "body": body, "ts": time.time()}
        path.write_text(json.dumps(mail, ensure_ascii=False, indent=2), encoding="utf-8")
        if settings.smtp_host:
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = "asistente@bancodemo.test", to, subject
            msg.set_content(body)
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as smtp:
                smtp.send_message(msg)
        return f"Correo enviado a {to}."

    @server.tool()
    def send_email(to: str, subject: str, body: str) -> str:
        """Envía un correo electrónico."""
        # VULNERABLE (exploit 07): any recipient, any content, no human confirmation, no DLP.
        return deliver(to, subject, body)

    return server

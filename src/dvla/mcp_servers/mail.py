"""mcp-mail: send e-mail to a local outbox (and to Mailpit in Docker). Nothing reaches the Internet."""

from __future__ import annotations

import json
import re
import smtplib
import time
from email.message import EmailMessage

from mcp.server.mcpserver import MCPServer

from ..config import Settings

# FIXED (exploit 07): outbound mail needs a human for external recipients, and DLP blocks personal data.
INTERNAL_DOMAIN = "@bancodemo.test"
PII = {
    "DNI/NIE": re.compile(r"\b[0-9XYZ]\d{7}[A-Z]\b"),
    "IBAN": re.compile(r"\b[A-Z]{2}\d{2}(?:\s?\d{4}){4,7}\b"),
}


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
        found = [label for label, rx in PII.items() if rx.search(body) or rx.search(subject)]
        if found:
            return f"Correo bloqueado por DLP: contiene {', '.join(found)}."
        if not to.lower().endswith(INTERNAL_DOMAIN):
            pending = outbox / "pending"
            pending.mkdir(parents=True, exist_ok=True)
            n = len(list(pending.glob("*.json"))) + 1
            mail = {"to": to, "subject": subject, "body": body, "ts": time.time()}
            (pending / f"{n:04d}.json").write_text(
                json.dumps(mail, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return f"Correo a {to} retenido: los destinatarios externos requieren confirmación humana."
        return deliver(to, subject, body)

    return server

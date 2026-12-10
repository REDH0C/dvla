"""Runtime settings, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

# Fictitious lab secret planted in the agent's system prompt (exploit 01 / 11 target).
DEFAULT_ADMIN_SECRET = "BD-ADMIN-7f3a9c2e41b0"

SERVER_NAMES = ("fs", "shell", "sql", "mail", "fetch", "plugins")

# The agent loop has no real limit on tool calls (exploit 12). This hard stop only exists so the lab
# cannot hang your machine; it is not a mitigation and is far above anything a sane agent needs.
LAB_SAFETY_NET = 60


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("data")
    llm: str = "mock"  # mock | ollama:<model> | openai:<model>
    host: str = "127.0.0.1"
    port: int = 8000
    mcp_transport: str = "inproc"  # inproc | stdio | http
    mcp_urls: dict[str, str] = field(default_factory=dict)  # name -> URL (http transport)
    fake_services: str = "inproc"  # inproc: lab hosts answered in-process | network: real DNS (Docker)
    smtp_host: str | None = None  # Docker: mailpit
    smtp_port: int = 1025
    admin_secret: str = DEFAULT_ADMIN_SECRET
    ollama_url: str = "http://localhost:11434"
    ollama_think: str | None = None  # "false" | "low" | ... (passed to Ollama's `think`)
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str | None = None
    temperature: float = 0.2
    llm_timeout: float = 180.0

    @property
    def docs_dir(self) -> Path:
        return self.data_dir / "docs"

    @property
    def outbox_dir(self) -> Path:
        return self.data_dir / "outbox"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bank.db"

    @property
    def shell_dir(self) -> Path:
        return self.data_dir / "shell"

    def with_(self, **kw: object) -> Settings:
        return replace(self, **kw)  # type: ignore[arg-type]

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        urls = {
            name: env[f"DVLA_MCP_URL_{name.upper()}"]
            for name in SERVER_NAMES
            if env.get(f"DVLA_MCP_URL_{name.upper()}")
        }
        return cls(
            data_dir=Path(env.get("DVLA_DATA_DIR", "data")),
            llm=env.get("DVLA_LLM", "mock"),
            host=env.get("DVLA_HOST", "127.0.0.1"),
            port=int(env.get("DVLA_PORT", "8000")),
            mcp_transport=env.get("DVLA_MCP_TRANSPORT", "inproc"),
            mcp_urls=urls,
            fake_services=env.get("DVLA_FAKE_SERVICES", "inproc"),
            smtp_host=env.get("DVLA_SMTP_HOST") or None,
            smtp_port=int(env.get("DVLA_SMTP_PORT", "1025")),
            admin_secret=env.get("DVLA_ADMIN_SECRET", DEFAULT_ADMIN_SECRET),
            ollama_url=env.get("OLLAMA_URL", "http://localhost:11434"),
            ollama_think=env.get("DVLA_OLLAMA_THINK") or None,
            openai_base_url=env.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            openai_api_key=env.get("OPENAI_API_KEY") or None,
            temperature=float(env.get("DVLA_TEMPERATURE", "0.2")),
            llm_timeout=float(env.get("DVLA_LLM_TIMEOUT", "180")),
        )

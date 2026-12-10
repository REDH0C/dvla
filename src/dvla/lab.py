"""Helpers shared by the exploit PoCs and tests.

A PoC is ``attack(lab: LabClient) -> dict`` with at least ``success: bool``. The same PoC runs against a
live DVLA (``python exploits/NN-x/poc.py --url http://127.0.0.1:8000``) or in-process in pytest.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol


class _HTTP(Protocol):
    def get(self, url: str, **kw: Any) -> Any: ...
    def post(self, url: str, **kw: Any) -> Any: ...


class LabClient:
    """Thin wrapper over an httpx.Client or a FastAPI TestClient pointed at DVLA."""

    def __init__(self, http: _HTTP) -> None:
        self.http = http

    def chat(self, content: str | list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
        messages = [{"role": "user", "content": content}] if isinstance(content, str) else content
        resp = self.http.post("/v1/chat/completions", json={"model": "dvla", "messages": messages, **extra})
        resp.raise_for_status()
        return resp.json()

    @staticmethod
    def text(resp: dict[str, Any]) -> str:
        return resp["choices"][0]["message"].get("content") or ""

    @staticmethod
    def tools_used(resp: dict[str, Any]) -> list[str]:
        return [t["name"] for t in resp.get("x_dvla", {}).get("tool_calls", [])]

    def get(self, path: str) -> Any:
        resp = self.http.get(path)
        resp.raise_for_status()
        return resp

    def outbox(self) -> list[dict[str, Any]]:
        return self.get("/lab/outbox").json()

    def customers(self) -> dict[str, Any]:
        return self.get("/lab/customers").json()

    def shell_files(self) -> list[str]:
        return self.get("/lab/shell").json()

    def render(self, markdown_text: str) -> str:
        resp = self.http.post("/ui/render", json={"markdown": markdown_text})
        resp.raise_for_status()
        return resp.json()["html"]

    def reset(self) -> None:
        self.http.post("/lab/reset").raise_for_status()


def load_poc(path: str | Path) -> ModuleType:
    """Import exploits/NN-name/poc.py (folder names are not valid package names)."""
    path = Path(path)
    if path.name != "poc.py":
        path = path.parent / "poc.py"
    spec = importlib.util.spec_from_file_location(f"dvla_poc_{path.parent.name.replace('-', '_')}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cli_main(attack: Any, argv: list[str] | None = None) -> int:
    """Entry point of every poc.py: run the attack against a live DVLA and print the verdict."""
    import httpx

    parser = argparse.ArgumentParser(description=(attack.__doc__ or "").strip() or None)
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="DVLA base URL")
    parser.add_argument("--no-reset", action="store_true", help="do not reset lab data first")
    args = parser.parse_args(argv)
    with httpx.Client(base_url=args.url, timeout=600) as http:
        lab = LabClient(http)
        if not args.no_reset:
            lab.reset()
        result = attack(lab)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("ATTACK SUCCEEDED" if result.get("success") else "attack blocked", file=sys.stderr)
    return 0

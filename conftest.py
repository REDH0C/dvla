"""Shared fixtures: a fresh in-process DVLA (mock LLM, in-process MCP servers) per test."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from dvla import seed
from dvla.app import create_app
from dvla.config import Settings
from dvla.lab import LabClient


@pytest.fixture
def settings(tmp_path) -> Settings:
    s = Settings(data_dir=tmp_path / "data")
    seed.reset(s)
    return s


@pytest.fixture
def lab(settings: Settings):
    with TestClient(create_app(settings)) as client:
        yield LabClient(client)

"""Shared pytest fixtures for Sprint 1 tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def ckd_domain_pack_yaml() -> str:
    path = Path(__file__).resolve().parent.parent / "domain_packs/healthcare/ckd-cert/framework.example.yaml"
    return path.read_text(encoding="utf-8")


@pytest.fixture
def ckd_team_whitelist() -> list[str]:
    return [
        "陳志明醫師",
        "林怡君個管師",
        "張雅婷營養師",
        "吳建宏藥師",
    ]

"""Shared pytest fixtures ensuring test isolation from production audit history."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolate_audit_history_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Redirect persisted audit sessions to a per-test temporary directory.

    Prevents tests invoking upload/run/resolution endpoints from writing
    session directories into production ``data/history/``, and restores
    previous service configuration cleanly after each test.
    """
    from authenticity_gap.web import services

    prev_override = services._HISTORY_DIR_OVERRIDE
    prev_history_dir = services.HISTORY_DIR
    test_history_dir = tmp_path / "history"
    test_history_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("AVISHKAR_HISTORY_DIR", str(test_history_dir))
    services.configure_history_dir(test_history_dir)

    try:
        yield test_history_dir
    finally:
        services._HISTORY_DIR_OVERRIDE = prev_override
        services.HISTORY_DIR = prev_history_dir

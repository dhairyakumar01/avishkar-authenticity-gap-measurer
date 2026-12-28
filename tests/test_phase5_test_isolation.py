"""Phase 5 regression tests for pytest history isolation and direct dependencies."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


def _make_sample_csv(seed: int = 42, n: int = 60) -> bytes:
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({
        "age": rng.integers(20, 65, size=n),
        "segment": rng.choice(["A", "B", "C"], size=n),
        "y": rng.choice([0, 1], size=n),
    })
    return df.to_csv(index=False).encode("utf-8")


def _snapshot_prod_history() -> set[str]:
    prod_dir = services.DEFAULT_HISTORY_DIR
    if not prod_dir.exists():
        return set()
    return {p.name for p in prod_dir.iterdir() if p.is_dir()}


def test_audit_session_persists_to_temp_history_and_leaves_prod_untouched(isolate_audit_history_dir):
    """Uploading and running an audit persists inside tmp_path, never production data/history/."""
    before = _snapshot_prod_history()
    app = create_app({"TESTING": True})
    client = app.test_client()

    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_make_sample_csv(1)), "real.csv"),
            "synth_file": (io.BytesIO(_make_sample_csv(2)), "synth.csv"),
            "audit_name": "Phase 5 Isolation Test",
        },
        content_type="multipart/form-data",
    )
    assert resp_up.status_code == 201
    sid = resp_up.get_json()["session_id"]

    resp_run = client.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "min_support": 5})
    assert resp_run.status_code == 200

    assert services.get_history_dir() == isolate_audit_history_dir
    assert (isolate_audit_history_dir / sid / "session.json").exists()
    assert not (services.DEFAULT_HISTORY_DIR / sid).exists()
    assert _snapshot_prod_history() == before


def test_create_app_history_dir_config_override(tmp_path: Path):
    """Flask app factory injects HISTORY_DIR configuration cleanly into services."""
    custom_hist = tmp_path / "custom_app_history"
    app = create_app({"TESTING": True, "HISTORY_DIR": str(custom_hist)})
    assert services.get_history_dir() == custom_hist
    assert custom_hist.exists()

    client = app.test_client()
    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_make_sample_csv(3)), "real.csv"),
            "synth_file": (io.BytesIO(_make_sample_csv(4)), "synth.csv"),
            "audit_name": "App Factory Config Test",
        },
        content_type="multipart/form-data",
    )
    assert resp_up.status_code == 201
    sid = resp_up.get_json()["session_id"]
    assert (custom_hist / sid / "session.json").exists()


def test_configure_history_dir_restores_previous_and_default(tmp_path: Path, monkeypatch):
    """Clearing override and env var restores DEFAULT_HISTORY_DIR (production data/history/)."""
    alt_dir = tmp_path / "alt_history"
    services.configure_history_dir(alt_dir)
    assert services.get_history_dir() == alt_dir

    monkeypatch.delenv("AVISHKAR_HISTORY_DIR", raising=False)
    services.configure_history_dir(None)
    assert services.get_history_dir() == services.DEFAULT_HISTORY_DIR
    assert services.get_history_dir() == services.DATA_DIR / "history"


def test_tests_do_not_contaminate_each_other_alpha(isolate_audit_history_dir):
    """First of paired isolation tests writes a marker file in its own tmp history dir."""
    marker = isolate_audit_history_dir / "custom_pair_alpha"
    marker.mkdir()
    (marker / "session.json").write_text('{"id": "custom_pair_alpha"}', encoding="utf-8")
    assert marker.exists()


def test_tests_do_not_contaminate_each_other_beta(isolate_audit_history_dir):
    """Second of paired isolation tests receives a clean, separate tmp history dir."""
    assert not (isolate_audit_history_dir / "custom_pair_alpha").exists()
    assert list(isolate_audit_history_dir.iterdir()) == []


def test_default_history_dir_outside_pytest_env():
    """Fresh Python process without AVISHKAR_HISTORY_DIR uses data/history."""
    env = os.environ.copy()
    env.pop("AVISHKAR_HISTORY_DIR", None)
    src_dir = str(services.BASE_DIR / "src")
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir
    code = (
        "from authenticity_gap.web import services; "
        "assert services.get_history_dir() == services.DATA_DIR / 'history', "
        "f'Unexpected: {services.get_history_dir()}'; "
        "print('OK:', services.get_history_dir())"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Subprocess failed: stdout={proc.stdout!r} stderr={proc.stderr!r}"
    assert "OK:" in proc.stdout


def test_requirements_declares_requests():
    """Direct runtime dependency requests must be explicitly declared in requirements.txt."""
    req_path = services.BASE_DIR / "requirements.txt"
    lines = [
        line.strip().lower()
        for line in req_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(line == "requests" or line.startswith(("requests>=", "requests==", "requests~=", "requests<")) for line in lines)

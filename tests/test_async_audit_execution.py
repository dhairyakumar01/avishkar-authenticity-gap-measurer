"""Focused regression tests for lightweight async audit execution and M4 failure isolation."""
from __future__ import annotations

import io
import threading
import time

import numpy as np
import pandas as pd

from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


def _csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def _make_pair(n: int = 120):
    rng = np.random.default_rng(7)
    real = pd.DataFrame({
        "age": rng.integers(18, 65, size=n),
        "group": rng.choice(["A", "B", "C"], size=n),
        "score": rng.normal(50, 10, size=n),
        "target": rng.choice(["no", "yes"], size=n),
    })
    synth = real.sample(n=n, replace=True, random_state=1).reset_index(drop=True)
    return real, synth


def test_async_audit_returns_202_and_polls_to_completed(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df, synth_df = _make_pair(120)
    up = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_csv_bytes(real_df)), "r.csv"),
            "synth_file": (io.BytesIO(_csv_bytes(synth_df)), "s.csv"),
        },
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    sid = up.get_json()["session_id"]

    t0 = time.monotonic()
    run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "async_mode": True})
    assert run.status_code == 202
    rj = run.get_json()
    assert rj["async"] is True
    assert rj["lifecycle_state"] == "RUNNING"
    # Verify non-blocking return
    assert (time.monotonic() - t0) < 5.0

    final = None
    deadline = time.monotonic() + 60.0
    while time.monotonic() < deadline:
        st = cl.get(f"/api/audit/status?session_id={sid}")
        assert st.status_code == 200
        sj = st.get_json()
        if sj["lifecycle_state"] in ("COMPLETED", "FAILED"):
            final = sj
            break
        time.sleep(0.1)

    assert final is not None, "Async audit did not finish before deadline"
    assert final["lifecycle_state"] == "COMPLETED", final
    assert "kpis" in final
    mods = final["progress"]["modules"]
    assert mods["statistical_similarity"] == "completed"
    assert mods["missing_patterns"] == "completed"
    assert mods["authenticity_gaps"] == "completed"
    assert mods["predictive_performance"] == "skipped"
    assert services._ACTIVE_ASYNC_AUDIT_SESSION is None

    # All module endpoints return 200 on the completed async session
    assert cl.get(f"/api/global-fidelity/summary?session_id={sid}").status_code == 200
    assert cl.get(f"/api/local-reality-coverage/summary?session_id={sid}").status_code == 200
    assert cl.get(f"/api/authenticity-gap/summary?session_id={sid}").status_code == 200
    assert cl.get(f"/api/reports/pdf?session_id={sid}").status_code == 200


def test_async_audit_enforces_single_worker_409_and_idempotent_202(tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df, synth_df = _make_pair(60)
    sid1 = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_csv_bytes(real_df)), "r1.csv"),
            "synth_file": (io.BytesIO(_csv_bytes(synth_df)), "s1.csv"),
        },
        content_type="multipart/form-data",
    ).get_json()["session_id"]
    sid2 = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_csv_bytes(real_df)), "r2.csv"),
            "synth_file": (io.BytesIO(_csv_bytes(synth_df)), "s2.csv"),
        },
        content_type="multipart/form-data",
    ).get_json()["session_id"]

    started = threading.Event()
    release = threading.Event()

    def slow_exec(**kwargs):
        started.set()
        release.wait(timeout=10.0)
        s = services._AUDIT_SESSIONS[kwargs["session_id"]]
        s["lifecycle_state"] = "COMPLETED"
        s["status"] = "completed"
        return {"status": "completed"}

    monkeypatch.setattr(services, "execute_audit_analysis", slow_exec)
    r1 = cl.post("/api/audit/run", json={"session_id": sid1, "async_mode": True})
    assert r1.status_code == 202
    assert started.wait(timeout=5.0)

    # Same session is idempotent 202
    r1_dup = cl.post("/api/audit/run", json={"session_id": sid1, "async_mode": True})
    assert r1_dup.status_code == 202

    # Different session is rejected with 409 Conflict
    r2 = cl.post("/api/audit/run", json={"session_id": sid2, "async_mode": True})
    assert r2.status_code == 409

    release.set()
    deadline = time.monotonic() + 5.0
    while services._ACTIVE_ASYNC_AUDIT_SESSION is not None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert services._ACTIVE_ASYNC_AUDIT_SESSION is None


def test_async_audit_failure_releases_lock_and_records_error(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df = pd.DataFrame({"x": np.arange(60), "outcome": ["a", "b"] * 30})
    synth_df = pd.DataFrame({"x": np.arange(60), "outcome": ["c", "d"] * 30})
    sid = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_csv_bytes(real_df)), "r.csv"),
            "synth_file": (io.BytesIO(_csv_bytes(synth_df)), "s.csv"),
        },
        content_type="multipart/form-data",
    ).get_json()["session_id"]

    r = cl.post("/api/audit/run", json={"session_id": sid, "target_column": "outcome", "async_mode": True})
    assert r.status_code == 202

    final = None
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        sj = cl.get(f"/api/audit/status?session_id={sid}").get_json()
        if sj["lifecycle_state"] in ("COMPLETED", "FAILED"):
            final = sj
            break
        time.sleep(0.05)

    assert final is not None and final["lifecycle_state"] == "FAILED"
    assert "hard blocker" in (final.get("error_message") or "").lower()
    assert services._ACTIVE_ASYNC_AUDIT_SESSION is None


def test_m4_failure_does_not_abort_m1_m2_m3(tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df, synth_df = _make_pair(120)
    sid = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_csv_bytes(real_df)), "r.csv"),
            "synth_file": (io.BytesIO(_csv_bytes(synth_df)), "s.csv"),
        },
        content_type="multipart/form-data",
    ).get_json()["session_id"]

    def boom(*args, **kwargs):
        raise RuntimeError("simulated M4 crash")

    monkeypatch.setattr(services, "_run_utility_evaluation", boom)
    run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "target_column": "target"})
    assert run.status_code == 200
    assert run.get_json()["lifecycle_state"] == "COMPLETED"
    mods = run.get_json()["progress"]["modules"]
    assert mods["statistical_similarity"] == "completed"
    assert mods["missing_patterns"] == "completed"
    assert mods["authenticity_gaps"] == "completed"
    assert mods["predictive_performance"] == "failed"

    u = cl.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert u["status"] == "failed"
    assert "simulated M4 crash" in u["reason"]
    assert cl.get(f"/api/global-fidelity/summary?session_id={sid}").status_code == 200
    assert cl.get(f"/api/local-reality-coverage/summary?session_id={sid}").status_code == 200
    assert cl.get(f"/api/authenticity-gap/summary?session_id={sid}").status_code == 200

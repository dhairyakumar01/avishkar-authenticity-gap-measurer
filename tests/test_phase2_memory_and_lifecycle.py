"""Phase 2 Wave 1 & Wave 3 regression tests:
- LRU DataFrame eviction bounds RAM without deleting persisted files or evicting active/RUNNING/benchmark
- Lazy reload transparently restores evicted DataFrames
- Persisted row counts keep Audit History accurate even when DataFrames are evicted
- Upload caps (15 MB per file default, total payload cap, estimated RAM admission guard)
- Server-side hard-blocker enforcement in execute_audit_analysis (LIVE-D05 / WF-D07)
"""
from __future__ import annotations

import io
import pandas as pd
import pytest

from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


def _make_df(n: int = 40, seed: int = 0) -> pd.DataFrame:
    return pd.DataFrame({
        "age": [(20 + (i + seed) % 45) for i in range(n)],
        "group": ["A" if (i + seed) % 2 == 0 else "B" for i in range(n)],
        "y": [1 if (i + seed) % 3 == 0 else 0 for i in range(n)],
    })


def _upload(client, real_df: pd.DataFrame, synth_df: pd.DataFrame, name: str):
    return client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_df.to_csv(index=False).encode("utf-8")), f"{name}_r.csv"),
            "synth_file": (io.BytesIO(synth_df.to_csv(index=False).encode("utf-8")), f"{name}_s.csv"),
            "audit_name": name,
        },
        content_type="multipart/form-data",
    )


def test_default_limits_and_health_endpoint(tmp_path, monkeypatch):
    monkeypatch.delenv("AVISHKAR_MAX_UPLOAD_MB", raising=False)
    monkeypatch.delenv("AVISHKAR_MAX_TOTAL_UPLOAD_MB", raising=False)
    monkeypatch.delenv("AVISHKAR_MAX_ESTIMATED_RAM_MB", raising=False)
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r = cl.get("/api/health")
    assert r.status_code == 200
    d = r.get_json()
    assert d["max_upload_mb"] == 15
    assert d["max_total_upload_mb"] == 24
    assert d["max_estimated_ram_mb"] == 180
    assert services.get_max_upload_bytes() == 15 * 1024 * 1024


def test_total_payload_and_estimated_ram_guards(tmp_path, monkeypatch):
    monkeypatch.setenv("AVISHKAR_MAX_UPLOAD_MB", "10")
    monkeypatch.setenv("AVISHKAR_MAX_TOTAL_UPLOAD_MB", "10")
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    # 6 MB + 6 MB = 12 MB > 10 MB total limit (each file individually < 10 MB)
    pad = b"a,b\n" + (b"1,2\n" * (1_500_000))  # ~6 MB
    r = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(pad), "r.csv"),
            "synth_file": (io.BytesIO(pad), "s.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r.status_code == 413
    assert r.get_json()["error"] is True

    # Estimated RAM admission guard (tiny CSV bytes, low AVISHKAR_MAX_ESTIMATED_RAM_MB won't apply to 32 MB min; patch helper)
    monkeypatch.setattr(services, "get_max_estimated_ram_bytes", lambda: 100)
    r2 = _upload(cl, _make_df(40), _make_df(40, 1), "ram_guard")
    assert r2.status_code == 400
    assert "Estimated dataset memory" in r2.get_json()["message"]


def test_lru_eviction_protects_active_running_benchmark_and_reloads(tmp_path, monkeypatch):
    monkeypatch.setenv("AVISHKAR_MAX_LOADED_SESSIONS", "1")
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    sids = []
    for i in range(3):
        resp = _upload(cl, _make_df(40, i), _make_df(40, i + 10), f"lru_{i}")
        assert resp.status_code == 201
        sids.append(resp.get_json()["session_id"])

    # Only latest custom session should keep DataFrames in RAM; benchmark must remain intact
    assert services._AUDIT_SESSIONS["benchmark"]["real_df"] is not None
    assert services._AUDIT_SESSIONS[sids[0]]["real_df"] is None
    assert services._AUDIT_SESSIONS[sids[1]]["real_df"] is None
    assert services._AUDIT_SESSIONS[sids[2]]["real_df"] is not None

    # Persisted disk files and row counts remain intact even when evicted
    assert (tmp_path / sids[0] / "session.json").exists()
    assert (tmp_path / sids[0] / "real.csv").exists()
    catalog = {x["id"]: x for x in services.get_audit_sessions_list()}
    assert catalog[sids[0]]["real_rows"] == 40
    assert catalog[sids[0]]["synth_rows"] == 40

    # Active session protection: pin sids[0] as active while loading sids[2]
    reloaded = services.get_session(sids[0])
    assert reloaded is not None and reloaded["real_df"] is not None
    services.set_active_session_id(sids[0])
    services.get_session(sids[2])  # triggers eviction check
    assert services._AUDIT_SESSIONS[sids[0]]["real_df"] is not None

    # RUNNING session protection
    services.set_active_session_id(None)
    services._AUDIT_SESSIONS[sids[0]]["lifecycle_state"] = "RUNNING"
    services.get_session(sids[1])
    assert services._AUDIT_SESSIONS[sids[0]]["real_df"] is not None
    services._AUDIT_SESSIONS[sids[0]]["lifecycle_state"] = "VALIDATED"


def test_hard_blocker_n15_cannot_bypass_via_api(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_up = _upload(cl, _make_df(15, 0), _make_df(15, 1), "tiny_n15")
    assert r_up.status_code == 201
    up = r_up.get_json()
    assert up["validation_report"]["validation_status"] == "blocked"
    sid = up["session_id"]

    r_run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "min_support": 5})
    assert r_run.status_code == 400
    assert "hard blocker" in r_run.get_json()["message"].lower()

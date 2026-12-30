"""Regression tests for production history restoration, lazy reload beyond max_recent,
PostgreSQL durability backend (gzip round-trip), and stale localStorage cleanup.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest

from authenticity_gap.web import persistence, services
from authenticity_gap.web.app import create_app


def _make_session_payload(sid: str, name: str, gfi_score: float, m4_status: str = "completed") -> Dict[str, Any]:
    mods = {
        "statistical_similarity": "completed",
        "missing_patterns": "completed",
        "authenticity_gaps": "completed",
        "predictive_performance": m4_status,
    }
    return {
        "id": sid,
        "name": name,
        "domain": "General",
        "type": "custom",
        "status": "completed",
        "lifecycle_state": "COMPLETED",
        "overall_status": "COMPLETED",
        "created_at": "2026-12-30T08:00:00",
        "real_filename": f"{sid}_real.csv",
        "synth_filename": f"{sid}_synth.csv",
        "real_row_count": 200,
        "synth_row_count": 200,
        "primary_report": {
            "summary_table": {
                "total_candidates": 50,
                "statistically_supported_missing": 1,
                "statistically_supported_underrepresented": 2,
                "statistically_supported_overrepresented": 0,
                "statistically_supported_novel": 0,
                "statistically_supported_divergence": 3,
                "statistically_supported_equivalence": 10,
            },
            "subgroup_results": [],
        },
        "global_fidelity_cache": {
            "global_fidelity_index": {"score": gfi_score, "status": "computed", "critical_defects": {"has_critical_defects": False}},
            "numerical_metrics": [],
            "categorical_metrics": [],
            "association_metrics": [],
        },
        "utility_results": {
            "status": m4_status,
            "reason": "Target must have exactly 2 distinct non-null classes (found 4)." if m4_status == "ineligible" else None,
        },
        "progress": {"modules": mods, "overall_status": "COMPLETED", "pct": 100},
    }


def _save_mock_session_dir(base_dir: Path, payload: Dict[str, Any], mtime_offset: float) -> Path:
    sdir = base_dir / payload["id"]
    sdir.mkdir(parents=True, exist_ok=True)
    sf = sdir / "session.json"
    sf.write_text(json.dumps(payload), encoding="utf-8")
    ts = time.time() - mtime_offset
    os.utime(sf, (ts, ts))
    return sdir


def test_five_sessions_survive_restart_and_oldest_lazily_restores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(services, "_AUDIT_SESSIONS", {})
    monkeypatch.setattr(services, "_SESSION_INDEX", {})
    monkeypatch.setattr(services, "_ACTIVE_SESSION_ID", None)
    orig_dir = services.get_history_dir()
    try:
        services.configure_history_dir(tmp_path)
        services.init_benchmark_session()

        # Persist 5 sessions on disk (oldest is #1, newest is #5)
        expected = [
            ("custom_old0000001", "Audit: bike_old", 95.5, "ineligible", 500),
            ("custom_old0000002", "Audit: cervical_old", 90.5, "completed", 400),
            ("custom_mid0000003", "Audit: occupancy_mid", 86.6, "completed", 300),
            ("custom_new0000004", "Audit: car_new", 96.5, "ineligible", 200),
            ("custom_new0000005", "Audit: iono_new", 89.1, "completed", 100),
        ]
        for sid, name, gfi, m4, offset in expected:
            _save_mock_session_dir(tmp_path, _make_session_payload(sid, name, gfi, m4), offset)

        # Simulate server restart with default max_recent=3
        services.load_persisted_audit_sessions(max_recent=3)

        # Only 3 newest custom sessions are heavy-loaded in _AUDIT_SESSIONS (+ benchmark)
        assert "custom_old0000001" not in services._AUDIT_SESSIONS
        assert "custom_old0000002" not in services._AUDIT_SESSIONS
        assert "custom_new0000005" in services._AUDIT_SESSIONS

        # ALL 5 MUST appear in Profile History API without duplicates!
        listed = services.get_audit_sessions_list()
        ids = [s["id"] for s in listed]
        assert len(ids) == len(set(ids))
        for sid, _, _, _, _ in expected:
            assert sid in ids, f"Missing persisted session {sid} in Profile History catalog!"

        # Switching to the OLDEST session (#1, NOT preloaded!) MUST succeed & return its exact data!
        app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
        client = app.test_client()

        sw = client.post("/api/audit/switch/custom_old0000001")
        assert sw.status_code == 200
        assert sw.get_json()["active_session_id"] == "custom_old0000001"

        gfi_resp = client.get("/api/global-fidelity/summary?session_id=custom_old0000001")
        assert gfi_resp.status_code == 200
        assert gfi_resp.get_json()["global_fidelity_index"]["score"] == 95.5

        util_resp = client.get("/api/controlled-experiments/utility?session_id=custom_old0000001")
        assert util_resp.status_code == 200
        assert util_resp.get_json()["status"] == "ineligible"

        pdf_resp = client.get("/api/reports/pdf?session_id=custom_old0000001")
        assert pdf_resp.status_code == 200
        assert pdf_resp.data[:4] == b"%PDF"
        assert len(pdf_resp.data) > 5000

        # Switching to #2 (also unloaded originally) returns #2's GFI (no cross-audit leak)
        sw2 = client.post("/api/audit/switch/custom_old0000002")
        assert sw2.status_code == 200
        gfi2 = client.get("/api/global-fidelity/summary?session_id=custom_old0000002").get_json()
        assert gfi2["global_fidelity_index"]["score"] == 90.5

        # Truly nonexistent session still returns honest 404
        sw_missing = client.post("/api/audit/switch/custom_doesnotexist")
        assert sw_missing.status_code == 404
    finally:
        services.configure_history_dir(orig_dir)


def test_postgres_persistence_restores_after_ephemeral_disk_wipe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify full save -> ephemeral disk wipe -> restart -> restore round-trip via Postgres backend."""
    fake_db: Dict[str, Dict[str, Any]] = {}

    class _FakeCursor:
        def __init__(self) -> None:
            self._rows: List[Any] = []

        def execute(self, sql: str, params: Any = None) -> None:
            s = " ".join(sql.split()).upper()
            if s.startswith("CREATE TABLE") or s.startswith("CREATE INDEX"):
                self._rows = []
            elif s.startswith("INSERT INTO AVISHKAR_AUDIT_SESSIONS"):
                sid, name, dom, st, lc, ov, ca, meta_json, comp = params
                fake_db[sid] = {
                    "metadata_json": json.loads(meta_json),
                    "payload_gzip": comp,
                    "updated_at": time.time(),
                }
            elif "SELECT METADATA_JSON FROM AVISHKAR_AUDIT_SESSIONS" in s:
                ordered = sorted(fake_db.values(), key=lambda r: r["updated_at"], reverse=True)
                self._rows = [(r["metadata_json"],) for r in ordered]
            elif "SELECT PAYLOAD_GZIP FROM AVISHKAR_AUDIT_SESSIONS" in s:
                sid = params[0]
                rec = fake_db.get(sid)
                self._rows = [(rec["payload_gzip"],)] if rec else []

        def fetchall(self) -> List[Any]:
            return self._rows

        def fetchone(self) -> Any:
            return self._rows[0] if self._rows else None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeConn:
        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

        def commit(self) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setenv("DATABASE_URL", "postgresql://fake:fake@localhost:5432/avishkar")
    monkeypatch.setattr(persistence, "is_postgres_enabled", lambda: True)
    monkeypatch.setattr(persistence, "_connect", lambda: _FakeConn())
    persistence.reset_schema_flag_for_tests()

    monkeypatch.setattr(services, "_AUDIT_SESSIONS", {})
    monkeypatch.setattr(services, "_SESSION_INDEX", {})
    monkeypatch.setattr(services, "_ACTIVE_SESSION_ID", None)
    orig_dir = services.get_history_dir()
    try:
        services.configure_history_dir(tmp_path)
        services.init_benchmark_session()

        payload = _make_session_payload("custom_pg00000001", "Audit: occupancy_pg", 86.6, "completed")
        sdir = tmp_path / "custom_pg00000001"
        sdir.mkdir(parents=True, exist_ok=True)
        services._AUDIT_SESSIONS["custom_pg00000001"] = {
            **payload,
            "real_df": None,
            "synth_df": None,
            "real_csv_path": None,
            "synth_csv_path": None,
        }
        assert services._write_session_json("custom_pg00000001", sdir, services._AUDIT_SESSIONS["custom_pg00000001"])
        assert "custom_pg00000001" in fake_db

        # Simulate COMPLETE Render Free Tier container wipe + restart!
        shutil.rmtree(sdir)
        services._AUDIT_SESSIONS.clear()
        services._SESSION_INDEX.clear()
        services.init_benchmark_session()
        services.load_persisted_audit_sessions(max_recent=3)

        # Session MUST appear in Profile History from Postgres metadata index!
        listed_ids = [s["id"] for s in services.get_audit_sessions_list()]
        assert "custom_pg00000001" in listed_ids

        # Switching restores full payload from gzipped Postgres blob AND regenerates valid PDF!
        assert services.set_active_session_id("custom_pg00000001") is True
        restored = services.get_session("custom_pg00000001")
        assert restored is not None
        assert restored["global_fidelity_cache"]["global_fidelity_index"]["score"] == 86.6

        app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
        client = app.test_client()
        sess_resp = client.get("/api/audit/sessions").get_json()
        assert sess_resp["persistence_backend"] == "postgres"
        assert sess_resp["durable_persistence"] is True
        pdf_resp = client.get("/api/reports/pdf?session_id=custom_pg00000001")
        assert pdf_resp.status_code == 200
        assert pdf_resp.data[:4] == b"%PDF"
    finally:
        services.configure_history_dir(orig_dir)
        persistence.reset_schema_flag_for_tests()


def test_frontend_clears_stale_local_storage_on_missing_session() -> None:
    app_js = Path("static/js/app.js").read_text(encoding="utf-8")
    fn = app_js[app_js.index("function _showSessionUnavailableOnProfile("):app_js.index("function _applyPanelState(")]
    assert 'localStorage.removeItem("activeSessionId")' in fn
    assert '_setAppUrl("/profile", false);' in fn

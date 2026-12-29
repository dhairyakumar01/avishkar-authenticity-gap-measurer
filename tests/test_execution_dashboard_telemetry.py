"""Regression tests for real execution-dashboard telemetry, event feed persistence,
partial-completion status accuracy, Student Performance binary targets, and session isolation.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


def _csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def _make_pair(n: int = 160, seed: int = 42):
    rng = np.random.default_rng(seed)
    real = pd.DataFrame({
        "age": rng.integers(18, 70, size=n),
        "income_num": np.round(rng.normal(50000, 12000, size=n), 2),
        "group": rng.choice(["A", "B", "C"], size=n),
        "flag": rng.choice(["no", "yes"], size=n),
    })
    synth = real.sample(n=n, replace=True, random_state=seed + 1).reset_index(drop=True)
    synth["income_num"] = np.round(synth["income_num"] + rng.normal(0, 250, size=n), 2)
    return real, synth


def _upload_pair(cl, real_df: pd.DataFrame, synth_df: pd.DataFrame, name: str):
    resp = cl.post(
        "/api/audit/upload",
        data={
            "name": name,
            "real_file": (io.BytesIO(_csv_bytes(real_df)), f"{name}_real.csv"),
            "synth_file": (io.BytesIO(_csv_bytes(synth_df)), f"{name}_synth.csv"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def test_completed_audit_populates_real_metrics_events_and_survives_reload(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df, synth_df = _make_pair(160)
    up = _upload_pair(cl, real_df, synth_df, "telemetry_check")
    sid = up["session_id"]
    assert "flag" in up.get("binary_target_candidates", [])

    run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "min_support": 10})
    assert run.status_code == 200, run.get_json()
    rj = run.get_json()
    assert rj["lifecycle_state"] == "COMPLETED"
    assert rj["overall_status"] == "COMPLETED"

    prog = rj["progress"]
    metrics = prog["metrics"]
    assert metrics["real_rows"] == 160
    assert metrics["synth_rows"] == 160
    assert metrics["aligned_columns"] == 4
    assert metrics["numerical_columns"] == 2
    assert metrics["candidates_mined"] == rj["evaluated_subgroups"]
    assert metrics["candidates_mined"] > 0
    assert metrics["evaluation_mode"] == "split_discovery_confirmation"
    assert metrics["discovery_rows"] == 80
    assert metrics["confirmation_rows"] == 80

    events = prog["events"]
    assert len(events) >= 10
    stages = [e["stage"] for e in events]
    for expected in (
        "audit_start",
        "validation",
        "harmonization",
        "module1_start",
        "module1_done",
        "split",
        "module2_start",
        "schema_fit",
        "mining_done",
        "module2_done",
        "module4_skipped",
        "module3_start",
        "module3_done",
        "report_ready",
        "persisted",
    ):
        assert expected in stages, f"Missing event stage '{expected}' in {stages}"
    for ev in events:
        assert isinstance(ev["t"], (int, float))
        assert ev.get("timestamp")
        assert ev.get("label")

    # Verify session.json on disk contains progress + overall_status + persisted event
    session_json_path = Path(tmp_path) / sid / "session.json"
    assert session_json_path.exists()
    raw = json.loads(session_json_path.read_text(encoding="utf-8"))
    assert raw["overall_status"] == "COMPLETED"
    assert raw["progress"]["metrics"] == metrics
    assert len(raw["progress"]["events"]) == len(events)
    assert raw["progress"]["events"][-1]["stage"] == "persisted"

    # Simulate server restart / reload from disk
    with services._SESSION_LOCK:
        services._AUDIT_SESSIONS.pop(sid, None)
    loaded = services._load_single_session_from_disk(Path(tmp_path) / sid)
    assert loaded == sid

    st = cl.get(f"/api/audit/status?session_id={sid}")
    assert st.status_code == 200
    sj = st.get_json()
    assert sj["overall_status"] == "COMPLETED"
    assert sj["progress"]["metrics"] == metrics
    assert len(sj["progress"]["events"]) == len(events)
    assert sj["progress"]["modules"]["predictive_performance"] == "skipped"


def test_partial_module_failure_reports_partially_completed_honestly(tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df, synth_df = _make_pair(160)
    sid = _upload_pair(cl, real_df, synth_df, "partial_fail")["session_id"]

    def boom(*args, **kwargs):
        raise RuntimeError("injected M4 failure")

    monkeypatch.setattr(services, "_run_utility_evaluation", boom)
    run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "target_column": "flag"})
    assert run.status_code == 200
    rj = run.get_json()
    # Backward API contract preserves lifecycle_state=COMPLETED while overall_status is honest
    assert rj["lifecycle_state"] == "COMPLETED"
    assert rj["overall_status"] == "PARTIALLY COMPLETED"
    assert rj["progress"]["overall_status"] == "PARTIALLY COMPLETED"
    assert rj["progress"]["modules"]["statistical_similarity"] == "completed"
    assert rj["progress"]["modules"]["missing_patterns"] == "completed"
    assert rj["progress"]["modules"]["authenticity_gaps"] == "completed"
    assert rj["progress"]["modules"]["predictive_performance"] == "failed"
    assert any(e["stage"] == "module4_failed" and "injected M4 failure" in e["label"] for e in rj["progress"]["events"])

    # Sessions list surfaces PARTIALLY COMPLETED too
    sessions = cl.get("/api/audit/sessions").get_json()["sessions"]
    rec = next(s for s in sessions if s["id"] == sid)
    assert rec["overall_status"] == "PARTIALLY COMPLETED"
    assert rec["module_statuses"]["predictive_performance"] == "failed"

    # Persists across reload
    with services._SESSION_LOCK:
        services._AUDIT_SESSIONS.pop(sid, None)
    services._load_single_session_from_disk(Path(tmp_path) / sid)
    sj = cl.get(f"/api/audit/status?session_id={sid}").get_json()
    assert sj["overall_status"] == "PARTIALLY COMPLETED"
    assert sj["progress"]["modules"]["predictive_performance"] == "failed"


def test_legacy_persisted_session_reconstructs_metrics_without_fabricating_events(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df, synth_df = _make_pair(140)
    sid = _upload_pair(cl, real_df, synth_df, "legacy_session")["session_id"]
    run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1})
    assert run.status_code == 200

    # Strip progress from session.json to simulate pre-fix legacy session
    p = Path(tmp_path) / sid / "session.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    raw.pop("progress", None)
    raw.pop("overall_status", None)
    p.write_text(json.dumps(raw), encoding="utf-8")

    with services._SESSION_LOCK:
        services._AUDIT_SESSIONS.pop(sid, None)
    services._load_single_session_from_disk(Path(tmp_path) / sid)

    sj = cl.get(f"/api/audit/status?session_id={sid}").get_json()
    assert sj["overall_status"] == "COMPLETED"
    prog = sj["progress"]
    assert prog["telemetry_source"] == "reconstructed_summary"
    assert prog["events"] == []  # Never fabricates events
    assert prog["metrics"]["real_rows"] == 140
    assert prog["metrics"]["aligned_columns"] == 4
    assert prog["metrics"]["candidates_mined"] > 0


def test_student_performance_binary_targets_and_m4_rerun_preserves_telemetry(tmp_path):
    sp_real_path = Path(r"C:\Users\DHAIRYA\Downloads\AVISHKAR_DATASETS_FINAL\AVISHKAR_DATASETS_FINAL\Education\real\student-por.csv")
    sp_synth_path = Path(r"C:\Users\DHAIRYA\Downloads\AVISHKAR_DATASETS_FINAL\AVISHKAR_DATASETS_FINAL\Education\real\synthetic_generated\student-por-synthetic.csv")
    if not sp_real_path.exists() or not sp_synth_path.exists():
        pytest.skip("Student Performance real/synthetic pair not present on disk")

    real_sp = pd.read_csv(sp_real_path, sep=";")
    synth_sp = pd.read_csv(sp_synth_path)

    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    up = _upload_pair(cl, real_sp, synth_sp, "Student Performance")
    sid = up["session_id"]

    expected_bins = {
        "school", "sex", "address", "famsize", "Pstatus", "schoolsup", "famsup",
        "paid", "activities", "nursery", "higher", "internet", "romantic",
    }
    assert expected_bins.issubset(set(up["binary_target_candidates"]))
    assert "G3" not in up["binary_target_candidates"]

    # First run without target: skipped M4, real metrics & events
    run1 = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1}).get_json()
    assert run1["overall_status"] == "COMPLETED"
    assert run1["progress"]["metrics"]["real_rows"] == 649
    assert run1["progress"]["metrics"]["aligned_columns"] == 33
    assert run1["progress"]["metrics"]["candidates_mined"] > 0
    assert run1["progress"]["modules"]["predictive_performance"] == "skipped"
    prev_event_count = len(run1["progress"]["events"])
    assert prev_event_count >= 10

    # Now run M4 async with eligible binary target 'internet' ('yes'/'no')
    m4_start = cl.post(
        "/api/downstream-utility/evaluate",
        json={"session_id": sid, "target_column": "internet", "positive_label": "yes", "async_mode": True},
    )
    assert m4_start.status_code == 202

    import time
    deadline = time.monotonic() + 60.0
    final_st = None
    while time.monotonic() < deadline:
        sj = cl.get(f"/api/audit/status?session_id={sid}").get_json()
        if sj["lifecycle_state"] in ("COMPLETED", "FAILED"):
            final_st = sj
            break
        time.sleep(0.1)

    assert final_st is not None and final_st["overall_status"] == "COMPLETED", final_st
    assert final_st["progress"]["modules"]["predictive_performance"] == "completed"
    # Earlier metrics and events MUST be preserved across M4 rerun
    assert final_st["progress"]["metrics"]["aligned_columns"] == 33
    assert final_st["progress"]["metrics"]["candidates_mined"] == run1["progress"]["metrics"]["candidates_mined"]
    assert len(final_st["progress"]["events"]) > prev_event_count
    assert any(e["stage"] == "module4_done" for e in final_st["progress"]["events"])

    util = cl.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert util["status"] == "completed"
    assert util["trtr_baseline"]["roc_auc"] is not None
    assert util["tstr_synthetic"]["roc_auc"] is not None


def test_multi_dataset_switching_isolation(tmp_path):
    """Adult Census -> Student Performance -> Credit Default -> Chicago 311 -> Adult Census."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    specs = [
        ("adult", 180, 3, "cat_a", "bin_y", 101),
        ("student", 160, 2, "cat_b", "internet", 202),
        ("credit", 200, 4, "cat_c", "default_flag", 303),
        ("chicago", 150, 1, "cat_d", None, 404),
    ]
    created = {}
    for name, n, n_num, cat_col, bin_col, seed in specs:
        rng = np.random.default_rng(seed)
        data = {f"num_{i}": np.round(rng.normal(0, 1, size=n), 3) for i in range(n_num)}
        data[cat_col] = rng.choice(["x", "y", "z"], size=n)
        if bin_col:
            data[bin_col] = rng.choice(["no", "yes"], size=n)
        real_df = pd.DataFrame(data)
        synth_df = real_df.sample(n=n, replace=True, random_state=9).reset_index(drop=True)
        synth_df["num_0"] = np.round(synth_df["num_0"] + rng.normal(0, 0.05, size=n) + 0.0017, 4)
        sid = _upload_pair(cl, real_df, synth_df, name)["session_id"]
        run = cl.post(
            "/api/audit/run",
            json={"session_id": sid, "max_dimension": 1, "target_column": bin_col},
        ).get_json()
        assert run["overall_status"] == "COMPLETED"
        created[name] = (sid, n, n_num, len(real_df.columns), bin_col)

    switch_order = ["adult", "student", "credit", "chicago", "adult"]
    for name in switch_order:
        sid, n, n_num, n_cols, bin_col = created[name]
        sw = cl.post(f"/api/audit/switch/{sid}")
        assert sw.status_code == 200
        st = cl.get("/api/audit/status").get_json()
        assert st["session_id"] == sid
        assert st["progress"]["metrics"]["real_rows"] == n
        assert st["progress"]["metrics"]["numerical_columns"] == n_num
        assert st["progress"]["metrics"]["aligned_columns"] == n_cols
        expected_m4 = "completed" if bin_col else "skipped"
        assert st["progress"]["modules"]["predictive_performance"] == expected_m4
        assert len(st["progress"]["events"]) >= 10


def test_schema_mapping_ui_treats_numeric_compatible_as_aligned():
    """Guard against regression where int64 vs float64 columns rendered as 'Missing' in Step 3 UI."""
    app_js = Path("static/js/app.js").read_text(encoding="utf-8")
    assert app_js.count("numeric_compatible") >= 4


def test_deep_qa_ui_and_error_message_regressions(tmp_path, monkeypatch):
    """Guards for bugs found during second-pass live Chromium QA (BUG-QA-01..06)."""
    html = Path("templates/index.html").read_text(encoding="utf-8")
    assert 'id="mod4DatasetSelect" onchange=' not in html
    assert 'id="mod5DatasetSelect" onchange=' not in html

    app_js = Path("static/js/app.js").read_text(encoding="utf-8")
    assert 'e.key === "Escape" && infoModal' in app_js
    assert 'State.activeTab === "new-audit" && screen5' in app_js
    assert "file.size >= 1024 ? `${(file.size / 1024).toFixed(1)} KB` : `${file.size} B`" in app_js
    assert "pointer-events:none" in app_js

    css = Path("static/css/workflow-steps.css").read_text(encoding="utf-8")
    assert ".lifecycle-step:not(.active) .l-step-label" in css

    # Verify M4 failure event preserves evaluator 'message' field (not generic 'Evaluation failed.')
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df, synth_df = _make_pair(120)
    sid = _upload_pair(cl, real_df, synth_df, "m4_msg_check")["session_id"]

    def fake_m4_fail(*args, **kwargs):
        return {"status": "failed", "message": "Exact record overlap exceeded threshold (42.5%)."}

    monkeypatch.setattr(services, "_run_utility_evaluation", fake_m4_fail)
    rj = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "target_column": "flag"}).get_json()
    assert rj["overall_status"] == "PARTIALLY COMPLETED"
    m4_evs = [e for e in rj["progress"]["events"] if e["stage"] == "module4_failed"]
    assert len(m4_evs) == 1
    assert "Exact record overlap exceeded threshold (42.5%)." in m4_evs[0]["label"]


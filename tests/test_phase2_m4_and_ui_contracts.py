"""Phase 2 Wave 1 & Wave 4 regression tests:
- LIVE-D03: Audit History KPI schema matches get_overview_kpis (no 4/89 drift); VALIDATED has kpis=None
- LIVE-D08: Module 3 findings emit metric-specific real_label/synth_label (not generic 'Real mean')
- LIVE-D12: Real duration_seconds measured & persisted (no hardcoded '14 sec' or '18 min 24 sec')
- LIVE-D14: Module4Evaluator receives session name as dataset_name, not target_column
"""
from __future__ import annotations

import io
import pandas as pd

from authenticity_gap.gap_quantification import quantify_authenticity_gaps
from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


def test_audit_history_kpis_match_overview_kpis_and_no_hardcoded_duration(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    r_sess = cl.get("/api/audit/sessions")
    assert r_sess.status_code == 200
    sessions = {s["id"]: s for s in r_sess.get_json()["sessions"]}
    bench = sessions["benchmark"]
    ov = services.get_overview_kpis("benchmark")
    assert bench["kpis"]["total_candidates"] == ov["total_candidates"]
    assert bench["kpis"]["missing_count"] == ov["missing_count"]
    assert bench["kpis"]["underrepresented_count"] == ov["underrepresented_count"]
    assert bench["kpis"]["equivalence_count"] == ov["equivalence_count"]
    assert bench["kpis"]["total"] == ov["total_candidates"]
    assert bench["kpis"]["equivalent"] == ov["equivalence_count"]

    # Benchmark GFI must not return fabricated "18 min 24 sec"
    r_gfi = cl.get("/api/global-fidelity/summary?session_id=benchmark")
    assert r_gfi.status_code == 200
    assert r_gfi.get_json()["audit_summary"]["duration"] != "18 min 24 sec"


def test_validated_session_kpis_none_and_m4_dataset_name_and_real_duration(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df = pd.DataFrame({
        "age": [22 + (i % 40) for i in range(60)],
        "seg": ["A" if i % 2 == 0 else "B" for i in range(60)],
        "target_bin": [1 if (i % 3 == 0) else 0 for i in range(60)],
    })
    synth_df = pd.DataFrame({
        "age": [23 + (i % 38) for i in range(60)],
        "seg": ["A" if i % 2 == 0 else "B" for i in range(60)],
        "target_bin": [1 if (i % 3 == 0) else 0 for i in range(60)],
    })
    r_up = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_df.to_csv(index=False).encode()), "r.csv"),
            "synth_file": (io.BytesIO(synth_df.to_csv(index=False).encode()), "s.csv"),
            "audit_name": "My Named Audit",
        },
        content_type="multipart/form-data",
    )
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]

    # Before audit runs: VALIDATED & kpis is None
    pre_map = {s["id"]: s for s in cl.get("/api/audit/sessions").get_json()["sessions"]}
    assert pre_map[sid]["lifecycle_state"] == "VALIDATED"
    assert pre_map[sid]["kpis"] is None

    # Run audit with binary target
    r_run = cl.post("/api/audit/run", json={"session_id": sid, "target_column": "target_bin", "max_dimension": 1, "min_support": 10})
    assert r_run.status_code == 200

    # Real duration recorded (not hardcoded "14 sec")
    sess = services.get_session(sid)
    assert isinstance(sess.get("duration_seconds"), (int, float))
    assert sess["duration_seconds"] >= 0
    gfi_dur = cl.get(f"/api/global-fidelity/summary?session_id={sid}").get_json()["audit_summary"]["duration"]
    assert gfi_dur != "Not recorded"

    # Module 4 dataset_name equals session name, not target column
    m4 = cl.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert m4["module4_result"]["dataset_name"] == "My Named Audit"


def test_m3_findings_emit_metric_specific_labels():
    real_df = pd.DataFrame({
        "a": ["x", "x", "y", "y"] * 25,
        "b": ["p", "p", "q", "q"] * 25,
    })
    synth_df = pd.DataFrame({
        "a": ["x", "y", "x", "y"] * 25,
        "b": ["p", "p", "q", "q"] * 25,
    })
    gf = {
        "association_metrics": [
            {
                "column1": "a",
                "column2": "b",
                "feature_pair": "a ↔ b",
                "metric_type": "cramers_v",
                "real_value": 1.0,
                "synthetic_value": 0.0,
                "absolute_difference": 1.0,
            }
        ],
        "integrity_rules": {"rules": []},
    }
    res = quantify_authenticity_gaps(real_df, synth_df, gf, {"flagged_cards": []}, domain="General", session_id="lbl_test")
    findings = res.get("findings") or []
    rel_f = [f for f in findings if f.get("gap_type") == "Changed relationships"]
    assert rel_f
    assert "Cramér's V" in rel_f[0]["real_label"]
    assert "Cramér's V" in rel_f[0]["synth_label"]

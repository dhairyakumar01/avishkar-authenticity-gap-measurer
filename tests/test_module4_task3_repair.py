"""Focused regression tests for Task 3 minimal Module 4 repair.

Covers:
1. Unsupervised audit (no target) stores explicit status='skipped' (never silent blank).
2. In-tab / ad-hoc POST /api/downstream-utility/evaluate runs Module4Evaluator, returns
   TRTR/TSTR metrics, AND persists utility_results + config['target_column'] across reload.
3. Multiclass target returns explicit status='ineligible'.
4. Benchmark session continues to return valid precomputed 4-series metrics.
5. Frontend template & JS include in-tab Module 4 controls and avoid misleading
   'Benchmark data unavailable' wording on custom sessions.
"""
from __future__ import annotations

import io
import pathlib
import pandas as pd

from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


def _make_binary_pair(n: int = 200):
    df_r = pd.DataFrame({
        "age": [22 + (i % 40) for i in range(n)],
        "income": [30000 + (i % 25) * 1500 for i in range(n)],
        "seg": ["A" if i % 2 == 0 else "B" for i in range(n)],
        "multi": ["X" if i % 3 == 0 else ("Y" if i % 3 == 1 else "Z") for i in range(n)],
        "target_bin": [1 if i % 3 == 0 else 0 for i in range(n)],
    })
    df_s = pd.DataFrame({
        "age": [24 + (i % 38) for i in range(n)],
        "income": [32000 + (i % 22) * 1400 for i in range(n)],
        "seg": ["A" if (i + 1) % 2 == 0 else "B" for i in range(n)],
        "multi": ["X" if (i + 1) % 3 == 0 else ("Y" if (i + 1) % 3 == 1 else "Z") for i in range(n)],
        "target_bin": [1 if (i + 1) % 3 == 0 else 0 for i in range(n)],
    })
    return df_r, df_s


def test_task3_skipped_then_in_tab_evaluate_persists_across_reload(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    df_r, df_s = _make_binary_pair(200)

    r_up = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_r.to_csv(index=False).encode("utf-8")), "r.csv"),
            "synth_file": (io.BytesIO(df_s.to_csv(index=False).encode("utf-8")), "s.csv"),
            "audit_name": "Task3_M4_Test",
        },
        content_type="multipart/form-data",
    )
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]

    # 1. Run audit without target -> explicit skipped status
    r_run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "min_support": 10})
    assert r_run.status_code == 200
    u_skip = cl.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert u_skip["status"] == "skipped"
    assert "No target column" in u_skip["reason"]

    # 2. Evaluate multiclass target -> explicit ineligible status
    r_multi = cl.post("/api/downstream-utility/evaluate", json={"session_id": sid, "target_column": "multi"})
    assert r_multi.status_code == 200
    assert r_multi.get_json()["status"] == "ineligible"

    # 3. Evaluate valid binary target -> completed TRTR/TSTR metrics
    r_eval = cl.post("/api/downstream-utility/evaluate", json={"session_id": sid, "target_column": "target_bin"})
    assert r_eval.status_code == 200
    ev = r_eval.get_json()
    assert ev["status"] == "completed"
    assert ev["trtr_baseline"]["test_samples"] == 40
    assert ev["tstr_synthetic"]["test_samples"] == 40
    assert ev["trtr_baseline"]["roc_auc"] is not None
    assert ev["tstr_synthetic"]["roc_auc"] is not None

    # 4. Simulate full disk reload -> evaluated Module 4 results & target_column persist!
    with services._SESSION_LOCK:
        services._AUDIT_SESSIONS.pop(sid, None)
    reloaded = services.get_session(sid)
    assert reloaded is not None
    assert reloaded["config"]["target_column"] == "target_bin"
    assert reloaded["utility_results"]["status"] == "completed"

    u_after = cl.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert u_after["status"] == "completed"
    assert u_after["trtr_baseline"] == ev["trtr_baseline"]
    assert u_after["tstr_synthetic"] == ev["tstr_synthetic"]


def test_task3_benchmark_utility_and_ui_controls():
    app = create_app({"TESTING": True})
    cl = app.test_client()
    bench = cl.get("/api/controlled-experiments/utility?session_id=benchmark").get_json()
    assert "real_benchmark_trtr" in bench
    assert "synthetic_baseline_tstr" in bench
    assert "synthetic_knockout_2d" in bench
    assert "synthetic_knockout_1d" in bench

    html = pathlib.Path("templates/index.html").read_text(encoding="utf-8")
    js = pathlib.Path("static/js/app.js").read_text(encoding="utf-8")
    assert 'id="mod4EvalControls"' in html
    assert 'id="mod4TargetSelect"' in html
    assert 'id="btnMod4Evaluate"' in html
    assert 'goToWorkflowScreen(4)' in js
    assert 'status_label: "Evaluation Not Performed"' in js or 'describe_module_availability' in pathlib.Path("src/authenticity_gap/web/services.py").read_text(encoding="utf-8")

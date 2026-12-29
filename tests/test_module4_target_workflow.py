"""Focused regression tests for Module 4 target detection, positive-label wiring, and session isolation."""
from __future__ import annotations

import io
import pathlib

import numpy as np
import pandas as pd

from authenticity_gap.web.app import create_app


def _csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def _upload(cl, real_df: pd.DataFrame, synth_df: pd.DataFrame, name: str) -> str:
    resp = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_csv_bytes(real_df)), f"{name}_r.csv"),
            "synth_file": (io.BytesIO(_csv_bytes(synth_df)), f"{name}_s.csv"),
            "audit_name": name,
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["session_id"]


def test_schema_detects_binary_candidates_without_hardcoding(tmp_path):
    rng = np.random.default_rng(11)
    n = 120
    real_df = pd.DataFrame({
        "age": rng.normal(40, 10, size=n),                      # continuous -> False
        "grade": rng.choice(["A", "B", "C", "D"], size=n),      # multiclass -> False
        "const_col": ["only"] * n,                              # single class -> False
        "flag_with_na": [np.nan if i < 5 else ("<=50K" if i % 2 == 0 else ">50K") for i in range(n)],  # binary w/ NaN -> True
        "approved": rng.choice([0, 1], size=n),                 # binary -> True
    })
    synth_df = real_df.sample(n=n, replace=True, random_state=2).reset_index(drop=True)
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    sid = _upload(cl, real_df, synth_df, "m4_detect")

    resp = cl.get(f"/api/data-preparation/schema?session_id={sid}")
    assert resp.status_code == 200
    rows = {r["column"]: r for r in resp.get_json()["schema"]}
    assert rows["flag_with_na"]["is_binary_candidate"] is True
    assert rows["approved"]["is_binary_candidate"] is True
    assert rows["age"]["is_binary_candidate"] is False
    assert rows["grade"]["is_binary_candidate"] is False
    assert rows["const_col"]["is_binary_candidate"] is False


def test_module4_ambiguous_binary_multiclass_continuous_and_isolation(tmp_path):
    rng = np.random.default_rng(21)
    n = 180
    x1 = rng.normal(size=n)
    x2 = rng.normal(size=n)
    income = np.where(x1 + 0.5 * x2 > 0, ">50K", "<=50K")
    real_a = pd.DataFrame({
        "x1": x1,
        "x2": x2,
        "grp": rng.choice(["North", "South"], size=n),
        "income": income,
        "multi": rng.choice(["L", "M", "H"], size=n),
        "cont": rng.normal(100, 15, size=n),
    })
    synth_a = real_a.sample(n=n, replace=True, random_state=3).reset_index(drop=True)
    synth_a["x1"] = synth_a["x1"] + rng.normal(0, 0.05, size=n)
    synth_a["x2"] = synth_a["x2"] + rng.normal(0, 0.05, size=n)
    synth_a["cont"] = synth_a["cont"] + rng.normal(0, 0.5, size=n)
    real_b = pd.DataFrame({
        "f1": rng.normal(size=n),
        "f2": rng.choice(["P", "Q"], size=n),
    })
    synth_b = real_b.sample(n=n, replace=True, random_state=4).reset_index(drop=True)
    synth_b["f1"] = synth_b["f1"] + rng.normal(0, 0.05, size=n)

    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    sid_a = _upload(cl, real_a, synth_a, "sess_a")
    sid_b = _upload(cl, real_b, synth_b, "sess_b")

    # 1. Ambiguous binary target without explicit positive_label reports ineligible clearly
    info_resp = cl.get(f"/api/downstream-utility/target-info?session_id={sid_a}&column=income")
    assert info_resp.status_code == 200
    info = info_resp.get_json()
    assert info["is_binary"] is True
    assert info["needs_explicit_positive_label"] is True

    # 2. Full audit with explicit positive_label completes M4 with genuine metrics
    run_a = cl.post(
        "/api/audit/run",
        json={"session_id": sid_a, "max_dimension": 1, "target_column": "income", "positive_label": ">50K"},
    )
    assert run_a.status_code == 200
    u_a = cl.get(f"/api/controlled-experiments/utility?session_id={sid_a}").get_json()
    assert u_a["status"] == "completed"
    assert u_a["target_column"] == "income"
    assert u_a["positive_class"] == ">50K"
    for key in ("balanced_accuracy", "macro_f1", "roc_auc", "pr_auc"):
        assert 0.0 <= float(u_a["trtr_baseline"][key]) <= 1.0
        assert 0.0 <= float(u_a["tstr_synthetic"][key]) <= 1.0

    # 3. Multiclass and continuous targets return clear ineligible status
    for bad_col in ("multi", "cont"):
        ev = cl.post("/api/downstream-utility/evaluate", json={"session_id": sid_a, "target_column": bad_col})
        assert ev.status_code == 200
        ej = ev.get_json()
        assert ej["status"] == "ineligible"
        assert "reason" in ej and ej["reason"]

    # 4. Session B never inherits Session A's target/results
    run_b = cl.post("/api/audit/run", json={"session_id": sid_b, "max_dimension": 1})
    assert run_b.status_code == 200
    u_b = cl.get(f"/api/controlled-experiments/utility?session_id={sid_b}").get_json()
    assert u_b["status"] == "skipped"
    assert u_b.get("target_column") is None

    # 5. Repeated ad-hoc evaluation on Session B with its binary column succeeds and replaces skipped
    ev_b = cl.post("/api/downstream-utility/evaluate", json={"session_id": sid_b, "target_column": "f2", "positive_label": "Q"})
    assert ev_b.status_code == 200
    assert ev_b.get_json()["status"] == "completed"
    u_b2 = cl.get(f"/api/controlled-experiments/utility?session_id={sid_b}").get_json()
    assert u_b2["status"] == "completed"
    assert u_b2["target_column"] == "f2"
    assert u_b2["positive_class"] == "Q"


def test_module4_frontend_listeners_and_positive_label_wiring():
    app_js = pathlib.Path("static/js/app.js").read_text(encoding="utf-8")
    html = pathlib.Path("templates/index.html").read_text(encoding="utf-8")
    assert 'id="cfgPositiveLabelWrap"' in html
    assert 'id="cfgPositiveLabel"' in html
    assert 'datasetSelect.addEventListener("change"' in app_js
    assert "positive_label: positiveLabel" in app_js
    assert "is_binary_candidate === true" in app_js
    assert "switchActiveAuditSession(chosenSid)" in app_js

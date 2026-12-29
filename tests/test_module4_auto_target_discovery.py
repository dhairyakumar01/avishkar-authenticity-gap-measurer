"""
Tests for Module 4 automatic target discovery and multi-task TRTR/TSTR execution.
Covers all 9 required dataset scenarios plus API/pipeline persistence and timeline status.
"""

import io
import numpy as np
import pandas as pd
import pytest

from authenticity_gap.module4.target_discovery import (
    discover_eligible_targets,
    run_multiclass_trtr_tstr,
    run_regression_trtr_tstr,
)
from authenticity_gap.web.app import create_app


def _to_csv_bytes(df: pd.DataFrame) -> io.BytesIO:
    buf = io.BytesIO()
    df.to_csv(buf, index=False)
    buf.seek(0)
    return buf


def test_single_clearly_eligible_binary_target():
    rng = np.random.default_rng(1)
    n = 160
    x1 = rng.normal(50, 10, n)
    x2 = rng.choice(["A", "B", "C"], n)
    p = 1.0 / (1.0 + np.exp(-(x1 - 50) / 5))
    y = np.where(rng.random(n) < p, "yes", "no")
    df_r = pd.DataFrame({"customer_id": range(1, n + 1), "amount": x1, "segment": x2, "deposit_subscribed": y})
    df_s = df_r.sample(n=n, replace=True, random_state=2).reset_index(drop=True)
    df_s["customer_id"] = range(1000, 1000 + n)

    res = discover_eligible_targets(df_r, df_s)
    assert res["status"] == "eligible"
    assert res["selected_target"] == "deposit_subscribed"
    assert res["selected_candidate"]["task_type"] == "binary_classification"
    assert any(rc["column"] == "customer_id" for rc in res["rejected_columns"])


def test_multiclass_target_discovery_and_evaluation():
    rng = np.random.default_rng(2)
    n = 180
    x1 = rng.normal(0, 1, n)
    x2 = rng.normal(0, 1, n)
    bins = pd.cut(x1 + 0.5 * x2, bins=[-np.inf, -0.5, 0.5, np.inf], labels=["low", "medium", "high"])
    df_r = pd.DataFrame({"feat_a": x1, "feat_b": x2, "risk_tier": bins.astype(str)})
    df_s = df_r.sample(n=n, replace=True, random_state=5).reset_index(drop=True)

    # Discretize feat_a/feat_b slightly to avoid exact-overlap flag only for metric check
    df_s["feat_a"] = df_s["feat_a"] + rng.normal(0, 0.05, n)
    disc = discover_eligible_targets(df_r, df_s)
    assert disc["status"] == "eligible"
    assert disc["selected_target"] == "risk_tier"
    assert disc["selected_candidate"]["task_type"] == "multiclass_classification"

    ev = run_multiclass_trtr_tstr(df_r, df_s, "risk_tier")
    assert ev["status"] == "completed"
    assert ev["task_type"] == "multiclass_classification"
    assert ev["trtr_baseline"]["macro_f1"] > 0.4
    assert ev["tstr_synthetic"]["macro_f1"] > 0.3
    assert ev["provenance_check"]["exact_record_overlap_count"] == 0


def test_regression_target_discovery_and_evaluation():
    rng = np.random.default_rng(3)
    n = 160
    sqft = rng.uniform(800, 3500, n)
    rooms = rng.integers(1, 6, n)
    price = 50000 + sqft * 120 + rooms * 15000 + rng.normal(0, 10000, n)
    df_r = pd.DataFrame({"listing_id": range(1, n + 1), "sqft": sqft, "rooms": rooms, "house_price": price})
    df_s = df_r.copy()
    df_s["listing_id"] = range(500, 500 + n)
    df_s["sqft"] = df_s["sqft"] + rng.normal(0, 50, n)
    df_s["house_price"] = df_s["house_price"] + rng.normal(0, 15000, n)

    disc = discover_eligible_targets(df_r, df_s)
    assert disc["status"] == "eligible"
    assert disc["selected_target"] == "house_price"
    assert disc["selected_candidate"]["task_type"] == "regression"

    ev = run_regression_trtr_tstr(df_r, df_s, "house_price")
    assert ev["status"] == "completed"
    assert ev["task_type"] == "regression"
    assert ev["trtr_baseline"]["r2"] > 0.6
    assert ev["tstr_synthetic"]["rmse"] > 0


def test_multiple_plausible_targets_ranked_and_alternatives_reported():
    rng = np.random.default_rng(4)
    n = 160
    df_r = pd.DataFrame({
        "age": rng.integers(20, 65, n),
        "income": rng.normal(60000, 15000, n),
        "churn": rng.choice(["yes", "no"], n, p=[0.4, 0.6]),
        "approved": rng.choice(["yes", "no"], n, p=[0.5, 0.5]),
        "plan_tier": rng.choice(["basic", "pro", "enterprise"], n),
    })
    df_s = df_r.sample(n=n, replace=True, random_state=9).reset_index(drop=True)
    disc = discover_eligible_targets(df_r, df_s)
    assert disc["status"] == "eligible"
    assert disc["eligible_count"] >= 3
    assert len(disc["alternative_candidates"]) >= 2
    assert "other candidates" in disc["summary_reason"].lower()


def test_no_suitable_target_returns_unavailable():
    n = 60
    df_r = pd.DataFrame({
        "user_id": range(1, n + 1),
        "created_at": pd.date_range("2024-01-01", periods=n, freq="D").astype(str),
        "email": [f"user{i}@example.com" for i in range(n)],
        "constant_flag": ["only"] * n,
    })
    df_s = df_r.copy()
    disc = discover_eligible_targets(df_r, df_s)
    assert disc["status"] == "no_eligible_target"
    assert disc["selected_target"] is None
    assert "unavailable" in disc["summary_reason"].lower()
    assert len(disc["rejected_columns"]) == 4


def test_highly_imbalanced_targets():
    rng = np.random.default_rng(5)
    # Case 1: minority count >= 5 and < 5% -> eligible WITH imbalance warning
    n = 200
    y_warn = np.array(["fraud"] * 8 + ["legit"] * (n - 8))
    rng.shuffle(y_warn)
    df_r = pd.DataFrame({"amount": rng.normal(100, 20, n), "channel": rng.choice(["web", "app"], n), "is_fraud": y_warn})
    df_s = df_r.sample(n=n, replace=True, random_state=1).reset_index(drop=True)
    d1 = discover_eligible_targets(df_r, df_s)
    assert d1["status"] == "eligible"
    assert d1["selected_target"] == "is_fraud"
    assert any("imbalanced" in w.lower() for w in d1["selected_candidate"]["warnings"])

    # Case 2: minority count < 5 -> rejected
    y_bad = np.array(["fraud"] * 3 + ["legit"] * (n - 3))
    df_r2 = df_r.copy(); df_r2["is_fraud"] = y_bad
    df_s2 = df_r2.copy()
    d2 = discover_eligible_targets(df_r2, df_s2)
    assert all(c["column"] != "is_fraud" for c in d2["candidates"])
    assert any(rc["column"] == "is_fraud" and "minority" in rc["reason"].lower() for rc in d2["rejected_columns"])


def test_identifier_columns_excluded():
    rng = np.random.default_rng(6)
    n = 80
    df_r = pd.DataFrame({
        "row_seq": range(1, n + 1),
        "uuid": [f"550e8400-e29b-41d4-a716-{i:012d}" for i in range(n)],
        "phone": [f"+1555000{i:04d}" for i in range(n)],
        "outcome": rng.choice(["pass", "fail"], n),
        "feature_x": rng.normal(0, 1, n),
    })
    df_s = df_r.copy()
    d = discover_eligible_targets(df_r, df_s)
    assert d["selected_target"] == "outcome"
    rej_names = {r["column"] for r in d["rejected_columns"]}
    assert {"row_seq", "uuid", "phone"}.issubset(rej_names)


def test_high_missing_column_rejected_and_moderate_missing_handled():
    rng = np.random.default_rng(7)
    n = 120
    sparse = np.array(["yes", "no"] * (n // 2), dtype=object)
    sparse[: int(n * 0.45)] = None
    mod = np.array(["yes", "no"] * (n // 2), dtype=object)
    mod[: int(n * 0.10)] = None
    df_r = pd.DataFrame({"x": rng.normal(0, 1, n), "sparse_target": sparse, "clean_target": mod})
    df_s = df_r.copy()
    d = discover_eligible_targets(df_r, df_s)
    assert d["selected_target"] == "clean_target"
    assert any(r["column"] == "sparse_target" and "missing" in r["reason"].lower() for r in d["rejected_columns"])


def test_unpredictable_or_too_small_datasets():
    # Too small (< 30 rows)
    df_small = pd.DataFrame({"x": range(20), "outcome": ["yes", "no"] * 10})
    d_small = discover_eligible_targets(df_small, df_small)
    assert d_small["status"] == "no_eligible_target"

    # Pure random noise regression warns about low predictability
    rng = np.random.default_rng(123)
    n = 160
    df_r = pd.DataFrame({"noise_a": rng.normal(0, 1, n), "noise_b": rng.normal(0, 1, n), "price": rng.normal(100, 15, n)})
    df_s = pd.DataFrame({"noise_a": rng.normal(0, 1, n), "noise_b": rng.normal(0, 1, n), "price": rng.normal(100, 15, n)})
    ev = run_regression_trtr_tstr(df_r, df_s, "price")
    assert ev["status"] == "completed"
    assert any("low predictability" in w.lower() for w in ev["warnings"])


def test_end_to_end_api_auto_runs_module4_and_handles_unavailable(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    rng = np.random.default_rng(42)
    n = 140
    df_r = pd.DataFrame({
        "age": rng.integers(20, 65, n),
        "segment": rng.choice(["A", "B", "C"], n),
        "balance": rng.normal(2000, 500, n),
        "deposit_subscribed": rng.choice(["yes", "no"], n, p=[0.4, 0.6]),
    })
    df_s = df_r.sample(n=n, replace=True, random_state=7).reset_index(drop=True)
    df_s["balance"] = df_s["balance"] + rng.normal(0, 50, n)

    # 1. Upload & run audit WITHOUT specifying target_column -> Module 4 auto-runs!
    up = cl.post("/api/audit/upload", data={
        "audit_name": "Auto Target Binary Test",
        "real_file": (_to_csv_bytes(df_r), "r.csv"),
        "synth_file": (_to_csv_bytes(df_s), "s.csv"),
    }, content_type="multipart/form-data")
    assert up.status_code == 201
    sid = up.get_json()["session_id"]

    run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "min_support": 10, "auto_discover_target": True})
    assert run.status_code == 200
    prog = run.get_json()["progress"]
    assert prog["modules"]["predictive_performance"] == "completed"

    util = cl.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert util["status"] == "completed"
    assert util["auto_selected"] is True
    assert util["target_column"] == "deposit_subscribed"
    assert util["task_type"] == "binary_classification"
    assert "deposit_subscribed" in util["selection_rationale"]

    # 2. Dataset with NO suitable target -> explicit unavailable (never falsely completed or skipped)
    df_none = pd.DataFrame({
        "record_id": range(1, 61),
        "created_at": pd.date_range("2024-01-01", periods=60, freq="D").astype(str),
        "email": [f"a{i}@test.com" for i in range(60)],
    })
    up2 = cl.post("/api/audit/upload", data={
        "audit_name": "No Target Test",
        "real_file": (_to_csv_bytes(df_none), "r2.csv"),
        "synth_file": (_to_csv_bytes(df_none), "s2.csv"),
    }, content_type="multipart/form-data")
    assert up2.status_code == 201
    sid2 = up2.get_json()["session_id"]

    run2 = cl.post("/api/audit/run", json={"session_id": sid2, "max_dimension": 1, "min_support": 10, "auto_discover_target": True})
    assert run2.status_code == 200
    prog2 = run2.get_json()["progress"]
    assert prog2["modules"]["predictive_performance"] == "unavailable"
    util2 = cl.get(f"/api/controlled-experiments/utility?session_id={sid2}").get_json()
    assert util2["status"] == "unavailable"
    assert "no suitable supervised target" in util2["reason"].lower()

"""Regression tests for adaptive subgroup mining and redundant-scan optimizations."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from authenticity_gap.local_gap import fit_discretization_schema, mine_candidate_subgroups
from authenticity_gap.web import services
from authenticity_gap.web.validation_service import (
    _evaluate_exact_record_overlap,
    evaluate_dataset_validation,
)


def test_incremental_exact_record_overlap_matches_expected_count():
    real_df = pd.DataFrame({
        "a": [1, 2, 3, 4],
        "b": ["x", "y", "z", None],
    })
    synth_df = pd.DataFrame({
        "a": [2, 3, 5, 4],
        "b": ["y", "z", "w", None],
    })
    res = _evaluate_exact_record_overlap(real_df, synth_df, ["a", "b"])
    assert res["match_count"] == 3


def test_incremental_exact_record_overlap_handles_forced_hash_collisions(monkeypatch):
    real_df = pd.DataFrame({
        "a": [1, 2, 3, 4],
        "b": ["x", "y", "z", None],
    })
    synth_df = pd.DataFrame({
        "a": [2, 99, 4, 3],
        "b": ["y", "no_match", None, "z"],
    })
    orig_hash = pd.util.hash_pandas_object
    monkeypatch.setattr(
        pd.util,
        "hash_pandas_object",
        lambda obj, index=False, **kwargs: pd.Series(np.zeros(len(obj), dtype=np.uint64)),
    )
    res = _evaluate_exact_record_overlap(real_df, synth_df, ["a", "b"])
    assert res["match_count"] == 3
    monkeypatch.setattr(pd.util, "hash_pandas_object", orig_hash)
    res_unforced = _evaluate_exact_record_overlap(real_df, synth_df, ["a", "b"])
    assert res_unforced["match_count"] == 3


def test_validation_skips_redundant_copy_and_reuses_profile_counts():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({
        "x": rng.normal(size=50),
        "c": rng.choice(["A", "B"], size=50),
    })
    # Inject one duplicate row and one missing cell
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)
    df.loc[1, "x"] = np.nan

    vr = evaluate_dataset_validation("s_opt", df, df, dataset_version=1)
    assert vr["real_profile_summary"]["duplicate_row_count"] == 1
    assert vr["synth_profile_summary"]["duplicate_row_count"] == 1
    assert vr["real_profile_summary"]["total_missing_cells"] == 1
    assert vr["synth_profile_summary"]["total_missing_cells"] == 1


def test_validation_counts_missing_cells_in_non_common_columns():
    real_df = pd.DataFrame({
        "shared": [1.0, np.nan, 3.0, 4.0],
        "real_only": [np.nan, np.nan, "a", "b"],
    })
    synth_df = pd.DataFrame({
        "shared": [1.0, 2.0, np.nan, 4.0],
        "synth_only": ["u", np.nan, np.nan, np.nan],
    })
    vr = evaluate_dataset_validation("s_non_common", real_df, synth_df, dataset_version=1)
    assert vr["real_profile_summary"]["total_missing_cells"] == 3
    assert vr["reference_reality"]["observed_facts"]["total_missing_cells"] == 3
    assert vr["synth_profile_summary"]["total_missing_cells"] == 4


def test_adaptive_mining_skips_id_like_and_bounds_candidates():
    n = 300
    rng = np.random.default_rng(42)
    cats_50_with_nan = [f"K_{i % 50}" for i in range(n)]
    cats_50_with_nan[0] = None
    df = pd.DataFrame({
        "row_id": [f"ID_{i:06d}" for i in range(n)],
        "city_code": [f"C_{i % 75}" for i in range(n)],
        "fifty_plus_nan": cats_50_with_nan,
        "group": rng.choice(["A", "B", "C"], size=n),
        "flag": rng.choice(["yes", "no"], size=n),
        "age": rng.integers(18, 70, size=n),
    })
    schema = fit_discretization_schema(df, numerical_columns=["age"], num_quantiles=4)
    diag = {}
    cands = mine_candidate_subgroups(
        df,
        schema,
        max_dimension=2,
        min_training_support=5,
        max_pair_cardinality=50,
        skip_id_like_categoricals=True,
        max_candidates=25,
        diagnostics=diag,
    )
    assert len(cands) <= 25
    assert diag["skipped_id_cols"] == ["row_id"]
    assert "city_code" in diag["skipped_pair_cols"]
    # 50 non-null categories + NaN must NOT be misclassified as >50
    assert "fifty_plus_nan" not in diag["skipped_pair_cols"]
    assert diag["budget_applied"] is True
    assert diag["total_before_budget"] > 25
    assert diag["kept_candidates"] == len(cands)
    # ID-like column must not appear in any candidate predicate
    assert all(p.column != "row_id" for c in cands for p in c.predicates)
    # High-cardinality column (75 > 50) must not appear in 2D conjunctions
    assert all(p.column != "city_code" for c in cands if c.dimension >= 2 for p in c.predicates)


def test_execute_audit_analysis_revalidates_on_stale_target_and_blocks_case15(monkeypatch):
    n = 120
    real_df = pd.DataFrame({
        "x": np.linspace(0, 10, n),
        "g": ["A", "B"] * (n // 2),
        "outcome": ["yes", "no"] * (n // 2),
    })
    synth_df = pd.DataFrame({
        "x": np.linspace(0, 10, n),
        "g": ["A", "B"] * (n // 2),
        "outcome": ["other_1", "other_2"] * (n // 2),
    })
    sid = "s_stale_target_cache"
    cached_vr = evaluate_dataset_validation(sid, real_df, synth_df, dataset_version=1, target_column=None)
    assert cached_vr["validation_status"] != "blocked"

    session = {
        "id": sid,
        "type": "custom",
        "dataset_version": 1,
        "real_df": real_df,
        "synth_df": synth_df,
        "column_mapping": {},
        "excluded_columns": [],
        "type_conversions": {},
        "sentinel_tokens": [],
        "config": {},
        "validation_report": cached_vr,
        "status": "uploaded",
        "lifecycle_state": "UPLOADED",
    }
    monkeypatch.setattr(services, "get_session", lambda _sid: session)
    monkeypatch.setattr(services, "persist_audit_session", lambda *args, **kwargs: None)

    with pytest.raises(ValueError, match="hard blocker"):
        services.execute_audit_analysis(sid, target_column="outcome")
    assert session["validation_report"]["validation_status"] == "blocked"
    assert session["validation_report"]["reference_reality"]["target_column"] == "outcome"


def test_execute_audit_analysis_reports_exact_mining_diagnostics(monkeypatch):
    n = 400
    rng = np.random.default_rng(7)
    cats_50_nan = [f"K_{i % 50}" for i in range(n)]
    cats_50_nan[0] = None
    real_df = pd.DataFrame({
        "row_id": [f"R_{i:06d}" for i in range(n)],
        "city_code": [f"C_{i % 75}" for i in range(n)],
        "fifty_plus_nan": cats_50_nan,
        "group": rng.choice(["A", "B"], size=n),
        "x": rng.normal(size=n),
    })
    synth_df = real_df.copy()
    sid = "s_diag_warnings"
    vr = evaluate_dataset_validation(sid, real_df, synth_df, dataset_version=1)
    session = {
        "id": sid,
        "name": "diag_warnings",
        "type": "custom",
        "dataset_version": 1,
        "real_df": real_df,
        "synth_df": synth_df,
        "column_mapping": {},
        "excluded_columns": [],
        "type_conversions": {},
        "sentinel_tokens": [],
        "config": {},
        "validation_report": vr,
        "status": "uploaded",
        "lifecycle_state": "UPLOADED",
    }
    monkeypatch.setattr(services, "get_session", lambda _sid: session)
    monkeypatch.setattr(services, "persist_audit_session", lambda *args, **kwargs: None)

    services.execute_audit_analysis(sid, max_dimension=2, min_support=5)
    warnings = session["primary_report"]["warnings"]
    assert any("row_id" in w and "near-unique" in w for w in warnings)
    assert any("city_code" in w and "2D pairwise" in w for w in warnings)
    assert not any("fifty_plus_nan" in w for w in warnings)

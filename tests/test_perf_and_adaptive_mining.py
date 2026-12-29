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


def test_multinomial_cramers_v_bootstrap_distinguishes_shift_from_null():
    from authenticity_gap.gap_quantification import _bootstrap_cramers_v_p

    rng = np.random.default_rng(123)
    n = 600
    a_r = pd.Series(rng.choice(["x", "y", "z"], size=n))
    b_r = a_r.copy()  # perfect association
    a_s = pd.Series(rng.choice(["x", "y", "z"], size=n))
    b_s = pd.Series(rng.choice(["x", "y", "z"], size=n))  # independent

    p_shift = _bootstrap_cramers_v_p(a_r, b_r, a_s, b_s, obs_diff=-0.95, n_boot=200, seed=7)
    p_null = _bootstrap_cramers_v_p(a_r, b_r, a_r, b_r, obs_diff=0.0, n_boot=200, seed=7)
    assert p_shift is not None and p_shift < 0.05
    assert p_null is not None and p_null > 0.20


def test_studentized_boot_corr_diff_discrete_multinomial_path():
    from authenticity_gap.gap_quantification import _studentized_boot_corr_diff_p

    rng = np.random.default_rng(99)
    n = 1000
    # Discrete integers trigger the exact sufficient-statistic multinomial path
    x_r = rng.integers(0, 5, size=n).astype(float)
    y_r = x_r + rng.integers(0, 2, size=n).astype(float)
    x_s = rng.integers(0, 5, size=n).astype(float)
    y_s = rng.integers(0, 5, size=n).astype(float)

    p_shift = _studentized_boot_corr_diff_p(pd.Series(x_r), pd.Series(y_r), pd.Series(x_s), pd.Series(y_s), n_boot=199, seed=11)
    p_null = _studentized_boot_corr_diff_p(pd.Series(x_r), pd.Series(y_r), pd.Series(x_r), pd.Series(y_r), n_boot=199, seed=11)
    assert p_shift is not None and p_shift < 0.05
    assert p_null is not None and p_null > 0.50


def test_format_global_fidelity_caps_high_cardinality_payload_preserving_metrics():
    from authenticity_gap.global_fidelity import evaluate_global_fidelity

    n = 200
    real_df = pd.DataFrame({"id_col": [f"R_{i}" for i in range(n)], "grp": ["A", "B"] * (n // 2)})
    synth_df = pd.DataFrame({"id_col": [f"S_{i}" for i in range(n)], "grp": ["A", "B"] * (n // 2)})
    rep = evaluate_global_fidelity(real_df, synth_df, random_state=42)
    gdict = services._format_global_fidelity_dict(rep)
    fd = gdict["feature_distributions"]["id_col"]
    assert fd["display_truncated"] is True
    assert len(fd["category_proportions_real"]) <= 50
    assert len(fd["novel_categories"]) <= 50
    assert len(fd["dropped_categories"]) <= 50
    assert fd["novel_categories_count"] == n
    assert fd["dropped_categories_count"] == n
    assert fd["detailed_stats"]["total_categories"] == n
    assert fd["tvd"] == 1.0
    # Low-cardinality column remains completely untruncated
    assert gdict["feature_distributions"]["grp"]["display_truncated"] is False


def test_persist_audit_session_skips_redundant_harmonized_csvs(tmp_path, monkeypatch):
    monkeypatch.setattr(services, "_HISTORY_DIR_OVERRIDE", tmp_path)
    sid = "custom_persist_opt"
    df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    session = {
        "id": sid,
        "name": "persist_opt",
        "domain": "General",
        "type": "custom",
        "status": "validated",
        "lifecycle_state": "VALIDATED",
        "real_df": df,
        "synth_df": df,
        "harmonized_real_df": df,
        "harmonized_synth_df": df,
        "column_mapping": {},
        "excluded_columns": [],
        "type_conversions": {},
        "sentinel_tokens": [],
    }
    services._AUDIT_SESSIONS[sid] = session
    try:
        services.persist_audit_session(sid, overwrite_csvs=True)
        sess_dir = tmp_path / sid
        assert (sess_dir / "real.csv").exists()
        assert (sess_dir / "synth.csv").exists()
        assert not (sess_dir / "harmonized_real.csv").exists()
        assert not (sess_dir / "harmonized_synth.csv").exists()
        assert session["harmonized_real_csv_path"] is None
        assert session["harmonized_synth_csv_path"] is None
        # Stale harmonized CSV is cleaned up when mappings are cleared and overwritten
        stale = sess_dir / "harmonized_real.csv"
        stale.write_text("stale\n", encoding="utf-8")
        services.persist_audit_session(sid, overwrite_csvs=True)
        assert not stale.exists()
    finally:
        services._AUDIT_SESSIONS.pop(sid, None)


def test_single_pass_profile_and_flexible_csv_reload_parity(tmp_path):
    from authenticity_gap.data_preparation import detect_sentinel_missing_values, profile_dataset

    df = pd.DataFrame({
        "cat": [" ? ", "ok", "UNKNOWN", "n/a", "ok", None],
        "num": [1, 2, 3, 4, 5, 6],
        "note": ["a,b", "c", "d", "e", "f", "g"],
    })
    prof = profile_dataset(df)
    hi, amb = detect_sentinel_missing_values(df)
    assert prof.suspected_sentinel_missing_counts == hi
    assert prof.ambiguous_sentinel_counts == amb
    assert prof.literal_unknown_counts["cat"] == 1
    assert prof.categorical_cardinality["cat"] == 4

    # Verify _read_csv_flexible reads comma, semicolon, and tab CSVs without collapsing to 1 column
    for name, sep in (("comma.csv", ","), ("semi.csv", ";"), ("tab.csv", "\t")):
        p = tmp_path / name
        df.to_csv(p, sep=sep, index=False)
        reloaded = services._read_csv_flexible(str(p))
        assert reloaded is not None and reloaded.shape == df.shape
        assert list(reloaded.columns) == list(df.columns)

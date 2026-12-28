"""Regression tests for Phase 9 confirmed scientific defects D1-D9."""

from __future__ import annotations

import logging
import math

import numpy as np
import pandas as pd

from authenticity_gap import gap_quantification
from authenticity_gap.global_fidelity import (
    compute_frobenius_correlation_error,
    evaluate_domain_integrity_rules,
    evaluate_global_fidelity,
    get_validation_reliability_checks,
)


def test_d1_duration_converted_by_60_not_360():
    """D1: Bank Marketing duration in seconds must be divided by 60 to display minutes."""
    n = 200
    real_df = pd.DataFrame({
        "duration": np.full(n, 240.0),  # 4.00 min
        "age": np.linspace(20, 60, n),
    })
    synth_df = pd.DataFrame({
        "duration": np.full(n, 300.0),  # 5.00 min
        "age": np.linspace(20, 60, n),
    })
    gf = {
        "numerical_metrics": {
            "duration": {
                "column": "duration",
                "wasserstein_distance": 60.0,
                "normalized_wasserstein_distance": 0.9,
                "mean_difference": 60.0,
                "real_mean": 240.0,
                "synthetic_mean": 300.0,
            }
        }
    }
    res = gap_quantification.quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf, domain="Banking")
    dur = next(f for f in res["findings"] if f["feature"].lower() == "duration")
    assert dur["real_value_display"] == "4.00"
    assert dur["synth_value_display"] == "5.00"
    assert dur["difference_unit"] == "min"
    assert "+1.00 min" in dur["diff_display"]


def test_d2_gfi_penalizes_categorical_relationship_collapse():
    """D2: Breaking contact <-> month while preserving identical marginals must drop GFI below 100."""
    rng = np.random.default_rng(7)
    n = 800
    cat_a = rng.choice(["cellular", "telephone"], size=n)
    cat_b = np.where(cat_a == "cellular", "may", "nov")
    real_df = pd.DataFrame({"contact": cat_a, "month": cat_b})
    synth_df = real_df.copy()
    synth_df["month"] = rng.permutation(synth_df["month"].to_numpy())

    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False)
    assert gf.summary_statistics["mean_categorical_tvd"] == 0.0
    assert gf.summary_statistics["categorical_association_error"] > 0.5
    assert gf.global_fidelity_index["score"] < 90.0


def test_d3_frobenius_scales_to_unit_interval_and_masks_nans():
    """D3: Complete sign inversion maps to 1.0 (without silent truncation from 2.0); constant cols stay undefined."""
    x = np.linspace(-5.0, 5.0, 100)
    df_a = pd.DataFrame({"a": x, "b": x})
    df_b = pd.DataFrame({"a": x, "b": -x})
    raw_f, norm_f, meta = compute_frobenius_correlation_error(df_a, df_b, ["a", "b"])
    assert math.isclose(raw_f, 2.0 * math.sqrt(2.0), rel_tol=1e-6)
    assert math.isclose(norm_f, 1.0, rel_tol=1e-6)
    assert meta["undefined_pairs"] == 0

    df_const_a = pd.DataFrame({"a": x, "b": np.ones(100)})
    raw_c, norm_c, meta_c = compute_frobenius_correlation_error(df_const_a, df_a, ["a", "b"])
    assert raw_c is None
    assert norm_c is None
    assert meta_c["undefined_pairs"] == 2


def test_d4_gap_quantification_defines_logger():
    """D4: Module 3 defines logger so exception branches never crash with NameError."""
    assert isinstance(gap_quantification.logger, logging.Logger)


def test_d5_no_fabricated_fallback_chart_arrays_on_error():
    """D5: Failed quantile binning must return empty chart arrays, never fake [25,25,25,25]/[30,22,20,28]."""
    n = 40
    real_df = pd.DataFrame({"x": np.array([np.nan] * n)})
    synth_df = pd.DataFrame({"x": np.array([np.nan] * n)})
    gf = {
        "numerical_metrics": {
            "x": {
                "column": "x",
                "wasserstein_distance": 1.0,
                "normalized_wasserstein_distance": 0.5,
                "mean_difference": 0.0,
                "real_mean": 0.0,
                "synthetic_mean": 0.0,
            }
        }
    }
    res = gap_quantification.quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf, domain="General")
    xf = next(f for f in res["findings"] if f["feature"].lower() == "x")
    assert xf["chart_data"]["real_percentages"] == []
    assert xf["chart_data"]["synthetic_percentages"] == []


def test_d6_runtime_measured_and_no_uncomputed_baseline_claims():
    """D6: Runtime is not hardcoded to '9 min 18 sec', and uncomputed resampling claims are removed."""
    n = 60
    real_df = pd.DataFrame({"age": np.linspace(20, 70, n), "x": np.linspace(0, 10, n)})
    synth_df = pd.DataFrame({"age": np.linspace(25, 75, n), "x": np.linspace(2, 12, n)})
    res = gap_quantification.quantify_authenticity_gaps(real_df, synth_df, global_fidelity={"numerical_metrics": {}}, domain="General")
    assert res["execution_time_display"] != "9 min 18 sec"
    assert res["execution_time_display"].endswith("sec")
    for f in res["findings"]:
        assert "exceeds typical real-vs-real" not in f.get("baseline_explanation", "")
        assert "consistently observed across multiple statistical tests" not in f.get("reliability_explanation", "")


def test_d7_bank_rules_not_triggered_on_non_banking_domain():
    """D7: Non-Banking dataset with columns named duration/month/campaign must not trigger Bank rules."""
    nonbank = pd.DataFrame({
        "duration": [0.0, 1.5, -2.0, 3.0],
        "month": ["1", "2", "3", "4"],
        "campaign": [0, 1, 2, 0],
    })
    res = evaluate_domain_integrity_rules(nonbank, nonbank, domain="Healthcare")
    rule_names = {r["rule"] for r in res["rules"]}
    assert "Duration > 0" not in rule_names
    assert "Valid month" not in rule_names
    assert "Campaign contacts ≥ 1" not in rule_names
    assert res["with_violations"] == 0


def test_d8_missingness_rate_shift_surfaced():
    """D8: Large NaN-rate discrepancy is recorded in summary_statistics and key_findings."""
    n = 200
    real_df = pd.DataFrame({"balance": np.linspace(0, 1000, n), "age": np.linspace(20, 60, n)})
    synth_df = real_df.copy()
    synth_df.loc[:99, "balance"] = np.nan

    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False)
    assert math.isclose(gf.summary_statistics["max_missing_rate_diff"], 0.5, rel_tol=1e-6)
    assert any(f.get("category") == "missingness" for f in gf.key_findings)


def test_d9_module3_sorts_by_normalized_w_and_historical_checks_labeled():
    """D9: Normalized distance outranks raw large-unit distance; static checks labeled Historical Test."""
    n = 60
    real_df = pd.DataFrame({"salary": np.linspace(0, 100000, n), "age": np.linspace(20, 60, n)})
    synth_df = real_df.copy()
    gf = {
        "numerical_metrics": {
            "salary": {"column": "salary", "wasserstein_distance": 500.0, "normalized_wasserstein_distance": 0.02, "mean_difference": 500.0},
            "age": {"column": "age", "wasserstein_distance": 5.0, "normalized_wasserstein_distance": 0.50, "mean_difference": 5.0},
            "score": {"column": "score", "wasserstein_distance": 1.0, "normalized_wasserstein_distance": 0.80, "mean_difference": 1.0},
            "tenure": {"column": "tenure", "wasserstein_distance": 2.0, "normalized_wasserstein_distance": 0.40, "mean_difference": 2.0},
        }
    }
    real_df["score"] = np.linspace(0, 1, n)
    synth_df["score"] = np.linspace(0, 1, n)
    real_df["tenure"] = np.linspace(0, 10, n)
    synth_df["tenure"] = np.linspace(0, 10, n)

    res = gap_quantification.quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf, domain="General")
    pattern_feats = [f["feature"].lower() for f in res["findings"] if f["gap_type"] == "Different feature patterns"]
    assert pattern_feats[0] == "score"

    checks = get_validation_reliability_checks()
    assert all(c["status"] != "Passed" for c in checks)
    assert any(c["status"] == "Historical Test" for c in checks)

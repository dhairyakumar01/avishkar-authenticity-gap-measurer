"""
Focused unit tests for global fidelity analysis component.
"""

from pathlib import Path
import numpy as np
import pandas as pd
import pytest

from authenticity_gap.data_preparation import load_dataset
from authenticity_gap.global_fidelity import (
    FidelityError,
    FidelityValidationError,
    GlobalFidelityReport,
    analyze_sentinel_column,
    compute_categorical_fidelity,
    compute_frobenius_correlation_error,
    compute_global_fidelity_index,
    compute_histogram_bins,
    compute_numerical_fidelity,
    equalize_samples,
    evaluate_domain_integrity_rules,
    evaluate_global_fidelity,
)


# ============================================================================
# 1. Identical Datasets (Zero Distance Baseline)
# ============================================================================


def test_identical_datasets_have_zero_distances():
    df = pd.DataFrame({
        "age": [20, 30, 40, 50, 60],
        "balance": [100.0, 500.0, 1200.0, 300.0, 450.0],
        "job": ["admin.", "technician", "management", "blue-collar", "services"],
        "y": ["no", "no", "yes", "no", "yes"],
    })

    report = evaluate_global_fidelity(df, df, equalize_sample_size=False)

    # Numerical metrics
    for col, num_m in report.numerical_metrics.items():
        assert num_m.wasserstein_distance == pytest.approx(0.0, abs=1e-6)
        assert num_m.mean_difference == pytest.approx(0.0, abs=1e-6)
        assert num_m.std_difference == pytest.approx(0.0, abs=1e-6)
        assert num_m.median_difference == pytest.approx(0.0, abs=1e-6)

    # Categorical metrics
    for col, cat_m in report.categorical_metrics.items():
        assert cat_m.total_variation_distance == pytest.approx(0.0, abs=1e-6)
        assert len(cat_m.novel_categories) == 0
        assert len(cat_m.dropped_categories) == 0

    # Association metrics
    for assoc in report.association_metrics:
        if assoc.absolute_difference is not None:
            assert assoc.absolute_difference == pytest.approx(0.0, abs=1e-6)


# ============================================================================
# 2. Known Numerical Distribution Differences
# ============================================================================


def test_known_numerical_distribution_shift():
    # Synthetic is shifted by exactly +10
    real_s = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0])
    syn_s = pd.Series([20.0, 30.0, 40.0, 50.0, 60.0])

    m = compute_numerical_fidelity(real_s, syn_s, "score")

    assert m.real_mean == pytest.approx(30.0)
    assert m.synthetic_mean == pytest.approx(40.0)
    assert m.mean_difference == pytest.approx(10.0)
    assert m.real_std == pytest.approx(m.synthetic_std)
    assert m.std_difference == pytest.approx(0.0, abs=1e-6)
    assert m.median_difference == pytest.approx(10.0)
    # Earth Mover's Distance for uniform +10 shift is exactly 10.0
    assert m.wasserstein_distance == pytest.approx(10.0, abs=1e-6)


# ============================================================================
# 3. Known Categorical Distribution Differences
# ============================================================================


def test_known_categorical_proportion_shift():
    # Real: 50% A, 50% B (10 samples)
    real_s = pd.Series(["A"] * 5 + ["B"] * 5)
    # Synthetic: 80% A, 20% B (10 samples)
    syn_s = pd.Series(["A"] * 8 + ["B"] * 2)

    cat_m = compute_categorical_fidelity(real_s, syn_s, "category")

    # TVD = 0.5 * (|0.8 - 0.5| + |0.2 - 0.5|) = 0.5 * (0.3 + 0.3) = 0.3
    assert cat_m.total_variation_distance == pytest.approx(0.3, abs=1e-6)
    assert cat_m.max_absolute_difference == pytest.approx(0.3, abs=1e-6)
    assert cat_m.category_proportions_real["A"] == pytest.approx(0.5)
    assert cat_m.category_proportions_synthetic["A"] == pytest.approx(0.8)
    assert len(cat_m.novel_categories) == 0
    assert len(cat_m.dropped_categories) == 0


# ============================================================================
# 4. Novel and Dropped Category Detection
# ============================================================================


def test_novel_and_dropped_categories_detected():
    real_s = pd.Series(["alpha", "beta", "gamma"])
    syn_s = pd.Series(["alpha", "beta", "delta"])

    cat_m = compute_categorical_fidelity(real_s, syn_s, "token")

    assert "delta" in cat_m.novel_categories
    assert "gamma" in cat_m.dropped_categories
    assert any("Novel category" in w for w in cat_m.warnings)
    assert any("Reference category/categories missing" in w for w in cat_m.warnings)


# ============================================================================
# 5. Equal-Size Sampling and Reproducibility
# ============================================================================


def test_equalize_samples_and_reproducibility():
    real_df = pd.DataFrame({"x": range(100)})
    syn_df = pd.DataFrame({"x": range(40)})

    # Default min_size behavior
    s_real, s_syn, n = equalize_samples(real_df, syn_df, random_state=42)
    assert n == 40
    assert len(s_real) == 40
    assert len(s_syn) == 40

    # Repeat with same seed must give bit-for-bit identical real sample
    s_real2, _, _ = equalize_samples(real_df, syn_df, random_state=42)
    pd.testing.assert_frame_equal(s_real, s_real2)

    # Different seed must produce different sample
    s_real_diff, _, _ = equalize_samples(real_df, syn_df, random_state=999)
    assert not s_real["x"].equals(s_real_diff["x"])


def test_equalize_samples_invalid_size():
    real_df = pd.DataFrame({"x": [1, 2]})
    syn_df = pd.DataFrame({"x": [1, 2, 3]})

    with pytest.raises(FidelityError, match="exceeds available rows"):
        equalize_samples(real_df, syn_df, sample_size=10)

    with pytest.raises(FidelityError, match="must be positive"):
        equalize_samples(real_df, syn_df, sample_size=0)


# ============================================================================
# 6. Constant Columns Handling
# ============================================================================


def test_constant_columns_safe_evaluation():
    real_s = pd.Series([5.0, 5.0, 5.0, 5.0])
    syn_s = pd.Series([5.0, 5.0, 5.0, 5.0])

    m = compute_numerical_fidelity(real_s, syn_s, "constant_col")

    assert m.is_constant_real is True
    assert m.is_constant_synthetic is True
    assert m.wasserstein_distance == pytest.approx(0.0)
    assert m.std_difference == pytest.approx(0.0)
    assert any("is constant" in w for w in m.warnings)


# ============================================================================
# 7. Missing Values and Invalid Inputs
# ============================================================================


def test_missing_values_handled_safely():
    real_s = pd.Series([1.0, 2.0, np.nan, 4.0, np.nan])
    syn_s = pd.Series([1.0, np.nan, 3.0, 4.0, 5.0])

    m = compute_numerical_fidelity(real_s, syn_s, "with_nans")

    assert m.real_missing_count == 2
    assert m.synthetic_missing_count == 1
    assert any("missing values" in w for w in m.warnings)
    # Computed on non-null values without crashing
    assert not np.isnan(m.wasserstein_distance)


def test_all_missing_values_produces_warning():
    real_s = pd.Series([np.nan, np.nan])
    syn_s = pd.Series([np.nan, np.nan])

    m = compute_numerical_fidelity(real_s, syn_s, "all_nans")
    assert np.isnan(m.wasserstein_distance)
    assert any("insufficient non-null" in w for w in m.warnings)


def test_incompatible_datasets_raise_validation_error():
    real_df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    syn_df = pd.DataFrame({"a": [1, 2]})  # Missing column 'b'

    with pytest.raises(FidelityValidationError, match="structurally incompatible"):
        evaluate_global_fidelity(real_df, syn_df)


# ============================================================================
# 8. Literal 'unknown' Handling (Not Coerced to NaN)
# ============================================================================


def test_literal_unknown_treated_as_valid_category():
    real_s = pd.Series(["admin.", "unknown", "management", "unknown"])
    syn_s = pd.Series(["admin.", "management", "management", "unknown"])

    cat_m = compute_categorical_fidelity(real_s, syn_s, "job")

    assert cat_m.real_missing_count == 0
    assert cat_m.synthetic_missing_count == 0
    assert "unknown" in cat_m.category_proportions_real
    assert cat_m.category_proportions_real["unknown"] == pytest.approx(0.5)
    assert cat_m.category_proportions_synthetic["unknown"] == pytest.approx(0.25)
    assert cat_m.literal_unknown_real_prop == pytest.approx(0.5)
    assert cat_m.literal_unknown_synthetic_prop == pytest.approx(0.25)


# ============================================================================
# 9. Domain-Specific Sentinel Analysis (pdays = -1)
# ============================================================================


def test_sentinel_analysis_pdays():
    # Real: 3 of 4 clients not contacted (-1)
    real_pdays = pd.Series([-1, -1, -1, 30])
    # Synthetic: 2 of 4 not contacted, plus one invalid value in (-1, 0), and one fractional
    syn_pdays = pd.Series([-1, -1, -0.4, 15.5])

    res = analyze_sentinel_column(real_pdays, syn_pdays, "pdays", sentinel_value=-1)

    assert res.real_sentinel_count == 3
    assert res.real_sentinel_proportion == pytest.approx(0.75)
    assert res.synthetic_sentinel_count == 2
    assert res.synthetic_sentinel_proportion == pytest.approx(0.50)
    assert res.sentinel_proportion_difference == pytest.approx(-0.25)

    # Detected invalid value in (-1, 0)
    assert res.invalid_domain_values_count == 1
    # Detected non-integer values (15.5 and -0.4)
    assert res.non_integer_generated_count == 2
    assert any("invalid range (-1, 0)" in w for w in res.warnings)
    assert any("fractional non-integer" in w for w in res.warnings)


# ============================================================================
# 10. Preservation of Input Datasets
# ============================================================================


def test_fidelity_evaluation_preserves_input_datasets():
    real_df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    syn_df = pd.DataFrame({"a": [2, 3, 4], "b": ["x", "y", "w"]})

    real_copy = real_df.copy(deep=True)
    syn_copy = syn_df.copy(deep=True)

    _ = evaluate_global_fidelity(real_df, syn_df, equalize_sample_size=True)

    pd.testing.assert_frame_equal(real_df, real_copy)
    pd.testing.assert_frame_equal(syn_df, syn_copy)


# ============================================================================
# 11. Integration with Processed Real-Holdout and Synthetic Data
# ============================================================================


def test_integration_with_processed_holdout_and_synthetic():
    holdout_path = Path("data/processed/real_holdout.csv")
    syn_path = Path("data/processed/synthetic.csv")

    if not holdout_path.exists() or not syn_path.exists():
        pytest.skip("Processed datasets not found under data/processed/")

    real_holdout = load_dataset(holdout_path, delimiter=";")
    synthetic = load_dataset(syn_path, delimiter=";")

    report = evaluate_global_fidelity(
        real_df=real_holdout,
        synthetic_df=synthetic,
        equalize_sample_size=True,
        random_state=42,
    )

    assert isinstance(report, GlobalFidelityReport)
    assert report.equalized_sample_size is True
    assert report.comparison_sample_size == min(len(real_holdout), len(synthetic))
    assert "age" in report.numerical_metrics
    assert "job" in report.categorical_metrics
    assert "pdays" in report.sentinel_analyses

    # Verify report serializes cleanly to dict for dashboard consumption
    report_dict = report.to_dict()
    assert isinstance(report_dict, dict)
    assert "summary_statistics" in report_dict
    assert report_dict["summary_statistics"]["evaluated_numerical_columns_count"] > 0
    assert "global_fidelity_index" in report_dict
    assert report_dict["global_fidelity_index"]["score"] is not None


# ============================================================================
# 12. Global Fidelity Index (GFI) Scientific Calculations
# ============================================================================


def test_global_fidelity_index_identical_is_one_hundred():
    """Identical datasets must yield GFI = 100.0 with 0.0 penalty across all components."""
    gfi = compute_global_fidelity_index(w_norm_mean=0.0, tvd_mean=0.0, corr_err_f=0.0)
    assert gfi["score"] == 100.0
    assert gfi["w_norm_penalty"] == 0.0
    assert gfi["tvd_penalty"] == 0.0
    assert gfi["corr_err_penalty"] == 0.0
    assert "formula" in gfi
    assert "limitations" in gfi


def test_global_fidelity_index_numerical_shift_penalty():
    """W_norm shift of 0.5 with zero TVD and zero CorrErr yields 100 - (0.4 * 0.5 * 100) = 80.0."""
    gfi = compute_global_fidelity_index(w_norm_mean=0.5, tvd_mean=0.0, corr_err_f=0.0)
    assert gfi["score"] == 80.0
    assert gfi["w_norm_penalty"] == 20.0
    assert gfi["tvd_penalty"] == 0.0
    assert gfi["corr_err_penalty"] == 0.0


def test_global_fidelity_index_categorical_shift_penalty():
    """TVD shift of 0.2 with zero W_norm and zero CorrErr yields 100 - (0.3 * 0.2 * 100) = 94.0."""
    gfi = compute_global_fidelity_index(w_norm_mean=0.0, tvd_mean=0.2, corr_err_f=0.0)
    assert gfi["score"] == 94.0
    assert gfi["w_norm_penalty"] == 0.0
    assert gfi["tvd_penalty"] == 6.0


def test_global_fidelity_index_missing_components_reweighted():
    """When numeric metrics are absent, categorical TVD is reweighted to 1.0."""
    gfi = compute_global_fidelity_index(w_norm_mean=None, tvd_mean=0.2, corr_err_f=None)
    # Scaled weight = 1.0, penalty = 1.0 * 0.2 * 100 = 20.0, score = 80.0
    assert gfi["score"] == 80.0
    assert gfi["is_partially_weighted"] is True
    assert gfi["tvd_penalty"] == 20.0


# ============================================================================
# 13. Frobenius Correlation Matrix Error
# ============================================================================


def test_frobenius_correlation_error_identical_is_zero():
    df = pd.DataFrame({
        "x": [1.0, 2.0, 3.0, 4.0, 5.0],
        "y": [2.0, 4.0, 5.0, 8.0, 10.0],
    })
    raw_frob, norm_frob, meta = compute_frobenius_correlation_error(df, df, ["x", "y"])
    assert raw_frob == pytest.approx(0.0, abs=1e-6)
    assert norm_frob == pytest.approx(0.0, abs=1e-6)


def test_frobenius_correlation_error_detected_on_correlation_inversion():
    """x and y have r=1.0 in real, and r=-1.0 in synthetic. Frobenius norm must reflect this."""
    df_real = pd.DataFrame({
        "x": [1.0, 2.0, 3.0, 4.0, 5.0],
        "y": [1.0, 2.0, 3.0, 4.0, 5.0],
    })
    df_synth = pd.DataFrame({
        "x": [1.0, 2.0, 3.0, 4.0, 5.0],
        "y": [5.0, 4.0, 3.0, 2.0, 1.0],
    })
    raw_frob, norm_frob, meta = compute_frobenius_correlation_error(df_real, df_synth, ["x", "y"])
    assert raw_frob > 1.5
    assert norm_frob > 0.5


def test_frobenius_correlation_error_handles_single_numeric_column():
    """p=1 numeric column cannot form a correlation matrix; must return None without error."""
    df = pd.DataFrame({"x": [1.0, 2.0, 3.0]})
    raw_frob, norm_frob, meta = compute_frobenius_correlation_error(df, df, ["x"])
    assert raw_frob is None
    assert norm_frob is None


# ============================================================================
# 14. Domain Integrity Rules & Histogram Bins
# ============================================================================


def test_domain_integrity_rules_detects_violations():
    real_df = pd.DataFrame({
        "age": [25, 40, 60],
        "duration": [120, 300, 450],
        "contact": ["cellular", "telephone", "cellular"],
    })
    # Synthetic contains invalid age (-5), negative duration (-10), and unknown contact type ('alien')
    synth_df = pd.DataFrame({
        "age": [-5, 40, 60],
        "duration": [-10, 300, 450],
        "contact": ["alien", "telephone", "cellular"],
    })
    res = evaluate_domain_integrity_rules(real_df, synth_df)
    assert res["total_rules"] == 3
    assert res["with_violations"] == 3
    assert res["passed"] == 0
    assert res["affected_records"] > 0


def test_histogram_bins_generation():
    r = np.array([10.0, 20.0, 30.0, 40.0, 50.0])
    s = np.array([15.0, 25.0, 35.0, 45.0, 55.0])
    bins = compute_histogram_bins(r, s, num_bins=10)
    assert len(bins["bin_centers"]) == 10
    assert len(bins["real_density"]) == 10
    assert len(bins["synthetic_density"]) == 10
    assert pytest.approx(sum(bins["real_density"]), abs=1e-3) == 1.0
    assert pytest.approx(sum(bins["synthetic_density"]), abs=1e-3) == 1.0


# ============================================================================
# 15. Module 1 UI Enhancement Fields & Formatter Tests
# ============================================================================


def test_module_1_ui_enhancements_data_structures():
    """Verify that all new metadata, boundaries, plain-language fields and dataclass values are populated."""
    from authenticity_gap.global_fidelity import get_validation_reliability_checks
    from authenticity_gap.web.services import _format_global_fidelity_dict

    real_df = pd.DataFrame({
        "age": [20.0, 30.0, 40.0, 50.0],
        "job": ["admin.", "technician", "management", "services"],
        "duration": [100.0, 200.0, 300.0, 400.0],
    })
    synth_df = pd.DataFrame({
        "age": [22.0, 32.0, 42.0, 52.0],
        "job": ["admin.", "technician", "management", "blue-collar"],
        "duration": [110.0, 210.0, 310.0, 410.0],
    })

    # 1. Numerical metric min/max bounds
    num_m = compute_numerical_fidelity(real_df["age"], synth_df["age"], "age")
    assert num_m.real_min == 20.0
    assert num_m.real_max == 50.0
    assert num_m.synthetic_min == 22.0
    assert num_m.synthetic_max == 52.0

    # 2. Domain integrity rules plain-language context
    rules_res = evaluate_domain_integrity_rules(real_df, synth_df)
    assert "rules" in rules_res
    for r in rules_res["rules"]:
        assert "condition_checked" in r and len(r["condition_checked"]) > 0
        assert "why_it_matters" in r and len(r["why_it_matters"]) > 0
        assert "eligible_records" in r
        assert "status_label" in r

    # 3. Validation and reliability plain-language explanations
    val_checks = get_validation_reliability_checks()
    assert len(val_checks) >= 5
    for vc in val_checks:
        assert "purpose" in vc and len(vc["purpose"]) > 0
        assert "what_it_establishes" in vc and len(vc["what_it_establishes"]) > 0
        assert "limitations" in vc and len(vc["limitations"]) > 0
        assert "evidence" in vc and len(vc["evidence"]) > 0

    # 4. Formatter creates executive_summary without requiring an unsupported GFI score
    rep = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False)
    rep_dict = _format_global_fidelity_dict(rep)

    assert "executive_summary" in rep_dict
    exec_summary = rep_dict["executive_summary"]
    assert "distributions_summary" in exec_summary
    assert "relationships_summary" in exec_summary
    assert "integrity_summary" in exec_summary
    assert "methodological_boundary" in exec_summary
    assert "Methodological Boundary:" in exec_summary["methodological_boundary"]
    assert "Module 2" in exec_summary["methodological_boundary"]

    # Verify association rows contain signed differences and plain-language metric metadata
    for a in rep_dict["association_metrics"]:
        assert "signed_difference" in a
        assert "metric_label" in a
        assert "status" in a



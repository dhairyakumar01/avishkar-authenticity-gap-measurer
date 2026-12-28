"""
Campaign A — Global Statistical Fidelity (Module 1) Adversarial Validation (A01-A16).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from authenticity_gap.global_fidelity import evaluate_global_fidelity
from tests.scientific_adversarial.fixtures import (
    make_bank_like_domain_pair,
    make_bimodal_pair,
    make_independent_pair,
    make_normal_mixed_pair,
)


def _gfi_parts(real_df: pd.DataFrame, synth_df: pd.DataFrame):
    rep = evaluate_global_fidelity(real_df, synth_df, random_state=42)
    gfi = rep.global_fidelity_index or {}
    cd = gfi.get("critical_defects") or {}
    return rep, gfi, cd


def test_A01_identical_distributions_high_similarity():
    """A01: Independent samples from identical mixed distribution yield high GFI & no critical defects."""
    r_df, s_df = make_normal_mixed_pair(n=800, seed_real=1, seed_synth=2)
    _, gfi, cd = _gfi_parts(r_df, s_df)
    assert gfi["score"] >= 85.0
    assert gfi["w_norm_mean"] < 0.15
    assert gfi["tvd_mean"] < 0.10
    assert gfi["corr_err_f"] < 0.10
    assert cd["has_critical_defects"] is False


def test_A02_mean_shift_monotonic_wasserstein_response():
    """A02: Increasing mean shift raises raw W monotonically; w_norm/GFI rise monotonically then saturate at 1 sigma."""
    r_df, s_base = make_normal_mixed_pair(n=500, seed_real=10, seed_synth=20)
    raw_w, w_vals, gfi_vals = [], [], []
    for delta in [0.0, 0.4, 0.8, 1.0, 3.0]:
        s_mod = s_base.copy()
        s_mod["x1"] = s_mod["x1"] + delta
        rep, gfi, cd = _gfi_parts(r_df, s_mod)
        raw_w.append(rep.numerical_metrics["x1"].wasserstein_distance)
        w_vals.append(gfi["w_norm_mean"])
        gfi_vals.append(gfi["score"])
    # Raw Wasserstein is strictly monotonic across all shifts
    assert raw_w[0] < raw_w[1] < raw_w[2] < raw_w[3] < raw_w[4]
    # Unsaturated regime (< 1 sigma): normalized W and GFI move strictly monotonically
    assert w_vals[0] < w_vals[1] < w_vals[2]
    assert gfi_vals[0] > gfi_vals[1] > gfi_vals[2]
    # Saturation boundary (>= 1 sigma): w_norm clips at 1.0, so composite GFI plateaus; critical flag warns
    assert w_vals[3] == w_vals[4]
    assert gfi_vals[3] == gfi_vals[4]
    assert cd["has_critical_defects"] is True


def test_A03_variance_shift_detected():
    """A03: Preserving mean while quadrupling variance increases Wasserstein distance."""
    rng = np.random.default_rng(3)
    r_df = pd.DataFrame({"x": rng.normal(0.0, 1.0, 600), "c": rng.choice(["A", "B"], 600)})
    s_same = pd.DataFrame({"x": rng.normal(0.0, 1.0, 600), "c": rng.choice(["A", "B"], 600)})
    s_wide = pd.DataFrame({"x": rng.normal(0.0, 4.0, 600), "c": rng.choice(["A", "B"], 600)})
    rep_same, _, _ = _gfi_parts(r_df, s_same)
    rep_wide, _, _ = _gfi_parts(r_df, s_wide)
    assert rep_wide.numerical_metrics["x"].wasserstein_distance > rep_same.numerical_metrics["x"].wasserstein_distance * 3.0


def test_A04_tail_distortion_detected():
    """A04: Preserving central 95% while corrupting upper 5% tail increases Wasserstein."""
    rng = np.random.default_rng(4)
    r_vals = rng.normal(0.0, 1.0, 600)
    s_clean = rng.normal(0.0, 1.0, 600)
    s_tail = s_clean.copy()
    s_tail[:30] = 25.0
    rep_clean, _, _ = _gfi_parts(pd.DataFrame({"x": r_vals}), pd.DataFrame({"x": s_clean}))
    rep_tail, _, _ = _gfi_parts(pd.DataFrame({"x": r_vals}), pd.DataFrame({"x": s_tail}))
    assert rep_tail.numerical_metrics["x"].wasserstein_distance > rep_clean.numerical_metrics["x"].wasserstein_distance + 0.5


def test_A05_multimodal_distortion_captured():
    """A05: Shifting only the second mode of a mixture increases Wasserstein vs unshifted mixture."""
    r_df, s_null = make_bimodal_pair(n=600, shift_second_mode=0.0)
    _, s_shift = make_bimodal_pair(n=600, shift_second_mode=6.0)
    rep_null, _, _ = _gfi_parts(r_df, s_null)
    rep_shift, _, _ = _gfi_parts(r_df, s_shift)
    assert rep_shift.numerical_metrics["x"].wasserstein_distance > rep_null.numerical_metrics["x"].wasserstein_distance + 1.5


def test_A06_categorical_probability_shift_tvd_matches_exact():
    """A06: TVD accurately tracks exact known categorical probability shift (~0.30)."""
    r_df = pd.DataFrame({"c": ["A"] * 500 + ["B"] * 300 + ["C"] * 200})
    s_df = pd.DataFrame({"c": ["A"] * 200 + ["B"] * 500 + ["C"] * 300})
    rep, _, _ = _gfi_parts(r_df, s_df)
    # Exact TVD = 0.5 * (|0.5-0.2| + |0.3-0.5| + |0.2-0.3|) = 0.5 * 0.6 = 0.30
    assert math.isclose(rep.categorical_metrics["c"].total_variation_distance, 0.30, abs_tol=1e-6)


def test_A07_category_disappearance_tracked():
    """A07: Removing category 'C' from synthetic records it in dropped_categories & TVD."""
    r_df = pd.DataFrame({"c": ["A"] * 400 + ["B"] * 400 + ["C"] * 200})
    s_df = pd.DataFrame({"c": ["A"] * 500 + ["B"] * 500})
    rep, _, cd = _gfi_parts(r_df, s_df)
    assert "C" in rep.categorical_metrics["c"].dropped_categories
    assert math.isclose(rep.categorical_metrics["c"].total_variation_distance, 0.20, abs_tol=1e-6)
    assert cd["has_critical_defects"] is True


def test_A08_category_introduction_novel_category_tracked():
    """A08: Synthetic-only category is detected in novel_categories with non-zero TVD."""
    r_df = pd.DataFrame({"c": ["A"] * 500 + ["B"] * 500})
    s_df = pd.DataFrame({"c": ["A"] * 450 + ["B"] * 450 + ["NOVEL"] * 100})
    rep, _, _ = _gfi_parts(r_df, s_df)
    assert "NOVEL" in rep.categorical_metrics["c"].novel_categories
    assert math.isclose(rep.categorical_metrics["c"].total_variation_distance, 0.10, abs_tol=1e-6)


def test_A09_correlation_destruction_detected():
    """A09: Permuting x2 preserves marginals but triggers large correlation error & critical flag."""
    r_df, s_df = make_normal_mixed_pair(n=600, seed_real=9, seed_synth=10)
    s_df = s_df.copy()
    s_df["x2"] = np.random.default_rng(999).permutation(s_df["x2"].to_numpy())
    _, gfi, cd = _gfi_parts(r_df, s_df)
    assert gfi["corr_err_f"] > 0.15
    assert cd["has_critical_defects"] is True


def test_A10_correlation_reversal_detected():
    """A10: Reversing relationship sign (+r -> -r) triggers severe Frobenius correlation error."""
    rng = np.random.default_rng(10)
    x = rng.normal(0.0, 1.0, 600)
    r_df = pd.DataFrame({"x": x, "y": x + rng.normal(0.0, 0.3, 600)})
    x2 = rng.normal(0.0, 1.0, 600)
    s_df = pd.DataFrame({"x": x2, "y": -x2 + rng.normal(0.0, 0.3, 600)})
    _, gfi, cd = _gfi_parts(r_df, s_df)
    assert gfi["corr_err_f"] > 0.50
    assert cd["has_critical_defects"] is True


def test_A11_nonlinear_relationship_documented_boundaries():
    """A11: Monotonic nonlinear relationship shift detected via Spearman; symmetric quadratic documented blind."""
    rng = np.random.default_rng(11)
    x = rng.normal(0.0, 1.0, 600)
    r_mono = pd.DataFrame({"x": x, "y": np.exp(x)})
    s_mono_broken = pd.DataFrame({"x": x, "y": np.random.default_rng(12).permutation(np.exp(x))})
    _, gfi_mono, _ = _gfi_parts(r_mono, s_mono_broken)
    assert gfi_mono["corr_err_f"] > 0.15

    r_quad = pd.DataFrame({"x": x, "y": x ** 2})
    s_quad_broken = pd.DataFrame({"x": x, "y": np.random.default_rng(13).permutation(x ** 2)})
    _, gfi_quad, _ = _gfi_parts(r_quad, s_quad_broken)
    # SD-04 known linear/monotonic limitation: Frobenius error stays low on symmetric y=x^2
    assert gfi_quad["corr_err_f"] < 0.10


def test_A12_independent_features_near_zero_association_error():
    """A12: Independent numerical & categorical features yield minimal correlation error."""
    r_df, s_df = make_independent_pair(n=600)
    _, gfi, cd = _gfi_parts(r_df, s_df)
    assert gfi["corr_err_f"] < 0.10
    assert cd["has_critical_defects"] is False


def test_A13_domain_rule_violations_flagged_separately():
    """A13: Negative synthetic durations violate domain rules & set has_critical_defects=True."""
    r_df, s_df = make_bank_like_domain_pair(n=300, inject_neg_duration=True)
    _, _, cd = _gfi_parts(r_df, s_df)
    assert cd["integrity_violations_count"] > 0
    assert cd["integrity_affected_records"] >= 30
    assert cd["reference_integrity_violations_count"] == 0
    assert cd["has_critical_defects"] is True


def test_A14_missing_value_shift_captured_without_silent_drop():
    """A14: Large missingness rate shift (0% -> 40%) is captured in max_missing_rate_diff & critical_defects."""
    r_df, s_df = make_normal_mixed_pair(n=400, seed_real=14, seed_synth=15)
    s_df = s_df.copy()
    s_df.loc[:159, "x3"] = np.nan
    _, gfi, cd = _gfi_parts(r_df, s_df)
    assert gfi["max_missing_rate_diff"] >= 0.35
    assert len(cd["missingness_shifts"]) >= 1
    assert cd["has_critical_defects"] is True


def test_A15_constant_columns_no_nan_or_crash():
    """A15: Constant numeric and categorical columns produce finite GFI with zero NaN errors."""
    r_df = pd.DataFrame({"cn": [42.0] * 100, "cc": ["ONLY"] * 100, "x": np.linspace(0, 1, 100)})
    s_df = pd.DataFrame({"cn": [42.0] * 100, "cc": ["ONLY"] * 100, "x": np.linspace(0, 1, 100)})
    _, gfi, _ = _gfi_parts(r_df, s_df)
    assert math.isfinite(gfi["score"])
    assert math.isclose(gfi["score"], 100.0, abs_tol=0.1)


def test_A16_numerical_edge_cases_extreme_scales_and_tiny_values():
    """A16: Very small magnitudes (1e-8) and large finite values (1e9) produce finite valid metrics."""
    rng = np.random.default_rng(16)
    r_df = pd.DataFrame({"tiny": rng.normal(0.0, 1e-8, 200), "huge": rng.normal(1e9, 1e7, 200)})
    s_df = pd.DataFrame({"tiny": rng.normal(0.0, 1e-8, 200), "huge": rng.normal(1e9, 1e7, 200)})
    _, gfi, _ = _gfi_parts(r_df, s_df)
    assert math.isfinite(gfi["score"])
    assert 0.0 <= gfi["score"] <= 100.0

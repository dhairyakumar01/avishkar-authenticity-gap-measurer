"""Regression tests and controlled calibration checks for P0/P1 scientific remediation."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from authenticity_gap.gap_quantification import (
    _asymptotic_if_corr_diff_p,
    _bh_adjust,
    _studentized_boot_corr_diff_p,
)
from authenticity_gap.global_fidelity import (
    compute_frobenius_correlation_error,
    compute_global_fidelity_index,
    evaluate_global_fidelity,
)
from authenticity_gap.local_gap import (
    SubgroupDefinition,
    SubgroupPredicate,
    evaluate_local_gaps,
    fit_discretization_schema,
)
from authenticity_gap.web import services


def _build_binary_subgroup_dfs(cases, N_ref: int = 20000, N_synth: int = 20000):
    """Build deterministic real/synthetic DataFrames with exact subgroup counts."""
    r_data = {}
    s_data = {}
    for col, n_r, n_s in cases:
        r_col = np.array(["other"] * N_ref, dtype=object)
        r_col[:n_r] = "target"
        s_col = np.array(["other"] * N_synth, dtype=object)
        s_col[:n_s] = "target"
        r_data[col] = r_col
        s_data[col] = s_col
    return pd.DataFrame(r_data), pd.DataFrame(s_data)


def test_m2_zero_synth_rare_and_common_subgroups_never_equivalent():
    cases = [
        ("rare_zero", 240, 0),       # p_ref=0.012 < delta=0.015, n_synth=0 -> MUST NOT be equivalent!
        ("rare_tiny", 240, 40),      # p_ref=0.012, p_synth=0.002, RR=0.167 -> underrepresented!
        ("common_zero", 2000, 0),    # p_ref=0.10, n_synth=0 -> missing!
        ("borderline", 1000, 740),   # p_ref=0.05, p_synth=0.037, |diff|=0.013 (CI spans) -> NOT equivalent
        ("truly_equiv", 5000, 4980), # p_ref=0.25, p_synth=0.249 -> equivalent!
    ]
    real_df, synth_df = _build_binary_subgroup_dfs(cases, N_ref=20000, N_synth=20000)
    schema = fit_discretization_schema(real_df, numerical_columns=[])
    cands = [
        SubgroupDefinition(
            subgroup_id=f"sg_{col}",
            predicates=(SubgroupPredicate(column=col, operator="==", value="target", description=f"{col} == 'target'"),),
            dimension=1,
            description=f"{col}=target",
        )
        for col, _, _ in cases
    ]
    rep = evaluate_local_gaps(
        real_reference_df=real_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=cands,
        equivalence_margin_delta=0.015,
        fdr_q_level=0.05,
    )
    by_id = {r.subgroup.subgroup_id: r for r in rep.subgroup_results}

    # Rare subgroup completely absent: NEVER statistically_supported_equivalence
    rz = by_id["sg_rare_zero"]
    assert rz.status == "statistically_supported_missing", (rz.status, rz.interpretation)
    assert "equivalence_withheld_zero_synthetic" in rz.flags

    # Rare subgroup severely collapsed (RR=0.167 <= 0.25): NEVER statistically_supported_equivalence
    rt = by_id["sg_rare_tiny"]
    assert rt.status == "statistically_supported_underrepresented", (rt.status, rt.interpretation)
    assert "abs_margin_smaller_than_relative_shift" in rt.flags

    # Common subgroup absent -> missing
    cz = by_id["sg_common_zero"]
    assert cz.status == "statistically_supported_missing"

    # Borderline subgroup where CI spans delta -> not equivalent
    bl = by_id["sg_borderline"]
    assert bl.status != "statistically_supported_equivalence"

    # Truly equivalent common subgroup -> confirmed equivalent
    eq = by_id["sg_truly_equiv"]
    assert eq.status == "statistically_supported_equivalence", (eq.status, eq.interpretation)


def test_m3_large_n_isolated_correlation_defect_passes_bh_105_pairs():
    rng = np.random.default_rng(42)
    n = 15000
    x = rng.normal(size=n)
    y_r = 0.7 * x + math.sqrt(1 - 0.7 ** 2) * rng.normal(size=n)
    y_s = 0.2 * x + math.sqrt(1 - 0.2 ** 2) * rng.normal(size=n)

    p_asymp = _asymptotic_if_corr_diff_p(pd.Series(x), pd.Series(y_r), pd.Series(x), pd.Series(y_s))
    p_dispatch = _studentized_boot_corr_diff_p(pd.Series(x), pd.Series(y_r), pd.Series(x), pd.Series(y_s))
    assert p_asymp is not None and p_dispatch is not None
    assert p_asymp == p_dispatch  # Large N routes to asymptotic IF z-test
    assert p_asymp < 1e-6  # Uncapped continuous resolution (old cap was 1/200 = 0.005!)

    # Single isolated defect among m=105 pairs MUST pass BH q < 0.05
    p_family = [p_dispatch] + [0.5] * 104
    q_family = _bh_adjust(p_family, family_size=105)
    assert q_family[0] is not None and q_family[0] < 0.05, q_family[0]


def test_m3_large_n_if_test_type_i_error_across_distributions():
    """Controlled H0 calibration across normal, skewed, heavy-tailed (t_5), r=0, and r=0.85."""
    rng = np.random.default_rng(2026)
    n = 5000
    trials = 40
    regimes = ["normal_r0", "normal_r85", "skewed_exp", "heavy_t5"]
    for regime in regimes:
        rejects = 0
        for _ in range(trials):
            if regime == "normal_r0":
                xr, yr = rng.normal(size=n), rng.normal(size=n)
                xs, ys = rng.normal(size=n), rng.normal(size=n)
            elif regime == "normal_r85":
                zr, zs = rng.normal(size=n), rng.normal(size=n)
                xr, xs = zr, zs
                yr = 0.85 * zr + math.sqrt(1 - 0.85 ** 2) * rng.normal(size=n)
                ys = 0.85 * zs + math.sqrt(1 - 0.85 ** 2) * rng.normal(size=n)
            elif regime == "skewed_exp":
                xr, xs = rng.exponential(size=n), rng.exponential(size=n)
                yr = 0.5 * xr + rng.exponential(size=n)
                ys = 0.5 * xs + rng.exponential(size=n)
            else:  # heavy_t5 (finite 4th moment)
                xr, xs = rng.standard_t(df=5, size=n), rng.standard_t(df=5, size=n)
                yr = 0.6 * xr + rng.standard_t(df=5, size=n)
                ys = 0.6 * xs + rng.standard_t(df=5, size=n)
            p = _studentized_boot_corr_diff_p(pd.Series(xr), pd.Series(yr), pd.Series(xs), pd.Series(ys))
            assert p is not None and 0.0 <= p <= 1.0
            if p < 0.05:
                rejects += 1
        fpr = rejects / trials
        # Generous MC band for 40 trials around nominal 0.05 (prevents flaky CI while catching gross inflation)
        assert fpr <= 0.175, f"Inflated FPR={fpr:.3f} on regime={regime}"


def test_gfi_formula_metadata_matches_exact_implementation():
    # Complete correlation flip (+1 -> -1) must map exactly to 1.0 (not 2.0)
    r_df = pd.DataFrame({"a": [1.0, 2.0, 3.0, 4.0], "b": [1.0, 2.0, 3.0, 4.0]})
    s_df = pd.DataFrame({"a": [1.0, 2.0, 3.0, 4.0], "b": [4.0, 3.0, 2.0, 1.0]})
    raw_f, norm_f, _ = compute_frobenius_correlation_error(r_df, s_df, ["a", "b"])
    assert math.isclose(norm_f, 1.0, rel_tol=1e-9)
    assert math.isclose(raw_f, 2.0 * math.sqrt(2.0), rel_tol=1e-9)

    gfi = compute_global_fidelity_index(w_norm_mean=0.10, tvd_mean=0.20, corr_err_f=0.30)
    expected = round(100.0 * (1.0 - (0.4 * 0.10 + 0.3 * 0.20 + 0.3 * 0.30)), 1)
    assert gfi["score"] == expected
    assert "AssocErr" in gfi["formula"]
    assert "CatAssocErr" in gfi["formula"]
    assert "normalization_notes" in gfi

    # Full report exposes numeric_corr_err_f, cat_assoc_err, and combined_assoc_err consistently
    rng = np.random.default_rng(7)
    n = 120
    real = pd.DataFrame({
        "n1": rng.normal(size=n),
        "n2": rng.normal(size=n),
        "c1": rng.choice(["a", "b"], size=n),
        "c2": rng.choice(["x", "y"], size=n),
    })
    synth = real.sample(n=n, replace=True, random_state=3).reset_index(drop=True)
    rep = evaluate_global_fidelity(real, synth)
    g = rep.global_fidelity_index
    assert g["combined_assoc_err"] is not None
    assert math.isclose(g["combined_assoc_err"], 0.5 * g["num_corr_err_f"] + 0.5 * g["cat_assoc_err"], abs_tol=1e-3)


def test_m4_promotes_size_matched_headline_and_preserves_unadjusted():
    rng = np.random.default_rng(99)
    n = 240
    x1 = rng.normal(size=n)
    x2 = rng.normal(size=n)
    prob = 1.0 / (1.0 + np.exp(-(1.2 * x1 - 0.8 * x2)))
    y = np.where(rng.uniform(size=n) < prob, "yes", "no")
    real = pd.DataFrame({"x1": x1, "x2": x2, "grp": rng.choice(["A", "B"], size=n), "target": y})
    synth = real.sample(n=n, replace=True, random_state=100).reset_index(drop=True)
    synth["x1"] = synth["x1"] + rng.normal(0, 0.15, size=n)

    out = services._run_utility_evaluation(real, synth, target_column="target", positive_label="yes")
    assert out["status"] == "completed", out
    # Equal-size upload => real_train = 192 (80%), synth = 240 (100%) => MUST headline size_matched (192 vs 192)
    assert out["comparison_basis"] == "size_matched"
    assert out["trtr_baseline"]["training_samples"] == 192
    assert out["tstr_synthetic"]["training_samples"] == 192
    assert out["unadjusted_comparison"] is not None
    assert out["unadjusted_comparison"]["trtr_baseline"]["training_samples"] == 192
    assert out["unadjusted_comparison"]["tstr_synthetic"]["training_samples"] == 240
    assert "Single held-out split" in out["uncertainty_note"]

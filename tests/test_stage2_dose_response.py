"""Phase 9 Stage 2 automated calibration & dose-response regression tests.

Verifies scientific trends and invariants (not brittle exact decimals) across:
- Real-vs-real baseline behavior and seed reproducibility
- Numerical distribution shift dose response
- Categorical proportion shift dose response & dropped-category detection
- Relationship degradation (numeric and categorical, identical marginals)
- Local subgroup underrepresentation detection & false-positive restraint
- Missingness shift detection
- Domain integrity violation scaling & non-Bank false-positive protection
- Multiple simultaneous defects (non-masking verification)
- Undefined metrics, small sample behavior, score bounds, and no fabricated fallbacks
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from authenticity_gap.gap_quantification import quantify_authenticity_gaps
from authenticity_gap.global_fidelity import (
    compute_global_fidelity_index,
    evaluate_domain_integrity_rules,
    evaluate_global_fidelity,
)
from authenticity_gap.local_gap import (
    evaluate_local_gaps,
    fit_discretization_schema,
    mine_candidate_subgroups,
)


def _make_base_pair(seed: int = 42, n: int = 600):
    rng = np.random.default_rng(seed)
    job = rng.choice(["admin", "blue-collar", "tech", "student"], size=n, p=[0.30, 0.35, 0.25, 0.10])
    marital = rng.choice(["married", "single"], size=n, p=[0.55, 0.45])
    # Strong cat-cat relationship: channel depends on season
    season = rng.choice(["spring", "winter"], size=n, p=[0.5, 0.5])
    channel = np.where(season == "spring", rng.choice(["cell", "tel"], size=n, p=[0.85, 0.15]), rng.choice(["cell", "tel"], size=n, p=[0.15, 0.85]))
    x1 = rng.normal(40.0, 10.0, size=n)
    x2 = 0.8 * x1 + rng.normal(0.0, 5.0, size=n)
    df_real = pd.DataFrame({
        "x1": x1,
        "x2": x2,
        "job": job,
        "marital": marital,
        "season": season,
        "channel": channel,
    })
    return df_real


def test_baseline_identical_and_seed_reproducibility():
    df = _make_base_pair(seed=10, n=400)
    gf_same = evaluate_global_fidelity(df, df, equalize_sample_size=False, domain="General")
    assert gf_same.global_fidelity_index["score"] == 100.0
    assert gf_same.summary_statistics["mean_categorical_tvd"] == 0.0
    assert gf_same.summary_statistics["mean_numerical_normalized_wasserstein_distance"] == 0.0

    # Seed reproducibility when equalizing unequal sizes
    sub = df.iloc[:250].reset_index(drop=True)
    r1 = evaluate_global_fidelity(df, sub, equalize_sample_size=True, random_state=77, domain="General")
    r2 = evaluate_global_fidelity(df, sub, equalize_sample_size=True, random_state=77, domain="General")
    assert r1.global_fidelity_index["score"] == r2.global_fidelity_index["score"]
    assert r1.summary_statistics["mean_numerical_normalized_wasserstein_distance"] == r2.summary_statistics["mean_numerical_normalized_wasserstein_distance"]


def test_exp1_numeric_shift_dose_response():
    real_df = _make_base_pair(seed=1, n=600)
    scores, w_norms = [], []
    for shift in (0.0, 5.0, 10.0, 20.0):
        synth_df = real_df.copy()
        synth_df["x1"] = synth_df["x1"] + shift
        gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
        scores.append(gf.global_fidelity_index["score"])
        w_norms.append(gf.numerical_metrics["x1"].normalized_wasserstein_distance)

    assert w_norms[0] == 0.0
    assert w_norms[0] < w_norms[1] < w_norms[2] <= w_norms[3]
    assert scores[0] > scores[1] > scores[2] >= scores[3]


def test_exp2_categorical_proportion_shift_dose_response():
    real_df = _make_base_pair(seed=2, n=600)
    rng = np.random.default_rng(2)
    tvds, scores = [], []
    for frac in (0.0, 0.25, 0.50, 1.0):
        synth_df = real_df.copy()
        idx = synth_df.index[synth_df["job"] == "blue-collar"].to_numpy()
        k = int(round(len(idx) * frac))
        if k > 0:
            synth_df.loc[rng.choice(idx, size=k, replace=False), "job"] = "admin"
        gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
        tvds.append(gf.categorical_metrics["job"].total_variation_distance)
        scores.append(gf.global_fidelity_index["score"])
        if frac == 1.0:
            assert "blue-collar" in gf.categorical_metrics["job"].dropped_categories

    assert tvds[0] == 0.0
    assert tvds[0] < tvds[1] < tvds[2] < tvds[3]
    assert scores[0] > scores[1] > scores[2] > scores[3]


def test_exp3_relationship_degradation_preserves_marginals():
    real_df = _make_base_pair(seed=3, n=800)
    rng = np.random.default_rng(3)
    assoc_errs, scores = [], []
    for frac in (0.0, 0.5, 1.0):
        synth_df = real_df.copy()
        if frac > 0:
            n_perm = int(round(len(synth_df) * frac))
            idx = rng.choice(len(synth_df), size=n_perm, replace=False)
            vals = synth_df.loc[idx, "season"].to_numpy().copy()
            synth_df.loc[idx, "season"] = rng.permutation(vals)
        gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
        assert gf.summary_statistics["mean_categorical_tvd"] == 0.0
        assoc_errs.append(gf.summary_statistics["categorical_association_error"])
        scores.append(gf.global_fidelity_index["score"])

    assert assoc_errs[0] == 0.0
    assert assoc_errs[0] < assoc_errs[1] < assoc_errs[2]
    assert scores[0] > scores[1] > scores[2]


def test_exp4_local_subgroup_underrepresentation_dose_response():
    train_df = _make_base_pair(seed=40, n=1200)
    real_df = _make_base_pair(seed=41, n=800)
    schema = fit_discretization_schema(train_df)
    cands = mine_candidate_subgroups(train_df, schema, max_dimension=2, min_training_support=30)

    def _find_target(lg):
        return next(
            r for r in lg.subgroup_results
            if r.subgroup.dimension == 2 and "blue-collar" in r.subgroup.description and "single" in r.subgroup.description
        )

    # Full intact copy: not flagged
    lg_full = evaluate_local_gaps(real_df, real_df.copy(), schema, cands)
    t_full = _find_target(lg_full)
    assert t_full.status not in ("statistically_supported_missing", "statistically_supported_underrepresented")

    # Complete deletion: detected as statistically supported missing
    synth_del = real_df[~((real_df["job"] == "blue-collar") & (real_df["marital"] == "single"))].reset_index(drop=True)
    lg_del = evaluate_local_gaps(real_df, synth_del, schema, cands)
    t_del = _find_target(lg_del)
    assert t_del.status == "statistically_supported_missing"


def test_exp5_missingness_shift_dose_response():
    real_df = _make_base_pair(seed=5, n=500)
    rng = np.random.default_rng(5)
    diffs = []
    for frac in (0.0, 0.05, 0.25, 0.50):
        synth_df = real_df.copy()
        k = int(round(len(synth_df) * frac))
        if k > 0:
            synth_df.loc[rng.choice(len(synth_df), size=k, replace=False), "x1"] = np.nan
        gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
        diffs.append(gf.summary_statistics["max_missing_rate_diff"])
        if frac >= 0.05:
            assert any(f.get("category") == "missingness" for f in gf.key_findings)
        else:
            assert not any(f.get("category") == "missingness" for f in gf.key_findings)

    assert diffs[0] == 0.0
    assert diffs[0] < diffs[1] < diffs[2] < diffs[3]


def test_exp6_integrity_violations_scale_and_domain_gated():
    n = 200
    real_df = pd.DataFrame({
        "age": np.linspace(20, 60, n),
        "duration": np.linspace(30, 500, n),
        "contact": ["cellular"] * n,
    })
    prev_viols = -1
    for k in (0, 10, 30):
        synth_df = real_df.copy()
        if k > 0:
            synth_df.loc[:k - 1, "duration"] = -5
        ir = evaluate_domain_integrity_rules(real_df, synth_df, domain="Banking")
        assert ir["affected_records"] == k
        assert ir["affected_records"] > prev_viols
        prev_viols = ir["affected_records"]

    # Non-Banking domain must not fire Bank-specific duration rule
    bad_nonbank = real_df.copy()
    bad_nonbank["duration"] = -5
    ir_hc = evaluate_domain_integrity_rules(bad_nonbank, bad_nonbank, domain="Healthcare")
    assert all(r["rule"] != "Duration > 0" for r in ir_hc["rules"])


def test_exp7_simultaneous_defects_all_independently_detected():
    train_df = _make_base_pair(seed=70, n=1200)
    real_df = _make_base_pair(seed=71, n=800)
    real_df["duration"] = 120.0
    train_df["duration"] = 120.0
    rng = np.random.default_rng(71)

    synth_df = real_df.copy()
    synth_df["x1"] = synth_df["x1"] + 15.0  # marginal
    synth_df["season"] = rng.permutation(synth_df["season"].to_numpy())  # joint
    synth_df = synth_df[~((synth_df["job"] == "blue-collar") & (synth_df["marital"] == "single"))].reset_index(drop=True)  # local
    synth_df.loc[:29, "duration"] = -10.0  # integrity

    gf_base = evaluate_global_fidelity(real_df, real_df.copy(), equalize_sample_size=True, domain="Banking")
    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=True, domain="Banking")
    schema = fit_discretization_schema(train_df)
    cands = mine_candidate_subgroups(train_df, schema, max_dimension=2, min_training_support=30)
    lg = evaluate_local_gaps(real_df, synth_df, schema, cands)

    season_channel_diff = next(
        m.absolute_difference
        for m in gf.association_metrics
        if m.metric_type == "cramers_v" and {m.column_a, m.column_b} == {"season", "channel"}
    )
    assert gf.numerical_metrics["x1"].normalized_wasserstein_distance > 0.5
    assert season_channel_diff is not None and season_channel_diff > 0.4
    assert gf.summary_statistics["categorical_association_error"] > gf_base.summary_statistics["categorical_association_error"] + 0.10
    assert lg.summary_table["statistically_supported_missing"] >= 1
    assert gf.domain_integrity["with_violations"] >= 1
    assert gf.global_fidelity_index["score"] < 90.0


def test_undefined_metrics_small_samples_and_no_fake_fallbacks():
    gfi_unavail = compute_global_fidelity_index(None, None, None)
    assert gfi_unavail["score"] is None
    assert gfi_unavail["status"] == "unavailable"

    # Small sample empty/degenerate Module 3 returns clean empty state without fabricated chart values
    empty = pd.DataFrame()
    gq_empty = quantify_authenticity_gaps(empty, empty, {}, {}, "General", "s")
    assert gq_empty["findings"] == []
    assert gq_empty["audit_summary"]["gaps_identified"] == 0

    # All-NaN numeric feature must never emit fake [25,25,25,25] / [30,22,20,28]
    nan_df = pd.DataFrame({"x": [np.nan] * 20})
    gq_nan = quantify_authenticity_gaps(
        nan_df,
        nan_df,
        global_fidelity={"numerical_metrics": {"x": {"column": "x", "wasserstein_distance": 1.0, "normalized_wasserstein_distance": 0.5}}},
        domain="General",
    )
    assert all(f["chart_data"]["real_percentages"] == [] for f in gq_nan["findings"])
    assert math.isfinite(float(gq_nan["execution_time_display"].split()[0]))


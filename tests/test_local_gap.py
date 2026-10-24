"""
Unit and integration test suite for Module D: Local Authenticity Gap Detection.
"""

import math
import numpy as np
import pandas as pd
import pytest

from authenticity_gap.data_preparation import load_dataset
from authenticity_gap.local_gap import (
    DiscretizationError,
    DiscretizationSchema,
    EvaluationError,
    LocalGapReport,
    SubgroupDefinition,
    SubgroupPredicate,
    adjust_p_values_bh,
    adjust_p_values_by,
    calculate_wald_log_rr_se,
    compute_newcombe_tost_p,
    evaluate_local_gaps,
    fit_discretization_schema,
    mine_candidate_subgroups,
    newcombe_hybrid_score_interval,
    run_calibration_resampling_diagnostic,
    wilson_score_interval,
)


@pytest.fixture
def synthetic_toy_data():
    """Deterministic synthetic test fixture with controlled subgroups."""
    rng = np.random.default_rng(42)
    n = 1000

    job_choices = ["admin.", "technician", "blue-collar", "retired", "student"]
    jobs = rng.choice(job_choices, size=n, p=[0.3, 0.25, 0.25, 0.12, 0.08])

    marital_choices = ["married", "single", "divorced"]
    marital = rng.choice(marital_choices, size=n, p=[0.6, 0.3, 0.1])

    housing_choices = ["yes", "no"]
    housing = rng.choice(housing_choices, size=n, p=[0.55, 0.45])

    # pdays: 80% sentinel -1, 20% positive continuous
    is_sentinel = rng.random(size=n) < 0.80
    pdays = np.where(is_sentinel, -1, rng.integers(1, 400, size=n))

    age = rng.integers(18, 75, size=n)
    balance = rng.normal(1500, 800, size=n)

    df = pd.DataFrame({
        "age": age,
        "job": jobs,
        "marital": marital,
        "housing": housing,
        "balance": balance,
        "pdays": pdays,
    })
    return df


def test_wilson_score_interval_properties():
    """Verify Wilson score interval bounds and nominal properties."""
    # Near zero boundary
    low, high = wilson_score_interval(0, 1000, alpha=0.05)
    assert low == 0.0
    assert 0.0 < high < 0.01

    # Symmetric midpoint
    low_m, high_m = wilson_score_interval(500, 1000, alpha=0.05)
    assert 0.46 < low_m < 0.50
    assert 0.50 < high_m < 0.54
    assert abs((low_m + high_m) / 2.0 - 0.5) < 1e-4


def test_newcombe_hybrid_score_interval_asymmetry():
    """Verify Newcombe hybrid score interval with asymmetric sample sizes."""
    # 9,043 reference with 1,000 positive vs 500 synthetic with 50 positive
    low, high = newcombe_hybrid_score_interval(
        n_synth=50, N_synth=500, n_ref=1000, N_ref=9043, confidence_level=0.90
    )
    diff = (50 / 500) - (1000 / 9043)
    assert low < diff < high
    assert -1.0 <= low <= 1.0
    assert -1.0 <= high <= 1.0


def test_wald_log_rr_formula_and_zero_suppression():
    """Verify standard error of ln(RR) and suppression on zero counts."""
    # Verified against manual calculation:
    # n_s = 20, N_s = 500 (p_s = 0.04) -> (1 - 0.04) / 20 = 0.048
    # n_r = 100, N_r = 1000 (p_r = 0.10) -> (1 - 0.10) / 100 = 0.009
    # SE = sqrt(0.048 + 0.009) = sqrt(0.057) ≈ 0.2387467
    se = calculate_wald_log_rr_se(n_synth=20, N_synth=500, n_ref=100, N_ref=1000)
    assert se is not None
    assert abs(se - math.sqrt(0.057)) < 1e-6

    # Zero count suppression
    assert calculate_wald_log_rr_se(n_synth=0, N_synth=500, n_ref=100, N_ref=1000) is None
    assert calculate_wald_log_rr_se(n_synth=20, N_synth=500, n_ref=0, N_ref=1000) is None


def test_p_value_adjustments_bh_and_by():
    """Verify Benjamini-Hochberg and Benjamini-Yekutieli adjustments."""
    raw_p = [0.001, 0.01, 0.04, 0.20, 0.80]
    adj_bh = adjust_p_values_bh(raw_p)
    adj_by = adjust_p_values_by(raw_p)

    assert len(adj_bh) == 5
    # Monotonicity check
    assert adj_bh[0] <= adj_bh[1] <= adj_bh[2] <= adj_bh[3] <= adj_bh[4]
    # BY must be >= BH
    for b_val, y_val in zip(adj_bh, adj_by):
        assert y_val >= b_val


def test_fit_discretization_schema_sentinel_isolation(synthetic_toy_data):
    """Verify that domain sentinels (e.g. pdays = -1) are segregated into distinct discrete bins."""
    schema = fit_discretization_schema(
        synthetic_toy_data,
        numerical_columns=["pdays", "age"],
        sentinel_rules={"pdays": [-1]},
        num_quantiles=4,
    )
    transformed = schema.transform(synthetic_toy_data)

    assert "pdays_binned" in transformed.columns
    # Check that sentinel -1 is mapped to 'sentinel_-1'
    sentinel_rows = synthetic_toy_data["pdays"] == -1
    assert (transformed.loc[sentinel_rows, "pdays_binned"] == "sentinel_-1").all()

    # Check non-sentinel values are mapped to quantile bins
    non_sentinel_rows = synthetic_toy_data["pdays"] > 0
    assert (transformed.loc[non_sentinel_rows, "pdays_binned"] != "sentinel_-1").all()


def test_discretization_schema_out_of_bounds_handling(synthetic_toy_data):
    """Verify open-ended bins handle values outside training range without error."""
    schema = fit_discretization_schema(synthetic_toy_data, num_quantiles=4)

    # Test dataset with extreme unseen out-of-bounds values
    extreme_df = pd.DataFrame({
        "age": [105, -5],
        "job": ["retired", "student"],
        "marital": ["married", "single"],
        "housing": ["no", "yes"],
        "balance": [999999, -50000],
        "pdays": [2500, -1],
    })

    transformed = schema.transform(extreme_df)
    assert not transformed["age_binned"].isna().any()
    assert not transformed["balance_binned"].isna().any()


def test_mine_candidate_subgroups_support_filtering(synthetic_toy_data):
    """Verify candidate mining filters by training support threshold."""
    schema = fit_discretization_schema(synthetic_toy_data)
    candidates = mine_candidate_subgroups(
        synthetic_toy_data, schema, max_dimension=2, min_training_support=50
    )

    assert len(candidates) > 0
    for cand in candidates:
        assert cand.training_count >= 50
        assert cand.dimension in (1, 2)


def test_controlled_knockout_subgroup_detection(synthetic_toy_data):
    """
    Controlled Experiment: Intentionally knock out a known subgroup in synthetic copy.
    Verify that Module D identifies this subgroup as statistically_supported_missing.
    """
    schema = fit_discretization_schema(synthetic_toy_data)
    candidates = mine_candidate_subgroups(
        synthetic_toy_data, schema, max_dimension=2, min_training_support=30
    )

    # Target subgroup: job == 'retired' & housing == 'no'
    target_cands = [
        c for c in candidates if "retired" in c.description and "housing" in c.description
    ]
    assert len(target_cands) > 0
    knockout_cand = target_cands[0]

    # Create synthetic copy where knockout_cand is 100% eliminated
    ref_df = synthetic_toy_data.copy()
    transformed_synth = schema.transform(synthetic_toy_data)
    mask = knockout_cand.matches(transformed_synth)

    # Delete all matching rows from synthetic copy
    synth_df = synthetic_toy_data[~mask].copy()

    # Evaluate
    report = evaluate_local_gaps(
        real_reference_df=ref_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=[knockout_cand],
        min_infer_support=20,
    )

    res = report.subgroup_results[0]
    assert res.synthetic_count == 0
    assert res.reference_count > 0
    assert res.status == "statistically_supported_missing"
    assert res.gap_hypothesis_rejected is True
    assert res.tost_hypothesis_rejected is False


def test_controlled_underrepresentation_subgroup_detection(synthetic_toy_data):
    """
    Controlled Experiment: Downsample a subgroup by 85% in synthetic copy.
    Verify detection as statistically_supported_underrepresented.
    """
    schema = fit_discretization_schema(synthetic_toy_data)
    candidates = mine_candidate_subgroups(
        synthetic_toy_data, schema, max_dimension=1, min_training_support=50
    )

    target_cand = [c for c in candidates if "job = blue-collar" in c.description][0]

    ref_df = synthetic_toy_data.copy()
    transformed_synth = schema.transform(synthetic_toy_data)
    mask = target_cand.matches(transformed_synth)

    # Downsample blue-collar in synthetic copy to only 15% of its rows
    matching_idx = synthetic_toy_data[mask].index
    keep_count = max(2, int(len(matching_idx) * 0.15))
    drop_idx = matching_idx[keep_count:]
    synth_df = synthetic_toy_data.drop(index=drop_idx).copy()

    report = evaluate_local_gaps(
        real_reference_df=ref_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=[target_cand],
        min_infer_support=30,
        relative_ratio_lower=0.50,
    )

    res = report.subgroup_results[0]
    assert res.status == "statistically_supported_underrepresented"
    assert res.relative_representation_ratio is not None
    assert res.relative_representation_ratio < 0.50
    assert res.gap_hypothesis_rejected is True


def test_negative_control_identical_data_deterministic_check(synthetic_toy_data):
    """
    Negative Control: Identical DataFrame versus exact copy (software sanity check).
    Asserts zero gaps flagged and diff == 0.
    """
    schema = fit_discretization_schema(synthetic_toy_data)
    candidates = mine_candidate_subgroups(
        synthetic_toy_data, schema, max_dimension=1, min_training_support=50
    )

    report = evaluate_local_gaps(
        real_reference_df=synthetic_toy_data,
        synthetic_df=synthetic_toy_data.copy(),
        schema=schema,
        candidate_subgroups=candidates,
    )

    assert len(report.missing_subgroups) == 0
    assert len(report.underrepresented_subgroups) == 0
    assert len(report.overrepresented_subgroups) == 0
    for r in report.subgroup_results:
        assert r.absolute_difference == 0.0
        assert r.gap_hypothesis_rejected is False


def test_input_dataframe_immutability(synthetic_toy_data):
    """Verify that evaluate_local_gaps does not modify input DataFrames in place."""
    schema = fit_discretization_schema(synthetic_toy_data)
    candidates = mine_candidate_subgroups(
        synthetic_toy_data, schema, max_dimension=1, min_training_support=50
    )

    ref_copy = synthetic_toy_data.copy()
    synth_copy = synthetic_toy_data.copy()

    _ = evaluate_local_gaps(
        real_reference_df=ref_copy,
        synthetic_df=synth_copy,
        schema=schema,
        candidate_subgroups=candidates,
    )

    pd.testing.assert_frame_equal(ref_copy, synthetic_toy_data)
    pd.testing.assert_frame_equal(synth_copy, synthetic_toy_data)


def test_support_tiers_and_zero_reference_novelty():
    """Verify classification across support tiers and zero-reference novelty."""
    # Construct tiny test datasets testing each tier
    ref_df = pd.DataFrame({
        "cat": ["A"] * 50 + ["B"] * 20 + ["C"] * 5 + ["D"] * 0,
        "num": [10] * 75,
    })
    synth_df = pd.DataFrame({
        "cat": ["A"] * 40 + ["B"] * 25 + ["C"] * 0 + ["D"] * 15,
        "num": [10] * 80,
    })

    schema = fit_discretization_schema(ref_df, num_quantiles=2)

    cand_a = SubgroupDefinition("A", (SubgroupPredicate("cat", "==", "A", ""),), 1, "A")
    cand_b = SubgroupDefinition("B", (SubgroupPredicate("cat", "==", "B", ""),), 1, "B")
    cand_c = SubgroupDefinition("C", (SubgroupPredicate("cat", "==", "C", ""),), 1, "C")
    cand_d = SubgroupDefinition("D", (SubgroupPredicate("cat", "==", "D", ""),), 1, "D")

    report = evaluate_local_gaps(
        real_reference_df=ref_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=[cand_a, cand_b, cand_c, cand_d],
        min_desc_support=10,
        min_infer_support=30,
        min_novel_desc_support=5,
        min_novel_infer_support=10,
    )

    res_map = {r.subgroup.subgroup_id: r for r in report.subgroup_results}

    # Cand A: n_ref = 50 >= 30 -> Tier A3 Inferential
    assert res_map["A"].support_tier == "tier_a3_inferential"

    # Cand B: n_ref = 20 (10 <= n < 30) -> Tier A2 Descriptive
    assert res_map["B"].support_tier == "tier_a2_descriptive"
    assert res_map["B"].status == "descriptive_reporting_only"

    # Cand C: n_ref = 5 < 10 -> Tier A1 Unsupported
    assert res_map["C"].support_tier == "tier_a1_unsupported"
    assert res_map["C"].status == "unsupported_sample_size"

    # Cand D: n_ref = 0, n_synth = 15 >= 10 -> Tier B3 Inferential Novelty
    assert res_map["D"].stream == "stream_b_zero_reference"
    assert res_map["D"].support_tier == "tier_b3_inferential_novel"
    assert res_map["D"].status == "statistically_supported_novel"


def test_calibration_resampling_diagnostic(synthetic_toy_data):
    """Verify that repeated calibration diagnostic executes and returns expected structure."""
    schema = fit_discretization_schema(synthetic_toy_data)
    candidates = mine_candidate_subgroups(
        synthetic_toy_data, schema, max_dimension=1, min_training_support=50
    )

    diag = run_calibration_resampling_diagnostic(
        holdout_df=synthetic_toy_data,
        schema=schema,
        candidate_subgroups=candidates,
        num_iterations=5,  # fast test
        matched_sample_size=300,
        fdr_q_level=0.05,
    )

    assert diag.num_resample_iterations == 5
    assert diag.num_hypotheses_per_iteration == len(candidates)
    assert diag.mean_discoveries >= 0.0
    assert 0.0 <= diag.empirical_max_abs_diff <= 1.0


def test_compute_newcombe_tost_p_exact_parity():
    """Verify that compute_newcombe_tost_p has 100% mathematical parity with 90% Newcombe CI inclusion."""
    rng = np.random.default_rng(42)
    deltas = [0.015, 0.02, 0.05, 0.10]

    for delta in deltas:
        for _ in range(25):
            N_synth = int(rng.integers(300, 1000))
            N_ref = int(rng.integers(3000, 10000))
            p_ref = float(rng.uniform(0.05, 0.40))
            # Test cases both close to null and near boundaries
            diff = float(rng.uniform(-delta * 1.5, delta * 1.5))
            p_synth = max(0.01, min(0.99, p_ref + diff))

            n_synth = int(round(p_synth * N_synth))
            n_ref = int(round(p_ref * N_ref))

            p_tost = compute_newcombe_tost_p(n_synth, N_synth, n_ref, N_ref, delta=delta)
            low_90, up_90 = newcombe_hybrid_score_interval(
                n_synth, N_synth, n_ref, N_ref, confidence_level=0.90
            )
            inside_90 = (-delta < low_90) and (up_90 < delta)
            rejected_tost = p_tost < 0.05

            assert rejected_tost == inside_90, (
                f"Mismatch for delta={delta}: p_tost={p_tost}, "
                f"90% CI=[{low_90:.5f}, {up_90:.5f}], inside={inside_90}, rejected={rejected_tost}"
            )

    # Edge cases
    assert compute_newcombe_tost_p(10, 100, 10, 100, delta=0.0) == 1.0
    assert compute_newcombe_tost_p(50, 100, 10, 100, delta=0.05) == 1.0
    assert compute_newcombe_tost_p(0, 0, 10, 100, delta=0.05) == 1.0


def test_separate_multiplicity_families():
    """Verify that Stream A (confirmatory) and Stream B (exploratory) candidates are adjusted separately."""
    ref_df = pd.DataFrame({
        "job": ["admin."] * 50 + ["technician"] * 50 + ["blue-collar"] * 50,
        "marital": ["married"] * 150,
    })
    synth_df = pd.DataFrame({
        "job": ["admin."] * 20 + ["technician"] * 20 + ["novel_role"] * 20,
        "marital": ["married"] * 60,
    })

    schema = DiscretizationSchema(
        numerical_columns=[],
        bin_edges={},
        bin_labels={},
        sentinel_values={},
        categorical_levels={"job": ["admin.", "technician", "blue-collar", "novel_role"], "marital": ["married"]},
    )

    # Cand 1: Stream A (job == 'admin.')
    p1 = SubgroupPredicate("job", "==", "admin.", "job == admin.")
    cand1 = SubgroupDefinition("sub_a", (p1,), 1, "job = admin.")

    # Cand 2: Stream B (job == 'novel_role', n_ref = 0, n_synth = 20)
    p2 = SubgroupPredicate("job", "==", "novel_role", "job == novel_role")
    cand2 = SubgroupDefinition("sub_b", (p2,), 1, "job = novel_role")

    report = evaluate_local_gaps(
        real_reference_df=ref_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=[cand1, cand2],
        min_desc_support=10,
        min_infer_support=30,
        min_novel_desc_support=5,
        min_novel_infer_support=10,
    )

    res_map = {r.subgroup.subgroup_id: r for r in report.subgroup_results}
    res_a = res_map["sub_a"]
    res_b = res_map["sub_b"]

    assert res_a.stream == "stream_a_standard"
    assert res_b.stream == "stream_b_zero_reference"
    # Both have valid adjusted p-values from their respective separate families
    assert res_a.gap_p_value_adjusted_bh is not None
    assert res_b.gap_p_value_adjusted_bh is not None


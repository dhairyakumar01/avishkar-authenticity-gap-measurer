"""
Unit tests for Module 2: Local Reality Coverage scientific calculations and endpoints.
Verifies representation gap formulas, candidate subgroup filtering,
handling of edge cases, and API endpoint consistency.
"""

import pytest
import numpy as np
import pandas as pd
from authenticity_gap.local_gap import (
    compute_representation_gap,
    compute_representation_metrics,
    format_subgroup_plain_name,
    extract_local_reality_coverage_findings,
    DiscretizationSchema,
    SubgroupDefinition,
    SubgroupPredicate,
    SubgroupMetricResult,
    LocalGapReport,
)


def test_representation_gap_formula():
    """
    Test scientific representation-gap formula:
    G = max(0, (p_R - p_S) / p_R)
    """
    # Underrepresented: 8% real vs 3% synth -> G = 0.05 / 0.08 = 0.625
    g = compute_representation_gap(0.08, 0.03)
    assert pytest.approx(g, 1e-4) == 0.625

    # Equal representation: 5% vs 5% -> G = 0.0
    assert compute_representation_gap(0.05, 0.05) == 0.0

    # Synthetic overrepresented: 4% real vs 7% synth -> G = 0.0
    assert compute_representation_gap(0.04, 0.07) == 0.0

    # Zero real proportion -> G = 0.0 without division by zero error
    assert compute_representation_gap(0.0, 0.05) == 0.0
    assert compute_representation_gap(-0.01, 0.05) == 0.0


def test_representation_metrics_three_quantities():
    """
    Test that the 3 distinct quantities from Section 3 are calculated cleanly:
    1. Absolute difference in percentage points (5 percentage points)
    2. Relative underrepresentation gap (62.5%)
    3. Synthetic representation ratio (37.5% of real representation)
    """
    metrics = compute_representation_metrics(0.08, 0.03)
    assert pytest.approx(metrics["diff_pts"], 1e-2) == 5.0
    assert pytest.approx(metrics["relative_gap_pct"], 1e-2) == 62.5
    assert pytest.approx(metrics["synth_ratio_pct"], 1e-2) == 37.5
    assert metrics["is_underrepresented"] is True

    # Check zero real proportion handles safely
    zero_metrics = compute_representation_metrics(0.0, 0.04)
    assert zero_metrics["relative_gap"] == 0.0
    assert zero_metrics["diff_pts"] == -4.0
    assert zero_metrics["synth_ratio_pct"] == 0.0
    assert zero_metrics["is_underrepresented"] is False


def test_different_dataset_sizes_use_correct_denominators():
    """
    Test: Different dataset sizes use correct individual denominators.
    Real dataset: 200 out of 1,000 (p_R = 0.20)
    Synth dataset: 50 out of 500 (p_S = 0.10)
    Absolute difference = 10.0 percentage points.
    Relative gap = (0.20 - 0.10) / 0.20 = 0.50 (50.0%).
    """
    p_R = 200 / 1000
    p_S = 50 / 500
    metrics = compute_representation_metrics(p_R, p_S)
    assert pytest.approx(metrics["diff_pts"], 1e-2) == 10.0
    assert pytest.approx(metrics["relative_gap_pct"], 1e-2) == 50.0
    assert metrics["is_underrepresented"] is True


def test_format_subgroup_plain_name():
    """
    Test format_subgroup_plain_name handles diverse predicate descriptors.
    """
    name1, cond1, cat1 = format_subgroup_plain_name(
        "balance_binned = (100000.0, +inf]",
        [{"column": "balance", "value": "(100000.0, +inf]"}]
    )
    assert "balance" in name1.lower()
    assert cat1 == "Financial behaviour"

    name2, cond2, cat2 = format_subgroup_plain_name(
        "job = blue-collar and education = secondary",
        [{"column": "job", "value": "blue-collar"}, {"column": "education", "value": "secondary"}]
    )
    assert "blue-collar" in name2.lower()
    assert cat2 == "Employment / Job"


def test_extract_local_reality_coverage_findings_structure():
    """
    Test extract_local_reality_coverage_findings produces consistent
    structure with flagged cards, 4 visualization datasets, and key takeaway.
    """
    # Create synthetic evaluation report
    evaluations = []
    for i in range(10):
        p_ref = 0.05 + i * 0.02
        p_syn = 0.02 + i * 0.01  # underrepresented
        evaluations.append(
            SubgroupMetricResult(
                subgroup=SubgroupDefinition(
                    subgroup_id=f"1D_feat_{i}",
                    predicates=(SubgroupPredicate(f"col_{i}", "==", f"val_{i}", f"col_{i} == val_{i}"),),
                    dimension=1,
                    description=f"col_{i} = val_{i}",
                ),
                stream="stream_a_standard",
                support_tier="tier_a3_inferential",
                reference_count=int(p_ref * 1000),
                reference_prevalence=p_ref,
                synthetic_count=int(p_syn * 1000),
                synthetic_prevalence=p_syn,
                absolute_difference=p_ref - p_syn,
                relative_representation_ratio=p_syn / p_ref,
                smoothed_representation_ratio=p_syn / p_ref,
                ci_reference_prevalence=(p_ref - 0.01, p_ref + 0.01),
                ci_synthetic_prevalence=(p_syn - 0.01, p_syn + 0.01),
                ci_absolute_difference_90=(p_ref - p_syn - 0.01, p_ref - p_syn + 0.01),
                ci_absolute_difference_95=(p_ref - p_syn - 0.01, p_ref - p_syn + 0.01),
                ci_log_rr_wald_95=None,
                gap_test_type="newcombe_hybrid",
                gap_p_value_raw=0.001,
                gap_p_value_adjusted_bh=0.001,
                gap_p_value_adjusted_by=0.001,
                gap_hypothesis_rejected=True,
                tost_p_value_raw=0.5,
                tost_p_value_adjusted_bh=0.5,
                tost_p_value_adjusted_by=0.5,
                tost_hypothesis_rejected=False,
                status="authentic_gap",
                flags=["flag_underrepresented"],
                interpretation="Underrepresented subgroup",
            )
        )

    report = LocalGapReport(
        reference_row_count=1000,
        synthetic_row_count=1000,
        is_matched_sample_size=True,
        total_candidates_mined=len(evaluations),
        evaluated_subgroups_count=len(evaluations),
        inferential_subgroups_count=len(evaluations),
        descriptive_subgroups_count=0,
        unsupported_subgroups_count=0,
        subgroup_results=evaluations,
        missing_subgroups=[],
        underrepresented_subgroups=evaluations,
        overrepresented_subgroups=[],
        divergent_subgroups=[],
        novel_subgroups=[],
        equivalent_subgroups=[],
        calibration_diagnostic=None,
        summary_table={},
        warnings=[],
    )

    real_df = pd.DataFrame({f"col_{i}": [f"val_{i}"] * 50 + ["other"] * 950 for i in range(10)})
    synth_df = pd.DataFrame({f"col_{i}": [f"val_{i}"] * 20 + ["other"] * 980 for i in range(10)})

    res = extract_local_reality_coverage_findings(report, real_df, synth_df, max_groups=8)

    assert "summary_banner" in res
    assert res["summary_banner"]["total_regions_examined"] == 10
    assert len(res["flagged_cards"]) <= 8
    assert "visualizations" in res
    assert "representation_gap" in res["visualizations"]
    assert "share_of_records" in res["visualizations"]
    assert "real_vs_synthetic" in res["visualizations"]
    assert "distribution_by_category" in res["visualizations"]
    assert "key_takeaway" in res

    # Verify modal details consistency
    first_card = res["flagged_cards"][0]
    assert "details" in first_card
    assert first_card["details"]["ranking_text"].startswith("This is the largest gap")
    assert first_card["diff_pts"] == pytest.approx((first_card["real_pct"] - first_card["synth_pct"]), 0.1)


def test_empty_evaluations_produces_empty_state():
    """
    Test empty evaluations produce honest empty states without errors.
    """
    report = LocalGapReport(
        reference_row_count=0,
        synthetic_row_count=0,
        is_matched_sample_size=True,
        total_candidates_mined=0,
        evaluated_subgroups_count=0,
        inferential_subgroups_count=0,
        descriptive_subgroups_count=0,
        unsupported_subgroups_count=0,
        subgroup_results=[],
        missing_subgroups=[],
        underrepresented_subgroups=[],
        overrepresented_subgroups=[],
        divergent_subgroups=[],
        novel_subgroups=[],
        equivalent_subgroups=[],
        calibration_diagnostic=None,
        summary_table={},
        warnings=[],
    )
    res = extract_local_reality_coverage_findings(report, None, None)
    assert res["summary_banner"]["regions_flagged"] == 0
    assert len(res["flagged_cards"]) == 0
    assert res["visualizations"]["share_of_records"]["real_share_pct"] == 0.0


def test_api_local_reality_coverage_endpoint():
    """
    Test Flask API endpoint /api/local-reality-coverage/summary returns 200
    with validated benchmark findings.
    """
    from authenticity_gap.web.app import create_app
    app = create_app()
    with app.test_client() as client:
        resp = client.get("/api/local-reality-coverage/summary?session_id=benchmark")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "summary_banner" in data
        assert data["summary_banner"]["regions_flagged"] == 8
        assert len(data["flagged_cards"]) == 8
        assert data["visualizations"]["share_of_records"]["real_share_pct"] > 0
        assert "key_takeaway" in data

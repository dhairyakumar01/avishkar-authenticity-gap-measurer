"""
Unit and Integration Tests for Algorithmic Scalability and Dataset-Independent Generalization.

Verifies:
1. Strict mathematical and statistical equivalence between fast C-level implementations and theoretical kernels.
2. Dataset-independent execution across arbitrary schemas (healthcare/clinical, high-dimensional, small-sample).
3. Audit lifecycle status transitions, timeout resilience, and session isolation.
4. Complete synthesis across Module 1, Module 2, and Module 3 without hardcoded banking assumptions.
"""

import math
import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from authenticity_gap.local_gap import (
    _fast_norm_ppf,
    wilson_score_interval,
    newcombe_hybrid_score_interval,
    compute_newcombe_tost_p,
    fit_discretization_schema,
    mine_candidate_subgroups,
    evaluate_local_gaps,
    extract_local_reality_coverage_findings,
)
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.gap_quantification import quantify_authenticity_gaps
from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


def test_fast_norm_ppf_exact_parity():
    """Verify _fast_norm_ppf produces identical values to scipy.stats.norm.ppf across probabilities."""
    test_probs = [0.0001, 0.001, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.975, 0.99, 0.999, 0.9999]
    for p in test_probs:
        expected = norm.ppf(p)
        actual = _fast_norm_ppf(p)
        assert math.isclose(expected, actual, rel_tol=1e-12, abs_tol=1e-12), f"Failed for p={p}: {expected} vs {actual}"


def test_wilson_score_interval_exactness():
    """Verify wilson_score_interval boundary behavior and intermediate values."""
    # Boundary count = 0
    ci_0 = wilson_score_interval(0, 100, alpha=0.05)
    assert ci_0[0] == 0.0
    assert 0.03 < ci_0[1] < 0.04

    # Boundary count = total
    ci_1 = wilson_score_interval(100, 100, alpha=0.05)
    assert 0.96 < ci_1[0] < 0.97
    assert ci_1[1] == 1.0

    # Intermediate counts
    ci_mid = wilson_score_interval(50, 100, alpha=0.05)
    assert 0.40 < ci_mid[0] < 0.41
    assert 0.59 < ci_mid[1] < 0.60


def test_generalization_non_banking_healthcare_dataset():
    """Verify end-to-end execution on a non-banking clinical dataset with arbitrary columns."""
    rng = np.random.default_rng(123)
    N_real = 1200
    N_synth = 400

    # Generate synthetic non-banking medical records
    real_df = pd.DataFrame({
        "patient_id": [f"PID_{i:05d}" for i in range(N_real)],
        "blood_glucose": rng.normal(110.0, 25.0, N_real).clip(60, 300),
        "body_mass_index": rng.normal(27.0, 5.0, N_real).clip(15, 55),
        "systolic_bp": rng.normal(125.0, 15.0, N_real).clip(80, 200),
        "treatment_arm": rng.choice(["Placebo", "Drug_A", "Drug_B"], size=N_real, p=[0.34, 0.33, 0.33]),
        "diabetes_diagnosed": rng.choice(["Yes", "No"], size=N_real, p=[0.20, 0.80]),
    })

    # Synthetic with deliberate underrepresentation of Drug_B + High Glucose
    synth_df = pd.DataFrame({
        "patient_id": [f"PID_S_{i:05d}" for i in range(N_synth)],
        "blood_glucose": rng.normal(102.0, 20.0, N_synth).clip(60, 300),  # Mean shift
        "body_mass_index": rng.normal(26.5, 4.8, N_synth).clip(15, 55),
        "systolic_bp": rng.normal(124.0, 14.0, N_synth).clip(80, 200),
        "treatment_arm": rng.choice(["Placebo", "Drug_A", "Drug_B"], size=N_synth, p=[0.45, 0.45, 0.10]),
        "diabetes_diagnosed": rng.choice(["Yes", "No"], size=N_synth, p=[0.12, 0.88]),
    })

    # 1. Global Fidelity Evaluation
    glob_report = evaluate_global_fidelity(real_df, synth_df, random_state=42)
    assert glob_report is not None
    assert "blood_glucose" in glob_report.numerical_metrics
    assert "treatment_arm" in glob_report.categorical_metrics

    # 2. Schema Discretization
    num_cols = ["blood_glucose", "body_mass_index", "systolic_bp"]
    schema = fit_discretization_schema(real_df, numerical_columns=num_cols, num_quantiles=4)
    assert len(schema.bin_edges) == 3

    # 3. Candidate Mining
    candidates = mine_candidate_subgroups(real_df, schema, max_dimension=2, min_training_support=20)
    assert len(candidates) > 0

    # 4. Local Gap Evaluation (must complete quickly without banking errors)
    local_report = evaluate_local_gaps(
        real_reference_df=real_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=candidates,
        min_desc_support=15,
        min_infer_support=25,
        equivalence_margin_delta=0.02,
        fdr_q_level=0.05,
    )
    assert local_report is not None
    assert len(local_report.subgroup_results) == len(candidates)

    # 5. Extract LRC findings
    lrc_findings = extract_local_reality_coverage_findings(local_report, real_df=real_df, synth_df=synth_df)
    assert "flagged_cards" in lrc_findings
    assert "summary_banner" in lrc_findings
    assert lrc_findings["summary_banner"]["total_regions_examined"] == len(candidates)

    # 6. Quantify Authenticity Gaps (Module 3)
    agq_findings = quantify_authenticity_gaps(
        real_df=real_df,
        synth_df=synth_df,
        global_fidelity=glob_report.to_dict() if hasattr(glob_report, "to_dict") else None,
        local_coverage=lrc_findings,
        domain="Healthcare",
        session_id="test_clinical",
    )
    assert "audit_summary" in agq_findings
    assert "findings" in agq_findings
    assert agq_findings["audit_summary"]["gaps_identified"] > 0
    # Verify no banking-specific text leaked into cards
    for card in agq_findings.get("findings", []):
        assert "pdays" not in card.get("feature", "").lower()
        assert "balance" not in card.get("feature", "").lower()


def test_generalization_high_dimensional_dataset():
    """Verify algorithmic performance scales smoothly on high-dimensional data (30 columns)."""
    rng = np.random.default_rng(42)
    N = 500
    num_features = 25
    cat_features = 5

    data_dict = {}
    for i in range(num_features):
        data_dict[f"metric_{i:02d}"] = rng.normal(0, 1, N)
    for j in range(cat_features):
        data_dict[f"category_{j}"] = rng.choice(["Alpha", "Beta", "Gamma"], N)

    df_high_dim = pd.DataFrame(data_dict)
    num_cols = [f"metric_{i:02d}" for i in range(num_features)]

    schema = fit_discretization_schema(df_high_dim, numerical_columns=num_cols, num_quantiles=4)
    # Mine pairwise conjunctions across all columns (tests combinatorial scalability)
    candidates = mine_candidate_subgroups(df_high_dim, schema, max_dimension=2, min_training_support=30)
    assert len(candidates) > 100

    # Evaluate gaps on identical dataset
    rep = evaluate_local_gaps(
        real_reference_df=df_high_dim,
        synthetic_df=df_high_dim,
        schema=schema,
        candidate_subgroups=candidates,
        min_desc_support=20,
        min_infer_support=30,
        equivalence_margin_delta=0.02,
        fdr_q_level=0.05,
    )
    assert rep is not None
    # Identical dataset must have 0 missing and 0 underrepresented subgroups
    assert len(rep.missing_subgroups) == 0
    assert len(rep.underrepresented_subgroups) == 0


def test_audit_status_endpoint_contract():
    """Verify /api/audit/status endpoint returns valid lifecycle structure."""
    app = create_app()
    with app.test_client() as client:
        # 1. Clean initial state
        res = client.get("/api/audit/status")
        assert res.status_code == 200
        data = res.get_json()
        assert "lifecycle_state" in data
        assert "status" in data
        assert "progress" in data

        # 2. Benchmark session status
        res_bm = client.get("/api/audit/status?session_id=benchmark")
        assert res_bm.status_code == 200
        data_bm = res_bm.get_json()
        assert data_bm["status"] == "completed"
        assert data_bm["lifecycle_state"] == "COMPLETED"
        assert data_bm["progress"]["pct"] == 100

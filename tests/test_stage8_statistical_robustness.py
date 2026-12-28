"""Phase 9 Stage 8 regression tests for statistical robustness & cross-domain generalization."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.datasets import load_breast_cancer, load_wine

from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.local_gap import (
    evaluate_local_gaps,
    fit_discretization_schema,
    mine_candidate_subgroups,
)
from authenticity_gap.module4.contracts import EvaluationStatus, EvaluationTaskConfig
from authenticity_gap.module4.evaluator import Module4Evaluator


def test_s8_d1_fine_scale_decimal_features_no_duplicate_bin_labels():
    """S8-D1: Real clinical decimal features (0.001-0.01) must never collide to '(0.0, 0.0]' in pd.cut."""
    bc = load_breast_cancer(as_frame=True).frame
    schema = fit_discretization_schema(bc)
    transformed = schema.transform(bc)
    assert transformed.shape[0] == len(bc)
    for col, labels in schema.bin_labels.items():
        assert len(labels) == len(set(labels)), f"Duplicate bin labels for {col}: {labels}"


def test_stage8_breast_cancer_healthcare_end_to_end():
    """Modules 1, 2, and 4 execute cleanly on real independent Healthcare dataset with 0 Bank rule leaks."""
    bc = load_breast_cancer(as_frame=True).frame.sample(frac=1.0, random_state=42).reset_index(drop=True)
    bc_a, bc_b = bc.iloc[:284].reset_index(drop=True), bc.iloc[284:568].reset_index(drop=True)
    gf = evaluate_global_fidelity(bc_a, bc_b, equalize_sample_size=True, domain="Healthcare")
    assert all(r["rule"] not in ("Duration > 0", "Valid month") for r in gf.domain_integrity["rules"])
    assert gf.global_fidelity_index["score"] is not None

    schema = fit_discretization_schema(bc_a)
    cands = mine_candidate_subgroups(bc_a, schema, max_dimension=1, min_training_support=20)
    lg = evaluate_local_gaps(bc_a, bc_b, schema, cands)
    assert len(lg.subgroup_results) == len(cands)

    m4 = Module4Evaluator(
        EvaluationTaskConfig(target_column="target", positive_label=1, test_size=0.25, random_state=42, classifier_family="LogisticRegression")
    ).evaluate(bc_a, bc_b)
    assert m4.status != EvaluationStatus.FAILED
    assert m4.overall_real_metrics.roc_auc is not None
    assert m4.overall_synthetic_metrics.roc_auc is not None


def test_stage8_wine_multiclass_rejected_by_binary_module4():
    """Real 3-class Wine dataset works in Module 1 and fails explicitly in binary Module 4."""
    wn = load_wine(as_frame=True).frame.sample(frac=1.0, random_state=42).reset_index(drop=True)
    wn_a, wn_b = wn.iloc[:89].reset_index(drop=True), wn.iloc[89:].reset_index(drop=True)
    gf = evaluate_global_fidelity(wn_a, wn_b, equalize_sample_size=True, domain="Food Science")
    assert gf.global_fidelity_index["score"] is not None

    m4 = Module4Evaluator(
        EvaluationTaskConfig(target_column="target", positive_label=1, test_size=0.25, random_state=42)
    ).evaluate(wn_a, wn_b)
    assert m4.status == EvaluationStatus.FAILED
    assert len(m4.validation_errors) >= 1

"""Phase 9 Stage 5 regression tests for Module 4 predictive utility repairs."""

from __future__ import annotations

import numpy as np
import pandas as pd

from authenticity_gap.module4.contracts import (
    EvaluationTaskConfig,
    SubgroupCondition,
    SubgroupDefinition,
)
from authenticity_gap.module4.evaluator import Module4Evaluator


def test_size_matched_comparison_reports_rank_and_macro_metrics():
    """S5-D1: Size-matched comparison must populate ROC-AUC, PR-AUC, Balanced Accuracy, and Macro-F1."""
    rng = np.random.default_rng(123)
    n_real = 400
    n_synth = 120

    def _make_df(n, pos_prob, seed):
        r = np.random.default_rng(seed)
        x1 = r.normal(0, 1, n)
        x2 = r.normal(0, 1, n)
        y = (x1 + 0.5 * x2 + r.normal(0, 0.8, n) > float(np.quantile(x1 + 0.5 * x2, 1.0 - pos_prob))).astype(int)
        return pd.DataFrame({"x1": x1, "x2": x2, "grp": r.choice(["A", "B"], size=n), "y": y})

    df_real = _make_df(n_real, 0.25, 1)
    df_synth = _make_df(n_synth, 0.10, 2)  # imbalanced -> may yield low/zero predicted positives

    cfg = EvaluationTaskConfig(
        target_column="y",
        positive_label=1,
        test_size=0.25,
        random_state=42,
        classifier_family="RandomForest",
        subgroups=[
            SubgroupDefinition(
                gap_id="g1", name="Group A", description="grp == 'A'",
                conditions=[SubgroupCondition("grp", "==", "A")],
            )
        ],
    )
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    sm = res.size_matched_comparison
    assert sm is not None
    assert sm["matched_training_size"] == n_synth
    assert sm["overall_real_roc_auc"] is not None
    assert sm["overall_synthetic_matched_roc_auc"] is not None
    assert sm["overall_delta_roc_auc"] is not None
    assert sm["overall_real_pr_auc"] is not None
    assert sm["overall_synthetic_matched_pr_auc"] is not None
    assert sm["overall_delta_pr_auc"] is not None
    assert sm["overall_real_balanced_accuracy"] is not None
    assert sm["overall_synthetic_matched_balanced_accuracy"] is not None
    assert sm["overall_real_macro_f1"] is not None
    assert sm["overall_synthetic_matched_macro_f1"] is not None


def test_subgroup_decline_includes_single_split_limitation_note():
    """S5-D2: Point-estimate ΔF1 >= 0.08 keeps contract label while warning about single-split variance."""
    from authenticity_gap.module4.subgroups import evaluate_single_subgroup

    n = 60
    df = pd.DataFrame({"grp": ["A"] * n})
    y_true = np.array([1] * 20 + [0] * 40)
    y_real = y_true.copy()  # F1 = 1.0
    y_synth = np.array([1] * 10 + [0] * 50)  # recall=0.5, prec=1.0 -> F1 = 0.6667
    sg = SubgroupDefinition(
        gap_id="g1", name="Group A", description="grp == 'A'",
        conditions=[SubgroupCondition("grp", "==", "A")],
    )
    res = evaluate_single_subgroup(sg, df, y_true, y_real, y_synth, pos_label=1)
    assert res.evidence_status == "Performance decline observed"
    assert res.delta_f1_ci_95_low is not None and res.delta_f1_ci_95_low > 0.0
    assert any("paired bootstrap" in note.lower() for note in res.limitations)

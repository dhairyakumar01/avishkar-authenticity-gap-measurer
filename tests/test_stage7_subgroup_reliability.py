"""Phase 9 Stage 7 regression tests for paired bootstrap subgroup reliability."""

from __future__ import annotations

import numpy as np
import pandas as pd

from authenticity_gap.module4.contracts import SubgroupCondition, SubgroupDefinition, SubgroupStatus
from authenticity_gap.module4.subgroups import evaluate_single_subgroup


def _sg():
    return SubgroupDefinition(
        gap_id="sg_test", name="Group A", description="grp == 'A'",
        conditions=[SubgroupCondition("grp", "==", "A")],
    )


def test_stage7_noisy_borderline_gap_is_exploratory_when_ci_spans_zero():
    """ΔF1 >= 0.08 driven by just a couple flipped rows must NOT be confirmed when 95% CI spans 0."""
    n = 40
    df = pd.DataFrame({"grp": ["A"] * n})
    y_true = np.array([1] * 10 + [0] * 30)
    # Real: TP=7, FP=3, FN=3 -> F1=0.7000
    y_real = np.array([1] * 7 + [0] * 3 + [1] * 3 + [0] * 27)
    # Synth: flips 1 TP->FN and 1 TN->FP (borderline tiny difference -> ΔF1 ≈ +0.10, CI spans 0)
    y_synth = np.array([1] * 6 + [0] * 4 + [1] * 4 + [0] * 26)

    res = evaluate_single_subgroup(_sg(), df, y_true, y_real, y_synth, pos_label=1)
    assert res.status == SubgroupStatus.EVALUATED
    assert res.delta_f1 is not None and res.delta_f1 >= 0.08
    assert res.delta_f1_ci_95_low is not None and res.delta_f1_ci_95_low <= 0.0
    assert res.evidence_status == "Exploratory subgroup concern (CI spans zero)"


def test_stage7_clear_large_gap_confirmed_with_positive_ci():
    """Large consistent subgroup drop produces positive paired bootstrap 95% CI and confirmed status."""
    n = 80
    df = pd.DataFrame({"grp": ["A"] * n})
    y_true = np.array([1] * 30 + [0] * 50)
    y_real = y_true.copy()  # F1 = 1.0
    y_synth = np.array([1] * 12 + [0] * 18 + [0] * 50)  # TP=12, FN=18 -> F1=0.5714

    res = evaluate_single_subgroup(_sg(), df, y_true, y_real, y_synth, pos_label=1)
    assert res.evidence_status == "Performance decline observed"
    assert res.delta_f1_ci_95_low is not None and res.delta_f1_ci_95_low > 0.0
    assert res.delta_f1_bootstrap_p is not None and res.delta_f1_bootstrap_p < 0.01


def test_stage7_negative_delta_and_insufficient_support():
    """Negative ΔF1 (synth > real) and rare/single-class subgroups handled safely."""
    df = pd.DataFrame({"grp": ["A"] * 40})
    y_true = np.array([1] * 15 + [0] * 25)
    y_synth = y_true.copy()
    y_real = np.array([1] * 7 + [0] * 8 + [0] * 25)
    res_neg = evaluate_single_subgroup(_sg(), df, y_true, y_real, y_synth, pos_label=1)
    assert res_neg.delta_f1 is not None and res_neg.delta_f1 < 0
    assert res_neg.evidence_status == "No clear performance decline observed"

    # Single-class (0 positives)
    res_zero = evaluate_single_subgroup(_sg(), df, np.zeros(40, dtype=int), np.zeros(40, dtype=int), np.zeros(40, dtype=int), pos_label=1)
    assert res_zero.evidence_status == "Insufficient evidence"
    assert res_zero.delta_f1 is None
    assert res_zero.delta_f1_ci_95_low is None

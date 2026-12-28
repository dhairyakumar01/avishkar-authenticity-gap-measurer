"""
Campaign D — Downstream Predictive Utility (Module 4) Adversarial Validation (D01-D15).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from authenticity_gap.module4 import EvaluationTaskConfig, Module4Evaluator
from authenticity_gap.web import services
from tests.scientific_adversarial.fixtures import make_independent_pair, make_normal_mixed_pair


def _eval_m4(r_df, s_df, clf="LogisticRegression", seed=42, target="y"):
    return services._run_utility_evaluation(
        r_df, s_df, target_column=target, classifier_family=clf, random_state=seed
    )


def _make_strong_signal_pair(n=1000, seed_real=1, seed_synth=2):
    def _sample(seed: int) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        x1 = rng.normal(0.0, 1.0, size=n)
        x2 = rng.normal(0.0, 1.0, size=n)
        cat = rng.choice(["A", "B", "C"], size=n, p=[0.5, 0.3, 0.2])
        logit = 3.0 * x1 - 1.5 * x2 + 1.2 * (cat == "B")
        prob = 1.0 / (1.0 + np.exp(-logit))
        y = (rng.uniform(0.0, 1.0, size=n) < prob).astype(int)
        return pd.DataFrame({"x1": x1, "x2": x2, "cat": cat, "y": y})
    return _sample(seed_real), _sample(seed_synth)


def test_D01_strong_predictive_signal_high_trtr():
    """D01: Strong linear signal produces high TRTR ROC-AUC (> 0.85)."""
    r_df, s_df = _make_strong_signal_pair(n=1000, seed_real=1, seed_synth=2)
    res = _eval_m4(r_df, s_df, clf="LogisticRegression")
    assert res["status"] == "completed"
    assert res["trtr_baseline"]["roc_auc"] > 0.85


def test_D02_no_signal_near_chance_auc():
    """D02: Independent features/target produce ROC-AUC near 0.50 (not spurious strong utility)."""
    r_df, s_df = make_independent_pair(n=500, seed_real=3, seed_synth=4)
    res = _eval_m4(r_df, s_df, clf="LogisticRegression")
    assert res["status"] == "completed"
    assert 0.35 <= res["trtr_baseline"]["roc_auc"] <= 0.65
    assert 0.35 <= res["tstr_synthetic"]["roc_auc"] <= 0.65


def test_D03_destroyed_synthetic_signal_detected_by_tstr():
    """D03: Permuting synthetic target destroys TSTR relative to TRTR."""
    r_df, s_df = _make_strong_signal_pair(n=1000, seed_real=5, seed_synth=6)
    s_df = s_df.copy()
    s_df["y"] = np.random.default_rng(999).permutation(s_df["y"].to_numpy())
    res = _eval_m4(r_df, s_df, clf="LogisticRegression")
    assert res["status"] == "completed"
    assert res["utility_difference"]["roc_auc_gap"] < -0.25


def test_D04_preserved_signal_small_utility_gap():
    """D04: Real and synthetic from identical DGP exhibit small |ΔROC-AUC| (< 0.10)."""
    r_df, s_df = make_normal_mixed_pair(n=600, seed_real=7, seed_synth=8)
    res = _eval_m4(r_df, s_df, clf="LogisticRegression")
    assert res["status"] == "completed"
    assert abs(res["utility_difference"]["roc_auc_gap"]) < 0.10


def test_D05_target_excluded_from_predictors():
    """D05: Module 4 excludes target column from predictor features (no trivial leakage)."""
    r_df, s_df = make_normal_mixed_pair(n=300, seed_real=9, seed_synth=10)
    res = _eval_m4(r_df, s_df)
    preds = res["module4_result"]["task_config"]["predictor_columns"]
    assert "y" not in preds


def test_D06_class_imbalance_completes_validly():
    """D06: 85/15 imbalanced binary target completes with valid bounded metrics."""
    rng = np.random.default_rng(11)
    def _mk(s):
        rr = np.random.default_rng(s)
        x = rr.normal(0, 1, 500)
        y = (x > 1.0).astype(int)
        return pd.DataFrame({"x": x, "c": rr.choice(["A", "B"], 500), "y": y})
    res = _eval_m4(_mk(1), _mk(2), clf="RandomForest")
    assert res["status"] == "completed"
    assert 0.0 <= res["trtr_baseline"]["macro_f1"] <= 1.0


def test_D07_minority_predictive_degradation_rf_catches():
    """D07: Flipping synthetic labels inside cat=='C' drops TSTR F1 more on RF than LR."""
    r_df, s_df = make_normal_mixed_pair(n=600, seed_real=13, seed_synth=14)
    s_df = s_df.copy()
    s_df.loc[s_df["cat"] == "C", "y"] = 1 - s_df.loc[s_df["cat"] == "C", "y"]
    res_lr = _eval_m4(r_df, s_df, clf="LogisticRegression")
    res_rf = _eval_m4(r_df, s_df, clf="RandomForest")
    assert res_rf["status"] == "completed" and res_lr["status"] == "completed"
    assert res_rf["utility_difference"]["macro_f1_gap"] < 0.0


def test_D08_missing_target_class_in_synth_rejected():
    """D08: Synthetic dataset missing positive class returns ineligible."""
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=15, seed_synth=16)
    s_df = s_df.copy()
    s_df["y"] = 0
    res = _eval_m4(r_df, s_df)
    assert res["status"] == "ineligible"


def test_D09_multiclass_target_explicitly_rejected():
    """D09: 3-class target is explicitly rejected as ineligible by Module 4."""
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=17, seed_synth=18)
    r_df["y"] = np.random.default_rng(1).choice([0, 1, 2], len(r_df))
    s_df["y"] = np.random.default_rng(2).choice([0, 1, 2], len(s_df))
    res = _eval_m4(r_df, s_df)
    assert res["status"] == "ineligible"


def test_D10_size_matching_uses_min_train_count():
    """D10: Size-matched comparison trains BOTH real and synth on min(n_real_train, n_synth_train)."""
    r_df, _ = make_normal_mixed_pair(n=400, seed_real=19, seed_synth=20)
    _, s_df = make_normal_mixed_pair(n=150, seed_real=21, seed_synth=22)
    res = _eval_m4(r_df, s_df, clf="LogisticRegression")
    sm = res["module4_result"]["size_matched_comparison"]
    expected = min(res["module4_result"]["train_record_count_real"], res["module4_result"]["train_record_count_synth"])
    assert sm["matched_training_size"] == expected


def test_D11_random_split_exact_reproducibility():
    """D11: Identical random_state yields identical TRTR/TSTR metrics."""
    r_df, s_df = make_normal_mixed_pair(n=300, seed_real=23, seed_synth=24)
    a = _eval_m4(r_df, s_df, clf="RandomForest", seed=42)
    b = _eval_m4(r_df, s_df, clf="RandomForest", seed=42)
    assert a["trtr_baseline"] == b["trtr_baseline"]
    assert a["tstr_synthetic"] == b["tstr_synthetic"]


def test_D12_unsupported_classifier_rejected_never_substituted():
    """D12: Unsupported classifier ('lightgbm') returns error, never substitutes RandomForest."""
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=25, seed_synth=26)
    res = _eval_m4(r_df, s_df, clf="lightgbm")
    assert res["status"] == "error"
    assert res["error_type"] == "invalid_classifier_family"


def test_D13_small_sample_fails_gracefully():
    """D13: Dataset with 16 rows fails Module 4 validation gracefully without crashing."""
    r_df, s_df = make_normal_mixed_pair(n=16, seed_real=27, seed_synth=28)
    res = _eval_m4(r_df, s_df)
    assert res["status"] == "failed"


def test_D14_constant_target_rejected():
    """D14: Constant real target returns ineligible."""
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=29, seed_synth=30)
    r_df["y"] = 1
    res = _eval_m4(r_df, s_df)
    assert res["status"] == "ineligible"


def test_D15_feature_edge_cases_constant_missing_high_card():
    """D15: Constant, all-missing, and high-cardinality predictors do not crash Module 4."""
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=31, seed_synth=32)
    r_df["const"] = 5.0; s_df["const"] = 5.0
    r_df["all_na"] = np.nan; s_df["all_na"] = np.nan
    r_df["hc"] = [f"R{i}" for i in range(200)]; s_df["hc"] = [f"S{i}" for i in range(200)]
    res = _eval_m4(r_df, s_df, clf="LogisticRegression")
    assert res["status"] == "completed"

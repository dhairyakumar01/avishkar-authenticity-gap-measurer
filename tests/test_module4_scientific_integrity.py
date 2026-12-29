"""
Regression tests for Module 4 scientific integrity & consolidation.

Covers:
  1. Size-matched comparison subsamples BOTH real and synthetic training sets.
  2. Verified sample-count equality inside ExperimentTrainer.fit().
  3. Row-order-invariant positive-class selection.
  4. Explicit exclusion of NaN target rows (never coerced to class 0).
  5. Unsupported classifier family rejection (e.g. 'LightGBM').
  6. Correct provenance schema consumption in static/js/app.js (no fake hashes/zeros).
  7. Missing provenance remains REVIEW_REQUIRED / unverified.
  8. Provenance failure propagates as EvaluationStatus.FAILED -> API failed -> PDF FAILED.
  9. F1 computed from unrounded precision and recall.
 10. Single authoritative Module4Evaluator result (no duplicate HistGradientBoosting loop).
 11. API / PDF consistency for authoritative Module 4 metrics.
"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pypdf
import pytest

from authenticity_gap.module4.contracts import EvaluationStatus, EvaluationTaskConfig, ProvenanceStatus
from authenticity_gap.module4.evaluator import Module4Evaluator, calculate_metric_score
from authenticity_gap.module4.subgroups import evaluate_single_subgroup
from authenticity_gap.module4.trainer import ExperimentTrainer, instantiate_classifier
from authenticity_gap.report.pdf_generator import generate_audit_pdf
from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_binary_df(n: int, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x1 = rng.normal(0, 1, size=n)
    x2 = rng.choice(["A", "B", "C"], size=n)
    prob = 1.0 / (1.0 + np.exp(-(1.2 * x1 + (x2 == "A").astype(float) * 0.6)))
    y = np.where(rng.uniform(size=n) < prob, "yes", "no")
    return pd.DataFrame({"x1": x1, "x2": x2, "y": y})


def test_size_matched_subsamples_real_when_real_larger():
    """When n_real_train > n_synth_train, BOTH models must train on exact matched_n rows."""
    df_real = _make_binary_df(300, seed=1)   # 240 real train, 60 test
    df_synth = _make_binary_df(100, seed=2)  # 100 synth train

    fit_sizes = {}
    orig_fit = ExperimentTrainer.fit

    def spy_fit(self, X_train, y_train):
        fit_sizes[self.experiment_name] = len(y_train)
        return orig_fit(self, X_train, y_train)

    cfg = EvaluationTaskConfig(
        target_column="y",
        positive_label="yes",
        test_size=0.2,
        random_state=42,
        classifier_family="LogisticRegression",
    )
    with patch.object(ExperimentTrainer, "fit", spy_fit):
        res = Module4Evaluator(cfg).evaluate(df_real, df_synth)

    assert res.size_matched_comparison is not None
    sm = res.size_matched_comparison
    assert sm["matched_training_size"] == 100
    assert sm["real_subsampled"] is True
    assert sm["synthetic_subsampled"] is False
    assert sm["random_state"] == 42
    assert fit_sizes["Real-Trained"] == 240
    assert fit_sizes["Synthetic-Trained"] == 100
    # Size-matched real model MUST actually have been fitted on 100 rows!
    assert fit_sizes["Real-Trained-SizeMatched"] == 100
    assert "Real training partition was subsampled from 240 to 100" in sm["disclosure"]


def test_size_matched_subsamples_synth_when_synth_larger():
    """When n_synth_train > n_real_train, synthetic is subsampled to exact n_real_train."""
    df_real = _make_binary_df(150, seed=3)   # 120 real train, 30 test
    df_synth = _make_binary_df(250, seed=4)  # 250 synth train

    fit_sizes = {}
    orig_fit = ExperimentTrainer.fit

    def spy_fit(self, X_train, y_train):
        fit_sizes[self.experiment_name] = len(y_train)
        return orig_fit(self, X_train, y_train)

    cfg = EvaluationTaskConfig(
        target_column="y",
        positive_label="yes",
        test_size=0.2,
        random_state=7,
        classifier_family="LogisticRegression",
    )
    with patch.object(ExperimentTrainer, "fit", spy_fit):
        res = Module4Evaluator(cfg).evaluate(df_real, df_synth)

    sm = res.size_matched_comparison
    assert sm["matched_training_size"] == 120
    assert sm["real_subsampled"] is False
    assert sm["synthetic_subsampled"] is True
    assert fit_sizes["Synthetic-Trained-SizeMatched"] == 120
    assert "Synthetic training set was subsampled from 250 to 120" in sm["disclosure"]


def test_positive_label_selection_is_row_order_invariant():
    """Shuffling rows never flips positive class; ambiguous labels must raise ValueError."""
    df_real = _make_binary_df(180, seed=10)
    df_real_shuffled = df_real.sample(frac=1.0, random_state=999).reset_index(drop=True)
    df_real_nc = df_real.replace({"yes": "alpha", "no": "beta"})

    p1, note1 = services._select_positive_label(df_real["y"])
    p2, _ = services._select_positive_label(df_real_shuffled["y"])
    assert p1 == p2 == "yes"
    assert "unambiguous" in note1.lower()

    with pytest.raises(ValueError, match="Ambiguous binary target labels"):
        services._select_positive_label(df_real_nc["y"])

    p_exp, note_exp = services._select_positive_label(df_real_nc["y"], explicit_label="alpha")
    assert p_exp == "alpha"
    assert "explicitly configured" in note_exp.lower()


def test_missing_target_rows_excluded_not_coerced_to_negative():
    """NaN target labels must be explicitly excluded before splitting/training/evaluation."""
    df_real = _make_binary_df(160, seed=20)
    df_synth = _make_binary_df(160, seed=21)
    df_real.loc[:9, "y"] = np.nan    # 10 missing real targets
    df_synth.loc[:4, "y"] = np.nan   # 5 missing synth targets

    cfg = EvaluationTaskConfig(
        target_column="y",
        positive_label="yes",
        test_size=0.2,
        random_state=42,
        classifier_family="LogisticRegression",
    )
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    assert res.train_record_count_real + res.test_record_count == 150
    assert res.train_record_count_synth == 155
    assert any("Excluded 10 real row(s)" in w for w in res.validation_warnings)
    assert any("Excluded 5 synthetic row(s)" in w for w in res.validation_warnings)


def test_unsupported_classifier_rejected_explicitly():
    """Unknown classifier names like 'LightGBM' must fail loudly — never fall back to RandomForest."""
    with pytest.raises(ValueError, match="Unsupported classifier family"):
        instantiate_classifier("LightGBM")

    df_real = _make_binary_df(120, seed=30)
    df_synth = _make_binary_df(120, seed=31)
    cfg = EvaluationTaskConfig(target_column="y", positive_label="yes", classifier_family="LightGBM")
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    assert res.status == EvaluationStatus.FAILED
    assert any("Unsupported classifier family" in e for e in res.validation_errors)

    # API route returns HTTP 400
    app = create_app()
    app.config["TESTING"] = True
    sid = "test_unsupported_clf_sid"
    services._AUDIT_SESSIONS[sid] = {
        "id": sid, "type": "custom", "name": "Bad Clf", "domain": "test",
        "real_df": df_real, "synth_df": df_synth, "status": "ready",
    }
    try:
        with app.test_client() as client:
            resp = client.post("/api/downstream-utility/evaluate", json={
                "session_id": sid,
                "target_column": "y",
                "classifier_family": "LightGBM",
            })
            assert resp.status_code == 400
            assert "unsupported classifier" in resp.get_json()["message"].lower()
    finally:
        services._AUDIT_SESSIONS.pop(sid, None)


def test_provenance_failure_propagates_as_failed_status():
    """Exact overlap or known test-set exposure must mark overall Module 4 status FAILED."""
    df_real = _make_binary_df(120, seed=40)
    df_synth = _make_binary_df(120, seed=41)
    cfg = EvaluationTaskConfig(
        target_column="y",
        positive_label="yes",
        test_size=0.2,
        random_state=42,
        provenance_metadata={"split_before_generation": False, "generator_exposed_to_test_set": True},
    )
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    assert res.provenance_check.status == ProvenanceStatus.FAILED
    assert res.status == EvaluationStatus.FAILED
    assert any("Provenance" in e for e in res.validation_errors)

    # PDF must also reflect FAILED / RISK DETECTED
    pdf_bio = generate_audit_pdf({
        "id": "prov_fail_m4",
        "name": "Leakage Audit",
        "utility_results": {"status": "failed", "module4_result": res.to_dict()},
    })
    reader = pypdf.PdfReader(io.BytesIO(pdf_bio.getvalue()))
    text = " ".join(" ".join((p.extract_text() or "").split()) for p in reader.pages)
    assert "FAILED / RISK DETECTED" in text


def test_f1_computed_from_unrounded_precision_and_recall():
    """Verify F1 uses unrounded precision/recall (no premature 4-decimal rounding drift)."""
    # Choose TP, FP, FN where rounding P and R before computing F1 shifts the 4th decimal.
    # TP=100, FP=201 -> P = 100/301 = 0.3322259136 (rounds to 0.3322)
    # TP=100, FN=103 -> R = 100/203 = 0.4926108374 (rounds to 0.4926)
    # Exact F1 = 200 / (200+201+103) = 200/504 = 0.3968253968 -> 0.3968
    # Let's use TP=7, FP=11 -> P=7/18=0.3888888... (0.3889), FN=6 -> R=7/13=0.5384615... (0.5385)
    # Also verify exact TP/FP/FN formula: 2*TP/(2*TP+FP+FN)
    for tp, fp, fn in [(7, 11, 6), (13, 29, 17), (19, 31, 41), (101, 203, 199)]:
        y_true = np.array([1] * (tp + fn) + [0] * (fp + 10))
        y_pred = np.array([1] * tp + [0] * fn + [1] * fp + [0] * 10)
        score = calculate_metric_score(y_true, y_pred, pos_label=1)
        exact_f1 = round((2.0 * tp) / (2.0 * tp + fp + fn), 4)
        assert score.f1 == exact_f1, f"F1 mismatch for ({tp},{fp},{fn}): got {score.f1}, expected {exact_f1}"


def test_single_authoritative_engine_no_legacy_hgb_in_services():
    """services.py must not run a duplicate HistGradientBoosting loop; overall metrics match Module4Evaluator."""
    services_src = (REPO_ROOT / "src" / "authenticity_gap" / "web" / "services.py").read_text(encoding="utf-8")
    assert "HistGradientBoostingClassifier" not in services_src
    assert "StratifiedKFold" not in services_src

    df_real = _make_binary_df(160, seed=50)
    df_synth = _make_binary_df(160, seed=51)
    res = services._run_utility_evaluation(df_real, df_synth, target_column="y", classifier_family="LogisticRegression")
    assert res["status"] == "completed"
    assert res["authoritative_engine"] == "Module4Evaluator"
    m4_real = res["module4_result"]["overall_real_metrics"]
    m4_synth = res["module4_result"]["overall_synthetic_metrics"]
    sm = res["module4_result"]["size_matched_comparison"]
    # Headline metrics are promoted to size-matched comparison when real train != synth train
    assert res["comparison_basis"] == "size_matched"
    assert res["trtr_baseline"]["balanced_accuracy"] == sm["overall_real_balanced_accuracy"]
    assert res["trtr_baseline"]["macro_f1"] == sm["overall_real_macro_f1"]
    assert res["trtr_baseline"]["roc_auc"] == sm["overall_real_roc_auc"]
    assert res["trtr_baseline"]["pr_auc"] == sm["overall_real_pr_auc"]
    assert res["tstr_synthetic"]["macro_f1"] == sm["overall_synthetic_matched_macro_f1"]
    # Unadjusted metrics are preserved faithfully alongside
    assert res["unadjusted_comparison"]["tstr_synthetic"]["macro_f1"] == m4_synth["macro_f1"]
    assert res["unadjusted_comparison"]["trtr_baseline"]["macro_f1"] == m4_real["macro_f1"]
    # Provenance must remain review_required when metadata was not provided
    assert res["module4_result"]["provenance_check"]["status"] == "review_required"

    # PDF must report the EXACT same authoritative size-matched headline metrics and status
    pdf_bio = generate_audit_pdf({"id": "auth_sync", "name": "Sync Test", "utility_results": res})
    reader = pypdf.PdfReader(io.BytesIO(pdf_bio.getvalue()))
    text = " ".join(" ".join((p.extract_text() or "").split()) for p in reader.pages)
    assert f"{sm['overall_real_macro_f1']:.4f}" in text
    assert f"{sm['overall_synthetic_matched_macro_f1']:.4f}" in text
    assert "size-matched" in text.lower()
    assert "Review Required" in text
    assert "LogisticRegression" in text or "Logistic Regression" in text
    assert "HistGradientBoostingClassifier" not in text


def test_frontend_app_js_uses_real_provenance_schema_without_fabricated_claims():
    """Verify static/js/app.js no longer references fabricated/nonexistent provenance keys."""
    app_js = (REPO_ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    forbidden = [
        "train_test_overlap_count",
        "is_contamination_free",
        "Verified (SHA-256)",
        "Verified (Bank-Full TRTR)",
        "Verified (Bank-Full TSTR)",
        "size_confounding_detected",
        'real_data_hash',
        'test_data_hash',
    ]
    for token in forbidden:
        assert token not in app_js, f"Found stale/fabricated token in app.js: {token!r}"
    for required in ("exact_record_overlap_count", "exact_overlap_ratio", "leakage_risk_detected", "real_trained_f1", "synthetic_trained_f1"):
        assert required in app_js, f"Missing authoritative Module 4 field in app.js: {required!r}"

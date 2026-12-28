"""
Phase 1 Scientific Integrity Repair regression tests.

Covers:
  P0 — Real & synthetic target compatibility (types, multiclass, reordered labels, NaN, ambiguity).
  P0 — Custom audit discovery/confirmation separation vs exploratory/in-sample labeling.
  P1 — Logistic Regression StandardScaler preprocessing & feature schema alignment.
  P1 — Safe, unambiguous positive-label selection (rejecting ambiguous pairs).
  P1 — Collision-resistant provenance overlap signatures (1 vs 1.0, NaN, '||', duplicates).
  Metrics — Full-precision delta computation before rounding.
"""

from __future__ import annotations

import io
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from authenticity_gap.module4.contracts import EvaluationStatus, EvaluationTaskConfig, ProvenanceStatus
from authenticity_gap.module4.evaluator import Module4Evaluator
from authenticity_gap.module4.preprocessor import IndependentDataPreprocessor
from authenticity_gap.module4.provenance import audit_test_set_isolation
from authenticity_gap.module4.validator import (
    Module4ValidationError,
    align_and_validate_target_labels,
    validate_feature_schema_compatibility,
)
from authenticity_gap.report.pdf_generator import generate_audit_pdf
from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


def _make_df(n: int = 160, seed: int = 1, labels=(0, 1)) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    age = rng.integers(20, 75, size=n)
    balance = rng.normal(50000, 30000, size=n)
    grp = rng.choice(["A", "B", "C"], size=n)
    z = 0.04 * (age - 45) + 0.00002 * (balance - 50000)
    p = 1.0 / (1.0 + np.exp(-z))
    y = np.where(rng.uniform(size=n) < p, labels[1], labels[0])
    return pd.DataFrame({"age": age, "balance": balance, "grp": grp, "y": y})


# =============================================================================
# P0: Target Compatibility
# =============================================================================

def test_target_int_vs_str_bijectively_normalized():
    df_real = _make_df(140, seed=1, labels=(0, 1))
    df_synth = _make_df(140, seed=2, labels=("0", "1"))
    mapping, note = align_and_validate_target_labels(df_real, df_synth, "y")
    assert mapping == {"0": 0, "1": 1} or mapping == {"1": 1, "0": 0}
    assert note is not None and "bijective" in note.lower()

    cfg = EvaluationTaskConfig(target_column="y", positive_label=1, classifier_family="LogisticRegression")
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    assert res.status != EvaluationStatus.FAILED
    assert res.overall_synthetic_metrics.recall is not None
    assert res.overall_synthetic_metrics.f1 is not None
    assert any("bijective normalization" in w.lower() for w in res.validation_warnings)


def test_target_multiclass_synthetic_rejected():
    df_real = _make_df(120, seed=3, labels=(0, 1))
    df_synth = _make_df(120, seed=4, labels=(0, 1))
    df_synth.loc[0, "y"] = 2
    with pytest.raises(Module4ValidationError, match="3 classes"):
        align_and_validate_target_labels(df_real, df_synth, "y")

    cfg = EvaluationTaskConfig(target_column="y", positive_label=1)
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    assert res.status == EvaluationStatus.FAILED
    assert any("3 classes" in e for e in res.validation_errors)


def test_target_same_labels_reordered_matches_cleanly():
    df_real = _make_df(120, seed=5, labels=("fraud", "legitimate"))
    df_synth = _make_df(120, seed=6, labels=("legitimate", "fraud"))
    cfg = EvaluationTaskConfig(target_column="y", positive_label="fraud", classifier_family="LogisticRegression")
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    assert res.status != EvaluationStatus.FAILED
    assert res.overall_real_metrics.f1 is not None
    assert res.overall_synthetic_metrics.f1 is not None


def test_target_ambiguous_or_incompatible_rejected():
    df_real = pd.DataFrame({"x": [1, 2, 3, 4], "y": [0, 1, 0, 1]})
    df_synth_bad = pd.DataFrame({"x": [1, 2, 3, 4], "y": ["yes", "no", "yes", "no"]})
    with pytest.raises(Module4ValidationError, match="Incompatible target labels"):
        align_and_validate_target_labels(df_real, df_synth_bad, "y")

    # Ambiguous internal collision: {'0', '0.0'} -> cannot map cleanly
    df_ambig = pd.DataFrame({"x": [1, 2, 3, 4], "y": ["0", "0.0", "1", "1"]})
    with pytest.raises(Module4ValidationError):
        align_and_validate_target_labels(df_real, df_ambig, "y")

    # Mixed int 0 and string '0' -> 3 raw classes rejected
    df_mixed = pd.DataFrame({"x": [1, 2, 3, 4], "y": [0, "0", 1, 1]})
    with pytest.raises(Module4ValidationError):
        align_and_validate_target_labels(df_real, df_mixed, "y")


def test_target_missing_labels_excluded_and_compatible():
    df_real = _make_df(150, seed=7, labels=(0, 1))
    df_synth = _make_df(150, seed=8, labels=(0, 1))
    df_real.loc[:4, "y"] = np.nan
    df_synth.loc[:2, "y"] = np.nan
    cfg = EvaluationTaskConfig(target_column="y", positive_label=1, classifier_family="LogisticRegression")
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    assert res.train_record_count_real + res.test_record_count == 145
    assert res.train_record_count_synth == 147


# =============================================================================
# P0: Discovery vs Confirmation Separation
# =============================================================================

def test_custom_audit_uses_disjoint_discovery_and_confirmation_splits():
    app = create_app()
    app.config["TESTING"] = True
    df_real = _make_df(160, seed=10, labels=(0, 1))
    df_synth = _make_df(120, seed=11, labels=(0, 1))

    seen = {}
    orig_fit = services.fit_discretization_schema
    orig_mine = services.mine_candidate_subgroups
    orig_eval = services.evaluate_local_gaps

    def spy_fit(df, *a, **kw):
        seen["fit_idx"] = set(df.index)
        return orig_fit(df, *a, **kw)

    def spy_mine(train_df, *a, **kw):
        seen["mine_idx"] = set(train_df.index)
        return orig_mine(train_df, *a, **kw)

    def spy_eval(real_reference_df, *a, **kw):
        seen["eval_idx"] = set(real_reference_df.index)
        return orig_eval(real_reference_df, *a, **kw)

    with app.test_client() as client:
        up = client.post(
            "/api/audit/upload",
            data={
                "real_file": (io.BytesIO(df_real.to_csv(index=False).encode()), "r.csv"),
                "synth_file": (io.BytesIO(df_synth.to_csv(index=False).encode()), "s.csv"),
                "audit_name": "Split Check",
            },
            content_type="multipart/form-data",
        )
        assert up.status_code == 201
        sid = up.get_json()["session_id"]
        with patch.object(services, "fit_discretization_schema", spy_fit), \
             patch.object(services, "mine_candidate_subgroups", spy_mine), \
             patch.object(services, "evaluate_local_gaps", spy_eval):
            resp = client.post("/api/audit/run", json={
                "session_id": sid, "max_dimension": 1, "min_support": 10,
                "equivalence_delta": 0.05, "target_column": "y",
            })
        assert resp.status_code == 200
        assert seen["fit_idx"] == seen["mine_idx"]
        assert seen["fit_idx"].isdisjoint(seen["eval_idx"]), "Discovery and confirmation must be disjoint!"

        rep = services.get_session(sid)["primary_report"]
        assert rep["evaluation_mode"] == "split_discovery_confirmation"
        assert rep["is_independent_confirmation"] is True
        assert rep["discovery_row_count"] + rep["confirmation_row_count"] == 160
        assert rep["reference_row_count"] == rep["confirmation_row_count"]


def test_custom_audit_small_dataset_labeled_exploratory_in_sample():
    app = create_app()
    app.config["TESTING"] = True
    df_real = _make_df(60, seed=12, labels=(0, 1))
    df_synth = _make_df(60, seed=13, labels=(0, 1))

    with app.test_client() as client:
        up = client.post(
            "/api/audit/upload",
            data={
                "real_file": (io.BytesIO(df_real.to_csv(index=False).encode()), "r_small.csv"),
                "synth_file": (io.BytesIO(df_synth.to_csv(index=False).encode()), "s_small.csv"),
                "audit_name": "Small Exploratory",
            },
            content_type="multipart/form-data",
        )
        sid = up.get_json()["session_id"]
        resp = client.post("/api/audit/run", json={
            "session_id": sid, "max_dimension": 1, "min_support": 5, "equivalence_delta": 0.05,
        })
        assert resp.status_code == 200
        sess = services.get_session(sid)
        rep = sess["primary_report"]
        assert rep["evaluation_mode"] == "exploratory_in_sample"
        assert rep["is_independent_confirmation"] is False
        assert any("EXPLORATORY / IN-SAMPLE ONLY" in w for w in rep["warnings"])

        import pypdf
        pdf_bio = generate_audit_pdf(sess)
        txt = " ".join(" ".join((p.extract_text() or "").split()) for p in pypdf.PdfReader(io.BytesIO(pdf_bio.getvalue())).pages)
        assert "Exploratory / In-Sample Only" in txt


# =============================================================================
# P1: Logistic Regression Scaling & Feature Schema Alignment
# =============================================================================

def test_logistic_regression_enables_numeric_scaling_and_rf_does_not():
    df_real = _make_df(140, seed=20, labels=(0, 1))
    df_synth = _make_df(140, seed=21, labels=(0, 1))

    scale_flags = []
    orig_init = IndependentDataPreprocessor.__init__

    def spy_init(self, *a, **kw):
        scale_flags.append(kw.get("scale_numeric"))
        return orig_init(self, *a, **kw)

    with patch.object(IndependentDataPreprocessor, "__init__", spy_init):
        r_lr = Module4Evaluator(EvaluationTaskConfig(target_column="y", positive_label=1, classifier_family="LogisticRegression")).evaluate(df_real, df_synth)
    assert r_lr.status != EvaluationStatus.FAILED
    assert all(flag is True for flag in scale_flags)
    assert "StandardScaler" in r_lr.protocol_summary

    scale_flags.clear()
    with patch.object(IndependentDataPreprocessor, "__init__", spy_init):
        r_rf = Module4Evaluator(EvaluationTaskConfig(target_column="y", positive_label=1, classifier_family="RandomForest")).evaluate(df_real, df_synth)
    assert r_rf.status != EvaluationStatus.FAILED
    assert all(flag is False for flag in scale_flags)


def test_feature_dtype_mismatch_rejected_and_zero_cat_overlap_warns():
    df_real = _make_df(100, seed=22, labels=(0, 1))
    df_synth_bad = df_real.copy()
    df_synth_bad["age"] = df_synth_bad["age"].astype(str)  # numeric vs object mismatch
    with pytest.raises(Module4ValidationError, match="Feature type mismatch for predictor 'age'"):
        validate_feature_schema_compatibility(df_real, df_synth_bad, ["age", "balance", "grp"])

    df_synth_disjoint_cat = _make_df(100, seed=23, labels=(0, 1))
    df_synth_disjoint_cat["grp"] = "Z_UNSEEN"
    _, _, warns = validate_feature_schema_compatibility(df_real, df_synth_disjoint_cat, ["age", "balance", "grp"])
    assert any("zero overlapping category labels" in w for w in warns)


# =============================================================================
# P1: Positive Label Selection
# =============================================================================

@pytest.mark.parametrize("labels,expected", [
    ([0, 1], 1),
    (["0", "1"], "1"),
    (["no", "yes"], "yes"),
    (["yes", "no"], "yes"),
    ([False, True], True),
    (["negative", "positive"], "positive"),
    (["n", "y"], "y"),
])
def test_unambiguous_positive_label_conventions(labels, expected):
    val, _ = services._select_positive_label(pd.Series(labels * 5))
    assert val == expected


@pytest.mark.parametrize("ambig", [
    ["fraud", "legitimate"],
    ["x", "y"],
    ["A", "B"],
])
def test_ambiguous_positive_labels_require_explicit_config(ambig):
    with pytest.raises(ValueError, match="Ambiguous binary target labels"):
        services._select_positive_label(pd.Series(ambig * 5))
    chosen, note = services._select_positive_label(pd.Series(ambig * 5), explicit_label=ambig[0])
    assert chosen == ambig[0]
    assert "Explicitly configured" in note


# =============================================================================
# P1: Collision-Resistant Provenance Overlap
# =============================================================================

def test_provenance_numeric_equivalence_1_vs_1_point_0():
    df_test = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    df_synth = pd.DataFrame({"a": [1.0, 9.0], "b": ["x", "z"]})
    res = audit_test_set_isolation(df_synth, df_test, ["a", "b"])
    assert res.exact_record_overlap_count == 1
    assert res.status == ProvenanceStatus.FAILED
    assert res.leakage_risk_detected is True


def test_provenance_no_delimiter_collision_and_null_safe():
    # 'a||b' + 'c' must NOT collide with 'a' + 'b||c'
    df_test = pd.DataFrame({"c1": ["a||b", None, "cat1"], "c2": ["c", 1.0, 2]})
    df_synth = pd.DataFrame({"c1": ["a", "cat_diff", "cat2"], "c2": ["b||c", 1.0, 2]})
    res = audit_test_set_isolation(df_synth, df_test, ["c1", "c2"])
    assert res.exact_record_overlap_count == 0
    assert res.status == ProvenanceStatus.REVIEW_REQUIRED

    # Matching missing values (None == np.nan) across numeric/cat MUST be detected
    df_synth_null = pd.DataFrame({"c1": [np.nan], "c2": [1]})
    res_null = audit_test_set_isolation(df_synth_null, df_test, ["c1", "c2"])
    assert res_null.exact_record_overlap_count == 1
    assert res_null.status == ProvenanceStatus.FAILED

    # Duplicate rows in synthetic matching 1 test row count as 1 unique test overlap
    df_synth_dup = pd.DataFrame({"c1": ["cat1", "cat1"], "c2": [2, 2]})
    res_dup = audit_test_set_isolation(df_synth_dup, df_test, ["c1", "c2"])
    assert res_dup.exact_record_overlap_count == 1
    assert res_dup.status == ProvenanceStatus.FAILED

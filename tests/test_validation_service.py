"""
Tests for Step 2 Validation Service and Analysis Readiness Engine.
Validates the 14 distinct validation cases, finding severities, escalation rules,
exact record overlap diagnostics, and resolution workflows.
"""

import pytest
import pandas as pd
import numpy as np
from authenticity_gap.web import validation_service as vs


def test_validation_clean_benchmark_dataset():
    """Clean matching datasets should pass validation with all modules eligible."""
    n = 50
    real_df = pd.DataFrame({
        "age": [25 + (i % 30) for i in range(n)],
        "job": ["admin" if i % 2 == 0 else "tech" for i in range(n)],
        "balance": [1000.0 + (i * 50) for i in range(n)],
        "y": ["yes" if i % 3 == 0 else "no" for i in range(n)]
    })
    synth_df = real_df.copy()

    report = vs.evaluate_dataset_validation(
        session_id="test_clean",
        real_df=real_df,
        synth_df=synth_df,
        target_column="y",
        domain="Banking"
    )

    assert report["validation_status"] in ["passed", "passed_with_warnings"]
    assert report["finding_counts"]["hard_blocker"] == 0
    assert report["escalation_level"] == "individual_review"

    # Core modules should be eligible
    readiness = report["readiness"]
    assert readiness[vs.MODULE_GLOBAL_FIDELITY]["state"] == vs.READINESS_ELIGIBLE
    assert readiness[vs.MODULE_LOCAL_REALITY_COVERAGE]["state"] == vs.READINESS_ELIGIBLE
    assert readiness[vs.MODULE_AUTHENTICITY_GAP]["state"] == vs.READINESS_ELIGIBLE
    assert readiness[vs.MODULE_DOWNSTREAM_UTILITY]["state"] == vs.READINESS_ELIGIBLE

    # Exact record overlap on identical datasets should be 100%
    overlap = report["record_overlap"]
    assert overlap["match_count"] == n
    assert overlap["real_pct"] == 100.0
    assert overlap["synth_pct"] == 100.0
    assert "Exact hash matching" in overlap["method"]


def test_case1_missing_required_columns():
    """Case 1: Missing mandatory feature in synthetic triggers hard blocker."""
    real_df = pd.DataFrame({
        "age": [20, 30, 40],
        "job": ["a", "b", "c"],
        "target": [0, 1, 0]
    })
    synth_df = pd.DataFrame({
        "age": [20, 30, 40],
        "job": ["a", "b", "c"],
        # 'target' is missing
    })

    report = vs.evaluate_dataset_validation(
        session_id="test_case1",
        real_df=real_df,
        synth_df=synth_df,
        target_column="target"
    )

    assert report["validation_status"] == "blocked"
    assert report["finding_counts"]["hard_blocker"] >= 1

    findings = report["findings"]
    missing_finding = next((f for f in findings if f["case_number"] == 1), None)
    assert missing_finding is not None
    assert missing_finding["severity"] == vs.SEVERITY_HARD_BLOCKER
    assert "target" in missing_finding["affected_columns"]


def test_case2_extra_columns_in_synthetic():
    """Case 2: Extra columns in synthetic require confirmation or exclusion."""
    real_df = pd.DataFrame({"age": [20, 30], "job": ["a", "b"]})
    synth_df = pd.DataFrame({
        "age": [20, 30],
        "job": ["a", "b"],
        "synthetic_artifact_col": [1, 2]
    })

    report = vs.evaluate_dataset_validation(
        session_id="test_case2",
        real_df=real_df,
        synth_df=synth_df
    )

    finding = next((f for f in report["findings"] if f["case_number"] == 2), None)
    assert finding is not None
    assert finding["severity"] == vs.SEVERITY_WARNING
    assert "synthetic_artifact_col" in finding["affected_columns"]
    assert "exclude_column" in finding["available_actions"]


def test_case3_differing_column_names_and_case():
    """Case 3: Differing column names/casing detected and flagged for normalization/mapping."""
    real_df = pd.DataFrame({"age": [20, 30], "income_usd": [50000, 60000]})
    synth_df = pd.DataFrame({"Age": [20, 30], "income": [50000, 60000]})

    report = vs.evaluate_dataset_validation(
        session_id="test_case3",
        real_df=real_df,
        synth_df=synth_df
    )

    finding = next((f for f in report["findings"] if f["case_number"] == 3), None)
    assert finding is not None
    assert "confirm_semantic_mapping" in finding["available_actions"]


def test_case4_incompatible_data_types():
    """Case 4: Incompatible types (e.g. numeric in real vs non-convertible string in synth)."""
    real_df = pd.DataFrame({"score": [1.5, 2.7, 3.9], "category": ["A", "B", "C"]})
    synth_df = pd.DataFrame({"score": ["bad_string", "unparseable", "xyz"], "category": ["A", "B", "C"]})

    report = vs.evaluate_dataset_validation(
        session_id="test_case4",
        real_df=real_df,
        synth_df=synth_df
    )

    finding = next((f for f in report["findings"] if f["case_number"] == 4), None)
    assert finding is not None
    assert finding["severity"] in [vs.SEVERITY_HARD_BLOCKER, vs.SEVERITY_WARNING]
    assert "score" in finding["affected_columns"]


def test_case5_missing_values():
    """Case 5: High missingness reports counts and rates without universal threshold."""
    real_df = pd.DataFrame({
        "feat": [1, None, None, None, None, None, None, None, None, 10],
        "cat": ["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"]
    })
    synth_df = pd.DataFrame({
        "feat": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        "cat": ["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"]
    })

    report = vs.evaluate_dataset_validation(
        session_id="test_case5",
        real_df=real_df,
        synth_df=synth_df
    )

    finding = next((f for f in report["findings"] if f["case_number"] == 5), None)
    assert finding is not None
    assert "feat" in finding["affected_columns"]
    assert "real_missing_rate" in finding["evidence"]


def test_case6_duplicate_rows():
    """Case 6: Duplicate rows reported without silent deletion."""
    real_df = pd.DataFrame({"x": [1, 1, 1, 2], "y": ["a", "a", "a", "b"]})
    synth_df = pd.DataFrame({"x": [1, 2, 3, 4], "y": ["a", "b", "c", "d"]})

    report = vs.evaluate_dataset_validation(
        session_id="test_case6",
        real_df=real_df,
        synth_df=synth_df
    )

    finding = next((f for f in report["findings"] if f["case_number"] == 6), None)
    assert finding is not None
    assert finding["evidence"]["real_duplicates"] == 2


def test_case7_invalid_values():
    """Case 7: Infinite or unexpected values detected."""
    real_df = pd.DataFrame({"x": [1.0, np.inf, 3.0], "y": ["a", "b", "c"]})
    synth_df = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": ["a", "b", "c"]})

    report = vs.evaluate_dataset_validation(
        session_id="test_case7",
        real_df=real_df,
        synth_df=synth_df
    )

    finding = next((f for f in report["findings"] if f["case_number"] == 7), None)
    assert finding is not None
    assert "x" in finding["affected_columns"]


def test_case8_empty_or_unreadable_file():
    """Case 8: Empty DataFrame generates hard blocker."""
    real_df = pd.DataFrame()
    synth_df = pd.DataFrame({"a": [1, 2]})

    report = vs.evaluate_dataset_validation(
        session_id="test_case8",
        real_df=real_df,
        synth_df=synth_df
    )

    assert report["validation_status"] == "blocked"
    finding = next((f for f in report["findings"] if f["case_number"] == 8), None)
    assert finding is not None
    assert finding["severity"] == vs.SEVERITY_HARD_BLOCKER


def test_case9_different_row_counts_informational():
    """Case 9: Different row counts is informational by default and does not block."""
    real_df = pd.DataFrame({"a": list(range(100)), "b": ["x"] * 100})
    synth_df = pd.DataFrame({"a": list(range(200)), "b": ["x"] * 200})

    report = vs.evaluate_dataset_validation(
        session_id="test_case9",
        real_df=real_df,
        synth_df=synth_df
    )

    finding = next((f for f in report["findings"] if f["case_number"] == 9), None)
    assert finding is not None
    assert finding["severity"] == vs.SEVERITY_INFORMATIONAL
    assert report["readiness"][vs.MODULE_GLOBAL_FIDELITY]["state"] == vs.READINESS_ELIGIBLE


def test_case10_insufficient_sample_size():
    """Case 10: Insufficient sample (< 30) blocks TOST equivalence and local gap mining."""
    real_df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    synth_df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})

    report = vs.evaluate_dataset_validation(
        session_id="test_case10",
        real_df=real_df,
        synth_df=synth_df
    )

    assert report["readiness"][vs.MODULE_AUTHENTICITY_GAP]["state"] == vs.READINESS_BLOCKED
    assert report["readiness"][vs.MODULE_LOCAL_REALITY_COVERAGE]["state"] == vs.READINESS_BLOCKED


def test_case12_exact_record_overlap_diagnostic():
    """Case 12: Overlap uses exact hash tuple matching without fake approximate claims."""
    real_df = pd.DataFrame({
        "id": [1, 2, 3, 4],
        "cat": ["A", "B", "C", "D"],
        "val": [10.0, 20.0, 30.0, 40.0]
    })
    # Synthetic contains 2 exact copies of real records (records 1 and 3)
    synth_df = pd.DataFrame({
        "id": [1, 99, 3, 88],
        "cat": ["A", "Z", "C", "W"],
        "val": [10.0, 99.0, 30.0, 88.0]
    })

    report = vs.evaluate_dataset_validation(
        session_id="test_case12",
        real_df=real_df,
        synth_df=synth_df
    )

    overlap = report["record_overlap"]
    assert overlap["match_count"] == 2
    assert overlap["real_pct"] == 50.0
    assert overlap["synth_pct"] == 50.0
    assert "memorization" in overlap["limitations_note"]


def test_escalation_thresholds():
    """1-4 findings -> individual_review, 5-9 -> consolidated_review, 10+ -> broad_review_recommended."""
    # Test helper function
    assert vs._calculate_escalation_level(0) == "individual_review"
    assert vs._calculate_escalation_level(3) == "individual_review"
    assert vs._calculate_escalation_level(4) == "individual_review"
    assert vs._calculate_escalation_level(5) == "consolidated_review"
    assert vs._calculate_escalation_level(9) == "consolidated_review"
    assert vs._calculate_escalation_level(10) == "broad_review_recommended"
    assert vs._calculate_escalation_level(25) == "broad_review_recommended"


def test_case14_target_cardinality_mismatch():
    """Case 14: Target variable cardinality mismatch triggers finding with plain-language guidance."""
    real_df = pd.DataFrame({
        "age": [20, 30, 40, 50],
        "outcome": ["yes", "no", "yes", "maybe"]
    })
    synth_df = pd.DataFrame({
        "age": [20, 30, 40, 50],
        "outcome": ["yes", "no", "yes", "no"]  # 'maybe' is missing
    })

    report = vs.evaluate_dataset_validation(
        session_id="test_case14",
        real_df=real_df,
        synth_df=synth_df,
        target_column="outcome"
    )

    finding = next((f for f in report["findings"] if f["case_number"] == 14), None)
    assert finding is not None
    assert finding["plain_title"] == "The outcome categories differ"
    assert "maybe" in finding["evidence"]["categories_missing_in_synthetic"]
    assert "action_state" in finding
    assert "what_observed" in finding
    assert "why_it_matters" in finding


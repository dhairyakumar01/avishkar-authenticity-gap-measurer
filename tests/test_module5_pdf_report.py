import io
import numpy as np
import pandas as pd
import pypdf
import pytest

from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.report.pdf_generator import generate_audit_pdf
from authenticity_gap.web.app import create_app
from authenticity_gap.web.services import (
    _AUDIT_SESSIONS,
    _format_global_fidelity_dict,
    get_session,
)


def _extract_pdf_text(pdf_bio: io.BytesIO) -> tuple[str, int]:
    data = pdf_bio.getvalue()
    assert data.startswith(b"%PDF-"), "Invalid PDF header"
    reader = pypdf.PdfReader(io.BytesIO(data))
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    # Normalize whitespace for reliable substring checks across line wraps
    norm = " ".join(text.split())
    return norm, len(reader.pages)


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


@pytest.fixture
def real_schema_session():
    """Custom session built with actual upstream producer schemas."""
    session_id = "test_pdf_real_schema_99"
    rng = np.random.default_rng(42)
    n = 150
    real_df = pd.DataFrame({
        "age": rng.integers(20, 80, size=n),
        "income": rng.normal(50000, 15000, size=n),
        "segment": rng.choice(["A", "B", "C"], size=n, p=[0.5, 0.3, 0.2]),
        "target": rng.choice([0, 1], size=n),
    })
    synth_df = pd.DataFrame({
        "age": rng.integers(20, 80, size=n),
        "income": rng.normal(51000, 15500, size=n),
        "segment": rng.choice(["A", "B", "C"], size=n, p=[0.48, 0.32, 0.20]),
        "target": rng.choice([0, 1], size=n),
    })

    gf_report = evaluate_global_fidelity(real_df, synth_df, random_state=42)
    gf_formatted = _format_global_fidelity_dict(gf_report)

    _AUDIT_SESSIONS[session_id] = {
        "id": session_id,
        "type": "custom",
        "name": "Custom Clinical Audit",
        "domain": "clinical",
        "created_at": "2026-12-27T12:00:00Z",
        "real_df": real_df,
        "synth_df": synth_df,
        "real_filename": "clinical_trial_reference.csv",
        "synth_filename": "clinical_trial_synthetic.csv",
        "config": {"equivalence_delta": 0.025, "random_state": 7},
        "primary_report": {
            "total_candidates_mined": 20,
            "evaluated_subgroups_count": 20,
            "inferential_subgroups_count": 15,
            "descriptive_subgroups_count": 5,
            "unsupported_subgroups_count": 0,
            "subgroup_results": [
                {
                    "subgroup": {
                        "subgroup_id": "2D_age_gt50__AND__income_lt40k",
                        "description": "age > 50 & income < 40000",
                    },
                    "support_tier": "tier_a3_inferential",
                    "reference_count": 25,
                    "synthetic_count": 5,
                    "relative_representation_ratio": 0.20,
                    "absolute_difference": -0.1333,
                    "ci_absolute_difference_95": [-0.250, -0.040],
                    "gap_p_value_adjusted_bh": 0.00012,
                    "tost_p_value_adjusted_bh": 0.999,
                    "status": "statistically_supported_underrepresented",
                }
            ],
            "summary_table": {
                "statistically_supported_missing": 0,
                "statistically_supported_underrepresented": 1,
                "statistically_supported_overrepresented": 0,
                "statistically_supported_divergence": 0,
                "statistically_supported_novel": 0,
                "statistically_supported_equivalence": 10,
                "indeterminate_evidence": 9,
            },
        },
        "global_fidelity_cache": gf_formatted,
        "utility_results": {
            "status": "completed",
            "target_column": "target",
            "trtr_baseline": {
                "balanced_accuracy": 0.74204,
                "macro_f1": 0.73504,
                "roc_auc": 0.81204,
                "pr_auc": 0.58904,
            },
            "tstr_synthetic": {
                "balanced_accuracy": 0.72801,
                "macro_f1": 0.71909,
                "roc_auc": 0.79501,
                "pr_auc": 0.56201,
            },
            "module4_result": {
                "provenance_check": {
                    "status": "passed",
                    "exact_record_overlap_count": 0,
                    "leakage_risk_detected": False,
                    "details": "Generator trained on training split only; zero exact overlaps.",
                }
            },
        },
        "status": "completed",
    }

    yield session_id, gf_formatted

    _AUDIT_SESSIONS.pop(session_id, None)


def test_empty_session_has_no_fabricated_metrics():
    """Empty session must never emit fabricated defaults, Bank Marketing examples, or verified claims."""
    text, pages = _extract_pdf_text(generate_audit_pdf({}))
    assert pages >= 1
    assert "INCOMPLETE (NO RESULTS)" in text
    assert "Not computed" in text
    assert "Unverified (not performed)" in text
    assert "No deployment conclusion" in text

    forbidden = [
        "0.8353", "0.0412", "0.0289", "0.0195", "0.0841",
        "-0.0150", "0.7280", "0.7190", "0.8120", "0.5410",
        "8.11e-10", "6.95e-70", "blue-collar", "housing = 'no'",
        "COMPLETED (VERIFIED)", "AUDIT-VERIFIED", "0 record overlaps",
        "zero train/test contamination verified",
        "High aggregate fidelity",
    ]
    for token in forbidden:
        assert token not in text, f"Unexpected fabricated/misleading token in empty PDF: {token!r}"


def test_cold_benchmark_no_fake_m1_jsd_and_real_subgroups():
    """Cold benchmark (global_fidelity_cache=None) must show real subgroups, honest M1 absence, and consistent F1 gap."""
    sess = dict(get_session("benchmark"))
    sess["global_fidelity_cache"] = None
    text, pages = _extract_pdf_text(generate_audit_pdf(sess))
    assert pages >= 2

    # Module 1 must NOT fabricate scores or JSD
    for fake in ("0.8353", "0.0412", "0.0289", "0.0195", "0.0841", "within bounds", "COMPLETED (VERIFIED)", "AUDIT-VERIFIED"):
        assert fake not in text, f"Cold benchmark leaked fabricated token: {fake!r}"
    assert "Module 1 Status: Not computed" in text

    # Module 2/3 must use actual nested descriptions & statuses, prioritized (missing first), with truncation disclosure
    assert "job=unemployed & pdays=sentinel_-1" in text
    assert "Confirmed Missing" in text
    assert "Supported Gap" not in text
    assert "Showing 10 of 2,267 evaluated subgroups" in text
    assert "2,257 omitted" in text

    # Executive Summary and Module 4 must agree on unrounded Macro F1 gap (-0.2623, NOT -0.2624 or -0.0150)
    assert "-0.0150" not in text
    assert "-0.2623" in text
    assert "-0.2624" not in text
    assert text.count("-0.2623") >= 2, "Both Executive Summary and Module 4 should report -0.2623"

    # Benchmark sample-size asymmetry must be disclosed
    assert "36,168" in text
    assert "500" in text
    assert "training-size asymmetry" in text

    # Benchmark utility_results.json has no provenance_check -> must NOT claim verified 0 overlaps
    assert "Unverified (not performed)" in text
    assert "Exact record overlap count: Not recorded" in text


def test_real_upstream_producer_schema_extraction(real_schema_session):
    """Real GlobalFidelityReport -> _format_global_fidelity_dict() metrics render accurately."""
    session_id, gf_formatted = real_schema_session
    sess = get_session(session_id)
    text, _ = _extract_pdf_text(generate_audit_pdf(sess))

    gfi_idx = gf_formatted["global_fidelity_index"]
    assert f"{gfi_idx['score']:.1f} / 100" in text
    assert f"{gfi_idx['tvd_mean']:.4f}" in text
    assert f"{gfi_idx['w_norm_mean']:.4f}" in text
    assert f"{gfi_idx['corr_err_f']:.4f}" in text
    assert "Not implemented in upstream Module 1 pipeline" in text
    assert "0.0195" not in text

    # XML characters inside subgroup description rendered intact
    assert "age > 50 & income < 40000" in text
    assert "Confirmed Underrepresented" in text
    assert "clinical_trial_reference.csv" in text
    # Dynamic config values
    assert "0.025" in text
    assert "random_state=7" in text
    # Unrounded Macro F1 diff: 0.71909 - 0.73504 = -0.01595 -> formatted -0.0160 (check consistency)
    expected_f1_gap = f"{0.71909 - 0.73504:+.4f}"
    assert text.count(expected_f1_gap) >= 2
    # Passed provenance still notes limitation
    assert "Passed (Zero Exact Overlap)" in text
    assert "differential privacy" in text


def test_zero_valued_metrics_preserved_verbatim():
    """Valid 0 / 0.0 metrics must never be skipped by falsy `or` checks."""
    sess = {
        "id": "zero_test",
        "name": "Zero Test",
        "domain": "synthetic",
        "global_fidelity_cache": {
            "global_fidelity_index": {
                "score": 0.0,
                "tvd_mean": 0.0,
                "w_norm_mean": 0.0,
                "corr_err_f": 0.0,
                "is_partially_weighted": False,
                "status": "computed",
            },
            "mean_categorical_tvd": 0.0,
        },
        "primary_report": {
            "total_candidates_mined": 0,
            "evaluated_subgroups_count": 0,
            "inferential_subgroups_count": 0,
            "descriptive_subgroups_count": 0,
            "unsupported_subgroups_count": 0,
            "summary_table": {
                "statistically_supported_missing": 0,
                "statistically_supported_underrepresented": 0,
                "statistically_supported_overrepresented": 0,
                "statistically_supported_divergence": 0,
                "statistically_supported_equivalence": 0,
            },
            "subgroup_results": [
                {
                    "subgroup": {"subgroup_id": "1D_exact", "description": "x = 0"},
                    "support_tier": "tier_a3_inferential",
                    "reference_count": 0,
                    "synthetic_count": 0,
                    "relative_representation_ratio": 0.0,
                    "absolute_difference": 0.0,
                    "ci_absolute_difference_95": [0.0, 0.0],
                    "gap_p_value_adjusted_bh": 0.0,
                    "tost_p_value_adjusted_bh": 0.0,
                    "status": "statistically_supported_equivalence",
                }
            ],
        },
    }
    text, _ = _extract_pdf_text(generate_audit_pdf(sess))
    assert "0.0 / 100" in text
    assert "0.0000" in text
    assert "0.000" in text
    assert "0.00e+00" in text
    assert "Candidates mined: 0" in text
    assert "45" not in text
    assert "0.8353" not in text
    assert "0.0412" not in text
    assert "0.0289" not in text
    assert "0.0841" not in text


def test_missing_pvalues_cis_rrs_and_formal_status_not_overwritten():
    """Missing p-values, CIs, and RRs render explicit unavailable states; RR never overrides formal status."""
    sess = {
        "id": "missing_stats",
        "name": "Missing Stats Test",
        "primary_report": {
            "total_candidates_mined": 2,
            "evaluated_subgroups_count": 2,
            "subgroup_results": [
                {
                    "subgroup": {"subgroup_id": "novel_b", "description": "cat = novel_only"},
                    "support_tier": "tier_b2_descriptive_novel",
                    "reference_count": 0,
                    "synthetic_count": 12,
                    "relative_representation_ratio": None,
                    "absolute_difference": None,
                    "ci_absolute_difference_95": None,
                    "gap_p_value_adjusted_bh": None,
                    "tost_p_value_adjusted_bh": None,
                    "status": "descriptively_novel_low_support",
                },
                {
                    "subgroup": {"subgroup_id": "under_rr65", "description": "group = minority"},
                    "support_tier": "tier_a3_inferential",
                    "reference_count": 500,
                    "synthetic_count": 325,
                    "relative_representation_ratio": 0.65,
                    "absolute_difference": -0.035,
                    "ci_absolute_difference_95": [-0.055, -0.015],
                    "gap_p_value_adjusted_bh": 0.002,
                    "tost_p_value_adjusted_bh": 0.91,
                    "status": "statistically_supported_underrepresented",
                },
            ],
        },
    }
    text, _ = _extract_pdf_text(generate_audit_pdf(sess))
    assert "Undef. (ref=0)" in text
    assert "N/A (not tested)" in text
    assert "Not avail." in text
    assert "< 0.001" not in text
    assert "[-0.010, 0.010]" not in text
    assert "Adequately Covered" not in text
    assert "Confirmed Underrepresented" in text
    assert "Novel (Low Support)" in text


@pytest.mark.parametrize("state,payload,expected", [
    ("skipped", {"status": "skipped", "reason": "No target column specified."}, "Skipped"),
    ("ineligible", {"status": "ineligible", "reason": "Target has 3 classes."}, "Ineligible"),
    ("error", {"status": "error", "message": "Solver failed to converge."}, "Error"),
    ("missing", None, "Unavailable"),
])
def test_module4_non_computed_states(state, payload, expected):
    sess = {"id": f"m4_{state}", "name": f"M4 {state}"}
    if payload is not None:
        sess["utility_results"] = payload
    text, _ = _extract_pdf_text(generate_audit_pdf(sess))
    assert f"Module 4 Status: {expected}" in text
    for fake in ("0.7280", "0.7190", "0.8120", "0.5410", "0.7150", "0.7040"):
        assert fake not in text


def test_provenance_failed_and_review_required_states():
    failed_sess = {
        "id": "prov_fail",
        "name": "Leakage Session",
        "utility_results": {
            "status": "completed",
            "trtr_baseline": {"balanced_accuracy": 0.70, "macro_f1": 0.68, "roc_auc": 0.75, "pr_auc": 0.50},
            "tstr_synthetic": {"balanced_accuracy": 0.69, "macro_f1": 0.67, "roc_auc": 0.74, "pr_auc": 0.49},
            "module4_result": {
                "provenance_check": {
                    "status": "failed",
                    "exact_record_overlap_count": 5,
                    "leakage_risk_detected": True,
                    "details": "5 identical records found in test set.",
                }
            },
        },
    }
    txt_fail, _ = _extract_pdf_text(generate_audit_pdf(failed_sess))
    assert "FAILED / RISK DETECTED" in txt_fail
    assert "Exact record overlaps: 5" in txt_fail
    assert "potentially contaminated" in txt_fail

    review_sess = {
        "id": "prov_review",
        "name": "Review Session",
        "utility_results": {
            "status": "completed",
            "trtr_baseline": {"balanced_accuracy": 0.70, "macro_f1": 0.68, "roc_auc": 0.75, "pr_auc": 0.50},
            "tstr_synthetic": {"balanced_accuracy": 0.69, "macro_f1": 0.67, "roc_auc": 0.74, "pr_auc": 0.49},
            "module4_result": {
                "provenance_check": {
                    "status": "review_required",
                    "exact_record_overlap_count": 0,
                    "leakage_risk_detected": False,
                }
            },
        },
    }
    txt_rev, _ = _extract_pdf_text(generate_audit_pdf(review_sess))
    assert "Review Required" in txt_rev
    assert "Passed (Zero Exact Overlap)" not in txt_rev
    assert "unverified" in txt_rev.lower()


def test_gfi_scale_edge_case_point_nine_is_not_90_percent():
    """GFI = 0.9 on canonical [0, 100] scale must be reported as 0.9 / 100 (LOW fidelity), never 90%."""
    sess = {
        "id": "gfi_low",
        "name": "Low GFI Session",
        "global_fidelity_cache": {
            "global_fidelity_index": {
                "score": 0.9,
                "tvd_mean": 0.85,
                "w_norm_mean": 0.92,
                "corr_err_f": 0.80,
                "status": "computed",
            }
        },
    }
    text, _ = _extract_pdf_text(generate_audit_pdf(sess))
    assert "0.9 / 100" in text
    assert "Low aggregate fidelity" in text
    assert "High aggregate fidelity" not in text
    assert "0.9000" not in text
    assert "90.0" not in text


def test_dynamic_advisory_high_fidelity_no_deletions():
    """High-GFI session with zero confirmed defects must NOT claim statistically significant deletions."""
    sess = {
        "id": "clean_high",
        "name": "Clean High Fidelity",
        "config": {"equivalence_delta": 0.015, "random_state": 42},
        "global_fidelity_cache": {
            "global_fidelity_index": {
                "score": 94.2,
                "tvd_mean": 0.02,
                "w_norm_mean": 0.05,
                "corr_err_f": 0.04,
                "status": "computed",
                "is_partially_weighted": False,
            }
        },
        "primary_report": {
            "total_candidates_mined": 10,
            "evaluated_subgroups_count": 10,
            "inferential_subgroups_count": 10,
            "descriptive_subgroups_count": 0,
            "unsupported_subgroups_count": 0,
            "summary_table": {
                "statistically_supported_missing": 0,
                "statistically_supported_underrepresented": 0,
                "statistically_supported_overrepresented": 0,
                "statistically_supported_divergence": 0,
                "statistically_supported_equivalence": 10,
            },
            "subgroup_results": [],
        },
        "utility_results": {
            "status": "completed",
            "trtr_baseline": {"balanced_accuracy": 0.80, "macro_f1": 0.79, "roc_auc": 0.88, "pr_auc": 0.70},
            "tstr_synthetic": {"balanced_accuracy": 0.795, "macro_f1": 0.785, "roc_auc": 0.875, "pr_auc": 0.695},
            "module4_result": {
                "provenance_check": {"status": "passed", "exact_record_overlap_count": 0, "leakage_risk_detected": False}
            },
        },
    }
    text, _ = _extract_pdf_text(generate_audit_pdf(sess))
    assert "COMPLETED (PROVENANCE PASSED)" in text
    assert "No statistically confirmed missing, underrepresented, overrepresented, or divergent subgroups" in text
    assert "subgroup deletions" not in text.lower()
    # Terminology checks
    assert "False Discovery Rate (FDR)" in text
    assert "distinct from family-wise error rate" in text
    assert "independent proportions" in text
    assert "Normalized Wasserstein-1 Mean" in text


def test_api_download_pdf_benchmark(client):
    res = client.get("/api/reports/pdf?session_id=benchmark")
    assert res.status_code == 200
    assert res.content_type == "application/pdf"
    assert "authenticheck_benchmark_audit_report.pdf" in res.headers.get("Content-Disposition", "")
    text, pages = _extract_pdf_text(io.BytesIO(res.data))
    assert pages >= 2
    assert "0.0195" not in text


def test_api_download_pdf_custom_session(client, real_schema_session):
    session_id, _ = real_schema_session
    res = client.get(f"/api/reports/pdf?session_id={session_id}")
    assert res.status_code == 200
    assert res.content_type == "application/pdf"
    assert f"authenticheck_{session_id}_audit_report.pdf" in res.headers.get("Content-Disposition", "")


def test_api_download_pdf_nonexistent_session(client):
    res = client.get("/api/reports/pdf?session_id=invalid_nonexistent_session_123")
    assert res.status_code == 404
    json_data = res.get_json()
    assert json_data["error"] is True
    assert "not found" in json_data["message"].lower()


def test_api_download_report_pdf_extension(client):
    res = client.get("/api/reports/download/audit_report.pdf?session_id=benchmark")
    assert res.status_code == 200
    assert res.content_type == "application/pdf"

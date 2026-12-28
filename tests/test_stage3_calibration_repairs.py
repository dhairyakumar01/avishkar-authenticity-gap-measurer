"""Phase 9 Stage 3 regression tests for scientific calibration repairs.

Covers:
- M3-F1: Age finding baseline specificity, sign-accurate prose (+ / - / 0 shift), constant/missing handling
- M3-F2: Numeric pattern findings no longer unconditionally 'Supported' on baseline; heavy-tailed/constant/small-effect handling
- M3-F3: Multiple relationship findings survive deduplication, BH FDR control, and assembly (no 1-pair cap)
- GFI-F1: Critical-defect overrides, missingness exclusion disclosure, API forwarding, and PDF wording
"""

from __future__ import annotations

import io
import math

import numpy as np
import pandas as pd
from pypdf import PdfReader

from authenticity_gap.gap_quantification import quantify_authenticity_gaps
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.report.pdf_generator import generate_audit_pdf
from authenticity_gap.web.services import _format_global_fidelity_dict


def _extract_pdf_text(buf: io.BytesIO) -> str:
    return "\n".join(pg.extract_text() or "" for pg in PdfReader(buf).pages)


def _make_baseline_pair(seed: int = 101, n: int = 800):
    rng = np.random.default_rng(seed)

    def _draw(s):
        r = np.random.default_rng(s)
        cat_a = r.choice(["a1", "a2"], size=n)
        cat_b = np.where(cat_a == "a1", r.choice(["b1", "b2"], size=n, p=[0.85, 0.15]), r.choice(["b1", "b2"], size=n, p=[0.15, 0.85]))
        cat_c = np.where(cat_a == "a1", r.choice(["c1", "c2"], size=n, p=[0.80, 0.20]), r.choice(["c1", "c2"], size=n, p=[0.20, 0.80]))
        x1 = r.normal(50.0, 10.0, size=n)
        x2 = r.exponential(20.0, size=n)
        x3 = r.lognormal(2.0, 0.8, size=n)  # skewed / heavy-tailed
        return pd.DataFrame({
            "age": r.normal(40.0, 10.0, size=n).clip(18, 90),
            "x1": x1,
            "x2": x2,
            "x3": x3,
            "cat_a": cat_a,
            "cat_b": cat_b,
            "cat_c": cat_c,
        })

    return _draw(seed), _draw(seed + 1000)


# ---------------------------------------------------------------------------
# M3-F1: Age finding calibration & sign-accurate directional prose
# ---------------------------------------------------------------------------

def test_m3_f1_age_baseline_not_supported():
    real_df, synth_df = _make_baseline_pair(seed=11, n=1000)
    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
    gq = quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf.to_dict(), domain="General")
    age_findings = [f for f in gq["findings"] if f["id"] == "finding_age_groups"]
    assert all(f["evidence_status"] != "Supported" for f in age_findings)
    assert all(f["priority"] != "High" for f in age_findings)


def test_m3_f1_age_positive_and_negative_direction_prose():
    real_df, _ = _make_baseline_pair(seed=22, n=600)

    # Positive shift (+12 years -> older)
    synth_older = real_df.copy()
    synth_older["age"] = (synth_older["age"] + 12.0).clip(18, 95)
    gf_old = evaluate_global_fidelity(real_df, synth_older, equalize_sample_size=False, domain="General")
    gq_old = quantify_authenticity_gaps(real_df, synth_older, global_fidelity=gf_old.to_dict(), domain="General")
    af_old = next(f for f in gq_old["findings"] if f["id"] == "finding_age_groups")
    assert af_old["evidence_status"] == "Supported"
    assert "older" in af_old["title"].lower()
    assert "higher average age" in af_old["how_different_summary"].lower()
    assert "fewer older" not in af_old["subtitle"].lower()
    assert af_old["reliability"]["technical_diagnostics"]["cohens_d"] > 0.5

    # Negative shift (-12 years -> younger)
    synth_younger = real_df.copy()
    synth_younger["age"] = (synth_younger["age"] - 12.0).clip(18, 95)
    gf_yng = evaluate_global_fidelity(real_df, synth_younger, equalize_sample_size=False, domain="General")
    gq_yng = quantify_authenticity_gaps(real_df, synth_younger, global_fidelity=gf_yng.to_dict(), domain="General")
    af_yng = next(f for f in gq_yng["findings"] if f["id"] == "finding_age_groups")
    assert af_yng["evidence_status"] == "Supported"
    assert "younger" in af_yng["title"].lower()
    assert "lower average age" in af_yng["how_different_summary"].lower()


def test_m3_f1_age_zero_constant_and_missing_safe():
    real_df, _ = _make_baseline_pair(seed=33, n=300)
    gf_same = evaluate_global_fidelity(real_df, real_df.copy(), equalize_sample_size=False, domain="General")
    gq_same = quantify_authenticity_gaps(real_df, real_df.copy(), global_fidelity=gf_same.to_dict(), domain="General")
    assert not any(f["id"] == "finding_age_groups" for f in gq_same["findings"])

    # Constant age column
    const_df = real_df.copy()
    const_df["age"] = 40.0
    gf_const = evaluate_global_fidelity(const_df, const_df.copy(), equalize_sample_size=False, domain="General")
    gq_const = quantify_authenticity_gaps(const_df, const_df.copy(), global_fidelity=gf_const.to_dict(), domain="General")
    assert not any(f["id"] == "finding_age_groups" for f in gq_const["findings"])

    # All-missing age column
    miss_df = real_df.copy()
    miss_df["age"] = np.nan
    gf_miss = evaluate_global_fidelity(miss_df, miss_df.copy(), equalize_sample_size=False, domain="General")
    gq_miss = quantify_authenticity_gaps(miss_df, miss_df.copy(), global_fidelity=gf_miss.to_dict(), domain="General")
    assert not any(f["id"] == "finding_age_groups" for f in gq_miss["findings"])


# ---------------------------------------------------------------------------
# M3-F2: Numeric pattern findings calibration
# ---------------------------------------------------------------------------

def test_m3_f2_numeric_baseline_not_supported_and_shift_detected():
    real_df, synth_df = _make_baseline_pair(seed=44, n=800)
    gf_base = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
    gq_base = quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf_base.to_dict(), domain="General")
    pats_base = [f for f in gq_base["findings"] if f["gap_type"] == "Different feature patterns"]
    assert all(f["evidence_status"] == "Exploratory" for f in pats_base)
    assert gq_base["audit_summary"]["supported_by_evidence"] == 0
    assert gq_base["audit_summary"]["exploratory_findings"] == len(pats_base)

    # Inject genuine shift into x1 and heavy-tailed x3
    synth_shift = synth_df.copy()
    synth_shift["x1"] = synth_shift["x1"] + 10.0  # +1.0 SD
    synth_shift["x3"] = synth_shift["x3"] * 3.0   # heavy-tailed scale shift
    gf_s = evaluate_global_fidelity(real_df, synth_shift, equalize_sample_size=False, domain="General")
    gq_s = quantify_authenticity_gaps(real_df, synth_shift, global_fidelity=gf_s.to_dict(), domain="General")
    pats_s = {f["feature"].lower(): f for f in gq_s["findings"] if f["gap_type"] == "Different feature patterns"}
    assert pats_s["x1"]["evidence_status"] == "Supported"
    assert pats_s["x3"]["evidence_status"] == "Supported"
    assert pats_s["x1"]["reliability"]["technical_diagnostics"]["ks_p_adj_bh"] < 0.05


def test_m3_f2_weak_sample_size_not_falsely_promoted():
    real_df, _ = _make_baseline_pair(seed=55, n=25)
    synth_df = real_df.copy()
    synth_df["x1"] = synth_df["x1"] + 0.5  # tiny 0.05 SD shift, underpowered
    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
    gq = quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf.to_dict(), domain="General")
    pats = [f for f in gq["findings"] if f["gap_type"] == "Different feature patterns"]
    assert all(f["evidence_status"] != "Supported" for f in pats)


# ---------------------------------------------------------------------------
# M3-F3: Multiple relationship findings survive pipeline (no 1-pair cap)
# ---------------------------------------------------------------------------

def test_m3_f3_multiple_relationship_shifts_all_reported():
    real_df, _ = _make_baseline_pair(seed=66, n=1000)
    rng = np.random.default_rng(66)
    synth_df = real_df.copy()
    # Permute cat_a -> breaks BOTH (cat_a, cat_b) AND (cat_a, cat_c) simultaneously!
    synth_df["cat_a"] = rng.permutation(synth_df["cat_a"].to_numpy())

    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
    gq = quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf.to_dict(), domain="General")
    rels = [f for f in gq["findings"] if f["gap_type"] == "Changed relationships"]
    assert len(rels) >= 2
    assert all(f["evidence_status"] == "Supported" for f in rels)
    titles = " | ".join(f["title"].lower() for f in rels)
    assert "cat_a" in titles and "cat_b" in titles and "cat_c" in titles
    assert gq["audit_summary"]["relationship_findings_shown"] == len(rels)
    assert gq["audit_summary"]["relationship_findings_total"] >= 2
    assert gq["audit_summary"]["relationship_findings_omitted"] == 0


def test_m3_f3_baseline_no_false_relationship_findings():
    real_df, synth_df = _make_baseline_pair(seed=77, n=1000)
    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
    gq = quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf.to_dict(), domain="General")
    rels = [f for f in gq["findings"] if f["gap_type"] == "Changed relationships"]
    assert all(f["evidence_status"] != "Supported" for f in rels)


# ---------------------------------------------------------------------------
# GFI-F1: Critical defect safeguards, API forwarding, and PDF messaging
# ---------------------------------------------------------------------------

def test_gfi_f1_critical_defects_flagged_and_pdf_warns_honestly():
    real_df, synth_df = _make_baseline_pair(seed=88, n=800)
    # Identical copy -> zero critical defects
    gf_id = evaluate_global_fidelity(real_df, real_df.copy(), equalize_sample_size=False, domain="General")
    assert gf_id.global_fidelity_index["score"] == 100.0
    assert gf_id.global_fidelity_index["critical_defects"]["has_critical_defects"] is False

    # Severe single-feature shift + 50% missingness (high aggregate mean GFI, severe real defects!)
    bad = synth_df.copy()
    bad["x1"] = bad["x1"] + 25.0  # +2.5 SD shift
    bad.loc[bad.index[:400], "x2"] = np.nan  # 50% MCAR missingness
    gf_bad = evaluate_global_fidelity(real_df, bad, equalize_sample_size=False, domain="General")
    assert gf_bad.global_fidelity_index["critical_defects"]["has_critical_defects"] is True
    assert math.isclose(gf_bad.summary_statistics["max_missing_rate_diff"], 0.5, rel_tol=1e-6)

    # API formatting forwards critical_defects & max_missing_rate_diff
    formatted = _format_global_fidelity_dict(gf_bad)
    assert formatted["critical_defects"]["has_critical_defects"] is True
    assert math.isclose(formatted["max_missing_rate_diff"], 0.5, rel_tol=1e-6)

    # PDF must NOT claim unqualified 'high aggregate fidelity', must warn & disclose missingness
    pdf_text = _extract_pdf_text(generate_audit_pdf({
        "id": "gfi_f1_test",
        "name": "GFI-F1 Test",
        "domain": "General",
        "global_fidelity_cache": formatted,
    }))
    assert "high aggregate fidelity" not in pdf_text.lower()
    assert "critical defect warning" in pdf_text.lower()
    assert "50.0%" in pdf_text
    assert "excluded from gfi" in pdf_text.lower()
    assert "not % authenticity" in pdf_text.lower()


def test_gfi_f1_status_not_clean_green_when_critical_defects_present():
    sess = {
        "id": "crit_green_check",
        "name": "Crit Check",
        "global_fidelity_cache": {
            "global_fidelity_index": {
                "score": 92.5,
                "tvd_mean": 0.02,
                "w_norm_mean": 0.08,
                "corr_err_f": 0.03,
                "status": "computed",
                "critical_defects": {
                    "has_critical_defects": True,
                    "missingness_shifts": [{"column": "x", "missing_rate_diff": 0.4}],
                },
            },
            "max_missing_rate_diff": 0.4,
        },
        "primary_report": {
            "total_candidates_mined": 5,
            "evaluated_subgroups_count": 5,
            "summary_table": {"statistically_supported_equivalence": 5},
            "subgroup_results": [],
        },
        "utility_results": {
            "status": "completed",
            "trtr_baseline": {"balanced_accuracy": 0.8, "macro_f1": 0.8, "roc_auc": 0.9, "pr_auc": 0.7},
            "tstr_synthetic": {"balanced_accuracy": 0.79, "macro_f1": 0.79, "roc_auc": 0.89, "pr_auc": 0.69},
            "module4_result": {"provenance_check": {"status": "passed", "exact_record_overlap_count": 0, "leakage_risk_detected": False}},
        },
    }
    pdf_text = _extract_pdf_text(generate_audit_pdf(sess))
    assert "COMPLETED (PROVENANCE PASSED)" not in pdf_text
    assert "COMPLETED WITH LIMITATIONS" in pdf_text
    assert "high aggregate fidelity" not in pdf_text.lower()

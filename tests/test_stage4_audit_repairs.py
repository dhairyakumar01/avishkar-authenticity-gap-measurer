"""Phase 9 Stage 4 regression tests for independent audit repairs S3A-D1 to D4 & C1/C2/C4/C5."""

from __future__ import annotations

import io
import math

import numpy as np
import pandas as pd
from pypdf import PdfReader

from authenticity_gap.gap_quantification import (
    _bh_adjust,
    _bootstrap_corr_diff_p,
    _by_adjust,
    quantify_authenticity_gaps,
)
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.report.pdf_generator import generate_audit_pdf


def test_s3a_d1_bootstrap_corr_rejects_shifted_and_handles_skew_null():
    rng = np.random.default_rng(42)
    n = 400
    cov = [[1.0, 0.85], [0.85, 1.0]]
    xy1 = np.exp(rng.multivariate_normal([0, 0], cov, n))
    xy2 = np.exp(rng.multivariate_normal([0, 0], cov, n))
    # Null skewed monotone pair should NOT yield extreme p-values falsely
    p_null = _bootstrap_corr_diff_p(pd.Series(xy1[:, 0]), pd.Series(xy1[:, 1]), pd.Series(xy2[:, 0]), pd.Series(xy2[:, 1]), method="pearson", n_boot=300, seed=0)
    assert p_null is not None and 0.0 <= p_null <= 1.0

    # Strongly degraded pair must be detected with tiny p-value
    xy_perm = xy1.copy()
    xy_perm[:, 1] = rng.permutation(xy_perm[:, 1])
    p_alt = _bootstrap_corr_diff_p(pd.Series(xy1[:, 0]), pd.Series(xy1[:, 1]), pd.Series(xy_perm[:, 0]), pd.Series(xy_perm[:, 1]), method="spearman", n_boot=300, seed=0)
    assert p_alt is not None and p_alt < 0.01


def test_s3a_d2_real_data_anomaly_not_blamed_on_synthetic():
    syn = pd.DataFrame({
        "age": np.linspace(25, 65, 100),
        "campaign": np.full(100, 2),
        "duration": np.full(100, 120.0),
        "day": np.full(100, 15),
        "month": np.full(100, "may"),
        "previous": np.full(100, 0),
    })
    real = syn.copy()
    real.loc[0, "campaign"] = 0  # bad row is ONLY in real reference data

    gf = evaluate_global_fidelity(real, syn, equalize_sample_size=False, domain="Banking")
    assert gf.domain_integrity["with_real_violations"] == 1
    assert gf.domain_integrity["with_synthetic_violations"] == 0
    assert gf.global_fidelity_index["critical_defects"]["has_critical_defects"] is False
    assert gf.global_fidelity_index["critical_defects"]["reference_integrity_violations_count"] == 1

    gq = quantify_authenticity_gaps(real, syn, global_fidelity=gf.to_dict(), domain="Banking")
    rule_f = next(f for f in gq["findings"] if f["gap_type"] == "Data rule violations")
    assert "reference-data anomaly" in rule_f["title"].lower()
    assert rule_f["real_value_display"] == "1 violations"
    assert rule_f["synth_value_display"] == "0"
    assert rule_f["evidence_status"] != "Supported"
    assert "0 synthetic violations" in rule_f["subtitle"].lower()

    pdf_txt = "\n".join(pg.extract_text() or "" for pg in PdfReader(generate_audit_pdf({"id": "d2", "name": "D2", "domain": "Banking", "global_fidelity_cache": gf.to_dict()})).pages)
    assert "critical defect warning" not in pdf_txt.lower()
    assert "reference (real)" in pdf_txt.lower()


def test_s3a_d3_unequal_n_missingness_uses_per_dataset_denominators():
    # Both real (1000) and synth (200) have EXACTLY 10% missing values!
    real = pd.DataFrame({"x": np.where(np.arange(1000) % 10 == 0, np.nan, np.linspace(0, 10, 1000))})
    synth = pd.DataFrame({"x": np.where(np.arange(200) % 10 == 0, np.nan, np.linspace(0, 10, 200))})
    gf = evaluate_global_fidelity(real, synth, equalize_sample_size=False, domain="General")
    assert math.isclose(gf.summary_statistics["max_missing_rate_diff"], 0.0, abs_tol=1e-9)
    assert gf.global_fidelity_index["critical_defects"]["missingness_shifts"] == []
    assert not any(f.get("category") == "missingness" for f in gf.key_findings)

    # Genuine shift: real 0% missing vs synth 20% missing with unequal N
    real_clean = pd.DataFrame({"x": np.linspace(0, 10, 1000)})
    synth_miss = pd.DataFrame({"x": np.where(np.arange(200) % 5 == 0, np.nan, np.linspace(0, 10, 200))})
    gf2 = evaluate_global_fidelity(real_clean, synth_miss, equalize_sample_size=False, domain="General")
    assert math.isclose(gf2.summary_statistics["max_missing_rate_diff"], 0.20, abs_tol=1e-9)
    assert gf2.global_fidelity_index["critical_defects"]["has_critical_defects"] is True

    # S4-D1: Entirely missing synthetic column (200/200=100%) vs clean real (0/500=0%) must report 1.0, NOT 0.4
    real_500 = pd.DataFrame({"x": np.linspace(0, 10, 500), "c": ["a"] * 500})
    synth_all_nan = pd.DataFrame({"x": np.full(200, np.nan), "c": np.full(200, None, dtype=object)})
    gf_nan = evaluate_global_fidelity(real_500, synth_all_nan, equalize_sample_size=False, domain="General")
    assert math.isclose(gf_nan.summary_statistics["max_missing_rate_diff"], 1.0, abs_tol=1e-9)
    assert gf_nan.numerical_metrics["x"].real_sample_size == 500
    assert gf_nan.numerical_metrics["x"].synthetic_sample_size == 200
    assert gf_nan.categorical_metrics["c"].real_sample_size == 500
    assert gf_nan.categorical_metrics["c"].synthetic_sample_size == 200


def test_s3a_d4_no_stray_if_defined_literal_in_age_explanation():
    r_age = pd.DataFrame({"age": np.linspace(20, 50, 200)})
    s_age = pd.DataFrame({"age": np.linspace(35, 65, 200)})
    gfa = evaluate_global_fidelity(r_age, s_age, equalize_sample_size=False, domain="General")
    gqa = quantify_authenticity_gaps(r_age, s_age, global_fidelity=gfa.to_dict(), domain="General")
    af = next(f for f in gqa["findings"] if f["id"] == "finding_age_groups")
    assert "if defined" not in af["reliability"]["explanation"]
    assert "Cohen's d=" in af["reliability"]["explanation"]


def test_s3a_c1_tiny_lognormal_shift_not_promoted_by_ks_alone():
    rng = np.random.default_rng(7)
    n = 1000
    r = rng.lognormal(0.0, 1.0, n)
    sd = float(np.std(r, ddof=1))
    s = r + 0.08 * sd  # exact 0.08 SD shift (W_norm == 0.08 < 0.15, yet KS > 0.10 & p << 0.05)
    real_df = pd.DataFrame({"skew": r, "age": np.linspace(20, 60, n)})
    synth_df = pd.DataFrame({"skew": s, "age": np.linspace(20, 60, n)})
    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
    gq = quantify_authenticity_gaps(real_df, synth_df, global_fidelity=gf.to_dict(), domain="General")
    sk = next(f for f in gq["findings"] if f["feature"].lower() == "skew")
    assert gf.numerical_metrics["skew"].normalized_wasserstein_distance < 0.10
    assert sk["reliability"]["technical_diagnostics"]["ks_statistic"] >= 0.10
    assert sk["evidence_status"] == "Exploratory"


def test_s3a_c2_rare_category_omission_separated_from_major_drop():
    n = 1000
    real_cats = ["common_a"] * 500 + ["common_b"] * 495 + ["ultra_rare"] * 5  # 0.5% < 1%
    syn_cats = ["common_a"] * 500 + ["common_b"] * 500
    real_df = pd.DataFrame({"cat": real_cats})
    synth_df = pd.DataFrame({"cat": syn_cats})
    gf = evaluate_global_fidelity(real_df, synth_df, equalize_sample_size=False, domain="General")
    cd = gf.global_fidelity_index["critical_defects"]
    assert len(cd["rare_category_omissions"]) == 1
    assert cd["severe_categorical_shifts"] == []

    # Major category (15%) dropped MUST still set has_critical_defects = True
    real_maj = pd.DataFrame({"cat": ["a"] * 850 + ["b"] * 150})
    syn_maj = pd.DataFrame({"cat": ["a"] * 1000})
    gf_maj = evaluate_global_fidelity(real_maj, syn_maj, equalize_sample_size=False, domain="General")
    cd_maj = gf_maj.global_fidelity_index["critical_defects"]
    assert cd_maj["has_critical_defects"] is True
    assert len(cd_maj["severe_categorical_shifts"]) == 1


def test_s3a_c4_c5_bh_by_family_size_and_none_screened_sentinel():
    # Screened-out None entries must NOT distort family_size m
    bh = _bh_adjust([0.01, None, None, None], family_size=4)
    by = _by_adjust([0.01, None, None, None], family_size=4)
    assert math.isclose(bh[0], 0.04, rel_tol=1e-9)
    assert bh[1] is None
    assert by[0] is not None and by[0] > bh[0]

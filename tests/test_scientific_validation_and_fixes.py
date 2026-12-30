"""Independent reference validation and regression tests for confirmed Phase 1-5 defects."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
from pypdf import PdfReader
from scipy import stats

from authenticity_gap.global_fidelity import (
    compute_association_fidelity,
    compute_global_fidelity_index,
    evaluate_global_fidelity,
)
from authenticity_gap.local_gap import (
    adjust_p_values_bh,
    adjust_p_values_by,
    newcombe_hybrid_score_interval,
    vectorized_newcombe_tost_p,
)
from authenticity_gap.module4.preprocessor import IndependentDataPreprocessor
from authenticity_gap.report.pdf_generator import generate_audit_pdf
from authenticity_gap.web import services


def test_m1_known_answer_identical_and_inverted_correlation():
    rng = np.random.default_rng(123)
    x = rng.normal(0.0, 1.0, size=300)
    y = x.copy()
    real_df = pd.DataFrame({"x": x, "y": y, "cat": np.where(x > 0, "A", "B")})

    # Identical copy -> GFI exactly 100.0
    rep_id = evaluate_global_fidelity(real_df, real_df.copy(), random_state=42)
    assert rep_id.global_fidelity_index["score"] == 100.0
    assert rep_id.global_fidelity_index["w_norm_mean"] == 0.0
    assert rep_id.global_fidelity_index["tvd_mean"] == 0.0
    assert rep_id.global_fidelity_index["corr_err_f"] == 0.0

    # Inverted linear correlation: r_real=+1.0, r_synth=-1.0 -> CorrErr_F == 1.0
    synth_inv = pd.DataFrame({"x": x, "y": -x, "cat": np.where(x > 0, "A", "B")})
    rep_inv = evaluate_global_fidelity(real_df, synth_inv, random_state=42)
    assert math.isclose(rep_inv.global_fidelity_index["num_corr_err_f"], 1.0, abs_tol=1e-4)

    # Constant column and missing values never produce NaN GFI
    real_c = real_df.copy()
    real_c["const"] = 5.0
    real_c.loc[0:9, "x"] = np.nan
    synth_c = real_c.copy()
    rep_c = evaluate_global_fidelity(real_c, synth_c, random_state=42)
    assert rep_c.global_fidelity_index["score"] is not None
    assert math.isfinite(rep_c.global_fidelity_index["score"])


def test_m1_association_pairs_prioritize_largest_shifts_and_report_all_14_col_pairs():
    rng = np.random.default_rng(7)
    n = 400
    data_r = {f"c{i:02d}": rng.normal(size=n) for i in range(12)}
    # Put a huge correlation collapse in the LAST two columns (would be dropped by old max_pairs=50)
    z = rng.normal(size=n)
    data_r["z_a"] = z
    data_r["z_b"] = z + rng.normal(scale=0.1, size=n)
    data_s = {k: v.copy() for k, v in data_r.items()}
    data_s["z_b"] = rng.normal(size=n)  # Destroy correlation completely
    df_r = pd.DataFrame(data_r)
    df_s = pd.DataFrame(data_s)

    # 1. Default cap (200) covers ALL 14*13/2 = 91 pairs without truncation
    rep = evaluate_global_fidelity(df_r, df_s, random_state=42)
    pearson_rows = [a for a in rep.association_metrics if a.metric_type == "pearson_correlation"]
    assert len(pearson_rows) == 91
    sev_rels = rep.global_fidelity_index["critical_defects"]["severe_relationship_shifts"]
    assert any("z_a" in s["pair"] and "z_b" in s["pair"] for s in sev_rels)

    # 2. Tight explicit cap STILL retains the worst shift first and emits a truncation warning
    rep_cap = evaluate_global_fidelity(df_r, df_s, max_association_pairs=5, random_state=42)
    cap_pairs = {(a.column_a, a.column_b) for a in rep_cap.association_metrics if a.metric_type == "pearson_correlation"}
    assert len(cap_pairs) == 5
    assert ("z_a", "z_b") in cap_pairs
    assert any("capped at top 5 of 91" in w for w in rep_cap.warnings)


def test_m1_equalization_warning_and_4dp_association_rounding():
    rng = np.random.default_rng(11)
    x_r = rng.normal(size=100)
    x_s = rng.normal(size=300)
    df_r = pd.DataFrame({"a": x_r, "b": 0.7 * x_r + rng.normal(scale=0.5, size=100)})
    df_s = pd.DataFrame({"a": x_s, "b": 0.2 * x_s + rng.normal(scale=0.9, size=300)})

    rep = evaluate_global_fidelity(df_r, df_s, equalize_sample_size=True, random_state=42)
    assert rep.equalized_sample_size is True
    assert rep.comparison_sample_size == 100
    assert any("Sample sizes equalized" in w for w in rep.warnings)

    fmt = services._format_global_fidelity_dict(rep)
    assert fmt["equalized_sample_size"] is True
    assert fmt["comparison_sample_size"] == 100
    assert fmt["reference_row_count"] == 100
    assert fmt["synthetic_row_count"] == 300
    # Verify 4-decimal precision preserved (not truncated to 2 decimals)
    am0 = rep.association_metrics[0]
    row_match = [r for r in fmt["association_metrics"] if r["metric_type"] == am0.metric_type and r["column1"] == am0.column_a and r["column2"] == am0.column_b][0]
    assert math.isclose(row_match["real_value"], round(float(am0.real_value), 4), abs_tol=1e-9)


def test_m2_bh_by_and_tost_ci_duality_against_scipy_reference():
    raw_p = [0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.20, 0.50, 0.90]
    av_bh = np.array(adjust_p_values_bh(raw_p))
    av_by = np.array(adjust_p_values_by(raw_p))
    sp_bh = stats.false_discovery_control(np.array(raw_p), method="bh")
    sp_by = stats.false_discovery_control(np.array(raw_p), method="by")
    assert np.allclose(av_bh, sp_bh, atol=1e-12)
    assert np.allclose(av_by, sp_by, atol=1e-12)

    delta = 0.02
    for ns, Ns, nr, Nr in [(100, 1000, 100, 1000), (400, 2000, 1600, 8000), (0, 500, 10, 500), (50, 500, 60, 500)]:
        p_tost = float(vectorized_newcombe_tost_p(np.array([ns]), Ns, np.array([nr]), Nr, delta)[0])
        lo, hi = newcombe_hybrid_score_interval(ns, Ns, nr, Nr, confidence_level=0.90)
        ci_strictly_inside = (lo > -delta) and (hi < delta)
        assert (p_tost < 0.05) == ci_strictly_inside


def test_m4_preprocessor_classifies_bool_as_categorical():
    df = pd.DataFrame({
        "num_col": [1.0, 2.0, 3.0, 4.0],
        "flag_col": [True, False, True, False],
        "cat_col": ["a", "b", "a", "b"],
    })
    prep = IndependentDataPreprocessor.create_for_dataframe(df, ["num_col", "flag_col", "cat_col"])
    assert prep.numerical_columns == ["num_col"]
    assert set(prep.categorical_columns) == {"flag_col", "cat_col"}


def test_pdf_exposes_traceable_session_id_filenames_equalization_and_defect_reasons():
    session = {
        "id": "custom_abc1234567",
        "name": "Audit: online_shoppers_real_holdout vs online_shoppers_synthetic_sdv_gc_seed42",
        "domain": "General",
        "created_at": "2026-12-30T07:25:00",
        "real_filename": "online_shoppers_real_holdout.csv",
        "synth_filename": "online_shoppers_synthetic_sdv_gc_seed42.csv",
        "real_row_count": 2466,
        "synth_row_count": 9864,
        "global_fidelity_cache": {
            "global_fidelity_index": {
                "score": 87.6,
                "w_norm_mean": 0.2654,
                "tvd_mean": 0.0106,
                "corr_err_f": 0.0492,
                "critical_defects": {
                    "has_critical_defects": True,
                    "severe_numerical_shifts": [{"column": "SpecialDay", "normalized_wasserstein_distance": 1.0}],
                    "severe_relationship_shifts": [{"pair": "BounceRates ↔ ExitRates", "absolute_difference": 0.458}],
                    "missingness_shifts": [],
                    "severe_categorical_shifts": [],
                },
            },
            "equalized_sample_size": True,
            "comparison_sample_size": 2466,
            "reference_row_count": 2466,
            "synthetic_row_count": 9864,
            "numerical_metrics": [],
            "categorical_metrics": [],
            "domain_integrity": {"with_synthetic_violations": 0, "with_real_violations": 0},
            "max_missing_rate_diff": 0.0,
        },
        "utility_results": {
            "status": "completed",
            "target_column": "Revenue",
            "positive_class": "True",
            "positive_label": "True",
            "classifier_family": "RandomForest",
            "trtr_baseline": {"roc_auc": 0.89, "pr_auc": 0.66, "balanced_accuracy": 0.72, "macro_f1": 0.76, "test_samples": 494, "training_samples": 1972},
            "tstr_synthetic": {"roc_auc": 0.84, "pr_auc": 0.61, "balanced_accuracy": 0.53, "macro_f1": 0.51, "test_samples": 494, "training_samples": 1972},
        },
    }
    pdf_bio = generate_audit_pdf(session)
    reader = PdfReader(pdf_bio)
    text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
    assert "custom_abc1234567" in text
    assert "online_shoppers_synthetic_sdv_gc_seed42.csv" in text
    assert "equalized to" in text.lower()
    assert "SpecialDay" in text
    assert "BounceRates" in text and "ExitRates" in text
    assert "positive class:" in text.lower() and "True" in text


def test_app_js_uses_parse_app_route_not_removed_parse_app_hash():
    app_js = Path("static/js/app.js").read_text(encoding="utf-8")
    assert "_parseAppHash(" not in app_js
    assert "const { view: hashRoute, sessionId: urlSid } = _parseAppRoute();" in app_js

"""
Campaign C — Authenticity Gap Quantification (Module 3) Adversarial Validation (C01-C12).
"""

from __future__ import annotations

import io
import math

import numpy as np
import pandas as pd

from authenticity_gap.gap_quantification import quantify_authenticity_gaps
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.local_gap import (
    evaluate_local_gaps,
    extract_local_reality_coverage_findings,
    fit_discretization_schema,
    mine_candidate_subgroups,
)
from authenticity_gap.web import services
from authenticity_gap.web.app import create_app
from tests.scientific_adversarial.fixtures import make_bank_like_domain_pair, make_normal_mixed_pair


def _run_m3_pipeline(r_df: pd.DataFrame, s_df: pd.DataFrame, domain: str = "General"):
    r_disc = r_df.iloc[: len(r_df) // 2].copy()
    r_conf = r_df.iloc[len(r_df) // 2 :].copy()
    num_cols = r_disc.select_dtypes(include=[np.number]).columns.tolist()
    schema = fit_discretization_schema(r_disc, numerical_columns=num_cols, num_quantiles=4)
    cands = mine_candidate_subgroups(r_disc, schema, max_dimension=2, min_training_support=10)
    lrep = evaluate_local_gaps(r_conf, s_df, schema, cands, min_desc_support=10, min_infer_support=20)
    lrc = extract_local_reality_coverage_findings(lrep, real_df=r_conf, synth_df=s_df)
    gfi = services._format_global_fidelity_dict(evaluate_global_fidelity(r_df, s_df, random_state=42))
    agq = quantify_authenticity_gaps(real_df=r_conf, synth_df=s_df, global_fidelity=gfi, local_coverage=lrc, domain=domain, session_id="adv_c")
    return gfi, lrc, agq


def test_C01_no_authenticity_gap_null_zero_supported():
    """C01: Matched null real/synth yields zero supported gaps in Module 3."""
    r_df, s_df = make_normal_mixed_pair(n=600, seed_real=1, seed_synth=2)
    _, _, agq = _run_m3_pipeline(r_df, s_df)
    assert agq["audit_summary"]["supported_by_evidence"] == 0


def test_C02_minority_subgroup_omission_detected():
    """C02: Wiping out minority category 'C' triggers supported Module 3 gap."""
    r_df, s_df = make_normal_mixed_pair(n=600, seed_real=3, seed_synth=4)
    s_df = s_df[s_df["cat"] != "C"].copy()
    _, lrc, agq = _run_m3_pipeline(r_df, s_df)
    assert agq["audit_summary"]["supported_by_evidence"] >= 1
    assert lrc["summary_banner"]["regions_flagged"] >= 1


def test_C03_majority_preserved_minority_degraded_global_masks_local():
    """C03: Removing a 10% 2D slice leaves GFI high while M2/M3 flag local omission."""
    rng = np.random.default_rng(5)
    r_df = pd.DataFrame({
        "a": rng.choice(["A0", "A1"], 800, p=[0.5, 0.5]),
        "b": rng.choice(["B0", "B1"], 800, p=[0.8, 0.2]),
        "x": rng.normal(0, 1, 800),
    })
    s_df = r_df.copy()
    s_df = s_df[~((s_df["a"] == "A1") & (s_df["b"] == "B1"))].copy()
    gfi, lrc, agq = _run_m3_pipeline(r_df, s_df)
    assert gfi["global_fidelity_index"]["score"] >= 80.0
    assert lrc["summary_banner"]["regions_flagged"] >= 1 or agq["audit_summary"]["supported_by_evidence"] >= 1


def test_C04_subgroup_frequency_distortion_detected():
    """C04: Strong numeric shift (x1 + 2 SD) triggers supported M3 findings."""
    r_df, s_df = make_normal_mixed_pair(n=600, seed_real=7, seed_synth=8)
    s_df = s_df.copy()
    s_df["x1"] = s_df["x1"] + 2.0
    _, _, agq = _run_m3_pipeline(r_df, s_df)
    assert agq["audit_summary"]["supported_by_evidence"] >= 1


def test_C05_local_distribution_shift_detected():
    """C05: Shifting x1 strictly inside cat=='B' is detected by M3."""
    r_df, s_df = make_normal_mixed_pair(n=800, seed_real=9, seed_synth=10)
    s_df = s_df.copy()
    s_df.loc[s_df["cat"] == "B", "x1"] += 3.5
    _, _, agq = _run_m3_pipeline(r_df, s_df)
    assert agq["audit_summary"]["supported_by_evidence"] >= 1


def test_C06_relationship_shift_detected_pearson_if():
    """C06: Permuting x2 preserves marginals while M3 flags supported relationship shift."""
    r_df, s_df = make_normal_mixed_pair(n=600, seed_real=11, seed_synth=12)
    s_df = s_df.copy()
    s_df["x2"] = np.random.default_rng(77).permutation(s_df["x2"].to_numpy())
    _, _, agq = _run_m3_pipeline(r_df, s_df)
    assert agq["audit_summary"]["supported_by_evidence"] >= 1


def test_C07_domain_rule_violation_surfaced():
    """C07: Synthetic negative durations produce domain integrity violation surfaced in M3."""
    r_df, s_df = make_bank_like_domain_pair(n=400, inject_neg_duration=True)
    gfi, _, agq = _run_m3_pipeline(r_df, s_df, domain="Banking")
    assert gfi["critical_defects"]["integrity_violations_count"] > 0
    assert agq["audit_summary"]["gaps_identified"] >= 1


def test_C08_sparse_subgroup_no_spurious_supported():
    """C08: Null dataset with rare 3% category does not fabricate supported M3 gap."""
    rng = np.random.default_rng(14)
    r_df = pd.DataFrame({"c": rng.choice(["M", "R"], 400, p=[0.97, 0.03]), "x": rng.normal(0, 1, 400)})
    s_df = pd.DataFrame({"c": rng.choice(["M", "R"], 400, p=[0.97, 0.03]), "x": rng.normal(0, 1, 400)})
    _, _, agq = _run_m3_pipeline(r_df, s_df)
    assert agq["audit_summary"]["supported_by_evidence"] == 0


def test_C09_overlapping_subgroups_valid_counts():
    """C09: Overlapping numeric/categorical slices produce finite non-negative counts."""
    r_df, s_df = make_normal_mixed_pair(n=400, seed_real=15, seed_synth=16)
    _, _, agq = _run_m3_pipeline(r_df, s_df)
    summ = agq["audit_summary"]
    assert summ["supported_by_evidence"] >= 0
    assert summ["gaps_identified"] >= summ["supported_by_evidence"]
    assert math.isfinite(float(summ.get("affected_features_pct", 0)))


def test_C10_confirmation_metadata_preserved_on_m3_cache_miss(tmp_path):
    """C10 (WF-D16): Evicting M3 cache must preserve evaluation_mode & confirmation-split parity."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=17, seed_synth=18)
    up = cl.post("/api/audit/upload", data={
        "real_file": (io.BytesIO(r_df.to_csv(index=False).encode()), "r.csv"),
        "synth_file": (io.BytesIO(s_df.to_csv(index=False).encode()), "s.csv"),
    }, content_type="multipart/form-data").get_json()
    sid = up["session_id"]
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    cached = cl.get(f"/api/authenticity-gap/summary?session_id={sid}").get_json()
    sess = services.get_session(sid)
    sess["gap_quantification_cache"] = None
    recomputed = cl.get(f"/api/authenticity-gap/summary?session_id={sid}").get_json()
    assert recomputed.get("evaluation_mode") == cached.get("evaluation_mode")
    assert recomputed.get("is_independent_confirmation") == cached.get("is_independent_confirmation")


def test_C11_cache_invalidation_clears_m2_and_m3(tmp_path):
    """C11 (WF-D04): Excluding a column after an audit clears M2 & M3 caches immediately."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=19, seed_synth=20)
    up = cl.post("/api/audit/upload", data={
        "real_file": (io.BytesIO(r_df.to_csv(index=False).encode()), "r.csv"),
        "synth_file": (io.BytesIO(s_df.to_csv(index=False).encode()), "s.csv"),
    }, content_type="multipart/form-data").get_json()
    sid = up["session_id"]
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    cl.post("/api/validation/resolve/exclude", json={"session_id": sid, "column": "x3"})
    sess = services.get_session(sid)
    assert sess.get("local_reality_coverage_cache") is None
    assert sess.get("gap_quantification_cache") is None
    assert sess.get("primary_report") is None
    assert sess.get("global_fidelity_cache") is None


def test_C12_empty_and_missing_values_in_m3_handled():
    """C12: Missing values across columns do not crash M3."""
    r_df, s_df = make_normal_mixed_pair(n=300, seed_real=21, seed_synth=22)
    s_df = s_df.copy()
    s_df.loc[:40, "cat"] = np.nan
    s_df.loc[:40, "x3"] = np.nan
    _, _, agq = _run_m3_pipeline(r_df, s_df)
    assert "audit_summary" in agq

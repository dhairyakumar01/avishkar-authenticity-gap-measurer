"""
Phase 3 Release-Readiness Repair regression tests (F1–F13).

Covers:
  F1  — Backend exposes evaluation_mode / is_independent_confirmation in LRC & AGQ caches; UI renders mode banner.
  F2  — app.js uses null-safe _fmtMetric (no bare .toFixed(4) crashes) and renders failure banner on status=failed.
  F3  — app.js has no hardcoded knockout delta literals (-0.0221, -0.0172, -0.0529, -0.0472).
  F4  — Standardized delta terminology (TSTR - TRTR overall, Real - Synth subgroups) across UI & PDF.
  F5  — Strict API validation for test_size and random_state (HTTP 400 on bad strings, bools, NaN, inf, out-of-range, negative).
  F6  — Module 2 LRC cache uses confirmation partition row count (not full real_eval).
  F7  — Statistically prioritized subgroup selection & visible adapter error diagnostics; validator msg propagated.
  F8  — requirements.txt declares reportlab, pypdf, xlrd; .gitignore excludes runtime dirs.
  F9  — PDF renders Module 4 binary metrics & subgroup utility summary when present.
  F11 — Cold benchmark PDF does not leave orphaned Module 2 table header on page 1.
  F12 — templates/index.html has no hardcoded random_state = 42.
  F13 — largest_observed_subgroup_delta_f1 tracks largest magnitude (including negative deltas) with no 0.0 floor.
"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pypdf
import pytest

from authenticity_gap.module4.contracts import (
    EvaluationStatus,
    EvaluationTaskConfig,
    SubgroupCondition,
    SubgroupDefinition,
    SubgroupStatus,
)
from authenticity_gap.module4.evaluator import Module4Evaluator
from authenticity_gap.report.pdf_generator import generate_audit_pdf
from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_df(n: int = 160, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 1, size=n)
    g = rng.choice(["A", "B", "C"], size=n)
    y = np.where(rng.uniform(size=n) < 1.0 / (1.0 + np.exp(-x)), 1, 0)
    return pd.DataFrame({"x": x, "g": g, "y": y})


# =============================================================================
# F5: API Input Validation
# =============================================================================

@pytest.mark.parametrize("bad_payload", [
    {"test_size": "abc"},
    {"random_state": "xyz"},
    {"test_size": True},
    {"random_state": False},
    {"test_size": "NaN"},
    {"test_size": "inf"},
    {"test_size": 0.01},
    {"test_size": 0.99},
    {"random_state": -1},
    {"random_state": 1.5},
])
def test_api_rejects_invalid_numeric_params_with_400(bad_payload):
    app = create_app()
    app.config["TESTING"] = True
    sid = "p3_api_val_sid"
    df_r = _make_df(120, seed=1)
    df_s = _make_df(120, seed=2)
    services._AUDIT_SESSIONS[sid] = {
        "id": sid, "type": "custom", "name": "Val", "domain": "test",
        "real_df": df_r, "synth_df": df_s, "status": "ready",
    }
    try:
        with app.test_client() as c:
            body = {"session_id": sid, "target_column": "y", **bad_payload}
            resp = c.post("/api/downstream-utility/evaluate", json=body)
            assert resp.status_code == 400, f"Expected 400 for {bad_payload}, got {resp.status_code}"
            assert resp.get_json()["error"] is True
    finally:
        services._AUDIT_SESSIONS.pop(sid, None)


def test_api_accepts_valid_numeric_string_params():
    app = create_app()
    app.config["TESTING"] = True
    sid = "p3_api_ok_sid"
    df_r = _make_df(120, seed=3)
    df_s = _make_df(120, seed=4)
    services._AUDIT_SESSIONS[sid] = {
        "id": sid, "type": "custom", "name": "OK", "domain": "test",
        "real_df": df_r, "synth_df": df_s, "status": "ready",
    }
    try:
        with app.test_client() as c:
            resp = c.post("/api/downstream-utility/evaluate", json={
                "session_id": sid, "target_column": "y", "test_size": "0.25", "random_state": "7",
            })
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["evaluation_seeds"] == [7]
    finally:
        services._AUDIT_SESSIONS.pop(sid, None)


# =============================================================================
# F1 & F6: Confirmation Cache Consistency & Mode Exposure
# =============================================================================

def test_lrc_cache_receives_confirmation_partition_and_mode_metadata():
    app = create_app()
    app.config["TESTING"] = True
    df_r = _make_df(160, seed=10)
    df_s = _make_df(120, seed=11)

    captured = {}
    orig_extract = services.extract_local_reality_coverage_findings

    def spy_extract(rep, real_df=None, synth_df=None):
        captured["lrc_real_len"] = len(real_df) if real_df is not None else None
        captured["rep_ref_len"] = rep.reference_row_count
        return orig_extract(rep, real_df=real_df, synth_df=synth_df)

    with app.test_client() as c:
        up = c.post(
            "/api/audit/upload",
            data={
                "real_file": (io.BytesIO(df_r.to_csv(index=False).encode()), "r.csv"),
                "synth_file": (io.BytesIO(df_s.to_csv(index=False).encode()), "s.csv"),
                "audit_name": "Cache Consistency",
            },
            content_type="multipart/form-data",
        )
        sid = up.get_json()["session_id"]
        with patch.object(services, "extract_local_reality_coverage_findings", spy_extract):
            resp = c.post("/api/audit/run", json={
                "session_id": sid, "max_dimension": 1, "min_support": 10,
                "equivalence_delta": 0.05, "target_column": "y",
            })
        assert resp.status_code == 200
        assert captured["lrc_real_len"] == captured["rep_ref_len"] == 80

        lrc = c.get(f"/api/local-reality-coverage/summary?session_id={sid}").get_json()
        assert lrc["evaluation_mode"] == "split_discovery_confirmation"
        assert lrc["is_independent_confirmation"] is True
        assert lrc["discovery_row_count"] == 80
        assert lrc["confirmation_row_count"] == 80


# =============================================================================
# F7: Subgroup Prioritization, Adapter Diagnostics & Validator Message Propagation
# =============================================================================

def test_subgroup_prioritization_and_adapter_diagnostics():
    df_r = _make_df(160, seed=20)
    df_s = _make_df(160, seed=21)

    # Place low-priority descriptive subgroup first and critical missing subgroup last
    upstream = {
        "subgroup_results": [
            {
                "subgroup": {
                    "subgroup_id": "low_prio",
                    "description": "g == 'A'",
                    "predicates": [{"column": "g", "operator": "==", "value": "A"}],
                },
                "support_tier": "tier_a2_descriptive",
                "status": "descriptive_reporting_only",
                "gap_p_value_adjusted_bh": None,
                "absolute_difference": 0.01,
            },
            {
                "subgroup": {
                    "subgroup_id": "high_prio",
                    "description": "g == 'B'",
                    "predicates": [{"column": "g", "operator": "==", "value": "B"}],
                },
                "support_tier": "tier_a3_inferential",
                "status": "statistically_supported_missing",
                "gap_p_value_adjusted_bh": 1e-6,
                "absolute_difference": -0.25,
            },
        ]
    }
    res = services._run_utility_evaluation(df_r, df_s, target_column="y", upstream_report=upstream)
    sgs = res["module4_result"]["subgroup_results"]
    assert len(sgs) == 2
    assert sgs[0]["gap_id"] == "GAP_001"
    # High-priority missing subgroup must be adapted BEFORE low-priority descriptive one
    assert "B" in sgs[0]["subgroup_definition"] or "B" in sgs[0]["subgroup_name"]

    # Adapter error is surfaced in diagnostics, not silently swallowed
    def broken_adapt(*a, **kw):
        raise RuntimeError("bad upstream dict")

    with patch("authenticity_gap.module4.adapter.adapt_upstream_subgroup", broken_adapt):
        res_err = services._run_utility_evaluation(df_r, df_s, target_column="y", upstream_report=upstream)
    assert len(res_err["subgroup_adaptation_diagnostics"]) == 2
    assert any("RuntimeError" in d for d in res_err["subgroup_adaptation_diagnostics"])


def test_invalid_subgroup_validator_message_propagated():
    df_r = _make_df(120, seed=25)
    df_s = _make_df(120, seed=26)
    bad_sg = SubgroupDefinition(
        gap_id="BAD_SG",
        name="Bad Col",
        description="references missing column",
        conditions=[SubgroupCondition("nonexistent_col", "==", 1)],
    )
    cfg = EvaluationTaskConfig(target_column="y", positive_label=1, subgroups=[bad_sg])
    res = Module4Evaluator(cfg).evaluate(df_r, df_s)
    assert len(res.subgroup_results) == 1
    assert res.subgroup_results[0].status == SubgroupStatus.INVALID_SUBGROUP_DEFINITION
    assert "nonexistent_col" in res.subgroup_results[0].status_reason
    assert any("nonexistent_col" in w for w in res.validation_warnings)


# =============================================================================
# F13: Largest Observed Subgroup Delta (No 0.0 Floor)
# =============================================================================

def test_largest_observed_subgroup_delta_handles_negative_gaps():
    df_r = _make_df(200, seed=30)
    df_s = _make_df(200, seed=31)
    sg = SubgroupDefinition(
        gap_id="SG_ALL",
        name="Group A",
        description="g == 'A'",
        conditions=[SubgroupCondition("g", "==", "A")],
    )
    cfg = EvaluationTaskConfig(
        target_column="y", positive_label=1, min_subgroup_support=5, min_positive_support=1, subgroups=[sg]
    )

    from authenticity_gap.module4.contracts import SubgroupEvaluationResult
    fake_neg = SubgroupEvaluationResult(
        gap_id="SG_NEG", subgroup_name="Neg Group", subgroup_definition="g == 'A'",
        status=SubgroupStatus.EVALUATED, status_reason=None,
        test_sample_count=40, positive_class_count=20, negative_class_count=20,
        real_predicted_positive_count=20, synthetic_predicted_positive_count=20,
        real_trained_precision=0.6, real_trained_recall=0.6, real_trained_f1=0.60,
        synthetic_trained_precision=0.85, synthetic_trained_recall=0.85, synthetic_trained_f1=0.85,
        delta_precision=-0.25, delta_recall=-0.25, delta_f1=-0.25, delta_f1_percentage_points=-25.0,
        evidence_status="No clear performance decline observed",
    )
    with patch("authenticity_gap.module4.evaluator.evaluate_single_subgroup", return_value=fake_neg):
        res = Module4Evaluator(cfg).evaluate(df_r, df_s)

    summary = res.impact_summary
    assert summary["largest_observed_subgroup_delta_f1"] == -0.25
    assert summary["largest_abs_subgroup_delta_f1"] == 0.25
    assert summary["most_negative_subgroup_delta_f1"] == -0.25
    assert summary["groups_synthetic_higher_supported"] == 1
    assert any("synthetic data scored 25.0 percentage points higher" in t["title"] for t in res.key_takeaways)


# =============================================================================
# F9 & F11: PDF Subgroup Summary & Pagination
# =============================================================================

def test_pdf_renders_module4_subgroups_and_no_orphaned_header():
    bench = dict(services.get_session("benchmark"))
    bench["global_fidelity_cache"] = None
    rd_b = pypdf.PdfReader(io.BytesIO(generate_audit_pdf(bench).getvalue()))
    p1 = " ".join((rd_b.pages[0].extract_text() or "").split())
    assert "Subgroup Definition Support Tier Ref n Synth n RR (Desc.) Formal Status Page 1" not in p1

    df_r = _make_df(160, seed=40)
    df_s = _make_df(160, seed=41)
    ut = services._run_utility_evaluation(
        df_r, df_s, target_column="y",
        upstream_report={"subgroup_results": [{"subgroup": {"subgroup_id": "gA", "description": "g == 'A'"}, "support_tier": "tier_a3_inferential", "status": "statistically_supported_underrepresented", "gap_p_value_adjusted_bh": 0.01, "absolute_difference": -0.1}]},
    )
    rd_c = pypdf.PdfReader(io.BytesIO(generate_audit_pdf({"id": "m4_sg", "name": "M4 SG", "utility_results": ut}).getvalue()))
    txt = " ".join(" ".join((p.extract_text() or "").split()) for p in rd_c.pages)
    assert "06. PREDICTIVE UTILITY" in txt.upper()
    assert "Subgroup Performance" in txt or "Subgroup" in txt
    assert "Real − Synth" in txt or "Real - Synth" in txt or "Real−Syn" in txt or "held-out real" in txt.lower()


# =============================================================================
# F1, F2, F3, F4, F8, F12: Frontend, Dependencies, & Gitignore Hygiene
# =============================================================================

def test_frontend_transparency_null_safety_and_no_hardcoded_deltas():
    app_js = (REPO_ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    html = (REPO_ROOT / "templates" / "index.html").read_text(encoding="utf-8")

    # F1
    assert "EXPLORATORY — IN-SAMPLE ONLY" in app_js
    assert "split_discovery_confirmation" in app_js
    assert 'id="lrcEvalModeBanner"' in html
    # F2
    assert "function _fmtMetric(" in app_js
    assert 'id="mod4FailureBanner"' in html
    assert "trtr.balanced_accuracy.toFixed(" not in app_js
    assert "diff.macro_f1_gap.toFixed(" not in app_js
    # F3
    for stale in ("-0.0221", "-0.0172", "-0.0529", "-0.0472"):
        assert stale not in app_js, f"Hardcoded knockout delta remains: {stale}"
    assert "Benchmark data unavailable" in app_js
    # F4 & F12
    assert "Real &minus; Synth" in html or "Real &minus; Synth" in app_js
    assert "random_state = 42" not in html
    assert 'id="mod4SeedLabel"' in html


def test_requirements_and_gitignore_updated():
    req = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    for pkg in ("reportlab", "pypdf", "xlrd"):
        assert pkg in req, f"Missing dependency in requirements.txt: {pkg}"

    gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pat in ("data/history/", "data/cache/", "data/test_uploads/", "scratch/", "server_*.log"):
        assert pat in gi, f"Missing ignore rule in .gitignore: {pat}"

"""Focused regression tests for Task 5 confirmed full-audit defects (D1, D2, D3)."""
from __future__ import annotations

import io
import numpy as np
import pandas as pd
import pytest

from authenticity_gap.local_gap import (
    extract_local_reality_coverage_findings,
    fit_discretization_schema,
    mine_candidate_subgroups,
    evaluate_local_gaps,
)
from authenticity_gap.module4.adapter import (
    adapt_upstream_subgroup,
    resolve_binned_condition,
)
from authenticity_gap.module4.contracts import EvaluationTaskConfig
from authenticity_gap.module4.evaluator import Module4Evaluator
from authenticity_gap.module4.subgroups import apply_condition, filter_subgroup_records
from authenticity_gap.module4.validator import validate_subgroup_definitions
from authenticity_gap.web import services
from authenticity_gap.web.app import create_app


# ---------------------------------------------------------------------------
# D1 — Positive-class target info, /api/audit/run, persistence & defaults
# ---------------------------------------------------------------------------


def _make_adult_like_pair(n: int = 240, seed: int = 42) -> tuple[bytes, bytes]:
    rng = np.random.default_rng(seed)
    def _build(r_shift: float = 0.0) -> pd.DataFrame:
        age = rng.integers(18, 70, size=n)
        hours = rng.integers(20, 60, size=n)
        workclass = rng.choice(["Private", "Self-emp", "Gov"], size=n, p=[0.6, 0.2, 0.2])
        logit = -2.0 + 0.04 * (age - 35) + 0.05 * (hours - 35) + r_shift
        prob = 1.0 / (1.0 + np.exp(-logit))
        income = np.where(rng.random(n) < prob, ">50K", "<=50K")
        flag = np.where(rng.random(n) < prob, 1, 0)
        return pd.DataFrame({
            "age": age,
            "hours": hours,
            "workclass": workclass,
            "income": income,
            "flag": flag,
        })
    real_csv = _build(0.0).to_csv(index=False).encode("utf-8")
    synth_csv = _build(0.2).to_csv(index=False).encode("utf-8")
    return real_csv, synth_csv


def test_d1_target_info_and_audit_run_positive_label(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    client = app.test_client()
    real_b, synth_b = _make_adult_like_pair(240)

    up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_b), "real.csv"),
            "synth_file": (io.BytesIO(synth_b), "synth.csv"),
            "audit_name": "D1 Test Audit",
            "domain": "Employment",
        },
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    sid = up.get_json()["session_id"]

    # Ambiguous binary target requires explicit positive label
    info_amb = client.get(f"/api/downstream-utility/target-info?session_id={sid}&column=income").get_json()
    assert info_amb["is_binary"] is True
    assert info_amb["classes"] == ["<=50K", ">50K"]
    assert info_amb["needs_explicit_positive_label"] is True
    assert info_amb["default_positive_label"] is None

    # Standard 0/1 binary target keeps deterministic default
    info_std = client.get(f"/api/downstream-utility/target-info?session_id={sid}&column=flag").get_json()
    assert info_std["is_binary"] is True
    assert info_std["needs_explicit_positive_label"] is False
    assert info_std["default_positive_label"] == "1"

    # Running /api/audit/run WITHOUT positive_label keeps income ineligible (never guesses)
    r_inelig = client.post(
        "/api/audit/run",
        json={"session_id": sid, "target_column": "income"},
    )
    assert r_inelig.status_code == 200
    u_inelig = client.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert u_inelig["status"] == "ineligible"

    # Running /api/audit/run WITH positive_label='>50K' completes and persists config
    r_ok = client.post(
        "/api/audit/run",
        json={"session_id": sid, "target_column": "income", "positive_label": ">50K"},
    )
    assert r_ok.status_code == 200
    u_ok = client.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert u_ok["status"] == "completed"
    assert u_ok["positive_class"] == ">50K"
    assert u_ok["trtr_baseline"]["macro_f1"] is not None

    # Simulate fresh disk reload & verify positive_class persisted
    sess_dir = tmp_path / sid
    assert (sess_dir / "session.json").exists()
    services._AUDIT_SESSIONS.pop(sid, None)
    reloaded_sid = services._load_single_session_from_disk(sess_dir)
    assert reloaded_sid == sid
    reloaded_sess = services.get_session(sid)
    assert reloaded_sess["config"]["positive_label"] == ">50K"
    assert reloaded_sess["utility_results"]["positive_class"] == ">50K"
    assert reloaded_sess["utility_results"]["status"] == "completed"


def test_d1_ad_hoc_evaluate_persists_positive_label(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    client = app.test_client()
    real_b, synth_b = _make_adult_like_pair(200)
    up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_b), "real.csv"),
            "synth_file": (io.BytesIO(synth_b), "synth.csv"),
            "audit_name": "D1 AdHoc Test",
        },
        content_type="multipart/form-data",
    )
    sid = up.get_json()["session_id"]
    ev = client.post(
        "/api/downstream-utility/evaluate",
        json={"session_id": sid, "target_column": "income", "positive_label": ">50K"},
    )
    assert ev.status_code == 200
    assert ev.get_json()["status"] == "completed"
    assert ev.get_json()["positive_class"] == ">50K"
    assert services.get_session(sid)["config"]["positive_label"] == ">50K"


# ---------------------------------------------------------------------------
# D2 — Discretized *_binned feature mapping to original columns
# ---------------------------------------------------------------------------


def test_d2_resolve_binned_interval_sentinel_and_missing():
    avail = {"age", "pdays", "workclass"}

    # (-inf, 28.0] -> age <= 28.0
    conds, ok, _ = resolve_binned_condition("age_binned", "==", "(-inf, 28.0]", avail)
    assert ok is True
    assert [(c.field, c.operator, c.value) for c in conds] == [("age", "<=", 28.0)]

    # (28.0, 37.0] -> age > 28.0 AND age <= 37.0
    conds, ok, _ = resolve_binned_condition("age_binned", "==", "(28.0, 37.0]", avail)
    assert ok is True
    assert [(c.field, c.operator, c.value) for c in conds] == [("age", ">", 28.0), ("age", "<=", 37.0)]

    # (48.0, +inf] -> age > 48.0
    conds, ok, _ = resolve_binned_condition("age_binned", "==", "(48.0, +inf]", avail)
    assert ok is True
    assert [(c.field, c.operator, c.value) for c in conds] == [("age", ">", 48.0)]

    # Disambiguated bin_<idx>_ prefix
    conds, ok, _ = resolve_binned_condition("age_binned", "==", "bin_1_(0.004, 0.008]", avail)
    assert ok is True
    assert [(c.field, c.operator, c.value) for c in conds] == [("age", ">", 0.004), ("age", "<=", 0.008)]

    # Sentinel & missing
    conds, ok, _ = resolve_binned_condition("pdays_binned", "==", "sentinel_-1", avail)
    assert ok is True and [(c.field, c.operator, c.value) for c in conds] == [("pdays", "==", -1)]
    conds, ok, _ = resolve_binned_condition("age_binned", "==", "__missing__", avail)
    assert ok is True and [(c.field, c.operator, c.value) for c in conds] == [("age", "is_null", True)]

    # Real column legitimately ending in '_binned' must NOT be rewritten
    conds, ok, _ = resolve_binned_condition("score_binned", "==", "high", {"score_binned", "score"})
    assert ok is False

    # Missing base column or unrecognized label must NOT fabricate a predicate
    conds, ok, _ = resolve_binned_condition("ghost_binned", "==", "(-inf, 10.0]", avail)
    assert ok is False
    conds, ok, _ = resolve_binned_condition("age_binned", "==", "mystery_label", avail)
    assert ok is False


def test_d2_end_to_end_binned_subgroups_evaluate_real_rows():
    rng = np.random.default_rng(7)
    n = 400
    def _df(shift: float) -> pd.DataFrame:
        age = rng.integers(18, 70, size=n).astype(float)
        # Inject one NaN to confirm __missing__ does not crash or fabricate
        age[0] = np.nan
        workclass = rng.choice(["Private", "Gov"], size=n, p=[0.6, 0.4])
        prob = 1.0 / (1.0 + np.exp(-(-1.5 + 0.04 * (np.nan_to_num(age, nan=35.0) - 35) + shift)))
        income = np.where(rng.random(n) < prob, ">50K", "<=50K")
        return pd.DataFrame({"age": age, "workclass": workclass, "income": income})

    real_df = _df(0.0)
    synth_df = _df(0.4)
    schema = fit_discretization_schema(real_df, numerical_columns=["age"], num_quantiles=4)
    cands = mine_candidate_subgroups(real_df, schema, max_dimension=2, min_training_support=10)
    local_rep = evaluate_local_gaps(real_df, synth_df, schema, cands, min_desc_support=10, min_infer_support=20)

    binned_raw = [
        sg.to_dict() for sg in local_rep.subgroup_results
        if any(p.column == "age_binned" for p in sg.subgroup.predicates)
    ]
    assert len(binned_raw) > 0

    avail = {"age", "workclass"}
    adapted = [adapt_upstream_subgroup(d, index=i + 1, available_columns=avail) for i, d in enumerate(binned_raw[:5])]
    validated = validate_subgroup_definitions(adapted, avail)
    assert all(ok for _sg, ok, _msg in validated), validated
    assert all(not sg.name.startswith("Edge Case") for sg in adapted)

    # Confirm mask counts match actual raw-column filter
    mask, err = filter_subgroup_records(real_df, adapted[0])
    assert err is None
    assert int(mask.sum()) > 0

    # Confirm Module4Evaluator evaluates non-zero real test rows (not Test n=0)
    cfg = EvaluationTaskConfig(
        target_column="income",
        positive_label=">50K",
        predictor_columns=["age", "workclass"],
        subgroups=adapted[:3],
        min_subgroup_support=10,
        min_positive_support=2,
        is_demonstration_dataset=False,
    )
    res = Module4Evaluator(cfg).evaluate(real_df, synth_df)
    assert any((sr.test_sample_count or 0) > 0 for sr in res.subgroup_results)
    assert not any("age_binned" in w for w in res.validation_warnings)


# ---------------------------------------------------------------------------
# D3 — Audit History & M2 Banner Reporting Clarity
# ---------------------------------------------------------------------------


def test_d3_m2_banner_and_history_kpis_separate_inferential_vs_descriptive():
    mock_report = {
        "total_candidates_mined": 100,
        "reference_row_count": 1000,
        "synthetic_row_count": 1000,
        "summary_table": {
            "statistically_supported_missing": 0,
            "statistically_supported_underrepresented": 0,
            "statistically_supported_overrepresented": 3,
            "statistically_supported_novel": 0,
            "statistically_supported_divergence": 55,
            "statistically_supported_equivalence": 30,
            "indeterminate_evidence": 2,
            "descriptive_gap_unconfirmed": 8,
            "descriptively_missing_unconfirmed": 0,
            "descriptively_missing_low_support": 0,
            "descriptively_novel_low_support": 0,
            "descriptive_reporting_only": 1,
            "unsupported_sample_size": 1,
        },
        "subgroup_results": [
            {
                "subgroup": {
                    "subgroup_id": f"1D_col_v{i}",
                    "dimension": 1,
                    "description": f"col = v{i}",
                    "predicates": [{"column": "col", "operator": "==", "value": f"v{i}"}],
                },
                "support_tier": "tier_a2_descriptive",
                "reference_count": 100,
                "synthetic_count": 60,
                "reference_prevalence": 0.10,
                "synthetic_prevalence": 0.06,
                "gap_p_value_adjusted_bh": 0.25,
                "status": "descriptive_gap_unconfirmed",
            }
            for i in range(8)
        ],
    }

    kpis = services._extract_report_kpis(mock_report)
    assert kpis["missing_count"] == 0
    assert kpis["underrepresented_count"] == 0
    assert kpis["overrepresented_count"] == 3
    assert kpis["divergence_count"] == 55
    assert kpis["confirmed_defects_count"] == 58
    assert kpis["equivalence_count"] == 30
    assert kpis["descriptive_unconfirmed_count"] == 8
    assert kpis["indeterminate_count"] == 2

    lrc = extract_local_reality_coverage_findings(mock_report)
    banner = lrc["summary_banner"]
    assert banner["confirmed_defects_count"] == 58
    assert banner["descriptive_unconfirmed_count"] == 8
    assert "58 confirmed defect(s)" in banner["headline"]
    assert "3 overrepresented" in banner["subtitle"]
    assert "55 divergent" in banner["subtitle"]
    assert "8 unconfirmed gap(s)" in banner["subtitle"]
    assert lrc["summary_counts"]["confirmed_equivalence"] == 30
    # Unconfirmed descriptive gaps must NOT be merged into confirmed defects
    assert lrc["summary_counts"]["confirmed_defects_total"] == 58

"""
Regression tests for Stage 2 calibration defect CAL-D01:
Descriptive-tier and borderline (0.05 <= FDR p < 0.10) LRC cards must NOT be
promoted to Module 3 'Supported' status.
"""

from __future__ import annotations

import pandas as pd

from authenticity_gap.gap_quantification import quantify_authenticity_gaps
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.local_gap import extract_local_reality_coverage_findings


def test_cal_d01_lrc_descriptive_and_borderline_not_strong():
    rep = {
        "subgroup_results": [
            {
                "subgroup": {"subgroup_id": "sg_desc", "description": "cat = A", "dimension": 1},
                "support_tier": "tier_a2_descriptive",
                "reference_count": 18,
                "synthetic_count": 6,
                "reference_prevalence": 0.18,
                "synthetic_prevalence": 0.06,
                "absolute_difference": -0.12,
                "gap_p_value_adjusted_bh": 0.03,
                "status": "descriptive_reporting_only",
            },
            {
                "subgroup": {"subgroup_id": "sg_border", "description": "cat = B", "dimension": 1},
                "support_tier": "tier_a3_inferential",
                "reference_count": 50,
                "synthetic_count": 30,
                "reference_prevalence": 0.25,
                "synthetic_prevalence": 0.15,
                "absolute_difference": -0.10,
                "gap_p_value_adjusted_bh": 0.07,
                "status": "descriptive_gap_unconfirmed",
            },
            {
                "subgroup": {"subgroup_id": "sg_conf", "description": "cat = C", "dimension": 1},
                "support_tier": "tier_a3_inferential",
                "reference_count": 60,
                "synthetic_count": 10,
                "reference_prevalence": 0.30,
                "synthetic_prevalence": 0.05,
                "absolute_difference": -0.25,
                "gap_p_value_adjusted_bh": 0.002,
                "status": "statistically_supported_underrepresented",
            },
        ]
    }
    res = extract_local_reality_coverage_findings(rep)
    by_id = {c["id"]: c["evidence_strength"] for c in res["flagged_cards"]}
    assert by_id["sg_desc"] == "Descriptive"
    assert by_id["sg_border"] == "Moderate"
    assert by_id["sg_conf"] == "Strong"


def test_cal_d01_m3_only_promotes_strong_lrc_cards_to_supported():
    rdf = pd.DataFrame({"cat": ["A"] * 60 + ["B"] * 60 + ["C"] * 80})
    sdf = pd.DataFrame({"cat": ["A"] * 60 + ["B"] * 60 + ["C"] * 80})
    gfi = evaluate_global_fidelity(rdf, sdf).to_dict()
    lrc = {
        "flagged_cards": [
            {"rank": 1, "name": "Missing Strength", "condition": "x=1", "real_pct": 20.0, "synth_pct": 10.0, "diff_pts": 10.0, "relative_gap_pct": 50.0},
            {"rank": 2, "name": "Descriptive Card", "condition": "x=2", "real_pct": 20.0, "synth_pct": 10.0, "diff_pts": 10.0, "relative_gap_pct": 50.0, "evidence_strength": "Descriptive"},
            {"rank": 3, "name": "Moderate Card", "condition": "x=3", "real_pct": 20.0, "synth_pct": 10.0, "diff_pts": 10.0, "relative_gap_pct": 50.0, "evidence_strength": "Moderate"},
            {"rank": 4, "name": "Strong Card", "condition": "x=4", "real_pct": 20.0, "synth_pct": 5.0, "diff_pts": 15.0, "relative_gap_pct": 75.0, "evidence_strength": "Strong"},
        ]
    }
    agq = quantify_authenticity_gaps(rdf, sdf, gfi, lrc, "General", "cal_d01_check")
    statuses = {f["title"].replace(" underrepresented in synthetic data", ""): f["evidence_status"] for f in agq["findings"] if f.get("gap_type") == "Groups less represented"}
    assert statuses["Missing Strength"] == "Needs review"
    assert statuses["Descriptive Card"] == "Needs review"
    assert statuses["Moderate Card"] == "Needs review"
    assert statuses["Strong Card"] == "Supported"

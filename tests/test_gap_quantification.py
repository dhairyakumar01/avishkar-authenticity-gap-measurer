import numpy as np
import pandas as pd
import pytest

from authenticity_gap.gap_quantification import quantify_authenticity_gaps
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.web import create_app


@pytest.fixture
def sample_data():
    np.random.seed(42)
    n = 1000
    real_df = pd.DataFrame({
        "age": np.random.normal(40, 10, n).clip(18, 90),
        "duration": np.random.exponential(250, n),
        "pdays": np.random.choice([-1, 99, 180], size=n, p=[0.8, 0.1, 0.1]),
        "previous": np.random.poisson(0.5, n),
        "job": np.random.choice(["admin.", "blue-collar", "technician", "student"], size=n, p=[0.3, 0.4, 0.2, 0.1]),
        "marital": np.random.choice(["married", "single", "divorced"], size=n, p=[0.6, 0.3, 0.1]),
    })
    
    synth_df = pd.DataFrame({
        "age": np.random.normal(36, 10, n).clip(18, 90),
        "duration": np.random.exponential(200, n),
        "pdays": np.random.choice([-1, 99, 180], size=n, p=[0.95, 0.03, 0.02]),
        "previous": np.random.poisson(1.2, n),
        "job": np.random.choice(["admin.", "blue-collar", "technician", "student"], size=n, p=[0.35, 0.45, 0.18, 0.02]),
        "marital": np.random.choice(["married", "single", "divorced"], size=n, p=[0.6, 0.3, 0.1]),
    })
    return real_df, synth_df


def test_quantify_authenticity_gaps_structure(sample_data):
    real_df, synth_df = sample_data
    gf_report = evaluate_global_fidelity(real_df, synth_df)
    gf = gf_report.to_dict()
    lrc = {
        "flagged_cards": [
            {
                "rank": 1,
                "name": "Students",
                "condition": "job = 'student'",
                "real_pct": 10.0,
                "synth_pct": 2.0,
                "diff_pts": 8.0,
                "relative_gap_pct": 80.0,
                "evidence_strength": "Moderate",
            }
        ]
    }

    res = quantify_authenticity_gaps(real_df, synth_df, gf, lrc, "Banking", "test_session")

    assert "audit_summary" in res
    assert "gap_types_distribution" in res
    assert "findings" in res
    assert "evidence_quality" in res
    assert "key_takeaways" in res

    # Verify audit summary keys
    summary = res["audit_summary"]
    assert "gaps_identified" in summary
    assert "supported_by_evidence" in summary
    assert "need_further_review" in summary
    assert "affected_features_pct" in summary
    assert summary["gaps_identified"] > 0
    assert summary["total_features"] == 6

    # Verify gap types distribution
    dist = res["gap_types_distribution"]
    assert "total_gaps" in dist
    assert len(dist["categories"]) == 4
    cat_names = [c["name"] for c in dist["categories"]]
    assert "Groups less represented" in cat_names
    assert "Different feature patterns" in cat_names
    assert "Changed relationships" in cat_names
    assert "Data rule violations" in cat_names


def test_quantify_authenticity_gaps_findings_details(sample_data):
    real_df, synth_df = sample_data
    gf_report = evaluate_global_fidelity(real_df, synth_df)
    gf = gf_report.to_dict()
    lrc = {
        "flagged_cards": [
            {
                "rank": 1,
                "name": "Students",
                "condition": "job = 'student'",
                "real_pct": 10.0,
                "synth_pct": 2.0,
                "diff_pts": 8.0,
                "relative_gap_pct": 80.0,
                "evidence_strength": "Moderate",
            }
        ]
    }

    res = quantify_authenticity_gaps(real_df, synth_df, gf, lrc, "Banking", "test_session")
    findings = res["findings"]

    assert len(findings) > 0
    top_finding = findings[0]
    assert "id" in top_finding
    assert "rank" in top_finding
    assert top_finding["rank"] == 1
    assert "feature_or_group" in top_finding
    assert "gap_category" in top_finding
    assert "evidence_status" in top_finding
    assert "priority" in top_finding
    assert "chart_data" in top_finding
    assert "what_found_text" in top_finding
    assert "why_might_matter" in top_finding
    assert "next_steps" in top_finding
    assert len(top_finding["next_steps"]) == 3


def test_quantify_authenticity_gaps_empty_data():
    empty_df = pd.DataFrame()
    res = quantify_authenticity_gaps(empty_df, empty_df, {}, {}, "Banking", "empty_session")

    assert res["audit_summary"]["gaps_identified"] == 0
    assert res["gap_types_distribution"]["total_gaps"] == 0
    assert len(res["findings"]) == 0
    assert len(res["key_takeaways"]) > 0


def test_authenticity_gap_api_endpoint():
    app = create_app()
    client = app.test_client()

    resp = client.get("/api/authenticity-gap/summary?session_id=benchmark")
    assert resp.status_code == 200
    data = resp.get_json()

    assert "audit_summary" in data
    assert "gap_types_distribution" in data
    assert "findings" in data
    assert "evidence_quality" in data
    assert "key_takeaways" in data

    # For benchmark dataset, verify consistency with expected reality
    summary = data["audit_summary"]
    assert summary["gaps_identified"] >= 4
    assert summary["total_features"] == 17
    assert len(data["findings"]) >= 4

    # Top finding should have structured chart data and callouts
    top = data["findings"][0]
    assert "chart_data" in top
    assert len(top["chart_data"]["labels"]) > 0

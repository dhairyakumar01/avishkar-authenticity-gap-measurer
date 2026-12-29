"""Regression tests for post-release quality hardening repairs (D-PR-01 through D-PR-07)."""
from __future__ import annotations

import collections
import re
from pathlib import Path

import numpy as np
import pandas as pd

from authenticity_gap.gap_quantification import (
    _build_pattern_label_in_prose,
    _format_feature_display_name,
)
from authenticity_gap.global_fidelity import generate_feature_interpretation
from authenticity_gap.local_gap import (
    _preserve_scientific_label,
    extract_local_reality_coverage_findings,
    fit_discretization_schema,
)
from authenticity_gap.web import services


ROOT = Path(__file__).resolve().parent.parent


def test_dpr01_m3_representation_gap_status_counts_all_gap_types() -> None:
    app_js = (ROOT / "static/js/app.js").read_text(encoding="utf-8")
    assert "_isConfirmedGapStatus" in app_js
    for token in ("divergence", "missing", "underrepresented", "overrepresented", "novel"):
        assert f's.includes("{token}")' in app_js
    # Never declare No Gaps purely on divergence==0 when descriptive diffs exist
    assert "if (nGapBars === 0 && !hasDescriptiveDiff)" in app_js
    assert "<span>Needs Review</span>" in app_js


def test_dpr02_profile_mobile_wrapping_and_stacking_css() -> None:
    css = (ROOT / "static/css/redesign.css").read_text(encoding="utf-8")
    assert "overflow-wrap: anywhere;" in css
    assert "@media (max-width: 560px)" in css
    assert "grid-column: 1 / -1;" in css


def test_dpr03_m4_ineligible_required_action_binary_exact() -> None:
    services_py = (ROOT / "src/authenticity_gap/web/services.py").read_text(encoding="utf-8")
    app_js = (ROOT / "static/js/app.js").read_text(encoding="utf-8")
    assert "at least two distinct values" not in services_py
    assert "at least two distinct values" not in app_js
    assert "exactly two distinct non-null classes" in services_py
    assert "exactly two distinct non-null classes" in app_js

    # Verify backend helper returns exact binary wording for ineligible status
    meta = services._classify_module_availability(
        module_key="downstream_utility",
        session={"lifecycle_state": "COMPLETED", "status": "completed"},
        payload={"status": "ineligible", "reason": "Target column 'quality' must have exactly 2 distinct non-null classes in real data (found 6)."},
    ) if hasattr(services, "_classify_module_availability") else None
    if meta is not None:
        assert "exactly two" in str(meta.get("required_action", "")).lower()


def test_dpr04_adaptive_mean_formatting_prevents_identical_rounding() -> None:
    msg = generate_feature_interpretation("citric_acid", True, real_mean=0.27, synth_mean=0.29)
    assert "(0.3 vs 0.3)" not in msg
    assert "(0.29 vs 0.27)" in msg

    msg_neg = generate_feature_interpretation("density", True, real_mean=0.9968, synth_mean=0.9945)
    assert msg_neg.count("1.0") < 2


def test_dpr04_local_gap_no_collapsed_zero_width_bins() -> None:
    rng = np.random.default_rng(42)
    df = pd.DataFrame({
        "concave_points_mean": rng.uniform(0.0, 0.19, size=300),
        "concave_points_worst": rng.uniform(0.02, 0.28, size=300),
        "symmetry_worst": rng.uniform(0.18, 0.44, size=300),
        "age": rng.uniform(20, 80, size=300),
    })
    schema = fit_discretization_schema(df, num_quantiles=5)
    for col, labels in schema.bin_labels.items():
        assert len(set(labels)) == len(labels), f"Duplicate bin labels for {col}: {labels}"
        for lbl in labels:
            m = re.match(r"^\(([^,]+),\s*([^]]+)\]$", lbl)
            if m and m.group(1) != "-inf" and m.group(2) != "+inf":
                assert m.group(1).strip() != m.group(2).strip(), f"Collapsed bin label for {col}: {lbl}"


def test_dpr04_scientific_label_casing_preserves_ph() -> None:
    assert _format_feature_display_name("pH") == "pH"
    assert _build_pattern_label_in_prose("pH") == "pH"
    assert _preserve_scientific_label("pH") == "pH"
    assert _format_feature_display_name("ph") == "pH"
    assert _format_feature_display_name("alcohol") == "Alcohol"
    assert _preserve_scientific_label("blood_pH_level") == "Blood pH Level"


def test_dpr05_zero_duplicate_dom_ids_and_responsive_session_select() -> None:
    html = (ROOT / "templates/index.html").read_text(encoding="utf-8")
    ids = re.findall(r'\bid="([^"]+)"', html)
    dups = {k: v for k, v in collections.Counter(ids).items() if v > 1}
    assert dups == {}, f"Duplicate HTML IDs found: {dups}"
    fors = re.findall(r'\bfor="([^"]+)"', html)
    id_set = set(ids)
    assert [f for f in fors if f not in id_set] == []

    gfi_css = (ROOT / "static/css/gfi-redesign.css").read_text(encoding="utf-8")
    assert "text-overflow: ellipsis;" in gfi_css


def test_dpr06_m2_summary_banner_reconciles_mathematically() -> None:
    subgroups = []
    for i in range(15):
        subgroups.append({
            "subgroup": {
                "subgroup_id": f"sg_{i}",
                "description": f"f{i}=val{i}",
                "predicates": [{"column": f"f{i}", "operator": "==", "value": f"val{i}"}],
            },
            "reference_count": 40,
            "synthetic_count": 5,
            "reference_prevalence": 0.20,
            "synthetic_prevalence": 0.025,
            "absolute_difference": -0.175,
            "status": "statistically_supported_divergence",
            "support_tier": "inferential",
            "gap_p_value_adjusted_bh": 0.001,
        })
    for i in range(15, 25):
        subgroups.append({
            "subgroup": {"subgroup_id": f"sg_{i}", "description": f"eq{i}=x", "predicates": []},
            "reference_count": 50,
            "synthetic_count": 50,
            "reference_prevalence": 0.25,
            "synthetic_prevalence": 0.25,
            "absolute_difference": 0.0,
            "status": "statistically_supported_equivalence",
            "support_tier": "inferential",
            "gap_p_value_adjusted_bh": 0.9,
        })
    report = {
        "subgroup_results": subgroups,
        "summary_table": {"total_candidates": 25},
        "reference_row_count": 200,
        "synthetic_row_count": 200,
    }
    res = extract_local_reality_coverage_findings(report, max_groups=8)
    b = res["summary_banner"]
    assert b["total_regions_examined"] == 25
    assert b["confirmed_defects_count"] == 15
    assert b["non_confirmed_regions_count"] == 10
    assert b["confirmed_defects_count"] + b["non_confirmed_regions_count"] == b["total_regions_examined"]
    assert b["descriptive_cards_shown"] == 8
    # Backward compatibility preserved
    assert b["regions_flagged"] == 8


def test_dpr07_step4_pipeline_explicit_module_codes() -> None:
    html = (ROOT / "templates/index.html").read_text(encoding="utf-8")
    assert "Execution Order: M1 &rarr; M2 &rarr; M4 &rarr; M3" in html
    assert "Order: M1 &rarr; M2 &rarr; M4 &rarr; M3" in html
    for code in (">M1<", ">M2<", ">M4<", ">M3<"):
        assert html.count(code) >= 2, f"Expected module badge {code} in both Step 4 strip and timeline"


def test_dpr09_mobile_nav_wraps_without_clipping() -> None:
    css = (ROOT / "static/css/redesign.css").read_text(encoding="utf-8")
    assert ".sidebar-nav .nav-item" in css
    assert "flex-wrap: wrap;" in css
    assert "overflow-x: visible;" in css
    assert "@media (max-width: 420px)" in css
    # Ensure mobile nav no longer relies on horizontal scroll overflow-x: auto
    mobile_block = css[css.index("@media (max-width: 768px)"):css.index("@media (max-width: 520px)")]
    assert "overflow-x: auto" not in mobile_block
    assert "flex-shrink: 0" not in mobile_block


def test_dpr10_nav_items_keyboard_accessible() -> None:
    app_js = (ROOT / "static/js/app.js").read_text(encoding="utf-8")
    assert 'btn.addEventListener("keydown"' in app_js
    assert 'e.key === "Enter" || e.key === " "' in app_js
    assert "activateNav(e);" in app_js


def test_dpr11_results_overview_no_tdz_iscompleted() -> None:
    app_js = (ROOT / "static/js/app.js").read_text(encoding="utf-8")
    # Ensure refreshResultsOverview never references isCompleted before its const declaration
    fn_start = app_js.index("async function refreshResultsOverview(")
    fn_body = app_js[fn_start:fn_start + 5000]
    decl_idx = fn_body.index("const isCompleted =")
    assert "!isCompleted" not in fn_body[:decl_idx], "TDZ ReferenceError: !isCompleted referenced before declaration"
    assert "const rawOverall =" in fn_body[:fn_body.index("API.getControlledUtility")]




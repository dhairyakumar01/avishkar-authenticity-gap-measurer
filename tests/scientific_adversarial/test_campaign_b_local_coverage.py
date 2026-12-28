"""
Campaign B — Local Reality Coverage (Module 2) Adversarial Validation (B01-B15).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from authenticity_gap.local_gap import (
    evaluate_local_gaps,
    fit_discretization_schema,
    mine_candidate_subgroups,
)


def _run_m2(
    real_disc: pd.DataFrame,
    real_conf: pd.DataFrame,
    synth_df: pd.DataFrame,
    max_dim: int = 2,
    min_train: int = 10,
    min_infer: int = 20,
    delta: float = 0.015,
):
    num_cols = real_disc.select_dtypes(include=[np.number]).columns.tolist()
    schema = fit_discretization_schema(real_disc, numerical_columns=num_cols, num_quantiles=4)
    cands = mine_candidate_subgroups(real_disc, schema, max_dimension=max_dim, min_training_support=min_train)
    rep = evaluate_local_gaps(
        real_reference_df=real_conf,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=cands,
        min_desc_support=min_train,
        min_infer_support=min_infer,
        equivalence_margin_delta=delta,
        fdr_q_level=0.05,
    )
    return schema, cands, rep


def _make_cat_table(n: int, seed: int, drop_rare: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    probs = [0.55, 0.35, 0.10] if not drop_rare else [0.60, 0.40, 0.0]
    return pd.DataFrame({
        "g1": rng.choice(["A", "B", "RARE"], size=n, p=probs),
        "g2": rng.choice(["X", "Y"], size=n, p=[0.5, 0.5]),
        "num": rng.normal(10.0, 2.0, size=n),
    })


def test_B01_preserved_common_patterns_no_false_missing():
    """B01: Preserved common patterns yield zero confirmed missing subgroups."""
    r = _make_cat_table(600, seed=1)
    s = _make_cat_table(600, seed=2)
    _, cands, rep = _run_m2(r.iloc[:300], r.iloc[300:], s)
    assert len(cands) > 0
    assert rep.summary_table.get("statistically_supported_missing", 0) == 0


def test_B02_missing_rare_pattern_detected():
    """B02: Completely removing a 10%-prevalence subgroup triggers statistically_supported_missing."""
    r = _make_cat_table(600, seed=3, drop_rare=False)
    s = _make_cat_table(600, seed=4, drop_rare=True)
    _, _, rep = _run_m2(r.iloc[:300], r.iloc[300:], s)
    missing = [sg for sg in rep.subgroup_results if sg.status == "statistically_supported_missing"]
    assert any("g1=RARE" in sg.subgroup.description or "RARE" in sg.subgroup.subgroup_id for sg in missing)


def test_B03_rare_pattern_preserved_low_false_positives():
    """B03: Preserving a 10% rare pattern produces zero missing/underrepresented false positives."""
    r = _make_cat_table(800, seed=5, drop_rare=False)
    s = _make_cat_table(800, seed=6, drop_rare=False)
    _, _, rep = _run_m2(r.iloc[:400], r.iloc[400:], s)
    rare_bad = [
        sg for sg in rep.subgroup_results
        if "RARE" in sg.subgroup.subgroup_id
        and sg.status in ("statistically_supported_missing", "statistically_supported_underrepresented")
    ]
    assert len(rare_bad) == 0


def test_B04_pattern_frequency_distortion_underrepresented():
    """B04: Reducing category 'B' from 35% to 8% is detected as underrepresented."""
    rng = np.random.default_rng(7)
    r = _make_cat_table(800, seed=7)
    s = pd.DataFrame({
        "g1": rng.choice(["A", "B", "RARE"], size=800, p=[0.82, 0.08, 0.10]),
        "g2": rng.choice(["X", "Y"], size=800, p=[0.5, 0.5]),
        "num": rng.normal(10.0, 2.0, size=800),
    })
    _, _, rep = _run_m2(r.iloc[:400], r.iloc[400:], s)
    under = [sg for sg in rep.subgroup_results if sg.status == "statistically_supported_underrepresented"]
    assert len(under) >= 1


def test_B05_1d_pattern_distortion_only():
    """B05: max_dim=1 restricts candidates strictly to 1D slices and detects distortion."""
    r = _make_cat_table(800, seed=9)
    s = _make_cat_table(800, seed=10, drop_rare=True)
    assert int((r.iloc[400:]["g1"] == "RARE").sum()) >= 20
    _, cands, rep = _run_m2(r.iloc[:400], r.iloc[400:], s, max_dim=1)
    assert all(c.dimension == 1 for c in cands)
    assert rep.summary_table.get("statistically_supported_missing", 0) >= 1


def test_B06_2d_conjunction_knockout_detected():
    """B06: Deleting only the 2D conjunction (g1=A & g2=X) while keeping marginals is detected."""
    rng = np.random.default_rng(11)
    r = pd.DataFrame({
        "g1": rng.choice(["A", "B"], size=1000, p=[0.5, 0.5]),
        "g2": rng.choice(["X", "Y"], size=1000, p=[0.5, 0.5]),
    })
    # Keep ~balanced marginals: only (A,Y) and (B,X)
    s = pd.DataFrame({
        "g1": ["A"] * 500 + ["B"] * 500,
        "g2": ["Y"] * 500 + ["X"] * 500,
    })
    _, _, rep = _run_m2(r.iloc[:500], r.iloc[500:], s, max_dim=2)
    missing_2d = [
        sg for sg in rep.subgroup_results
        if sg.subgroup.dimension == 2 and sg.status == "statistically_supported_missing"
    ]
    assert len(missing_2d) >= 1


def test_B07_boundary_sensitive_frozen_discretization():
    """B07: Discretization schema frozen on discovery data does not shift when confirmation shifts."""
    rng = np.random.default_rng(12)
    r_disc = pd.DataFrame({"x": rng.normal(0.0, 1.0, 300), "c": rng.choice(["A", "B"], 300)})
    schema = fit_discretization_schema(r_disc, numerical_columns=["x"], num_quantiles=4)
    edges_before = list(schema.bin_edges["x"])
    r_conf_shifted = pd.DataFrame({"x": rng.normal(100.0, 1.0, 300), "c": rng.choice(["A", "B"], 300)})
    cands = mine_candidate_subgroups(r_disc, schema, max_dimension=1, min_training_support=10)
    evaluate_local_gaps(r_conf_shifted, r_conf_shifted, schema, cands)
    edges_after = list(schema.bin_edges["x"])
    assert edges_before == edges_after


def test_B08_discovery_confirmation_sample_size_isolation():
    """B08: Report reference_row_count equals len(real_conf), not len(real_disc)+len(real_conf)."""
    r = _make_cat_table(500, seed=13)
    s = _make_cat_table(400, seed=14)
    _, _, rep = _run_m2(r.iloc[:200], r.iloc[200:], s)
    assert rep.reference_row_count == 300
    assert rep.synthetic_row_count == 400


def test_B09_discovery_only_pattern_not_confirmed():
    """B09: Pattern present ONLY in discovery (0 rows in confirmation) is not confirmed missing."""
    rng = np.random.default_rng(15)
    r_disc = pd.DataFrame({"g": ["ONLY_DISC"] * 40 + list(rng.choice(["A", "B"], 260))})
    r_conf = pd.DataFrame({"g": rng.choice(["A", "B"], 300)})
    s = pd.DataFrame({"g": rng.choice(["A", "B"], 300)})
    _, _, rep = _run_m2(r_disc, r_conf, s, max_dim=1)
    disc_sg = [sg for sg in rep.subgroup_results if "ONLY_DISC" in sg.subgroup.subgroup_id]
    assert all(sg.status != "statistically_supported_missing" for sg in disc_sg)


def test_B10_confirmation_only_pattern_not_in_frozen_candidates():
    """B10: Candidate mining strictly excludes patterns that appear only in confirmation."""
    rng = np.random.default_rng(16)
    r_disc = pd.DataFrame({"g": rng.choice(["A", "B"], 300)})
    r_conf = pd.DataFrame({"g": ["ONLY_CONF"] * 40 + list(rng.choice(["A", "B"], 260))})
    s = pd.DataFrame({"g": rng.choice(["A", "B"], 300)})
    _, cands, _ = _run_m2(r_disc, r_conf, s, max_dim=1)
    assert all("ONLY_CONF" not in c.subgroup_id for c in cands)


def test_B11_sparse_support_respects_inferential_tier():
    """B11: Subgroup with support < min_infer_support is not promoted to statistically_supported_missing."""
    rng = np.random.default_rng(17)
    r_disc = pd.DataFrame({"g": ["TINY"] * 12 + list(rng.choice(["A", "B"], 288))})
    r_conf = pd.DataFrame({"g": ["TINY"] * 6 + list(rng.choice(["A", "B"], 294))})
    s = pd.DataFrame({"g": rng.choice(["A", "B"], 300)})
    _, _, rep = _run_m2(r_disc, r_conf, s, max_dim=1, min_train=10, min_infer=20)
    tiny = [sg for sg in rep.subgroup_results if "TINY" in sg.subgroup.subgroup_id]
    assert len(tiny) >= 1
    assert all(sg.status != "statistically_supported_missing" for sg in tiny)


def test_B12_multiple_testing_bh_adjusted_ge_raw():
    """B12: BH-adjusted p-values are always >= raw p-values and bounded in [0, 1]."""
    r = _make_cat_table(600, seed=18)
    s = _make_cat_table(600, seed=19)
    _, _, rep = _run_m2(r.iloc[:300], r.iloc[300:], s)
    for sg in rep.subgroup_results:
        if sg.gap_p_value_raw is not None and sg.gap_p_value_adjusted_bh is not None:
            assert 0.0 <= sg.gap_p_value_raw <= 1.0
            assert 0.0 <= sg.gap_p_value_adjusted_bh <= 1.0
            assert sg.gap_p_value_adjusted_bh + 1e-12 >= sg.gap_p_value_raw


def test_B13_null_patterns_zero_false_supported_gaps():
    """B13: Under matched null distribution, M2 reports zero confirmed missing/underrepresented gaps."""
    r = _make_cat_table(800, seed=20)
    s = _make_cat_table(800, seed=21)
    _, _, rep = _run_m2(r.iloc[:400], r.iloc[400:], s)
    assert rep.summary_table.get("statistically_supported_missing", 0) == 0
    assert rep.summary_table.get("statistically_supported_underrepresented", 0) == 0


def test_B14_controlled_alternative_detected_via_tost_and_gap():
    """B14: Strong frequency shift rejects equivalence and flags supported gap."""
    rng = np.random.default_rng(22)
    r = pd.DataFrame({"g": rng.choice(["A", "B"], 800, p=[0.7, 0.3])})
    s = pd.DataFrame({"g": rng.choice(["A", "B"], 800, p=[0.4, 0.6])})
    _, _, rep = _run_m2(r.iloc[:400], r.iloc[400:], s, max_dim=1)
    g_a = [sg for sg in rep.subgroup_results if sg.subgroup.subgroup_id == "1D_g_A"][0]
    assert g_a.status == "statistically_supported_divergence"
    assert g_a.gap_hypothesis_rejected is True
    assert g_a.tost_hypothesis_rejected is False
    assert g_a.relative_representation_ratio > 0.25


def test_B15_degenerate_constant_column_handled_safely():
    """B15: Constant column produces zero crashes and valid summary counts."""
    r = pd.DataFrame({"const": ["Z"] * 200, "c": ["A"] * 100 + ["B"] * 100})
    s = pd.DataFrame({"const": ["Z"] * 200, "c": ["A"] * 100 + ["B"] * 100})
    _, _, rep = _run_m2(r.iloc[:100], r.iloc[100:], s, max_dim=1)
    assert rep.summary_table.get("statistically_supported_missing", 0) == 0

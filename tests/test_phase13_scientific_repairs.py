"""
Regression tests for Phase 13 scientific defect resolutions:
1. _studentized_boot_corr_diff_p: fixes monotonic_exp_H0 Pearson FPR inflation (0.200 -> 0.015)
   while keeping high power on genuine linear correlation shifts (r=0.7 -> 0.3).
2. evaluate_global_fidelity: flags suspected high-cardinality ID/free-text columns via warnings
   without silently dropping them.
3. evaluate_single_subgroup: discloses that paired bootstrap 95% CI covers fixed held-out
   test records only and omits training-split variance.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from authenticity_gap.gap_quantification import _studentized_boot_corr_diff_p
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.module4.contracts import SubgroupCondition, SubgroupDefinition
from authenticity_gap.module4.subgroups import evaluate_single_subgroup


def test_studentized_boot_pearson_monotonic_exp_null_and_power():
    rng = np.random.default_rng(1301)
    n_null = 40
    fp = 0
    for i in range(n_null):
        xr = rng.normal(size=300)
        yr = np.exp(0.9 * xr) + rng.normal(scale=0.2, size=300)
        xs = rng.normal(size=300)
        ys = np.exp(0.9 * xs) + rng.normal(scale=0.2, size=300)
        p = _studentized_boot_corr_diff_p(pd.Series(xr), pd.Series(yr), pd.Series(xs), pd.Series(ys), n_boot=199, seed=i)
        assert p is not None
        fp += int(p < 0.05)
    assert fp / n_null <= 0.10, f"Expected controlled FPR under monotonic_exp_H0, got {fp}/{n_null}"

    # Alternative r=0.7 -> 0.3 must remain high power
    hits = 0
    for i in range(20):
        zr = rng.multivariate_normal([0, 0], [[1, 0.7], [0.7, 1]], size=300)
        zs = rng.multivariate_normal([0, 0], [[1, 0.3], [0.3, 1]], size=300)
        p = _studentized_boot_corr_diff_p(
            pd.Series(zr[:, 0]), pd.Series(zr[:, 1]),
            pd.Series(zs[:, 0]), pd.Series(zs[:, 1]),
            n_boot=199, seed=100 + i,
        )
        assert p is not None
        hits += int(p < 0.05)
    assert hits / 20 >= 0.90


def test_global_fidelity_warns_on_high_cardinality_id_column():
    n = 120
    rng = np.random.default_rng(1302)
    df_r = pd.DataFrame({
        "record_id": [f"R{i:04d}" for i in range(n)],
        "val": rng.normal(size=n),
        "cat": rng.choice(["A", "B", "C"], size=n),
    })
    df_s = pd.DataFrame({
        "record_id": [f"S{i:04d}" for i in range(n)],
        "val": rng.normal(size=n),
        "cat": rng.choice(["A", "B", "C"], size=n),
    })
    rep = evaluate_global_fidelity(df_r, df_s, equalize_sample_size=False, domain="General")
    assert "record_id" in rep.categorical_metrics  # not silently dropped
    assert any("record_id" in w and "High-cardinality" in w for w in rep.warnings)


def test_subgroup_result_discloses_fixed_test_split_uncertainty_scope():
    rng = np.random.default_rng(1303)
    n = 100
    df_test = pd.DataFrame({"grp": ["A"] * n})
    y_true = rng.choice([0, 1], size=n, p=[0.5, 0.5])
    y_real = np.where(rng.random(n) < 0.85, y_true, 1 - y_true)
    y_synth = np.where(rng.random(n) < 0.80, y_true, 1 - y_true)
    sg = SubgroupDefinition(
        gap_id="sg_a",
        name="Group A",
        description="grp == A",
        conditions=[SubgroupCondition(field="grp", operator="==", value="A")],
    )
    res = evaluate_single_subgroup(sg, df_test, y_true, y_real, y_synth, pos_label=1)
    assert res.delta_f1_ci_95_low is not None
    joined = " ".join(res.limitations).lower()
    assert "fixed held-out test records only" in joined
    assert "training-split" in joined

"""
Avishkar Stage 2 — Reproducible Scientific Calibration & Statistical Validation Suite.

Runs controlled Monte Carlo experiments across Modules 1-4 WITHOUT modifying any
production source code, datasets, audit history, or recovery checkpoints.
Outputs raw JSON, summary CSV tables, and standalone SVG calibration plots to
experiments/stage2_calibration/outputs/.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from authenticity_gap.gap_quantification import (
    _studentized_boot_corr_diff_p,
    quantify_authenticity_gaps,
)
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.local_gap import (
    SubgroupDefinition,
    SubgroupPredicate,
    evaluate_local_gaps,
    extract_local_reality_coverage_findings,
    fit_discretization_schema,
    mine_candidate_subgroups,
    newcombe_hybrid_score_interval,
)
from authenticity_gap.module4 import (
    EvaluationTaskConfig,
    Module4Evaluator,
    SubgroupCondition,
    SubgroupDefinition as M4SubgroupDefinition,
)
from authenticity_gap.web import services

DEFAULT_OUT_DIR = Path(__file__).resolve().parent / "outputs"


def _stable_name_offset(name: str) -> int:
    """Deterministic cross-process seed offset (replaces PYTHONHASHSEED-dependent hash())."""
    return int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:8], 16) % 10000


def _git_info() -> Dict[str, Any]:
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--", "src/"], text=True).strip())
        return {"git_head": head, "src_working_tree_dirty": dirty}
    except Exception:
        return {"git_head": "unknown", "src_working_tree_dirty": None}


def wilson_ci(k: int, n: int, z: float = 1.95996398454) -> Tuple[float, float, float]:
    """Return (rate, low, high) using Wilson score 95% binomial CI."""
    if n <= 0:
        return 0.0, 0.0, 0.0
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return round(p, 4), round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def summary_stats(vals: List[float]) -> Dict[str, float]:
    arr = np.asarray(vals, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) == 0:
        return {"n": 0, "mean": float("nan"), "sd": float("nan"), "median": float("nan"), "q05": float("nan"), "q95": float("nan")}
    return {
        "n": int(len(arr)),
        "mean": round(float(np.mean(arr)), 4),
        "sd": round(float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0, 4),
        "median": round(float(np.median(arr)), 4),
        "q05": round(float(np.quantile(arr, 0.05)), 4),
        "q95": round(float(np.quantile(arr, 0.95)), 4),
    }


def _mixed_sample(rng: np.random.Generator, n: int, mean_shift_x1: float = 0.0, drop_cat_c: bool = False) -> pd.DataFrame:
    x1 = rng.normal(0.0, 1.0, n) + mean_shift_x1
    x2 = 0.7 * (x1 - mean_shift_x1) + rng.normal(0.0, 0.7, n)
    x3 = rng.normal(50.0, 10.0, n)
    probs = [0.625, 0.375, 0.0] if drop_cat_c else [0.5, 0.3, 0.2]
    cat = rng.choice(["A", "B", "C"], size=n, p=probs)
    logit = 1.8 * (x1 - mean_shift_x1) - 0.9 * x2 + 0.8 * (cat == "B")
    p_y = 1.0 / (1.0 + np.exp(-logit))
    y = (rng.uniform(0.0, 1.0, n) < p_y).astype(int)
    return pd.DataFrame({"x1": x1, "x2": x2, "x3": x3, "cat": cat, "y": y})


# ---------------------------------------------------------------------------
# MODULE 1: Global Statistical Fidelity
# ---------------------------------------------------------------------------

def run_m1_calibration() -> Dict[str, Any]:
    results: Dict[str, Any] = {"base_seed": 202601, "reps": 60}
    R = 60

    # 1A. Null distribution vs sample size
    null_by_n = {}
    for idx_n, n in enumerate([100, 300, 1000]):
        gfis, wns, tvds, cerrs = [], [], [], []
        crit_k = 0
        for r in range(R):
            rng = np.random.default_rng(202601 + idx_n * 1000 + r)
            rdf = _mixed_sample(rng, n)
            sdf = _mixed_sample(rng, n)
            rep = evaluate_global_fidelity(rdf, sdf, random_state=42)
            g = rep.global_fidelity_index
            gfis.append(g["score"])
            wns.append(g["w_norm_mean"])
            tvds.append(g["tvd_mean"])
            cerrs.append(g["corr_err_f"])
            if g["critical_defects"]["has_critical_defects"]:
                crit_k += 1
        rate, lo, hi = wilson_ci(crit_k, R)
        null_by_n[str(n)] = {
            "gfi": summary_stats(gfis),
            "w_norm_mean": summary_stats(wns),
            "tvd_mean": summary_stats(tvds),
            "corr_err_f": summary_stats(cerrs),
            "critical_fpr": {"k": crit_k, "n": R, "rate": rate, "ci95": [lo, hi]},
        }
    results["null_by_n"] = null_by_n

    # 1B. Mean-shift dose-response & clipping saturation (n=500, R=40)
    R_dr = 40
    dose_response = []
    for idx_d, delta in enumerate([0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0]):
        raw_ws, norm_ws, gfis = [], [], []
        sev_k = 0
        for r in range(R_dr):
            rng = np.random.default_rng(202650 + idx_d * 1000 + r)
            rdf = _mixed_sample(rng, 500)
            sdf = _mixed_sample(rng, 500)
            sdf["x1"] = sdf["x1"] + delta
            rep = evaluate_global_fidelity(rdf, sdf, random_state=42)
            m = rep.numerical_metrics["x1"]
            raw_ws.append(m.wasserstein_distance)
            norm_ws.append(m.normalized_wasserstein_distance)
            gfis.append(rep.global_fidelity_index["score"])
            if rep.global_fidelity_index["critical_defects"]["severe_numerical_shifts"]:
                sev_k += 1
        rate, lo, hi = wilson_ci(sev_k, R_dr)
        dose_response.append({
            "delta_sigma": delta,
            "raw_w_x1": summary_stats(raw_ws),
            "norm_w_x1": summary_stats(norm_ws),
            "gfi": summary_stats(gfis),
            "severe_num_power": {"k": sev_k, "n": R_dr, "rate": rate, "ci95": [lo, hi]},
        })
    results["mean_shift_dose_response"] = dose_response

    # 1C. Distributional shape, association, categorical, and masking scenarios (R=40, n=500)
    scenarios = {}
    R_s = 40

    def _eval_scenario(name: str, builder):
        gfis, crit_k, aux = [], 0, []
        for r in range(R_s):
            rng = np.random.default_rng(203000 + _stable_name_offset(name) + r)
            rdf, sdf = builder(rng)
            rep = evaluate_global_fidelity(rdf, sdf, random_state=42)
            g = rep.global_fidelity_index
            gfis.append(g["score"])
            if g["critical_defects"]["has_critical_defects"]:
                crit_k += 1
            aux.append(g.get("corr_err_f") or 0.0)
        rate, lo, hi = wilson_ci(crit_k, R_s)
        scenarios[name] = {
            "gfi": summary_stats(gfis),
            "corr_err_f": summary_stats(aux),
            "critical_rate": {"k": crit_k, "n": R_s, "rate": rate, "ci95": [lo, hi]},
        }

    def _var2(rng):
        return pd.DataFrame({"x": rng.normal(0, 1, 500), "c": rng.choice(["A", "B"], 500)}), pd.DataFrame({"x": rng.normal(0, 2, 500), "c": rng.choice(["A", "B"], 500)})

    def _var4(rng):
        return pd.DataFrame({"x": rng.normal(0, 1, 500), "c": rng.choice(["A", "B"], 500)}), pd.DataFrame({"x": rng.normal(0, 4, 500), "c": rng.choice(["A", "B"], 500)})

    def _skew_matched(rng):
        return pd.DataFrame({"x": rng.normal(1.0, 1.0, 500)}), pd.DataFrame({"x": rng.exponential(1.0, 500)})

    def _tail5(rng):
        r = rng.normal(0, 1, 500); s = rng.normal(0, 1, 500); s[:25] = 10.0
        return pd.DataFrame({"x": r}), pd.DataFrame({"x": s})

    def _bimodal_shift(rng):
        c1 = rng.choice([0, 1], 500); c2 = rng.choice([0, 1], 500)
        return (
            pd.DataFrame({"x": np.where(c1 == 0, rng.normal(-4, 1, 500), rng.normal(4, 1, 500))}),
            pd.DataFrame({"x": np.where(c2 == 0, rng.normal(-4, 1, 500), rng.normal(8, 1, 500))}),
        )

    def _corr_null(rng):
        x1 = rng.normal(0, 1, 500); x2 = rng.normal(0, 1, 500)
        return pd.DataFrame({"x": x1, "y": 0.7 * x1 + rng.normal(0, 0.71, 500)}), pd.DataFrame({"x": x2, "y": 0.7 * x2 + rng.normal(0, 0.71, 500)})

    def _corr_broken(rng):
        x1 = rng.normal(0, 1, 500); x2 = rng.normal(0, 1, 500)
        return pd.DataFrame({"x": x1, "y": 0.7 * x1 + rng.normal(0, 0.71, 500)}), pd.DataFrame({"x": x2, "y": rng.normal(0, 1, 500)})

    def _corr_reversal(rng):
        x1 = rng.normal(0, 1, 500); x2 = rng.normal(0, 1, 500)
        return pd.DataFrame({"x": x1, "y": 0.7 * x1 + rng.normal(0, 0.71, 500)}), pd.DataFrame({"x": x2, "y": -0.7 * x2 + rng.normal(0, 0.71, 500)})

    def _quad_broken(rng):
        x1 = rng.normal(0, 1, 500); x2 = rng.normal(0, 1, 500)
        return pd.DataFrame({"x": x1, "y": x1 ** 2}), pd.DataFrame({"x": x2, "y": rng.permutation(x2 ** 2)})

    def _xor3_broken(rng):
        a1 = rng.choice([0, 1], 500); b1 = rng.choice([0, 1], 500); c1 = a1 ^ b1
        a2 = rng.choice([0, 1], 500); b2 = rng.choice([0, 1], 500); c2 = rng.choice([0, 1], 500)
        return pd.DataFrame({"a": a1.astype(str), "b": b1.astype(str), "c": c1.astype(str)}), pd.DataFrame({"a": a2.astype(str), "b": b2.astype(str), "c": c2.astype(str)})

    def _rare_cat_drop_05pct(rng):
        # 0.5% real prevalence dropped in synth (below 1% major_dropped rule!)
        c_r = rng.choice(["A", "B", "RARE"], 1000, p=[0.495, 0.500, 0.005])
        c_s = rng.choice(["A", "B"], 1000, p=[0.5, 0.5])
        return pd.DataFrame({"c": c_r}), pd.DataFrame({"c": c_s})

    def _major_cat_drop_5pct(rng):
        c_r = rng.choice(["A", "B", "MAJ"], 1000, p=[0.475, 0.475, 0.05])
        c_s = rng.choice(["A", "B"], 1000, p=[0.5, 0.5])
        return pd.DataFrame({"c": c_r}), pd.DataFrame({"c": c_s})

    def _mask_10col_shift(rng):
        r_d = {f"x{i}": rng.normal(0, 1, 500) for i in range(10)}
        s_d = {f"x{i}": rng.normal(0, 1, 500) for i in range(10)}
        s_d["x0"] = s_d["x0"] + 2.0
        return pd.DataFrame(r_d), pd.DataFrame(s_d)

    def _mask_2d_conj_omission(rng):
        r_df = pd.DataFrame({"g1": rng.choice(["A", "B"], 800), "g2": rng.choice(["X", "Y"], 800), "x": rng.normal(0, 1, 800)})
        s_df = r_df[~((r_df["g1"] == "B") & (r_df["g2"] == "Y"))].copy()
        # Resample to keep row count comparable with mild distortion
        s_df = pd.concat([s_df, r_df[(r_df["g1"] == "A") & (r_df["g2"] == "X")].sample(n=800 - len(s_df), replace=True, random_state=42)])
        return r_df, s_df

    for nm, fn in [
        ("var_x2", _var2), ("var_x4", _var4), ("skew_exp_vs_normal", _skew_matched),
        ("tail_5pct_outlier", _tail5), ("bimodal_mode_shift", _bimodal_shift),
        ("corr_null_r07", _corr_null), ("corr_broken_r07_to_0", _corr_broken),
        ("corr_reversal_r07_to_neg07", _corr_reversal), ("quadratic_broken", _quad_broken),
        ("xor3_broken", _xor3_broken), ("rare_cat_drop_0.5pct", _rare_cat_drop_05pct),
        ("major_cat_drop_5pct", _major_cat_drop_5pct), ("mask_10col_1_shifted_2sd", _mask_10col_shift),
        ("mask_2d_conj_omission", _mask_2d_conj_omission),
    ]:
        _eval_scenario(nm, fn)
    results["scenarios"] = scenarios
    return results


# ---------------------------------------------------------------------------
# MODULE 2: Local Reality Coverage
# ---------------------------------------------------------------------------

def run_m2_calibration() -> Dict[str, Any]:
    results: Dict[str, Any] = {"base_seed": 204000}

    # 2A. Null FWER under BH & BY vs total sample size (50/50 split -> conf = n/2)
    R = 80
    null_fwer = {}
    for idx_n, n in enumerate([200, 600, 1200]):
        any_bh, any_by, eq_counts = 0, 0, []
        for r in range(R):
            rng = np.random.default_rng(204000 + idx_n * 1000 + r)
            rdf = pd.DataFrame({
                "g1": rng.choice(["A", "B", "C"], n, p=[0.5, 0.3, 0.2]),
                "g2": rng.choice(["X", "Y"], n, p=[0.5, 0.5]),
            })
            sdf = pd.DataFrame({
                "g1": rng.choice(["A", "B", "C"], n, p=[0.5, 0.3, 0.2]),
                "g2": rng.choice(["X", "Y"], n, p=[0.5, 0.5]),
            })
            disc, conf = rdf.iloc[: n // 2], rdf.iloc[n // 2 :]
            schema = fit_discretization_schema(disc, numerical_columns=[])
            cands = mine_candidate_subgroups(disc, schema, max_dimension=2, min_training_support=10)
            rep = evaluate_local_gaps(conf, sdf, schema, cands, min_desc_support=10, min_infer_support=30)
            gap_statuses = {"statistically_supported_missing", "statistically_supported_underrepresented", "statistically_supported_overrepresented", "statistically_supported_divergence"}
            if any(sg.status in gap_statuses for sg in rep.subgroup_results):
                any_bh += 1
            if any((sg.gap_p_value_adjusted_by is not None and sg.gap_p_value_adjusted_by <= 0.05 and sg.tost_p_value_adjusted_by is not None and sg.tost_p_value_adjusted_by > 0.05) for sg in rep.subgroup_results):
                any_by += 1
            eq_counts.append(rep.summary_table.get("statistically_supported_equivalence", 0))
        bh_r, bh_lo, bh_hi = wilson_ci(any_bh, R)
        by_r, by_lo, by_hi = wilson_ci(any_by, R)
        null_fwer[str(n)] = {
            "conf_n": n // 2,
            "bh_fwer": {"k": any_bh, "n": R, "rate": bh_r, "ci95": [bh_lo, bh_hi]},
            "by_fwer": {"k": any_by, "n": R, "rate": by_r, "ci95": [by_lo, by_hi]},
            "mean_equivalent_count": round(float(np.mean(eq_counts)), 2),
        }
    results["null_fwer_by_n"] = null_fwer

    # 2B. Power vs prevalence & sample size for complete rare-pattern omission
    R_p = 60
    power_grid = []
    for n in [200, 600, 1200]:
        for prev in [0.03, 0.06, 0.10, 0.15, 0.20]:
            k_sup, k_low = 0, 0
            for r in range(R_p):
                rng = np.random.default_rng(205000 + n * 10 + int(prev * 1000) + r)
                rem = (1.0 - prev) / 2.0
                rdf = pd.DataFrame({"g": rng.choice(["A", "B", "RARE"], n, p=[rem, rem, prev])})
                sdf = pd.DataFrame({"g": rng.choice(["A", "B"], n, p=[0.5, 0.5])})
                disc, conf = rdf.iloc[: n // 2], rdf.iloc[n // 2 :]
                schema = fit_discretization_schema(disc, numerical_columns=[])
                cands = mine_candidate_subgroups(disc, schema, max_dimension=1, min_training_support=10)
                rep = evaluate_local_gaps(conf, sdf, schema, cands, min_desc_support=10, min_infer_support=30)
                rare_sgs = [sg for sg in rep.subgroup_results if sg.subgroup.subgroup_id == "1D_g_RARE"]
                if rare_sgs:
                    if rare_sgs[0].status == "statistically_supported_missing":
                        k_sup += 1
                    elif rare_sgs[0].status == "descriptively_missing_low_support":
                        k_low += 1
            pr, plo, phi = wilson_ci(k_sup, R_p)
            lr, llo, lhi = wilson_ci(k_low, R_p)
            power_grid.append({
                "n_total": n, "conf_n": n // 2, "rare_prevalence": prev,
                "supported_missing_power": {"k": k_sup, "n": R_p, "rate": pr, "ci95": [plo, phi]},
                "low_support_descriptive_rate": {"k": k_low, "n": R_p, "rate": lr, "ci95": [llo, lhi]},
            })
    results["rare_omission_power_grid"] = power_grid

    # 2C. Newcombe Hybrid Score 90% and 95% CI coverage (R=200)
    R_ci = 200
    ci_cov = {}
    for p_true in [0.05, 0.10, 0.25, 0.50]:
        cov90, cov95 = 0, 0
        for r in range(R_ci):
            rng = np.random.default_rng(206000 + int(p_true * 1000) + r)
            x_r = int(rng.binomial(400, p_true))
            x_s = int(rng.binomial(400, p_true))
            l90, u90 = newcombe_hybrid_score_interval(x_s, 400, x_r, 400, confidence_level=0.90)
            l95, u95 = newcombe_hybrid_score_interval(x_s, 400, x_r, 400, confidence_level=0.95)
            if l90 <= 0.0 <= u90:
                cov90 += 1
            if l95 <= 0.0 <= u95:
                cov95 += 1
        r90, lo90, hi90 = wilson_ci(cov90, R_ci)
        r95, lo95, hi95 = wilson_ci(cov95, R_ci)
        ci_cov[str(p_true)] = {
            "cov90": {"k": cov90, "n": R_ci, "rate": r90, "ci95": [lo90, hi90]},
            "cov95": {"k": cov95, "n": R_ci, "rate": r95, "ci95": [lo95, hi95]},
        }
    results["newcombe_ci_coverage_n400"] = ci_cov

    # 2D. Simultaneous alternatives FDR check (10 binary columns: 3 true shifts + 7 nulls, R=50)
    R_fdr = 50
    bh_fdrs, bh_recalls, by_fdrs, by_recalls = [], [], [], []
    for r in range(R_fdr):
        rng = np.random.default_rng(207000 + r)
        n = 1000
        rdf = {f"c{i}": rng.choice(["1", "0"], n, p=[0.3, 0.7]) for i in range(10)}
        sdf = {f"c{i}": rng.choice(["1", "0"], n, p=[0.3, 0.7]) for i in range(10)}
        for i in range(3):  # True shifts: 0.30 -> 0.05 (RR = 0.167)
            sdf[f"c{i}"] = rng.choice(["1", "0"], n, p=[0.05, 0.95])
        r_df, s_df = pd.DataFrame(rdf), pd.DataFrame(sdf)
        disc, conf = r_df.iloc[:500], r_df.iloc[500:]
        schema = fit_discretization_schema(disc, numerical_columns=[])
        cands = [
            SubgroupDefinition(
                subgroup_id=f"1D_c{i}_1",
                predicates=(SubgroupPredicate(column=f"c{i}", operator="==", value="1", description=f"c{i}=1"),),
                dimension=1,
                description=f"c{i}=1",
            )
            for i in range(10)
        ]
        rep = evaluate_local_gaps(conf, s_df, schema, cands, min_desc_support=10, min_infer_support=30)
        true_ids = {"1D_c0_1", "1D_c1_1", "1D_c2_1"}
        bh_rej = {sg.subgroup.subgroup_id for sg in rep.subgroup_results if sg.gap_hypothesis_rejected and not sg.tost_hypothesis_rejected}
        by_rej = {sg.subgroup.subgroup_id for sg in rep.subgroup_results if (sg.gap_p_value_adjusted_by is not None and sg.gap_p_value_adjusted_by <= 0.05 and (sg.tost_p_value_adjusted_by is None or sg.tost_p_value_adjusted_by > 0.05))}
        bh_tp = len(bh_rej & true_ids); bh_fp = len(bh_rej - true_ids)
        by_tp = len(by_rej & true_ids); by_fp = len(by_rej - true_ids)
        bh_fdrs.append(bh_fp / max(1, bh_tp + bh_fp)); bh_recalls.append(bh_tp / 3.0)
        by_fdrs.append(by_fp / max(1, by_tp + by_fp)); by_recalls.append(by_tp / 3.0)
    results["simultaneous_fdr_k10_3alt"] = {
        "reps": R_fdr,
        "bh_mean_fdr": round(float(np.mean(bh_fdrs)), 4),
        "bh_mean_power": round(float(np.mean(bh_recalls)), 4),
        "by_mean_fdr": round(float(np.mean(by_fdrs)), 4),
        "by_mean_power": round(float(np.mean(by_recalls)), 4),
    }
    return results


# ---------------------------------------------------------------------------
# MODULE 3: Authenticity Gap Quantification
# ---------------------------------------------------------------------------

def run_m3_calibration() -> Dict[str, Any]:
    results: Dict[str, Any] = {"base_seed": 208000}

    # 3A. Pearson studentized IF bootstrap null FPR across regimes (n=400, R=60)
    R_if = 60
    if_regimes = {}

    def _if_regime(name: str, gen):
        k_rej = 0
        for r in range(R_if):
            rng = np.random.default_rng(208000 + _stable_name_offset(name) + r)
            ra, rb, sa, sb = gen(rng)
            p = _studentized_boot_corr_diff_p(pd.Series(ra), pd.Series(rb), pd.Series(sa), pd.Series(sb), n_boot=299, seed=r)
            if p is not None and p <= 0.05:
                k_rej += 1
        rt, lo, hi = wilson_ci(k_rej, R_if)
        if_regimes[name] = {"k": k_rej, "n": R_if, "rate": rt, "ci95": [lo, hi]}

    def _normal_r07(rng):
        xr = rng.normal(0, 1, 400); xs = rng.normal(0, 1, 400)
        return xr, 0.7 * xr + rng.normal(0, 0.71, 400), xs, 0.7 * xs + rng.normal(0, 0.71, 400)

    def _heavy_t4(rng):
        xr = rng.standard_t(4, 400); xs = rng.standard_t(4, 400)
        return xr, 0.7 * xr + rng.standard_t(4, 400) * 0.71, xs, 0.7 * xs + rng.standard_t(4, 400) * 0.71

    def _mono_exp(rng):
        xr = rng.normal(0, 1, 400); xs = rng.normal(0, 1, 400)
        return xr, np.exp(xr), xs, np.exp(xs)

    def _alt_r07_to_03(rng):
        xr = rng.normal(0, 1, 400); xs = rng.normal(0, 1, 400)
        return xr, 0.7 * xr + rng.normal(0, 0.71, 400), xs, 0.3 * xs + rng.normal(0, 0.95, 400)

    for nm, fn in [("normal_null_r07", _normal_r07), ("heavy_tail_t4_null", _heavy_t4), ("monotonic_exp_null", _mono_exp), ("alt_r07_to_03", _alt_r07_to_03)]:
        _if_regime(nm, fn)
    results["pearson_if_bootstrap"] = if_regimes

    # 3B. Full M3 pipeline null/alt/masking/sparse calibration (R=30, n=400)
    R_m3 = 30
    m3_scenarios = {}

    def _run_m3_scen(name: str, gen):
        k_sup = 0
        gfi_vals = []
        sup_counts = []
        for r in range(R_m3):
            rng = np.random.default_rng(209000 + _stable_name_offset(name) + r)
            rdf, sdf = gen(rng)
            disc, conf = rdf.iloc[: len(rdf) // 2], rdf.iloc[len(rdf) // 2 :]
            num_cols = disc.select_dtypes(include=[np.number]).columns.tolist()
            schema = fit_discretization_schema(disc, numerical_columns=num_cols, num_quantiles=4)
            cands = mine_candidate_subgroups(disc, schema, max_dimension=2, min_training_support=10)
            lrep = evaluate_local_gaps(conf, sdf, schema, cands, min_desc_support=10, min_infer_support=20)
            lrc = extract_local_reality_coverage_findings(lrep, real_df=conf, synth_df=sdf)
            gfi = services._format_global_fidelity_dict(evaluate_global_fidelity(rdf, sdf, random_state=42))
            agq = quantify_authenticity_gaps(real_df=conf, synth_df=sdf, global_fidelity=gfi, local_coverage=lrc, domain="General", session_id=f"s2_{name}_{r}")
            sc = agq["audit_summary"]["supported_by_evidence"]
            sup_counts.append(sc)
            gfi_vals.append(gfi["global_fidelity_index"]["score"])
            if sc >= 1:
                k_sup += 1
        rt, lo, hi = wilson_ci(k_sup, R_m3)
        m3_scenarios[name] = {
            "any_supported_rate": {"k": k_sup, "n": R_m3, "rate": rt, "ci95": [lo, hi]},
            "mean_supported_count": round(float(np.mean(sup_counts)), 2),
            "gfi": summary_stats(gfi_vals),
        }

    _run_m3_scen("null_mixed_n400", lambda rng: (_mixed_sample(rng, 400), _mixed_sample(rng, 400)))
    _run_m3_scen("drop_cat_c_20pct", lambda rng: (_mixed_sample(rng, 400), _mixed_sample(rng, 400, drop_cat_c=True)))
    _run_m3_scen("cond_shift_catB_2sd", lambda rng: (
        _mixed_sample(rng, 400),
        (lambda d: d.assign(x1=np.where(d["cat"] == "B", d["x1"] + 2.0, d["x1"])))(_mixed_sample(rng, 400)),
    ))
    _run_m3_scen("global_mask_2d_10pct_drop", lambda rng: (
        (lambda df: (df, df[~((df["a"] == "A1") & (df["b"] == "B1"))].copy()))(
            pd.DataFrame({"a": rng.choice(["A0", "A1"], 600), "b": rng.choice(["B0", "B1"], 600, p=[0.8, 0.2]), "x": rng.normal(0, 1, 600)})
        )
    ))
    _run_m3_scen("sparse_2pct_null", lambda rng: (
        pd.DataFrame({"c": rng.choice(["M", "R"], 400, p=[0.98, 0.02]), "x": rng.normal(0, 1, 400)}),
        pd.DataFrame({"c": rng.choice(["M", "R"], 400, p=[0.98, 0.02]), "x": rng.normal(0, 1, 400)}),
    ))
    results["m3_pipeline_scenarios"] = m3_scenarios
    return results


# ---------------------------------------------------------------------------
# MODULE 4: Downstream Predictive Utility
# ---------------------------------------------------------------------------

def run_m4_calibration() -> Dict[str, Any]:
    results: Dict[str, Any] = {"base_seed": 210000}

    # 4A. Null vs Permuted vs Minority Flip (n=600, R=25)
    R_m4 = 25
    m4_scen = {}

    def _run_m4_case(name: str, clf: str, gen, track_sub_c: bool = False):
        df1s, daucs, false_dec, sub_c_dec, sub_c_cov = [], [], 0, 0, 0
        for r in range(R_m4):
            rng = np.random.default_rng(210000 + _stable_name_offset(name) + r)
            rdf, sdf = gen(rng)
            sgs = [M4SubgroupDefinition(gap_id="sg_cat_C", name="cat == C", description="Minority group cat == C", conditions=[SubgroupCondition(field="cat", operator="==", value="C")])] if track_sub_c else []
            cfg = EvaluationTaskConfig(
                target_column="y",
                positive_label=1,
                classifier_family=clf,
                test_size=0.2,
                random_state=42 + r,
                min_subgroup_support=15,
                subgroups=sgs,
            )
            ev = Module4Evaluator(cfg)
            res = ev.evaluate(rdf, sdf)
            if str(getattr(res.status, "value", res.status)) in ("SUCCESS", "SUCCESS_WITH_LIMITATIONS"):
                df1 = res.overall_delta_metrics.get("delta_f1")
                if df1 is not None:
                    df1s.append(df1)
                if res.overall_real_metrics and res.overall_synthetic_metrics:
                    ra = res.overall_real_metrics.roc_auc
                    sa = res.overall_synthetic_metrics.roc_auc
                    if ra is not None and sa is not None:
                        daucs.append(ra - sa)
                if res.impact_summary.get("show_notable_f1_degradation", 0) > 0:
                    false_dec += 1
                if track_sub_c and res.subgroup_results:
                    sg = res.subgroup_results[0]
                    if sg.evidence_status == "Performance decline observed":
                        sub_c_dec += 1
                    if sg.delta_f1_ci_95_low is not None and sg.delta_f1_ci_95_high is not None:
                        if sg.delta_f1_ci_95_low <= 0.0 <= sg.delta_f1_ci_95_high:
                            sub_c_cov += 1
        out = {
            "delta_f1_real_minus_synth": summary_stats(df1s),
            "delta_roc_auc_real_minus_synth": summary_stats(daucs),
        }
        if track_sub_c:
            d_rt, d_lo, d_hi = wilson_ci(sub_c_dec, R_m4)
            c_rt, c_lo, c_hi = wilson_ci(sub_c_cov, R_m4)
            out["subgroup_C_decline_rate"] = {"k": sub_c_dec, "n": R_m4, "rate": d_rt, "ci95": [d_lo, d_hi]}
            out["subgroup_C_ci_covers_zero"] = {"k": sub_c_cov, "n": R_m4, "rate": c_rt, "ci95": [c_lo, c_hi]}
        m4_scen[name] = out

    _run_m4_case("null_LR_n600", "LogisticRegression", lambda rng: (_mixed_sample(rng, 600), _mixed_sample(rng, 600)), track_sub_c=True)
    _run_m4_case("null_RF_n600", "RandomForest", lambda rng: (_mixed_sample(rng, 600), _mixed_sample(rng, 600)), track_sub_c=True)
    _run_m4_case("permuted_y_LR_n600", "LogisticRegression", lambda rng: (
        _mixed_sample(rng, 600),
        (lambda d: d.assign(y=rng.permutation(d["y"].to_numpy())))(_mixed_sample(rng, 600)),
    ))
    _run_m4_case("flip_catC_LR_n600", "LogisticRegression", lambda rng: (
        _mixed_sample(rng, 600),
        (lambda d: d.assign(y=np.where(d["cat"] == "C", 1 - d["y"], d["y"])))(_mixed_sample(rng, 600)),
    ), track_sub_c=True)
    _run_m4_case("flip_catC_RF_n600", "RandomForest", lambda rng: (
        _mixed_sample(rng, 600),
        (lambda d: d.assign(y=np.where(d["cat"] == "C", 1 - d["y"], d["y"])))(_mixed_sample(rng, 600)),
    ), track_sub_c=True)
    results["m4_scenarios"] = m4_scen

    # 4B. Sample-size sensitivity of null ΔF1 (LR, R=20 per n)
    sz_sens = {}
    for n in [150, 300, 600, 1200]:
        df1s = []
        for r in range(20):
            rng = np.random.default_rng(211000 + n + r)
            cfg = EvaluationTaskConfig(target_column="y", positive_label=1, classifier_family="LogisticRegression", test_size=0.2, random_state=r)
            res = Module4Evaluator(cfg).evaluate(_mixed_sample(rng, n), _mixed_sample(rng, n))
            if str(getattr(res.status, "value", res.status)) in ("SUCCESS", "SUCCESS_WITH_LIMITATIONS") and res.overall_delta_metrics.get("delta_f1") is not None:
                df1s.append(res.overall_delta_metrics["delta_f1"])
        sz_sens[str(n)] = summary_stats(df1s)
    results["null_delta_f1_by_n"] = sz_sens

    # 4C. Fixed-dataset cross-split variance vs paired-bootstrap SE on subgroup cat==C (SD-02 check)
    rng_fix = np.random.default_rng(212000)
    r_fix = _mixed_sample(rng_fix, 800)
    s_fix = _mixed_sample(rng_fix, 800)
    sg_df1s, boot_ses = [], []
    sg_def = [M4SubgroupDefinition(gap_id="sg_cat_C", name="cat == C", description="Minority group cat == C", conditions=[SubgroupCondition(field="cat", operator="==", value="C")])]
    for sp in range(25):
        cfg = EvaluationTaskConfig(target_column="y", positive_label=1, classifier_family="LogisticRegression", test_size=0.25, random_state=100 + sp, min_subgroup_support=15, subgroups=sg_def)
        res = Module4Evaluator(cfg).evaluate(r_fix, s_fix)
        if str(getattr(res.status, "value", res.status)) in ("SUCCESS", "SUCCESS_WITH_LIMITATIONS") and res.subgroup_results:
            sg = res.subgroup_results[0]
            if sg.delta_f1 is not None and sg.delta_f1_ci_95_low is not None and sg.delta_f1_ci_95_high is not None:
                sg_df1s.append(sg.delta_f1)
                boot_ses.append((sg.delta_f1_ci_95_high - sg.delta_f1_ci_95_low) / (2.0 * 1.959964))
    emp_se = float(np.std(sg_df1s, ddof=1)) if len(sg_df1s) > 1 else 0.0
    med_boot_se = float(np.median(boot_ses)) if boot_ses else 0.0
    results["split_variability_sd02"] = {
        "n_splits": len(sg_df1s),
        "emp_cross_split_se": round(emp_se, 4),
        "median_bootstrap_se": round(med_boot_se, 4),
        "ratio_emp_to_boot_se": round(emp_se / med_boot_se, 3) if med_boot_se > 0 else None,
        "subgroup_delta_f1": summary_stats(sg_df1s),
    }

    # 4D. Size-matching verification across 15 unequal pairs (800 real vs 200 synth)
    sm_sizes = []
    for r in range(15):
        rng = np.random.default_rng(213000 + r)
        cfg = EvaluationTaskConfig(target_column="y", positive_label=1, classifier_family="LogisticRegression", test_size=0.2, random_state=r)
        res = Module4Evaluator(cfg).evaluate(_mixed_sample(rng, 800), _mixed_sample(rng, 200))
        if res.size_matched_comparison:
            sm_sizes.append(res.size_matched_comparison["matched_training_size"])
    results["size_matching_check"] = {"reps": 15, "observed_matched_sizes": sorted(set(sm_sizes)), "all_equal_200": all(x == 200 for x in sm_sizes)}
    return results


# ---------------------------------------------------------------------------
# SVG Plot Generator (Pure Python stdlib — zero matplotlib dependency)
# ---------------------------------------------------------------------------

def _write_svg_line_plot(path: Path, title: str, x_label: str, y_label: str, series: List[Tuple[str, str, List[Tuple[float, float]]]], y_min: float, y_max: float) -> None:
    W, H = 700, 360
    ml, mr, mt, mb = 70, 30, 50, 55
    pw, ph = W - ml - mr, H - mt - mb
    xs = [x for _, _, pts in series for x, _ in pts]
    xmin, xmax = min(xs), max(xs)
    if xmax == xmin:
        xmax = xmin + 1.0

    def sx(x: float) -> float:
        return ml + (x - xmin) / (xmax - xmin) * pw

    def sy(y: float) -> float:
        return mt + ph - (y - y_min) / (y_max - y_min) * ph

    elems = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
        f'<text x="{W/2}" y="28" text-anchor="middle" font-size="15" font-weight="bold" fill="#1b3a2d">{html.escape(title, quote=True)}</text>',
        f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" stroke="#555" stroke-width="1.2"/>',
        f'<line x1="{ml}" y1="{mt+ph}" x2="{ml+pw}" y2="{mt+ph}" stroke="#555" stroke-width="1.2"/>',
    ]
    for i in range(5):
        yv = y_min + i * (y_max - y_min) / 4.0
        yy = sy(yv)
        elems.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml+pw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        elems.append(f'<text x="{ml-8}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#444">{yv:.2f}</text>')
    for x in sorted(set(xs)):
        xx = sx(x)
        elems.append(f'<text x="{xx:.1f}" y="{mt+ph+18}" text-anchor="middle" font-size="11" fill="#444">{x:g}</text>')
    elems.append(f'<text x="{ml+pw/2}" y="{H-12}" text-anchor="middle" font-size="12" fill="#222">{html.escape(x_label, quote=True)}</text>')
    elems.append(f'<text x="18" y="{mt+ph/2}" text-anchor="middle" font-size="12" fill="#222" transform="rotate(-90 18 {mt+ph/2})">{html.escape(y_label, quote=True)}</text>')

    lx = ml + 12
    for label, color, pts in series:
        pstr = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in pts)
        elems.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.4" points="{pstr}"/>')
        for x, y in pts:
            elems.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="3.5" fill="{color}"/>')
        elems.append(f'<rect x="{lx}" y="{mt+4}" width="12" height="4" fill="{color}"/>')
        elems.append(f'<text x="{lx+16}" y="{mt+10}" font-size="11" fill="#222">{html.escape(label, quote=True)}</text>')
        lx += max(120, len(label) * 7 + 30)

    elems.append("</svg>")
    path.write_text("\n".join(elems), encoding="utf-8")


def _write_svg_bar_plot(path: Path, title: str, y_label: str, items: List[Tuple[str, float, float, float]], y_max: float = 1.0, ref_line: float | None = None) -> None:
    W, H = 720, 360
    ml, mr, mt, mb = 65, 25, 50, 80
    pw, ph = W - ml - mr, H - mt - mb
    bw = pw / max(1, len(items)) * 0.58

    def sy(y: float) -> float:
        return mt + ph - min(y, y_max) / y_max * ph

    elems = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
        f'<text x="{W/2}" y="28" text-anchor="middle" font-size="15" font-weight="bold" fill="#1b3a2d">{html.escape(title, quote=True)}</text>',
        f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" stroke="#555" stroke-width="1.2"/>',
        f'<line x1="{ml}" y1="{mt+ph}" x2="{ml+pw}" y2="{mt+ph}" stroke="#555" stroke-width="1.2"/>',
    ]
    for i in range(5):
        yv = i * y_max / 4.0
        yy = sy(yv)
        elems.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml+pw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        elems.append(f'<text x="{ml-8}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#444">{yv:.2f}</text>')
    if ref_line is not None:
        yy = sy(ref_line)
        elems.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml+pw}" y2="{yy:.1f}" stroke="#b91c1c" stroke-width="1.5" stroke-dasharray="5,4"/>')
        elems.append(f'<text x="{ml+pw-4}" y="{yy-5:.1f}" text-anchor="end" font-size="10" fill="#b91c1c">Nominal {ref_line:.2f}</text>')
    for i, (lbl, val, lo, hi) in enumerate(items):
        cx = ml + (i + 0.5) * pw / len(items)
        by = sy(val)
        elems.append(f'<rect x="{cx-bw/2:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{mt+ph-by:.1f}" fill="#2f6f4e" rx="2"/>')
        elems.append(f'<line x1="{cx:.1f}" y1="{sy(hi):.1f}" x2="{cx:.1f}" y2="{sy(lo):.1f}" stroke="#111" stroke-width="1.5"/>')
        elems.append(f'<line x1="{cx-5:.1f}" y1="{sy(hi):.1f}" x2="{cx+5:.1f}" y2="{sy(hi):.1f}" stroke="#111" stroke-width="1.5"/>')
        elems.append(f'<line x1="{cx-5:.1f}" y1="{sy(lo):.1f}" x2="{cx+5:.1f}" y2="{sy(lo):.1f}" stroke="#111" stroke-width="1.5"/>')
        elems.append(f'<text x="{cx:.1f}" y="{sy(hi)-6:.1f}" text-anchor="middle" font-size="10" fill="#111">{val:.2f}</text>')
        elems.append(f'<text x="{cx:.1f}" y="{mt+ph+16}" text-anchor="middle" font-size="10" fill="#333" transform="rotate(-18 {cx:.1f} {mt+ph+16})">{html.escape(lbl, quote=True)}</text>')
    elems.append(f'<text x="16" y="{mt+ph/2}" text-anchor="middle" font-size="12" fill="#222" transform="rotate(-90 16 {mt+ph/2})">{html.escape(y_label, quote=True)}</text>')
    elems.append("</svg>")
    path.write_text("\n".join(elems), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Avishkar Stage 2 calibration suite")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--cal-d01-status", type=str, default="post_cal_d01_fix")
    args = parser.parse_args()
    out_dir: Path = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    print("[Stage 2] Running Module 1 calibration...")
    m1 = run_m1_calibration()
    print(f"[Stage 2] M1 done ({time.time()-t0:.1f}s). Running Module 2 calibration...")
    t1 = time.time()
    m2 = run_m2_calibration()
    print(f"[Stage 2] M2 done ({time.time()-t1:.1f}s). Running Module 3 calibration...")
    t2 = time.time()
    m3 = run_m3_calibration()
    print(f"[Stage 2] M3 done ({time.time()-t2:.1f}s). Running Module 4 calibration...")
    t3 = time.time()
    m4 = run_m4_calibration()
    total = round(time.time() - t0, 2)
    print(f"[Stage 2] M4 done ({time.time()-t3:.1f}s). Total elapsed: {total}s")

    git_meta = _git_info()
    payload = {
        "schema_version": "2.0",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_seconds": total,
        "provenance": {
            **git_meta,
            "cal_d01_status": args.cal_d01_status,
            "python_version": sys.version.split()[0],
            "os": platform.platform(),
            "seed_derivation": "base_offset + sha256(name)[:8] % 10000 + rep_idx (PYTHONHASHSEED-independent)",
            "note": (
                "Generated on post-CAL-D01 working tree without modifying historical outputs/ directory "
                "(which preserves pre-fix 43.3% M3 null FPR baseline)."
            ),
        },
        "module1": m1,
        "module2": m2,
        "module3": m3,
        "module4": m4,
    }
    (out_dir / "results_stage2_post_cal_d01.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Summary CSVs
    with open(out_dir / "m1_dose_response.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["delta_sigma", "raw_w_mean", "norm_w_mean", "gfi_mean", "sev_num_power", "ci_low", "ci_high"])
        for row in m1["mean_shift_dose_response"]:
            sp = row["severe_num_power"]
            w.writerow([row["delta_sigma"], row["raw_w_x1"]["mean"], row["norm_w_x1"]["mean"], row["gfi"]["mean"], sp["rate"], sp["ci95"][0], sp["ci95"][1]])

    with open(out_dir / "m2_power_grid.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["n_total", "conf_n", "rare_prevalence", "supported_missing_power", "ci_low", "ci_high", "low_support_rate"])
        for row in m2["rare_omission_power_grid"]:
            sp = row["supported_missing_power"]
            w.writerow([row["n_total"], row["conf_n"], row["rare_prevalence"], sp["rate"], sp["ci95"][0], sp["ci95"][1], row["low_support_descriptive_rate"]["rate"]])

    with open(out_dir / "m3_pipeline_summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["scenario", "k", "n", "any_supported_rate", "ci_low", "ci_high", "mean_supported_count", "gfi_mean"])
        for nm, row in m3["m3_pipeline_scenarios"].items():
            ar = row["any_supported_rate"]
            w.writerow([nm, ar["k"], ar["n"], ar["rate"], ar["ci95"][0], ar["ci95"][1], row["mean_supported_count"], row["gfi"]["mean"]])

    # Standalone SVG calibration plots
    _write_svg_line_plot(
        out_dir / "fig1_m1_dose_response_saturation.svg",
        "Module 1 Mean Shift: Raw Wasserstein vs Clipped W_norm",
        "Mean Shift (sigma)",
        "Distance",
        [
            ("Raw Wasserstein-1", "#1d4ed8", [(d["delta_sigma"], d["raw_w_x1"]["mean"]) for d in m1["mean_shift_dose_response"]]),
            ("Clipped W_norm (cap 1.0)", "#b91c1c", [(d["delta_sigma"], d["norm_w_x1"]["mean"]) for d in m1["mean_shift_dose_response"]]),
        ],
        0.0, 3.2,
    )

    _write_svg_line_plot(
        out_dir / "fig2_m2_rare_omission_power.svg",
        "Module 2 Detection Power: Complete Rare-Category Omission",
        "Rare Category Prevalence",
        "Power (Supported Missing)",
        [
            ("n=200 (conf=100)", "#9ca3af", [(r["rare_prevalence"], r["supported_missing_power"]["rate"]) for r in m2["rare_omission_power_grid"] if r["n_total"] == 200]),
            ("n=600 (conf=300)", "#d97706", [(r["rare_prevalence"], r["supported_missing_power"]["rate"]) for r in m2["rare_omission_power_grid"] if r["n_total"] == 600]),
            ("n=1200 (conf=600)", "#2f6f4e", [(r["rare_prevalence"], r["supported_missing_power"]["rate"]) for r in m2["rare_omission_power_grid"] if r["n_total"] == 1200]),
        ],
        0.0, 1.05,
    )

    _write_svg_bar_plot(
        out_dir / "fig3_m3_pearson_if_calibration.svg",
        "Module 3 Studentized Pearson IF Bootstrap: FPR & Power (n=400, R=60)",
        "Rejection Rate (p <= 0.05)",
        [(k, v["rate"], v["ci95"][0], v["ci95"][1]) for k, v in m3["pearson_if_bootstrap"].items()],
        y_max=1.05, ref_line=0.05,
    )

    _write_svg_bar_plot(
        out_dir / "fig4_m4_subgroup_flip_detection.svg",
        "Module 4 Subgroup cat==C Decline Detection (n=600, R=25)",
        "Rate (CI excludes 0 & dF1 >= 0.08)",
        [
            (k, v["subgroup_C_decline_rate"]["rate"], v["subgroup_C_decline_rate"]["ci95"][0], v["subgroup_C_decline_rate"]["ci95"][1])
            for k, v in m4["m4_scenarios"].items()
            if "subgroup_C_decline_rate" in v
        ],
        y_max=1.05,
    )

    _write_svg_bar_plot(
        out_dir / "fig5_m3_pipeline_post_cal_d01.svg",
        "Module 3 Full Pipeline Post-CAL-D01: FPR & Power (R=30)",
        "Any Supported Finding Rate",
        [(k, v["any_supported_rate"]["rate"], v["any_supported_rate"]["ci95"][0], v["any_supported_rate"]["ci95"][1]) for k, v in m3["m3_pipeline_scenarios"].items()],
        y_max=1.05, ref_line=0.05,
    )
    print("[Stage 2] Saved JSON, CSVs, and 5 SVG figures to", out_dir)


if __name__ == "__main__":
    main()

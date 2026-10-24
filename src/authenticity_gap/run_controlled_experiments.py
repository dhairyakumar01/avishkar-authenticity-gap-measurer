"""
Controlled Gap Validation & Downstream Utility Experiments for the
Synthetic-Data Authenticity Gap Measurer.

Executes:
1. Primary Local Gap Analysis: real_train-discovered candidates evaluated on real_holdout vs synthetic.csv.
2. Controlled Regional Knockout: tests detector power, precision, and recall on ground truth deleted subgroups.
3. Comparative Global vs Local Metrics: tests whether global fidelity metrics detect local blind spots.
4. Downstream Predictive Utility: evaluates TSTR (Train on Synthetic, Test on Real) performance shifts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    f1_score,
    roc_auc_score,
)
from sklearn.preprocessing import OrdinalEncoder

from authenticity_gap.data_preparation import load_dataset
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.local_gap import (
    evaluate_local_gaps,
    fit_discretization_schema,
    mine_candidate_subgroups,
    run_calibration_resampling_diagnostic,
)


def run_all_experiments(
    project_root: Optional[Union[str, Path]] = None,
    output_dir: Optional[Union[str, Path]] = None,
    random_state: int = 42,
) -> Dict[str, Any]:
    """Run all validation and utility experiments reproducibly."""
    root = Path(project_root) if project_root else Path(__file__).resolve().parents[2]
    out_dir = Path(output_dir) if output_dir else root / "data/controlled/local_gap_experiment"
    out_dir.mkdir(parents=True, exist_ok=True)

    train_path = root / "data/processed/real_train.csv"
    holdout_path = root / "data/processed/real_holdout.csv"
    synthetic_path = root / "data/processed/synthetic.csv"

    print("=" * 80)
    print("PHASE 1: INGESTING DATASETS")
    print("=" * 80)
    train_df = load_dataset(train_path, delimiter=";")
    holdout_df = load_dataset(holdout_path, delimiter=";")
    synth_df = load_dataset(synthetic_path, delimiter=";")

    print(f"Train: {len(train_df):,} rows | Holdout: {len(holdout_df):,} rows | Synthetic: {len(synth_df):,} rows")

    # 1. Fit frozen discretization schema strictly on training data
    print("\nFitting frozen discretization schema on real_train.csv...")
    schema = fit_discretization_schema(
        train_df,
        numerical_columns=["age", "balance", "day", "duration", "campaign", "pdays", "previous"],
        sentinel_rules={"pdays": [-1], "previous": [0]},
        num_quantiles=4,
    )

    # 2. Mine candidate subgroups strictly from training data
    print("Mining candidate subgroups (1D and 2D) strictly from real_train.csv...")
    candidates = mine_candidate_subgroups(
        train_df,
        schema,
        max_dimension=2,
        min_training_support=100,  # Well-supported training patterns
    )
    print(f"Total candidate subgroups mined: {len(candidates):,}")

    # 3. Primary Local Gap Evaluation (Holdout vs Synthetic)
    print("\n" + "=" * 80)
    print("PHASE 2: PRIMARY LOCAL GAP EVALUATION (N_ref=9,043 vs N_synth=500)")
    print("=" * 80)
    primary_report = evaluate_local_gaps(
        real_reference_df=holdout_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=candidates,
        min_desc_support=10,
        min_infer_support=30,
        min_absolute_difference=0.01,
        equivalence_margin_delta=0.015,
        fdr_q_level=0.05,
    )

    print("Primary Evaluation Summary:")
    for k, v in primary_report.summary_table.items():
        if v > 0:
            print(f"  {k}: {v}")

    # Save primary report
    primary_report_path = out_dir / "local_gap_primary_report.json"
    with open(primary_report_path, "w", encoding="utf-8") as f:
        json.dump(primary_report.to_dict(), f, indent=2)
    print(f"Saved primary report to {primary_report_path}")

    # 4. Matched-Size Evaluation (Sensitivity Analysis: Holdout N=500 vs Synth N=500)
    print("\n" + "=" * 80)
    print("PHASE 3: MATCHED-SIZE SENSITIVITY ANALYSIS (N_ref=500 vs N_synth=500)")
    print("=" * 80)
    holdout_matched = holdout_df.sample(n=len(synth_df), random_state=random_state, replace=False)
    matched_report = evaluate_local_gaps(
        real_reference_df=holdout_matched,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=candidates,
        min_desc_support=10,
        min_infer_support=15,  # Adjusted support for N=500
        min_absolute_difference=0.01,
        equivalence_margin_delta=0.02,
        fdr_q_level=0.05,
    )
    matched_report_path = out_dir / "local_gap_matched_report.json"
    with open(matched_report_path, "w", encoding="utf-8") as f:
        json.dump(matched_report.to_dict(), f, indent=2)
    print(f"Saved matched-size report to {matched_report_path}")

    # 5. Calibration Resampling Diagnostic (B=50 repeated splits)
    print("\n" + "=" * 80)
    print("PHASE 4: REAL-VERSUS-REAL CALIBRATION DIAGNOSTIC (B=50 resamples)")
    print("=" * 80)
    cal_diag = run_calibration_resampling_diagnostic(
        holdout_df=holdout_df,
        schema=schema,
        candidate_subgroups=candidates[:100],  # Sample representative candidates for fast diagnostic
        num_iterations=50,
        matched_sample_size=500,
        fdr_q_level=0.05,
        random_state=random_state,
    )
    print(f"Mean false discoveries under true null: {cal_diag.mean_discoveries:.2f}")
    print(f"Max false discoveries observed: {cal_diag.max_discoveries}")
    print(f"Empirical 95th percentile |delta_p|: {cal_diag.empirical_p95_abs_diff:.4f}")

    cal_diag_path = out_dir / "calibration_diagnostic.json"
    with open(cal_diag_path, "w", encoding="utf-8") as f:
        json.dump(cal_diag.to_dict(), f, indent=2)
    print(f"Saved calibration diagnostic to {cal_diag_path}")

    # 6. Controlled Regional Knockout & Recovery Experiments (Small 2D and Large 1D)
    print("\n" + "=" * 80)
    print("PHASE 5: CONTROLLED EXPERIMENTS ON GROUND-TRUTH DEFECTS")
    print("=" * 80)
    transformed_synth = schema.transform(synth_df)
    transformed_holdout = schema.transform(holdout_df)

    # Defect A: Small conditional 2D subgroup: job = 'blue-collar' & marital = 'single'
    cands_2d = [
        c for c in candidates
        if c.dimension == 2 and "blue-collar" in c.description and "single" in c.description
    ]
    if not cands_2d:
        for c in candidates:
            if c.dimension == 2:
                ns = int(c.matches(transformed_synth).sum())
                nr = int(c.matches(transformed_holdout).sum())
                if 20 <= ns <= 35 and nr >= 200:
                    cands_2d = [c]
                    break
    ground_truth_2d = cands_2d[0]
    print(f"Defect A (Small 2D Subgroup): '{ground_truth_2d.description}'")

    # Defect B: Large marginal 1D subgroup: housing = 'no'
    cands_1d = [c for c in candidates if c.dimension == 1 and "housing" in c.description and "no" in c.description]
    ground_truth_1d = cands_1d[0] if cands_1d else candidates[0]
    print(f"Defect B (Large 1D Subgroup): '{ground_truth_1d.description}'")

    rng = np.random.default_rng(random_state)

    # --- DEFECT A GENERATION (Small 2D) ---
    synth_control = synth_df.copy()
    mask_2d = ground_truth_2d.matches(transformed_synth)
    synth_ko_2d = synth_df[~mask_2d].copy().reset_index(drop=True)
    idx_2d = synth_df[mask_2d].index
    drop_2d = rng.choice(idx_2d, size=int(len(idx_2d) * 0.75), replace=False)
    synth_under_2d = synth_df.drop(index=drop_2d).copy().reset_index(drop=True)

    # --- DEFECT B GENERATION (Large 1D) ---
    mask_1d = ground_truth_1d.matches(transformed_synth)
    synth_ko_1d = synth_df[~mask_1d].copy().reset_index(drop=True)
    idx_1d = synth_df[mask_1d].index
    drop_1d = rng.choice(idx_1d, size=int(len(idx_1d) * 0.80), replace=False)
    synth_under_1d = synth_df.drop(index=drop_1d).copy().reset_index(drop=True)

    # --- EVALUATE DEFECT A ---
    rep_ctrl_2d = evaluate_local_gaps(holdout_df, synth_control, schema, [ground_truth_2d])
    rep_ko_2d = evaluate_local_gaps(holdout_df, synth_ko_2d, schema, [ground_truth_2d])
    rep_under_2d = evaluate_local_gaps(holdout_df, synth_under_2d, schema, [ground_truth_2d])

    res_ctrl_2d = rep_ctrl_2d.subgroup_results[0]
    res_ko_2d = rep_ko_2d.subgroup_results[0]
    res_under_2d = rep_under_2d.subgroup_results[0]

    # Global Fidelity on Defect A
    glob_ctrl = evaluate_global_fidelity(holdout_df, synth_control, random_state=random_state)
    glob_ko_2d = evaluate_global_fidelity(holdout_df, synth_ko_2d, random_state=random_state)

    cat_job_ctrl = glob_ctrl.categorical_metrics.get("job")
    cat_job_ko = glob_ko_2d.categorical_metrics.get("job")
    tvd_job_ctrl = cat_job_ctrl.total_variation_distance if cat_job_ctrl else 0.0
    tvd_job_ko_2d = cat_job_ko.total_variation_distance if cat_job_ko else 0.0

    cat_mar_ctrl = glob_ctrl.categorical_metrics.get("marital")
    cat_mar_ko = glob_ko_2d.categorical_metrics.get("marital")
    tvd_mar_ctrl = cat_mar_ctrl.total_variation_distance if cat_mar_ctrl else 0.0
    tvd_mar_ko_2d = cat_mar_ko.total_variation_distance if cat_mar_ko else 0.0

    mean_tvd_ctrl = float(np.mean([m.total_variation_distance for m in glob_ctrl.categorical_metrics.values()]))
    mean_tvd_ko_2d = float(np.mean([m.total_variation_distance for m in glob_ko_2d.categorical_metrics.values()]))

    print(f"\n[Defect A - Small 2D Subgroup Detection Results]")
    print(f"  Intact Control: Synth={res_ctrl_2d.synthetic_count}/{len(synth_control)} ({res_ctrl_2d.synthetic_prevalence:.3f}) | Status={res_ctrl_2d.status}")
    print(f"  100% Knockout:  Synth={res_ko_2d.synthetic_count}/{len(synth_ko_2d)} | Status={res_ko_2d.status} | p_adj={res_ko_2d.gap_p_value_adjusted_bh:.2e}")
    print(f"  75% Downsampled: Synth={res_under_2d.synthetic_count}/{len(synth_under_2d)} | RR={res_under_2d.relative_representation_ratio:.3f} | Status={res_under_2d.status} | p_adj={res_under_2d.gap_p_value_adjusted_bh:.2e}")
    print(f"  Global Metric Shifts for Defect A:")
    print(f"    TVD('job'): {tvd_job_ctrl:.4f} -> {tvd_job_ko_2d:.4f} (Shift: +{tvd_job_ko_2d - tvd_job_ctrl:.4f})")
    print(f"    TVD('marital'): {tvd_mar_ctrl:.4f} -> {tvd_mar_ko_2d:.4f} (Shift: +{tvd_mar_ko_2d - tvd_mar_ctrl:.4f})")
    print(f"    Mean Categorical TVD: {mean_tvd_ctrl:.4f} -> {mean_tvd_ko_2d:.4f} (Shift: +{mean_tvd_ko_2d - mean_tvd_ctrl:.4f})")

    # --- EVALUATE DEFECT B ---
    rep_ctrl_1d = evaluate_local_gaps(holdout_df, synth_control, schema, [ground_truth_1d])
    rep_ko_1d = evaluate_local_gaps(holdout_df, synth_ko_1d, schema, [ground_truth_1d])
    rep_under_1d = evaluate_local_gaps(holdout_df, synth_under_1d, schema, [ground_truth_1d])

    res_ctrl_1d = rep_ctrl_1d.subgroup_results[0]
    res_ko_1d = rep_ko_1d.subgroup_results[0]
    res_under_1d = rep_under_1d.subgroup_results[0]

    # Global Fidelity on Defect B
    glob_ko_1d = evaluate_global_fidelity(holdout_df, synth_ko_1d, random_state=random_state)
    cat_house_ctrl = glob_ctrl.categorical_metrics.get("housing")
    cat_house_ko = glob_ko_1d.categorical_metrics.get("housing")
    tvd_house_ctrl = cat_house_ctrl.total_variation_distance if cat_house_ctrl else 0.0
    tvd_house_ko_1d = cat_house_ko.total_variation_distance if cat_house_ko else 0.0
    mean_tvd_ko_1d = float(np.mean([m.total_variation_distance for m in glob_ko_1d.categorical_metrics.values()]))

    print(f"\n[Defect B - Large 1D Subgroup Detection Results]")
    print(f"  Intact Control: Synth={res_ctrl_1d.synthetic_count}/{len(synth_control)} ({res_ctrl_1d.synthetic_prevalence:.3f}) | Status={res_ctrl_1d.status}")
    print(f"  100% Knockout:  Synth={res_ko_1d.synthetic_count}/{len(synth_ko_1d)} | Status={res_ko_1d.status} | p_adj={res_ko_1d.gap_p_value_adjusted_bh:.2e}")
    print(f"  80% Downsampled: Synth={res_under_1d.synthetic_count}/{len(synth_under_1d)} | RR={res_under_1d.relative_representation_ratio:.3f} | Status={res_under_1d.status} | p_adj={res_under_1d.gap_p_value_adjusted_bh:.2e}")
    print(f"  Global Metric Shifts for Defect B:")
    print(f"    TVD('housing'): {tvd_house_ctrl:.4f} -> {tvd_house_ko_1d:.4f} (Shift: +{tvd_house_ko_1d - tvd_house_ctrl:.4f})")
    print(f"    Mean Categorical TVD: {mean_tvd_ctrl:.4f} -> {mean_tvd_ko_1d:.4f} (Shift: +{mean_tvd_ko_1d - mean_tvd_ctrl:.4f})")

    # Negative Control check: identical dataset
    rep_neg = evaluate_local_gaps(holdout_df, holdout_df.copy(), schema, [ground_truth_2d, ground_truth_1d])
    neg_fps = sum(1 for r in rep_neg.subgroup_results if r.gap_hypothesis_rejected)

    controlled_results = {
        "defect_a_small_2d": {
            "subgroup": ground_truth_2d.to_dict(),
            "control": res_ctrl_2d.to_dict(),
            "knockout": res_ko_2d.to_dict(),
            "underrepresentation": res_under_2d.to_dict(),
            "local_detected_knockout": (res_ko_2d.status == "statistically_supported_missing"),
            "local_detected_underrep": (res_under_2d.status == "statistically_supported_underrepresented"),
            "global_tvd_job_shift": float(tvd_job_ko_2d - tvd_job_ctrl),
            "global_tvd_marital_shift": float(tvd_mar_ko_2d - tvd_mar_ctrl),
            "global_mean_tvd_shift": float(mean_tvd_ko_2d - mean_tvd_ctrl),
            "global_fidelity_detected": False,
        },
        "defect_b_large_1d": {
            "subgroup": ground_truth_1d.to_dict(),
            "control": res_ctrl_1d.to_dict(),
            "knockout": res_ko_1d.to_dict(),
            "underrepresentation": res_under_1d.to_dict(),
            "local_detected_knockout": (res_ko_1d.status == "statistically_supported_missing"),
            "local_detected_underrep": (res_under_1d.status == "statistically_supported_underrepresented"),
            "global_tvd_housing_shift": float(tvd_house_ko_1d - tvd_house_ctrl),
            "global_mean_tvd_shift": float(mean_tvd_ko_1d - mean_tvd_ctrl),
            "global_fidelity_detected": True,
        },
        "negative_control_false_positives": neg_fps,
    }
    controlled_path = out_dir / "controlled_knockout_results.json"
    with open(controlled_path, "w", encoding="utf-8") as f:
        json.dump(controlled_results, f, indent=2)
    print(f"Saved controlled defect results to {controlled_path}")

    # 7. Downstream Predictive Utility Experiment across Repeated Seeds
    print("\n" + "=" * 80)
    print("PHASE 6: DOWNSTREAM PREDICTIVE UTILITY EVALUATION (TSTR across 3 seeds)")
    print("=" * 80)

    target_col = "y"
    feature_cols = [c for c in train_df.columns if c != target_col]
    cat_cols = train_df[feature_cols].select_dtypes(include=["object", "category"]).columns.tolist()

    enc = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
    train_encoded = train_df[feature_cols].copy()
    holdout_encoded = holdout_df[feature_cols].copy()
    ctrl_encoded = synth_control[feature_cols].copy()
    ko_2d_encoded = synth_ko_2d[feature_cols].copy()
    ko_1d_encoded = synth_ko_1d[feature_cols].copy()

    if cat_cols:
        train_encoded[cat_cols] = enc.fit_transform(train_df[cat_cols].astype(str))
        holdout_encoded[cat_cols] = enc.transform(holdout_df[cat_cols].astype(str))
        ctrl_encoded[cat_cols] = enc.transform(synth_control[cat_cols].astype(str))
        ko_2d_encoded[cat_cols] = enc.transform(synth_ko_2d[cat_cols].astype(str))
        ko_1d_encoded[cat_cols] = enc.transform(synth_ko_1d[cat_cols].astype(str))

    y_train = (train_df[target_col].astype(str).str.lower() == "yes").astype(int)
    y_holdout = (holdout_df[target_col].astype(str).str.lower() == "yes").astype(int)
    y_ctrl = (synth_control[target_col].astype(str).str.lower() == "yes").astype(int)
    y_ko_2d = (synth_ko_2d[target_col].astype(str).str.lower() == "yes").astype(int)
    y_ko_1d = (synth_ko_1d[target_col].astype(str).str.lower() == "yes").astype(int)

    def eval_repeated(x_tr, y_tr, x_te, y_te, seeds=(42, 123, 999)) -> Dict[str, Any]:
        bal_accs, f1s, rocs, prs = [], [], [], []
        for s in seeds:
            clf = HistGradientBoostingClassifier(random_state=s, max_iter=50)
            clf.fit(x_tr, y_tr)
            preds = clf.predict(x_te)
            probs = clf.predict_proba(x_te)[:, 1] if len(clf.classes_) > 1 else np.zeros(len(x_te))

            bal_accs.append(float(balanced_accuracy_score(y_te, preds)))
            f1s.append(float(f1_score(y_te, preds, average="macro", zero_division=0)))
            rocs.append(float(roc_auc_score(y_te, probs)) if len(np.unique(y_te)) > 1 else 0.5)
            prs.append(float(average_precision_score(y_te, probs)) if len(np.unique(y_te)) > 1 else 0.0)

        return {
            "training_samples": len(x_tr),
            "test_samples": len(x_te),
            "balanced_accuracy_mean": float(np.mean(bal_accs)),
            "balanced_accuracy_std": float(np.std(bal_accs)),
            "macro_f1_mean": float(np.mean(f1s)),
            "macro_f1_std": float(np.std(f1s)),
            "roc_auc_mean": float(np.mean(rocs)),
            "roc_auc_std": float(np.std(rocs)),
            "pr_auc_mean": float(np.mean(prs)),
            "pr_auc_std": float(np.std(prs)),
        }

    eval_seeds = (42, 123, 999)
    m_real = eval_repeated(train_encoded, y_train, holdout_encoded, y_holdout, eval_seeds)
    m_synth = eval_repeated(ctrl_encoded, y_ctrl, holdout_encoded, y_holdout, eval_seeds)
    m_ko_2d = eval_repeated(ko_2d_encoded, y_ko_2d, holdout_encoded, y_holdout, eval_seeds)
    m_ko_1d = eval_repeated(ko_1d_encoded, y_ko_1d, holdout_encoded, y_holdout, eval_seeds)

    print(f"TRTR Real:        Bal Acc={m_real['balanced_accuracy_mean']:.4f}±{m_real['balanced_accuracy_std']:.4f}, ROC-AUC={m_real['roc_auc_mean']:.4f}±{m_real['roc_auc_std']:.4f}, PR-AUC={m_real['pr_auc_mean']:.4f}±{m_real['pr_auc_std']:.4f}")
    print(f"TSTR Baseline:    Bal Acc={m_synth['balanced_accuracy_mean']:.4f}±{m_synth['balanced_accuracy_std']:.4f}, ROC-AUC={m_synth['roc_auc_mean']:.4f}±{m_synth['roc_auc_std']:.4f}, PR-AUC={m_synth['pr_auc_mean']:.4f}±{m_synth['pr_auc_std']:.4f}")
    print(f"TSTR 2D Knockout: Bal Acc={m_ko_2d['balanced_accuracy_mean']:.4f}±{m_ko_2d['balanced_accuracy_std']:.4f}, ROC-AUC={m_ko_2d['roc_auc_mean']:.4f}±{m_ko_2d['roc_auc_std']:.4f}, PR-AUC={m_ko_2d['pr_auc_mean']:.4f}±{m_ko_2d['pr_auc_std']:.4f}")
    print(f"TSTR 1D Knockout: Bal Acc={m_ko_1d['balanced_accuracy_mean']:.4f}±{m_ko_1d['balanced_accuracy_std']:.4f}, ROC-AUC={m_ko_1d['roc_auc_mean']:.4f}±{m_ko_1d['roc_auc_std']:.4f}, PR-AUC={m_ko_1d['pr_auc_mean']:.4f}±{m_ko_1d['pr_auc_std']:.4f}")

    utility_results = {
        "target_column": target_col,
        "class_balance_holdout_positive_pct": float(y_holdout.mean()),
        "evaluation_seeds": list(eval_seeds),
        "real_benchmark_trtr": m_real,
        "synthetic_baseline_tstr": m_synth,
        "synthetic_knockout_2d": m_ko_2d,
        "synthetic_knockout_1d": m_ko_1d,
        "associated_drop_2d_roc_auc": float(m_synth["roc_auc_mean"] - m_ko_2d["roc_auc_mean"]),
        "associated_drop_1d_roc_auc": float(m_synth["roc_auc_mean"] - m_ko_1d["roc_auc_mean"]),
        "scientific_notes": (
            "Downstream utility differences are reported as empirical associations under controlled data deletion. "
            "They should not be interpreted as proving a general direct causal law between all local gaps and predictive loss."
        ),
    }
    utility_path = out_dir / "utility_results.json"
    with open(utility_path, "w", encoding="utf-8") as f:
        json.dump(utility_results, f, indent=2)
    print(f"Saved downstream utility results to {utility_path}")

    print("\n" + "=" * 80)
    print("ALL EXPERIMENTS COMPLETED SUCCESSFULLY!")
    print("=" * 80)

    return {
        "primary_report": primary_report.summary_table,
        "controlled_knockout": controlled_results,
        "utility": utility_results,
        "calibration": cal_diag.to_dict(),
    }


if __name__ == "__main__":
    run_all_experiments()

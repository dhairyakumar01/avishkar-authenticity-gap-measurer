"""
Edge-case subgroup evaluation engine for Module 4.
Parses machine-readable subgroup conditions, filters the held-out real test set,
and computes comparative performance and delta metrics on identical records.
Enforces conservative metric validity and explicit positive support thresholds.
"""

from typing import Any, Dict, List, Optional, Tuple, Set
import numpy as np
import pandas as pd
from sklearn.metrics import precision_score, recall_score, f1_score, confusion_matrix

from .contracts import (
    SubgroupDefinition,
    SubgroupCondition,
    SubgroupEvaluationResult,
    SubgroupStatus
)
from .validator import validate_ast_expression


def apply_condition(series: pd.Series, cond: SubgroupCondition) -> pd.Series:
    """Evaluate an individual SubgroupCondition against a pandas Series."""
    op = cond.operator
    val = cond.value

    if op == "==":
        if pd.api.types.is_numeric_dtype(series) and isinstance(val, (int, float)):
            return series == val
        return series.astype(str) == str(val)
    elif op == "!=":
        if pd.api.types.is_numeric_dtype(series) and isinstance(val, (int, float)):
            return series != val
        return series.astype(str) != str(val)
    elif op == ">":
        return series > float(val)
    elif op == ">=":
        return series >= float(val)
    elif op == "<":
        return series < float(val)
    elif op == "<=":
        return series <= float(val)
    elif op == "in":
        val_list = val if isinstance(val, (list, tuple, set)) else [val]
        if pd.api.types.is_numeric_dtype(series):
            return series.isin(val_list)
        return series.astype(str).isin([str(v) for v in val_list])
    elif op == "not_in":
        val_list = val if isinstance(val, (list, tuple, set)) else [val]
        if pd.api.types.is_numeric_dtype(series):
            return ~series.isin(val_list)
        return ~series.astype(str).isin([str(v) for v in val_list])
    elif op == "between":
        if isinstance(val, (list, tuple)) and len(val) == 2:
            return (series >= float(val[0])) & (series <= float(val[1]))
        raise ValueError(f"'between' operator requires a 2-element tuple/list, got {val}")
    elif op == "is_null":
        return series.isna() if bool(val) else series.notna()
    else:
        raise ValueError(f"Unsupported operator '{op}' in condition.")


def filter_subgroup_records(
    df: pd.DataFrame,
    subgroup: SubgroupDefinition
) -> Tuple[pd.Series, Optional[str]]:
    """
    Generate a boolean mask for the subgroup over the dataframe.
    Returns (mask_series, error_message_if_any).
    """
    if subgroup.raw_query and not subgroup.conditions:
        is_safe, ast_err = validate_ast_expression(subgroup.raw_query, set(df.columns))
        if not is_safe:
            return pd.Series(False, index=df.index), f"Safe condition validation failed: {ast_err}"
        try:
            mask = df.eval(subgroup.raw_query)
            return mask, None
        except Exception as e:
            return pd.Series(False, index=df.index), f"Failed to evaluate raw query '{subgroup.raw_query}': {str(e)}"

    if not subgroup.conditions:
        return pd.Series(False, index=df.index), "No conditions defined in subgroup definition."

    missing_cols = [c.field for c in subgroup.conditions if c.field not in df.columns]
    if missing_cols:
        return pd.Series(False, index=df.index), f"Subgroup references unavailable column(s): {missing_cols}"

    try:
        if subgroup.conjunction.upper() == "OR":
            mask = pd.Series(False, index=df.index)
            for cond in subgroup.conditions:
                mask = mask | apply_condition(df[cond.field], cond)
        else:  # Default AND
            mask = pd.Series(True, index=df.index)
            for cond in subgroup.conditions:
                mask = mask & apply_condition(df[cond.field], cond)
        return mask, None
    except Exception as e:
        return pd.Series(False, index=df.index), f"Error evaluating subgroup conditions: {str(e)}"


def format_subgroup_definition(sg: SubgroupDefinition) -> str:
    """Return a clean human-readable representation of the subgroup filter."""
    if sg.raw_query:
        return sg.raw_query
    cond_strs = [f"{c.field} {c.operator} {c.value}" for c in sg.conditions]
    conj = f" {sg.conjunction.upper()} "
    return conj.join(cond_strs)


def _paired_bootstrap_delta_f1(
    y_true: np.ndarray,
    y_real: np.ndarray,
    y_synth: np.ndarray,
    pos_label: Any,
    n_boot: int = 400,
    seed: int = 0,
) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """
    Paired bootstrap 95% percentile CI and two-sided p-value for subgroup
    ΔF1 = F1(real-trained) - F1(synthetic-trained) on identical test records.
    """
    n = len(y_true)
    if n < 5:
        return None, None, None
    yt = (y_true == pos_label).astype(np.int8)
    yr = (y_real == pos_label).astype(np.int8)
    ys = (y_synth == pos_label).astype(np.int8)
    rng = np.random.default_rng(seed)

    idx = rng.integers(0, n, size=(n_boot, n))
    yt_b = yt[idx]
    yr_b = yr[idx]
    ys_b = ys[idx]

    tp_r = np.sum((yt_b == 1) & (yr_b == 1), axis=1).astype(float)
    fp_r = np.sum((yt_b == 0) & (yr_b == 1), axis=1).astype(float)
    fn_r = np.sum((yt_b == 1) & (yr_b == 0), axis=1).astype(float)
    denom_r = 2.0 * tp_r + fp_r + fn_r
    valid_r = (tp_r + fn_r > 0) & (tp_r + fp_r > 0)

    tp_s = np.sum((yt_b == 1) & (ys_b == 1), axis=1).astype(float)
    fp_s = np.sum((yt_b == 0) & (ys_b == 1), axis=1).astype(float)
    fn_s = np.sum((yt_b == 1) & (ys_b == 0), axis=1).astype(float)
    denom_s = 2.0 * tp_s + fp_s + fn_s
    valid_s = (tp_s + fn_s > 0) & (tp_s + fp_s > 0)

    valid = valid_r & valid_s & (denom_r > 0) & (denom_s > 0)
    if int(np.sum(valid)) < 50:
        return None, None, None

    f1_r = (2.0 * tp_r[valid]) / denom_r[valid]
    f1_s = (2.0 * tp_s[valid]) / denom_s[valid]
    deltas = f1_r - f1_s

    ci_low = float(np.percentile(deltas, 2.5))
    ci_high = float(np.percentile(deltas, 97.5))
    p_pos = (np.sum(deltas <= 0.0) + 1.0) / (len(deltas) + 1.0)
    p_neg = (np.sum(deltas >= 0.0) + 1.0) / (len(deltas) + 1.0)
    p_two = float(min(1.0, 2.0 * min(p_pos, p_neg)))
    return round(ci_low, 4), round(ci_high, 4), round(p_two, 4)


def evaluate_single_subgroup(
    subgroup: SubgroupDefinition,
    df_real_test: pd.DataFrame,
    y_test_true: np.ndarray,
    y_pred_real: np.ndarray,
    y_pred_synth: np.ndarray,
    pos_label: Any,
    min_support: int = 30,
    min_positive_support: int = 5
) -> SubgroupEvaluationResult:
    """
    Evaluate real-trained and synthetic-trained model predictions on identical records
    belonging to the given edge-case subgroup within the held-out real test set.
    """
    definition_str = format_subgroup_definition(subgroup)
    warnings: List[str] = []
    limitations: List[str] = []

    # 1. Filter subgroup test records
    mask, err = filter_subgroup_records(df_real_test, subgroup)
    if err:
        return SubgroupEvaluationResult(
            gap_id=subgroup.gap_id,
            subgroup_name=subgroup.name,
            subgroup_definition=definition_str,
            status=SubgroupStatus.INVALID_SUBGROUP_DEFINITION,
            status_reason=f"Subgroup definition error: {err}",
            test_sample_count=0,
            positive_class_count=0,
            negative_class_count=0,
            real_predicted_positive_count=0,
            synthetic_predicted_positive_count=0,
            real_trained_precision=None,
            real_trained_recall=None,
            real_trained_f1=None,
            synthetic_trained_precision=None,
            synthetic_trained_recall=None,
            synthetic_trained_f1=None,
            delta_precision=None,
            delta_recall=None,
            delta_f1=None,
            delta_f1_percentage_points=None,
            evidence_status="Insufficient evidence",
            warnings=[err],
            limitations=["Subgroup condition could not be evaluated against real test features."],
            upstream_module=subgroup.upstream_module,
            upstream_gap_id=subgroup.upstream_gap_id,
            upstream_finding=subgroup.upstream_finding,
            upstream_status=subgroup.upstream_status
        )

    matching_indices = np.where(mask.to_numpy())[0]
    n_samples = len(matching_indices)

    if n_samples == 0:
        return SubgroupEvaluationResult(
            gap_id=subgroup.gap_id,
            subgroup_name=subgroup.name,
            subgroup_definition=definition_str,
            status=SubgroupStatus.INSUFFICIENT_TEST_SUPPORT,
            status_reason="Zero matching held-out real test records found for this subgroup (n = 0).",
            test_sample_count=0,
            positive_class_count=0,
            negative_class_count=0,
            real_predicted_positive_count=0,
            synthetic_predicted_positive_count=0,
            real_trained_precision=None,
            real_trained_recall=None,
            real_trained_f1=None,
            synthetic_trained_precision=None,
            synthetic_trained_recall=None,
            synthetic_trained_f1=None,
            delta_precision=None,
            delta_recall=None,
            delta_f1=None,
            delta_f1_percentage_points=None,
            evidence_status="Insufficient evidence",
            warnings=["No held-out real test records matched this subgroup condition."],
            limitations=["Downstream evaluation impossible without real test sample representation."],
            upstream_module=subgroup.upstream_module,
            upstream_gap_id=subgroup.upstream_gap_id,
            upstream_finding=subgroup.upstream_finding,
            upstream_status=subgroup.upstream_status
        )

    # Slice ground truth and predictions for both models on EXACT same rows
    y_sub_true = y_test_true[matching_indices]
    y_sub_real = y_pred_real[matching_indices]
    y_sub_synth = y_pred_synth[matching_indices]

    pos_count = int(np.sum(y_sub_true == pos_label))
    neg_count = n_samples - pos_count
    pred_pos_real = int(np.sum(y_sub_real == pos_label))
    pred_pos_synth = int(np.sum(y_sub_synth == pos_label))

    # Evaluate support screening and positive-class adequacy
    status = SubgroupStatus.EVALUATED
    status_reason = None

    if n_samples < min_support:
        status = SubgroupStatus.INSUFFICIENT_TEST_SUPPORT
        status_reason = (
            f"Subgroup sample size ({n_samples}) is below minimum screening threshold ({min_support}). "
            "High metric estimation variance expected."
        )
        warnings.append(status_reason)
        limitations.append("Small sample size limits statistical power; cannot confirm performance failure.")

    elif pos_count == 0:
        status = SubgroupStatus.INVALID_TARGET_SUPPORT
        status_reason = (
            "Subgroup contains zero ground-truth positive instances in held-out test data. "
            "Recall is mathematically undefined."
        )
        warnings.append(status_reason)
        limitations.append("Absence of positive ground-truth cases prevents valid sensitivity/F1 evaluation.")

    elif pos_count < min_positive_support:
        status = SubgroupStatus.INVALID_TARGET_SUPPORT
        status_reason = (
            f"Inadequate positive-class support: Subgroup has only {pos_count} positive instances "
            f"(threshold: {min_positive_support}), despite total sample count ({n_samples}) being sufficient."
        )
        warnings.append(status_reason)
        limitations.append("Low positive instance count causes high instability in precision, recall, and F1.")

    elif neg_count == 0:
        warnings.append(
            "Subgroup contains only positive class instances in test data (0 negative examples)."
        )

    # Calculate metrics under conservative policy:
    # 1. Recall is undefined (None) if positive ground truth == 0
    # 2. Precision is undefined (None) if model predicts 0 positives
    # 3. F1 is undefined (None) if either precision or recall is undefined
    def calc_prec_rec_f1(y_true: np.ndarray, y_pred: np.ndarray, model_role: str) -> Tuple[Optional[float], Optional[float], Optional[float], List[str]]:
        local_warns = []
        p_count = np.sum(y_true == pos_label)
        pred_p = np.sum(y_pred == pos_label)

        rec_raw: Optional[float] = None
        if p_count == 0:
            local_warns.append(f"{model_role} Recall is undefined: 0 positive ground-truth instances.")
        else:
            rv = float(recall_score(y_true, y_pred, pos_label=pos_label, zero_division=np.nan))
            rec_raw = rv if not np.isnan(rv) else None

        prec_raw: Optional[float] = None
        if pred_p == 0:
            local_warns.append(f"{model_role} Precision is undefined: model made 0 positive predictions.")
        else:
            pv = float(precision_score(y_true, y_pred, pos_label=pos_label, zero_division=np.nan))
            prec_raw = pv if not np.isnan(pv) else None

        # Conservative F1 policy computed from UNROUNDED precision and recall
        f1_raw: Optional[float] = None
        if prec_raw is not None and rec_raw is not None:
            if (prec_raw + rec_raw) > 0:
                f1_raw = float(2.0 * (prec_raw * rec_raw) / (prec_raw + rec_raw))
            else:
                f1_raw = 0.0
        else:
            local_warns.append(f"{model_role} F1 is undefined because precision or recall is undefined.")

        prec = round(prec_raw, 4) if prec_raw is not None else None
        rec = round(rec_raw, 4) if rec_raw is not None else None
        f1 = round(f1_raw, 4) if f1_raw is not None else None
        return prec, rec, f1, local_warns

    real_p, real_r, real_f1, w_real = calc_prec_rec_f1(y_sub_true, y_sub_real, "Real-trained")
    synth_p, synth_r, synth_f1, w_synth = calc_prec_rec_f1(y_sub_true, y_sub_synth, "Synthetic-trained")
    warnings.extend(w_real)
    warnings.extend(w_synth)

    # Delta F1 = Real - Synth (ONLY if both F1 scores are valid)
    delta_f1 = None
    delta_f1_pp = None
    if real_f1 is not None and synth_f1 is not None:
        delta_f1 = round(real_f1 - synth_f1, 4)
        delta_f1_pp = round(delta_f1 * 100.0, 2)

    delta_p = None
    if real_p is not None and synth_p is not None:
        delta_p = round(real_p - synth_p, 4)

    delta_r = None
    if real_r is not None and synth_r is not None:
        delta_r = round(real_r - synth_r, 4)

    # Compute subgroup confusion matrices for both models
    try:
        y_sub_true_bin = (y_sub_true == pos_label).astype(int)
        y_sub_real_bin = (y_sub_real == pos_label).astype(int)
        real_tn, real_fp, real_fn, real_tp = confusion_matrix(y_sub_true_bin, y_sub_real_bin, labels=[0, 1]).ravel()
    except Exception:
        real_tn, real_fp, real_fn, real_tp = 0, 0, 0, 0

    try:
        y_sub_synth_bin = (y_sub_synth == pos_label).astype(int)
        synth_tn, synth_fp, synth_fn, synth_tp = confusion_matrix(y_sub_true_bin, y_sub_synth_bin, labels=[0, 1]).ravel()
    except Exception:
        synth_tn, synth_fp, synth_fn, synth_tp = 0, 0, 0, 0

    # Paired bootstrap 95% CI for ΔF1 on identical subgroup test rows (Stage 7)
    ci_low, ci_high, boot_p = None, None, None
    if status == SubgroupStatus.EVALUATED and delta_f1 is not None:
        ci_low, ci_high, boot_p = _paired_bootstrap_delta_f1(
            y_sub_true, y_sub_real, y_sub_synth, pos_label, n_boot=400, seed=0
        )
        if ci_low is not None:
            limitations.append(
                "Uncertainty scope: paired bootstrap 95% CI resamples fixed held-out test records only "
                "and omits training-split / ensemble variance (empirical SE can be ~1.1-1.5x wider under class imbalance)."
            )

    # Determine evidence status (Stage 7: require paired bootstrap 95% CI excluding 0 to confirm decline):
    # Rule 7: A subgroup below minimum record count or inadequate positive support must NOT be labelled as confirmed degradation
    if status != SubgroupStatus.EVALUATED or delta_f1 is None:
        evidence_status = "Insufficient evidence"
    elif delta_f1 >= 0.08 and ci_low is not None and ci_low > 0.0:
        evidence_status = "Performance decline observed"
        limitations.append(
            "Confirmed on this held-out split by paired bootstrap 95% CI excluding 0; "
            "does not prove causal defect or fairness violation without multi-seed / domain review."
        )
    elif delta_f1 >= 0.08:
        evidence_status = "Exploratory subgroup concern (CI spans zero)"
        limitations.append(
            "Point estimate ΔF1 ≥ 0.08, but paired bootstrap 95% CI spans 0 (or is unavailable); "
            "do not treat as a confirmed utility decline."
        )
    else:
        evidence_status = "No clear performance decline observed"

    return SubgroupEvaluationResult(
        gap_id=subgroup.gap_id,
        subgroup_name=subgroup.name,
        subgroup_definition=definition_str,
        status=status,
        status_reason=status_reason,
        test_sample_count=n_samples,
        positive_class_count=pos_count,
        negative_class_count=neg_count,
        real_predicted_positive_count=pred_pos_real,
        synthetic_predicted_positive_count=pred_pos_synth,
        real_trained_precision=real_p,
        real_trained_recall=real_r,
        real_trained_f1=real_f1,
        synthetic_trained_precision=synth_p,
        synthetic_trained_recall=synth_r,
        synthetic_trained_f1=synth_f1,
        delta_precision=delta_p,
        delta_recall=delta_r,
        delta_f1=delta_f1,
        delta_f1_percentage_points=delta_f1_pp,
        evidence_status=evidence_status,
        warnings=warnings,
        limitations=limitations,
        upstream_module=subgroup.upstream_module,
        upstream_gap_id=subgroup.upstream_gap_id,
        upstream_finding=subgroup.upstream_finding,
        upstream_status=subgroup.upstream_status,
        real_tp=int(real_tp),
        real_fp=int(real_fp),
        real_fn=int(real_fn),
        real_tn=int(real_tn),
        synth_tp=int(synth_tp),
        synth_fp=int(synth_fp),
        synth_fn=int(synth_fn),
        synth_tn=int(synth_tn),
        delta_f1_ci_95_low=ci_low,
        delta_f1_ci_95_high=ci_high,
        delta_f1_bootstrap_p=boot_p,
    )


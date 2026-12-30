"""
Global Fidelity Analysis Component for the Synthetic-Data Authenticity Gap Measurer.

Provides modular functions for:
- Evaluating statistical fidelity of tabular synthetic data against an independent
  real reference dataset (e.g. real holdout partition).
- Computing numerical distribution differences (mean, std, quantiles, Wasserstein distance).
- Computing categorical distribution differences (proportions, Total Variation Distance,
  novel and dropped category detection, literal 'unknown' prevalence).
- Computing association matrix differences (Pearson and Spearman correlations for numeric
  pairs, Cramér's V for categorical pairs).
- Analyzing domain-specific sentinel values (e.g. pdays = -1 in Bank Marketing) without
  mutating or discarding values.
- Generating transparent, unaggregated structured reports suitable for dashboard consumption.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd
from scipy import stats
from scipy.stats.contingency import association as contingency_association

from authenticity_gap.data_preparation import (
    CompatibilityReport,
    check_dataset_compatibility,
)


class FidelityError(Exception):
    """Base exception for fidelity evaluation errors."""


class FidelityValidationError(FidelityError):
    """Raised when datasets fail schema or structural compatibility requirements."""


@dataclass
class NumericalMetricResult:
    """Detailed fidelity comparison metrics for a single numerical column."""

    column: str
    sample_size: int
    real_mean: float
    synthetic_mean: float
    mean_difference: float
    relative_mean_difference: Optional[float]
    real_std: float
    synthetic_std: float
    std_difference: float
    real_median: float
    synthetic_median: float
    median_difference: float
    real_q25: float
    synthetic_q25: float
    q25_difference: float
    real_q75: float
    synthetic_q75: float
    q75_difference: float
    real_iqr: float
    synthetic_iqr: float
    iqr_difference: float
    wasserstein_distance: float
    real_missing_count: int
    synthetic_missing_count: int
    is_constant_real: bool
    is_constant_synthetic: bool
    warnings: List[str] = field(default_factory=list)
    interpretation: str = ""
    normalized_wasserstein_distance: Optional[float] = None
    histogram_bins: Optional[Dict[str, Any]] = None
    real_min: Optional[float] = None
    real_max: Optional[float] = None
    synthetic_min: Optional[float] = None
    synthetic_max: Optional[float] = None
    real_sample_size: Optional[int] = None
    synthetic_sample_size: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CategoricalMetricResult:
    """Detailed fidelity comparison metrics for a single categorical column."""

    column: str
    sample_size: int
    total_variation_distance: float
    category_proportions_real: Dict[str, float]
    category_proportions_synthetic: Dict[str, float]
    absolute_differences: Dict[str, float]
    max_absolute_difference: float
    novel_categories: List[str]
    dropped_categories: List[str]
    literal_unknown_real_prop: Optional[float]
    literal_unknown_synthetic_prop: Optional[float]
    real_missing_count: int
    synthetic_missing_count: int
    warnings: List[str] = field(default_factory=list)
    interpretation: str = ""
    category_chart_data: Optional[Dict[str, Any]] = None
    real_sample_size: Optional[int] = None
    synthetic_sample_size: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AssociationMetricResult:
    """Comparison metric between a pair of features across real and synthetic datasets."""

    column_a: str
    column_b: str
    metric_type: str
    real_value: Optional[float]
    synthetic_value: Optional[float]
    absolute_difference: Optional[float]
    sample_size: int
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SentinelAnalysisResult:
    """Specialized evaluation for domain-specific sentinel values (e.g. pdays = -1)."""

    column: str
    sentinel_value: Any
    real_sentinel_count: int
    real_sentinel_proportion: float
    synthetic_sentinel_count: int
    synthetic_sentinel_proportion: float
    sentinel_proportion_difference: float
    invalid_domain_values_count: int
    invalid_domain_values_proportion: float
    non_integer_generated_count: int
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GlobalFidelityReport:
    """
    Comprehensive structured report of global fidelity metrics comparing real reference
    data against synthetic data.
    """

    reference_row_count: int
    synthetic_row_count: int
    comparison_sample_size: int
    equalized_sample_size: bool
    random_seed: Optional[int]
    numerical_metrics: Dict[str, NumericalMetricResult]
    categorical_metrics: Dict[str, CategoricalMetricResult]
    association_metrics: List[AssociationMetricResult]
    sentinel_analyses: Dict[str, SentinelAnalysisResult]
    summary_statistics: Dict[str, Any]
    warnings: List[str] = field(default_factory=list)
    global_fidelity_index: Dict[str, Any] = field(default_factory=dict)
    domain_integrity: Dict[str, Any] = field(default_factory=dict)
    validation_reliability: List[Dict[str, Any]] = field(default_factory=list)
    key_findings: List[Dict[str, Any]] = field(default_factory=list)
    frobenius_correlation_error: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reference_row_count": self.reference_row_count,
            "synthetic_row_count": self.synthetic_row_count,
            "comparison_sample_size": self.comparison_sample_size,
            "equalized_sample_size": self.equalized_sample_size,
            "random_seed": self.random_seed,
            "numerical_metrics": {k: v.to_dict() for k, v in self.numerical_metrics.items()},
            "categorical_metrics": {k: v.to_dict() for k, v in self.categorical_metrics.items()},
            "association_metrics": [m.to_dict() for m in self.association_metrics],
            "sentinel_analyses": {k: v.to_dict() for k, v in self.sentinel_analyses.items()},
            "summary_statistics": self.summary_statistics,
            "warnings": list(self.warnings),
            "global_fidelity_index": self.global_fidelity_index,
            "domain_integrity": self.domain_integrity,
            "validation_reliability": self.validation_reliability,
            "key_findings": self.key_findings,
            "frobenius_correlation_error": self.frobenius_correlation_error,
        }


def equalize_samples(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    sample_size: Optional[int] = None,
    random_state: int = 42,
) -> Tuple[pd.DataFrame, pd.DataFrame, int]:
    """
    Obtain equal-sized samples from real and synthetic DataFrames without modifying inputs.

    Parameters
    ----------
    real_df : pd.DataFrame
        Real reference dataset.
    synthetic_df : pd.DataFrame
        Synthetic dataset.
    sample_size : Optional[int], default None
        Specific sample size to draw. If None, min(len(real_df), len(synthetic_df)) is used.
    random_state : int, default 42
        Seed for reproducible random sampling.

    Returns
    -------
    Tuple[pd.DataFrame, pd.DataFrame, int]
        Sampled real DataFrame, sampled synthetic DataFrame, and sample size n.
    """
    min_available = min(len(real_df), len(synthetic_df))
    n = sample_size if sample_size is not None else min_available

    if n <= 0:
        raise FidelityError(f"Sample size must be positive, got {n}")
    if n > len(real_df) or n > len(synthetic_df):
        raise FidelityError(
            f"Requested sample size {n} exceeds available rows (real: {len(real_df)}, synthetic: {len(synthetic_df)})"
        )

    sampled_real = (
        real_df.sample(n=n, random_state=random_state, replace=False).copy()
        if len(real_df) > n
        else real_df.copy()
    )
    sampled_syn = (
        synthetic_df.sample(n=n, random_state=random_state, replace=False).copy()
        if len(synthetic_df) > n
        else synthetic_df.copy()
    )

    return sampled_real.reset_index(drop=True), sampled_syn.reset_index(drop=True), n


def compute_histogram_bins(r_clean: np.ndarray, s_clean: np.ndarray, num_bins: int = 25) -> Dict[str, Any]:
    """Compute aligned histogram bins for real and synthetic numeric data."""
    if len(r_clean) == 0 or len(s_clean) == 0:
        return {"bin_centers": [], "real_density": [], "synthetic_density": []}
    min_val = min(float(np.min(r_clean)), float(np.min(s_clean)))
    max_val = max(float(np.max(r_clean)), float(np.max(s_clean)))
    if min_val == max_val:
        min_val -= 0.5
        max_val += 0.5
    bin_edges = np.linspace(min_val, max_val, num_bins + 1)
    bin_centers = [round(float((bin_edges[i] + bin_edges[i+1]) / 2.0), 2) for i in range(num_bins)]
    
    r_counts, _ = np.histogram(r_clean, bins=bin_edges)
    s_counts, _ = np.histogram(s_clean, bins=bin_edges)
    
    r_props = [round(float(c / len(r_clean)), 4) for c in r_counts]
    s_props = [round(float(c / len(s_clean)), 4) for c in s_counts]
    
    return {
        "bin_centers": bin_centers,
        "bin_edges": [round(float(e), 2) for e in bin_edges],
        "real_density": r_props,
        "synthetic_density": s_props,
    }


def _format_mean_pair(synth_mean: float, real_mean: float) -> Tuple[str, str]:
    """Format a pair of means with adaptive precision so distinct values never render identically."""
    diff = abs(synth_mean - real_mean)
    for fmt in (".1f", ".2f", ".3f", ".4g", ".6g"):
        s_str = format(synth_mean, fmt)
        r_str = format(real_mean, fmt)
        if s_str != r_str or diff < 1e-6:
            return s_str, r_str
    return format(synth_mean, ".6g"), format(real_mean, ".6g")


def generate_feature_interpretation(
    col: str,
    is_numeric: bool,
    real_mean: Optional[float] = None,
    synth_mean: Optional[float] = None,
    w_norm: Optional[float] = None,
    tvd: Optional[float] = None,
    unit: str = "",
) -> str:
    """Generate dynamic plain-language statement from actual data."""
    if is_numeric:
        if real_mean is None or synth_mean is None:
            return f"Distribution comparison completed for {col}."
        diff = synth_mean - real_mean
        pct = (abs(diff) / abs(real_mean) * 100.0) if abs(real_mean) > 1e-9 else 0.0

        if abs(diff) < 1e-4:
            return f"Synthetic and reference {col} distributions have virtually identical central tendencies."
        elif diff < 0:
            if pct > 5.0:
                s_str, r_str = _format_mean_pair(synth_mean, real_mean)
                return f"Synthetic data has lower average {col} compared to real data ({s_str} vs {r_str}{unit})."
            else:
                return f"Synthetic data has slightly lower average {col} compared to real data."
        else:
            if pct > 5.0:
                s_str, r_str = _format_mean_pair(synth_mean, real_mean)
                return f"Synthetic data has higher average {col} compared to real data ({s_str} vs {r_str}{unit})."
            else:
                return f"Synthetic data has slightly higher average {col} compared to real data."
    else:
        if tvd is None or math.isnan(tvd):
            return f"Categorical proportions calculated for {col}."
        if tvd < 0.05:
            return f"Category proportions for {col} are closely matched across all classes (TVD = {tvd:.3f})."
        elif tvd < 0.15:
            return f"Moderate proportion drift observed across {col} categories (TVD = {tvd:.3f})."
        else:
            return f"Substantial proportion shifts observed in {col} categories (TVD = {tvd:.3f})."


def compute_frobenius_correlation_error(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    numeric_columns: Sequence[str],
    precomputed_real_corr: Optional[pd.DataFrame] = None,
    precomputed_synth_corr: Optional[pd.DataFrame] = None,
) -> Tuple[Optional[float], Optional[float], Dict[str, Any]]:
    """
    Compute normalized Frobenius correlation-matrix error between real and synthetic data
    for applicable numeric features:

    CorrErr_F = || C_synth - C_real ||_F / (2 * sqrt(valid_pairs))

    Because correlation differences lie in [-2, +2], dividing by 2 * sqrt(valid_pairs)
    maps CorrErr_F strictly onto [0, 1] (matching W_norm and TVD scales).
    For p < 2 or zero finite off-diagonal pairs, CorrErr_F is undefined (returns None).
    """
    valid_num_cols = [c for c in numeric_columns if c in real_df.columns and c in synthetic_df.columns]
    p = len(valid_num_cols)
    if p < 2:
        return None, None, {
            "error_msg": f"Insufficient numeric columns for correlation matrix (p={p} < 2).",
            "p": p,
        }
    
    try:
        r_corr = (
            precomputed_real_corr.to_numpy(dtype=float)
            if precomputed_real_corr is not None
            else real_df[valid_num_cols].corr(method="pearson").to_numpy(dtype=float)
        )
        s_corr = (
            precomputed_synth_corr.to_numpy(dtype=float)
            if precomputed_synth_corr is not None
            else synthetic_df[valid_num_cols].corr(method="pearson").to_numpy(dtype=float)
        )

        # Evaluate strictly over finite off-diagonal pairs (never coerce NaN to 0.0)
        off_diag_mask = ~np.eye(p, dtype=bool)
        finite_mask = off_diag_mask & np.isfinite(r_corr) & np.isfinite(s_corr)
        undefined_pairs = int(np.sum(off_diag_mask & ~finite_mask))
        valid_pairs = int(np.sum(finite_mask))

        if valid_pairs == 0:
            return None, None, {
                "error_msg": "All off-diagonal correlation pairs are undefined (constant or empty columns).",
                "p": p,
                "undefined_pairs": undefined_pairs,
            }

        diff_vals = s_corr[finite_mask] - r_corr[finite_mask]
        raw_frobenius = float(np.linalg.norm(diff_vals))
        # Correlation differences lie in [-2, +2], so dividing by 2*sqrt(valid_pairs) maps exactly to [0, 1]
        normalized_frobenius = float(raw_frobenius / (2.0 * math.sqrt(valid_pairs)))
        normalized_frobenius = max(0.0, min(1.0, normalized_frobenius))

        return raw_frobenius, normalized_frobenius, {
            "p": p,
            "valid_pairs": valid_pairs,
            "undefined_pairs": undefined_pairs,
            "raw_frobenius": raw_frobenius,
            "normalized_frobenius": normalized_frobenius,
            "columns": valid_num_cols,
        }
    except Exception as exc:
        return None, None, {"error_msg": str(exc), "p": p}


def compute_global_fidelity_index(
    w_norm_mean: Optional[float],
    tvd_mean: Optional[float],
    corr_err_f: Optional[float],
) -> Dict[str, Any]:
    """
    Calculate Global Fidelity Index (GFI):

    GFI = 100 * [1 - 0.4 * W_norm_bar - 0.3 * TVD_bar - 0.3 * AssocErr]

    where:
    - W_norm_bar = mean_j min(1.0, W_1(P_real,j, P_synth,j) / std_real,j) in [0, 1]
    - TVD_bar    = mean_k (0.5 * sum_c |p_synth,k(c) - p_real,k(c)|) in [0, 1]
    - AssocErr   = 0.5 * CorrErr_F + 0.5 * CatAssocErr when both numeric and categorical
                   association pairs exist (else the available component), with
                   CorrErr_F = ||C_synth - C_real||_F / (2 * sqrt(valid_pairs)) in [0, 1]
                   and CatAssocErr = mean |V_synth - V_real| (empirical Cramér's V) in [0, 1].

    Handles undefined or unavailable components explicitly by re-weighting
    available components proportionally and documenting availability.
    """
    nominal_weights = {"w_norm": 0.4, "tvd": 0.3, "corr_f": 0.3}
    active_weights = {}
    
    if w_norm_mean is not None and not math.isnan(w_norm_mean):
        active_weights["w_norm"] = nominal_weights["w_norm"]
    if tvd_mean is not None and not math.isnan(tvd_mean):
        active_weights["tvd"] = nominal_weights["tvd"]
    if corr_err_f is not None and not math.isnan(corr_err_f):
        active_weights["corr_f"] = nominal_weights["corr_f"]
        
    total_active_weight = sum(active_weights.values())
    
    if total_active_weight <= 0:
        return {
            "score": None,
            "w_norm_mean": None,
            "w_norm_penalty": 0.0,
            "tvd_mean": None,
            "tvd_penalty": 0.0,
            "corr_err_f": None,
            "corr_err_penalty": 0.0,
            "formula": "GFI = 100 * [1 - 0.4*W_norm - 0.3*TVD - 0.3*AssocErr], AssocErr = 0.5*CorrErr_F + 0.5*CatAssocErr",
            "interpretation": "Insufficient eligible features to calculate Global Fidelity Index.",
            "limitations": (
                "Global Fidelity primarily captures marginal distribution similarity and "
                "low-order linear relationships. It can remain high even when important subgroups "
                "are poorly represented or feature dependencies are damaged."
            ),
            "status": "unavailable",
        }
        
    scaling = 1.0 / total_active_weight
    scaled_w_weight = active_weights.get("w_norm", 0.0) * scaling
    scaled_tvd_weight = active_weights.get("tvd", 0.0) * scaling
    scaled_corr_weight = active_weights.get("corr_f", 0.0) * scaling
    
    w_val = w_norm_mean if "w_norm" in active_weights else 0.0
    tvd_val = tvd_mean if "tvd" in active_weights else 0.0
    corr_val = corr_err_f if "corr_f" in active_weights else 0.0
    
    w_penalty = round(scaled_w_weight * (w_val or 0.0) * 100.0, 2)
    tvd_penalty = round(scaled_tvd_weight * (tvd_val or 0.0) * 100.0, 2)
    corr_penalty = round(scaled_corr_weight * (corr_val or 0.0) * 100.0, 2)
    
    raw_score = 100.0 * (1.0 - (scaled_w_weight * (w_val or 0.0) + scaled_tvd_weight * (tvd_val or 0.0) + scaled_corr_weight * (corr_val or 0.0)))
    score = round(max(0.0, min(100.0, raw_score)), 1)
    
    is_partially_weighted = total_active_weight < 0.99
    
    return {
        "score": score,
        "w_norm_mean": round(w_norm_mean, 4) if w_norm_mean is not None else None,
        "w_norm_weight": round(scaled_w_weight, 2),
        "w_norm_penalty": w_penalty,
        "tvd_mean": round(tvd_mean, 4) if tvd_mean is not None else None,
        "tvd_weight": round(scaled_tvd_weight, 2),
        "tvd_penalty": tvd_penalty,
        "corr_err_f": round(corr_err_f, 4) if corr_err_f is not None else None,
        "corr_err_weight": round(scaled_corr_weight, 2),
        "corr_err_penalty": corr_penalty,
        "is_partially_weighted": is_partially_weighted,
        "formula": "GFI = 100 * [1 - 0.4*W_norm - 0.3*TVD - 0.3*AssocErr], AssocErr = 0.5*CorrErr_F + 0.5*CatAssocErr",
        "normalization_notes": {
            "w_norm": "min(1.0, W_1 / std_real) — asymmetric reference-SD scaling; clamped at 1.0.",
            "tvd": "0.5 * sum(|p_synth - p_real|) — bounded [0, 1]; finite-sample upward bias for high cardinality.",
            "corr_err_f": "||C_synth - C_real||_F / (2 * sqrt(valid_pairs)) — maps [-2, +2] correlation shifts to [0, 1].",
            "cat_assoc_err": "mean(|CramerV_synth - CramerV_real|) — empirical Cramér's V (uncorrected for high-cardinality bias).",
            "assoc_err_blend": "0.5 * CorrErr_F + 0.5 * CatAssocErr when both exist, else whichever is available.",
        },
        "limitations": (
            "Global Fidelity primarily captures marginal distribution similarity and "
            "low-order linear relationships. It can remain high even when important subgroups "
            "are poorly represented or feature dependencies are damaged."
        ),
        "status": "computed",
    }


def evaluate_domain_integrity_rules(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    domain: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluate domain-specific integrity rules on both real reference and synthetic datasets.
    
    Returns summary statistics and rule-by-rule breakdown.
    Distinguishes genuine domain-rule violations from statistical distribution shifts.
    """
    rules_catalog = [
        {
            "name": "Duration > 0",
            "description": "Call duration must be positive",
            "column": "duration",
            "eval_fn": lambda s: (pd.to_numeric(s, errors="coerce") <= 0),
            "target_dataset": "Synthetic",
            "condition_checked": "duration > 0",
            "why_it_matters": "Call duration of 0 or negative seconds represents non-contacts or invalid recordings, which corrupts conversion probability calculations.",
        },
        {
            "name": "Valid contact type",
            "description": "Contact must be in allowed categories",
            "column": "contact",
            "eval_fn": lambda s: (~s.astype(str).str.lower().isin(["cellular", "telephone", "unknown"])),
            "target_dataset": "Synthetic",
            "condition_checked": "contact ∈ {cellular, telephone, unknown}",
            "why_it_matters": "Restricts communication channel to known telephony categories, preventing synthetic category hallucination.",
        },
        {
            "name": "Age range",
            "description": "0 ≤ Age ≤ 120",
            "column": "age",
            "eval_fn": lambda s: ((pd.to_numeric(s, errors="coerce") < 0) | (pd.to_numeric(s, errors="coerce") > 120)),
            "target_dataset": "Both",
            "condition_checked": "0 ≤ age ≤ 120",
            "why_it_matters": "Enforces biological plausibility and adult banking demographics.",
        },
        {
            "name": "Valid month",
            "description": "Month ∈ {jan, ..., dec}",
            "column": "month",
            "eval_fn": lambda s: (~s.astype(str).str.lower().isin(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])),
            "target_dataset": "Both",
            "condition_checked": "month ∈ standard 12-month calendar abbreviations",
            "why_it_matters": "Preserves calendar validity across campaign recording dates.",
        },
        {
            "name": "pdays sentinel",
            "description": "pdays == -1 or integer ≥ 0",
            "column": "pdays",
            "eval_fn": lambda s: ((pd.to_numeric(s, errors="coerce") > -1) & (pd.to_numeric(s, errors="coerce") < 0)) | ((pd.to_numeric(s, errors="coerce") % 1 != 0)),
            "target_dataset": "Synthetic",
            "condition_checked": "pdays == -1 or (pdays ≥ 0 and pdays is integer)",
            "why_it_matters": "Ensures that uncontacted clients are preserved at sentinel value -1 rather than hallucinated fractional or out-of-domain negative days.",
        },
        {
            "name": "Campaign contacts ≥ 1",
            "description": "Campaign count must be at least 1 contact",
            "column": "campaign",
            "eval_fn": lambda s: (pd.to_numeric(s, errors="coerce") < 1),
            "target_dataset": "Both",
            "condition_checked": "campaign ≥ 1",
            "why_it_matters": "A recorded campaign contact requires at least 1 outbound contact attempt during the campaign.",
        },
        {
            "name": "Previous contacts ≥ 0",
            "description": "Previous campaign contacts must be non-negative",
            "column": "previous",
            "eval_fn": lambda s: (pd.to_numeric(s, errors="coerce") < 0),
            "target_dataset": "Both",
            "condition_checked": "previous ≥ 0",
            "why_it_matters": "Historical contacts prior to the current campaign cannot be negative.",
        },
        {
            "name": "Day of month range",
            "description": "1 ≤ Day ≤ 31",
            "column": "day",
            "eval_fn": lambda s: ((pd.to_numeric(s, errors="coerce") < 1) | (pd.to_numeric(s, errors="coerce") > 31)),
            "target_dataset": "Both",
            "condition_checked": "1 ≤ day ≤ 31",
            "why_it_matters": "Enforces calendar day-of-month boundaries.",
        },
    ]
    
    applicable_rules = []
    total_violations_count = 0
    affected_rows_indices = set()
    real_affected_rows_indices = set()
    n_real = len(real_df)
    n_syn = len(synthetic_df)
    
    # Gate Bank Marketing-specific rules strictly so unrelated domains do not trigger false violations
    domain_clean = domain.strip().lower() if isinstance(domain, str) else None
    is_banking_domain = (
        domain_clean in ("banking", "bank marketing", "bank")
        or domain_clean is None
    )
    active_catalog = rules_catalog if is_banking_domain else []

    for rule in active_catalog:
        col = rule["column"]
        if col in real_df.columns and col in synthetic_df.columns:
            target = rule["target_dataset"]
            eval_fn = rule["eval_fn"]
            
            # Check synthetic
            syn_series = synthetic_df[col]
            try:
                syn_viol_mask = eval_fn(syn_series)
                syn_viols = int(syn_viol_mask.sum())
            except Exception:
                syn_viols = 0
                syn_viol_mask = pd.Series(False, index=synthetic_df.index)
                
            real_viols = 0
            real_viol_mask = pd.Series(False, index=real_df.index)
            if target == "Both":
                try:
                    real_viol_mask = eval_fn(real_df[col])
                    real_viols = int(real_viol_mask.sum())
                except Exception:
                    real_viols = 0
                    real_viol_mask = pd.Series(False, index=real_df.index)
            
            # Track real and synthetic violations separately (S3A-D2: never blame synthetic for real anomalies)
            violation_count = syn_viols if target == "Synthetic" else (syn_viols + real_viols)
            denom = n_syn if target == "Synthetic" else (n_syn + n_real)
            rate = (violation_count / denom * 100.0) if denom > 0 else 0.0
            syn_rate = (syn_viols / n_syn * 100.0) if n_syn > 0 else 0.0
            real_rate = (real_viols / n_real * 100.0) if (target == "Both" and n_real > 0) else 0.0
            
            status = "Violation" if violation_count > 0 else "Passed"
            if syn_viols > 0:
                total_violations_count += syn_viols
                affected_rows_indices.update(synthetic_df.index[syn_viol_mask].tolist())
            if real_viols > 0:
                real_affected_rows_indices.update(real_df.index[real_viol_mask].tolist())
                
            applicable_rules.append({
                "rule": rule["name"],
                "description": rule["description"],
                "column": col,
                "dataset": target,
                "eligible_records": denom,
                "violations": violation_count,
                "synthetic_violations": syn_viols,
                "real_violations": real_viols,
                "rate": f"{rate:.2f}%",
                "rate_val": round(rate, 4),
                "synthetic_rate_val": round(syn_rate, 4),
                "real_rate_val": round(real_rate, 4),
                "status": status,
                "status_label": (
                    "Synthetic Violation" if syn_viols > 0 and real_viols == 0
                    else ("Reference Anomaly Only" if real_viols > 0 and syn_viols == 0
                          else ("Both Datasets Violated" if syn_viols > 0 and real_viols > 0 else "Passed"))
                ),
                "condition_checked": rule.get("condition_checked", rule["description"]),
                "why_it_matters": rule.get("why_it_matters", "Enforces real-world domain invariant."),
            })

    if not applicable_rules:
        # Evaluate dataset-independent tabular integrity rules for arbitrary schemas
        shared_cols = [c for c in real_df.columns if c in synthetic_df.columns]

        # 1. Null completeness rule: columns with zero nulls in reference must have zero nulls in synthetic
        null_rules_checked = 0
        for col in shared_cols:
            if real_df[col].isnull().sum() == 0 and null_rules_checked < 3:
                syn_nulls = int(synthetic_df[col].isnull().sum())
                rate = (syn_nulls / n_syn * 100.0) if n_syn > 0 else 0.0
                status = "Violation" if syn_nulls > 0 else "Passed"
                if syn_nulls > 0:
                    total_violations_count += syn_nulls
                    affected_rows_indices.update(synthetic_df.index[synthetic_df[col].isnull()].tolist())
                applicable_rules.append({
                    "rule": f"{col} completeness",
                    "description": f"{col} has zero missing values in reference data",
                    "dataset": "Synthetic",
                    "eligible_records": n_syn,
                    "violations": syn_nulls,
                    "rate": f"{rate:.2f}%",
                    "rate_val": round(rate, 4),
                    "status": status,
                    "status_label": "Violations Found" if status == "Violation" else "Passed",
                    "condition_checked": f"{col} null count == 0",
                    "why_it_matters": "Preserves complete data recording without hallucinating missing values.",
                })
                null_rules_checked += 1

        # 2. Categorical support boundary: synthetic records should not hallucinate novel categories
        cat_cols = [c for c in shared_cols if real_df[c].dtype == "object" or isinstance(real_df[c].dtype, pd.CategoricalDtype)]
        for col in cat_cols[:2]:
            real_vocab = set(real_df[col].dropna().astype(str).unique())
            syn_series = synthetic_df[col].dropna().astype(str)
            unseen_mask = ~syn_series.isin(real_vocab)
            unseen_count = int(unseen_mask.sum())
            rate = (unseen_count / n_syn * 100.0) if n_syn > 0 else 0.0
            status = "Violation" if unseen_count > 0 else "Passed"
            if unseen_count > 0:
                total_violations_count += unseen_count
                affected_rows_indices.update(synthetic_df.index[unseen_mask].tolist())
            applicable_rules.append({
                "rule": f"{col} vocabulary boundary",
                "description": f"Values must belong to observed reference categories",
                "column": col,
                "dataset": "Synthetic",
                "eligible_records": n_syn,
                "violations": unseen_count,
                "synthetic_violations": unseen_count,
                "real_violations": 0,
                "rate": f"{rate:.2f}%",
                "rate_val": round(rate, 4),
                "synthetic_rate_val": round(rate, 4),
                "real_rate_val": 0.0,
                "status": status,
                "status_label": "Violations Found" if status == "Violation" else "Passed",
                "condition_checked": f"{col} in observed reference vocabulary",
                "why_it_matters": "Prevents synthetic generator from hallucinating novel categorical levels outside valid domain categories.",
            })

        # 3. Non-negativity preservation: non-negative physical quantities in reference must remain non-negative
        num_cols = [c for c in shared_cols if np.issubdtype(real_df[c].dtype, np.number)]
        for col in num_cols:
            r_valid = real_df[col].dropna()
            if len(r_valid) > 0 and r_valid.min() >= 0:
                s_valid = pd.to_numeric(synthetic_df[col], errors="coerce").dropna()
                neg_mask = s_valid < 0
                neg_count = int(neg_mask.sum())
                rate = (neg_count / n_syn * 100.0) if n_syn > 0 else 0.0
                status = "Violation" if neg_count > 0 else "Passed"
                if neg_count > 0:
                    total_violations_count += neg_count
                    affected_rows_indices.update(synthetic_df.index[neg_mask].tolist())
                applicable_rules.append({
                    "rule": f"{col} non-negativity",
                    "description": f"Values must be non-negative (>= 0)",
                    "column": col,
                    "dataset": "Synthetic",
                    "eligible_records": n_syn,
                    "violations": neg_count,
                    "synthetic_violations": neg_count,
                    "real_violations": 0,
                    "rate": f"{rate:.2f}%",
                    "rate_val": round(rate, 4),
                    "synthetic_rate_val": round(rate, 4),
                    "real_rate_val": 0.0,
                    "status": status,
                    "status_label": "Violations Found" if status == "Violation" else "Passed",
                    "condition_checked": f"{col} >= 0",
                    "why_it_matters": "Enforces domain physical bounds where negative values are impossible or invalid.",
                })
                break
            
    passed_rules = sum(1 for r in applicable_rules if r["status"] == "Passed")
    violation_rules = sum(1 for r in applicable_rules if r["status"] == "Violation")
    syn_violation_rules = sum(1 for r in applicable_rules if r.get("synthetic_violations", r.get("violations", 0)) > 0)
    real_violation_rules = sum(1 for r in applicable_rules if r.get("real_violations", 0) > 0)
    
    return {
        "total_rules": len(applicable_rules),
        "passed": passed_rules,
        "with_violations": violation_rules,
        "with_synthetic_violations": syn_violation_rules,
        "with_real_violations": real_violation_rules,
        "affected_records": len(affected_rows_indices),
        "real_affected_records": len(real_affected_rows_indices),
        "rules": applicable_rules,
        "is_available": len(applicable_rules) > 0,
    }


def get_validation_reliability_checks() -> List[Dict[str, Any]]:
    """Return actual executed validation controls and reliability status."""
    return [
        {
            "id": "identical_control",
            "name": "Identical-data control",
            "description": "Comparing identical datasets produces zero differences.",
            "purpose": "Verifies that comparing identical datasets produces zero differences across all metrics within numerical precision.",
            "status": "Historical Test",
            "what_it_establishes": "Confirms baseline correctness: distance metrics equal zero when inputs are identical.",
            "evidence": "Historical unit test reference: test_identical_datasets_have_zero_distances (not re-run during this audit).",
            "limitations": "Tests implementation consistency, not synthetic data fidelity.",
        },
        {
            "id": "planted_dist_shift",
            "name": "Planted distribution shift",
            "description": "Detects known changes in feature distributions.",
            "purpose": "Tests whether a known, deliberately introduced distribution shift (+10 offset) is faithfully detected.",
            "status": "Historical Test",
            "what_it_establishes": "Confirms sensitivity: true marginal shifts produce non-zero Wasserstein and difference values.",
            "evidence": "Historical unit test reference: test_known_numerical_distribution_shift (not re-run during this audit).",
            "limitations": "Evaluated on calibrated test distributions; real-world shifts may be non-linear.",
        },
        {
            "id": "planted_assoc_change",
            "name": "Planted association change",
            "description": "Detects known changes in feature relationships.",
            "purpose": "Tests whether known changes in pairwise feature relationships are flagged.",
            "status": "Historical Test",
            "what_it_establishes": "Confirms that correlation drift and categorical association changes are detected.",
            "evidence": "Historical controlled experiment reference (not re-run during this audit).",
            "limitations": "Pairwise correlation detection does not guarantee higher-order multivariate dependency preservation.",
        },
        {
            "id": "integrity_rule_detection",
            "name": "Integrity rule detection",
            "description": "Detects known invalid domain values.",
            "purpose": "Tests whether out-of-domain sentinels and boundary violations are reliably caught.",
            "status": "Historical Test",
            "what_it_establishes": "Ensures domain constraints are actively verified rather than assumed.",
            "evidence": "Historical unit test reference: test_sentinel_analysis_pdays (not re-run during this audit).",
            "limitations": "Rules must be explicitly defined for each schema; unconfigured domain constraints cannot be audited.",
        },
        {
            "id": "result_stability",
            "name": "Result stability",
            "description": "Checks consistency under resampling.",
            "purpose": "Evaluates consistency of global fidelity metrics under repeated bootstrap resampling.",
            "status": "Not Available",
            "what_it_establishes": "Quantifies sampling variability of metrics across independent draws.",
            "evidence": "Full resampling stability estimation is not active for global fidelity.",
            "limitations": "Full bootstrap resampling stability is not active for global fidelity; local stability is evaluated in Module 2.",
        },
        {
            "id": "uncertainty_estimates",
            "name": "Uncertainty estimates",
            "description": "Confidence intervals for key metrics.",
            "purpose": "Provides statistical confidence intervals for estimated distribution metrics.",
            "status": "Partial",
            "what_it_establishes": "Wilson score confidence intervals are provided for categorical proportions.",
            "evidence": "Wilson intervals computed for categorical frequencies; bootstrap intervals for Wasserstein not enabled.",
            "limitations": "Resampling intervals for continuous Wasserstein distance are computationally deferred to Module 2.",
        },
    ]


def generate_key_findings(
    gfi_dict: Dict[str, Any],
    num_metrics: Dict[str, NumericalMetricResult],
    cat_metrics: Dict[str, CategoricalMetricResult],
    assoc_metrics: List[AssociationMetricResult],
    integrity_results: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Generate concise, evidence-linked findings for Section 6."""
    findings = []
    
    # 1. Features with large distribution differences
    large_num = [col for col, m in num_metrics.items() if (m.normalized_wasserstein_distance or 0) >= 0.25]
    large_cat = [col for col, m in cat_metrics.items() if m.total_variation_distance >= 0.15]
    total_large = len(large_num) + len(large_cat)
    if total_large > 0:
        names = ", ".join(large_num[:2] + large_cat[:2])
        findings.append({
            "category": "distribution",
            "icon": "bar-chart",
            "text": f"{total_large} feature(s) show distribution differences from reference data",
            "detail": f"Noticeable shifts observed in {names}. Review individual feature curves in Section 2.",
            "severity": "warning",
            "features": large_num + large_cat,
            "action_target": "distribution",
            "target_feature": large_num[0] if large_num else (large_cat[0] if large_cat else None),
        })
    else:
        findings.append({
            "category": "distribution",
            "icon": "bar-chart",
            "text": "Marginal feature distributions closely match reference data",
            "detail": "All evaluated numerical and categorical features show low drift across central tendencies and category proportions.",
            "severity": "success",
            "features": [],
            "action_target": "distribution",
        })
        
    # 2. Feature relationships changed significantly
    sig_assoc = [
        am for am in assoc_metrics
        if am.absolute_difference is not None and am.absolute_difference >= 0.20
    ]
    if len(sig_assoc) > 0:
        sample_pair = f"{sig_assoc[0].column_a} ↔ {sig_assoc[0].column_b}"
        findings.append({
            "category": "relationship",
            "icon": "git-merge",
            "text": f"{len(sig_assoc)} pairwise feature relationship(s) shifted between datasets",
            "detail": f"Observed correlation shifts, e.g. {sample_pair} (shift: {sig_assoc[0].absolute_difference:.2f}). Pairwise changes suggest dependencies differ from reference data.",
            "severity": "warning",
            "affected_count": len(sig_assoc),
            "action_target": "relationship",
        })
    else:
        findings.append({
            "category": "relationship",
            "icon": "git-merge",
            "text": "Pairwise feature relationships are well preserved",
            "detail": "No evaluated feature pair showed correlation or association drift exceeding 0.20.",
            "severity": "success",
            "affected_count": 0,
            "action_target": "relationship",
        })
        
    # 3. Integrity violations
    viol_count = integrity_results.get("with_violations", 0)
    affected_rows = integrity_results.get("affected_records", 0)
    if viol_count > 0:
        findings.append({
            "category": "integrity",
            "icon": "shield-alert",
            "text": f"{viol_count} domain integrity rule(s) recorded violations",
            "detail": f"{affected_rows} records in synthetic data violated documented domain rules (e.g. invalid domain boundaries or impossible values).",
            "severity": "danger",
            "viol_count": viol_count,
            "action_target": "integrity",
        })
    else:
        findings.append({
            "category": "integrity",
            "icon": "shield-check",
            "text": "All evaluated domain integrity rules passed",
            "detail": "No out-of-domain sentinels or domain boundary rule violations detected.",
            "severity": "success",
            "viol_count": 0,
            "action_target": "integrity",
        })
        
    # 4. Missingness-rate shifts (D8 + S3A-D3: use per-dataset denominators for unequal N)
    missing_shifts = []
    for col, m in num_metrics.items():
        n_r = getattr(m, "real_sample_size", None) or m.sample_size
        n_s = getattr(m, "synthetic_sample_size", None) or m.sample_size
        if n_r > 0 and n_s > 0:
            diff_rate = abs((m.synthetic_missing_count / n_s) - (m.real_missing_count / n_r))
            if diff_rate >= 0.05:
                missing_shifts.append((col, diff_rate))
    for col, m in cat_metrics.items():
        n_r = getattr(m, "real_sample_size", None) or m.sample_size
        n_s = getattr(m, "synthetic_sample_size", None) or m.sample_size
        if n_r > 0 and n_s > 0:
            diff_rate = abs((m.synthetic_missing_count / n_s) - (m.real_missing_count / n_r))
            if diff_rate >= 0.05:
                missing_shifts.append((col, diff_rate))
    if missing_shifts:
        missing_shifts.sort(key=lambda x: x[1], reverse=True)
        top_col, top_rate = missing_shifts[0]
        findings.append({
            "category": "missingness",
            "icon": "alert-triangle",
            "text": f"{len(missing_shifts)} feature(s) show missing-value rate differences (up to {top_rate * 100:.1f}%)",
            "detail": f"Largest missingness shift in '{top_col}'. Distribution distances exclude missing rows.",
            "severity": "warning",
            "action_target": "distribution",
            "target_feature": top_col,
        })

    # 5. Uncertainty or reliability limitations
    findings.append({
        "category": "uncertainty",
        "icon": "flask",
        "text": "Methodological scope and reliability boundaries noted",
        "detail": "Result stability under resampling is Not Available; global fidelity evaluates aggregate distributions while localized subgroup coverage is audited in Module 2.",
        "severity": "info",
        "action_target": "validation",
    })
    
    return findings


def compute_numerical_fidelity(
    real_series: pd.Series,
    synthetic_series: pd.Series,
    column_name: str,
) -> NumericalMetricResult:
    """
    Compute distribution metrics between two numeric series.

    Metrics include mean, std, quantiles (Q25, Q50, Q75, IQR), and Wasserstein distance.
    Safe against constant columns, empty series, and NaNs.
    """
    warnings: List[str] = []
    n = len(real_series)

    real_missing = int(real_series.isna().sum())
    syn_missing = int(synthetic_series.isna().sum())

    if real_missing > 0:
        warnings.append(f"Real reference column '{column_name}' contains {real_missing} missing values.")
    if syn_missing > 0:
        warnings.append(f"Synthetic column '{column_name}' contains {syn_missing} missing values.")

    # Drop NaNs for statistical calculations without mutating original inputs
    r_clean = real_series.dropna().to_numpy(dtype=float)
    s_clean = synthetic_series.dropna().to_numpy(dtype=float)

    if len(r_clean) == 0 or len(s_clean) == 0:
        warnings.append(f"Column '{column_name}' has insufficient non-null values for metric calculation.")
        return NumericalMetricResult(
            column=column_name,
            sample_size=n,
            real_mean=float("nan"),
            synthetic_mean=float("nan"),
            mean_difference=float("nan"),
            relative_mean_difference=None,
            real_std=float("nan"),
            synthetic_std=float("nan"),
            std_difference=float("nan"),
            real_median=float("nan"),
            synthetic_median=float("nan"),
            median_difference=float("nan"),
            real_q25=float("nan"),
            synthetic_q25=float("nan"),
            q25_difference=float("nan"),
            real_q75=float("nan"),
            synthetic_q75=float("nan"),
            q75_difference=float("nan"),
            real_iqr=float("nan"),
            synthetic_iqr=float("nan"),
            iqr_difference=float("nan"),
            wasserstein_distance=float("nan"),
            real_missing_count=real_missing,
            synthetic_missing_count=syn_missing,
            is_constant_real=False,
            is_constant_synthetic=False,
            warnings=warnings,
            interpretation="Metric calculation skipped due to missing data.",
            normalized_wasserstein_distance=None,
            histogram_bins=None,
            real_min=None,
            real_max=None,
            synthetic_min=None,
            synthetic_max=None,
            real_sample_size=int(len(real_series)),
            synthetic_sample_size=int(len(synthetic_series)),
        )

    r_mean = float(np.mean(r_clean))
    s_mean = float(np.mean(s_clean))
    mean_diff = float(s_mean - r_mean)
    rel_mean_diff = float(mean_diff / abs(r_mean)) if abs(r_mean) > 1e-12 else None

    # Handle standard deviation (handle n=1 gracefully)
    r_std = float(np.std(r_clean, ddof=1)) if len(r_clean) > 1 else 0.0
    s_std = float(np.std(s_clean, ddof=1)) if len(s_clean) > 1 else 0.0
    std_diff = float(s_std - r_std)

    is_const_r = bool(len(np.unique(r_clean)) <= 1)
    is_const_s = bool(len(np.unique(s_clean)) <= 1)

    if is_const_r:
        warnings.append(f"Reference column '{column_name}' is constant.")
    if is_const_s:
        warnings.append(f"Synthetic column '{column_name}' is constant.")

    r_q25, r_median, r_q75 = np.percentile(r_clean, [25, 50, 75])
    s_q25, s_median, s_q75 = np.percentile(s_clean, [25, 50, 75])

    r_iqr = float(r_q75 - r_q25)
    s_iqr = float(s_q75 - s_q25)

    # Wasserstein Distance (Earth Mover's Distance)
    # Unit: same unit as the column itself
    try:
        w_dist = float(stats.wasserstein_distance(r_clean, s_clean))
    except Exception as exc:
        warnings.append(f"Failed to calculate Wasserstein distance: {exc}")
        w_dist = float("nan")

    # Normalized Wasserstein Distance
    if not math.isnan(w_dist):
        if r_std > 1e-12:
            norm_w = float(min(1.0, w_dist / r_std))
        else:
            norm_w = 0.0 if w_dist == 0 else 1.0
    else:
        norm_w = None

    # Compute histogram bins for visual distribution overlay
    hist_bins = compute_histogram_bins(r_clean, s_clean)

    interp = generate_feature_interpretation(
        col=column_name,
        is_numeric=True,
        real_mean=r_mean,
        synth_mean=s_mean,
        w_norm=norm_w,
        tvd=None,
    )

    return NumericalMetricResult(
        column=column_name,
        sample_size=n,
        real_mean=r_mean,
        synthetic_mean=s_mean,
        mean_difference=mean_diff,
        relative_mean_difference=rel_mean_diff,
        real_std=r_std,
        synthetic_std=s_std,
        std_difference=std_diff,
        real_median=float(r_median),
        synthetic_median=float(s_median),
        median_difference=float(s_median - r_median),
        real_q25=float(r_q25),
        synthetic_q25=float(s_q25),
        q25_difference=float(s_q25 - r_q25),
        real_q75=float(r_q75),
        synthetic_q75=float(s_q75),
        q75_difference=float(s_q75 - r_q75),
        real_iqr=r_iqr,
        synthetic_iqr=s_iqr,
        iqr_difference=float(s_iqr - r_iqr),
        wasserstein_distance=w_dist,
        real_missing_count=real_missing,
        synthetic_missing_count=syn_missing,
        is_constant_real=is_const_r,
        is_constant_synthetic=is_const_s,
        warnings=warnings,
        interpretation=interp,
        normalized_wasserstein_distance=norm_w,
        histogram_bins=hist_bins,
        real_min=float(np.min(r_clean)),
        real_max=float(np.max(r_clean)),
        synthetic_min=float(np.min(s_clean)),
        synthetic_max=float(np.max(s_clean)),
        real_sample_size=int(len(real_series)),
        synthetic_sample_size=int(len(synthetic_series)),
    )


def compute_categorical_fidelity(
    real_series: pd.Series,
    synthetic_series: pd.Series,
    column_name: str,
) -> CategoricalMetricResult:
    """
    Compute categorical distribution metrics.

    Does not treat literal 'unknown' as NaN.
    Calculates category proportions, absolute differences, Total Variation Distance (TVD),
    and detects novel (hallucinated) or dropped categories.
    """
    warnings: List[str] = []
    n = len(real_series)

    real_missing = int(real_series.isna().sum())
    syn_missing = int(synthetic_series.isna().sum())

    if real_missing > 0:
        warnings.append(f"Reference column '{column_name}' contains {real_missing} missing values.")
    if syn_missing > 0:
        warnings.append(f"Synthetic column '{column_name}' contains {syn_missing} missing values.")

    # Convert non-null values to strings without coercing NaNs
    r_valid = real_series.dropna().astype(str)
    s_valid = synthetic_series.dropna().astype(str)

    if len(r_valid) == 0 or len(s_valid) == 0:
        warnings.append(f"Column '{column_name}' contains insufficient non-null values for categorical metrics.")
        return CategoricalMetricResult(
            column=column_name,
            sample_size=n,
            total_variation_distance=float("nan"),
            category_proportions_real={},
            category_proportions_synthetic={},
            absolute_differences={},
            max_absolute_difference=float("nan"),
            novel_categories=[],
            dropped_categories=[],
            literal_unknown_real_prop=None,
            literal_unknown_synthetic_prop=None,
            real_missing_count=real_missing,
            synthetic_missing_count=syn_missing,
            warnings=warnings,
            interpretation="Metric calculation skipped due to missing data.",
            category_chart_data=None,
            real_sample_size=int(len(real_series)),
            synthetic_sample_size=int(len(synthetic_series)),
        )

    r_counts = r_valid.value_counts(normalize=True)
    s_counts = s_valid.value_counts(normalize=True)

    r_props = {str(k): float(v) for k, v in r_counts.items()}
    s_props = {str(k): float(v) for k, v in s_counts.items()}

    all_categories = sorted(set(r_props.keys()).union(set(s_props.keys())))

    abs_diffs: Dict[str, float] = {}
    sum_abs_diff = 0.0

    novel_categories: List[str] = []
    dropped_categories: List[str] = []

    for cat in all_categories:
        p_r = r_props.get(cat, 0.0)
        p_s = s_props.get(cat, 0.0)
        diff = abs(p_s - p_r)
        abs_diffs[cat] = float(diff)
        sum_abs_diff += diff

        if p_r == 0.0 and p_s > 0.0:
            novel_categories.append(cat)
        elif p_s == 0.0 and p_r > 0.0:
            dropped_categories.append(cat)

    # Total Variation Distance (TVD) = 0.5 * sum(|p_syn - p_real|)
    # Bounded in [0, 1]
    tvd = float(0.5 * sum_abs_diff)
    max_diff = float(max(abs_diffs.values())) if abs_diffs else 0.0

    if novel_categories:
        preview = novel_categories[:25]
        suffix = f" (+{len(novel_categories) - 25:,} more)" if len(novel_categories) > 25 else ""
        warnings.append(
            f"Novel category/categories generated in synthetic data that were not present in reference: {preview}{suffix}"
        )
    if dropped_categories:
        preview = dropped_categories[:25]
        suffix = f" (+{len(dropped_categories) - 25:,} more)" if len(dropped_categories) > 25 else ""
        warnings.append(
            f"Reference category/categories missing from synthetic data: {preview}{suffix}"
        )

    # Track literal 'unknown' prevalence explicitly
    unknown_key = next((k for k in all_categories if k.strip().lower() == "unknown"), None)
    unknown_real_prop = r_props.get(unknown_key) if unknown_key else None
    unknown_syn_prop = s_props.get(unknown_key) if unknown_key else None

    _max_chart_cats = 50
    if len(all_categories) > _max_chart_cats:
        chart_cats = sorted(
            all_categories,
            key=lambda c: max(r_props.get(c, 0.0), s_props.get(c, 0.0)),
            reverse=True,
        )[:_max_chart_cats]
    else:
        chart_cats = all_categories
    cat_chart_data = {
        "categories": chart_cats,
        "real_proportions": [round(r_props.get(c, 0.0), 4) for c in chart_cats],
        "synthetic_proportions": [round(s_props.get(c, 0.0), 4) for c in chart_cats],
    }
    if len(all_categories) > _max_chart_cats:
        cat_chart_data["display_truncated"] = True
        cat_chart_data["total_categories"] = len(all_categories)

    interp = generate_feature_interpretation(
        col=column_name,
        is_numeric=False,
        real_mean=None,
        synth_mean=None,
        w_norm=None,
        tvd=tvd,
    )

    return CategoricalMetricResult(
        column=column_name,
        sample_size=n,
        total_variation_distance=tvd,
        category_proportions_real=r_props,
        category_proportions_synthetic=s_props,
        absolute_differences=abs_diffs,
        max_absolute_difference=max_diff,
        novel_categories=novel_categories,
        dropped_categories=dropped_categories,
        literal_unknown_real_prop=unknown_real_prop,
        literal_unknown_synthetic_prop=unknown_syn_prop,
        real_missing_count=real_missing,
        synthetic_missing_count=syn_missing,
        warnings=warnings,
        interpretation=interp,
        category_chart_data=cat_chart_data,
        real_sample_size=int(len(real_series)),
        synthetic_sample_size=int(len(synthetic_series)),
    )


def _fast_crosstab_2d(s1: Any, s2: Any) -> np.ndarray:
    """Fast 2D contingency table using categorical codes and np.bincount."""
    c1 = s1 if isinstance(s1, pd.Categorical) else pd.Categorical(s1)
    c2 = s2 if isinstance(s2, pd.Categorical) else pd.Categorical(s2)
    k1 = len(c1.categories)
    k2 = len(c2.categories)
    if k1 < 1 or k2 < 1:
        return np.zeros((0, 0), dtype=np.int64)
    codes1 = c1.codes.astype(np.int64)
    codes2 = c2.codes.astype(np.int64)
    valid = (codes1 >= 0) & (codes2 >= 0)
    if not np.any(valid):
        return np.zeros((k1, k2), dtype=np.int64)
    joint = codes1[valid] * k2 + codes2[valid]
    counts = np.bincount(joint, minlength=k1 * k2)
    return counts.reshape((k1, k2))


def compute_association_fidelity(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    numeric_columns: Sequence[str],
    categorical_columns: Sequence[str],
    max_pairs: int = 200,
    max_categorical_cardinality: int = 30,
    precomputed_real_pearson: Optional[pd.DataFrame] = None,
    precomputed_synth_pearson: Optional[pd.DataFrame] = None,
) -> List[AssociationMetricResult]:
    """
    Compute pairwise association comparisons between columns.

    - Pearson and Spearman correlations for numeric-numeric column pairs.
    - Cramér's V for categorical-categorical column pairs with cardinality <= max_categorical_cardinality.
    """
    results: List[AssociationMetricResult] = []
    pair_count = 0
    sample_size = len(real_df)

    # 1. Numerical Pairs: Vectorized Pearson and Spearman correlation matrices
    num_cols = [c for c in numeric_columns if c in real_df.columns and c in synthetic_df.columns]
    corr_p_real, corr_s_real = None, None
    corr_p_syn, corr_s_syn = None, None

    if len(num_cols) >= 2:
        try:
            corr_p_real = precomputed_real_pearson if precomputed_real_pearson is not None else real_df[num_cols].corr(method="pearson")
            corr_s_real = real_df[num_cols].corr(method="spearman")
            corr_p_syn = precomputed_synth_pearson if precomputed_synth_pearson is not None else synthetic_df[num_cols].corr(method="pearson")
            corr_s_syn = synthetic_df[num_cols].corr(method="spearman")
        except Exception:
            corr_p_real, corr_s_real = None, None

    # Build all numeric pair candidates and prioritize largest correlation shifts first
    # so high-impact relationship collapses are never silently truncated when capped.
    num_pair_candidates: List[Tuple[int, int, Optional[float], Optional[float], Optional[float], Optional[float], float]] = []
    for i in range(len(num_cols)):
        for j in range(i + 1, len(num_cols)):
            col_a = num_cols[i]
            col_b = num_cols[j]
            r_corr = s_corr = r_spearman = s_spearman = None
            diff_p = diff_s = None
            try:
                if corr_p_real is not None and corr_p_syn is not None and col_a in corr_p_real.columns and col_b in corr_p_real.columns:
                    rp_v = float(corr_p_real.loc[col_a, col_b])
                    sp_v = float(corr_p_syn.loc[col_a, col_b])
                    r_corr = None if math.isnan(rp_v) else rp_v
                    s_corr = None if math.isnan(sp_v) else sp_v
                else:
                    r_clean = real_df[[col_a, col_b]].dropna()
                    s_clean = synthetic_df[[col_a, col_b]].dropna()
                    r_corr = float(r_clean[col_a].corr(r_clean[col_b], method="pearson")) if len(r_clean) > 2 else None
                    s_corr = float(s_clean[col_a].corr(s_clean[col_b], method="pearson")) if len(s_clean) > 2 else None
                diff_p = abs(s_corr - r_corr) if (r_corr is not None and s_corr is not None) else None
            except Exception:
                pass
            try:
                if corr_s_real is not None and corr_s_syn is not None and col_a in corr_s_real.columns and col_b in corr_s_real.columns:
                    rs_v = float(corr_s_real.loc[col_a, col_b])
                    ss_v = float(corr_s_syn.loc[col_a, col_b])
                    r_spearman = None if math.isnan(rs_v) else rs_v
                    s_spearman = None if math.isnan(ss_v) else ss_v
                else:
                    r_clean = real_df[[col_a, col_b]].dropna()
                    s_clean = synthetic_df[[col_a, col_b]].dropna()
                    r_spearman = float(r_clean[col_a].corr(r_clean[col_b], method="spearman")) if len(r_clean) > 2 else None
                    s_spearman = float(s_clean[col_a].corr(s_clean[col_b], method="spearman")) if len(s_clean) > 2 else None
                diff_s = abs(s_spearman - r_spearman) if (r_spearman is not None and s_spearman is not None) else None
            except Exception:
                pass
            rank_score = max(
                diff_p if (diff_p is not None and math.isfinite(diff_p)) else -1.0,
                diff_s if (diff_s is not None and math.isfinite(diff_s)) else -1.0,
            )
            num_pair_candidates.append((i, j, r_corr, s_corr, r_spearman, s_spearman, rank_score))

    num_pair_candidates.sort(key=lambda item: (-item[6], item[0], item[1]))
    selected_num_pairs = num_pair_candidates[:max_pairs]

    for i, j, r_corr, s_corr, r_spearman, s_spearman, _score in selected_num_pairs:
        col_a = num_cols[i]
        col_b = num_cols[j]
        diff = abs(s_corr - r_corr) if (r_corr is not None and s_corr is not None) else None
        results.append(
            AssociationMetricResult(
                column_a=col_a,
                column_b=col_b,
                metric_type="pearson_correlation",
                real_value=r_corr,
                synthetic_value=s_corr,
                absolute_difference=diff,
                sample_size=sample_size,
            )
        )
        diff_s = abs(s_spearman - r_spearman) if (r_spearman is not None and s_spearman is not None) else None
        results.append(
            AssociationMetricResult(
                column_a=col_a,
                column_b=col_b,
                metric_type="spearman_correlation",
                real_value=r_spearman,
                synthetic_value=s_spearman,
                absolute_difference=diff_s,
                sample_size=sample_size,
            )
        )
        pair_count += 1

    # 2. Categorical Pairs: Cramér's V with pre-encoded categoricals (independent budget)
    real_cats = {c: pd.Categorical(real_df[c]) for c in categorical_columns if c in real_df.columns}
    synth_cats = {c: pd.Categorical(synthetic_df[c]) for c in categorical_columns if c in synthetic_df.columns}

    cat_cols = [
        c for c in categorical_columns
        if c in real_cats and c in synth_cats
        and len(real_cats[c].categories) <= max_categorical_cardinality
        and len(synth_cats[c].categories) <= max_categorical_cardinality
    ]

    cat_pair_count = 0
    for i in range(len(cat_cols)):
        for j in range(i + 1, len(cat_cols)):
            if cat_pair_count >= max_pairs:
                break
            col_a = cat_cols[i]
            col_b = cat_cols[j]

            warnings_cramer: List[str] = []
            try:
                # Build contingency tables via pre-encoded categoricals
                ct_real = _fast_crosstab_2d(real_cats[col_a], real_cats[col_b])
                ct_syn = _fast_crosstab_2d(synth_cats[col_a], synth_cats[col_b])

                # Check if dimensions allow Cramér's V (> 1 row and > 1 col)
                if ct_real.shape[0] < 2 or ct_real.shape[1] < 2:
                    warnings_cramer.append(f"Reference contingency table has degenerate shape {ct_real.shape}.")
                    v_real = None
                else:
                    v_real = float(contingency_association(ct_real, method="cramer"))

                if ct_syn.shape[0] < 2 or ct_syn.shape[1] < 2:
                    warnings_cramer.append(f"Synthetic contingency table has degenerate shape {ct_syn.shape}.")
                    v_syn = None
                else:
                    v_syn = float(contingency_association(ct_syn, method="cramer"))

                diff_v = (
                    abs(v_syn - v_real)
                    if (v_real is not None and v_syn is not None and not (math.isnan(v_real) or math.isnan(v_syn)))
                    else None
                )

                results.append(
                    AssociationMetricResult(
                        column_a=col_a,
                        column_b=col_b,
                        metric_type="cramers_v",
                        real_value=v_real,
                        synthetic_value=v_syn,
                        absolute_difference=diff_v,
                        sample_size=sample_size,
                        warnings=warnings_cramer,
                    )
                )
            except Exception as exc:
                results.append(
                    AssociationMetricResult(
                        column_a=col_a,
                        column_b=col_b,
                        metric_type="cramers_v",
                        real_value=None,
                        synthetic_value=None,
                        absolute_difference=None,
                        sample_size=sample_size,
                        warnings=[f"Failed to calculate Cramér's V: {exc}"],
                    )
                )

            cat_pair_count += 1

    return results


def analyze_sentinel_column(
    real_series: pd.Series,
    synthetic_series: pd.Series,
    column_name: str,
    sentinel_value: Any = -1,
    valid_range: Optional[Tuple[float, float]] = None,
) -> SentinelAnalysisResult:
    """
    Examine the preservation of sentinel values (e.g. pdays = -1 in Bank Marketing)
    and detect any invalid generated values in synthetic data.

    Parameters
    ----------
    real_series : pd.Series
        Real reference series.
    synthetic_series : pd.Series
        Synthetic series.
    column_name : str
        Column name (e.g. 'pdays').
    sentinel_value : Any, default -1
        The sentinel value denoting a special state (e.g. client not previously contacted).
    valid_range : Optional[Tuple[float, float]], default None
        Valid logical range of the variable excluding or including the sentinel.
        For pdays: values must either be -1, or >= 0 (e.g. values in (-1, 0) are invalid).
    """
    warnings: List[str] = []
    n_real = len(real_series)
    n_syn = len(synthetic_series)

    # Sentinel counts and proportions
    r_sentinel_count = int((real_series == sentinel_value).sum())
    r_sentinel_prop = float(r_sentinel_count / n_real) if n_real > 0 else 0.0

    s_sentinel_count = int((synthetic_series == sentinel_value).sum())
    s_sentinel_prop = float(s_sentinel_count / n_syn) if n_syn > 0 else 0.0

    sentinel_diff = float(s_sentinel_prop - r_sentinel_prop)

    # Detect invalid values in synthetic data
    # For pdays: in the bank dataset, pdays is -1 or integer >= 0
    # Values between -1 and 0 (e.g. -0.5) have no physical meaning
    invalid_count = 0
    non_integer_count = 0

    if pd.api.types.is_numeric_dtype(synthetic_series):
        syn_vals = synthetic_series.dropna()

        # Check non-integer values if real was integer
        if pd.api.types.is_integer_dtype(real_series):
            non_integer_count = int((syn_vals % 1 != 0).sum())
            if non_integer_count > 0:
                warnings.append(
                    f"Column '{column_name}' in synthetic data contains {non_integer_count} "
                    f"({non_integer_count/n_syn:.2%}) fractional non-integer values."
                )

        # Check domain boundaries: values between -1 and 0
        if sentinel_value == -1:
            boundary_violations = int(((syn_vals > -1) & (syn_vals < 0)).sum())
            if boundary_violations > 0:
                invalid_count += boundary_violations
                warnings.append(
                    f"Column '{column_name}' contains {boundary_violations} synthetic values "
                    f"in the invalid range (-1, 0)."
                )

    invalid_prop = float(invalid_count / n_syn) if n_syn > 0 else 0.0

    return SentinelAnalysisResult(
        column=column_name,
        sentinel_value=sentinel_value,
        real_sentinel_count=r_sentinel_count,
        real_sentinel_proportion=r_sentinel_prop,
        synthetic_sentinel_count=s_sentinel_count,
        synthetic_sentinel_proportion=s_sentinel_prop,
        sentinel_proportion_difference=sentinel_diff,
        invalid_domain_values_count=invalid_count,
        invalid_domain_values_proportion=invalid_prop,
        non_integer_generated_count=non_integer_count,
        warnings=warnings,
    )


def evaluate_global_fidelity(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    equalize_sample_size: bool = True,
    sample_size: Optional[int] = None,
    random_state: int = 42,
    sentinel_columns: Optional[Dict[str, Any]] = None,
    max_association_pairs: int = 200,
    domain: Optional[str] = None,
) -> GlobalFidelityReport:
    """
    Perform a complete global fidelity evaluation comparing real reference data
    against synthetic data.

    Parameters
    ----------
    real_df : pd.DataFrame
        Independent real reference data (e.g. real_holdout partition).
    synthetic_df : pd.DataFrame
        Generated synthetic data to evaluate.
    equalize_sample_size : bool, default True
        Whether to sample equal sizes from both datasets for fair distribution comparisons.
    sample_size : Optional[int], default None
        Specific sample size when equalizing. Defaults to min(len(real_df), len(synthetic_df)).
    random_state : int, default 42
        Seed for reproducible equal-size sampling.
    sentinel_columns : Optional[Dict[str, Any]], default None
        Mapping of column name to sentinel value (e.g. {'pdays': -1}).
    max_association_pairs : int, default 50
        Maximum number of feature pairs to compute associations for.

    Returns
    -------
    GlobalFidelityReport
        Structured report detailing numerical distributions, categorical proportions,
        correlations, and sentinel value analyses.

    Raises
    ------
    FidelityValidationError
        If schema compatibility checks fail.
    """
    # 1. Compatibility check
    comp = check_dataset_compatibility(real_df, synthetic_df, strict_numeric_types=False)
    if not comp.is_compatible:
        error_msg = "; ".join(comp.errors)
        raise FidelityValidationError(
            f"Reference and synthetic datasets are structurally incompatible: {error_msg}"
        )

    # 2. Equalize samples if requested
    real_rows = len(real_df)
    syn_rows = len(synthetic_df)

    if equalize_sample_size and real_rows != syn_rows:
        eval_real, eval_syn, n_comp = equalize_samples(
            real_df=real_df,
            synthetic_df=synthetic_df,
            sample_size=sample_size,
            random_state=random_state,
        )
        is_equalized = True
    else:
        eval_real = real_df
        eval_syn = synthetic_df
        n_comp = min(real_rows, syn_rows)
        is_equalized = False

    # 3. Categorize column types using defensive type inspection
    common_cols = [c for c in real_df.columns if c in synthetic_df.columns]
    num_cols: List[str] = []
    cat_cols: List[str] = []

    for col in common_cols:
        r_series = eval_real[col]
        # Treat boolean as categorical
        if pd.api.types.is_bool_dtype(r_series):
            cat_cols.append(col)
        elif pd.api.types.is_numeric_dtype(r_series):
            num_cols.append(col)
        else:
            cat_cols.append(col)

    # 4. Numerical Column Fidelity
    num_results: Dict[str, NumericalMetricResult] = {}
    for col in num_cols:
        num_results[col] = compute_numerical_fidelity(
            real_series=eval_real[col],
            synthetic_series=eval_syn[col],
            column_name=col,
        )

    # 5. Categorical Column Fidelity
    cat_results: Dict[str, CategoricalMetricResult] = {}
    for col in cat_cols:
        cat_results[col] = compute_categorical_fidelity(
            real_series=eval_real[col],
            synthetic_series=eval_syn[col],
            column_name=col,
        )

    # 6. Association Fidelity (compute Pearson correlation matrices once and share with Frobenius error)
    _pearson_real: Optional[pd.DataFrame] = None
    _pearson_syn: Optional[pd.DataFrame] = None
    if len(num_cols) >= 2:
        try:
            _pearson_real = eval_real[num_cols].corr(method="pearson")
            _pearson_syn = eval_syn[num_cols].corr(method="pearson")
        except Exception:
            _pearson_real, _pearson_syn = None, None

    assoc_results = compute_association_fidelity(
        real_df=eval_real,
        synthetic_df=eval_syn,
        numeric_columns=num_cols,
        categorical_columns=cat_cols,
        max_pairs=max_association_pairs,
        precomputed_real_pearson=_pearson_real,
        precomputed_synth_pearson=_pearson_syn,
    )

    # 7. Sentinel Value Analyses
    sentinel_results: Dict[str, SentinelAnalysisResult] = {}
    active_sentinels = sentinel_columns or {}
    # Default check for pdays if present
    if "pdays" in common_cols and "pdays" not in active_sentinels:
        active_sentinels["pdays"] = -1

    for col, sentinel_val in active_sentinels.items():
        if col in common_cols:
            sentinel_results[col] = analyze_sentinel_column(
                real_series=eval_real[col],
                synthetic_series=eval_syn[col],
                column_name=col,
                sentinel_value=sentinel_val,
            )

    # 8. Summary Statistics & Metric Normalization
    valid_w_dists = [m.wasserstein_distance for m in num_results.values() if not math.isnan(m.wasserstein_distance)]
    valid_norm_w_dists = [
        m.normalized_wasserstein_distance
        for m in num_results.values()
        if m.normalized_wasserstein_distance is not None and not math.isnan(m.normalized_wasserstein_distance)
    ]
    valid_tvds = [m.total_variation_distance for m in cat_results.values() if not math.isnan(m.total_variation_distance)]
    valid_corr_diffs = [
        m.absolute_difference
        for m in assoc_results
        if m.absolute_difference is not None and not math.isnan(m.absolute_difference)
    ]

    mean_norm_w = float(np.mean(valid_norm_w_dists)) if valid_norm_w_dists else None
    mean_tvd = float(np.mean(valid_tvds)) if valid_tvds else None

    # Frobenius correlation matrix error across applicable numerical features
    raw_frob, norm_frob, frob_meta = compute_frobenius_correlation_error(
        real_df=eval_real,
        synthetic_df=eval_syn,
        numeric_columns=num_cols,
        precomputed_real_corr=_pearson_real,
        precomputed_synth_corr=_pearson_syn,
    )

    # Categorical association error (mean Cramér's V shift) so GFI detects categorical relationship collapse (D2)
    cramers_diffs = [
        m.absolute_difference
        for m in assoc_results
        if m.metric_type == "cramers_v" and m.absolute_difference is not None and not math.isnan(m.absolute_difference)
    ]
    cat_assoc_err = float(np.mean(cramers_diffs)) if cramers_diffs else None
    if norm_frob is not None and cat_assoc_err is not None:
        combined_assoc_err = 0.5 * norm_frob + 0.5 * cat_assoc_err
    else:
        combined_assoc_err = norm_frob if norm_frob is not None else cat_assoc_err

    # 9. Established Global Fidelity Index (GFI)
    gfi_result = compute_global_fidelity_index(
        w_norm_mean=mean_norm_w,
        tvd_mean=mean_tvd,
        corr_err_f=combined_assoc_err,
    )
    gfi_result["cat_assoc_err"] = round(cat_assoc_err, 4) if cat_assoc_err is not None else None
    gfi_result["num_corr_err_f"] = round(norm_frob, 4) if norm_frob is not None else None
    gfi_result["combined_assoc_err"] = round(combined_assoc_err, 4) if combined_assoc_err is not None else None

    # Track maximum missingness-rate discrepancy explicitly (D8 + S3A-D3: per-dataset denominators!)
    missing_shifts_detail = []
    missing_rate_diffs = []
    for col, m in num_results.items():
        n_r = m.real_sample_size if m.real_sample_size is not None else m.sample_size
        n_s = m.synthetic_sample_size if m.synthetic_sample_size is not None else m.sample_size
        if n_r > 0 and n_s > 0:
            diff_r = abs((m.synthetic_missing_count / n_s) - (m.real_missing_count / n_r))
            missing_rate_diffs.append(diff_r)
            if diff_r >= 0.05:
                missing_shifts_detail.append({
                    "column": col,
                    "real_missing_rate": round(float(m.real_missing_count / n_r), 4),
                    "synthetic_missing_rate": round(float(m.synthetic_missing_count / n_s), 4),
                    "missing_rate_diff": round(float(diff_r), 4),
                })
    for col, m in cat_results.items():
        n_r = m.real_sample_size if m.real_sample_size is not None else m.sample_size
        n_s = m.synthetic_sample_size if m.synthetic_sample_size is not None else m.sample_size
        if n_r > 0 and n_s > 0:
            diff_r = abs((m.synthetic_missing_count / n_s) - (m.real_missing_count / n_r))
            missing_rate_diffs.append(diff_r)
            if diff_r >= 0.05:
                missing_shifts_detail.append({
                    "column": col,
                    "real_missing_rate": round(float(m.real_missing_count / n_r), 4),
                    "synthetic_missing_rate": round(float(m.synthetic_missing_count / n_s), 4),
                    "missing_rate_diff": round(float(diff_r), 4),
                })
    missing_shifts_detail.sort(key=lambda x: -x["missing_rate_diff"])
    max_missing_rate_diff = float(max(missing_rate_diffs)) if missing_rate_diffs else 0.0

    # 10. Domain Integrity Rules
    integrity_results = evaluate_domain_integrity_rules(
        real_df=eval_real,
        synthetic_df=eval_syn,
        domain=domain,
    )

    # Critical-defect & caveat synthesis (GFI-F1 + S3A-D2 + S3A-C2):
    # Separates synthetic defects, reference-data anomalies, and rare-category sampling omissions.
    severe_num_shifts = [
        {"column": col, "normalized_wasserstein_distance": round(float(m.normalized_wasserstein_distance), 4)}
        for col, m in num_results.items()
        if m.normalized_wasserstein_distance is not None and not math.isnan(m.normalized_wasserstein_distance) and m.normalized_wasserstein_distance >= 0.50
    ]
    severe_num_shifts.sort(key=lambda x: -x["normalized_wasserstein_distance"])

    severe_cat_shifts = []
    rare_category_omissions = []
    for col, m in cat_results.items():
        major_dropped = [c for c in m.dropped_categories if m.category_proportions_real.get(c, 0.0) >= 0.01]
        rare_dropped = [c for c in m.dropped_categories if m.category_proportions_real.get(c, 0.0) < 0.01]
        if (not math.isnan(m.total_variation_distance) and m.total_variation_distance >= 0.20) or major_dropped:
            major_preview = sorted(major_dropped, key=lambda c: -m.category_proportions_real.get(c, 0.0))[:50]
            severe_cat_shifts.append({
                "column": col,
                "tvd": round(float(m.total_variation_distance), 4),
                "dropped_categories": major_preview,
                "dropped_count": len(major_dropped),
            })
        if rare_dropped:
            rare_preview = sorted(rare_dropped, key=lambda c: -m.category_proportions_real.get(c, 0.0))[:25]
            rare_category_omissions.append({
                "column": col,
                "rare_dropped_categories": rare_preview,
                "rare_dropped_count": len(rare_dropped),
                "max_real_prop": round(float(max(m.category_proportions_real.get(c, 0.0) for c in rare_dropped)), 4),
            })
    severe_cat_shifts.sort(key=lambda x: -x["tvd"])

    # Deduplicate association pairs keeping largest shift
    _dedup_assoc: Dict[frozenset, AssociationMetricResult] = {}
    for am in assoc_results:
        if am.absolute_difference is None or math.isnan(am.absolute_difference):
            continue
        k = frozenset((am.column_a, am.column_b))
        prev = _dedup_assoc.get(k)
        if prev is None or am.absolute_difference > (prev.absolute_difference or -1.0):
            _dedup_assoc[k] = am
    severe_rel_shifts = [
        {
            "pair": f"{am.column_a} ↔ {am.column_b}",
            "metric_type": am.metric_type,
            "absolute_difference": round(float(am.absolute_difference), 4),
        }
        for am in _dedup_assoc.values()
        if am.absolute_difference is not None and am.absolute_difference >= 0.30
    ]
    severe_rel_shifts.sort(key=lambda x: -x["absolute_difference"])

    # Separate synthetic integrity violations from reference-data anomalies (S3A-D2)
    syn_integ_viols = int(integrity_results.get("with_synthetic_violations", integrity_results.get("with_violations", 0)) or 0)
    syn_integ_affected = int(integrity_results.get("affected_records", 0) or 0)
    real_integ_viols = int(integrity_results.get("with_real_violations", 0) or 0)
    real_integ_affected = int(integrity_results.get("real_affected_records", 0) or 0)
    reference_data_anomalies = [
        {
            "rule": r["rule"],
            "real_violations": int(r.get("real_violations", 0)),
            "real_rate_val": r.get("real_rate_val", 0.0),
        }
        for r in integrity_results.get("rules", [])
        if r.get("real_violations", 0) > 0
    ]

    has_critical_defects = bool(
        severe_num_shifts
        or severe_cat_shifts
        or severe_rel_shifts
        or missing_shifts_detail
        or syn_integ_viols > 0
    )

    critical_caveats = [
        "GFI is a mean aggregate similarity index on [0, 100], NOT a percentage of authenticity.",
        "GFI excludes missing-value shifts, domain integrity rule violations, and localized subgroup absence.",
        "GFI is sample-size dependent; do not compare GFI scores across audits with unequal sample sizes.",
    ]
    if has_critical_defects:
        critical_caveats.append(
            "One or more severe synthetic-data column, relationship, missingness, or integrity defects were detected "
            "and must be reviewed separately regardless of the composite GFI score."
        )
    if rare_category_omissions:
        critical_caveats.append(
            f"{len(rare_category_omissions)} column(s) had rare-category omissions (<1% reference prevalence), "
            "tracked separately from major category drops."
        )
    if real_integ_viols > 0:
        critical_caveats.append(
            f"{real_integ_viols} domain rule(s) showed anomalies in the reference dataset ({real_integ_affected} rows); "
            "these are tracked separately from synthetic-data violations."
        )

    critical_defects_summary = {
        "has_critical_defects": has_critical_defects,
        "severe_numerical_shifts": severe_num_shifts,
        "severe_categorical_shifts": severe_cat_shifts,
        "rare_category_omissions": rare_category_omissions,
        "severe_relationship_shifts": severe_rel_shifts,
        "missingness_shifts": missing_shifts_detail,
        "integrity_violations_count": syn_integ_viols,
        "integrity_affected_records": syn_integ_affected,
        "reference_integrity_violations_count": real_integ_viols,
        "reference_integrity_affected_records": real_integ_affected,
        "reference_data_anomalies": reference_data_anomalies,
        "caveats": critical_caveats,
    }
    gfi_result["critical_defects"] = critical_defects_summary
    gfi_result["max_missing_rate_diff"] = round(max_missing_rate_diff, 4)
    gfi_result["max_numerical_w_norm"] = round(float(max(valid_norm_w_dists)), 4) if valid_norm_w_dists else None
    gfi_result["max_categorical_tvd"] = round(float(max(valid_tvds)), 4) if valid_tvds else None
    gfi_result["max_association_diff"] = round(float(max(valid_corr_diffs)), 4) if valid_corr_diffs else None
    gfi_result["limitations"] = " ".join(critical_caveats)

    # 11. Validation and Reliability Evidence
    val_reliability = get_validation_reliability_checks()

    # 12. Key Findings Generation
    key_findings = generate_key_findings(
        gfi_dict=gfi_result,
        num_metrics=num_results,
        cat_metrics=cat_results,
        assoc_metrics=assoc_results,
        integrity_results=integrity_results,
    )

    summary_stats = {
        "mean_numerical_wasserstein_distance": (
            float(np.mean(valid_w_dists)) if valid_w_dists else None
        ),
        "median_numerical_wasserstein_distance": (
            float(np.median(valid_w_dists)) if valid_w_dists else None
        ),
        "mean_numerical_normalized_wasserstein_distance": mean_norm_w,
        "max_numerical_normalized_wasserstein_distance": (
            float(max(valid_norm_w_dists)) if valid_norm_w_dists else None
        ),
        "mean_categorical_tvd": mean_tvd,
        "median_categorical_tvd": (
            float(np.median(valid_tvds)) if valid_tvds else None
        ),
        "max_categorical_tvd": (
            float(max(valid_tvds)) if valid_tvds else None
        ),
        "mean_association_difference": (
            float(np.mean(valid_corr_diffs)) if valid_corr_diffs else None
        ),
        "max_association_difference": (
            float(max(valid_corr_diffs)) if valid_corr_diffs else None
        ),
        "frobenius_correlation_error": norm_frob,
        "raw_frobenius_correlation_norm": raw_frob,
        "categorical_association_error": cat_assoc_err,
        "max_missing_rate_diff": max_missing_rate_diff,
        "has_critical_defects": has_critical_defects,
        "global_fidelity_index": gfi_result.get("score"),
        "evaluated_numerical_columns_count": len(num_cols),
        "evaluated_categorical_columns_count": len(cat_cols),
        "evaluated_association_pairs_count": len(assoc_results),
    }

    report_warnings: List[str] = list(comp.warnings)
    # Phase 13 (S11-SC1): Surface suspected high-cardinality ID/free-text columns without dropping them
    high_card_id_cols = [
        col for col in cat_cols
        if eval_real[col].nunique(dropna=True) > max(50, int(0.5 * len(eval_real)))
    ]
    if high_card_id_cols:
        report_warnings.append(
            f"High-cardinality categorical/text column(s) detected ({', '.join(high_card_id_cols[:6])}). "
            "ID or free-text columns inflate TVD and can depress GFI even on real-vs-real baseline splits; "
            "consider excluding identifiers before fidelity comparison."
        )

    total_possible_num_pairs = len(num_cols) * (len(num_cols) - 1) // 2
    reported_num_pairs = sum(1 for a in assoc_results if a.metric_type == "pearson_correlation")
    if reported_num_pairs < total_possible_num_pairs:
        report_warnings.append(
            f"Pairwise numeric association reporting capped at top {reported_num_pairs} of "
            f"{total_possible_num_pairs} pairs ranked by largest |ΔPearson|/|ΔSpearman| shift; "
            f"GFI Frobenius correlation error uses all {total_possible_num_pairs} numeric pairs."
        )
    if is_equalized:
        report_warnings.append(
            f"Sample sizes equalized for Module 1 comparison: {n_comp:,} rows sampled per dataset "
            f"(from {real_rows:,} reference and {syn_rows:,} synthetic rows; seed={random_state})."
        )

    return GlobalFidelityReport(
        reference_row_count=real_rows,
        synthetic_row_count=syn_rows,
        comparison_sample_size=n_comp,
        equalized_sample_size=is_equalized,
        random_seed=random_state if is_equalized else None,
        numerical_metrics=num_results,
        categorical_metrics=cat_results,
        association_metrics=assoc_results,
        sentinel_analyses=sentinel_results,
        summary_statistics=summary_stats,
        warnings=report_warnings,
        global_fidelity_index=gfi_result,
        domain_integrity=integrity_results,
        validation_reliability=val_reliability,
        key_findings=key_findings,
        frobenius_correlation_error=norm_frob,
    )

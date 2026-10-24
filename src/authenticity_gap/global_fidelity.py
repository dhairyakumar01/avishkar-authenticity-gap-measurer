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

    interp = (
        f"Wasserstein distance: {w_dist:.4f} units. Mean shift: {mean_diff:+.4f}. "
        f"Std shift: {std_diff:+.4f}."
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
        warnings.append(
            f"Novel category/categories generated in synthetic data that were not present in reference: {novel_categories}"
        )
    if dropped_categories:
        warnings.append(
            f"Reference category/categories missing from synthetic data: {dropped_categories}"
        )

    # Track literal 'unknown' prevalence explicitly
    unknown_key = next((k for k in all_categories if k.strip().lower() == "unknown"), None)
    unknown_real_prop = r_props.get(unknown_key) if unknown_key else None
    unknown_syn_prop = s_props.get(unknown_key) if unknown_key else None

    interp = (
        f"Total Variation Distance: {tvd:.4f} (bounded 0 to 1). "
        f"Max category shift: {max_diff:.4f}."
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
    )


def compute_association_fidelity(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    numeric_columns: Sequence[str],
    categorical_columns: Sequence[str],
    max_pairs: int = 50,
    max_categorical_cardinality: int = 30,
) -> List[AssociationMetricResult]:
    """
    Compute pairwise association comparisons between columns.

    - Pearson and Spearman correlations for numeric-numeric column pairs.
    - Cramér's V for categorical-categorical column pairs with cardinality <= max_categorical_cardinality.
    """
    results: List[AssociationMetricResult] = []
    pair_count = 0
    sample_size = len(real_df)

    # 1. Numerical Pairs: Pearson and Spearman correlations
    num_cols = list(numeric_columns)
    for i in range(len(num_cols)):
        for j in range(i + 1, len(num_cols)):
            if pair_count >= max_pairs:
                break
            col_a = num_cols[i]
            col_b = num_cols[j]

            # Pearson
            try:
                r_clean = real_df[[col_a, col_b]].dropna()
                s_clean = synthetic_df[[col_a, col_b]].dropna()

                if len(r_clean) > 2 and len(s_clean) > 2:
                    r_corr = float(r_clean[col_a].corr(r_clean[col_b], method="pearson"))
                    s_corr = float(s_clean[col_a].corr(s_clean[col_b], method="pearson"))
                    diff = abs(s_corr - r_corr) if not (math.isnan(r_corr) or math.isnan(s_corr)) else None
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
            except Exception as exc:
                results.append(
                    AssociationMetricResult(
                        column_a=col_a,
                        column_b=col_b,
                        metric_type="pearson_correlation",
                        real_value=None,
                        synthetic_value=None,
                        absolute_difference=None,
                        sample_size=sample_size,
                        warnings=[f"Failed to calculate Pearson correlation: {exc}"],
                    )
                )

            # Spearman
            try:
                if len(r_clean) > 2 and len(s_clean) > 2:
                    r_spearman = float(r_clean[col_a].corr(r_clean[col_b], method="spearman"))
                    s_spearman = float(s_clean[col_a].corr(s_clean[col_b], method="spearman"))
                    diff_s = (
                        abs(s_spearman - r_spearman)
                        if not (math.isnan(r_spearman) or math.isnan(s_spearman))
                        else None
                    )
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
            except Exception as exc:
                results.append(
                    AssociationMetricResult(
                        column_a=col_a,
                        column_b=col_b,
                        metric_type="spearman_correlation",
                        real_value=None,
                        synthetic_value=None,
                        absolute_difference=None,
                        sample_size=sample_size,
                        warnings=[f"Failed to calculate Spearman correlation: {exc}"],
                    )
                )

            pair_count += 1

    # 2. Categorical Pairs: Cramér's V
    cat_cols = [
        c
        for c in categorical_columns
        if real_df[c].nunique(dropna=True) <= max_categorical_cardinality
        and synthetic_df[c].nunique(dropna=True) <= max_categorical_cardinality
    ]

    for i in range(len(cat_cols)):
        for j in range(i + 1, len(cat_cols)):
            if pair_count >= max_pairs * 2:
                break
            col_a = cat_cols[i]
            col_b = cat_cols[j]

            warnings_cramer: List[str] = []
            try:
                # Build contingency tables
                ct_real = pd.crosstab(real_df[col_a], real_df[col_b])
                ct_syn = pd.crosstab(synthetic_df[col_a], synthetic_df[col_b])

                # Check if dimensions allow Cramér's V (> 1 row and > 1 col)
                if ct_real.shape[0] < 2 or ct_real.shape[1] < 2:
                    warnings_cramer.append(f"Reference contingency table has degenerate shape {ct_real.shape}.")
                    v_real = None
                else:
                    v_real = float(contingency_association(ct_real.to_numpy(), method="cramer"))

                if ct_syn.shape[0] < 2 or ct_syn.shape[1] < 2:
                    warnings_cramer.append(f"Synthetic contingency table has degenerate shape {ct_syn.shape}.")
                    v_syn = None
                else:
                    v_syn = float(contingency_association(ct_syn.to_numpy(), method="cramer"))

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

            pair_count += 1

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
    max_association_pairs: int = 50,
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
        eval_real = real_df.copy()
        eval_syn = synthetic_df.copy()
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

    # 6. Association Fidelity
    assoc_results = compute_association_fidelity(
        real_df=eval_real,
        synthetic_df=eval_syn,
        numeric_columns=num_cols,
        categorical_columns=cat_cols,
        max_pairs=max_association_pairs,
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

    # 8. Unaggregated Summary Statistics
    valid_w_dists = [m.wasserstein_distance for m in num_results.values() if not math.isnan(m.wasserstein_distance)]
    valid_tvds = [m.total_variation_distance for m in cat_results.values() if not math.isnan(m.total_variation_distance)]
    valid_corr_diffs = [
        m.absolute_difference
        for m in assoc_results
        if m.absolute_difference is not None and not math.isnan(m.absolute_difference)
    ]

    summary_stats = {
        "mean_numerical_wasserstein_distance": (
            float(np.mean(valid_w_dists)) if valid_w_dists else None
        ),
        "median_numerical_wasserstein_distance": (
            float(np.median(valid_w_dists)) if valid_w_dists else None
        ),
        "mean_categorical_tvd": (
            float(np.mean(valid_tvds)) if valid_tvds else None
        ),
        "median_categorical_tvd": (
            float(np.median(valid_tvds)) if valid_tvds else None
        ),
        "mean_association_difference": (
            float(np.mean(valid_corr_diffs)) if valid_corr_diffs else None
        ),
        "evaluated_numerical_columns_count": len(num_cols),
        "evaluated_categorical_columns_count": len(cat_cols),
        "evaluated_association_pairs_count": len(assoc_results),
    }

    report_warnings: List[str] = list(comp.warnings)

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
    )

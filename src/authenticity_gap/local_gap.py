"""
Module D: Local Authenticity Gap Detection for the Synthetic-Data Authenticity Gap Measurer.

Provides research-backed, interpretable local authenticity gap detection:
- Discretizes numerical features using training-fitted quantiles and isolates domain sentinels.
- Mines candidate multi-attribute conjunctions (1D and 2D) strictly from training data.
- Evaluates candidate subgroups against independent reference holdout data and synthetic data.
- Handles unequal precision and sample asymmetry (e.g. 9,043 reference vs 500 synthetic).
- Executes independent, parallel inferential pipelines for gap detection (Fisher/Score + BH/BY FDR)
  and practical equivalence testing (TOST + BH/BY FDR) with explicit conflict resolution.
- Separates sample count conditions from inferential significance.
- Replaces naive "balanced" labels with statistically supported equivalence within margin delta.
- Provides repeated real-vs-real resampling calibration diagnostics.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd
from scipy import stats
from scipy.stats import norm

from authenticity_gap.data_preparation import (
    CompatibilityReport,
    check_dataset_compatibility,
    validate_dataset_compatibility,
)


class LocalGapError(Exception):
    """Base exception for local gap detection errors."""


class DiscretizationError(LocalGapError):
    """Raised when numerical discretization or schema transformation fails."""


class CandidateMiningError(LocalGapError):
    """Raised when candidate subgroup mining fails."""


class EvaluationError(LocalGapError):
    """Raised when subgroup evaluation fails."""


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SubgroupPredicate:
    """Defines a single feature condition within a multi-attribute subgroup."""

    column: str
    operator: str  # '==', 'in', 'between'
    value: Any
    description: str

    def matches(self, series: pd.Series) -> pd.Series:
        """Evaluate predicate boolean mask against a pandas Series."""
        if self.operator == "==":
            return series == self.value
        elif self.operator == "in":
            return series.isin(self.value)
        elif self.operator == "between":
            low, high = self.value
            return (series >= low) & (series <= high)
        else:
            raise ValueError(f"Unsupported predicate operator: {self.operator}")


@dataclass(frozen=True)
class SubgroupDefinition:
    """Defines an interpretable multi-attribute subgroup conjunction."""

    subgroup_id: str
    predicates: Tuple[SubgroupPredicate, ...]
    dimension: int
    description: str
    training_count: Optional[int] = None
    training_prevalence: Optional[float] = None

    def matches(self, df: pd.DataFrame) -> pd.Series:
        """Evaluate full conjunction mask on a DataFrame."""
        if not self.predicates:
            return pd.Series(True, index=df.index)
        mask = pd.Series(True, index=df.index)
        for pred in self.predicates:
            if pred.column not in df.columns:
                raise EvaluationError(f"Column '{pred.column}' not found in DataFrame.")
            mask = mask & pred.matches(df[pred.column])
        return mask

    def to_dict(self) -> Dict[str, Any]:
        return {
            "subgroup_id": self.subgroup_id,
            "dimension": self.dimension,
            "description": self.description,
            "training_count": self.training_count,
            "training_prevalence": self.training_prevalence,
            "predicates": [
                {
                    "column": p.column,
                    "operator": p.operator,
                    "value": str(p.value),
                    "description": p.description,
                }
                for p in self.predicates
            ],
        }


@dataclass
class DiscretizationSchema:
    """
    Frozen discretization parameters fitted strictly on training data.
    Ensures identical binning and sentinel handling across holdout and synthetic data.
    """

    numerical_columns: List[str]
    bin_edges: Dict[str, List[float]]
    bin_labels: Dict[str, List[str]]
    sentinel_values: Dict[str, List[Any]]
    categorical_levels: Dict[str, List[str]]

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Apply frozen transformations to a DataFrame defensively.
        Preserves original columns while creating discrete representations for mining.
        """
        transformed = df.copy()

        for col in self.numerical_columns:
            if col not in transformed.columns:
                continue

            raw_series = transformed[col]
            discretized_col = col + "_binned"
            res_series = pd.Series(index=transformed.index, dtype=object)

            # 1. Handle sentinels
            sentinels = self.sentinel_values.get(col, [])
            sentinel_mask = pd.Series(False, index=transformed.index)
            for s_val in sentinels:
                s_match = raw_series == s_val
                if s_match.any():
                    res_series[s_match] = f"sentinel_{s_val}"
                    sentinel_mask = sentinel_mask | s_match

            # 2. Bin remaining non-sentinel values using open-ended intervals
            non_sentinel_mask = ~sentinel_mask
            if non_sentinel_mask.any():
                edges = self.bin_edges[col]
                labels = self.bin_labels[col]

                # pd.cut with open-ended (-inf, inf) handles out-of-bounds values
                binned_vals = pd.cut(
                    raw_series[non_sentinel_mask],
                    bins=edges,
                    labels=labels,
                    include_lowest=True,
                )
                res_series[non_sentinel_mask] = binned_vals.astype(str)

            transformed[discretized_col] = res_series.fillna("__missing__")

        return transformed

    def to_dict(self) -> Dict[str, Any]:
        return {
            "numerical_columns": self.numerical_columns,
            "bin_edges": self.bin_edges,
            "bin_labels": self.bin_labels,
            "sentinel_values": self.sentinel_values,
            "categorical_levels": {
                k: list(v) for k, v in self.categorical_levels.items()
            },
        }


@dataclass
class SubgroupMetricResult:
    """
    Comprehensive evaluation metrics and inferential classifications for a single subgroup.
    """

    subgroup: SubgroupDefinition
    stream: str  # 'stream_a_standard' | 'stream_b_zero_reference'
    support_tier: str  # 'tier_a1_unsupported', 'tier_a2_descriptive', 'tier_a3_inferential', 'tier_b1_unsupported_novel', 'tier_b2_descriptive_novel', 'tier_b3_inferential_novel'
    reference_count: int
    reference_prevalence: float
    synthetic_count: int
    synthetic_prevalence: float
    absolute_difference: float
    relative_representation_ratio: Optional[float]
    smoothed_representation_ratio: float
    ci_reference_prevalence: Tuple[float, float]
    ci_synthetic_prevalence: Tuple[float, float]
    ci_absolute_difference_90: Tuple[float, float]
    ci_absolute_difference_95: Tuple[float, float]
    ci_log_rr_wald_95: Optional[Tuple[float, float]]
    gap_test_type: str
    gap_p_value_raw: Optional[float]
    gap_p_value_adjusted_bh: Optional[float]
    gap_p_value_adjusted_by: Optional[float]
    gap_hypothesis_rejected: bool
    tost_p_value_raw: Optional[float]
    tost_p_value_adjusted_bh: Optional[float]
    tost_p_value_adjusted_by: Optional[float]
    tost_hypothesis_rejected: bool
    status: str
    flags: List[str] = field(default_factory=list)
    interpretation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["subgroup"] = self.subgroup.to_dict()
        return d


@dataclass
class CalibrationDiagnosticResult:
    """Summary of repeated real-versus-real resampling calibration diagnostics."""

    num_resample_iterations: int
    num_hypotheses_per_iteration: int
    fdr_q_threshold: float
    mean_discoveries: float
    median_discoveries: float
    p95_discoveries: float
    max_discoveries: int
    empirical_max_abs_diff: float
    empirical_p95_abs_diff: float
    notes: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class LocalGapReport:
    """Comprehensive structured report for Module D Local Authenticity Gap Detection."""

    reference_row_count: int
    synthetic_row_count: int
    is_matched_sample_size: bool
    total_candidates_mined: int
    evaluated_subgroups_count: int
    inferential_subgroups_count: int
    descriptive_subgroups_count: int
    unsupported_subgroups_count: int
    subgroup_results: List[SubgroupMetricResult]
    missing_subgroups: List[SubgroupMetricResult]
    underrepresented_subgroups: List[SubgroupMetricResult]
    overrepresented_subgroups: List[SubgroupMetricResult]
    divergent_subgroups: List[SubgroupMetricResult]
    novel_subgroups: List[SubgroupMetricResult]
    equivalent_subgroups: List[SubgroupMetricResult]
    calibration_diagnostic: Optional[CalibrationDiagnosticResult] = None
    summary_table: Dict[str, int] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reference_row_count": self.reference_row_count,
            "synthetic_row_count": self.synthetic_row_count,
            "is_matched_sample_size": self.is_matched_sample_size,
            "total_candidates_mined": self.total_candidates_mined,
            "evaluated_subgroups_count": self.evaluated_subgroups_count,
            "inferential_subgroups_count": self.inferential_subgroups_count,
            "descriptive_subgroups_count": self.descriptive_subgroups_count,
            "unsupported_subgroups_count": self.unsupported_subgroups_count,
            "summary_table": self.summary_table,
            "warnings": self.warnings,
            "calibration_diagnostic": (
                self.calibration_diagnostic.to_dict()
                if self.calibration_diagnostic
                else None
            ),
            "subgroup_results": [r.to_dict() for r in self.subgroup_results],
        }

    def to_dataframe(self) -> pd.DataFrame:
        """Flatten evaluated subgroups into a tabular pandas DataFrame."""
        rows = []
        for r in self.subgroup_results:
            rows.append({
                "subgroup_id": r.subgroup.subgroup_id,
                "description": r.subgroup.description,
                "dimension": r.subgroup.dimension,
                "stream": r.stream,
                "support_tier": r.support_tier,
                "status": r.status,
                "ref_count": r.reference_count,
                "ref_prev": r.reference_prevalence,
                "synth_count": r.synthetic_count,
                "synth_prev": r.synthetic_prevalence,
                "abs_diff": r.absolute_difference,
                "rr": r.relative_representation_ratio,
                "rr_smooth": r.smoothed_representation_ratio,
                "ci_diff_90_low": r.ci_absolute_difference_90[0],
                "ci_diff_90_high": r.ci_absolute_difference_90[1],
                "gap_p_raw": r.gap_p_value_raw,
                "gap_p_adj_bh": r.gap_p_value_adjusted_bh,
                "gap_p_adj_by": r.gap_p_value_adjusted_by,
                "gap_rejected": r.gap_hypothesis_rejected,
                "tost_p_raw": r.tost_p_value_raw,
                "tost_p_adj_bh": r.tost_p_value_adjusted_bh,
                "tost_rejected": r.tost_hypothesis_rejected,
                "flags": "; ".join(r.flags),
                "interpretation": r.interpretation,
            })
        return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Mathematical & Statistical Kernels
# ---------------------------------------------------------------------------


def wilson_score_interval(
    count: int, total: int, alpha: float = 0.05
) -> Tuple[float, float]:
    """
    Calculate the two-sided Wilson score confidence interval for a single binomial proportion.
    Accurate near boundaries (p ≈ 0 or p ≈ 1) and small sample sizes.
    """
    if total <= 0:
        return (0.0, 0.0)
    if count <= 0:
        z = norm.ppf(1.0 - alpha / 2.0)
        z2 = z * z
        n = float(total)
        upper = z2 / (n + z2)
        return (0.0, float(min(1.0, upper)))
    if count >= total:
        z = norm.ppf(1.0 - alpha / 2.0)
        z2 = z * z
        n = float(total)
        lower = n / (n + z2)
        return (float(max(0.0, lower)), 1.0)

    p_hat = count / total
    z = norm.ppf(1.0 - alpha / 2.0)
    z2 = z * z
    n = float(total)

    denominator = 1.0 + z2 / n
    center = (p_hat + z2 / (2.0 * n)) / denominator
    half_width = (z * math.sqrt(p_hat * (1.0 - p_hat) / n + z2 / (4.0 * n * n))) / denominator

    lower = max(0.0, center - half_width)
    upper = min(1.0, center + half_width)
    return (float(lower), float(upper))


def newcombe_hybrid_score_interval(
    n_synth: int,
    N_synth: int,
    n_ref: int,
    N_ref: int,
    confidence_level: float = 0.90,
) -> Tuple[float, float]:
    """
    Compute Newcombe (1998) Method 10 hybrid score interval for proportion difference Δp = p_synth - p_ref.
    Maintains nominal coverage under severe sample size asymmetry without Wald breakdown.
    """
    if N_synth <= 0 or N_ref <= 0:
        return (0.0, 0.0)

    alpha = 1.0 - confidence_level
    p_synth = n_synth / N_synth
    p_ref = n_ref / N_ref
    diff = p_synth - p_ref

    # Compute independent Wilson score bounds
    l_synth, u_synth = wilson_score_interval(n_synth, N_synth, alpha=alpha)
    l_ref, u_ref = wilson_score_interval(n_ref, N_ref, alpha=alpha)

    # Hybrid combination formula
    lower = diff - math.sqrt((p_synth - l_synth) ** 2 + (u_ref - p_ref) ** 2)
    upper = diff + math.sqrt((u_synth - p_synth) ** 2 + (p_ref - l_ref) ** 2)

    return (max(-1.0, float(lower)), min(1.0, float(upper)))


def compute_newcombe_tost_p(
    n_synth: int,
    N_synth: int,
    n_ref: int,
    N_ref: int,
    delta: float,
) -> float:
    """
    Compute exact Two One-Sided Test (TOST) p-value by inverting the Newcombe Hybrid Score Interval.

    Mathematically guarantees that p_tost < alpha if and only if the (1 - 2*alpha)
    two-sided Newcombe confidence interval lies strictly within (-delta, +delta).
    For alpha = 0.05, this corresponds precisely to the 90% Newcombe interval rule.
    """
    if N_synth <= 0 or N_ref <= 0 or delta <= 0:
        return 1.0

    p_synth = n_synth / N_synth
    p_ref = n_ref / N_ref
    diff = p_synth - p_ref

    # If the point estimate is already at or outside equivalence bounds, H0 cannot be rejected
    if abs(diff) >= delta:
        return 1.0

    # Binary search for critical confidence level C in (0, 1) where interval touches boundaries
    # C = 1 - 2*alpha => alpha = (1 - C) / 2
    low_c = 0.0
    high_c = 1.0 - 1e-9

    for _ in range(35):
        mid_c = (low_c + high_c) / 2.0
        l_bound, u_bound = newcombe_hybrid_score_interval(
            n_synth, N_synth, n_ref, N_ref, confidence_level=mid_c
        )
        if l_bound > -delta and u_bound < delta:
            low_c = mid_c
        else:
            high_c = mid_c

    c_star = (low_c + high_c) / 2.0
    p_val = max(0.0, min(1.0, (1.0 - c_star) / 2.0))
    return float(p_val)


def calculate_wald_log_rr_se(
    n_synth: int, N_synth: int, n_ref: int, N_ref: int
) -> Optional[float]:
    """
    Compute standard independent-binomial standard error of ln(RR):
    SE(ln RR) = sqrt((1 - p_synth) / (N_synth * p_synth) + (1 - p_ref) / (N_ref * p_ref))
    Strictly defined when both n_synth > 0 and n_ref > 0.
    """
    if n_synth <= 0 or n_ref <= 0 or N_synth <= 0 or N_ref <= 0:
        return None
    p_synth = n_synth / N_synth
    p_ref = n_ref / N_ref
    term1 = (1.0 - p_synth) / float(n_synth)
    term2 = (1.0 - p_ref) / float(n_ref)
    return float(math.sqrt(term1 + term2))


def adjust_p_values_bh(p_values: Sequence[float]) -> List[float]:
    """Benjamini-Hochberg False Discovery Rate (FDR) adjustment."""
    n = len(p_values)
    if n == 0:
        return []

    # Sort p-values with original indices
    indexed_p = sorted(enumerate(p_values), key=lambda x: x[1])
    adjusted = [1.0] * n

    # Cumulative minimum from largest rank down
    cum_min = 1.0
    for rank in range(n, 0, -1):
        idx, p_val = indexed_p[rank - 1]
        raw_adj = (float(n) / float(rank)) * p_val
        cum_min = min(cum_min, raw_adj)
        adjusted[idx] = min(1.0, max(0.0, cum_min))

    return adjusted


def adjust_p_values_by(p_values: Sequence[float]) -> List[float]:
    """Benjamini-Yekutieli adjustment under arbitrary dependence structures."""
    n = len(p_values)
    if n == 0:
        return []
    bh_adjusted = adjust_p_values_bh(p_values)
    c_m = sum(1.0 / float(i) for i in range(1, n + 1))
    return [min(1.0, p * c_m) for p in bh_adjusted]


# ---------------------------------------------------------------------------
# Core Module Functions
# ---------------------------------------------------------------------------


def fit_discretization_schema(
    train_df: pd.DataFrame,
    numerical_columns: Optional[List[str]] = None,
    sentinel_rules: Optional[Dict[str, List[Any]]] = None,
    num_quantiles: int = 4,
) -> DiscretizationSchema:
    """
    Fit immutable discretization schema strictly on real training data.

    Parameters
    ----------
    train_df : pd.DataFrame
        Real training partition (e.g. real_train.csv). Must not use holdout data.
    numerical_columns : Optional[List[str]]
        Explicit numerical columns to discretize. If None, inferred automatically.
    sentinel_rules : Optional[Dict[str, List[Any]]]
        Map of column name to sentinel values to isolate (e.g. {'pdays': [-1], 'previous': [0]}).
    num_quantiles : int, default 4
        Number of quantile bins (e.g. 4 for quartiles).
    """
    if train_df.empty:
        raise DiscretizationError("Training DataFrame cannot be empty.")

    sentinel_rules = sentinel_rules or {"pdays": [-1]}

    if numerical_columns is None:
        numerical_columns = train_df.select_dtypes(include=[np.number]).columns.tolist()

    bin_edges: Dict[str, List[float]] = {}
    bin_labels: Dict[str, List[str]] = {}
    categorical_levels: Dict[str, List[str]] = {}

    for col in numerical_columns:
        if col not in train_df.columns:
            continue

        raw_col = train_df[col].dropna()
        sentinels = sentinel_rules.get(col, [])
        non_sentinel = raw_col[~raw_col.isin(sentinels)]

        if non_sentinel.empty or non_sentinel.nunique() < num_quantiles:
            # Fall back to unique min/max bounds if non-sentinel values have low diversity
            u_vals = sorted(non_sentinel.unique())
            if len(u_vals) <= 1:
                edges = [-np.inf, np.inf]
                labels = ["all_values"]
            else:
                edges = [-np.inf] + u_vals[1:-1] + [np.inf]
                labels = [f"q_bin_{i}" for i in range(len(edges) - 1)]
        else:
            q_probs = np.linspace(0, 1, num_quantiles + 1)[1:-1]
            cutoffs = np.quantile(non_sentinel, q_probs).tolist()
            unique_cutoffs = sorted(list(set(cutoffs)))

            edges = [-np.inf] + unique_cutoffs + [np.inf]
            labels = []
            for i in range(len(edges) - 1):
                low_str = "-inf" if np.isneginf(edges[i]) else f"{edges[i]:.1f}"
                high_str = "+inf" if np.isposinf(edges[i + 1]) else f"{edges[i+1]:.1f}"
                labels.append(f"({low_str}, {high_str}]")

        bin_edges[col] = edges
        bin_labels[col] = labels

    # Record training categorical levels for unseen level detection
    cat_cols = train_df.select_dtypes(include=["object", "category"]).columns
    for c in cat_cols:
        categorical_levels[c] = train_df[c].astype(str).unique().tolist()

    return DiscretizationSchema(
        numerical_columns=numerical_columns,
        bin_edges=bin_edges,
        bin_labels=bin_labels,
        sentinel_values=sentinel_rules,
        categorical_levels=categorical_levels,
    )


def mine_candidate_subgroups(
    train_df: pd.DataFrame,
    schema: DiscretizationSchema,
    max_dimension: int = 2,
    min_training_support: int = 30,
    feature_columns: Optional[List[str]] = None,
    target_3d_features: Optional[List[str]] = None,
) -> List[SubgroupDefinition]:
    """
    Mine candidate subgroups strictly from training data satisfying support bounds.

    Parameters
    ----------
    train_df : pd.DataFrame
        Real training partition.
    schema : DiscretizationSchema
        Frozen schema fitted on training data.
    max_dimension : int, default 2
        Maximum combinatorial dimension (1 for marginals, 2 for pairwise conjunctions).
    min_training_support : int, default 30
        Minimum occurrence count in training data to enter the candidate registry.
    feature_columns : Optional[List[str]]
        Subset of features to mine. If None, uses all categorical and binned numerical columns.
    target_3d_features : Optional[List[str]]
        Optional list of feature names to form targeted 3-way conjunctions without explosion.
    """
    transformed = schema.transform(train_df)
    n_train = len(transformed)

    # Determine candidate feature columns (categorical and binned columns)
    binned_cols = [c + "_binned" for c in schema.numerical_columns if c + "_binned" in transformed.columns]
    raw_cat_cols = [c for c in transformed.columns if c in schema.categorical_levels]

    if feature_columns:
        valid_cols = []
        for col in feature_columns:
            if col in raw_cat_cols:
                valid_cols.append(col)
            elif col + "_binned" in binned_cols:
                valid_cols.append(col + "_binned")
        mine_cols = valid_cols
    else:
        mine_cols = raw_cat_cols + binned_cols

    candidates: List[SubgroupDefinition] = []
    seen_ids = set()

    # 1. Dimension 1: Marginal Subgroups
    for col in mine_cols:
        counts = transformed[col].value_counts()
        for val, cnt in counts.items():
            if cnt >= min_training_support:
                val_str = str(val)
                disp_col = col.replace("_binned", "")
                sub_id = f"1D_{disp_col}_{val_str}"
                if sub_id not in seen_ids:
                    seen_ids.add(sub_id)
                    pred = SubgroupPredicate(
                        column=col,
                        operator="==",
                        value=val,
                        description=f"{disp_col} == '{val_str}'",
                    )
                    candidates.append(
                        SubgroupDefinition(
                            subgroup_id=sub_id,
                            predicates=(pred,),
                            dimension=1,
                            description=f"{disp_col} = {val_str}",
                            training_count=int(cnt),
                            training_prevalence=float(cnt / n_train),
                        )
                    )

    # 2. Dimension 2: Pairwise Feature Conjunctions
    if max_dimension >= 2:
        col_pairs = list(itertools.combinations(mine_cols, 2))
        for col1, col2 in col_pairs:
            # Skip pairing a raw numerical column with its own binned version
            if col1.replace("_binned", "") == col2.replace("_binned", ""):
                continue

            ct = pd.crosstab(transformed[col1], transformed[col2])
            for val1 in ct.index:
                for val2 in ct.columns:
                    cnt = ct.loc[val1, val2]
                    if cnt >= min_training_support:
                        disp_c1 = col1.replace("_binned", "")
                        disp_c2 = col2.replace("_binned", "")
                        sub_id = f"2D_{disp_c1}_{val1}__AND__{disp_c2}_{val2}"
                        if sub_id not in seen_ids:
                            seen_ids.add(sub_id)
                            pred1 = SubgroupPredicate(
                                column=col1,
                                operator="==",
                                value=val1,
                                description=f"{disp_c1} == '{val1}'",
                            )
                            pred2 = SubgroupPredicate(
                                column=col2,
                                operator="==",
                                value=val2,
                                description=f"{disp_c2} == '{val2}'",
                            )
                            candidates.append(
                                SubgroupDefinition(
                                    subgroup_id=sub_id,
                                    predicates=(pred1, pred2),
                                    dimension=2,
                                    description=f"{disp_c1}={val1} & {disp_c2}={val2}",
                                    training_count=int(cnt),
                                    training_prevalence=float(cnt / n_train),
                                )
                            )

    # 3. Optional Dimension 3: Targeted 3D Conjunctions
    if max_dimension >= 3 and target_3d_features and len(target_3d_features) >= 3:
        target_cols = [
            c if c in transformed.columns else c + "_binned"
            for c in target_3d_features
            if (c in transformed.columns or c + "_binned" in transformed.columns)
        ]
        if len(target_cols) >= 3:
            for c1, c2, c3 in itertools.combinations(target_cols, 3):
                grp = transformed.groupby([c1, c2, c3], observed=True).size()
                for (v1, v2, v3), cnt in grp.items():
                    if cnt >= min_training_support:
                        d1 = c1.replace("_binned", "")
                        d2 = c2.replace("_binned", "")
                        d3 = c3.replace("_binned", "")
                        sub_id = f"3D_{d1}_{v1}__{d2}_{v2}__{d3}_{v3}"
                        if sub_id not in seen_ids:
                            seen_ids.add(sub_id)
                            p1 = SubgroupPredicate(c1, "==", v1, f"{d1} == '{v1}'")
                            p2 = SubgroupPredicate(c2, "==", v2, f"{d2} == '{v2}'")
                            p3 = SubgroupPredicate(c3, "==", v3, f"{d3} == '{v3}'")
                            candidates.append(
                                SubgroupDefinition(
                                    subgroup_id=sub_id,
                                    predicates=(p1, p2, p3),
                                    dimension=3,
                                    description=f"{d1}={v1} & {d2}={v2} & {d3}={v3}",
                                    training_count=int(cnt),
                                    training_prevalence=float(cnt / n_train),
                                )
                            )

    return candidates


def evaluate_local_gaps(
    real_reference_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    schema: DiscretizationSchema,
    candidate_subgroups: List[SubgroupDefinition],
    min_desc_support: int = 10,
    min_infer_support: int = 30,
    min_novel_desc_support: int = 5,
    min_novel_infer_support: int = 10,
    min_absolute_difference: float = 0.01,
    equivalence_margin_delta: float = 0.015,
    fdr_q_level: float = 0.05,
    relative_ratio_lower: float = 0.25,
    relative_ratio_upper: float = 4.00,
    targeted_subgroup_ids: Optional[Sequence[str]] = None,
) -> LocalGapReport:
    """
    Evaluate candidate subgroups against independent reference holdout data and synthetic data.

    Enforces:
    - Parallel independent inferential pipelines for gap detection and TOST equivalence.
    - Multiple-testing adjustment using Benjamini-Hochberg and Benjamini-Yekutieli.
    - Transparent classification taxonomy without ambiguous 'balanced' labels.
    - Zero-reference novel subgroup stream handling.
    """
    validate_dataset_compatibility(real_reference_df, synthetic_df)

    N_ref = len(real_reference_df)
    N_synth = len(synthetic_df)

    if N_ref == 0 or N_synth == 0:
        raise EvaluationError("Reference and synthetic datasets must contain at least 1 row.")

    # Apply frozen discretization transformations
    t_ref = schema.transform(real_reference_df)
    t_synth = schema.transform(synthetic_df)

    targeted_set = set(targeted_subgroup_ids or [])

    # Evaluate counts and empirical metrics for every candidate
    eval_records = []
    gap_test_candidates_idx = []
    tost_test_candidates_idx = []
    novelty_test_candidates_idx = []

    for idx, candidate in enumerate(candidate_subgroups):
        mask_ref = candidate.matches(t_ref)
        mask_synth = candidate.matches(t_synth)

        n_ref = int(mask_ref.sum())
        n_synth = int(mask_synth.sum())

        p_ref = float(n_ref / N_ref)
        p_synth = float(n_synth / N_synth)
        diff = float(p_synth - p_ref)

        raw_rr = float(p_synth / p_ref) if (n_ref > 0 and n_synth > 0) else None
        smooth_rr = float(((n_synth + 0.5) / (N_synth + 1.0)) / ((n_ref + 0.5) / (N_ref + 1.0)))

        # Wilson score CIs for individual proportions
        ci_ref = wilson_score_interval(n_ref, N_ref, alpha=0.05)
        ci_synth = wilson_score_interval(n_synth, N_synth, alpha=0.05)

        # Newcombe hybrid score CIs for difference Δp (90% for TOST parity, 95% for reporting)
        ci_diff_90 = newcombe_hybrid_score_interval(n_synth, N_synth, n_ref, N_ref, confidence_level=0.90)
        ci_diff_95 = newcombe_hybrid_score_interval(n_synth, N_synth, n_ref, N_ref, confidence_level=0.95)

        # Approximate descriptive Wald CI for log(RR)
        se_log_rr = calculate_wald_log_rr_se(n_synth, N_synth, n_ref, N_ref)
        if se_log_rr is not None and raw_rr is not None and raw_rr > 0:
            z_crit = 1.95996
            ci_rr_wald = (
                float(math.exp(math.log(raw_rr) - z_crit * se_log_rr)),
                float(math.exp(math.log(raw_rr) + z_crit * se_log_rr)),
            )
        else:
            ci_rr_wald = None

        # Determine Stream and Support Tier
        is_targeted = candidate.subgroup_id in targeted_set

        if n_ref > 0:
            stream = "stream_a_standard"
            if n_ref < min_desc_support and not is_targeted:
                support_tier = "tier_a1_unsupported"
            elif n_ref < min_infer_support and not is_targeted:
                support_tier = "tier_a2_descriptive"
            else:
                support_tier = "tier_a3_inferential"
                gap_test_candidates_idx.append(idx)
                tost_test_candidates_idx.append(idx)
        else:
            stream = "stream_b_zero_reference"
            if n_synth < min_novel_desc_support and not is_targeted:
                support_tier = "tier_b1_unsupported_novel"
            elif n_synth < min_novel_infer_support and not is_targeted:
                support_tier = "tier_b2_descriptive_novel"
            else:
                support_tier = "tier_b3_inferential_novel"
                novelty_test_candidates_idx.append(idx)

        eval_records.append({
            "candidate": candidate,
            "stream": stream,
            "support_tier": support_tier,
            "n_ref": n_ref,
            "p_ref": p_ref,
            "n_synth": n_synth,
            "p_synth": p_synth,
            "diff": diff,
            "raw_rr": raw_rr,
            "smooth_rr": smooth_rr,
            "ci_ref": ci_ref,
            "ci_synth": ci_synth,
            "ci_diff_90": ci_diff_90,
            "ci_diff_95": ci_diff_95,
            "ci_rr_wald": ci_rr_wald,
            "is_targeted": is_targeted,
            "gap_p_raw": None,
            "gap_test_type": "withheld",
            "tost_p_raw": None,
        })

    # -----------------------------------------------------------------------
    # Pipeline 1: Gap Hypothesis Testing (H0: Δp = 0 vs H1: Δp ≠ 0)
    # -----------------------------------------------------------------------
    for idx in gap_test_candidates_idx:
        rec = eval_records[idx]
        n_s, N_s = rec["n_synth"], N_synth
        n_r, N_r = rec["n_ref"], N_ref

        table = [[n_s, N_s - n_s], [n_r, N_r - n_r]]
        # Check expected counts under H0
        pooled_p = (n_s + n_r) / (N_s + N_r)
        exp_cells = [N_s * pooled_p, N_s * (1 - pooled_p), N_r * pooled_p, N_r * (1 - pooled_p)]

        if min(exp_cells) < 5.0 or n_s == 0:
            # Exact Fisher test for small/sparse cells
            _, p_val = stats.fisher_exact(table, alternative="two-sided")
            rec["gap_test_type"] = "fisher_exact"
        else:
            # Score z-test
            se_pooled = math.sqrt(pooled_p * (1.0 - pooled_p) * (1.0 / N_s + 1.0 / N_r))
            z_stat = (rec["p_synth"] - rec["p_ref"]) / se_pooled
            p_val = 2.0 * (1.0 - norm.cdf(abs(z_stat)))
            rec["gap_test_type"] = "two_proportion_score"

        rec["gap_p_raw"] = float(p_val)

    # -----------------------------------------------------------------------
    # Pipeline 2: TOST Equivalence Testing (H01: Δp <= -δ or H02: Δp >= +δ)
    # Using exact Newcombe Hybrid Score Interval inversion for 100% mathematical
    # parity with the 90% confidence interval inclusion rule.
    # -----------------------------------------------------------------------
    for idx in tost_test_candidates_idx:
        rec = eval_records[idx]
        rec["tost_p_raw"] = compute_newcombe_tost_p(
            rec["n_synth"], N_synth, rec["n_ref"], N_ref, delta=equivalence_margin_delta
        )

    # -----------------------------------------------------------------------
    # Stream B: Novelty Testing (Fisher Exact vs H0: p_synth = p_ref)
    # -----------------------------------------------------------------------
    for idx in novelty_test_candidates_idx:
        rec = eval_records[idx]
        table = [[rec["n_synth"], N_synth - rec["n_synth"]], [rec["n_ref"], N_ref - rec["n_ref"]]]
        _, p_val = stats.fisher_exact(table, alternative="two-sided")
        rec["gap_test_type"] = "fisher_exact_novelty"
        rec["gap_p_raw"] = float(p_val)

    # -----------------------------------------------------------------------
    # Multiplicity Adjustments (Benjamini-Hochberg & Benjamini-Yekutieli)
    # Correctly separated into independent testing families:
    # Family 1: Stream A Confirmatory Gap Tests (training-defined hypotheses)
    # Family 2: Stream B Exploratory Novelty Tests (synthetic-discovered hypotheses)
    # Family 3: TOST Equivalence Tests (practical similarity hypotheses)
    # -----------------------------------------------------------------------
    # Family 1: Stream A Confirmatory Gap Tests
    if gap_test_candidates_idx:
        raw_gap_p = [eval_records[i]["gap_p_raw"] for i in gap_test_candidates_idx]
        adj_gap_bh = adjust_p_values_bh(raw_gap_p)
        adj_gap_by = adjust_p_values_by(raw_gap_p)
        for i, idx in enumerate(gap_test_candidates_idx):
            eval_records[idx]["gap_p_adj_bh"] = adj_gap_bh[i]
            eval_records[idx]["gap_p_adj_by"] = adj_gap_by[i]

    # Family 2: Stream B Exploratory Novelty Tests
    if novelty_test_candidates_idx:
        raw_nov_p = [eval_records[i]["gap_p_raw"] for i in novelty_test_candidates_idx]
        adj_nov_bh = adjust_p_values_bh(raw_nov_p)
        adj_nov_by = adjust_p_values_by(raw_nov_p)
        for i, idx in enumerate(novelty_test_candidates_idx):
            eval_records[idx]["gap_p_adj_bh"] = adj_nov_bh[i]
            eval_records[idx]["gap_p_adj_by"] = adj_nov_by[i]

    # Family 3: TOST Equivalence Tests
    if tost_test_candidates_idx:
        raw_tost_p = [eval_records[i]["tost_p_raw"] for i in tost_test_candidates_idx]
        adj_tost_bh = adjust_p_values_bh(raw_tost_p)
        adj_tost_by = adjust_p_values_by(raw_tost_p)
        for i, idx in enumerate(tost_test_candidates_idx):
            eval_records[idx]["tost_p_adj_bh"] = adj_tost_bh[i]
            eval_records[idx]["tost_p_adj_by"] = adj_tost_by[i]

    # -----------------------------------------------------------------------
    # Final Classification Logic
    # -----------------------------------------------------------------------
    subgroup_results: List[SubgroupMetricResult] = []

    for rec in eval_records:
        candidate = rec["candidate"]
        stream = rec["stream"]
        tier = rec["support_tier"]
        diff = rec["diff"]
        abs_diff = abs(diff)
        n_ref = rec["n_ref"]
        n_synth = rec["n_synth"]
        raw_rr = rec["raw_rr"]

        gap_p_bh = rec.get("gap_p_adj_bh")
        tost_p_bh = rec.get("tost_p_adj_bh")

        gap_sig = (gap_p_bh is not None) and (gap_p_bh < fdr_q_level) and (abs_diff >= min_absolute_difference)
        tost_sig = (tost_p_bh is not None) and (tost_p_bh < fdr_q_level)

        flags: List[str] = []
        status = "indeterminate_evidence"
        interp = ""

        # Check for BY sensitivity divergence
        gap_p_by = rec.get("gap_p_adj_by")
        if gap_sig and gap_p_by is not None and gap_p_by >= fdr_q_level:
            flags.append("sensitive_to_correlation_structure_by_fdr_borderline")

        # STREAM A (Reference Count > 0)
        if stream == "stream_a_standard":
            if tier == "tier_a1_unsupported":
                status = "unsupported_sample_size"
                interp = f"Reference count ({n_ref}) below minimum descriptive threshold ({min_desc_support})."
            elif tier == "tier_a2_descriptive":
                if n_synth == 0:
                    status = "descriptively_missing_low_support"
                    interp = f"Observed 0 synthetic rows; reference support ({n_ref}) below inferential threshold ({min_infer_support})."
                else:
                    status = "descriptive_reporting_only"
                    interp = f"Reference support ({n_ref}) below inferential threshold ({min_infer_support}); formal inference withheld."
            else:  # tier_a3_inferential
                # Decision Tree for Joint Outcomes
                if gap_sig and not tost_sig:
                    if n_synth == 0:
                        status = "statistically_supported_missing"
                        interp = "Complete absence in synthetic data confirmed statistically under FDR control."
                    elif raw_rr is not None and raw_rr <= relative_ratio_lower:
                        status = "statistically_supported_underrepresented"
                        interp = f"Significant underrepresentation (RR = {raw_rr:.3f} <= {relative_ratio_lower})."
                    elif raw_rr is not None and raw_rr >= relative_ratio_upper:
                        status = "statistically_supported_overrepresented"
                        interp = f"Significant overrepresentation (RR = {raw_rr:.3f} >= {relative_ratio_upper})."
                    else:
                        status = "statistically_supported_divergence"
                        interp = f"Significant prevalence shift (|Δp| = {abs_diff:.3f}) outside equivalence bounds."
                elif tost_sig and not gap_sig:
                    status = "statistically_supported_equivalence"
                    interp = f"Equivalence statistically confirmed within ±{equivalence_margin_delta:.3f} under TOST FDR control."
                elif gap_sig and tost_sig:
                    # Conflict Resolution: Detectable but practically negligible difference
                    status = "statistically_supported_equivalence"
                    flags.append("statistically_detectable_negligible_difference")
                    interp = (
                        f"Statistically detectable difference (|Δp| = {abs_diff:.3f}), but practically negligible: "
                        f"90% CI lies entirely inside equivalence margin ±{equivalence_margin_delta:.3f}."
                    )
                else:  # neither gap nor TOST significant
                    if n_synth == 0:
                        status = "descriptively_missing_unconfirmed"
                        interp = "Observed 0 synthetic rows, but difference not statistically significant under FDR control."
                    elif abs_diff >= min_absolute_difference or (raw_rr is not None and (raw_rr < 0.70 or raw_rr > 1.40)):
                        status = "descriptive_gap_unconfirmed"
                        interp = "Large descriptive divergence, but confidence interval spans null or equivalence bounds."
                    else:
                        status = "indeterminate_evidence"
                        interp = "Evidence inconclusive; sample size insufficient to confirm difference or practical equivalence."

        # STREAM B (Zero-Reference in Holdout)
        else:
            if tier == "tier_b1_unsupported_novel":
                status = "unsupported_novel_sample_size"
                interp = f"Zero reference occurrences and synthetic count ({n_synth}) below novel descriptive threshold."
            elif tier == "tier_b2_descriptive_novel":
                status = "descriptively_novel_low_support"
                interp = f"Zero reference occurrences; synthetic count ({n_synth}) below novel inferential threshold ({min_novel_infer_support})."
            else:  # tier_b3_inferential_novel
                if gap_sig:
                    status = "statistically_supported_novel"
                    interp = "Subgroup absent in reference holdout, but synthetic prevalence statistically confirmed beyond sampling bounds."
                else:
                    status = "descriptively_novel_unconfirmed"
                    interp = "Subgroup absent in reference holdout, but synthetic count not statistically distinguishable from sampling variation."

        res_item = SubgroupMetricResult(
            subgroup=candidate,
            stream=stream,
            support_tier=tier,
            reference_count=n_ref,
            reference_prevalence=rec["p_ref"],
            synthetic_count=n_synth,
            synthetic_prevalence=rec["p_synth"],
            absolute_difference=diff,
            relative_representation_ratio=raw_rr,
            smoothed_representation_ratio=rec["smooth_rr"],
            ci_reference_prevalence=rec["ci_ref"],
            ci_synthetic_prevalence=rec["ci_synth"],
            ci_absolute_difference_90=rec["ci_diff_90"],
            ci_absolute_difference_95=rec["ci_diff_95"],
            ci_log_rr_wald_95=rec["ci_rr_wald"],
            gap_test_type=rec["gap_test_type"],
            gap_p_value_raw=rec["gap_p_raw"],
            gap_p_value_adjusted_bh=gap_p_bh,
            gap_p_value_adjusted_by=gap_p_by,
            gap_hypothesis_rejected=gap_sig,
            tost_p_value_raw=rec["tost_p_raw"],
            tost_p_value_adjusted_bh=tost_p_bh,
            tost_p_value_adjusted_by=rec.get("tost_p_adj_by"),
            tost_hypothesis_rejected=tost_sig,
            status=status,
            flags=flags,
            interpretation=interp,
        )
        subgroup_results.append(res_item)

    # Partition by status for structured report
    missing = [r for r in subgroup_results if r.status == "statistically_supported_missing"]
    under = [r for r in subgroup_results if r.status == "statistically_supported_underrepresented"]
    over = [r for r in subgroup_results if r.status == "statistically_supported_overrepresented"]
    div = [r for r in subgroup_results if r.status == "statistically_supported_divergence"]
    novel = [r for r in subgroup_results if r.status == "statistically_supported_novel"]
    equiv = [r for r in subgroup_results if r.status == "statistically_supported_equivalence"]

    summary_table = {
        "statistically_supported_missing": len(missing),
        "statistically_supported_underrepresented": len(under),
        "statistically_supported_overrepresented": len(over),
        "statistically_supported_divergence": len(div),
        "statistically_supported_novel": len(novel),
        "statistically_supported_equivalence": len(equiv),
        "descriptive_gap_unconfirmed": sum(1 for r in subgroup_results if r.status == "descriptive_gap_unconfirmed"),
        "descriptively_missing_unconfirmed": sum(1 for r in subgroup_results if r.status == "descriptively_missing_unconfirmed"),
        "descriptively_missing_low_support": sum(1 for r in subgroup_results if r.status == "descriptively_missing_low_support"),
        "descriptively_novel_low_support": sum(1 for r in subgroup_results if r.status == "descriptively_novel_low_support"),
        "descriptive_reporting_only": sum(1 for r in subgroup_results if r.status == "descriptive_reporting_only"),
        "indeterminate_evidence": sum(1 for r in subgroup_results if r.status == "indeterminate_evidence"),
        "unsupported_sample_size": sum(1 for r in subgroup_results if r.status == "unsupported_sample_size"),
    }

    warnings = []
    if N_synth < 1000 and N_ref > 5000:
        warnings.append(
            f"Severe sample size asymmetry (Reference: {N_ref}, Synthetic: {N_synth}). "
            "Uncertainty in proportion differences is dominated by the synthetic sample size."
        )

    return LocalGapReport(
        reference_row_count=N_ref,
        synthetic_row_count=N_synth,
        is_matched_sample_size=(N_ref == N_synth),
        total_candidates_mined=len(candidate_subgroups),
        evaluated_subgroups_count=len(subgroup_results),
        inferential_subgroups_count=len(gap_test_candidates_idx) + len(novelty_test_candidates_idx),
        descriptive_subgroups_count=sum(
            1 for r in subgroup_results if "descriptive" in r.support_tier
        ),
        unsupported_subgroups_count=sum(
            1 for r in subgroup_results if "unsupported" in r.support_tier
        ),
        subgroup_results=subgroup_results,
        missing_subgroups=missing,
        underrepresented_subgroups=under,
        overrepresented_subgroups=over,
        divergent_subgroups=div,
        novel_subgroups=novel,
        equivalent_subgroups=equiv,
        summary_table=summary_table,
        warnings=warnings,
    )


def run_calibration_resampling_diagnostic(
    holdout_df: pd.DataFrame,
    schema: DiscretizationSchema,
    candidate_subgroups: List[SubgroupDefinition],
    num_iterations: int = 50,
    matched_sample_size: Optional[int] = 500,
    fdr_q_level: float = 0.05,
    random_state: int = 42,
) -> CalibrationDiagnosticResult:
    """
    Run repeated real-versus-real resampling diagnostic on holdout data.
    Characterizes empirical resampling variability under the true null (real vs real).
    """
    rng = np.random.default_rng(random_state)
    N_total = len(holdout_df)

    discoveries_per_iter = []
    max_abs_diffs = []
    p95_abs_diffs = []

    # Use matched sample size if provided (e.g. 500 vs 500 to match synthetic size)
    sample_n = matched_sample_size or (N_total // 2)

    for i in range(num_iterations):
        perm_indices = rng.permutation(N_total)
        idx_a = perm_indices[:sample_n]
        idx_b = perm_indices[sample_n : 2 * sample_n]

        df_a = holdout_df.iloc[idx_a].copy()
        df_b = holdout_df.iloc[idx_b].copy()

        t_a = schema.transform(df_a)
        t_b = schema.transform(df_b)

        raw_p_vals = []
        iter_diffs = []

        for cand in candidate_subgroups:
            m_a = cand.matches(t_a)
            m_b = cand.matches(t_b)
            n_a = int(m_a.sum())
            n_b = int(m_b.sum())

            diff = abs(n_a / sample_n - n_b / sample_n)
            iter_diffs.append(diff)

            # Only test candidates meeting inferential support in sample A
            if n_a >= 15:  # Scaled support for 500-sample size
                table = [[n_a, sample_n - n_a], [n_b, sample_n - n_b]]
                _, p = stats.fisher_exact(table, alternative="two-sided")
                raw_p_vals.append(float(p))

        if raw_p_vals:
            adj_p = adjust_p_values_bh(raw_p_vals)
            disc_count = sum(1 for p in adj_p if p < fdr_q_level)
            discoveries_per_iter.append(disc_count)
        else:
            discoveries_per_iter.append(0)

        if iter_diffs:
            max_abs_diffs.append(max(iter_diffs))
            p95_abs_diffs.append(float(np.percentile(iter_diffs, 95)))

    return CalibrationDiagnosticResult(
        num_resample_iterations=num_iterations,
        num_hypotheses_per_iteration=len(candidate_subgroups),
        fdr_q_threshold=fdr_q_level,
        mean_discoveries=float(np.mean(discoveries_per_iter)) if discoveries_per_iter else 0.0,
        median_discoveries=float(np.median(discoveries_per_iter)) if discoveries_per_iter else 0.0,
        p95_discoveries=float(np.percentile(discoveries_per_iter, 95)) if discoveries_per_iter else 0.0,
        max_discoveries=int(max(discoveries_per_iter)) if discoveries_per_iter else 0,
        empirical_max_abs_diff=float(np.max(max_abs_diffs)) if max_abs_diffs else 0.0,
        empirical_p95_abs_diff=float(np.mean(p95_abs_diffs)) if p95_abs_diffs else 0.0,
        notes=(
            f"Diagnostic across {num_iterations} null resampling iterations (N={sample_n} vs N={sample_n}). "
            "Characterizes ordinary sampling variability. Does not constitute independent external validation."
        ),
    )

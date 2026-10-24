"""
Controlled Diagnostic Experiment: Sentinel pdays Representation in Tabular Synthesis.

Compares:
- Approach A (Current Baseline): Treating pdays as a standard continuous numerical feature.
- Approach B (Controlled Two-Part Representation): Explicitly separating the qualitative
  sentinel state ('no previous contact', pdays == -1) from the continuous duration
  of positive contact days (pdays >= 1), followed by schema-compliant reconstruction.

Uses ONLY real_train.csv to fit synthesizers.
Uses real_holdout.csv strictly as an independent evaluation reference.
Saves all experimental artifacts under data/controlled/pdays_experiment/.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd
from sdv.metadata import Metadata
from sdv.single_table import GaussianCopulaSynthesizer

from authenticity_gap.data_preparation import (
    check_dataset_compatibility,
    load_dataset,
)
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.synthetic_generation import (
    fit_synthesizer,
    generate_synthetic_data,
)


class PdaysExperimentError(Exception):
    """Exception raised for errors during pdays experiment execution."""


def encode_pdays_two_part(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Decompose a dataset with semi-continuous pdays into a base table with an explicit
    binary indicator and a separate subset of positive contact days.

    Parameters
    ----------
    df : pd.DataFrame
        Dataset containing the 'pdays' column.

    Returns
    -------
    Tuple[pd.DataFrame, pd.DataFrame]
        base_df: Copy of df with 'has_previous_contact' ('yes'/'no') and 'pdays' dropped.
        contacted_df: Subset of df where pdays > 0 containing only the positive 'pdays' column.

    Raises
    ------
    PdaysExperimentError
        If df is empty or does not contain 'pdays'.
    """
    if df is None or len(df) == 0:
        raise PdaysExperimentError("Cannot encode empty or None DataFrame.")
    if "pdays" not in df.columns:
        raise PdaysExperimentError("DataFrame does not contain required column 'pdays'.")

    base_df = df.copy()
    has_contact = np.where(base_df["pdays"] != -1, "yes", "no")
    base_df["has_previous_contact"] = has_contact
    base_df = base_df.drop(columns=["pdays"])

    contacted_subset = df[df["pdays"] > 0][["pdays"]].copy()

    return base_df, contacted_subset


def reconstruct_pdays_two_part(
    base_synthetic_df: pd.DataFrame,
    positive_pdays_series: pd.Series,
    original_columns: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """
    Reconstruct the unified 'pdays' column from the generated binary indicator
    and positive contact days, restoring the exact -1 sentinel for non-contacted rows.

    Guarantees:
    - If has_previous_contact == 'no', pdays is restored to -1.
    - If has_previous_contact == 'yes', pdays is assigned positive integer values >= 1.
    - Drops 'has_previous_contact' and re-orders columns to match original schema.

    Parameters
    ----------
    base_synthetic_df : pd.DataFrame
        Synthetic data generated with the 'has_previous_contact' indicator.
    positive_pdays_series : pd.Series
        Synthetic positive contact days to assign to contacted rows.
    original_columns : Optional[Sequence[str]], default None
        Expected final column ordering.

    Returns
    -------
    pd.DataFrame
        Reconstructed synthetic dataset matching the original tabular schema.
    """
    if base_synthetic_df is None or len(base_synthetic_df) == 0:
        raise PdaysExperimentError("Cannot reconstruct from empty synthetic DataFrame.")
    if "has_previous_contact" not in base_synthetic_df.columns:
        raise PdaysExperimentError("Synthetic DataFrame lacks 'has_previous_contact' column.")

    reconstructed = base_synthetic_df.copy()
    n_total = len(reconstructed)
    contacted_mask = (reconstructed["has_previous_contact"] == "yes").to_numpy()
    n_contacted = int(contacted_mask.sum())

    # Pre-allocate reconstructed pdays array initialized to sentinel -1
    reconstructed_pdays = np.full(n_total, fill_value=-1, dtype=np.int64)

    if n_contacted > 0:
        if positive_pdays_series is None or len(positive_pdays_series) == 0:
            raise PdaysExperimentError(
                f"Generated {n_contacted} contacted rows but no positive pdays values were supplied."
            )
        pos_vals = positive_pdays_series.dropna().to_numpy()
        if len(pos_vals) < n_contacted:
            # If fewer values than needed, repeat cyclically
            repeats = int(np.ceil(n_contacted / len(pos_vals)))
            pos_vals = np.tile(pos_vals, repeats)

        # Enforce domain validity: integer values >= 1
        pos_assigned = np.maximum(1, np.round(pos_vals[:n_contacted])).astype(np.int64)
        reconstructed_pdays[contacted_mask] = pos_assigned

    reconstructed["pdays"] = reconstructed_pdays
    reconstructed = reconstructed.drop(columns=["has_previous_contact"])

    if original_columns is not None:
        reconstructed = reconstructed[list(original_columns)]

    return reconstructed


@dataclass
class ApproachMetrics:
    """Summary metrics measured for a single experimental synthesis run."""

    approach: str
    seed: int
    num_rows: int
    pdays_sentinel_count: int
    pdays_sentinel_proportion: float
    pdays_zero_count: int
    pdays_zero_proportion: float
    pdays_positive_count: int
    pdays_positive_proportion: float
    pdays_positive_mean: Optional[float]
    pdays_positive_median: Optional[float]
    pdays_positive_std: Optional[float]
    pdays_positive_min: Optional[int]
    pdays_positive_max: Optional[int]
    pdays_wasserstein_distance: float
    mean_numerical_wasserstein: Optional[float]
    mean_categorical_tvd: Optional[float]
    mean_association_diff: Optional[float]
    is_schema_compatible: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def run_experiment_for_seed(
    train_df: pd.DataFrame,
    holdout_df: pd.DataFrame,
    seed: int,
    num_rows: int = 500,
    output_dir: Optional[Path] = None,
) -> Tuple[ApproachMetrics, ApproachMetrics]:
    """
    Run one seed comparison between Approach A (Baseline) and Approach B (Two-Part).

    Parameters
    ----------
    train_df : pd.DataFrame
        Training data partition only.
    holdout_df : pd.DataFrame
        Holdout evaluation partition (unseen).
    seed : int
        Random seed for fitting and sampling.
    num_rows : int, default 500
        Number of synthetic rows to generate.
    output_dir : Optional[Path], default None
        Directory to save generated CSVs.

    Returns
    -------
    Tuple[ApproachMetrics, ApproachMetrics]
        Metrics for Approach A and Approach B.
    """
    original_cols = list(train_df.columns)

    # =========================================================================
    # Approach A: Standard Gaussian Copula (pdays as continuous numerical)
    # =========================================================================
    synth_a = fit_synthesizer(train_df, synthesizer_type="gaussian_copula", random_state=seed)
    synthetic_a = generate_synthetic_data(
        synth_a,
        num_rows=num_rows,
        expected_columns=original_cols,
        random_state=seed,
    )

    if output_dir:
        a_path = output_dir / f"synthetic_approach_a_seed_{seed}.csv"
        synthetic_a.to_csv(a_path, sep=";", index=False)

    report_a = evaluate_global_fidelity(
        real_df=holdout_df,
        synthetic_df=synthetic_a,
        equalize_sample_size=True,
        sample_size=num_rows,
        random_state=seed,
    )

    p_a = synthetic_a["pdays"]
    p_a_pos = p_a[p_a > 0]
    metrics_a = ApproachMetrics(
        approach="Approach A (Continuous Numerical)",
        seed=seed,
        num_rows=num_rows,
        pdays_sentinel_count=int((p_a == -1).sum()),
        pdays_sentinel_proportion=float((p_a == -1).sum() / num_rows),
        pdays_zero_count=int((p_a == 0).sum()),
        pdays_zero_proportion=float((p_a == 0).sum() / num_rows),
        pdays_positive_count=int(len(p_a_pos)),
        pdays_positive_proportion=float(len(p_a_pos) / num_rows),
        pdays_positive_mean=float(p_a_pos.mean()) if len(p_a_pos) > 0 else None,
        pdays_positive_median=float(p_a_pos.median()) if len(p_a_pos) > 0 else None,
        pdays_positive_std=float(p_a_pos.std(ddof=1)) if len(p_a_pos) > 1 else None,
        pdays_positive_min=int(p_a_pos.min()) if len(p_a_pos) > 0 else None,
        pdays_positive_max=int(p_a_pos.max()) if len(p_a_pos) > 0 else None,
        pdays_wasserstein_distance=report_a.numerical_metrics["pdays"].wasserstein_distance,
        mean_numerical_wasserstein=report_a.summary_statistics.get("mean_numerical_wasserstein_distance"),
        mean_categorical_tvd=report_a.summary_statistics.get("mean_categorical_tvd"),
        mean_association_diff=report_a.summary_statistics.get("mean_association_difference"),
        is_schema_compatible=check_dataset_compatibility(train_df, synthetic_a).is_compatible,
    )

    # =========================================================================
    # Approach B: Two-Part Semi-Continuous Representation
    # =========================================================================
    base_train, pos_train = encode_pdays_two_part(train_df)

    # Fit base synthesizer with has_previous_contact indicator
    synth_b_base = fit_synthesizer(base_train, synthesizer_type="gaussian_copula", random_state=seed)
    sampled_b_base = generate_synthetic_data(
        synth_b_base,
        num_rows=num_rows,
        expected_columns=list(base_train.columns),
        random_state=seed,
    )

    # Fit positive duration model strictly on contacted training instances
    synth_b_pos = fit_synthesizer(pos_train, synthesizer_type="gaussian_copula", random_state=seed)
    n_contacted = int((sampled_b_base["has_previous_contact"] == "yes").sum())

    if n_contacted > 0:
        sampled_pos = generate_synthetic_data(
            synth_b_pos,
            num_rows=n_contacted,
            expected_columns=["pdays"],
            random_state=seed,
        )["pdays"]
    else:
        sampled_pos = pd.Series(dtype=np.int64)

    # Reconstruct schema-compliant synthetic DataFrame
    synthetic_b = reconstruct_pdays_two_part(
        base_synthetic_df=sampled_b_base,
        positive_pdays_series=sampled_pos,
        original_columns=original_cols,
    )

    if output_dir:
        b_path = output_dir / f"synthetic_approach_b_seed_{seed}.csv"
        synthetic_b.to_csv(b_path, sep=";", index=False)

    report_b = evaluate_global_fidelity(
        real_df=holdout_df,
        synthetic_df=synthetic_b,
        equalize_sample_size=True,
        sample_size=num_rows,
        random_state=seed,
    )

    p_b = synthetic_b["pdays"]
    p_b_pos = p_b[p_b > 0]
    metrics_b = ApproachMetrics(
        approach="Approach B (Controlled Two-Part)",
        seed=seed,
        num_rows=num_rows,
        pdays_sentinel_count=int((p_b == -1).sum()),
        pdays_sentinel_proportion=float((p_b == -1).sum() / num_rows),
        pdays_zero_count=int((p_b == 0).sum()),
        pdays_zero_proportion=float((p_b == 0).sum() / num_rows),
        pdays_positive_count=int(len(p_b_pos)),
        pdays_positive_proportion=float(len(p_b_pos) / num_rows),
        pdays_positive_mean=float(p_b_pos.mean()) if len(p_b_pos) > 0 else None,
        pdays_positive_median=float(p_b_pos.median()) if len(p_b_pos) > 0 else None,
        pdays_positive_std=float(p_b_pos.std(ddof=1)) if len(p_b_pos) > 1 else None,
        pdays_positive_min=int(p_b_pos.min()) if len(p_b_pos) > 0 else None,
        pdays_positive_max=int(p_b_pos.max()) if len(p_b_pos) > 0 else None,
        pdays_wasserstein_distance=report_b.numerical_metrics["pdays"].wasserstein_distance,
        mean_numerical_wasserstein=report_b.summary_statistics.get("mean_numerical_wasserstein_distance"),
        mean_categorical_tvd=report_b.summary_statistics.get("mean_categorical_tvd"),
        mean_association_diff=report_b.summary_statistics.get("mean_association_difference"),
        is_schema_compatible=check_dataset_compatibility(train_df, synthetic_b).is_compatible,
    )

    return metrics_a, metrics_b


def run_full_pdays_experiment(
    train_path: Union[str, Path] = "data/processed/real_train.csv",
    holdout_path: Union[str, Path] = "data/processed/real_holdout.csv",
    output_dir: Union[str, Path] = "data/controlled/pdays_experiment",
    seeds: Sequence[int] = (42, 123, 999),
    num_rows: int = 500,
) -> Dict[str, Any]:
    """
    Execute the multi-seed controlled pdays experiment and record results.
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    train_df = load_dataset(train_path, delimiter=";")
    holdout_df = load_dataset(holdout_path, delimiter=";")

    results: List[Dict[str, Any]] = []

    for seed in seeds:
        print(f"[Experiment] Running seed {seed} (n={num_rows})...")
        m_a, m_b = run_experiment_for_seed(
            train_df=train_df,
            holdout_df=holdout_df,
            seed=seed,
            num_rows=num_rows,
            output_dir=out_dir,
        )
        results.append(m_a.to_dict())
        results.append(m_b.to_dict())

    summary_file = out_dir / "experiment_results.json"
    experiment_payload = {
        "seeds": list(seeds),
        "num_rows": num_rows,
        "train_rows": len(train_df),
        "holdout_rows": len(holdout_df),
        "results": results,
    }
    summary_file.write_text(json.dumps(experiment_payload, indent=2))
    print(f"[Experiment] Completed. Results saved to {summary_file}")
    return experiment_payload


if __name__ == "__main__":
    run_full_pdays_experiment()

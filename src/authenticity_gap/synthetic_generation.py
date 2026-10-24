"""
Synthetic-Data Generation Component for the Synthetic-Data Authenticity Gap Measurer.

Provides modular functions for:
- Reproducibly partitioning real data into real-training and real-holdout sets.
- Fitting tabular synthesizers (e.g. GaussianCopulaSynthesizer from SDV) strictly
  on real training data without holdout leakage.
- Generating configurable numbers of synthetic rows with reproducible random seeds.
- Validating generated schema against Module A's compatibility checker.
- Storing generated and partitioned datasets under `data/processed/` while preserving
  raw data immutability.
"""

from __future__ import annotations

import argparse
import os
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

# SDV tabular synthesis
from sdv.metadata import Metadata
from sdv.single_table import CTGANSynthesizer, GaussianCopulaSynthesizer

from authenticity_gap.data_preparation import (
    CompatibilityReport,
    check_dataset_compatibility,
    load_dataset,
)


class SyntheticGenerationError(Exception):
    """Base exception for synthetic data generation errors."""


class DataSplitError(SyntheticGenerationError):
    """Raised when dataset partitioning fails or arguments are invalid."""


class ModelFitError(SyntheticGenerationError):
    """Raised when synthesizer fitting fails."""


class SamplingError(SyntheticGenerationError):
    """Raised when synthetic sample generation fails."""


@dataclass
class EvaluationSplit:
    """
    Container for partitioned real training and real holdout datasets.

    Attributes
    ----------
    train_df : pd.DataFrame
        Dataset partition used exclusively to fit generative models.
    holdout_df : pd.DataFrame
        Dataset partition held out entirely from fitting, reserved for
        subsequent independent authenticity evaluation.
    train_ratio : float
        Fraction of data assigned to training (e.g. 0.8).
    holdout_ratio : float
        Fraction of data assigned to holdout (e.g. 0.2).
    random_state : int
        Seed used to ensure reproducible partitioning.
    stratify_column : Optional[str]
        Target column used for stratified sampling, or None for random split.
    """

    train_df: pd.DataFrame
    holdout_df: pd.DataFrame
    train_ratio: float
    holdout_ratio: float
    random_state: int
    stratify_column: Optional[str] = None

    @property
    def train_indices(self) -> List[Any]:
        """Return the index labels belonging to the training partition."""
        return list(self.train_df.index)

    @property
    def holdout_indices(self) -> List[Any]:
        """Return the index labels belonging to the holdout partition."""
        return list(self.holdout_df.index)

    def to_dict(self) -> Dict[str, Any]:
        """Return summary statistics of the evaluation split."""
        return {
            "train_row_count": len(self.train_df),
            "holdout_row_count": len(self.holdout_df),
            "total_row_count": len(self.train_df) + len(self.holdout_df),
            "train_ratio": self.train_ratio,
            "holdout_ratio": self.holdout_ratio,
            "random_state": self.random_state,
            "stratify_column": self.stratify_column,
            "has_index_overlap": not set(self.train_indices).isdisjoint(set(self.holdout_indices)),
        }


def set_reproducible_seed(seed: int) -> None:
    """Set global random seeds across Python standard library, NumPy, and PyTorch (if present)."""
    random.seed(seed)
    np.random.seed(seed)
    try:
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except ImportError:
        pass


def split_dataset(
    df: pd.DataFrame,
    train_ratio: float = 0.8,
    random_state: int = 42,
    stratify_column: Optional[str] = None,
) -> EvaluationSplit:
    """
    Split a real dataset into training and holdout partitions.

    Guarantees:
    - Zero index overlap between training and holdout subsets.
    - Preserves input data immutability (returns defensive copies).
    - Preserves class distribution when `stratify_column` is provided.
    - Avoids holdout data leakage into any model fitting or preprocessing.

    Parameters
    ----------
    df : pd.DataFrame
        The full real dataset.
    train_ratio : float, default 0.8
        Proportion of dataset to reserve for training (0.0 < train_ratio < 1.0).
    random_state : int, default 42
        Random seed for deterministic splitting.
    stratify_column : Optional[str], default None
        Name of the column on which to perform stratified sampling.
        If specified and present, class balance is preserved across partitions.

    Returns
    -------
    EvaluationSplit
        Structured container holding train_df and holdout_df with metadata.

    Raises
    ------
    DataSplitError
        If df is empty or train_ratio is outside the valid range (0, 1).
    """
    if df is None or len(df) == 0:
        raise DataSplitError("Cannot split an empty or None DataFrame.")

    if not (0.0 < train_ratio < 1.0):
        raise DataSplitError(
            f"train_ratio must be strictly between 0.0 and 1.0, got {train_ratio}"
        )

    stratify_series = None
    if stratify_column is not None:
        if stratify_column not in df.columns:
            raise DataSplitError(
                f"Stratification column '{stratify_column}' is not present in DataFrame columns: {list(df.columns)}"
            )
        stratify_series = df[stratify_column]

    try:
        train_df, holdout_df = train_test_split(
            df,
            train_size=train_ratio,
            random_state=random_state,
            stratify=stratify_series,
            shuffle=True,
        )
    except Exception as exc:
        raise DataSplitError(f"Failed to split dataset: {exc}") from exc

    return EvaluationSplit(
        train_df=train_df.copy(),
        holdout_df=holdout_df.copy(),
        train_ratio=train_ratio,
        holdout_ratio=round(1.0 - train_ratio, 4),
        random_state=random_state,
        stratify_column=stratify_column,
    )


def fit_synthesizer(
    train_df: pd.DataFrame,
    synthesizer_type: str = "gaussian_copula",
    random_state: int = 42,
    table_name: str = "data",
    **kwargs: Any,
) -> Any:
    """
    Fit a tabular synthesizer strictly on the training partition.

    Uses established algorithms from the Synthetic Data Vault (SDV):
    - 'gaussian_copula': Parametric multivariate copula model. Fast, deterministic,
      stable, and models joint dependencies without neural network training risks.
    - 'ctgan': Conditional Generative Adversarial Network for tabular data.

    Parameters
    ----------
    train_df : pd.DataFrame
        Training dataset partition only. Holdout data MUST NOT be passed here.
    synthesizer_type : str, default 'gaussian_copula'
        The synthesizer class to instantiate ('gaussian_copula' or 'ctgan').
    random_state : int, default 42
        Seed for reproducible fitting.
    table_name : str, default 'data'
        Internal table name required by SDV 2.0 multi-table/single-table API.
    **kwargs : Any
        Additional keyword arguments forwarded to the synthesizer constructor.

    Returns
    -------
    Synthesizer
        Fitted SDV synthesizer instance.

    Raises
    ------
    ModelFitError
        If training data is invalid or synthesizer fitting encounters an error.
    """
    if train_df is None or len(train_df) == 0:
        raise ModelFitError("Cannot fit synthesizer on empty training data.")

    set_reproducible_seed(random_state)

    try:
        # Build SDV metadata detecting types from train_df only
        metadata = Metadata.detect_from_dataframes(data={table_name: train_df})

        synth_type_lower = synthesizer_type.strip().lower()
        if synth_type_lower in ("gaussian_copula", "copula"):
            synthesizer = GaussianCopulaSynthesizer(metadata=metadata, **kwargs)
        elif synth_type_lower == "ctgan":
            synthesizer = CTGANSynthesizer(metadata=metadata, **kwargs)
        else:
            raise ModelFitError(
                f"Unsupported synthesizer_type '{synthesizer_type}'. "
                f"Supported types: 'gaussian_copula', 'ctgan'."
            )

        # Fit model strictly on train_df
        synthesizer.fit({table_name: train_df})
        if hasattr(synthesizer, "_set_random_state") and random_state is not None:
            synthesizer._set_random_state(random_state)
        return synthesizer

    except ModelFitError:
        raise
    except Exception as exc:
        raise ModelFitError(f"Failed to fit synthesizer: {exc}") from exc


def generate_synthetic_data(
    synthesizer: Any,
    num_rows: int,
    expected_columns: Optional[List[str]] = None,
    random_state: Optional[int] = None,
    table_name: str = "data",
) -> pd.DataFrame:
    """
    Sample a configurable number of synthetic rows from a fitted synthesizer.

    Parameters
    ----------
    synthesizer : Any
        A fitted SDV synthesizer instance.
    num_rows : int
        Number of synthetic rows to generate (must be > 0).
    expected_columns : Optional[List[str]], default None
        List of column names expected in the generated dataset.
    random_state : Optional[int], default None
        Seed to set prior to sampling to ensure reproducible generation.
    table_name : str, default 'data'
        Table key for retrieving DataFrame from SDV 2.0 sample output.

    Returns
    -------
    pd.DataFrame
        Generated synthetic dataset.

    Raises
    ------
    SamplingError
        If num_rows is non-positive or sampling fails.
    """
    if num_rows <= 0:
        raise SamplingError(f"num_rows must be a positive integer, got {num_rows}")

    if synthesizer is None:
        raise SamplingError("Synthesizer cannot be None.")

    if random_state is not None:
        set_reproducible_seed(random_state)
        if hasattr(synthesizer, "_set_random_state"):
            synthesizer._set_random_state(random_state)

    try:
        sampled_output = synthesizer.sample(num_rows=num_rows)
        if isinstance(sampled_output, dict):
            if table_name in sampled_output:
                synthetic_df = sampled_output[table_name]
            else:
                # Fall back to first available table in dict
                synthetic_df = next(iter(sampled_output.values()))
        elif isinstance(sampled_output, pd.DataFrame):
            synthetic_df = sampled_output
        else:
            raise SamplingError(
                f"Unexpected output type from synthesizer.sample: {type(sampled_output)}"
            )

        # Defensive copy with continuous 0-indexed range
        synthetic_df = synthetic_df.reset_index(drop=True)

        if expected_columns is not None:
            # Reorder or verify columns
            missing = [c for c in expected_columns if c not in synthetic_df.columns]
            if missing:
                raise SamplingError(
                    f"Generated synthetic data is missing expected columns: {missing}"
                )
            synthetic_df = synthetic_df[expected_columns]

        return synthetic_df

    except SamplingError:
        raise
    except Exception as exc:
        raise SamplingError(f"Failed to sample synthetic data: {exc}") from exc


def generate_and_validate(
    train_df: pd.DataFrame,
    num_rows: int,
    random_state: int = 42,
    synthesizer_type: str = "gaussian_copula",
    strict_numeric_types: bool = False,
    **kwargs: Any,
) -> Tuple[pd.DataFrame, CompatibilityReport]:
    """
    Convenience pipeline to fit a synthesizer on train_df, generate num_rows,
    and validate compatibility against train_df using Module A.

    Parameters
    ----------
    train_df : pd.DataFrame
        The real training partition.
    num_rows : int
        Number of synthetic rows to generate.
    random_state : int, default 42
        Reproducible random seed.
    synthesizer_type : str, default 'gaussian_copula'
        Synthesizer architecture.
    strict_numeric_types : bool, default False
        Strictness flag passed to Module A compatibility checker.
    **kwargs : Any
        Additional keyword arguments for synthesizer initialization.

    Returns
    -------
    Tuple[pd.DataFrame, CompatibilityReport]
        The generated synthetic DataFrame and the Module A schema compatibility report.
    """
    synthesizer = fit_synthesizer(
        train_df=train_df,
        synthesizer_type=synthesizer_type,
        random_state=random_state,
        **kwargs,
    )

    synthetic_df = generate_synthetic_data(
        synthesizer=synthesizer,
        num_rows=num_rows,
        expected_columns=list(train_df.columns),
        random_state=random_state,
    )

    compatibility_report = check_dataset_compatibility(
        real_df=train_df,
        synthetic_df=synthetic_df,
        strict_numeric_types=strict_numeric_types,
    )

    return synthetic_df, compatibility_report


def save_processed_datasets(
    train_df: pd.DataFrame,
    holdout_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    output_dir: Union[str, Path] = "data/processed",
    delimiter: str = ";",
    prefix: str = "",
) -> Dict[str, Path]:
    """
    Save real-train, real-holdout, and synthetic datasets to the processed directory.

    Guarantees:
    - Never overwrites the raw dataset at `data/raw/`.
    - Automatically creates `output_dir` if it does not exist.
    - Saves tabular files with explicit delimiter and index=False.

    Parameters
    ----------
    train_df : pd.DataFrame
        Real training partition.
    holdout_df : pd.DataFrame
        Real holdout partition.
    synthetic_df : pd.DataFrame
        Generated synthetic dataset.
    output_dir : Union[str, Path], default "data/processed"
        Directory where processed CSV files are written.
    delimiter : str, default ";"
        Field delimiter for the saved CSV files.
    prefix : str, default ""
        Optional filename prefix (e.g. "bank_").

    Returns
    -------
    Dict[str, Path]
        Dictionary mapping keys ('train_real', 'holdout_real', 'synthetic')
        to their saved file paths.
    """
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    prefix_str = f"{prefix}_" if prefix and not prefix.endswith("_") else prefix

    train_file = out_path / f"{prefix_str}real_train.csv"
    holdout_file = out_path / f"{prefix_str}real_holdout.csv"
    synthetic_file = out_path / f"{prefix_str}synthetic.csv"

    # Save CSVs without mutating inputs
    train_df.to_csv(train_file, sep=delimiter, index=False)
    holdout_df.to_csv(holdout_file, sep=delimiter, index=False)
    synthetic_df.to_csv(synthetic_file, sep=delimiter, index=False)

    return {
        "train_real": train_file,
        "holdout_real": holdout_file,
        "synthetic": synthetic_file,
    }


def run_pipeline(
    raw_path: Union[str, Path] = "data/raw/bank-full.csv",
    output_dir: Union[str, Path] = "data/processed",
    delimiter: str = ";",
    train_ratio: float = 0.8,
    num_synthetic_rows: Optional[int] = None,
    random_state: int = 42,
    stratify_column: Optional[str] = "y",
    synthesizer_type: str = "gaussian_copula",
) -> Dict[str, Any]:
    """
    End-to-end execution of the data split, synthetic generation, and export pipeline.

    1. Loads raw real dataset via Module A's `load_dataset`.
    2. Partitions into real training (80%) and holdout (20%) sets.
    3. Fits synthesizer strictly on real training data.
    4. Generates synthetic rows matching training count (or custom num_synthetic_rows).
    5. Validates schema compatibility with Module A.
    6. Saves partitioned real and synthetic datasets to `output_dir`.

    Returns
    -------
    Dict[str, Any]
        Summary containing file paths, split metrics, and compatibility status.
    """
    raw_file = Path(raw_path)
    if not raw_file.exists():
        raise FileNotFoundError(f"Raw dataset file not found: {raw_file}")

    print(f"[Pipeline] Loading raw dataset from '{raw_file}' (delimiter='{delimiter}')...")
    raw_df = load_dataset(raw_file, delimiter=delimiter)
    print(f"[Pipeline] Loaded {len(raw_df):,} rows and {len(raw_df.columns)} columns.")

    print(f"[Pipeline] Splitting data (train_ratio={train_ratio}, stratify='{stratify_column}')...")
    split = split_dataset(
        raw_df,
        train_ratio=train_ratio,
        random_state=random_state,
        stratify_column=stratify_column if stratify_column in raw_df.columns else None,
    )
    print(
        f"[Pipeline] Split complete: Train={len(split.train_df):,} rows, "
        f"Holdout={len(split.holdout_df):,} rows."
    )

    n_sample = num_synthetic_rows if num_synthetic_rows is not None else len(split.train_df)
    print(f"[Pipeline] Fitting {synthesizer_type} on train partition ({len(split.train_df):,} rows)...")
    synthetic_df, comp_report = generate_and_validate(
        train_df=split.train_df,
        num_rows=n_sample,
        random_state=random_state,
        synthesizer_type=synthesizer_type,
    )
    print(
        f"[Pipeline] Generated {len(synthetic_df):,} synthetic rows. "
        f"Compatible={comp_report.is_compatible} (Errors: {len(comp_report.errors)})"
    )

    saved_paths = save_processed_datasets(
        train_df=split.train_df,
        holdout_df=split.holdout_df,
        synthetic_df=synthetic_df,
        output_dir=output_dir,
        delimiter=delimiter,
    )
    print(f"[Pipeline] Saved processed datasets under '{output_dir}':")
    for key, p in saved_paths.items():
        print(f"  - {key}: {p}")

    return {
        "split_summary": split.to_dict(),
        "saved_paths": {k: str(v) for k, v in saved_paths.items()},
        "compatibility": comp_report.to_dict(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Partition real data and generate initial synthetic dataset."
    )
    parser.add_argument(
        "--raw-path",
        default="data/raw/bank-full.csv",
        help="Path to raw dataset file (default: data/raw/bank-full.csv)",
    )
    parser.add_argument(
        "--output-dir",
        default="data/processed",
        help="Directory to save processed datasets (default: data/processed)",
    )
    parser.add_argument(
        "--delimiter",
        default=";",
        help="CSV delimiter (default: ';')",
    )
    parser.add_argument(
        "--train-ratio",
        type=float,
        default=0.8,
        help="Training partition fraction (default: 0.8)",
    )
    parser.add_argument(
        "--num-rows",
        type=int,
        default=None,
        help="Number of synthetic rows to generate (default: matches train partition count)",
    )
    parser.add_argument(
        "--random-state",
        type=int,
        default=42,
        help="Random seed for reproducibility (default: 42)",
    )
    parser.add_argument(
        "--synthesizer",
        default="gaussian_copula",
        choices=["gaussian_copula", "ctgan"],
        help="Synthesizer algorithm to fit (default: gaussian_copula)",
    )

    args = parser.parse_args()
    run_pipeline(
        raw_path=args.raw_path,
        output_dir=args.output_dir,
        delimiter=args.delimiter,
        train_ratio=args.train_ratio,
        num_synthetic_rows=args.num_rows,
        random_state=args.random_state,
        synthesizer_type=args.synthesizer,
    )

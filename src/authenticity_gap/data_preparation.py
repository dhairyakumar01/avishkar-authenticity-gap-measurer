"""
Data preparation component for the Synthetic-Data Authenticity Gap Measurer.

Provides modular functions for:
- Loading datasets from CSV and Excel formats with explicit delimiter support.
- Profiling datasets (row/col counts, data types, missing values, duplicates,
  cardinality, and literal 'unknown' values).
- Schema compatibility verification between real and synthetic datasets.
"""

from __future__ import annotations

import io
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import numpy as np
import pandas as pd


class DataPreparationError(Exception):
    """Base exception for data preparation errors."""


class DataLoadingError(DataPreparationError):
    """Raised when a dataset cannot be loaded."""


class UnsupportedFileFormatError(DataPreparationError):
    """Raised when an unsupported file format is encountered."""


class SchemaCompatibilityError(DataPreparationError):
    """Raised when schema compatibility checks between real and synthetic datasets fail."""


@dataclass
class DatasetProfile:
    """Structured profiling results for a single dataset."""

    row_count: int
    column_count: int
    column_names: List[str]
    inferred_data_types: Dict[str, str]
    explicit_missing_value_counts: Dict[str, int]
    duplicate_row_count: int
    numeric_columns: List[str]
    categorical_columns: List[str]
    categorical_cardinality: Dict[str, int]
    literal_unknown_counts: Dict[str, int]
    suspected_sentinel_missing_counts: Dict[str, Dict[str, int]] = field(default_factory=dict)
    total_suspected_sentinel_cells: int = 0
    ambiguous_sentinel_counts: Dict[str, Dict[str, int]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert the profile report to a standard Python dictionary."""
        return asdict(self)


# High-confidence textual missing-value sentinels (never includes valid words like "No", "F", "M", or numeric -1)
HIGH_CONFIDENCE_SENTINELS = ("?", "??", "n/a", "na", "null", "none", "#n/a", "nan", ".")
AMBIGUOUS_SENTINELS = ("-", "--", "unknown", "missing", "")


def detect_sentinel_missing_values(
    df: pd.DataFrame,
    high_conf_tokens: tuple = HIGH_CONFIDENCE_SENTINELS,
    ambiguous_tokens: tuple = AMBIGUOUS_SENTINELS,
    _precomputed_vcs: Optional[Dict[str, pd.Series]] = None,
) -> tuple[Dict[str, Dict[str, int]], Dict[str, Dict[str, int]]]:
    """Non-destructively detect textual missing-value sentinel markers in string/categorical columns.

    Skips numeric and boolean dtypes so valid numbers (e.g., -1, 0) are never flagged.
    Returns (high_confidence_counts, ambiguous_counts), each mapping column -> {token: count}.
    """
    high_conf_set = {t.lower() for t in high_conf_tokens}
    ambig_set = {t.lower() for t in ambiguous_tokens}
    high_out: Dict[str, Dict[str, int]] = {}
    ambig_out: Dict[str, Dict[str, int]] = {}

    for i, col in enumerate(df.columns):
        series = df.iloc[:, i]
        if pd.api.types.is_bool_dtype(series) or pd.api.types.is_numeric_dtype(series):
            continue
        if not (
            pd.api.types.is_object_dtype(series)
            or isinstance(series.dtype, pd.CategoricalDtype)
            or pd.api.types.is_string_dtype(series)
        ):
            continue
        # Compute value counts on raw series FIRST (or reuse precomputed counts from profile_dataset)
        # so .strip()/.lower() only run on unique keys rather than every row.
        col_name = str(col)
        if _precomputed_vcs is not None and col_name in _precomputed_vcs:
            vc_raw = _precomputed_vcs[col_name]
        else:
            vc_raw = series.value_counts(dropna=True)
        if vc_raw.empty:
            continue
        col_high: Dict[str, int] = {}
        col_ambig: Dict[str, int] = {}
        for val, cnt in vc_raw.items():
            stripped = str(val).strip()
            low = stripped.lower()
            if low in high_conf_set:
                col_high[stripped] = int(col_high.get(stripped, 0) + int(cnt))
            elif low in ambig_set:
                col_ambig[stripped] = int(col_ambig.get(stripped, 0) + int(cnt))
        if col_high:
            high_out[str(col)] = col_high
        if col_ambig:
            ambig_out[str(col)] = col_ambig

    return high_out, ambig_out


@dataclass
class CompatibilityReport:
    """Structured report comparing the schemas and types of real and synthetic datasets."""

    is_compatible: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    duplicate_columns_real: List[str] = field(default_factory=list)
    duplicate_columns_synthetic: List[str] = field(default_factory=list)
    missing_columns: List[str] = field(default_factory=list)
    extra_columns: List[str] = field(default_factory=list)
    type_mismatches: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert the compatibility report to a standard Python dictionary."""
        return asdict(self)

    def raise_for_errors(self) -> None:
        """Raise a SchemaCompatibilityError if there are blocking compatibility errors."""
        if not self.is_compatible or self.errors:
            bullets = "\n- ".join(self.errors)
            raise SchemaCompatibilityError(
                f"Compatibility validation failed with {len(self.errors)} error(s):\n- {bullets}"
            )


def load_dataset(
    filepath_or_buffer: Union[str, Path, io.IOBase],
    delimiter: Optional[str] = None,
    file_type: Optional[str] = None,
    **kwargs: Any,
) -> pd.DataFrame:
    """
    Load a dataset from a CSV or Excel file, or from an in-memory buffer.

    Parameters
    ----------
    filepath_or_buffer : str, Path, or io.IOBase
        File path or readable buffer to load.
    delimiter : Optional[str], default None
        Explicit delimiter to use for CSV files (e.g. ';' for Bank Marketing).
        If not provided and the file is CSV, defaults to ','.
    file_type : Optional[str], default None
        Explicit format hint ('csv', 'xlsx', 'xls'). If None, inferred from
        the file extension.
    **kwargs : Any
        Additional keyword arguments passed to pandas `read_csv` or `read_excel`.

    Returns
    -------
    pd.DataFrame
        The loaded dataset without in-place modification or silent filtering.

    Raises
    ------
    FileNotFoundError
        If a file path is provided that does not exist.
    UnsupportedFileFormatError
        If the file format is not supported.
    DataLoadingError
        If parsing or reading the file fails.
    """
    if isinstance(filepath_or_buffer, (str, Path)):
        path = Path(filepath_or_buffer)
        if not path.exists():
            raise FileNotFoundError(f"Dataset file does not exist: {path}")

        fmt = file_type.lower() if file_type else path.suffix.lower().lstrip(".")
        target = path
    else:
        # Buffer-based input
        if file_type:
            fmt = file_type.lower().lstrip(".")
        elif isinstance(filepath_or_buffer, io.StringIO):
            fmt = "csv"
        else:
            fmt = "csv"
        target = filepath_or_buffer

    try:
        if fmt in ("csv", "txt"):
            sep = delimiter if delimiter is not None else ","
            return pd.read_csv(target, sep=sep, **kwargs)
        elif fmt in ("xlsx", "xls"):
            return pd.read_excel(target, **kwargs)
        else:
            raise UnsupportedFileFormatError(
                f"Unsupported file format '{fmt}'. Supported formats are CSV (.csv) and Excel (.xlsx, .xls)."
            )
    except (FileNotFoundError, UnsupportedFileFormatError):
        raise
    except Exception as exc:
        raise DataLoadingError(f"Failed to load dataset: {exc}") from exc


def profile_dataset(
    df: pd.DataFrame,
    unknown_token: str = "unknown",
) -> DatasetProfile:
    """
    Generate a structural profile of the dataset.

    Reports row count, column count, column names, inferred data types,
    explicit missing-value counts, duplicate-row count, numeric vs categorical
    columns, categorical cardinality, and literal 'unknown' value counts.

    Does not modify or discard input data.

    Parameters
    ----------
    df : pd.DataFrame
        The dataset to profile.
    unknown_token : str, default "unknown"
        The literal token to count as 'unknown' (case-insensitive string comparison).

    Returns
    -------
    DatasetProfile
        Structured profile report.
    """
    row_count = int(len(df))
    column_count = int(len(df.columns))
    column_names = [str(col) for col in df.columns]

    inferred_data_types: Dict[str, str] = {
        str(col): str(df[col].dtype) for col in df.columns
    }

    explicit_missing_value_counts: Dict[str, int] = {
        str(col): int(df[col].isna().sum()) for col in df.columns
    }

    duplicate_row_count = int(df.duplicated().sum())

    numeric_columns: List[str] = []
    categorical_columns: List[str] = []

    for i, col in enumerate(df.columns):
        series = df.iloc[:, i]
        # Treat booleans as categorical, not numeric
        if pd.api.types.is_bool_dtype(series):
            categorical_columns.append(str(col))
        elif pd.api.types.is_numeric_dtype(series):
            numeric_columns.append(str(col))
        else:
            categorical_columns.append(str(col))

    # Single pass per categorical/string column: compute value_counts ONCE and reuse
    # for cardinality, literal 'unknown' count, and detect_sentinel_missing_values().
    normalized_unknown = unknown_token.strip().lower()
    categorical_cardinality: Dict[str, int] = {}
    literal_unknown_counts: Dict[str, int] = {}
    precomputed_str_vcs: Dict[str, pd.Series] = {}
    cat_col_set = set(categorical_columns)

    for i, col in enumerate(df.columns):
        col_name = str(col)
        series = df.iloc[:, i]
        is_cat = col_name in cat_col_set
        is_str_like = (
            not pd.api.types.is_bool_dtype(series)
            and not pd.api.types.is_numeric_dtype(series)
            and (
                pd.api.types.is_object_dtype(series)
                or isinstance(series.dtype, pd.CategoricalDtype)
                or pd.api.types.is_string_dtype(series)
            )
        )
        if is_cat or is_str_like:
            vc_raw = series.value_counts(dropna=True)
            if is_cat:
                categorical_cardinality[col_name] = int(len(vc_raw))
            if is_str_like:
                precomputed_str_vcs[col_name] = vc_raw
                unk_count = 0
                for val, cnt in vc_raw.items():
                    if str(val).strip().lower() == normalized_unknown:
                        unk_count += int(cnt)
                literal_unknown_counts[col_name] = unk_count
            else:
                literal_unknown_counts[col_name] = 0
        else:
            literal_unknown_counts[col_name] = 0

    suspected_sentinels, ambiguous_sentinels = detect_sentinel_missing_values(
        df, _precomputed_vcs=precomputed_str_vcs
    )
    total_suspected = sum(sum(v.values()) for v in suspected_sentinels.values())

    return DatasetProfile(
        row_count=row_count,
        column_count=column_count,
        column_names=column_names,
        inferred_data_types=inferred_data_types,
        explicit_missing_value_counts=explicit_missing_value_counts,
        duplicate_row_count=duplicate_row_count,
        numeric_columns=numeric_columns,
        categorical_columns=categorical_columns,
        categorical_cardinality=categorical_cardinality,
        literal_unknown_counts=literal_unknown_counts,
        suspected_sentinel_missing_counts=suspected_sentinels,
        total_suspected_sentinel_cells=int(total_suspected),
        ambiguous_sentinel_counts=ambiguous_sentinels,
    )


def _classify_type_family(dtype: Any) -> str:
    """Classify a pandas dtype into a high-level type family."""
    if pd.api.types.is_bool_dtype(dtype):
        return "boolean"
    if pd.api.types.is_numeric_dtype(dtype):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(dtype) or pd.api.types.is_timedelta64_dtype(dtype):
        return "datetime"
    if isinstance(dtype, pd.CategoricalDtype) or pd.api.types.is_object_dtype(dtype) or pd.api.types.is_string_dtype(dtype):
        return "categorical"
    return "other"


def check_dataset_compatibility(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    strict_numeric_types: bool = False,
) -> CompatibilityReport:
    """
    Perform initial compatibility checks between a real and synthetic dataset.

    Checks:
    - Detectable duplicate column names in real or synthetic datasets.
    - Missing columns in the synthetic dataset.
    - Extra columns in the synthetic dataset (reported as warnings).
    - Incompatible data types for common columns (e.g. numeric vs string).

    Parameters
    ----------
    real_df : pd.DataFrame
        The reference real dataset.
    synthetic_df : pd.DataFrame
        The generated or synthetic dataset.
    strict_numeric_types : bool, default False
        If True, integer vs floating-point mismatches are treated as errors.
        If False, different numeric types (e.g., int64 vs float64) are permitted
        as compatible with a warning recorded.

    Returns
    -------
    CompatibilityReport
        Structured report detailing compatibility status, errors, warnings,
        and schema differences.
    """
    errors: List[str] = []
    warnings: List[str] = []

    # 1. Duplicate column detection
    real_dup_mask = real_df.columns.duplicated()
    dup_cols_real = [str(c) for c in pd.Series(real_df.columns)[real_dup_mask].unique()]
    if dup_cols_real:
        errors.append(f"Real dataset contains duplicate column names: {dup_cols_real}")

    synth_dup_mask = synthetic_df.columns.duplicated()
    dup_cols_synth = [str(c) for c in pd.Series(synthetic_df.columns)[synth_dup_mask].unique()]
    if dup_cols_synth:
        errors.append(f"Synthetic dataset contains duplicate column names: {dup_cols_synth}")

    # Unique column order preservation
    real_cols = list(dict.fromkeys(str(c) for c in real_df.columns))
    synth_cols = list(dict.fromkeys(str(c) for c in synthetic_df.columns))

    # 2. Missing and extra column detection
    missing_cols = [c for c in real_cols if c not in synth_cols]
    extra_cols = [c for c in synth_cols if c not in real_cols]

    if missing_cols:
        errors.append(f"Synthetic dataset is missing required column(s): {missing_cols}")
    if extra_cols:
        warnings.append(f"Synthetic dataset contains extra column(s): {extra_cols}")

    # 3. Data type compatibility checks on common columns
    common_cols = [c for c in real_cols if c in synth_cols]
    type_mismatches: Dict[str, Dict[str, Any]] = {}

    for col in common_cols:
        real_col_data = real_df[col]
        synth_col_data = synthetic_df[col]

        real_dtype = real_col_data.iloc[:, 0].dtype if isinstance(real_col_data, pd.DataFrame) else real_col_data.dtype
        synth_dtype = synth_col_data.iloc[:, 0].dtype if isinstance(synth_col_data, pd.DataFrame) else synth_col_data.dtype

        real_family = _classify_type_family(real_dtype)
        synth_family = _classify_type_family(synth_dtype)

        if real_family != synth_family:
            reason = f"Type family mismatch: real is '{real_family}' ({real_dtype}), synthetic is '{synth_family}' ({synth_dtype})"
            errors.append(f"Incompatible data type for column '{col}': {reason}")
            type_mismatches[col] = {
                "real_dtype": str(real_dtype),
                "synthetic_dtype": str(synth_dtype),
                "real_family": real_family,
                "synthetic_family": synth_family,
                "compatible": False,
                "reason": reason,
            }
        elif real_family == "numeric" and str(real_dtype) != str(synth_dtype):
            if strict_numeric_types:
                reason = f"Strict numeric type mismatch: real is '{real_dtype}', synthetic is '{synth_dtype}'"
                errors.append(f"Incompatible numeric type for column '{col}': {reason}")
                type_mismatches[col] = {
                    "real_dtype": str(real_dtype),
                    "synthetic_dtype": str(synth_dtype),
                    "real_family": real_family,
                    "synthetic_family": synth_family,
                    "compatible": False,
                    "reason": reason,
                }
            else:
                reason = f"Permissible numeric precision difference: real is '{real_dtype}', synthetic is '{synth_dtype}'"
                warnings.append(f"Numeric type difference for column '{col}': {reason}")
                type_mismatches[col] = {
                    "real_dtype": str(real_dtype),
                    "synthetic_dtype": str(synth_dtype),
                    "real_family": real_family,
                    "synthetic_family": synth_family,
                    "compatible": True,
                    "reason": reason,
                }

    is_compatible = len(errors) == 0

    return CompatibilityReport(
        is_compatible=is_compatible,
        errors=errors,
        warnings=warnings,
        duplicate_columns_real=dup_cols_real,
        duplicate_columns_synthetic=dup_cols_synth,
        missing_columns=missing_cols,
        extra_columns=extra_cols,
        type_mismatches=type_mismatches,
    )


def validate_dataset_compatibility(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    strict_numeric_types: bool = False,
) -> CompatibilityReport:
    """
    Validate compatibility and raise SchemaCompatibilityError if incompatible.

    Parameters
    ----------
    real_df : pd.DataFrame
        The reference real dataset.
    synthetic_df : pd.DataFrame
        The generated or synthetic dataset.
    strict_numeric_types : bool, default False
        Whether to enforce exact numeric type matching.

    Returns
    -------
    CompatibilityReport
        The compatibility report if valid.

    Raises
    ------
    SchemaCompatibilityError
        If any blocking schema compatibility error is detected.
    """
    report = check_dataset_compatibility(
        real_df=real_df,
        synthetic_df=synthetic_df,
        strict_numeric_types=strict_numeric_types,
    )
    report.raise_for_errors()
    return report

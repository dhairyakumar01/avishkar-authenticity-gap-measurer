"""
Focused unit tests for the data preparation, profiling, and compatibility checking component.
"""

import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from authenticity_gap.data_preparation import (
    CompatibilityReport,
    DataPreparationError,
    DatasetProfile,
    SchemaCompatibilityError,
    UnsupportedFileFormatError,
    check_dataset_compatibility,
    load_dataset,
    profile_dataset,
    validate_dataset_compatibility,
)


# ============================================================================
# Loading Tests
# ============================================================================


def test_load_dataset_csv_default_delimiter():
    csv_data = "col_a,col_b,col_c\n1,foo,10.5\n2,bar,20.0\n"
    buffer = io.StringIO(csv_data)
    df = load_dataset(buffer)

    assert len(df) == 2
    assert list(df.columns) == ["col_a", "col_b", "col_c"]
    assert df["col_a"].tolist() == [1, 2]
    assert df["col_b"].tolist() == ["foo", "bar"]


def test_load_dataset_csv_explicit_semicolon_delimiter():
    csv_data = '"age";"job";"marital"\n58;"management";"married"\n44;"technician";"single"\n'
    buffer = io.StringIO(csv_data)
    df = load_dataset(buffer, delimiter=";")

    assert len(df) == 2
    assert list(df.columns) == ["age", "job", "marital"]
    assert df["job"].tolist() == ["management", "technician"]


def test_load_dataset_excel(tmp_path: Path):
    excel_path = tmp_path / "test_data.xlsx"
    original_df = pd.DataFrame({
        "id": [1, 2, 3],
        "category": ["A", "B", "C"],
        "score": [95.5, 88.0, 72.3],
    })
    original_df.to_excel(excel_path, index=False)

    loaded_df = load_dataset(excel_path)
    assert len(loaded_df) == 3
    assert list(loaded_df.columns) == ["id", "category", "score"]
    assert loaded_df["category"].tolist() == ["A", "B", "C"]


def test_load_dataset_file_not_found():
    non_existent = Path("non_existent_dataset_file_12345.csv")
    with pytest.raises(FileNotFoundError, match="does not exist"):
        load_dataset(non_existent)


def test_load_dataset_unsupported_format(tmp_path: Path):
    dummy_file = tmp_path / "sample.parquet"
    dummy_file.write_text("dummy")

    with pytest.raises(UnsupportedFileFormatError, match="Unsupported file format"):
        load_dataset(dummy_file)


# ============================================================================
# Profiling Tests
# ============================================================================


def test_profile_dataset_basic_counts_and_types():
    df = pd.DataFrame({
        "age": [25, 40, 32],
        "income": [50000.0, 75000.5, 62000.0],
        "city": ["New York", "London", "Paris"],
        "is_active": [True, False, True],
    })

    profile = profile_dataset(df)

    assert profile.row_count == 3
    assert profile.column_count == 4
    assert profile.column_names == ["age", "income", "city", "is_active"]
    assert "age" in profile.numeric_columns
    assert "income" in profile.numeric_columns
    assert "city" in profile.categorical_columns
    assert "is_active" in profile.categorical_columns
    assert profile.duplicate_row_count == 0


def test_profile_dataset_missing_values():
    df = pd.DataFrame({
        "a": [1, np.nan, 3, np.nan],
        "b": ["x", "y", None, "w"],
        "c": [10.0, 20.0, 30.0, 40.0],
    })

    profile = profile_dataset(df)

    assert profile.explicit_missing_value_counts["a"] == 2
    assert profile.explicit_missing_value_counts["b"] == 1
    assert profile.explicit_missing_value_counts["c"] == 0


def test_profile_dataset_duplicate_rows():
    df = pd.DataFrame({
        "id": [1, 2, 2, 3, 1],
        "val": ["a", "b", "b", "c", "a"],
    })

    profile = profile_dataset(df)

    assert profile.row_count == 5
    assert profile.duplicate_row_count == 2


def test_profile_dataset_categorical_cardinality():
    df = pd.DataFrame({
        "category": ["A", "B", "A", "C", "B", "A"],
        "status": ["active", "active", "active", "active", "active", "active"],
        "num": [1, 2, 3, 4, 5, 6],
    })

    profile = profile_dataset(df)

    assert profile.categorical_cardinality["category"] == 3
    assert profile.categorical_cardinality["status"] == 1
    assert "num" not in profile.categorical_cardinality


def test_profile_dataset_literal_unknowns():
    df = pd.DataFrame({
        "job": ["admin.", "unknown", "management", "UNKNOWN", "Unknown "],
        "education": ["secondary", "tertiary", "unknown", "primary", "secondary"],
        "age": [30, 45, 50, 22, 33],
    })

    profile = profile_dataset(df)

    # 3 occurrences of 'unknown' (case-insensitive and trimmed) in 'job'
    assert profile.literal_unknown_counts["job"] == 3
    # 1 occurrence in 'education'
    assert profile.literal_unknown_counts["education"] == 1
    # 0 in numeric 'age'
    assert profile.literal_unknown_counts["age"] == 0


def test_profile_to_dict():
    df = pd.DataFrame({"col1": [1, 2], "col2": ["a", "b"]})
    profile = profile_dataset(df)
    profile_dict = profile.to_dict()

    assert isinstance(profile_dict, dict)
    assert profile_dict["row_count"] == 2
    assert profile_dict["column_count"] == 2
    assert "numeric_columns" in profile_dict
    assert "literal_unknown_counts" in profile_dict


# ============================================================================
# Compatibility Checks Tests
# ============================================================================


def test_compatibility_valid_schemas():
    real_df = pd.DataFrame({
        "age": [20, 30, 40],
        "job": ["tech", "admin", "sales"],
        "balance": [100.5, 200.0, 300.2],
    })
    synth_df = pd.DataFrame({
        "age": [25, 35, 45],
        "job": ["tech", "sales", "admin"],
        "balance": [150.0, 250.5, 350.0],
    })

    report = check_dataset_compatibility(real_df, synth_df)

    assert report.is_compatible is True
    assert len(report.errors) == 0
    assert len(report.missing_columns) == 0
    assert len(report.extra_columns) == 0


def test_compatibility_duplicate_columns():
    # DataFrame with duplicate column name
    real_df = pd.DataFrame([[1, 2, 3]], columns=["a", "b", "a"])
    synth_df = pd.DataFrame([[1, 2]], columns=["a", "b"])

    report = check_dataset_compatibility(real_df, synth_df)

    assert report.is_compatible is False
    assert "a" in report.duplicate_columns_real
    assert any("duplicate column" in err.lower() for err in report.errors)


def test_compatibility_missing_columns():
    real_df = pd.DataFrame({"a": [1], "b": [2], "c": [3]})
    synth_df = pd.DataFrame({"a": [10], "b": [20]})

    report = check_dataset_compatibility(real_df, synth_df)

    assert report.is_compatible is False
    assert report.missing_columns == ["c"]
    assert any("missing required column" in err.lower() for err in report.errors)


def test_compatibility_extra_columns():
    real_df = pd.DataFrame({"a": [1], "b": [2]})
    synth_df = pd.DataFrame({"a": [10], "b": [20], "extra": [99]})

    report = check_dataset_compatibility(real_df, synth_df)

    # Extra columns produce warnings but not blocking errors
    assert report.is_compatible is True
    assert report.extra_columns == ["extra"]
    assert len(report.warnings) == 1
    assert any("extra column" in w.lower() for w in report.warnings)


def test_compatibility_incompatible_types():
    real_df = pd.DataFrame({"age": [25, 30, 35], "name": ["Alice", "Bob", "Charlie"]})
    # 'age' generated as strings
    synth_df = pd.DataFrame({"age": ["25", "30", "35"], "name": ["Dave", "Eve", "Frank"]})

    report = check_dataset_compatibility(real_df, synth_df)

    assert report.is_compatible is False
    assert any("incompatible data type" in err.lower() for err in report.errors)
    assert "age" in report.type_mismatches
    assert report.type_mismatches["age"]["compatible"] is False


def test_compatibility_numeric_precision_permissive_vs_strict():
    real_df = pd.DataFrame({"count": np.array([1, 2, 3], dtype=np.int64)})
    synth_df = pd.DataFrame({"count": np.array([1.0, 2.0, 3.0], dtype=np.float64)})

    # Permissive mode (default): compatible with warning
    permissive_report = check_dataset_compatibility(real_df, synth_df, strict_numeric_types=False)
    assert permissive_report.is_compatible is True
    assert len(permissive_report.warnings) == 1
    assert "count" in permissive_report.type_mismatches
    assert permissive_report.type_mismatches["count"]["compatible"] is True

    # Strict mode: error
    strict_report = check_dataset_compatibility(real_df, synth_df, strict_numeric_types=True)
    assert strict_report.is_compatible is False
    assert len(strict_report.errors) == 1
    assert strict_report.type_mismatches["count"]["compatible"] is False


def test_validate_compatibility_raises_exception():
    real_df = pd.DataFrame({"id": [1, 2], "score": [10, 20]})
    synth_df = pd.DataFrame({"id": [1, 2]})  # missing 'score'

    with pytest.raises(SchemaCompatibilityError, match="Compatibility validation failed"):
        validate_dataset_compatibility(real_df, synth_df)


def test_data_immutability():
    real_df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "unknown", "z"]})
    real_copy = real_df.copy(deep=True)
    synth_df = pd.DataFrame({"a": [4, 5, 6], "b": ["u", "v", "w"]})
    synth_copy = synth_df.copy(deep=True)

    _ = profile_dataset(real_df)
    _ = check_dataset_compatibility(real_df, synth_df)

    pd.testing.assert_frame_equal(real_df, real_copy)
    pd.testing.assert_frame_equal(synth_df, synth_copy)


# ============================================================================
# Integration with Bank Marketing Dataset
# ============================================================================


def test_bank_marketing_dataset_loading_and_profiling():
    bank_path = Path("data/raw/bank-full.csv")
    if not bank_path.exists():
        pytest.skip("Bank marketing dataset not found at data/raw/bank-full.csv")

    # Load first 100 rows using explicit semicolon delimiter
    df_sample = load_dataset(bank_path, delimiter=";", nrows=100)

    assert len(df_sample) == 100
    assert "age" in df_sample.columns
    assert "job" in df_sample.columns
    assert "y" in df_sample.columns
    assert len(df_sample.columns) == 17

    profile = profile_dataset(df_sample)
    assert profile.row_count == 100
    assert profile.column_count == 17
    assert "age" in profile.numeric_columns
    assert "job" in profile.categorical_columns
    # 'job' in bank-full has unknown values
    assert profile.literal_unknown_counts["job"] >= 0


def test_bank_marketing_dataset_full_profile():
    bank_path = Path("data/raw/bank-full.csv")
    if not bank_path.exists():
        pytest.skip("Bank marketing dataset not found at data/raw/bank-full.csv")

    df = load_dataset(bank_path, delimiter=";")
    profile = profile_dataset(df)

    assert profile.row_count == 45211
    assert profile.column_count == 17
    assert profile.duplicate_row_count == 0
    assert profile.literal_unknown_counts["job"] == 288
    assert profile.literal_unknown_counts["education"] == 1857
    assert profile.literal_unknown_counts["contact"] == 13020
    assert profile.literal_unknown_counts["poutcome"] == 36959
    assert all(count == 0 for count in profile.explicit_missing_value_counts.values())

"""
Focused unit tests for synthetic data generation and reproducible train/holdout partitioning.
"""

from pathlib import Path
import numpy as np
import pandas as pd
import pytest

from authenticity_gap.data_preparation import check_dataset_compatibility
from authenticity_gap.synthetic_generation import (
    DataSplitError,
    EvaluationSplit,
    ModelFitError,
    SamplingError,
    fit_synthesizer,
    generate_and_validate,
    generate_synthetic_data,
    save_processed_datasets,
    split_dataset,
)


@pytest.fixture
def sample_tabular_data() -> pd.DataFrame:
    """Fixture providing a small mixed-type dataset for fast in-memory testing."""
    return pd.DataFrame({
        "age": [25, 35, 45, 50, 25, 64, 42, 31, 29, 55],
        "job": [
            "admin.", "services", "management", "blue-collar", "technician",
            "retired", "admin.", "services", "unknown", "management",
        ],
        "balance": [1000, 250, 5000, -50, 120, 3400, 900, 0, 1500, 8000],
        "pdays": [-1, 5, -1, 10, -1, -1, 2, -1, -1, 3],
        "y": ["no", "no", "yes", "no", "no", "yes", "no", "no", "yes", "no"],
    })


# ============================================================================
# 1. Reproducible Data Splitting Tests
# ============================================================================


def test_reproducible_data_split(sample_tabular_data: pd.DataFrame):
    split1 = split_dataset(sample_tabular_data, train_ratio=0.8, random_state=42)
    split2 = split_dataset(sample_tabular_data, train_ratio=0.8, random_state=42)

    pd.testing.assert_frame_equal(split1.train_df, split2.train_df)
    pd.testing.assert_frame_equal(split1.holdout_df, split2.holdout_df)
    assert split1.train_indices == split2.train_indices
    assert split1.holdout_indices == split2.holdout_indices


def test_different_seeds_produce_different_splits(sample_tabular_data: pd.DataFrame):
    split_a = split_dataset(sample_tabular_data, train_ratio=0.7, random_state=42)
    split_b = split_dataset(sample_tabular_data, train_ratio=0.7, random_state=999)

    assert split_a.train_indices != split_b.train_indices


def test_no_overlap_between_train_and_holdout(sample_tabular_data: pd.DataFrame):
    split = split_dataset(sample_tabular_data, train_ratio=0.8, random_state=42)

    train_set = set(split.train_indices)
    holdout_set = set(split.holdout_indices)

    # Disjoint indices
    assert train_set.isdisjoint(holdout_set)
    # Conservation of total rows
    assert len(split.train_df) + len(split.holdout_df) == len(sample_tabular_data)
    assert split.to_dict()["has_index_overlap"] is False


def test_stratified_split_preserves_class_distribution():
    # 20 samples: 5 yes (25%), 15 no (75%)
    df = pd.DataFrame({
        "id": list(range(20)),
        "y": ["yes"] * 5 + ["no"] * 15,
    })

    split = split_dataset(df, train_ratio=0.8, random_state=42, stratify_column="y")

    # In train (16 rows): ~4 yes (25%), 12 no (75%)
    # In holdout (4 rows): ~1 yes (25%), 3 no (75%)
    train_yes = (split.train_df["y"] == "yes").sum()
    holdout_yes = (split.holdout_df["y"] == "yes").sum()

    assert train_yes == 4
    assert holdout_yes == 1
    assert len(split.train_df) == 16
    assert len(split.holdout_df) == 4


# ============================================================================
# 2. Generator Fitting and Holdout Isolation Tests
# ============================================================================


def test_generator_fitted_only_on_training_data():
    """Verify that values appearing solely in holdout cannot leak into synthetic data."""
    train_df = pd.DataFrame({
        "feature": [1, 2, 3, 4, 5],
        "category": ["Alpha", "Alpha", "Beta", "Beta", "Beta"],
    })
    # Holdout has an unseen category 'Gamma'
    holdout_df = pd.DataFrame({
        "feature": [6, 7],
        "category": ["Gamma", "Gamma"],
    })

    # Fit ONLY on train_df
    synthesizer = fit_synthesizer(train_df, synthesizer_type="gaussian_copula", random_state=42)
    synthetic_df = generate_synthetic_data(synthesizer, num_rows=30, random_state=42)

    # Synthetic data must NEVER contain the holdout-only category 'Gamma'
    assert "Gamma" not in synthetic_df["category"].values
    assert set(synthetic_df["category"].unique()).issubset({"Alpha", "Beta"})


def test_reproducible_synthetic_sampling(sample_tabular_data: pd.DataFrame):
    """Verify that identical random seeds produce identical sampled DataFrames."""
    synth1 = fit_synthesizer(sample_tabular_data, synthesizer_type="gaussian_copula", random_state=42)
    out1 = generate_synthetic_data(synth1, num_rows=10, random_state=123)

    synth2 = fit_synthesizer(sample_tabular_data, synthesizer_type="gaussian_copula", random_state=42)
    out2 = generate_synthetic_data(synth2, num_rows=10, random_state=123)

    pd.testing.assert_frame_equal(out1, out2)

    # Re-sampling on the same synthesizer instance with identical seed must match
    out1_repeat = generate_synthetic_data(synth1, num_rows=10, random_state=123)
    pd.testing.assert_frame_equal(out1, out1_repeat)

    # Different seed on the same synthesizer instance must differ
    out1_diff = generate_synthetic_data(synth1, num_rows=10, random_state=999)
    assert not out1.equals(out1_diff)


# ============================================================================
# 3. Output Schema and Configurable Rows Tests
# ============================================================================


def test_configurable_row_counts_and_expected_columns(sample_tabular_data: pd.DataFrame):
    synthesizer = fit_synthesizer(sample_tabular_data, random_state=42)

    for requested_rows in [5, 12, 25]:
        synthetic_df = generate_synthetic_data(
            synthesizer,
            num_rows=requested_rows,
            expected_columns=list(sample_tabular_data.columns),
            random_state=42,
        )
        assert len(synthetic_df) == requested_rows
        assert list(synthetic_df.columns) == list(sample_tabular_data.columns)


def test_synthetic_data_compatibility_with_module_a(sample_tabular_data: pd.DataFrame):
    """Ensure generated data passes Module A compatibility verification without errors."""
    synthetic_df, comp_report = generate_and_validate(
        train_df=sample_tabular_data,
        num_rows=15,
        random_state=42,
        synthesizer_type="gaussian_copula",
    )

    assert comp_report.is_compatible is True
    assert len(comp_report.errors) == 0
    assert len(comp_report.missing_columns) == 0
    assert len(comp_report.extra_columns) == 0


# ============================================================================
# 4. Input Validation and Failure Handling Tests
# ============================================================================


def test_invalid_split_parameters(sample_tabular_data: pd.DataFrame):
    with pytest.raises(DataSplitError, match="train_ratio must be strictly between"):
        split_dataset(sample_tabular_data, train_ratio=1.5)

    with pytest.raises(DataSplitError, match="train_ratio must be strictly between"):
        split_dataset(sample_tabular_data, train_ratio=0.0)

    with pytest.raises(DataSplitError, match="Cannot split an empty"):
        split_dataset(pd.DataFrame())

    with pytest.raises(DataSplitError, match="Stratification column 'non_existent' is not present"):
        split_dataset(sample_tabular_data, stratify_column="non_existent")


def test_invalid_generation_arguments(sample_tabular_data: pd.DataFrame):
    with pytest.raises(ModelFitError, match="Cannot fit synthesizer on empty"):
        fit_synthesizer(pd.DataFrame())

    with pytest.raises(ModelFitError, match="Unsupported synthesizer_type"):
        fit_synthesizer(sample_tabular_data, synthesizer_type="unknown_neural_arch")

    synth = fit_synthesizer(sample_tabular_data, random_state=42)
    with pytest.raises(SamplingError, match="num_rows must be a positive integer"):
        generate_synthetic_data(synth, num_rows=0)

    with pytest.raises(SamplingError, match="num_rows must be a positive integer"):
        generate_synthetic_data(synth, num_rows=-5)


# ============================================================================
# 5. Raw Dataset Preservation Tests
# ============================================================================


def test_raw_dataset_preservation(tmp_path: Path):
    """Verify that saving processed files never modifies or overwrites raw data."""
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    raw_file = raw_dir / "bank-full.csv"
    original_raw_content = "age;job;y\n30;admin.;no\n40;technician;yes\n"
    raw_file.write_text(original_raw_content)

    processed_dir = tmp_path / "processed"

    train_df = pd.DataFrame({"age": [30], "job": ["admin."], "y": ["no"]})
    holdout_df = pd.DataFrame({"age": [40], "job": ["technician"], "y": ["yes"]})
    synthetic_df = pd.DataFrame({"age": [35], "job": ["admin."], "y": ["no"]})

    paths = save_processed_datasets(
        train_df=train_df,
        holdout_df=holdout_df,
        synthetic_df=synthetic_df,
        output_dir=processed_dir,
        delimiter=";",
    )

    # Output files exist in processed directory
    assert paths["train_real"].exists()
    assert paths["holdout_real"].exists()
    assert paths["synthetic"].exists()
    assert paths["synthetic"].parent == processed_dir

    # Raw file remains completely untouched
    assert raw_file.read_text() == original_raw_content

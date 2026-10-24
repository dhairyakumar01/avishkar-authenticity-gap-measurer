"""
Unit and regression tests for the controlled pdays experiment and reproducibility fix.
"""

import numpy as np
import pandas as pd
import pytest

from authenticity_gap.pdays_experiment import (
    PdaysExperimentError,
    encode_pdays_two_part,
    reconstruct_pdays_two_part,
)
from authenticity_gap.synthetic_generation import (
    fit_synthesizer,
    generate_synthetic_data,
)


@pytest.fixture
def small_pdays_dataset() -> pd.DataFrame:
    """Fixture with a realistic mix of contacted and uncontacted clients."""
    return pd.DataFrame({
        "age": [30, 40, 50, 25, 35],
        "job": ["admin.", "services", "technician", "management", "blue-collar"],
        "pdays": [-1, 15, -1, 30, -1],
        "y": ["no", "yes", "no", "yes", "no"],
    })


# ============================================================================
# 1. Encoding Tests
# ============================================================================


def test_encode_pdays_two_part_standard(small_pdays_dataset: pd.DataFrame):
    base_df, contacted_df = encode_pdays_two_part(small_pdays_dataset)

    assert "pdays" not in base_df.columns
    assert "has_previous_contact" in base_df.columns
    assert base_df["has_previous_contact"].tolist() == ["no", "yes", "no", "yes", "no"]
    assert len(contacted_df) == 2
    assert contacted_df["pdays"].tolist() == [15, 30]

    # Verify input immutability
    assert "pdays" in small_pdays_dataset.columns


def test_encode_pdays_two_part_all_uncontacted_edge_case():
    df = pd.DataFrame({"age": [20, 30], "pdays": [-1, -1]})
    base_df, contacted_df = encode_pdays_two_part(df)

    assert base_df["has_previous_contact"].tolist() == ["no", "no"]
    assert len(contacted_df) == 0


def test_encode_pdays_two_part_all_contacted_edge_case():
    df = pd.DataFrame({"age": [20, 30], "pdays": [5, 100]})
    base_df, contacted_df = encode_pdays_two_part(df)

    assert base_df["has_previous_contact"].tolist() == ["yes", "yes"]
    assert len(contacted_df) == 2
    assert contacted_df["pdays"].tolist() == [5, 100]


def test_encode_pdays_invalid_inputs():
    with pytest.raises(PdaysExperimentError, match="Cannot encode empty"):
        encode_pdays_two_part(pd.DataFrame())

    with pytest.raises(PdaysExperimentError, match="does not contain required column 'pdays'"):
        encode_pdays_two_part(pd.DataFrame({"age": [20, 30]}))


# ============================================================================
# 2. Reconstruction Tests
# ============================================================================


def test_reconstruct_pdays_two_part_standard():
    base_syn = pd.DataFrame({
        "age": [31, 42, 51, 26],
        "has_previous_contact": ["no", "yes", "no", "yes"],
    })
    pos_pdays = pd.Series([12.3, 45.8])

    reconstructed = reconstruct_pdays_two_part(
        base_synthetic_df=base_syn,
        positive_pdays_series=pos_pdays,
        original_columns=["age", "pdays"],
    )

    assert "has_previous_contact" not in reconstructed.columns
    assert list(reconstructed.columns) == ["age", "pdays"]
    assert reconstructed["pdays"].tolist() == [-1, 12, -1, 46]
    assert reconstructed["pdays"].dtype == np.int64


def test_reconstruct_pdays_all_uncontacted_edge_case():
    base_syn = pd.DataFrame({"age": [30, 40], "has_previous_contact": ["no", "no"]})
    reconstructed = reconstruct_pdays_two_part(
        base_synthetic_df=base_syn,
        positive_pdays_series=pd.Series(dtype=np.float64),
        original_columns=["age", "pdays"],
    )

    assert reconstructed["pdays"].tolist() == [-1, -1]


def test_reconstruct_pdays_all_contacted_edge_case():
    base_syn = pd.DataFrame({"age": [30, 40], "has_previous_contact": ["yes", "yes"]})
    pos_pdays = pd.Series([5.2, 88.0])
    reconstructed = reconstruct_pdays_two_part(
        base_synthetic_df=base_syn,
        positive_pdays_series=pos_pdays,
        original_columns=["age", "pdays"],
    )

    assert reconstructed["pdays"].tolist() == [5, 88]


def test_reconstruct_pdays_invalid_inputs():
    with pytest.raises(PdaysExperimentError, match="Cannot reconstruct from empty"):
        reconstruct_pdays_two_part(pd.DataFrame(), pd.Series([10]))

    with pytest.raises(PdaysExperimentError, match="lacks 'has_previous_contact'"):
        reconstruct_pdays_two_part(pd.DataFrame({"age": [20]}), pd.Series([10]))

    with pytest.raises(PdaysExperimentError, match="no positive pdays values were supplied"):
        base_syn = pd.DataFrame({"has_previous_contact": ["yes"]})
        reconstruct_pdays_two_part(base_syn, pd.Series(dtype=np.float64))


# ============================================================================
# 3. Regression Test: Reproducibility Fix on Same Model Instance
# ============================================================================


def test_reproducibility_fix_same_instance_resampling():
    df = pd.DataFrame({
        "age": [25, 35, 45, 50, 25],
        "score": [10.5, 20.0, 30.2, 40.1, 15.0],
    })

    synth = fit_synthesizer(df, synthesizer_type="gaussian_copula", random_state=42)

    # Calling generate_synthetic_data on the SAME model instance with the same seed
    sample_1 = generate_synthetic_data(synth, num_rows=10, random_state=123)
    sample_2 = generate_synthetic_data(synth, num_rows=10, random_state=123)

    pd.testing.assert_frame_equal(sample_1, sample_2)

    # Calling with a different seed must produce a different sample
    sample_3 = generate_synthetic_data(synth, num_rows=10, random_state=999)
    assert not sample_1.equals(sample_3)

"""
Demonstration Dataset Generator and Planted Gap Test Fixtures for Module 4.
Explicitly Labelled: DEMONSTRATION DATA — NOT A FINALIZED PROJECT DATASET

Provides:
  1. generate_demonstration_datasets(): Ordinary demonstration real/synthetic dataset pair.
  2. generate_planted_gap_test_fixture(): Explicit test fixture with controlled planted defect
     used exclusively to verify pipeline sensitivity to known downstream degradation.
"""

from typing import List, Tuple
import numpy as np
import pandas as pd

from authenticity_gap.module4.contracts import (
    SubgroupDefinition,
    SubgroupCondition
)

DEMO_LABEL = "DEMONSTRATION DATA — NOT A FINALIZED PROJECT DATASET"


def get_standard_demo_subgroups() -> List[SubgroupDefinition]:
    """
    Return the eight candidate edge-case subgroups specified for development and testing.
    Traceable to upstream modules where evidence exists, or explicitly flagged as independent.
    """
    return [
        SubgroupDefinition(
            gap_id="GAP_001",
            name="Age 60+ & previous campaign failure",
            description="Elderly clients contacted during prior campaign with failure outcome.",
            conditions=[
                SubgroupCondition("age", ">=", 60),
                SubgroupCondition("poutcome", "==", "failure")
            ],
            conjunction="AND",
            upstream_module="Module 2 (Local Reality Coverage)",
            upstream_gap_id="COV-GAP-001",
            upstream_finding="Module 2 identified sparse local coverage (<5% synthetic density) in the elderly customer subspace with previous campaign contact.",
            upstream_status="Linked upstream finding available"
        ),
        SubgroupDefinition(
            gap_id="GAP_002",
            name="Repeated contact, prior failure",
            description="Clients with 4 or more campaign contacts and prior failure.",
            conditions=[
                SubgroupCondition("campaign", ">=", 4),
                SubgroupCondition("poutcome", "==", "failure")
            ],
            conjunction="AND",
            upstream_module="Module 3 (Authenticity Gap Explanation)",
            upstream_gap_id="AUTH-GAP-002",
            upstream_finding="Module 3 identified anomalous counterfactual distance and boundary distortion for repeated-contact records.",
            upstream_status="Linked upstream finding available"
        ),
        SubgroupDefinition(
            gap_id="GAP_003",
            name="Low balance + personal loan",
            description="Clients with negative bank balance holding a personal loan.",
            conditions=[
                SubgroupCondition("balance", "<", 0),
                SubgroupCondition("loan", "==", "yes")
            ],
            conjunction="AND",
            upstream_module="Module 2 (Local Reality Coverage)",
            upstream_gap_id="COV-GAP-003",
            upstream_finding="Module 2 flagged under-represented negative balance subspace among personal loan holders.",
            upstream_status="Linked upstream finding available"
        ),
        SubgroupDefinition(
            gap_id="GAP_004",
            name="Student job + housing loan",
            description="Student clients with active housing loan obligations.",
            conditions=[
                SubgroupCondition("job", "==", "student"),
                SubgroupCondition("housing", "==", "yes")
            ],
            conjunction="AND",
            upstream_module=None,
            upstream_gap_id=None,
            upstream_finding=None,
            upstream_status="No linked coverage finding is available for this subgroup."
        ),
        SubgroupDefinition(
            gap_id="GAP_005",
            name="Short campaign duration & no prior contact",
            description="Calls with 1 campaign contact and no prior campaign contact (pdays == -1).",
            conditions=[
                SubgroupCondition("campaign", "==", 1),
                SubgroupCondition("pdays", "==", -1)
            ],
            conjunction="AND",
            upstream_module="Module 2 (Local Reality Coverage)",
            upstream_gap_id="COV-GAP-005",
            upstream_finding="Module 2 reported coverage deficit for initial single-contact calls without prior campaigns.",
            upstream_status="Linked upstream finding available"
        ),
        SubgroupDefinition(
            gap_id="GAP_006",
            name="Married + low balance",
            description="Married clients with bank balance below 500.",
            conditions=[
                SubgroupCondition("marital", "==", "married"),
                SubgroupCondition("balance", "<", 500)
            ],
            conjunction="AND",
            upstream_module=None,
            upstream_gap_id=None,
            upstream_finding=None,
            upstream_status="No linked coverage finding is available for this subgroup."
        ),
        SubgroupDefinition(
            gap_id="GAP_007",
            name="Self-employed subgroup",
            description="Independent self-employed workers.",
            conditions=[
                SubgroupCondition("job", "==", "self-employed")
            ],
            conjunction="AND",
            upstream_module="Module 3 (Authenticity Gap Explanation)",
            upstream_gap_id="AUTH-GAP-007",
            upstream_finding="Module 3 flagged mild feature-attribution divergence for self-employed records.",
            upstream_status="Linked upstream finding available"
        ),
        SubgroupDefinition(
            gap_id="GAP_008",
            name="Age < 25 & personal loan",
            description="Young clients under 25 with personal loan liabilities.",
            conditions=[
                SubgroupCondition("age", "<", 25),
                SubgroupCondition("loan", "==", "yes")
            ],
            conjunction="AND",
            upstream_module=None,
            upstream_gap_id=None,
            upstream_finding=None,
            upstream_status="No linked coverage finding is available for this subgroup."
        )
    ]



def generate_demonstration_datasets(
    n_real: int = 3500,
    n_synth: int = 3500,
    random_state: int = 42
) -> Tuple[pd.DataFrame, pd.DataFrame, List[SubgroupDefinition]]:
    """
    Generate paired real and synthetic demonstration datasets along with
    the 8 illustrative candidate subgroups.
    
    Generates realistic tabular banking records. Metrics are computed organically
    by scikit-learn estimators on held-out test records.
    """
    rng = np.random.default_rng(random_state)

    # 1. Generate Real Dataset
    ages_real = rng.integers(18, 75, size=n_real)
    jobs_real = rng.choice(
        ["admin.", "blue-collar", "technician", "services", "management", "retired", "self-employed", "student"],
        size=n_real,
        p=[0.22, 0.20, 0.15, 0.10, 0.11, 0.09, 0.06, 0.07]
    )
    for i in range(n_real):
        if jobs_real[i] == "retired":
            ages_real[i] = rng.integers(60, 85)
        elif jobs_real[i] == "student":
            ages_real[i] = rng.integers(18, 26)

    marital_real = rng.choice(["married", "single", "divorced"], size=n_real, p=[0.58, 0.30, 0.12])
    balance_real = np.round(rng.normal(loc=1200, scale=2500, size=n_real), 2)
    housing_real = rng.choice(["yes", "no"], size=n_real, p=[0.55, 0.45])
    loan_real = rng.choice(["yes", "no"], size=n_real, p=[0.20, 0.80])
    duration_real = rng.exponential(scale=240, size=n_real).clip(10, 3000).astype(int)
    campaign_real = rng.geometric(p=0.35, size=n_real).clip(1, 15)
    pdays_real = rng.choice([-1, 999, 3, 6, 12], size=n_real, p=[0.75, 0.15, 0.04, 0.03, 0.03])
    poutcome_real = rng.choice(["failure", "nonexistent", "success"], size=n_real, p=[0.22, 0.68, 0.10])

    # Realistic logistic conversion probability
    z_real = (
        -2.2
        + (duration_real / 250.0) * 1.3
        + (poutcome_real == "success") * 2.1
        - (campaign_real > 3) * 0.4
        + (jobs_real == "student") * 0.7
        + (jobs_real == "retired") * 0.8
        + ((ages_real >= 60) & (poutcome_real == "failure")) * 1.2
    )
    prob_real = 1.0 / (1.0 + np.exp(-z_real))
    y_real = rng.binomial(1, prob_real)

    df_real = pd.DataFrame({
        "age": ages_real,
        "job": jobs_real,
        "marital": marital_real,
        "balance": balance_real,
        "housing": housing_real,
        "loan": loan_real,
        "duration": duration_real,
        "campaign": campaign_real,
        "pdays": pdays_real,
        "poutcome": poutcome_real,
        "y": y_real
    })

    # 2. Generate Synthetic Dataset
    rng_synth = np.random.default_rng(random_state + 100)
    ages_synth = rng_synth.integers(18, 75, size=n_synth)
    jobs_synth = rng_synth.choice(
        ["admin.", "blue-collar", "technician", "services", "management", "retired", "self-employed", "student"],
        size=n_synth,
        p=[0.22, 0.20, 0.15, 0.10, 0.11, 0.09, 0.06, 0.07]
    )
    for i in range(n_synth):
        if jobs_synth[i] == "retired":
            ages_synth[i] = rng_synth.integers(60, 85)
        elif jobs_synth[i] == "student":
            ages_synth[i] = rng_synth.integers(18, 26)

    marital_synth = rng_synth.choice(["married", "single", "divorced"], size=n_synth, p=[0.58, 0.30, 0.12])
    balance_synth = np.round(rng_synth.normal(loc=1200, scale=2500, size=n_synth), 2)
    housing_synth = rng_synth.choice(["yes", "no"], size=n_synth, p=[0.55, 0.45])
    loan_synth = rng_synth.choice(["yes", "no"], size=n_synth, p=[0.20, 0.80])
    duration_synth = rng_synth.exponential(scale=240, size=n_synth).clip(10, 3000).astype(int)
    campaign_synth = rng_synth.geometric(p=0.35, size=n_synth).clip(1, 15)
    pdays_synth = rng_synth.choice([-1, 999, 3, 6, 12], size=n_synth, p=[0.75, 0.15, 0.04, 0.03, 0.03])
    poutcome_synth = rng_synth.choice(["failure", "nonexistent", "success"], size=n_synth, p=[0.22, 0.68, 0.10])

    z_synth = (
        -2.2
        + (duration_synth / 250.0) * 1.3
        + (poutcome_synth == "success") * 2.1
        - (campaign_synth > 3) * 0.4
        + (jobs_synth == "student") * 0.7
        + (jobs_synth == "retired") * 0.8
    )
    prob_synth = 1.0 / (1.0 + np.exp(-z_synth))
    y_synth = rng_synth.binomial(1, prob_synth)

    df_synth = pd.DataFrame({
        "age": ages_synth,
        "job": jobs_synth,
        "marital": marital_synth,
        "balance": balance_synth,
        "housing": housing_synth,
        "loan": loan_synth,
        "duration": duration_synth,
        "campaign": campaign_synth,
        "pdays": pdays_synth,
        "poutcome": poutcome_synth,
        "y": y_synth
    })

    subgroups = get_standard_demo_subgroups()
    return df_real, df_synth, subgroups


def generate_planted_gap_test_fixture(
    random_state: int = 123
) -> Tuple[pd.DataFrame, pd.DataFrame, SubgroupDefinition]:
    """
    EXPLICIT CONTROLLED TEST FIXTURE (NOT FOR PROJECT CLAIMS).
    Planted Condition: Synthetic target label for subgroup 'feature_x >= 50' has a corrupted,
    suboptimal relationship (p=0.45) compared to real data (p=0.90), ensuring both models
    produce predictions while confirming that Module 4 reliably detects degradation (positive Delta-F1).
    """
    rng = np.random.default_rng(random_state)
    n = 1200

    # Real data has strong correlation: if feature_x >= 50, y = 1 (90% prob)
    feat_real = rng.integers(10, 90, size=n)
    y_real = np.where(feat_real >= 50, rng.choice([1, 0], size=n, p=[0.9, 0.1]), rng.choice([1, 0], size=n, p=[0.2, 0.8]))
    df_real = pd.DataFrame({"feature_x": feat_real, "y": y_real})

    # Synthetic data has degraded relationship: if feature_x >= 50, y = 1 (only 45% prob)
    feat_synth = rng.integers(10, 90, size=n)
    y_synth = np.where(feat_synth >= 50, rng.choice([1, 0], size=n, p=[0.45, 0.55]), rng.choice([1, 0], size=n, p=[0.60, 0.40]))
    df_synth = pd.DataFrame({"feature_x": feat_synth, "y": y_synth})

    sg = SubgroupDefinition(
        gap_id="PLANTED_GAP_01",
        name="Planted Defect Subgroup (feature_x >= 50)",
        description="Controlled test fixture with intentionally corrupted synthetic target relationship.",
        conditions=[SubgroupCondition("feature_x", ">=", 50)]
    )

    return df_real, df_synth, sg

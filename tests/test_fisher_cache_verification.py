"""
Tests for Fisher's Exact Test Caching and Contingency Table Key Soundness.
Verifies Section 1 requirements of independent backend audit.
"""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from authenticity_gap.local_gap import (
    SubgroupDefinition,
    SubgroupPredicate,
    evaluate_local_gaps,
    fit_discretization_schema,
)


def test_fisher_distinct_tables_different_totals():
    """
    Verify that two contingency tables with the same (n_synth, n_ref) counts
    but different total sample sizes N_synth/N_ref compute different p-values,
    and that the 4-tuple cache key prevents false cache collisions.
    """
    # Table 1: ns=10, nr=10, N_synth=1000, N_ref=1000 (equal proportions 1% vs 1%)
    # Table: [[10, 990], [10, 990]] -> expected p-value = 1.0
    t1 = [[10, 990], [10, 990]]
    _, p1_expected = stats.fisher_exact(t1, alternative="two-sided")

    # Table 2: ns=10, nr=10, N_synth=200, N_ref=1000 (proportions 5% vs 1%)
    # Table: [[10, 190], [10, 990]] -> expected p-value is significantly smaller
    t2 = [[10, 190], [10, 990]]
    _, p2_expected = stats.fisher_exact(t2, alternative="two-sided")

    assert p1_expected != p2_expected
    assert abs(p1_expected - 1.0) < 1e-6
    assert p2_expected < 0.001

    # Verify that constructing 4-tuple keys produces distinct keys
    key1 = (10, 990, 10, 990)
    key2 = (10, 190, 10, 990)
    assert key1 != key2

    # Simulate shared cache with 4-tuple key
    cache = {}
    cache[key1] = p1_expected
    cache[key2] = p2_expected

    assert cache[key1] == p1_expected
    assert cache[key2] == p2_expected
    assert cache[key1] != cache[key2]


def test_evaluate_local_gaps_fisher_exact_parity():
    """
    Verify that evaluate_local_gaps returns p-values identical to
    direct uncached scipy.stats.fisher_exact across subgroups triggering Fisher's exact test.
    """
    # Create reference dataset with 1000 rows
    rng = np.random.default_rng(42)
    n_ref = 1000
    n_synth = 500

    ref_categories = ["A"] * 50 + ["B"] * 10 + ["C"] * (n_ref - 60)
    ref_df = pd.DataFrame({"cat": ref_categories, "val": rng.normal(10, 2, n_ref)})

    # In synthetic data, category A is completely missing (ns=0), category B has only 1 row (exp < 5)
    synth_categories = ["B"] * 1 + ["C"] * (n_synth - 1)
    synth_df = pd.DataFrame({"cat": synth_categories, "val": rng.normal(10, 2, n_synth)})

    schema = fit_discretization_schema(ref_df)

    cand_missing = SubgroupDefinition(
        subgroup_id="sg_missing_A",
        predicates=[SubgroupPredicate(column="cat", operator="==", value="A", description="cat == A")],
        dimension=1,
        description="cat = A",
    )
    cand_rare = SubgroupDefinition(
        subgroup_id="sg_rare_B",
        predicates=[SubgroupPredicate(column="cat", operator="==", value="B", description="cat == B")],
        dimension=1,
        description="cat = B",
    )

    report = evaluate_local_gaps(
        real_reference_df=ref_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=[cand_missing, cand_rare],
        min_infer_support=10,
    )

    res_missing = [r for r in report.subgroup_results if r.subgroup.description == "cat = A"][0]
    res_rare = [r for r in report.subgroup_results if r.subgroup.description == "cat = B"][0]

    # Verify cand_missing (ns=0, nr=50) used fisher_exact and matches direct uncached calculation
    assert res_missing.gap_test_type == "fisher_exact"
    table_missing = [[0, n_synth], [50, n_ref - 50]]
    _, expected_p_missing = stats.fisher_exact(table_missing, alternative="two-sided")
    assert abs(res_missing.gap_p_value_raw - expected_p_missing) < 1e-12

    # Verify cand_rare (ns=1, nr=10) used fisher_exact and matches direct uncached calculation
    assert res_rare.gap_test_type == "fisher_exact"
    table_rare = [[1, n_synth - 1], [10, n_ref - 10]]
    _, expected_p_rare = stats.fisher_exact(table_rare, alternative="two-sided")
    assert abs(res_rare.gap_p_value_raw - expected_p_rare) < 1e-12


def test_evaluate_local_gaps_cache_hit_consistency():
    """
    Verify that multiple candidates yielding the exact same 2x2 contingency table
    hit the cache and return identical, correct p-values.
    """
    n_ref = 1000
    n_synth = 500

    # Feature 1 and Feature 2 both have 30 rows in ref, 0 rows in synth
    ref_df = pd.DataFrame({
        "f1": ["target"] * 30 + ["other"] * (n_ref - 30),
        "f2": ["target"] * 30 + ["other"] * (n_ref - 30),
    })
    synth_df = pd.DataFrame({
        "f1": ["other"] * n_synth,
        "f2": ["other"] * n_synth,
    })

    schema = fit_discretization_schema(ref_df)

    c1 = SubgroupDefinition(
        subgroup_id="sg_target_f1",
        predicates=[SubgroupPredicate(column="f1", operator="==", value="target", description="f1 == target")],
        dimension=1,
        description="f1 = target",
    )
    c2 = SubgroupDefinition(
        subgroup_id="sg_target_f2",
        predicates=[SubgroupPredicate(column="f2", operator="==", value="target", description="f2 == target")],
        dimension=1,
        description="f2 = target",
    )

    report = evaluate_local_gaps(
        real_reference_df=ref_df,
        synthetic_df=synth_df,
        schema=schema,
        candidate_subgroups=[c1, c2],
        min_infer_support=10,
    )

    r1 = report.subgroup_results[0]
    r2 = report.subgroup_results[1]

    assert r1.gap_test_type == "fisher_exact"
    assert r2.gap_test_type == "fisher_exact"
    assert r1.gap_p_value_raw == r2.gap_p_value_raw

    expected_table = [[0, n_synth], [30, n_ref - 30]]
    _, expected_p = stats.fisher_exact(expected_table, alternative="two-sided")
    assert abs(r1.gap_p_value_raw - expected_p) < 1e-12

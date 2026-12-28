"""
Regression tests for defects caught and repaired during Phase 10–12:
1. evaluator.py: notable_degradation_count must match CI-supported 'Performance decline observed'
   status and NOT count exploratory CI-spanning subgroups (keeps summary consistent with rows).
2. routes.py: cached_reference_path branch must import pathlib.Path (no NameError -> clean 400).
3. local_gap.py: format_subgroup_plain_name must NOT leak Bank Marketing '$74'/'$451'/'$1,428'
   dollar literals onto unrelated datasets that have a 'balance' column.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from authenticity_gap.local_gap import format_subgroup_plain_name
from authenticity_gap.module4.contracts import (
    EvaluationTaskConfig,
    SubgroupCondition,
    SubgroupDefinition,
)
from authenticity_gap.module4.evaluator import Module4Evaluator
from authenticity_gap.web.app import create_app


def test_routes_cached_reference_path_no_nameerror(tmp_path):
    """POST /api/audit/upload with invalid cached_reference_path must return 400, not NameError."""
    app = create_app({"HISTORY_DIR": str(tmp_path / "hist"), "TESTING": True})
    client = app.test_client()
    import io

    resp = client.post(
        "/api/audit/upload",
        data={
            "synth_file": (io.BytesIO(b"a,b\n1,2\n3,4\n"), "synth.csv"),
            "cached_reference_path": str(tmp_path / "nonexistent.csv"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    assert "NameError" not in resp.get_data(as_text=True)


def test_format_subgroup_plain_name_no_bank_balance_leak_on_other_bounds():
    """Non-Bank balance bin intervals must NOT emit hardcoded Bank '$74'/'$451'/'$1,428' prose."""
    name, cond, _ = format_subgroup_plain_name("balance = (-inf, 12.5]", [])
    assert "$74" not in cond
    assert "$1,428" not in cond
    assert "$451" not in cond
    assert "12.5" in cond

    # Exact Bank Marketing literal still keeps friendly label
    name_bank, cond_bank, _ = format_subgroup_plain_name("balance = (74.0, 451.0]", [])
    assert "$74" in cond_bank and "$451" in cond_bank
    assert "Modest" in name_bank


def test_evaluator_notable_degradation_count_matches_ci_supported_status():
    """
    impact_summary.groups_with_notable_degradation must equal the count of subgroup rows
    with evidence_status == 'Performance decline observed', and exploratory CI-spanning
    rows must be counted separately in groups_with_exploratory_concern.
    """
    rng = np.random.default_rng(7)
    n = 400
    df_real = pd.DataFrame({
        "x1": rng.normal(size=n),
        "x2": rng.normal(size=n),
        "grp": np.where(rng.random(n) < 0.4, "A", "B"),
    })
    df_real["y"] = ((df_real["x1"] + 0.8 * df_real["x2"]) > 0).astype(int)
    df_synth = df_real.sample(frac=1.0, random_state=11).reset_index(drop=True)

    sg_a = SubgroupDefinition(
        gap_id="sg_a",
        name="Group A",
        description="grp == A",
        conditions=[SubgroupCondition(field="grp", operator="==", value="A")],
    )
    sg_b = SubgroupDefinition(
        gap_id="sg_b",
        name="Group B",
        description="grp == B",
        conditions=[SubgroupCondition(field="grp", operator="==", value="B")],
    )
    cfg = EvaluationTaskConfig(
        dataset_name="phase10_summary_consistency",
        target_column="y",
        positive_label=1,
        classifier_family="LogisticRegression",
        test_size=0.35,
        random_state=42,
        subgroups=[sg_a, sg_b],
    )
    res = Module4Evaluator(cfg).evaluate(df_real, df_synth)
    expected_confirmed = sum(
        1 for r in res.subgroup_results if r.evidence_status == "Performance decline observed"
    )
    expected_exploratory = sum(
        1
        for r in res.subgroup_results
        if r.evidence_status == "Exploratory subgroup concern (CI spans zero)"
    )
    assert res.impact_summary["groups_with_notable_degradation"] == expected_confirmed
    assert res.impact_summary["show_notable_f1_degradation"] == expected_confirmed
    assert res.impact_summary["groups_with_exploratory_concern"] == expected_exploratory

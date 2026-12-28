"""End-to-end audit analysis test script for Modules 1, 2, and 3."""
import requests
import json
import sys

BASE_URL = "http://127.0.0.1:5005"

def run_tests():
    print("=================================================================")
    print("TESTING MODULES 1-3 END-TO-END EXECUTION")
    print("=================================================================")

    # 1. Check sessions
    r = requests.get(f"{BASE_URL}/api/audit/sessions")
    assert r.status_code == 200, f"History fetch failed: {r.status_code}"
    history = r.json()
    sessions = history.get("sessions", [])
    print(f"Found {len(sessions)} sessions in history.")
    
    # Upload a rich realistic test dataset
    print("Uploading a dedicated multi-feature dataset with target column...")
    import numpy as np
    import pandas as pd
    import io

    np.random.seed(42)
    n = 150
    # Reference dataset
    age_ref = np.random.randint(20, 65, size=n)
    income_ref = np.random.normal(60000, 15000, size=n).round(0)
    dept_ref = np.random.choice(["Engineering", "Sales", "Marketing", "HR"], size=n, p=[0.4, 0.3, 0.2, 0.1])
    outcome_ref = (0.00005 * income_ref + 0.02 * age_ref + np.random.normal(0, 1, size=n) > 4.0).astype(int)
    ref_df = pd.DataFrame({"age": age_ref, "income": income_ref, "dept": dept_ref, "outcome": outcome_ref})

    # Synthetic dataset with a localized reality gap in dept=='Engineering' & age > 45
    age_syn = np.random.randint(20, 65, size=n)
    income_syn = np.random.normal(61000, 16000, size=n).round(0)
    dept_syn = np.random.choice(["Engineering", "Sales", "Marketing", "HR"], size=n, p=[0.4, 0.3, 0.2, 0.1])
    # Knockout: under-represent older engineers in synthetic
    mask = (dept_syn == "Engineering") & (age_syn > 45)
    dept_syn[mask] = "Sales"
    outcome_syn = (0.00005 * income_syn + 0.02 * age_syn + np.random.normal(0, 1, size=n) > 4.0).astype(int)
    syn_df = pd.DataFrame({"age": age_syn, "income": income_syn, "dept": dept_syn, "outcome": outcome_syn})

    csv_ref = ref_df.to_csv(index=False)
    csv_syn = syn_df.to_csv(index=False)

    files = {
        "real_file": ("ref_rich.csv", csv_ref.encode("utf-8"), "text/csv"),
        "synth_file": ("syn_rich.csv", csv_syn.encode("utf-8"), "text/csv"),
    }
    res = requests.post(f"{BASE_URL}/api/audit/upload", files=files, data={"session_name": "Multi-Feature Audit Test"})
    assert res.status_code in (200, 201), f"Upload failed: {res.text}"
    target_sid = res.json()["session_id"]
    print(f"Created dedicated session: {target_sid}")

    print(f"Testing execution on session: {target_sid}")

    # 2. Run Audit Analysis
    payload = {
        "session_id": target_sid,
        "max_dimension": 2,
        "min_support": 5,
        "equivalence_delta": 0.015,
        "target_column": "outcome"
    }
    r = requests.post(f"{BASE_URL}/api/audit/run", json=payload)
    assert r.status_code == 200, f"Run audit failed: {r.status_code} - {r.text}"
    run_res = r.json()
    print(f"Audit run result: status={run_res.get('status')}")
    assert run_res.get("status") in ("success", "completed"), f"Unexpected run status: {run_res}"

    # 3. Verify Module 1: Global Fidelity
    r = requests.get(f"{BASE_URL}/api/global-fidelity/summary?session_id={target_sid}")
    assert r.status_code == 200, f"Global fidelity failed: {r.status_code}"
    fid_res = r.json()
    print("Module 1 (Global Fidelity):")
    print(f"  - Mean Categorical TVD: {fid_res.get('mean_categorical_tvd')}")
    print(f"  - Numerical Metrics count: {len(fid_res.get('numerical_metrics', []))}")
    print(f"  - Association Metrics count: {len(fid_res.get('association_metrics', []))}")
    assert len(fid_res.get('numerical_metrics', [])) > 0, "No numerical metrics returned!"

    # 4. Verify Module 2: Local Reality Coverage
    r = requests.get(f"{BASE_URL}/api/local-gaps?session_id={target_sid}&page=1&page_size=10")
    assert r.status_code == 200, f"Local gaps failed: {r.status_code}"
    gaps_res = r.json()
    items = gaps_res.get("items", [])
    total_gaps = gaps_res.get("total", 0)
    print("Module 2 (Local Reality Coverage):")
    print(f"  - Total Mined Subgroups: {total_gaps}")
    print(f"  - Returned Items count: {len(items)}")
    if items:
        first_gap = items[0]
        print(f"  - Sample Gap ID: {first_gap.get('id')}")
        print(f"  - Dimension: {first_gap.get('dimension')}D")
        print(f"  - Reference Count: {first_gap.get('reference_count')}")
        print(f"  - Synthetic Count: {first_gap.get('synthetic_count')}")
        print(f"  - Absolute Difference: {first_gap.get('absolute_difference')}")

    # 5. Verify Module 3: Authenticity Gap Quantification & Inference
    if items:
        first_id = items[0].get("id")
        r = requests.get(f"{BASE_URL}/api/local-gaps/{first_id}?session_id={target_sid}")
        assert r.status_code == 200, f"Gap detail failed: {r.status_code}"
        gap_detail = r.json()
        print("Module 3 (Statistical Quantification & Inference):")
        print(f"  - Raw p-value (Fisher/Score): {gap_detail.get('gap_p_value_raw')}")
        print(f"  - FDR Adjusted p-value (BH): {gap_detail.get('gap_p_value_adjusted_bh')}")
        print(f"  - BY Adjusted p-value (Sensitivity): {gap_detail.get('gap_p_value_adjusted_by')}")
        print(f"  - TOST Equivalence Rejected: {gap_detail.get('tost_hypothesis_rejected')}")
        print(f"  - TOST Adjusted p-value: {gap_detail.get('tost_p_value_adjusted_bh')}")
        print(f"  - Newcombe 95% CI: {gap_detail.get('ci_absolute_difference_95')}")
        print(f"  - Wilson Ref CI: {gap_detail.get('ci_reference_prevalence')}")
        print(f"  - Wilson Synth CI: {gap_detail.get('ci_synthetic_prevalence')}")
        print(f"  - Relative Representation Ratio: {gap_detail.get('relative_representation_ratio')}")
        print(f"  - Classification Status: {gap_detail.get('status')}")
        assert gap_detail.get("gap_p_value_raw") is not None, "Raw p-value missing!"
        assert gap_detail.get("gap_p_value_adjusted_bh") is not None, "BH FDR p-value missing!"
        assert gap_detail.get("ci_absolute_difference_95") is not None, "Newcombe 95% CI missing!"
        assert "composite_gap_score" not in gap_detail, "Composite score manufactured in violation of methodology!"
        print("  - Strict Zero-Composite-Score Policy verified (no scalar aggregation).")

    # Downstream Utility
    r = requests.get(f"{BASE_URL}/api/controlled-experiments/utility?session_id={target_sid}")
    assert r.status_code == 200, f"Utility failed: {r.status_code}"
    util_res = r.json()
    print("Downstream Predictive Utility (TSTR vs TRTR):")
    print(f"  - Target column: {util_res.get('target_column')}")
    print(f"  - TRTR baseline: {util_res.get('trtr_baseline')}")
    print(f"  - TSTR synthetic: {util_res.get('tstr_synthetic')}")

    print("=================================================================")
    print("ALL MODULES 1-3 END-TO-END AUDIT TESTS PASSED SUCCESSFULLY!")
    print("=================================================================")

if __name__ == "__main__":
    run_tests()

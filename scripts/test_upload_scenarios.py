import requests
import json
import os

BASE_URL = "http://127.0.0.1:5005"
TEST_DIR = r"C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer\data\test_uploads"

def test_scenario(name, real_file, synth_file):
    print(f"\n========================================================")
    print(f"TEST SCENARIO: {name}")
    print(f"Files: {os.path.basename(real_file)} + {os.path.basename(synth_file)}")
    print(f"========================================================")
    
    url = f"{BASE_URL}/api/audit/upload"
    with open(real_file, "rb") as rf, open(synth_file, "rb") as sf:
        files = {
            "real_file": (os.path.basename(real_file), rf),
            "synth_file": (os.path.basename(synth_file), sf)
        }
        data = {
            "domain": "Banking",
            "audit_name": f"Test-{name}"
        }
        resp = requests.post(url, files=files, data=data)
    
    print(f"HTTP Status: {resp.status_code}")
    if resp.status_code not in (200, 201):
        print(f"Error Response: {resp.text}")
        return False, None
    
    res = resp.json()
    rep = res.get("validation_report", {})
    
    # 1. Q1: Dataset Summary & Status
    real_prof = res.get("real_profile", {})
    synth_prof = res.get("synth_profile", {})
    print(f"Q1 [Loaded]: Real rows={real_prof.get('row_count')}, cols={real_prof.get('column_count')} | Synth rows={synth_prof.get('row_count')}, cols={synth_prof.get('column_count')}")
    
    # 2. Q2: The 4 Validation Tiers
    tiers = rep.get("tier_statuses", {})
    print(f"Q2 [Tiers]:")
    print(f"  - Tier 1 Readable: {tiers.get('tier1_readable', {}).get('status')}")
    print(f"  - Tier 2 Alignable: {tiers.get('tier2_alignable', {}).get('status')}")
    print(f"  - Tier 3 Comparable: {tiers.get('tier3_comparable', {}).get('status')}")
    print(f"  - Tier 4 Eligible: {tiers.get('tier4_eligible', {}).get('status')}")
    
    # 3. Q3: Findings & Overall Summary
    summary = rep.get("overall_summary", {})
    counts = rep.get("finding_counts", {})
    print(f"Q3 [Summary]: Headline: '{summary.get('headline')}'")
    print(f"     Status Label: '{summary.get('status_label')}' | Detail: '{summary.get('detail')}'")
    print(f"     Counts: Blockers={counts.get('hard_blocker', 0)}, Warnings={counts.get('warning', 0)}, Info={counts.get('informational', 0)}")
    
    findings = rep.get("findings", [])
    print(f"     Findings Count: {len(findings)}")
    for i, f in enumerate(findings[:3]):
        print(f"       Finding {i+1}: Case {f.get('case_number')} | Title: '{str(f.get('plain_title')).encode('ascii', 'replace').decode('ascii')}' | Action: '{f.get('action_state')}'")
        print(f"         Observed: {str(f.get('what_observed')).encode('ascii', 'replace').decode('ascii')}")
        print(f"         Why matters: {str(f.get('why_it_matters')).encode('ascii', 'replace').decode('ascii')}")
        print(f"         Recommended: {str(f.get('recommended_action')).encode('ascii', 'replace').decode('ascii')}")
    
    # 4. Q6: Blocker enforcement
    val_status = rep.get("validation_status")
    print(f"Q6 [Progression]: Validation status: '{val_status}' | Can safely proceed? {val_status != 'blocked' and counts.get('hard_blocker', 0) == 0}")
    
    # 5. Overlap diagnostic
    overlap = rep.get("record_overlap", {})
    print(f"Overlap Diagnostic: {overlap.get('exact_matches_count', 0)} exact matches ({overlap.get('real_percentage', 0)}% of reference)")
    
    return True, res

def run_all_scenarios():
    scenarios = [
        ("Valid CSV Pair", os.path.join(TEST_DIR, "real_valid.csv"), os.path.join(TEST_DIR, "synth_valid.csv")),
        ("Legacy .xls Real + Synthetic CSV", os.path.join(TEST_DIR, "real_legacy.xls"), os.path.join(TEST_DIR, "synth_valid.csv")),
        ("Excel .xlsx Pair", os.path.join(TEST_DIR, "real_valid.xlsx"), os.path.join(TEST_DIR, "synth_valid.xlsx")),
        ("Harmonization Needed (Name diff + Type mismatch)", os.path.join(TEST_DIR, "real_valid.csv"), os.path.join(TEST_DIR, "synth_harm_needed.csv")),
        ("Target Cardinality Mismatch", os.path.join(TEST_DIR, "real_valid.csv"), os.path.join(TEST_DIR, "synth_target_extra.csv")),
        ("Blocking Zero Common Columns", os.path.join(TEST_DIR, "real_valid.csv"), os.path.join(TEST_DIR, "synth_zero_shared.csv")),
    ]
    
    all_passed = True
    for name, rf, sf in scenarios:
        ok, res = test_scenario(name, rf, sf)
        if not ok:
            all_passed = False
            
    print("\n========================================================")
    print(f"ALL SCENARIOS TESTED: {'PASSED' if all_passed else 'FAILED'}")
    print("========================================================")

if __name__ == "__main__":
    run_all_scenarios()

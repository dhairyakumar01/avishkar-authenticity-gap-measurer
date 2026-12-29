"""
Unit, integration, and regression tests for Avishkar Flask REST API endpoints.
Verifies clean initial state, benchmark isolation, audit lifecycle, and multi-session security.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import pytest
import pandas as pd
import numpy as np

from authenticity_gap.web.app import create_app
from authenticity_gap.web import services


@pytest.fixture
def client():
    """Create test client for Flask application and ensure fresh clean initial workspace."""
    app = create_app({"TESTING": True})
    # Reset active session to clean initial state before each test
    services.set_active_session_id(None)
    with app.test_client() as client:
        yield client
    # Clean up after test
    services.set_active_session_id(None)


# =============================================================================
# REGRESSION TEST 1: Fresh Visit Clean Initial State
# =============================================================================
def test_regression_1_fresh_visit_clean_initial_state(client):
    """
    Test 1: Fresh visit does NOT display benchmark KPI values as custom-audit results.
    - active_session_id is None
    - overview KPIs has_active_audit is False and all counts are 0
    - dataset provenance indicates no active dataset loaded
    - local gaps returns empty data array
    """
    # 1. Sessions catalog has active_session_id == None
    resp_sess = client.get("/api/audit/sessions")
    assert resp_sess.status_code == 200
    assert resp_sess.get_json()["active_session_id"] is None

    # 2. Overview KPIs do NOT leak benchmark numbers (2267, 11, 96, 393)
    resp_kpis = client.get("/api/overview/kpis")
    assert resp_kpis.status_code == 200
    kpis = resp_kpis.get_json()
    assert kpis["has_active_audit"] is False
    assert kpis["total_candidates"] == 0
    assert kpis["missing_count"] == 0
    assert kpis["underrepresented_count"] == 0
    assert kpis["equivalence_count"] == 0

    # 3. Provenance has no active dataset
    resp_prov = client.get("/api/dataset/provenance")
    assert resp_prov.status_code == 200
    prov = resp_prov.get_json()
    assert prov["has_data"] is False
    assert prov["is_benchmark"] is False
    assert prov["train_rows"] == 0

    # 4. Local gaps table returns empty
    resp_gaps = client.get("/api/local-gaps")
    assert resp_gaps.status_code == 200
    gaps = resp_gaps.get_json()
    assert gaps["has_active_audit"] is False
    assert gaps["total"] == 0
    assert gaps["data"] == []


# =============================================================================
# REGRESSION TEST 2: Benchmark Appears Only After Explicit Selection
# =============================================================================
def test_regression_2_benchmark_only_after_explicit_selection(client):
    """
    Test 2: The Bank Marketing benchmark appears only after explicit selection.
    Resetting via /api/audit/reset returns to clean initial state.
    """
    # Initially clean
    resp_init = client.get("/api/overview/kpis")
    assert resp_init.get_json()["has_active_audit"] is False

    # Explicitly switch to benchmark
    resp_sw = client.post("/api/audit/switch/benchmark")
    assert resp_sw.status_code == 200
    assert resp_sw.get_json()["active_session_id"] == "benchmark"

    # Now overview returns benchmark numbers
    resp_kpi_bench = client.get("/api/overview/kpis")
    bench_kpis = resp_kpi_bench.get_json()
    assert bench_kpis["has_active_audit"] is True
    assert bench_kpis["total_candidates"] == 2267
    assert bench_kpis["missing_count"] == 11
    assert bench_kpis["underrepresented_count"] == 96
    assert bench_kpis["equivalence_count"] == 393

    # Reset workspace explicitly
    resp_rst = client.post("/api/audit/reset")
    assert resp_rst.status_code == 200
    assert resp_rst.get_json()["active_session_id"] is None

    # Overview returns to clean state
    resp_post_reset = client.get("/api/overview/kpis")
    assert resp_post_reset.get_json()["has_active_audit"] is False
    assert resp_post_reset.get_json()["total_candidates"] == 0


# =============================================================================
# REGRESSION TEST 3: Uploading Files Does Not Display Completed Audit Metrics
# =============================================================================
def test_regression_3_uploading_files_does_not_display_completed_audit(client):
    """
    Test 3: Uploading files validates schemas, but does NOT display completed-audit metrics
    or set active session to completed before the scientific engine runs.
    """
    df_ref = pd.DataFrame({"age": [25, 40, 60], "job": ["tech", "mgmt", "retired"]})
    df_syn = pd.DataFrame({"age": [26, 41, 62], "job": ["tech", "mgmt", "retired"]})

    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_ref.to_csv(index=False).encode("utf-8")), "real.csv"),
            "synth_file": (io.BytesIO(df_syn.to_csv(index=False).encode("utf-8")), "synth.csv"),
            "audit_name": "Pending Audit",
        },
        content_type="multipart/form-data",
    )
    assert resp_up.status_code == 201
    ingest = resp_up.get_json()
    assert ingest["status"] == "validated"
    assert ingest["lifecycle_state"] == "VALIDATED"
    sid = ingest["session_id"]

    # Active session is still None (uploading alone is NOT a completed audit)
    resp_sess = client.get("/api/audit/sessions")
    assert resp_sess.get_json()["active_session_id"] is None

    # Querying the uploaded session's KPIs shows total_candidates = 0 (not completed)
    resp_kpis = client.get(f"/api/overview/kpis?session_id={sid}")
    assert resp_kpis.get_json()["has_active_audit"] is False
    assert resp_kpis.get_json()["total_candidates"] == 0


# =============================================================================
# REGRESSION TEST 4: Invalid Uploads Do Not Trigger A Successful Audit State
# =============================================================================
def test_regression_4_invalid_uploads_rejected_defensively(client):
    """
    Test 4: Invalid uploads (incompatible schema, empty files, bad extensions)
    fail defensively or flag incompatible schema and cannot trigger a successful-audit state.
    """
    # 1. Empty file content returns 400
    resp_empty = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(b""), "empty.csv"),
            "synth_file": (io.BytesIO(b"a,b\n1,2"), "synth.csv"),
        },
        content_type="multipart/form-data",
    )
    assert resp_empty.status_code == 400
    assert "empty" in resp_empty.get_json()["message"].lower()

    # 2. Unsupported file extension returns 400
    resp_ext = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(b"a,b\n1,2"), "real.bad_ext"),
            "synth_file": (io.BytesIO(b"a,b\n1,2"), "synth.csv"),
        },
        content_type="multipart/form-data",
    )
    assert resp_ext.status_code == 400
    assert "unsupported" in resp_ext.get_json()["message"].lower()

    # 3. Disjoint schemas (zero shared columns) flag incompatible schema and fail execution
    df_a = pd.DataFrame({"col_alpha": [1, 2, 3]})
    df_b = pd.DataFrame({"col_beta": [4, 5, 6]})
    resp_disjoint = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_a.to_csv(index=False).encode("utf-8")), "a.csv"),
            "synth_file": (io.BytesIO(df_b.to_csv(index=False).encode("utf-8")), "b.csv"),
        },
        content_type="multipart/form-data",
    )
    assert resp_disjoint.status_code == 201
    disjoint_data = resp_disjoint.get_json()
    assert disjoint_data["compatibility"]["is_compatible"] is False
    sid = disjoint_data["session_id"]

    # Running on incompatible schema fails with HTTP 400 (WF-D11) and never enters completed state
    resp_run = client.post("/api/audit/run", json={"session_id": sid})
    assert resp_run.status_code == 400
    assert "zero common features" in resp_run.get_json()["message"].lower() or "incompatible" in resp_run.get_json()["message"].lower()

    # Session is marked FAILED, not COMPLETED
    session_obj = services.get_session(sid)
    assert session_obj["lifecycle_state"] == "FAILED"
    assert session_obj["status"] == "failed"

    # Workspace remains clean and does not trigger successful audit
    assert client.get("/api/overview/kpis").get_json()["has_active_audit"] is False


# =============================================================================
# REGRESSION TEST 5: Successful Custom Audit Displays Own Calculated Values
# =============================================================================
def test_regression_5_successful_custom_audit_displays_own_values(client):
    """
    Test 5: A successful custom audit calculates its own distinct findings
    from the uploaded datasets and sets the session active upon completion.
    """
    np.random.seed(123)
    n = 100
    df_real = pd.DataFrame({
        "tier": np.random.choice(["Gold", "Silver", "Bronze"], size=n),
        "score": np.random.randint(10, 90, size=n),
        "approved": np.random.choice([0, 1], size=n, p=[0.6, 0.4]),
    })
    df_synth = df_real.copy()
    # Introduce defect: drop Bronze tier completely
    df_synth = df_synth[df_synth["tier"] != "Bronze"]

    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_real.to_csv(index=False).encode("utf-8")), "tier_real.csv"),
            "synth_file": (io.BytesIO(df_synth.to_csv(index=False).encode("utf-8")), "tier_synth.csv"),
            "audit_name": "Tier Authenticity Audit",
            "is_holdout_established": "true",
        },
        content_type="multipart/form-data",
    )
    assert resp_up.status_code == 201
    sid = resp_up.get_json()["session_id"]

    # Run analysis
    resp_run = client.post(
        "/api/audit/run",
        json={
            "session_id": sid,
            "max_dimension": 2,
            "min_support": 5,
            "equivalence_delta": 0.05,
            "target_column": "approved",
        },
    )
    assert resp_run.status_code == 200
    run_res = resp_run.get_json()
    assert run_res["status"] == "completed"
    kpis = run_res["kpis"]

    # Ensure custom KPIs differ completely from Bank Marketing benchmark (2267)
    assert kpis["total_candidates"] != 2267
    assert kpis["total_candidates"] > 0
    assert kpis["session_id"] == sid

    # Active session is now automatically activated for this completed audit
    resp_active = client.get("/api/audit/sessions")
    assert resp_active.get_json()["active_session_id"] == sid

    # Default overview endpoint returns these custom KPIs
    resp_overview = client.get("/api/overview/kpis")
    assert resp_overview.get_json()["total_candidates"] == kpis["total_candidates"]
    assert resp_overview.get_json()["session_name"] == "Tier Authenticity Audit"


# =============================================================================
# REGRESSION TEST 6: Second Audit Does Not Leak First Audit Results
# =============================================================================
def test_regression_6_second_audit_does_not_leak_first_audit(client):
    """
    Test 6: Starting a second audit cannot display the first audit's results.
    Each session retains strictly isolated datasets, candidate conjunctions, and metrics.
    """
    # Audit 1: 3-column dataset
    df1 = pd.DataFrame({"col_x": ["A", "B"] * 40, "val_1": np.random.randint(1, 10, 80)})
    resp_up1 = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df1.to_csv(index=False).encode("utf-8")), "audit1_real.csv"),
            "synth_file": (io.BytesIO(df1.to_csv(index=False).encode("utf-8")), "audit1_synth.csv"),
            "audit_name": "Audit Alpha",
        },
        content_type="multipart/form-data",
    )
    sid1 = resp_up1.get_json()["session_id"]
    client.post("/api/audit/run", json={"session_id": sid1, "min_support": 5})

    kpis_1 = client.get(f"/api/overview/kpis?session_id={sid1}").get_json()

    # Audit 2: Completely different dataset structure
    df2 = pd.DataFrame({
        "dept": ["Finance", "Legal", "Ops", "Security"] * 30,
        "region": ["East", "West", "North"] * 40,
        "risk_score": np.random.randint(100, 500, 120),
    })
    resp_up2 = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df2.to_csv(index=False).encode("utf-8")), "audit2_real.csv"),
            "synth_file": (io.BytesIO(df2.to_csv(index=False).encode("utf-8")), "audit2_synth.csv"),
            "audit_name": "Audit Beta",
        },
        content_type="multipart/form-data",
    )
    sid2 = resp_up2.get_json()["session_id"]
    client.post("/api/audit/run", json={"session_id": sid2, "min_support": 5})

    kpis_2 = client.get(f"/api/overview/kpis?session_id={sid2}").get_json()

    # Verify no leak between Audit 1 and Audit 2
    assert sid1 != sid2
    assert kpis_1["session_name"] == "Audit Alpha"
    assert kpis_2["session_name"] == "Audit Beta"
    assert kpis_1["total_candidates"] != kpis_2["total_candidates"]

    # Local gaps for Audit 2 only contains Audit 2 features
    resp_gaps2 = client.get(f"/api/local-gaps?session_id={sid2}")
    descriptions2 = [x["description"] for x in resp_gaps2.get_json()["data"]]
    assert any("dept" in d or "region" in d for d in descriptions2)
    assert not any("col_x" in d for d in descriptions2)


# =============================================================================
# REGRESSION TEST 7: Failed Audit Does Not Fall Back To Benchmark
# =============================================================================
def test_regression_7_failed_audit_does_not_fall_back_to_benchmark(client):
    """
    Test 7: A failed audit does not fall back to benchmark values.
    Returns 500 error, marks lifecycle_state as FAILED, and keeps overview empty.
    """
    # Create upload session with mock datasets
    df = pd.DataFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})
    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df.to_csv(index=False).encode("utf-8")), "fail_real.csv"),
            "synth_file": (io.BytesIO(df.to_csv(index=False).encode("utf-8")), "fail_synth.csv"),
            "audit_name": "Doomed Audit",
        },
        content_type="multipart/form-data",
    )
    sid = resp_up.get_json()["session_id"]

    # Purposely corrupt session data (incl. disk path & harmonized copy) to trigger real execution exception
    services._AUDIT_SESSIONS[sid]["real_df"] = None
    services._AUDIT_SESSIONS[sid]["real_csv_path"] = None
    services._AUDIT_SESSIONS[sid]["harmonized_real_df"] = None
    services._AUDIT_SESSIONS[sid]["harmonized_real_csv_path"] = None

    resp_run = client.post("/api/audit/run", json={"session_id": sid})
    assert resp_run.status_code == 500
    assert resp_run.get_json()["error"] is True

    # Check session status is failed
    session_obj = services.get_session(sid)
    assert session_obj["lifecycle_state"] == "FAILED"
    assert session_obj["status"] == "failed"

    # Default overview does NOT fall back to benchmark 2267
    resp_kpi = client.get("/api/overview/kpis")
    assert resp_kpi.get_json()["has_active_audit"] is False
    assert resp_kpi.get_json()["total_candidates"] == 0


# =============================================================================
# REGRESSION TEST 8: Session Switching, Filters, and Reports Isolation
# =============================================================================
def test_regression_8_session_switching_and_reports_isolation(client):
    """
    Test 8: Session switching, filters, and report downloads remain associated with the correct audit.
    """
    # 1. Switch to benchmark
    client.post("/api/audit/switch/benchmark")
    resp_bench_dl = client.get("/api/reports/download/local_gap_primary_report.json")
    assert resp_bench_dl.status_code == 200
    assert resp_bench_dl.mimetype == "application/json"

    # 2. Reset workspace
    client.post("/api/audit/reset")
    # Downloading without active session fails with 404
    resp_empty_dl = client.get("/api/reports/download/local_gap_primary_report.json")
    assert resp_empty_dl.status_code == 404

    # 3. Explicit session_id parameter works independently of active session
    resp_param_dl = client.get("/api/reports/download/local_gap_primary_report.json?session_id=benchmark")
    assert resp_param_dl.status_code == 200


# =============================================================================
# REGRESSION TEST 9: Existing Benchmark Scientific Modules Pass
# =============================================================================
def test_regression_9_benchmark_scientific_outputs_integrity(client):
    """
    Test 9: Verify that when explicitly selected, Bank Marketing benchmark outputs
    accurately reflect established statistical properties (Wilson/Newcombe TOST, BH FDR).
    """
    client.post("/api/audit/switch/benchmark")

    # Local gaps table returns expected benchmark distribution
    resp_missing = client.get("/api/local-gaps?status=statistically_supported_missing")
    assert resp_missing.status_code == 200
    assert resp_missing.get_json()["total"] == 11

    resp_equiv = client.get("/api/local-gaps?status=statistically_supported_equivalence")
    assert resp_equiv.status_code == 200
    assert resp_equiv.get_json()["total"] == 393

    # Controlled knockouts
    resp_ko = client.get("/api/controlled-experiments/knockouts")
    assert resp_ko.status_code == 200
    ko = resp_ko.get_json()
    assert "defect_a_small_2d" in ko
    assert "defect_b_large_1d" in ko
    assert ko["defect_a_small_2d"]["knockout"]["status"] == "statistically_supported_missing"

    # Global Fidelity
    resp_fid = client.get("/api/global-fidelity/summary")
    assert resp_fid.status_code == 200
    fid = resp_fid.get_json()
    assert fid["mean_categorical_tvd"] > 0.0
    assert len(fid["numerical_metrics"]) > 0


# =============================================================================
# REGRESSION TEST 10: Audit Persistence Across Server Restart
# =============================================================================
def test_regression_10_audit_persistence_across_server_restart(client):
    """
    Test 10: Verify that an ingested and evaluated audit session is persisted to disk
    and can be fully reopened after server restart with all reports and statistics intact.
    """
    # 1. Create and ingest small synthetic + real pair
    np.random.seed(42)
    n = 60
    real_csv = "age,job,y\n" + "\n".join([f"{30 + i % 15},{'admin' if i % 2 == 0 else 'services'},{'yes' if i % 3 == 0 else 'no'}" for i in range(n)])
    synth_csv = "age,job,y\n" + "\n".join([f"{30 + i % 15},{'admin' if i % 2 == 0 else 'services'},{'yes' if i % 4 == 0 else 'no'}" for i in range(n)])

    data = {
        "real_file": (io.BytesIO(real_csv.encode("utf-8")), "real_test.csv"),
        "synth_file": (io.BytesIO(synth_csv.encode("utf-8")), "synth_test.csv"),
        "audit_name": "Healthcare Persistence Test Audit",
        "domain": "Healthcare",
        "source_info": json.dumps({"source": "Persistence Unit Test", "repository": "Local Buffer"}),
    }

    upload_resp = client.post("/api/audit/upload", data=data, content_type="multipart/form-data")
    assert upload_resp.status_code == 201
    upload_json = upload_resp.get_json()
    session_id = upload_json["session_id"]
    assert upload_json["domain"] == "Healthcare"

    # 2. Run the audit
    run_resp = client.post("/api/audit/run", json={"session_id": session_id, "max_dimension": 1})
    assert run_resp.status_code == 200
    pre_kpis = client.get(f"/api/overview/kpis?session_id={session_id}").get_json()
    assert pre_kpis["has_active_audit"] is True

    # 3. Simulate server restart: Wipe memory session dictionary
    services._AUDIT_SESSIONS.clear()
    services.set_active_session_id(None)
    assert services.get_active_session_id() is None
    assert session_id not in services._AUDIT_SESSIONS

    # 4. Reload from disk
    services.init_benchmark_session()
    services.load_persisted_audit_sessions()

    # Verify session is restored in memory catalog
    sessions_list = client.get("/api/audit/sessions").get_json()["sessions"]
    restored_meta = next((s for s in sessions_list if s["id"] == session_id), None)
    assert restored_meta is not None
    assert restored_meta["domain"] == "Healthcare"
    assert restored_meta["status"] == "completed"

    # 5. Switch to restored session and verify all analytical queries work
    switch_resp = client.post(f"/api/audit/switch/{session_id}")
    assert switch_resp.status_code == 200

    post_kpis = client.get(f"/api/overview/kpis?session_id={session_id}").get_json()
    assert post_kpis["has_active_audit"] is True
    assert post_kpis["total_candidates"] == pre_kpis["total_candidates"]

    # Verify provenance and local gaps
    prov = client.get(f"/api/dataset/provenance?session_id={session_id}").get_json()
    assert prov["has_data"] is True
    assert prov["real_filename"] == "real_test.csv"

    gaps = client.get(f"/api/local-gaps?session_id={session_id}").get_json()
    assert gaps["total"] > 0

    # Verify downloadable report is available
    dl = client.get(f"/api/reports/download/local_gap_primary_report.json?session_id={session_id}")
    assert dl.status_code == 200


# =============================================================================
# REGRESSION TEST 11: Dynamic Hugging Face Dataset Discovery
# =============================================================================
def test_regression_11_huggingface_discovery_endpoints(client):
    """
    Test 11: Verify dynamic Hugging Face dataset search and repository inspection endpoints.
    """
    # 1. Search with a domain
    resp_search = client.get("/api/public-datasets/search?domain=Banking&limit=5")
    assert resp_search.status_code == 200
    search_json = resp_search.get_json()
    assert search_json["status"] == "success"
    assert search_json["count"] > 0
    first = search_json["candidates"][0]
    assert "repo_id" in first
    assert "name" in first
    assert "author" in first
    assert "license" in first
    assert "formats" in first

    # 2. Inspect a known public dataset repo
    resp_inspect = client.get("/api/public-datasets/inspect?repo_id=scikit-learn/adult-census-income")
    assert resp_inspect.status_code == 200
    inspect_json = resp_inspect.get_json()
    assert inspect_json["status"] == "success"
    assert inspect_json["inspection"]["has_supported_file"] is True
    assert len(inspect_json["inspection"]["tabular_files"]) > 0

    # 3. Inspect a nonexistent repository handles errors gracefully
    resp_missing = client.get("/api/public-datasets/inspect?repo_id=nonexistent_invalid_repo_1234567")
    assert resp_missing.status_code in [404, 500]


# =============================================================================
# REGRESSION TEST 12: Step 2 Validation Endpoints and Resolution Workflows
# =============================================================================
def test_regression_12_validation_endpoints_and_resolutions(client):
    """
    Test 12: Verify Step 2 Validation Report, Exclusions, Mapping, Revalidation,
    and Dataset Replacement endpoints.
    """
    # 1. Ingest an audit with an extra column in synthetic
    real_csv = "age,job,y\n" + "\n".join([f"{25+i},{'admin' if i%2==0 else 'services'},{'yes' if i%3==0 else 'no'}" for i in range(50)])
    synth_csv = "age,job,y,extra_artifact_col\n" + "\n".join([f"{25+i},{'admin' if i%2==0 else 'services'},{'yes' if i%4==0 else 'no'},{i}" for i in range(50)])

    data = {
        "real_file": (io.BytesIO(real_csv.encode("utf-8")), "real_test.csv"),
        "synth_file": (io.BytesIO(synth_csv.encode("utf-8")), "synth_test.csv"),
        "audit_name": "Validation Resolution Test",
        "domain": "Finance"
    }

    up_resp = client.post("/api/audit/upload", data=data, content_type="multipart/form-data")
    assert up_resp.status_code == 201
    up_json = up_resp.get_json()
    session_id = up_json["session_id"]
    assert "validation_report" in up_json
    val_report = up_json["validation_report"]
    assert val_report["dataset_version"] == 1

    # 2. Get validation report via dedicated endpoint
    rep_resp = client.get(f"/api/validation/report?session_id={session_id}")
    assert rep_resp.status_code == 200
    rep_json = rep_resp.get_json()["validation_report"]
    assert rep_json["session_id"] == session_id
    assert rep_json["record_overlap"]["match_count"] >= 0

    # Extra column should appear as a warning
    extra_finding = next((f for f in rep_json["findings"] if f["case_number"] == 2), None)
    assert extra_finding is not None
    assert "extra_artifact_col" in extra_finding["affected_columns"]

    # 3. Resolve by excluding the extra column
    ex_resp = client.post("/api/validation/resolve/exclude", json={
        "session_id": session_id,
        "column": "extra_artifact_col"
    })
    assert ex_resp.status_code == 200
    ex_json = ex_resp.get_json()
    assert "extra_artifact_col" in ex_json["excluded_columns"]
    # Revalidated report should no longer flag extra_artifact_col
    new_findings = ex_json["validation_report"]["findings"]
    assert not any(f["case_number"] == 2 and "extra_artifact_col" in f["affected_columns"] for f in new_findings)

    # 4. Revalidate endpoint
    reval_resp = client.post("/api/validation/revalidate", json={"session_id": session_id})
    assert reval_resp.status_code == 200
    assert reval_resp.get_json()["status"] in ["ok", "revalidated"]

    # 5. Dataset replacement: replace synthetic with clean version (increments version to v2)
    clean_synth_csv = "age,job,y\n" + "\n".join([f"{25+i},{'admin' if i%2==0 else 'services'},{'yes' if i%3==0 else 'no'}" for i in range(50)])
    rep_data = {
        "session_id": session_id,
        "role": "synthetic",
        "file": (io.BytesIO(clean_synth_csv.encode("utf-8")), "clean_synth.csv")
    }
    replace_resp = client.post("/api/validation/replace-dataset", data=rep_data, content_type="multipart/form-data")
    assert replace_resp.status_code == 200
    rep_out = replace_resp.get_json()
    assert rep_out["status"] in ["ok", "replaced"]
    assert rep_out["dataset_version"] == 2
    assert rep_out["validation_report"]["dataset_version"] == 2

    # 6. Verify replacement safety: invalid replacement file preserves existing dataset
    corrupt_data = {
        "session_id": session_id,
        "role": "synthetic",
        "file": (io.BytesIO(b""), "corrupt.csv")
    }
    fail_replace = client.post("/api/validation/replace-dataset", data=corrupt_data, content_type="multipart/form-data")
    assert fail_replace.status_code == 400
    # Original session persists with valid dataset
    cur_rep = client.get(f"/api/validation/report?session_id={session_id}").get_json()["validation_report"]
    assert cur_rep["dataset_version"] == 2


def test_regression_13_provenance_and_schema_comparison_contract(client):
    """
    Regression test for UI state consistency:
    - schema_comparison items must provide both 'column' and 'real_column'
    - status must be lowercase 'match' or compatible
    - provenance endpoint must provide real_file, synth_file, train_file, and row counts
    """
    real_csv = "age,job,y\n" + "\n".join([f"{25+i},{'admin' if i%2==0 else 'blue-collar'},{'yes' if i%3==0 else 'no'}" for i in range(50)])
    synth_csv = real_csv

    data = {
        "real_file": (io.BytesIO(real_csv.encode("utf-8")), "real_bank.csv"),
        "synth_file": (io.BytesIO(synth_csv.encode("utf-8")), "synth_bank.csv"),
        "domain": "Banking"
    }

    up_resp = client.post("/api/audit/upload", data=data, content_type="multipart/form-data")
    assert up_resp.status_code == 201
    up_json = up_resp.get_json()
    session_id = up_json["session_id"]

    # Verify schema_comparison contract
    schema_comp = up_json.get("schema_comparison", [])
    assert len(schema_comp) == 3
    for item in schema_comp:
        assert "column" in item
        assert "real_column" in item
        assert item["real_column"] in ["age", "job", "y"]
        assert item["column"] == item["real_column"]
        assert "real_type" in item
        assert "synth_type" in item
        assert item["status"].lower() == "match"

    # Verify provenance contract for the uploaded session
    prov_resp = client.get(f"/api/dataset/provenance?session_id={session_id}")
    assert prov_resp.status_code == 200
    prov = prov_resp.get_json()
    assert prov["real_file"] == "real_bank.csv"
    assert prov["synth_file"] == "synth_bank.csv"
    assert prov["train_file"] == "real_bank.csv"
    assert prov["real_rows"] == 50
    assert prov["synthetic_rows"] == 50


# =============================================================================
# REGRESSION TEST 14: Inspection Profile Contract & Multi-Dataset Pair Inspection
# =============================================================================
def test_regression_14_inspection_profile_contract_and_dataset_pairs(client, monkeypatch):
    # Opt into larger local test budget when exercising the 19.2 MB Diabetic dataset (production default remains 15 MB)
    monkeypatch.setenv("AVISHKAR_MAX_UPLOAD_MB", "25")
    monkeypatch.setenv("AVISHKAR_MAX_TOTAL_UPLOAD_MB", "30")
    monkeypatch.setenv("AVISHKAR_MAX_ESTIMATED_RAM_MB", "512")
    """
    Test 14: Verify that /api/audit/upload guarantees complete real_profile and
    synth_profile objects with numeric row_count and column_count, and that
    actual reference and synthetic dataset pairs ingest and update provenance accurately.
    """
    # 1. Contract verification with synthetic test pair
    real_csv = "patient_id,glucose,bmi,outcome\n" + "\n".join([f"{100+i},{90+i},{22.5+(i%10)},{i%2}" for i in range(40)])
    synth_csv = "patient_id,glucose,bmi,outcome,extra_note\n" + "\n".join([f"{200+i},{85+i},{21.0+(i%8)},{i%2},note" for i in range(30)])

    data = {
        "real_file": (io.BytesIO(real_csv.encode("utf-8")), "contract_real.csv"),
        "synth_file": (io.BytesIO(synth_csv.encode("utf-8")), "contract_synth.csv"),
        "audit_name": "Contract Validation Audit",
        "domain": "Healthcare"
    }

    up_resp = client.post("/api/audit/upload", data=data, content_type="multipart/form-data")
    assert up_resp.status_code == 201
    up_json = up_resp.get_json()

    # Structural contract checks
    assert "real_profile" in up_json, "Response must include real_profile"
    assert "synth_profile" in up_json, "Response must include synth_profile"
    assert "validation_report" in up_json, "Response must include validation_report"

    real_p = up_json["real_profile"]
    synth_p = up_json["synth_profile"]

    assert real_p["row_count"] == 40
    assert real_p["column_count"] == 4
    assert synth_p["row_count"] == 30
    assert synth_p["column_count"] == 5

    # Check provenance reflects exact rows without fallback to 0
    prov = client.get(f"/api/dataset/provenance?session_id={up_json['session_id']}").get_json()
    assert prov["real_rows"] == 40
    assert prov["synthetic_rows"] == 30
    assert prov["real_file"] == "contract_real.csv"
    assert prov["synth_file"] == "contract_synth.csv"

    # 2. Test actual Batch 1 Diabetes dataset pair if files are available
    diag_real = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_1\AVISHKAR_DATASETS\Batch_1\Healthcare\real\diabetic_data.csv")
    diag_synth = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_1\AVISHKAR_DATASETS\Batch_1\Healthcare\synthetic_public\synthetic_diabetes_ncd_screening.csv")

    if diag_real.exists() and diag_synth.exists():
        data_diag = {
            "real_file": (io.BytesIO(diag_real.read_bytes()), "diabetic_data.csv"),
            "synth_file": (io.BytesIO(diag_synth.read_bytes()), "synthetic_diabetes_ncd_screening.csv"),
            "audit_name": "Healthcare Diabetes Live Audit",
            "domain": "Healthcare"
        }
        resp_diag = client.post("/api/audit/upload", data=data_diag, content_type="multipart/form-data")
        assert resp_diag.status_code == 201
        
        # Verify strict RFC 8259 compliance in raw response body
        raw_text = resp_diag.get_data(as_text=True)
        assert "NaN" not in raw_text, "Response must not contain unquoted NaN token"
        assert "Infinity" not in raw_text, "Response must not contain unquoted Infinity token"
        
        # Verify standard python json.loads succeeds strictly without allow_nan
        parsed_strict = json.loads(raw_text)
        assert isinstance(parsed_strict, dict)
        
        json_diag = resp_diag.get_json()

        assert json_diag["real_profile"]["row_count"] == 101766
        assert json_diag["real_profile"]["column_count"] == 50
        assert json_diag["synth_profile"]["row_count"] == 10000
        assert json_diag["synth_profile"]["column_count"] == 27
        assert json_diag["real_meta"]["rows"] == 101766

        # Querying the session's provenance reflects exact row counts
        prov_diag = client.get(f"/api/dataset/provenance?session_id={json_diag['session_id']}").get_json()
        assert prov_diag["real_rows"] == 101766
        assert prov_diag["synthetic_rows"] == 10000
        assert prov_diag["real_file"] == "diabetic_data.csv"
        assert prov_diag["synth_file"] == "synthetic_diabetes_ncd_screening.csv"

    # 3. Test actual Batch 1 Banking dataset pair if files are available
    bank_real = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_1\AVISHKAR_DATASETS\Batch_1\Banking\real\bank-additional-full.csv")
    bank_synth = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_1\AVISHKAR_DATASETS\Batch_1\Banking\synthetic_public\synthetic_banking_data.csv")

    if bank_real.exists() and bank_synth.exists():
        data_bank = {
            "real_file": (io.BytesIO(bank_real.read_bytes()), "bank-additional-full.csv"),
            "synth_file": (io.BytesIO(bank_synth.read_bytes()), "synthetic_banking_data.csv"),
            "audit_name": "Banking Benchmark Live Audit",
            "domain": "Banking"
        }
        resp_bank = client.post("/api/audit/upload", data=data_bank, content_type="multipart/form-data")
        assert resp_bank.status_code == 201
        json_bank = resp_bank.get_json()

        assert json_bank["real_profile"]["row_count"] == 41188
        assert json_bank["real_profile"]["column_count"] == 21
        assert json_bank["synth_profile"]["row_count"] > 0
        assert json_bank["synth_profile"]["column_count"] > 0
        assert json_bank["real_meta"]["rows"] == 41188

        # Querying the session's provenance reflects exact row counts
        prov_bank = client.get(f"/api/dataset/provenance?session_id={json_bank['session_id']}").get_json()
        assert prov_bank["real_rows"] == 41188
        assert prov_bank["real_file"] == "bank-additional-full.csv"


# =============================================================================
# REGRESSION TEST 15: Cross-Domain Compatibility & Graceful Degradation
# =============================================================================
def test_regression_15_cross_domain_compatibility_and_graceful_degradation(client, monkeypatch):
    # Opt into larger local test budget when exercising the 19.2 MB Diabetic dataset (production default remains 15 MB)
    monkeypatch.setenv("AVISHKAR_MAX_UPLOAD_MB", "25")
    monkeypatch.setenv("AVISHKAR_MAX_TOTAL_UPLOAD_MB", "30")
    monkeypatch.setenv("AVISHKAR_MAX_ESTIMATED_RAM_MB", "512")
    """
    Test 15: Cross-domain robustness across European delimiters, partial column matching,
    unsupervised audits, and zero-overlap dataset pairs.
    """
    # 1. Incompatible pair: Diabetes Hospital (50 cols) vs Public NCD Screening (0 common cols)
    diag_real = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_1\AVISHKAR_DATASETS\Batch_1\Healthcare\real\diabetic_data.csv")
    diag_synth_pub = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_1\AVISHKAR_DATASETS\Batch_1\Healthcare\synthetic_public\synthetic_diabetes_ncd_screening.csv")

    if diag_real.exists() and diag_synth_pub.exists():
        resp_zero = client.post("/api/audit/upload", data={
            "real_file": (io.BytesIO(diag_real.read_bytes()), "diabetic_data.csv"),
            "synth_file": (io.BytesIO(diag_synth_pub.read_bytes()), "synthetic_diabetes_ncd_screening.csv"),
            "audit_name": "Zero Overlap Test",
            "domain": "Healthcare"
        }, content_type="multipart/form-data")
        assert resp_zero.status_code == 201
        zero_json = resp_zero.get_json()

        # Schema status correctly identifies incompatibility
        assert zero_json["schema_status"]["is_compatible"] is False
        val_rep = zero_json["validation_report"]
        assert val_rep["validation_status"] == "blocked"
        assert val_rep["finding_counts"]["hard_blocker"] > 0
        
        # Modules are gracefully blocked with explicit reasons
        readiness = val_rep["readiness"]
        assert readiness["local_reality_coverage"]["state"] == "blocked"

        # Attempting execution on zero-overlap fails with HTTP 400 client error (WF-D11)
        resp_run_zero = client.post(f"/api/audit/run?session_id={zero_json['session_id']}")
        assert resp_run_zero.status_code == 400
        assert "zero common features" in resp_run_zero.get_json()["message"].lower()

    # 2. European Semicolon Delimiter: Education domain (student-por.csv)
    edu_real = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_1\AVISHKAR_DATASETS\Batch_1\Education\real\student-por.csv")
    edu_synth = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_1\AVISHKAR_DATASETS\Batch_1\Education\synthetic_generated\student-por-synthetic.csv")

    if edu_real.exists() and edu_synth.exists():
        resp_edu = client.post("/api/audit/upload", data={
            "real_file": (io.BytesIO(edu_real.read_bytes()), "student-por.csv"),
            "synth_file": (io.BytesIO(edu_synth.read_bytes()), "student-por-synthetic.csv"),
            "audit_name": "Education Semicolon Delimiter Test",
            "domain": "Education"
        }, content_type="multipart/form-data")
        assert resp_edu.status_code == 201
        edu_json = resp_edu.get_json()

        # Both datasets auto-detected ';' delimiter and parsed 33 columns
        assert edu_json["real_profile"]["column_count"] == 33
        assert edu_json["synth_profile"]["column_count"] == 33
        assert edu_json["real_profile"]["row_count"] == 649
        assert edu_json["synth_profile"]["row_count"] == 649
        assert edu_json["schema_status"]["is_compatible"] is True

    # 3. Partial Column Match: Finance domain (23 of 25 columns match)
    fin_real = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_3\Batch_3\Finance\real\default_of_credit_card_clients.csv")
    fin_synth = Path(r"C:\Users\DHAIRYA\Downloads\avishkar_dataset_batch_3\Batch_3\Finance\synthetic_public\synthetic_credit_card_default_syncora.csv")

    if fin_real.exists() and fin_synth.exists():
        resp_fin = client.post("/api/audit/upload", data={
            "real_file": (io.BytesIO(fin_real.read_bytes()), "default_of_credit_card_clients.csv"),
            "synth_file": (io.BytesIO(fin_synth.read_bytes()), "synthetic_credit_card_default_syncora.csv"),
            "audit_name": "Finance Partial Column Test",
            "domain": "Finance"
        }, content_type="multipart/form-data")
        assert resp_fin.status_code == 201
        fin_json = resp_fin.get_json()

        # Identifies partial compatibility without crashing
        assert fin_json["real_profile"]["column_count"] == 25
        assert fin_json["synth_profile"]["column_count"] == 24
        assert len(fin_json["compatibility"]["missing_in_synthetic"]) >= 1


def test_type_conversion_resolution_workflow(client):
    """Verify that type conversion resolution safely converts data types and updates harmonized dataset."""
    # Real dataset has string categories; synthetic has numeric codes (unambiguous mismatch that survives CSV round-trip)
    df_real = pd.DataFrame({"tier": ["T1", "T2", "T3"], "income": [50000.0, 75000.0, 60000.0]})
    df_synth = pd.DataFrame({"tier": [1, 2, 3], "income": [50000.0, 75000.0, 60000.0]})

    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_real.to_csv(index=False).encode("utf-8")), "real.csv"),
            "synth_file": (io.BytesIO(df_synth.to_csv(index=False).encode("utf-8")), "synth.csv"),
            "audit_name": "Type Conversion Test",
            "domain": "General",
        },
        content_type="multipart/form-data",
    )
    assert resp_up.status_code == 201
    sid = resp_up.get_json()["session_id"]

    # Incompatible types detected initially (Case 4)
    rep = client.get(f"/api/validation/report?session_id={sid}").get_json()["validation_report"]
    finding_c4 = next((f for f in rep["findings"] if f["case_number"] == 4), None)
    assert finding_c4 is not None
    assert "tier" in finding_c4["affected_columns"]

    # Resolve type conversion to string
    resp_resolve = client.post(
        "/api/validation/resolve/type",
        json={"session_id": sid, "column": "tier", "target_type": "string"}
    )
    assert resp_resolve.status_code == 200
    res_data = resp_resolve.get_json()
    assert res_data["status"] == "resolved"
    assert res_data["type_conversions"]["tier"] == "string"

    # Case 4 should now be resolved
    rep_updated = res_data["validation_report"]
    finding_c4_updated = next((f for f in rep_updated["findings"] if f["case_number"] == 4), None)
    assert finding_c4_updated is None

    # Verify actual working DataFrame values and data types
    from authenticity_gap.web import services
    sess = services.get_session(sid)
    harmonized_synth = sess["harmonized_synth_df"]
    assert harmonized_synth["tier"].dtype == object or str(harmonized_synth["tier"].dtype) == "string"
    assert list(harmonized_synth["tier"]) == ["1", "2", "3"]
    # Verify original uploaded DataFrame was not silently overwritten
    assert pd.api.types.is_numeric_dtype(sess["synth_df"]["tier"])



def test_reference_reality_and_tier_statuses_endpoints(client):
    """Verify that /api/reference/reality exposes 4-tier separation and explicit unavailable metadata."""
    df_real = pd.DataFrame({"age": [25, 40, 32], "job": ["admin", "tech", "sales"]})
    df_synth = pd.DataFrame({"age": [25, 40, 32], "job": ["admin", "tech", "sales"]})

    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_real.to_csv(index=False).encode("utf-8")), "real.csv"),
            "synth_file": (io.BytesIO(df_synth.to_csv(index=False).encode("utf-8")), "synth.csv"),
            "audit_name": "Reference Reality Test",
            "domain": "Banking",
        },
        content_type="multipart/form-data",
    )
    assert resp_up.status_code == 201
    sid = resp_up.get_json()["session_id"]

    # Query reference reality
    resp_rr = client.get(f"/api/reference/reality?session_id={sid}")
    assert resp_rr.status_code == 200
    rr_data = resp_rr.get_json()

    # 4 distinct tiers exist
    tiers = rr_data["tier_statuses"]
    assert "tier1_readable" in tiers
    assert "tier2_alignable" in tiers
    assert "tier3_comparable" in tiers
    assert "tier4_eligible" in tiers
    assert tiers["tier1_readable"]["status"] == "passed"
    assert tiers["tier2_alignable"]["status"] == "aligned"

    # Reference reality specifies observed facts vs unavailable fields (not fabricated)
    ref = rr_data["reference_reality"]
    assert ref["domain"] == "Banking"
    assert "population_context" in ref["unavailable_fields"]
    assert ref["population_context"] == "Unknown / Unspecified"
    assert ref["observed_facts"]["row_count"] == 3
    assert ref["observed_facts"]["column_count"] == 2

    
# =============================================================================
# REGRESSION TEST 18: Complete Dataset Continuity & Module Synchronization
# =============================================================================

def test_regression_18_dataset_continuity_and_module_synchronization(client):
    """
    Test 18: Verify Priority 1 & 2 requirements:
    1. Uploaded datasets produce harmonized working representations without mutating raw inputs.
    2. Audit run generates Module 1, Module 2, and Module 3 outputs for the same session.
    3. Provenance record and feature counts match harmonized inputs.
    4. Caches are properly serialized and deserialized across session reloading.
    5. Inactive or missing sessions return clean error states rather than fabricated data.
    """
    df_real = pd.concat([pd.DataFrame({
        "age": [25, 45, 60, 35, 50, 42, 28, 38],
        "job": ["admin", "blue-collar", "technician", "services", "management", "admin", "services", "blue-collar"],
        "balance": [1000, 2500, 500, 3200, 1500, 800, 4200, 2100],
    })] * 4, ignore_index=True)
    df_synth = pd.concat([pd.DataFrame({
        "client_age": [26, 46, 58, 36, 48, 40, 30, 39],
        "job": ["admin", "blue-collar", "technician", "services", "management", "admin", "services", "blue-collar"],
        "balance": [1100, 2400, 550, 3100, 1600, 850, 4100, 2050],
    })] * 4, ignore_index=True)

    # 1. Ingest
    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_real.to_csv(index=False).encode("utf-8")), "bank_real.csv"),
            "synth_file": (io.BytesIO(df_synth.to_csv(index=False).encode("utf-8")), "bank_synth.csv"),
            "audit_name": "Continuity Test Audit",
            "domain": "Banking",
        },
        content_type="multipart/form-data",
    )
    assert resp_up.status_code == 201
    sid = resp_up.get_json()["session_id"]

    # 2. Map 'client_age' -> 'age'
    resp_map = client.post(
        "/api/validation/resolve/mapping",
        json={"session_id": sid, "mapping": {"client_age": "age"}},
    )
    assert resp_map.status_code == 200

    # Verify session has harmonized dataframes with aligned column names
    sess = services.get_session(sid)
    assert sess is not None
    assert "age" in sess["harmonized_synth_df"].columns
    # Raw synthetic dataframe remains unmodified
    assert "client_age" in sess["synth_df"].columns
    assert "client_age" not in sess["harmonized_synth_df"].columns

    # 3. Run Check Analysis
    resp_run = client.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "min_support": 2})
    assert resp_run.status_code == 200
    assert resp_run.get_json()["status"] == "completed"

    # 4. Check Provenance matches actual harmonized inputs
    resp_prov = client.get(f"/api/dataset/provenance?session_id={sid}")
    assert resp_prov.status_code == 200
    prov = resp_prov.get_json()
    assert prov["real_rows"] == 32
    assert prov["synthetic_rows"] == 32
    assert prov["feature_count"] == 3
    assert prov["real_filename"] == "bank_real.csv"

    # 5. Check Module 1 (Global Fidelity) uses session harmonized data
    resp_gfi = client.get(f"/api/global-fidelity/summary?session_id={sid}")
    assert resp_gfi.status_code == 200
    gfi_data = resp_gfi.get_json()
    assert gfi_data["audit_summary"]["real_records"] == 32
    assert gfi_data["audit_summary"]["synthetic_records"] == 32
    assert "age" in gfi_data["feature_distributions"]

    # 6. Check Module 2 (Local Reality Coverage) returns valid session data
    resp_lrc = client.get(f"/api/local-reality-coverage/summary?session_id={sid}")
    assert resp_lrc.status_code == 200
    lrc_data = resp_lrc.get_json()
    assert lrc_data["session_id"] == sid
    assert lrc_data["has_active_audit"] is True

    # 7. Check Module 3 (Authenticity Gap Quantification) returns valid session data
    resp_agq = client.get(f"/api/authenticity-gap/summary?session_id={sid}")
    assert resp_agq.status_code == 200
    agq_data = resp_agq.get_json()
    assert agq_data["session_id"] == sid
    assert agq_data["has_active_audit"] is True

    # 8. Check Error State for non-existent session
    resp_bad = client.get("/api/global-fidelity/summary?session_id=non_existent_sid")
    assert resp_bad.status_code == 200
    assert resp_bad.get_json().get("has_active_audit") is False









"""
Campaign E — Cross-Module & Workflow Adversarial Validation (E01-E10).
"""

from __future__ import annotations

import io
import pandas as pd
from pypdf import PdfReader

from authenticity_gap.report.audit_report import CentralAuditReport
from authenticity_gap.web import services
from authenticity_gap.web.app import create_app
from tests.scientific_adversarial.fixtures import make_normal_mixed_pair


def _upload(cl, r_df, s_df, name="AdvE"):
    r = cl.post("/api/audit/upload", data={
        "real_file": (io.BytesIO(r_df.to_csv(index=False).encode()), "real.csv"),
        "synth_file": (io.BytesIO(s_df.to_csv(index=False).encode()), "synth.csv"),
        "audit_name": name,
    }, content_type="multipart/form-data")
    return r.status_code, r.get_json()


def test_E01_consistent_pair_all_modules_match_session(tmp_path):
    """E01: Valid pair executes M1-M4 with consistent session_id across all endpoints."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=1, seed_synth=2)
    sc, up = _upload(cl, r_df, s_df, "E01_Match")
    sid = up["session_id"]
    assert sc == 201
    assert cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"}).status_code == 200
    assert cl.get(f"/api/local-reality-coverage/summary?session_id={sid}").get_json()["session_id"] == sid
    assert cl.get(f"/api/authenticity-gap/summary?session_id={sid}").get_json()["session_id"] == sid
    assert cl.get(f"/api/global-fidelity/summary?session_id={sid}").status_code == 200


def test_E02_schema_mismatch_zero_shared_returns_client_error(tmp_path):
    """E02 (WF-D11): Zero shared columns should return HTTP 400 (not 500)."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df = pd.DataFrame({"a": [1, 2] * 60, "b": [3, 4] * 60})
    s_df = pd.DataFrame({"x": [1, 2] * 60, "y": [3, 4] * 60})
    _, up = _upload(cl, r_df, s_df, "E02_Mismatch")
    r_run = cl.post("/api/audit/run", json={"session_id": up["session_id"]})
    assert r_run.status_code == 400


def test_E03_mapping_change_invalidates_all_caches_and_replaces_stale_key(tmp_path):
    """E03 (WF-D04, WF-D21): Remapping clears all caches & replaces superseded source mapping."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=3, seed_synth=4)
    s_mod = s_df.rename(columns={"x1": "x1_alt", "x2": "x2_alt"})
    _, up = _upload(cl, r_df, s_mod, "E03_Map")
    sid = up["session_id"]
    cl.post("/api/validation/resolve/mapping", json={"session_id": sid, "mapping": {"x1_alt": "x1", "x2_alt": "x2"}})
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    # Remap a different column onto x1 -> x1_alt must be cleared from column_mapping
    cl.post("/api/validation/resolve/mapping", json={"session_id": sid, "mapping": {"x2_alt": "x1"}})
    sess = services.get_session(sid)
    assert sess.get("primary_report") is None
    assert sess.get("local_reality_coverage_cache") is None
    assert sess.get("gap_quantification_cache") is None
    assert "x1_alt" not in sess["column_mapping"]
    assert sess["column_mapping"]["x2_alt"] == "x1"


def test_E04_column_exclusion_invalidates_all_dependent_caches(tmp_path):
    """E04 (WF-D04): Excluding a column invalidates M1, M2, M3, M4, and flattened gap caches."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=5, seed_synth=6)
    _, up = _upload(cl, r_df, s_df, "E04_Exclude")
    sid = up["session_id"]
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    cl.post("/api/validation/resolve/exclude", json={"session_id": sid, "column": "x3"})
    sess = services.get_session(sid)
    for k in ("primary_report", "global_fidelity_cache", "local_reality_coverage_cache", "gap_quantification_cache", "utility_results"):
        assert sess.get(k) is None


def test_E05_type_conversion_invalidates_all_dependent_caches(tmp_path):
    """E05 (WF-D04): Type conversion invalidates stale M1-M4 caches."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=7, seed_synth=8)
    _, up = _upload(cl, r_df, s_df, "E05_Type")
    sid = up["session_id"]
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    r_conv = cl.post("/api/validation/resolve/type", json={"session_id": sid, "column": "cat", "target_type": "string"})
    assert r_conv.status_code == 200
    sess = services.get_session(sid)
    for k in ("primary_report", "global_fidelity_cache", "local_reality_coverage_cache", "gap_quantification_cache", "utility_results"):
        assert sess.get(k) is None


def test_E06_dataset_replacement_updates_harmonized_df_disk_csv_and_caches(tmp_path):
    """E06 (WF-D04..06): Replacing real dataset updates harmonized DF, overwrites CSV, clears caches."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r1, s1 = make_normal_mixed_pair(n=120, seed_real=9, seed_synth=10)
    r2, _ = make_normal_mixed_pair(n=180, seed_real=11, seed_synth=12)
    _, up = _upload(cl, r1, s1, "E06_Replace")
    sid = up["session_id"]
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    r_rep = cl.post("/api/validation/replace-dataset", data={
        "session_id": sid, "role": "real",
        "file": (io.BytesIO(r2.to_csv(index=False).encode()), "r2.csv"),
    }, content_type="multipart/form-data")
    assert r_rep.status_code == 200
    sess = services.get_session(sid)
    assert len(sess["real_df"]) == 180
    assert len(sess["harmonized_real_df"]) == 180
    assert len(pd.read_csv(tmp_path / sid / "real.csv", sep=";")) == 180
    assert sess.get("local_reality_coverage_cache") is None
    assert sess.get("gap_quantification_cache") is None


def test_E07_repeat_audit_reproducible_and_isolated(tmp_path):
    """E07: Running identical audit twice produces identical M1-M4 metrics."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=13, seed_synth=14)
    _, up = _upload(cl, r_df, s_df, "E07_Repeat")
    sid = up["session_id"]
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    gfi1 = cl.get(f"/api/global-fidelity/summary?session_id={sid}").get_json()["global_fidelity_index"]["score"]
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    gfi2 = cl.get(f"/api/global-fidelity/summary?session_id={sid}").get_json()["global_fidelity_index"]["score"]
    assert gfi1 == gfi2


def test_E08_partial_failure_m4_ineligible_does_not_mask_m1_m3(tmp_path):
    """E08: Multiclass target marks M4 ineligible without corrupting M1/M2/M3."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=15, seed_synth=16)
    r_df["y"] = [0, 1, 2] * 66 + [0, 1]
    s_df["y"] = [0, 1, 2] * 66 + [0, 1]
    _, up = _upload(cl, r_df, s_df, "E08_Partial")
    sid = up["session_id"]
    assert cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"}).status_code == 200
    assert cl.get(f"/api/global-fidelity/summary?session_id={sid}").get_json()["global_fidelity_index"]["score"] > 0
    assert cl.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()["status"] == "ineligible"


def test_E09_blocked_session_id_traversal_rejected(tmp_path):
    """E09 (SEC-D02): Path traversal in session_id is rejected and never reads outside history dir."""
    outside = tmp_path / "outside_secret"
    outside.mkdir()
    (outside / "session.json").write_text('{"id":"../outside_secret","name":"SECRET","type":"custom","status":"completed"}')
    hist = tmp_path / "hist"
    hist.mkdir()
    app = create_app({"TESTING": True, "HISTORY_DIR": str(hist)})
    assert services.get_session("../outside_secret") is None


def test_E10_report_integrity_markdown_overlap_and_pdf_gfi(tmp_path):
    """E10 (WF-D20): Markdown report computes true overlap % (never hardcoded 0.0%) and PDF matches GFI."""
    rep = CentralAuditReport("E10", False)
    rep.register_module_result("module_4_downstream_impact", {
        "status": "SUCCESS",
        "summary": {"edge_cases_assessed": 0},
        "model_performance": {"real_trained": {"f1": 0.8}, "synthetic_trained": {"f1": 0.7}, "test_record_count_held_out": 100},
        "edge_case_findings": [],
        "provenance_check": {"status": "FAILED", "exact_record_overlap_count": 25},
        "reliability_checks": {},
        "limitations": [],
    })
    md = rep.generate_markdown()
    assert "25.0% overlap" in md
    assert "(0.0% overlap)" not in md

    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=17, seed_synth=18)
    _, up = _upload(cl, r_df, s_df, "E10_PDF_CHECK")
    sid = up["session_id"]
    cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    gfi = cl.get(f"/api/global-fidelity/summary?session_id={sid}").get_json()["global_fidelity_index"]["score"]
    pdf_bytes = cl.get(f"/api/reports/pdf?session_id={sid}").data
    txt = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf_bytes)).pages)
    assert "E10_PDF_CHECK" in txt
    assert f"{gfi:.1f}" in txt

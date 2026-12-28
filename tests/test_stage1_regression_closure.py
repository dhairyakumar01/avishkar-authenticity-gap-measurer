"""
Stage 1 Regression Closure & Test Hardening Suite.

Closes verification gaps identified in AVISHKAR_SCIENTIFIC_ADVERSARIAL_CAMPAIGN_COMPLETE_PROGRESS_REPORT.md:
- Section A: Path traversal & cached reference security (SEC-D01 / WF-D28, SEC-D02).
- Section B: Failed audit state persistence & lifecycle recovery (UJ-D02 + partial/retry/persistence failures).
- Section C: Discovery/confirmation split integrity on M2 & M3 cache misses (WF-D16).
- Section D: Report overlap & mapping merge edge cases (WF-D20, WF-D21).
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd
import pytest

from authenticity_gap import gap_quantification
from authenticity_gap.report.audit_report import CentralAuditReport
from authenticity_gap.web import huggingface_service, services
from authenticity_gap.web.app import create_app
from tests.scientific_adversarial.fixtures import make_normal_mixed_pair


def _csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def _upload_pair(cl, r_df: pd.DataFrame, s_df: pd.DataFrame, name: str = "Stage1"):
    resp = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(_csv_bytes(r_df)), "real.csv"),
            "synth_file": (io.BytesIO(_csv_bytes(s_df)), "synth.csv"),
            "audit_name": name,
        },
        content_type="multipart/form-data",
    )
    return resp.status_code, resp.get_json()


def _upload_cached_ref(cl, cached_path: str, s_df: pd.DataFrame):
    return cl.post(
        "/api/audit/upload",
        data={
            "cached_reference_path": cached_path,
            "cached_reference_filename": "ref.csv",
            "synth_file": (io.BytesIO(_csv_bytes(s_df)), "synth.csv"),
            "audit_name": "CachedRefTest",
        },
        content_type="multipart/form-data",
    )


# ---------------------------------------------------------------------------
# A. Path Traversal & Session ID Security (SEC-D01 / WF-D28, SEC-D02)
# ---------------------------------------------------------------------------

def test_A_cached_ref_valid_path_and_blocks_traversal_variants(tmp_path, monkeypatch):
    """Observable upload route test covering valid, missing, traversal, sibling-prefix, encoded, and null-byte paths."""
    cache_root = tmp_path / "hf_cache"
    cache_root.mkdir()
    sibling_dir = tmp_path / "hf_cache_sibling"
    sibling_dir.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    hist_dir = tmp_path / "history"
    hist_dir.mkdir(exist_ok=True)

    r_df, s_df = make_normal_mixed_pair(n=60, seed_real=1, seed_synth=2)
    valid_ref = cache_root / "valid_ref.csv"
    valid_ref.write_bytes(_csv_bytes(r_df))
    sibling_secret = sibling_dir / "secret.csv"
    sibling_secret.write_bytes(_csv_bytes(r_df))
    outside_secret = outside_dir / "secret.csv"
    outside_secret.write_bytes(_csv_bytes(r_df))

    monkeypatch.setattr(huggingface_service, "CACHE_DIR", cache_root)
    app = create_app({"TESTING": True, "HISTORY_DIR": str(hist_dir)})
    cl = app.test_client()

    # 1. Valid path inside CACHE_DIR succeeds
    ok_resp = _upload_cached_ref(cl, str(valid_ref), s_df)
    assert ok_resp.status_code == 201

    # 2. Invalid / non-existent path inside CACHE_DIR returns 400
    assert _upload_cached_ref(cl, str(cache_root / "does_not_exist.csv"), s_df).status_code == 400

    # 3. Direct relative traversal escaping CACHE_DIR returns 400
    rel_escape = str(cache_root / ".." / "outside" / "secret.csv")
    assert _upload_cached_ref(cl, rel_escape, s_df).status_code == 400

    # 4. Absolute path outside CACHE_DIR returns 400
    assert _upload_cached_ref(cl, str(outside_secret), s_df).status_code == 400

    # 5. Sibling-prefix directory bypass (hf_cache_sibling starts with hf_cache!) returns 400
    assert _upload_cached_ref(cl, str(sibling_secret), s_df).status_code == 400

    # 6. Encoded traversal variants return 400
    assert _upload_cached_ref(cl, str(cache_root) + "/%2e%2e/outside/secret.csv", s_df).status_code == 400
    assert _upload_cached_ref(cl, str(cache_root) + "/..%5coutside%5csecret.csv", s_df).status_code == 400

    # 7. Embedded null byte returns 400 (never unhandled 500)
    assert _upload_cached_ref(cl, str(valid_ref) + "\x00.csv", s_df).status_code == 400

    # 8. Legitimate request still succeeds after blocked attempts
    after_resp = _upload_cached_ref(cl, str(valid_ref), s_df)
    assert after_resp.status_code == 201


def test_A_session_id_traversal_rejected_via_api_and_disk_loader(tmp_path):
    """SEC-D02: Traversal session_ids rejected at API endpoints and tampered session.json loader."""
    outside = tmp_path / "outside_secret"
    outside.mkdir()
    (outside / "session.json").write_text(
        json.dumps({"id": "../outside_secret", "name": "SECRET", "type": "custom", "status": "completed"}),
        encoding="utf-8",
    )
    hist = tmp_path / "hist"
    hist.mkdir()
    tampered = hist / "tampered_dir"
    tampered.mkdir()
    (tampered / "session.json").write_text(
        json.dumps({"id": "../tampered_escape", "name": "BAD", "type": "custom", "status": "completed"}),
        encoding="utf-8",
    )

    app = create_app({"TESTING": True, "HISTORY_DIR": str(hist)})
    cl = app.test_client()

    assert cl.get("/api/audit/status?session_id=../outside_secret").get_json()["status"] == "not_found"
    assert cl.get("/api/reports/pdf?session_id=../outside_secret").status_code == 404
    assert services._load_single_session_from_disk(tampered) is None
    assert "../tampered_escape" not in services._AUDIT_SESSIONS


# ---------------------------------------------------------------------------
# B. Failed Audit State Persistence & Lifecycle Transitions (UJ-D02)
# ---------------------------------------------------------------------------

def test_B_failed_audit_persists_state_across_disk_reload(tmp_path):
    """UJ-D02: Audit failure (zero shared columns) persists FAILED state & error_message to disk."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df = pd.DataFrame({"a": [1, 2] * 30, "b": [3, 4] * 30})
    s_df = pd.DataFrame({"x": [1, 2] * 30, "y": [3, 4] * 30})
    sc, up = _upload_pair(cl, r_df, s_df, "FailPersist")
    sid = up["session_id"]
    assert sc == 201

    run_resp = cl.post("/api/audit/run", json={"session_id": sid})
    assert run_resp.status_code == 400

    # Verify session.json persisted FAILED status and error reason
    persisted = json.loads((tmp_path / sid / "session.json").read_text(encoding="utf-8"))
    assert persisted["status"] == "failed"
    assert persisted["lifecycle_state"] == "FAILED"
    assert "zero common features" in (persisted.get("error_message") or "").lower()
    assert persisted.get("primary_report") is None

    # Drop from RAM and reload from disk to prove persisted state survives restart
    services._AUDIT_SESSIONS.pop(sid, None)
    status_resp = cl.get(f"/api/audit/status?session_id={sid}").get_json()
    assert status_resp["status"] == "failed"
    assert status_resp["lifecycle_state"] == "FAILED"
    assert status_resp["has_active_audit"] is False
    assert "zero common features" in (status_resp.get("error_message") or "").lower()


def test_B_partial_failure_clears_prior_outputs_and_allows_clean_retry(tmp_path, monkeypatch):
    """Failed re-run after COMPLETED clears old outputs and persists FAILED; later success clears error_message."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=3, seed_synth=4)
    _, up = _upload_pair(cl, r_df, s_df, "RetryLifecycle")
    sid = up["session_id"]

    # 1. Initial successful audit
    assert cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"}).status_code == 200
    assert services.get_session(sid)["status"] == "completed"

    # 2. Simulate partial mid-audit failure inside Module 3 on re-run
    orig_m3 = gap_quantification.quantify_authenticity_gaps

    def _boom(*args, **kwargs):
        raise RuntimeError("injected M3 failure")

    monkeypatch.setattr(gap_quantification, "quantify_authenticity_gaps", _boom)
    fail_resp = cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    assert fail_resp.status_code == 500

    sess_after_fail = services.get_session(sid)
    assert sess_after_fail["status"] == "failed"
    assert sess_after_fail["lifecycle_state"] == "FAILED"
    assert "injected M3 failure" in sess_after_fail["error_message"]
    for k in ("primary_report", "global_fidelity_cache", "local_reality_coverage_cache", "gap_quantification_cache", "utility_results"):
        assert sess_after_fail.get(k) is None

    persisted_fail = json.loads((tmp_path / sid / "session.json").read_text(encoding="utf-8"))
    assert persisted_fail["status"] == "failed"
    assert persisted_fail["primary_report"] is None

    # 3. Subsequent successful audit restores COMPLETED and clears stale error_message
    monkeypatch.setattr(gap_quantification, "quantify_authenticity_gaps", orig_m3)
    ok_resp = cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"})
    assert ok_resp.status_code == 200

    sess_after_ok = services.get_session(sid)
    assert sess_after_ok["status"] == "completed"
    assert sess_after_ok["lifecycle_state"] == "COMPLETED"
    assert sess_after_ok["error_message"] is None
    assert sess_after_ok["primary_report"] is not None

    persisted_ok = json.loads((tmp_path / sid / "session.json").read_text(encoding="utf-8"))
    assert persisted_ok["status"] == "completed"
    assert persisted_ok["error_message"] is None


def test_B_persistence_error_does_not_mask_original_audit_exception(tmp_path, monkeypatch):
    """If persist_audit_session raises during failure handling, the original audit exception still propagates."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df = pd.DataFrame({"a": [1, 2] * 20})
    s_df = pd.DataFrame({"z": [3, 4] * 20})
    _, up = _upload_pair(cl, r_df, s_df, "PersistErr")
    sid = up["session_id"]

    orig_persist = services.persist_audit_session

    def _fail_persist(session_id, overwrite_csvs=False):
        raise OSError("disk full")

    monkeypatch.setattr(services, "persist_audit_session", _fail_persist)
    with pytest.raises(ValueError, match="zero common features"):
        services.execute_audit_analysis(sid)
    assert services.get_session(sid)["status"] == "failed"

    monkeypatch.setattr(services, "persist_audit_session", orig_persist)


def test_B_persist_audit_session_handles_unwritable_dir_gracefully(tmp_path, monkeypatch):
    """If session directory mkdir raises OSError, persist_audit_session logs warning without crashing."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=60, seed_real=5, seed_synth=6)
    _, up = _upload_pair(cl, r_df, s_df, "ReadOnlyDir")
    sid = up["session_id"]

    orig_mkdir = Path.mkdir

    def _deny_mkdir(self, *args, **kwargs):
        if sid in str(self):
            raise PermissionError("read-only filesystem")
        return orig_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", _deny_mkdir)
    # Should not raise
    services.persist_audit_session(sid)


# ---------------------------------------------------------------------------
# C. Discovery / Confirmation Integrity (WF-D16 + M2/M3 Cache Misses)
# ---------------------------------------------------------------------------

def test_C_m2_and_m3_cache_miss_value_parity_with_confirmation_split(tmp_path):
    """Evicting M2 and M3 caches reproduces identical confirmation-based outputs (never full real_df)."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=240, seed_real=11, seed_synth=12)
    _, up = _upload_pair(cl, r_df, s_df, "ConfirmParity")
    sid = up["session_id"]
    assert cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"}).status_code == 200

    m2_cached = cl.get(f"/api/local-reality-coverage/summary?session_id={sid}").get_json()
    m3_cached = cl.get(f"/api/authenticity-gap/summary?session_id={sid}").get_json()
    assert m2_cached["evaluation_mode"] == "split_discovery_confirmation"
    assert m3_cached["evaluation_mode"] == "split_discovery_confirmation"

    sess = services.get_session(sid)
    sess["local_reality_coverage_cache"] = None
    sess["gap_quantification_cache"] = None

    m2_recomp = cl.get(f"/api/local-reality-coverage/summary?session_id={sid}").get_json()
    m3_recomp = cl.get(f"/api/authenticity-gap/summary?session_id={sid}").get_json()

    # Metadata & exact computed values match cached confirmation-split results
    for k in ("evaluation_mode", "is_independent_confirmation", "discovery_row_count", "confirmation_row_count"):
        assert m2_recomp[k] == m2_cached[k]
        assert m3_recomp[k] == m3_cached[k]
    assert m2_recomp["summary_banner"] == m2_cached["summary_banner"]
    assert m2_recomp["flagged_cards"] == m2_cached["flagged_cards"]
    assert m3_recomp["audit_summary"] == m3_cached["audit_summary"]
    assert m3_recomp["findings"] == m3_cached["findings"]


def test_C_cache_miss_refuses_silent_fallback_to_full_real_df(tmp_path):
    """When split_random_state is missing or row counts drift, M2 & M3 fail explicitly instead of leaking full real_df."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_df, s_df = make_normal_mixed_pair(n=200, seed_real=13, seed_synth=14)
    _, up = _upload_pair(cl, r_df, s_df, "NoSilentFallback")
    sid = up["session_id"]
    assert cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"}).status_code == 200

    sess = services.get_session(sid)
    # Case 1: missing split_random_state
    saved_seed = sess["primary_report"]["split_random_state"]
    sess["primary_report"]["split_random_state"] = None
    sess["local_reality_coverage_cache"] = None
    sess["gap_quantification_cache"] = None

    m2_err = services.get_local_reality_coverage_summary(sid)
    m3_err = services.get_authenticity_gap_quantification_summary(sid)
    assert m2_err["error"] is True and m2_err["status"] == "confirmation_unavailable"
    assert m3_err["error"] is True and m3_err["status"] == "confirmation_unavailable"

    # Case 2: row count drift vs recorded discovery + confirmation split
    sess["primary_report"]["split_random_state"] = saved_seed
    sess["primary_report"]["confirmation_row_count"] = 999
    m2_drift = services.get_local_reality_coverage_summary(sid)
    m3_drift = services.get_authenticity_gap_quantification_summary(sid)
    assert m2_drift["error"] is True and m2_drift["status"] == "confirmation_unavailable"
    assert m3_drift["error"] is True and m3_drift["status"] == "confirmation_unavailable"


def test_C_exploratory_mode_cache_miss_and_repeat_audit_isolation(tmp_path):
    """Small dataset (<100 rows) keeps exploratory_in_sample across cache misses; repeat split audit stays disjoint."""
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_small, s_small = make_normal_mixed_pair(n=60, seed_real=15, seed_synth=16)
    _, up = _upload_pair(cl, r_small, s_small, "SmallExpl")
    sid = up["session_id"]
    assert cl.post("/api/audit/run", json={"session_id": sid, "target_column": "y"}).status_code == 200

    sess = services.get_session(sid)
    sess["local_reality_coverage_cache"] = None
    sess["gap_quantification_cache"] = None
    m2 = services.get_local_reality_coverage_summary(sid)
    m3 = services.get_authenticity_gap_quantification_summary(sid)
    assert m2["evaluation_mode"] == "exploratory_in_sample"
    assert m2["is_independent_confirmation"] is False
    assert m3["evaluation_mode"] == "exploratory_in_sample"
    assert m3["is_independent_confirmation"] is False

    # Split discovery/confirmation isolation check via helper
    r_big, s_big = make_normal_mixed_pair(n=200, seed_real=17, seed_synth=18)
    from sklearn.model_selection import train_test_split
    disc, conf_expected = train_test_split(r_big, test_size=0.5, random_state=42, stratify=r_big["y"])
    rep = {
        "evaluation_mode": "split_discovery_confirmation",
        "is_independent_confirmation": True,
        "discovery_row_count": len(disc),
        "confirmation_row_count": len(conf_expected),
        "split_random_state": 42,
        "split_test_size": 0.5,
        "split_stratify_column": "y",
    }
    conf_actual, err = services._resolve_confirmation_df(r_big, s_big, rep)
    assert err is None
    assert len(set(disc.index).intersection(set(conf_actual.index))) == 0
    pd.testing.assert_frame_equal(conf_actual, conf_expected)


# ---------------------------------------------------------------------------
# D. Report Overlap & Mapping Merge Edge Cases (WF-D20, WF-D21)
# ---------------------------------------------------------------------------

def test_D_markdown_overlap_edge_cases_and_valid_zero():
    """WF-D20: Missing/zero held-out count emits 'overlap % unavailable'; real zero remains '0.0% overlap'."""
    for overlap, held_out, expected_snippet in [
        (0, 100, "0 out of 100 test records (0.0% overlap)"),
        (None, 100, "overlap % unavailable"),
        (5, 0, "overlap % unavailable"),
        (25, 100, "25 out of 100 test records (25.0% overlap)"),
    ]:
        rep = CentralAuditReport("EdgeOverlap", False)
        rep.register_module_result("module_4_downstream_impact", {
            "status": "SUCCESS",
            "summary": {"edge_cases_assessed": 0},
            "model_performance": {
                "real_trained": {"f1": 0.8},
                "synthetic_trained": {"f1": 0.7},
                "test_record_count_held_out": held_out,
            },
            "edge_case_findings": [],
            "provenance_check": {"status": "CHECKED", "exact_record_overlap_count": overlap},
            "reliability_checks": {},
            "limitations": [],
        })
        assert expected_snippet in rep.generate_markdown()


def test_D_merge_column_mapping_preserves_unrelated_and_replaces_superseded():
    """WF-D21: Remapping a target column drops only superseded keys pointing to that target."""
    merged = services._merge_column_mapping(
        {"old_x1": "x1", "keep_x2": "x2"},
        {"new_x1": "x1"},
    )
    assert merged == {"keep_x2": "x2", "new_x1": "x1"}

"""Phase 2.2 final remediation regression tests covering FIN-01 through FIN-06.

Covers:
- FIN-01: Full-route session pinning, mutation concurrency, concurrent ingestion,
  _last_accessed initialization under lock, and exception-safe pin release.
- FIN-02: Static guard ensuring HF discovery and M1/M2/M3 dynamic sinks use escapeHtml().
- FIN-03: Sentinel normalization persistence & validation state consistency across
  revalidate, column mapping, exclude, audit run, reload, and removal of scratch key.
- FIN-04: Strict JSON object (dict) body validation returning HTTP 400 (never 500)
  for arrays, strings, numbers, booleans, null, and malformed JSON across POST routes.
- FIN-05: Synchronized HF download limit with AVISHKAR_MAX_UPLOAD_MB (default 15 MB)
  across backend and frontend.
- FIN-06: Per-session reload lock proving disk CSV I/O runs outside global _SESSION_LOCK,
  prevents duplicate concurrent reloads, prevents stale overwrites, and releases on error.
"""
from __future__ import annotations

import io
import json
import pathlib
import threading
import time
from typing import List
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from authenticity_gap.web import huggingface_service, services
from authenticity_gap.web.app import create_app


def _make_df(n: int = 40, seed: int = 0, with_sentinel: bool = False) -> pd.DataFrame:
    df = pd.DataFrame({
        "age": [20 + (i + seed) % 40 for i in range(n)],
        "workclass": (
            ["?" if i % 5 == 0 else ("Private" if i % 2 == 0 else "State-gov") for i in range(n)]
            if with_sentinel
            else ["Private" if (i + seed) % 2 == 0 else "State-gov" for i in range(n)]
        ),
        "y": [1 if (i + seed) % 3 == 0 else 0 for i in range(n)],
    })
    return df


def _upload_pair(client, real_df: pd.DataFrame, synth_df: pd.DataFrame, name: str = "p22"):
    return client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_df.to_csv(index=False).encode("utf-8")), f"{name}_r.csv"),
            "synth_file": (io.BytesIO(synth_df.to_csv(index=False).encode("utf-8")), f"{name}_s.csv"),
            "audit_name": name,
        },
        content_type="multipart/form-data",
    )


# ---------------------------------------------------------------------------
# FIN-01: Session pinning across all mutating routes & concurrent ingestion
# ---------------------------------------------------------------------------

def test_fin01_all_mutating_routes_pin_session_before_service_call(tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    r_up = _upload_pair(cl, _make_df(40, 0, with_sentinel=True), _make_df(40, 1, with_sentinel=True), "fin01_pin")
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]

    observed_pins: dict[str, int] = {}

    def _spy(name, orig):
        def wrapper(*args, **kwargs):
            with services._SESSION_LOCK:
                observed_pins[name] = services._SESSION_PINS.get(sid, 0)
            return orig(*args, **kwargs)
        return wrapper

    monkeypatch.setattr(services, "resolve_sentinels_with_details", _spy("sentinels", services.resolve_sentinels_with_details))
    monkeypatch.setattr(services, "resolve_column_mapping", _spy("mapping", services.resolve_column_mapping))
    monkeypatch.setattr(services, "resolve_exclude_column", _spy("exclude", services.resolve_exclude_column))
    monkeypatch.setattr(services, "resolve_type_conversion", _spy("type", services.resolve_type_conversion))
    monkeypatch.setattr(services, "update_reference_metadata", _spy("metadata", services.update_reference_metadata))
    monkeypatch.setattr(services, "revalidate_session", _spy("revalidate", services.revalidate_session))
    monkeypatch.setattr(services, "replace_session_dataset", _spy("replace", services.replace_session_dataset))

    assert cl.post("/api/validation/resolve/sentinels", json={"session_id": sid, "tokens": ["?"]}).status_code == 200
    assert cl.post("/api/validation/resolve/mapping", json={"session_id": sid, "mapping": {"age": "age"}}).status_code == 200
    assert cl.post("/api/validation/resolve/exclude", json={"session_id": sid, "column": "nonexistent_extra"}).status_code == 200
    assert cl.post("/api/validation/resolve/type", json={"session_id": sid, "column": "age", "target_type": "float64"}).status_code == 200
    assert cl.post("/api/reference/metadata", json={"session_id": sid, "metadata": {"population": "test"}}).status_code == 200
    assert cl.post("/api/validation/revalidate", json={"session_id": sid}).status_code == 200
    assert cl.post(
        "/api/validation/replace-dataset",
        data={
            "session_id": sid,
            "role": "synthetic",
            "file": (io.BytesIO(_make_df(42, 3).to_csv(index=False).encode("utf-8")), "rep.csv"),
        },
        content_type="multipart/form-data",
    ).status_code == 200

    # Also verify header-row route pins before mutation
    monkeypatch.setattr(services, "resolve_header_row_with_details", _spy("header_row", services.resolve_header_row_with_details))
    r_hr = cl.post("/api/validation/resolve/header-row", json={"session_id": sid, "role": "real", "header_row": 1})
    assert r_hr.status_code in (200, 400)  # pin must be held regardless of validation rejection

    for route_name, count in observed_pins.items():
        assert count >= 1, f"Expected session '{sid}' to be pinned during {route_name}, got {count}"
    assert sid not in services._SESSION_PINS


def test_fin01_concurrent_ingestion_and_eviction_no_errors_or_deadlocks(tmp_path, monkeypatch):
    monkeypatch.setenv("AVISHKAR_MAX_LOADED_SESSIONS", "1")
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})

    created_sids: List[str] = []
    lock = threading.Lock()
    errors: List[Exception] = []
    barrier = threading.Barrier(4)

    def ingest_worker(idx: int):
        try:
            barrier.wait(timeout=5.0)
            r_b = _make_df(40, idx).to_csv(index=False).encode("utf-8")
            s_b = _make_df(40, idx + 20).to_csv(index=False).encode("utf-8")
            res = services.create_and_ingest_custom_audit(
                audit_name=f"conc_{idx}",
                real_file_bytes=r_b,
                real_filename=f"r_{idx}.csv",
                synth_file_bytes=s_b,
                synth_filename=f"s_{idx}.csv",
            )
            sid = res["session_id"]
            with lock:
                created_sids.append(sid)
            assert services._AUDIT_SESSIONS[sid].get("_last_accessed", 0.0) > 0.0
            # Trigger concurrent eviction check
            services._evict_lru_session_dataframes()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=ingest_worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20.0)
        assert not t.is_alive(), "Deadlock detected during concurrent ingestion"

    assert not errors, f"Concurrent ingestion errors: {errors}"
    assert len(created_sids) == 4
    assert not services._SESSION_PINS


# ---------------------------------------------------------------------------
# FIN-02: Static defense-in-depth check on remaining HTML sinks
# ---------------------------------------------------------------------------

def test_fin02_static_js_escapes_hf_and_module_sinks():
    app_js = pathlib.Path("static/js/app.js").read_text(encoding="utf-8")
    required_escaped_patterns = [
        'escapeHtml(item.id)',
        'escapeHtml(item.author || "Community")',
        'escapeHtml(item.license)',
        'escapeHtml(query || domain)',
        'escapeHtml(r.rule)',
        'escapeHtml(r.dataset)',
        'escapeHtml(rel.feature_pair)',
        'escapeHtml(v.purpose || v.description)',
        'escapeHtml(v.evidence || "No specific evidence recorded.")',
        'escapeHtml(card.name)',
        'escapeHtml(conditionText)',
        'escapeHtml(f.feature_or_group)',
        'escapeHtml(f.gap_category)',
        'escapeHtml(item.title)',
        'escapeHtml(t.text)',
        'escapeHtml(callouts[0].bold)',
        'escapeHtml(col1)} and ${escapeHtml(col2)',
    ]
    for pat in required_escaped_patterns:
        assert pat in app_js, f"Missing expected escaped sink pattern in app.js: {pat}"


# ---------------------------------------------------------------------------
# FIN-03: Validation & sentinel normalization consistency across lifecycle
# ---------------------------------------------------------------------------

def test_fin03_sentinel_resolution_persists_across_revalidate_map_audit_and_reload(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    r_up = _upload_pair(cl, _make_df(45, 0, with_sentinel=True), _make_df(45, 1, with_sentinel=True), "fin03_sent")
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]

    # Initially Case 14 must be present
    assert any(f["case_number"] == 14 for f in r_up.get_json()["validation_report"]["findings"])

    # 1. Resolve '?' sentinels symmetrically
    r_res = cl.post("/api/validation/resolve/sentinels", json={"session_id": sid, "tokens": ["?"]})
    assert r_res.status_code == 200
    vr_after_resolve = r_res.get_json()["validation_report"]
    assert all(f["case_number"] != 14 for f in vr_after_resolve["findings"])

    # No mutable scratch key should remain on session dict
    sess = services.get_session(sid)
    assert "_resolved_profiles_payload" not in sess

    # Raw DataFrames must remain untouched (non-destructive)
    assert (sess["real_df"]["workclass"] == "?").sum() > 0
    assert (sess["synth_df"]["workclass"] == "?").sum() > 0

    # 2. Revalidate -> Case 14 must NOT reappear
    r_reval = cl.post("/api/validation/revalidate", json={"session_id": sid})
    assert r_reval.status_code == 200
    assert all(f["case_number"] != 14 for f in r_reval.get_json()["validation_report"]["findings"])

    # 3. Change column mapping (no-op same-name map) -> Case 14 must NOT reappear
    r_map = cl.post("/api/validation/resolve/mapping", json={"session_id": sid, "mapping": {"age": "age"}})
    assert r_map.status_code == 200
    assert all(f["case_number"] != 14 for f in r_map.get_json()["validation_report"]["findings"])

    # 4. Run full audit -> Case 14 must NOT reappear in persisted validation_report
    r_run = cl.post("/api/audit/run", json={"session_id": sid, "max_dimension": 1, "min_support": 5})
    assert r_run.status_code == 200
    sess_done = services.get_session(sid)
    assert all(f["case_number"] != 14 for f in sess_done["validation_report"]["findings"])
    schema_before_reload = list(sess_done["schema_comparison"])
    cases_before_reload = sorted(f["case_number"] for f in sess_done["validation_report"]["findings"])

    # 5. Simulate full disk reload (pop from _AUDIT_SESSIONS)
    with services._SESSION_LOCK:
        services._AUDIT_SESSIONS.pop(sid, None)
    reloaded = services.get_session(sid)
    assert reloaded is not None
    assert reloaded["sentinel_tokens"] == ["?"]
    assert reloaded["schema_comparison"] == schema_before_reload
    assert len(reloaded["schema_comparison"]) > 0
    cases_after_reload = sorted(f["case_number"] for f in reloaded["validation_report"]["findings"])
    assert cases_after_reload == cases_before_reload
    assert 14 not in cases_after_reload

    # Revalidate after reload -> still consistent, no Case 14
    r_reval2 = cl.post("/api/validation/revalidate", json={"session_id": sid})
    assert r_reval2.status_code == 200
    assert all(f["case_number"] != 14 for f in r_reval2.get_json()["validation_report"]["findings"])


def test_fin03_sentinel_validation_does_not_double_apply_mapping_or_exclusion(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    r_df = _make_df(45, 0, with_sentinel=True)
    s_df = _make_df(45, 1, with_sentinel=True).rename(columns={"workclass": "emp_class"})
    r_up = _upload_pair(cl, r_df, s_df, "fin03_map")
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]

    assert cl.post("/api/validation/resolve/mapping", json={"session_id": sid, "mapping": {"emp_class": "workclass"}}).status_code == 200
    r_sent = cl.post("/api/validation/resolve/sentinels", json={"session_id": sid, "tokens": ["?"]})
    assert r_sent.status_code == 200
    vr = r_sent.get_json()["validation_report"]
    # Case 14 resolved AND mapped column 'workclass' still aligned (not flagged missing!)
    assert all(f["case_number"] != 14 for f in vr["findings"])
    assert "workclass" in vr["harmonization_summary"]["aligned_features"]


# ---------------------------------------------------------------------------
# FIN-04: Strict JSON object (dict) body validation across POST routes
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("endpoint", [
    "/api/validation/resolve/mapping",
    "/api/validation/resolve/exclude",
    "/api/validation/resolve/type",
    "/api/validation/resolve/sentinels",
    "/api/validation/resolve/header-row",
    "/api/reference/metadata",
    "/api/validation/revalidate",
    "/api/public-datasets/retrieve",
    "/api/audit/run",
    "/api/downstream-utility/evaluate",
])
@pytest.mark.parametrize("bad_body", [
    "[1, 2, 3]",
    '"hello"',
    "123",
    "true",
    "null",
    "{malformed-json",
])
def test_fin04_json_routes_reject_non_dict_and_malformed_with_400(tmp_path, endpoint, bad_body):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r = cl.post(endpoint, data=bad_body, content_type="application/json")
    assert r.status_code == 400, f"{endpoint} with {bad_body!r} returned {r.status_code} instead of 400"
    assert r.get_json()["error"] is True


# ---------------------------------------------------------------------------
# FIN-05: Synchronized HF download limit with AVISHKAR_MAX_UPLOAD_MB
# ---------------------------------------------------------------------------

def test_fin05_hf_download_limit_matches_backend_and_frontend(monkeypatch):
    monkeypatch.delenv("AVISHKAR_MAX_UPLOAD_MB", raising=False)
    assert huggingface_service.get_max_download_bytes() == 15 * 1024 * 1024
    assert huggingface_service.get_max_download_bytes() == services.get_max_upload_bytes()

    monkeypatch.setenv("AVISHKAR_MAX_UPLOAD_MB", "7")
    assert huggingface_service.get_max_download_bytes() == 7 * 1024 * 1024
    assert huggingface_service.get_max_download_bytes() == services.get_max_upload_bytes()

    # Verify inspect_repository_files sets is_size_ok against configured 7 MB limit
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [
        {"type": "file", "path": "exact_7mb.csv", "size": 7 * 1024 * 1024},
        {"type": "file", "path": "over_7mb.csv", "size": 7 * 1024 * 1024 + 1},
    ]
    with patch.object(huggingface_service, "_get_with_retry", return_value=mock_resp):
        info = huggingface_service.inspect_repository_files("org/ds")
    by_name = {f["filename"]: f["is_size_ok"] for f in info["tabular_files"]}
    assert by_name["exact_7mb.csv"] is True
    assert by_name["over_7mb.csv"] is False

    # Verify retrieve_reference_dataset_file rejects file > 7 MB before download
    with patch.object(huggingface_service, "_get_with_retry", return_value=mock_resp):
        with pytest.raises(huggingface_service.DatasetTooLargeError, match="7 MB"):
            huggingface_service.retrieve_reference_dataset_file("org/ds", "over_7mb.csv")

    # Verify no stale hardcoded 25 MB literals in frontend HF inspector
    app_js = pathlib.Path("static/js/app.js").read_text(encoding="utf-8")
    assert "25 * 1024 * 1024" not in app_js
    assert "Exceeds 25 MB limit" not in app_js


# ---------------------------------------------------------------------------
# FIN-06: Disk CSV reload runs outside global _SESSION_LOCK & serializes per session
# ---------------------------------------------------------------------------

def test_fin06_slow_reload_does_not_block_other_session_and_serializes_same_session(tmp_path, monkeypatch):
    monkeypatch.setenv("AVISHKAR_MAX_LOADED_SESSIONS", "1")
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    sid_a = _upload_pair(cl, _make_df(40, 0), _make_df(40, 1), "fin06_a").get_json()["session_id"]
    sid_b = _upload_pair(cl, _make_df(40, 2), _make_df(40, 3), "fin06_b").get_json()["session_id"]

    # Evict sid_a so reloading it must hit _read_csv_flexible
    services.set_active_session_id(None)
    services._evict_lru_session_dataframes(protect_ids={sid_b})
    assert services._AUDIT_SESSIONS[sid_a]["real_df"] is None

    reload_started = threading.Event()
    allow_finish = threading.Event()
    read_calls: List[str] = []
    calls_lock = threading.Lock()
    orig_read = services._read_csv_flexible

    def slow_read(path_str: str):
        with calls_lock:
            read_calls.append(path_str)
        if sid_a in str(path_str) and pathlib.Path(path_str).name == "real.csv":
            reload_started.set()
            assert allow_finish.wait(timeout=10.0), "Timed out waiting for test release"
        return orig_read(path_str)

    monkeypatch.setattr(services, "_read_csv_flexible", slow_read)

    # Start TWO concurrent reloads of sid_a
    t1 = threading.Thread(target=services.get_session, args=(sid_a,))
    t2 = threading.Thread(target=services.get_session, args=(sid_a,))
    t1.start()
    assert reload_started.wait(timeout=5.0), "Reload of sid_a never entered slow_read"
    t2.start()

    # While sid_a is blocked inside disk I/O, accessing sid_b and pinning sid_b must NOT block!
    b_done = threading.Event()
    def access_b():
        with services.pin_session(sid_b):
            sb = services.get_session(sid_b)
            assert sb is not None and sb["real_df"] is not None
        b_done.set()

    tb = threading.Thread(target=access_b)
    tb.start()
    assert b_done.wait(timeout=3.0), "Global _SESSION_LOCK blocked unrelated session B during session A disk I/O!"
    tb.join(timeout=5.0)

    # Release sid_a reload
    allow_finish.set()
    t1.join(timeout=10.0)
    t2.join(timeout=10.0)

    # real.csv AND synth.csv of sid_a should each be read exactly ONCE (not twice!).
    # Unaltered sessions skip writing duplicate harmonized_*.csv and re-alias on reload.
    sid_a_real_reads = [p for p in read_calls if sid_a in str(p) and pathlib.Path(p).name == "real.csv"]
    sid_a_synth_reads = [p for p in read_calls if sid_a in str(p) and pathlib.Path(p).name == "synth.csv"]
    sid_a_harm_real_reads = [p for p in read_calls if sid_a in str(p) and pathlib.Path(p).name == "harmonized_real.csv"]
    assert len(sid_a_real_reads) == 1, f"Expected 1 reload of sid_a real.csv, got {len(sid_a_real_reads)}"
    assert len(sid_a_synth_reads) == 1, f"Expected 1 reload of sid_a synth.csv, got {len(sid_a_synth_reads)}"
    assert len(sid_a_harm_real_reads) == 0, f"Expected 0 reloads of unaltered harmonized_real.csv, got {len(sid_a_harm_real_reads)}"
    assert services._AUDIT_SESSIONS[sid_a]["real_df"] is not None
    assert services._AUDIT_SESSIONS[sid_a]["harmonized_real_df"] is services._AUDIT_SESSIONS[sid_a]["real_df"]
    assert sid_a not in services._SESSION_PINS


def test_fin06_reload_exception_releases_pin_and_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("AVISHKAR_MAX_LOADED_SESSIONS", "1")
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    sid_a = _upload_pair(cl, _make_df(40, 0), _make_df(40, 1), "fin06_err").get_json()["session_id"]
    sid_b = _upload_pair(cl, _make_df(40, 2), _make_df(40, 3), "fin06_ok").get_json()["session_id"]
    services.set_active_session_id(None)
    services._evict_lru_session_dataframes(protect_ids={sid_b})
    assert services._AUDIT_SESSIONS[sid_a]["real_df"] is None

    def boom(_path_str: str):
        raise OSError("Simulated disk failure")

    orig_read = services._read_csv_flexible
    monkeypatch.setattr(services, "_read_csv_flexible", boom)
    with pytest.raises(OSError, match="Simulated disk failure"):
        services.get_session(sid_a)

    # Pin and reload lock must both be released so subsequent reload succeeds cleanly
    assert sid_a not in services._SESSION_PINS
    monkeypatch.setattr(services, "_read_csv_flexible", orig_read)
    reloaded = services.get_session(sid_a)
    assert reloaded is not None and reloaded["real_df"] is not None

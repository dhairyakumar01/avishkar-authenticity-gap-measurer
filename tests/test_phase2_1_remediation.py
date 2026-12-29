"""Phase 2.1 targeted remediation regression tests covering REV-01 through REV-09.

Covers:
- REV-01: resolve_header_row / resolve_sentinels rebuild schema_comparison, prune stale
  transforms, and return refreshed profiles/previews.
- REV-02: Thread-safe LRU eviction & exception-safe pin_session under concurrent access.
- REV-03: replace_session_dataset enforces per-file, combined payload, estimated RAM,
  and role guards BEFORE mutating session state.
- REV-05: /api/validation/resolve/header-row rejects invalid header_row payloads with
  HTTP 400 (never HTTP 500).
- REV-06: _check_csv_duplicate_headers rejects real duplicates (including BOM-prefixed
  and quoted duplicates) while ignoring empty/trailing delimiters and delimiter fallbacks.
- REV-07: Module 3 quantify_authenticity_gaps preserves full 2D conjunction labels.
- REV-08: create_and_ingest_custom_audit runs detect_sentinel_missing_values once per
  dataset (2 total), not twice per dataset (4 total).
- REV-09: LF, CRLF, and mixed line-ending CSVs parse identically.
"""
from __future__ import annotations

import io
import threading
import time
from typing import List

import pandas as pd
import pytest

from authenticity_gap import data_preparation
from authenticity_gap.gap_quantification import quantify_authenticity_gaps
from authenticity_gap.web import services, validation_service
from authenticity_gap.web.app import create_app


def _make_df(n: int = 40, seed: int = 0) -> pd.DataFrame:
    return pd.DataFrame({
        "age": [20 + (i + seed) % 40 for i in range(n)],
        "group": ["A" if (i + seed) % 2 == 0 else "B" for i in range(n)],
        "y": [1 if (i + seed) % 3 == 0 else 0 for i in range(n)],
    })


def _upload_csv_pair(client, real_bytes: bytes, synth_bytes: bytes, name: str = "p21"):
    return client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_bytes), f"{name}_real.csv"),
            "synth_file": (io.BytesIO(synth_bytes), f"{name}_synth.csv"),
            "audit_name": name,
        },
        content_type="multipart/form-data",
    )


# ---------------------------------------------------------------------------
# REV-01: State rebuild, stale transform pruning, and profile payload refresh
# ---------------------------------------------------------------------------

def test_rev01_resolve_header_row_rebuilds_schema_and_prunes_stale_transforms(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    cols = ["ID", "LIMIT_BAL", "PAY_0", "PAY_AMT1", "default_flag"]
    banner_cols = ["Unnamed: 0", "X1", "X2", "X3", "Y"]
    rows = [cols] + [[i, 20000 + i * 100, 0, 500, i % 2] for i in range(40)]
    real_banner_df = pd.DataFrame(rows, columns=banner_cols)
    synth_df = pd.DataFrame(
        [[i, 21000 + i * 100, 0, 450, i % 2] for i in range(40)],
        columns=cols,
    )

    r_up = _upload_csv_pair(
        cl,
        real_banner_df.to_csv(index=False).encode("utf-8"),
        synth_df.to_csv(index=False).encode("utf-8"),
        "rev01_banner",
    )
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]

    # Inject stale transforms referencing pre-promotion column names
    sess = services.get_session(sid)
    sess["column_mapping"] = {"X1": "LIMIT_BAL", "LIMIT_BAL": "LIMIT_BAL"}
    sess["excluded_columns"] = ["Unnamed: 0", "ID"]
    sess["type_conversions"] = {"X2": "int64"}

    r_prom = cl.post(
        "/api/validation/resolve/header-row",
        json={"session_id": sid, "role": "real", "header_row": 1},
    )
    assert r_prom.status_code == 200
    body = r_prom.get_json()

    # Refreshed schema comparison and profile payloads must be returned
    assert "schema_comparison" in body
    schema_cols = {row["column"] for row in body["schema_comparison"]}
    assert set(cols).issubset(schema_cols)
    assert "Unnamed: 0" not in schema_cols
    assert "X1" not in schema_cols
    assert body["real_profile"]["rows"] == 40
    assert body["synth_profile"]["rows"] == 40
    assert "real_meta" in body and "synth_meta" in body
    assert "real_preview" in body and "synth_preview" in body

    # Stale transforms referencing removed columns must be pruned; valid ones kept
    sess_after = services.get_session(sid)
    assert "X1" not in sess_after["column_mapping"]
    assert "Unnamed: 0" not in sess_after["excluded_columns"]
    assert "ID" in sess_after["excluded_columns"]
    assert "X2" not in sess_after["type_conversions"]


def test_rev01_resolve_sentinels_returns_refreshed_profiles_and_preserves_raw(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    real_df = pd.DataFrame({
        "workclass": ["Private", "?", "State-gov", "Private"] * 10,
        "age": [25, 30, 35, 40] * 10,
    })
    synth_df = pd.DataFrame({
        "workclass": ["Private", "State-gov", "?", "Private"] * 10,
        "age": [26, 31, 36, 41] * 10,
    })

    r_up = _upload_csv_pair(
        cl,
        real_df.to_csv(index=False).encode("utf-8"),
        synth_df.to_csv(index=False).encode("utf-8"),
        "rev01_sent",
    )
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]

    r_res = cl.post(
        "/api/validation/resolve/sentinels",
        json={"session_id": sid, "tokens": ["?"]},
    )
    assert r_res.status_code == 200
    body = r_res.get_json()
    assert "schema_comparison" in body
    assert body["real_profile"]["suspected_sentinel_cells"] == 0
    assert body["synth_profile"]["suspected_sentinel_cells"] == 0
    assert body["real_profile"]["total_missing_cells"] == 10
    assert body["synth_profile"]["total_missing_cells"] == 10
    assert "workclass" in body["real_profile"]["columns_with_missing"]
    assert "workclass" in body["synth_profile"]["columns_with_missing"]
    assert "real_meta" in body and "synth_meta" in body
    assert "real_preview" in body and "synth_preview" in body
    assert all(f["case_number"] != 14 for f in body["validation_report"]["findings"])

    # Raw datasets remain untouched
    sess = services.get_session(sid)
    assert (sess["real_df"]["workclass"] == "?").sum() == 10
    assert (sess["synth_df"]["workclass"] == "?").sum() == 10


# ---------------------------------------------------------------------------
# REV-02: Thread safety & exception-safe pinning around LRU eviction
# ---------------------------------------------------------------------------

def test_rev02_pin_session_exception_safe_and_protects_under_concurrency(tmp_path, monkeypatch):
    monkeypatch.setenv("AVISHKAR_MAX_LOADED_SESSIONS", "1")
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    sids: List[str] = []
    for i in range(4):
        r = _upload_csv_pair(
            cl,
            _make_df(40, i).to_csv(index=False).encode("utf-8"),
            _make_df(40, i + 10).to_csv(index=False).encode("utf-8"),
            f"rev02_{i}",
        )
        assert r.status_code == 201
        sids.append(r.get_json()["session_id"])

    target_sid = sids[0]
    services.set_active_session_id(None)

    # Exception inside pin_session must always release the pin
    with pytest.raises(RuntimeError, match="boom"):
        with services.pin_session(target_sid):
            assert services._SESSION_PINS.get(target_sid) == 1
            raise RuntimeError("boom")
    assert target_sid not in services._SESSION_PINS

    # While pinned, concurrent eviction/get_session calls must NEVER clear target_sid DataFrames
    errors: List[Exception] = []
    stop_evt = threading.Event()
    pin_ready = threading.Event()

    def holder():
        try:
            with services.pin_session(target_sid):
                sess = services.get_session(target_sid)
                assert sess is not None and sess["real_df"] is not None
                pin_ready.set()
                while not stop_evt.is_set():
                    assert services._AUDIT_SESSIONS[target_sid]["real_df"] is not None
                    assert services._AUDIT_SESSIONS[target_sid]["synth_df"] is not None
                    time.sleep(0.002)
        except Exception as exc:
            errors.append(exc)
            pin_ready.set()

    def churner(idx: int):
        try:
            pin_ready.wait(timeout=5.0)
            for j in range(15):
                other = sids[1 + (idx + j) % 3]
                services.get_session(other)
                services._evict_lru_session_dataframes(protect_ids={other})
        except Exception as exc:
            errors.append(exc)

    t_hold = threading.Thread(target=holder)
    churners = [threading.Thread(target=churner, args=(i,)) for i in range(4)]
    t_hold.start()
    for t in churners:
        t.start()
    for t in churners:
        t.join(timeout=15.0)
    stop_evt.set()
    t_hold.join(timeout=15.0)

    assert not errors, f"Concurrent errors encountered: {errors}"
    assert target_sid not in services._SESSION_PINS
    assert services._AUDIT_SESSIONS[target_sid]["real_df"] is not None

    # After unpinning, eviction may proceed and lazy reload restores target_sid
    services.get_session(sids[3])
    services._evict_lru_session_dataframes(protect_ids={sids[3]})
    assert services._AUDIT_SESSIONS[target_sid]["real_df"] is None
    reloaded = services.get_session(target_sid)
    assert reloaded is not None and reloaded["real_df"] is not None
    assert len(reloaded["real_df"]) == 40


# ---------------------------------------------------------------------------
# REV-03: replace_session_dataset admission guards & integrity preservation
# ---------------------------------------------------------------------------

def test_rev03_replace_session_dataset_guards_preserve_existing_session(tmp_path, monkeypatch):
    monkeypatch.setenv("AVISHKAR_MAX_UPLOAD_MB", "1")
    monkeypatch.setenv("AVISHKAR_MAX_TOTAL_UPLOAD_MB", "2")
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    orig_real = _make_df(40, 0)
    orig_synth = _make_df(40, 1)
    r_up = _upload_csv_pair(
        cl,
        orig_real.to_csv(index=False).encode("utf-8"),
        orig_synth.to_csv(index=False).encode("utf-8"),
        "rev03",
    )
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]

    # 1. Invalid role
    r_role = cl.post(
        "/api/validation/replace-dataset",
        data={
            "session_id": sid,
            "role": "invalid",
            "file": (io.BytesIO(orig_real.to_csv(index=False).encode("utf-8")), "bad.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r_role.status_code == 400

    # 2. Per-file size limit (> 1 MB) -> HTTP 413
    oversized = b"a,b\n" + (b"1,2\n" * 300_000)  # ~1.2 MB
    r_big = cl.post(
        "/api/validation/replace-dataset",
        data={
            "session_id": sid,
            "role": "synthetic",
            "file": (io.BytesIO(oversized), "big.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r_big.status_code == 413

    # 3. Combined payload guard (> total cap with per-file allowed)
    monkeypatch.setattr(services, "get_max_upload_bytes", lambda: 10 * 1024 * 1024)
    monkeypatch.setattr(services, "get_max_total_upload_bytes", lambda: 100)
    r_total = cl.post(
        "/api/validation/replace-dataset",
        data={
            "session_id": sid,
            "role": "synthetic",
            "file": (io.BytesIO(_make_df(40, 2).to_csv(index=False).encode("utf-8")), "tot.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r_total.status_code == 400
    assert "total limit" in r_total.get_json()["message"].lower()

    # 4. Estimated RAM guard
    monkeypatch.setattr(services, "get_max_total_upload_bytes", lambda: 20 * 1024 * 1024)
    monkeypatch.setattr(services, "get_max_estimated_ram_bytes", lambda: 100)
    r_ram = cl.post(
        "/api/validation/replace-dataset",
        data={
            "session_id": sid,
            "role": "synthetic",
            "file": (io.BytesIO(_make_df(40, 3).to_csv(index=False).encode("utf-8")), "ram.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r_ram.status_code == 400
    assert "estimated dataset memory" in r_ram.get_json()["message"].lower()

    # Session integrity MUST remain untouched after every rejected replacement
    sess = services.get_session(sid)
    assert sess["dataset_version"] == 1
    assert sess["synth_filename"] == "rev03_synth.csv"
    assert len(sess["synth_df"]) == 40

    # 5. Valid replacement succeeds and increments dataset_version
    monkeypatch.setattr(services, "get_max_estimated_ram_bytes", lambda: 180 * 1024 * 1024)
    new_synth = _make_df(55, 7)
    r_ok = cl.post(
        "/api/validation/replace-dataset",
        data={
            "session_id": sid,
            "role": "synthetic",
            "file": (io.BytesIO(new_synth.to_csv(index=False).encode("utf-8")), "new_synth.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r_ok.status_code == 200
    sess_after = services.get_session(sid)
    assert sess_after["dataset_version"] == 2
    assert sess_after["synth_filename"] == "new_synth.csv"
    assert len(sess_after["synth_df"]) == 55


# ---------------------------------------------------------------------------
# REV-05: Strict header_row validation (HTTP 400, never HTTP 500)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_value", ["abc", None, True, False, 1.5, 0, -1, 2])
def test_rev05_header_row_rejects_invalid_values_with_400(tmp_path, bad_value):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    r_up = _upload_csv_pair(
        cl,
        _make_df(40, 0).to_csv(index=False).encode("utf-8"),
        _make_df(40, 1).to_csv(index=False).encode("utf-8"),
        "rev05",
    )
    sid = r_up.get_json()["session_id"]

    r = cl.post(
        "/api/validation/resolve/header-row",
        json={"session_id": sid, "role": "real", "header_row": bad_value},
    )
    assert r.status_code == 400, f"Expected 400 for header_row={bad_value!r}, got {r.status_code}"
    assert r.get_json()["error"] is True


def test_rev05_header_row_malformed_json_returns_400(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r = cl.post(
        "/api/validation/resolve/header-row",
        data="{not-json",
        content_type="application/json",
    )
    assert r.status_code == 400
    assert r.get_json()["error"] is True


# ---------------------------------------------------------------------------
# REV-06: CSV duplicate header detection edge cases
# ---------------------------------------------------------------------------

def test_rev06_duplicate_header_edge_cases():
    # Real duplicate headers MUST be rejected
    with pytest.raises(ValueError, match="duplicate column names"):
        services.parse_uploaded_file(b"age,age,y\n1,2,0\n3,4,1\n", "dup.csv")

    # BOM-prefixed duplicate MUST be rejected
    with pytest.raises(ValueError, match="duplicate column names"):
        services.parse_uploaded_file("\ufeffage,age,y\n1,2,0\n3,4,1\n".encode("utf-8"), "bom_dup.csv")

    # Quoted duplicate with comma inside MUST be rejected
    with pytest.raises(ValueError, match="duplicate column names"):
        services.parse_uploaded_file(b'"a,1","a,1",b\n1,2,3\n4,5,6\n', "quoted_dup.csv")

    # Trailing empty delimiters MUST NOT false-positive
    df_trail = services.parse_uploaded_file(b"a;b;;\n1;2;;\n3;4;;\n", "trailing_empty.csv")
    assert list(df_trail.columns[:2]) == ["a", "b"]
    assert len(df_trail) == 2

    # Leading empty delimiters MUST NOT false-positive
    df_lead = services.parse_uploaded_file(b";a;b\n;1;2\n;3;4\n", "leading_empty.csv")
    assert "a" in df_lead.columns and "b" in df_lead.columns
    assert len(df_lead) == 2

    # Multiple empty delimiters MUST NOT false-positive
    df_multi = services.parse_uploaded_file(b"a;;b;;\n1;;2;;\n3;;4;;\n", "multi_empty.csv")
    assert "a" in df_multi.columns and "b" in df_multi.columns
    assert len(df_multi) == 2

    # Clean semicolon and comma files parse cleanly
    df_semi = services.parse_uploaded_file(b"a;b;c\n1;2;3\n4;5;6\n", "semi.csv")
    assert list(df_semi.columns) == ["a", "b", "c"]
    df_comma = services.parse_uploaded_file(b"a,b,c\n1,2,3\n4,5,6\n", "comma.csv")
    assert list(df_comma.columns) == ["a", "b", "c"]


# ---------------------------------------------------------------------------
# REV-07: Module 3 preserves full 2D conjunction label
# ---------------------------------------------------------------------------

def test_rev07_module3_preserves_full_2d_conjunction_label():
    real_df = _make_df(60, 0)
    synth_df = _make_df(60, 5)
    label_2d = "pay 4: <= -1.0 & bill amt3: <= 2650.8"
    local_coverage = {
        "flagged_cards": [
            {
                "rank": 1,
                "name": label_2d,
                "definition": "pay_4 <= -1.0 AND bill_amt3 <= 2650.8",
                "diff_pts": 8.5,
                "real_pct": 14.0,
                "synth_pct": 5.5,
                "relative_gap_pct": 60.7,
                "evidence_strength": "Strong",
                "real_count": 8,
                "synth_count": 3,
                "details": {"ci_diff_95": [0.02, 0.15]},
            }
        ]
    }
    res = quantify_authenticity_gaps(real_df, synth_df, local_coverage=local_coverage)
    groups = res.get("groups_findings") or res.get("categories", {}).get("groups_less_represented", {}).get("findings", [])
    matching = [f for f in groups if f.get("id") == "finding_group_1"]
    if not matching:
        # Also search flat findings list if structured differently
        matching = [f for f in res.get("findings", []) if f.get("id") == "finding_group_1"]
    assert len(matching) == 1
    assert matching[0]["feature"] == label_2d
    assert "&" in matching[0]["feature"]


# ---------------------------------------------------------------------------
# REV-08: Single-pass sentinel scan during upload/ingestion
# ---------------------------------------------------------------------------

def test_rev08_upload_scans_sentinels_once_per_dataset(tmp_path, monkeypatch):
    calls: List[int] = []
    orig_fn = data_preparation.detect_sentinel_missing_values

    def wrapped(*args, **kwargs):
        calls.append(len(calls) + 1)
        return orig_fn(*args, **kwargs)

    monkeypatch.setattr(data_preparation, "detect_sentinel_missing_values", wrapped)

    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r = _upload_csv_pair(
        cl,
        _make_df(40, 0).to_csv(index=False).encode("utf-8"),
        _make_df(40, 1).to_csv(index=False).encode("utf-8"),
        "rev08",
    )
    assert r.status_code == 201
    # Exactly 1 scan for real + 1 scan for synthetic = 2 total (NOT 4)
    assert len(calls) == 2, f"Expected 2 sentinel scans (1 per dataset), got {len(calls)}"


# ---------------------------------------------------------------------------
# REV-09: LF, CRLF, and mixed line-ending CSVs parse identically
# ---------------------------------------------------------------------------

def test_rev09_line_endings_parse_identically():
    rows = ["age,group,y", "25,A,1", "30,B,0", "35,A,1"]
    lf = ("\n".join(rows) + "\n").encode("utf-8")
    crlf = ("\r\n".join(rows) + "\r\n").encode("utf-8")
    mixed = b"age,group,y\n25,A,1\r\n30,B,0\n35,A,1\r\n"

    df_lf = services.parse_uploaded_file(lf, "lf.csv")
    df_crlf = services.parse_uploaded_file(crlf, "crlf.csv")
    df_mixed = services.parse_uploaded_file(mixed, "mixed.csv")

    pd.testing.assert_frame_equal(df_lf, df_crlf)
    pd.testing.assert_frame_equal(df_lf, df_mixed)

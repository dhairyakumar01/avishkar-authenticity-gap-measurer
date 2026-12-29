"""Phase 2 Wave 2 regression tests:
- LIVE-D04: Literal '?' sentinel detection (non-destructive) + opt-in symmetric normalization + negative tests
- LIVE-D07: Excel banner-row detection & promotion + Case 3 1-to-1 safe matcher (no 'PAY_0 -> Y' noise)
- LIVE-D10: int64 vs float64 treated as compatible numeric family in schema_comparison
- LIVE-D11: Duplicate CSV headers rejected with HTTP 400 (never silently renamed to age.1)
"""
from __future__ import annotations

import io
import numpy as np
import pandas as pd
import pytest

from authenticity_gap.data_preparation import detect_sentinel_missing_values, profile_dataset
from authenticity_gap.web import services, validation_service
from authenticity_gap.web.app import create_app


def test_sentinel_detection_and_negative_guards():
    df = pd.DataFrame({
        "workclass": ["Private", "?", "Self-emp", "?", "State-gov"] * 10,
        "valid_flag": ["No", "Yes", "No", "Yes", "No"] * 10,
        "num_sentinel": [-1, 0, 5, 10, -1] * 10,
        "clean_cat": ["A", "B", "C", "D", "E"] * 10,
    })
    prof = profile_dataset(df)
    assert prof.suspected_sentinel_missing_counts == {"workclass": {"?": 20}}
    assert prof.total_suspected_sentinel_cells == 20
    # Input DataFrame must remain untouched
    assert (df["workclass"] == "?").sum() == 20
    # Negative guards: 'No' and numeric -1 must NOT be flagged
    assert "valid_flag" not in prof.suspected_sentinel_missing_counts
    assert "num_sentinel" not in prof.suspected_sentinel_missing_counts


def test_opt_in_symmetric_sentinel_normalization_via_api(tmp_path):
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
    r_up = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_df.to_csv(index=False).encode()), "adult_r.csv"),
            "synth_file": (io.BytesIO(synth_df.to_csv(index=False).encode()), "adult_s.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r_up.status_code == 201
    up = r_up.get_json()
    sid = up["session_id"]
    vr = up["validation_report"]
    case14 = [f for f in vr["findings"] if f["case_number"] == 14]
    assert len(case14) == 1
    assert case14[0]["evidence"]["real_sentinel_total"] == 10
    assert case14[0]["evidence"]["synthetic_sentinel_total"] == 10

    # Refuse forbidden valid categorical labels
    r_bad = cl.post("/api/validation/resolve/sentinels", json={"session_id": sid, "tokens": ["No"]})
    assert r_bad.status_code == 400

    # Normalize '?' symmetrically on working copies only
    r_ok = cl.post("/api/validation/resolve/sentinels", json={"session_id": sid, "tokens": ["?"]})
    assert r_ok.status_code == 200
    sess = services.get_session(sid)
    assert (sess["real_df"]["workclass"] == "?").sum() == 10  # raw untouched
    assert (sess["synth_df"]["workclass"] == "?").sum() == 10  # raw untouched
    assert sess["harmonized_real_df"]["workclass"].isna().sum() == 10
    assert sess["harmonized_synth_df"]["workclass"].isna().sum() == 10
    # Case 14 warning cleared on harmonized validation report
    vr_after = r_ok.get_json()["validation_report"]
    assert all(f["case_number"] != 14 for f in vr_after["findings"])


def test_case3_rejects_single_char_y_noise_and_detects_banner_row(tmp_path):
    # Mimic default_of_credit_card_clients.xls row 0 banner vs synthetic CSV headers
    cols = ["ID", "LIMIT_BAL", "PAY_0", "PAY_2", "PAY_3", "PAY_AMT1", "default payment next month"]
    fake_xls_cols = ["Unnamed: 0", "X1", "X2", "X3", "X4", "X5", "Y"]
    rows = [cols] + [[i, 20000 + i * 100, 0, 0, 0, 500, i % 2] for i in range(40)]
    real_banner_df = pd.DataFrame(rows, columns=fake_xls_cols)
    synth_df = pd.DataFrame([[i, 21000 + i * 100, 0, 0, 0, 450, i % 2] for i in range(40)], columns=cols)

    vr = validation_service.evaluate_dataset_validation("banner_test", real_banner_df, synth_df)
    # Case 3 must NOT propose 'PAY_0 -> Y' etc.
    c3 = [f for f in vr["findings"] if f["case_number"] == 3]
    assert len(c3) == 0
    # Case 15 must detect misplaced header row
    c15 = [f for f in vr["findings"] if f["case_number"] == 15]
    assert len(c15) == 1
    assert c15[0]["evidence"]["role"] == "real"
    assert c15[0]["evidence"]["row0_overlap_count"] == len(cols)

    # Promote via API end-to-end
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    r_up = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_banner_df.to_csv(index=False).encode()), "banner_r.csv"),
            "synth_file": (io.BytesIO(synth_df.to_csv(index=False).encode()), "synth_s.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r_up.status_code == 201
    sid = r_up.get_json()["session_id"]
    r_prom = cl.post("/api/validation/resolve/header-row", json={"session_id": sid, "role": "real", "header_row": 1})
    assert r_prom.status_code == 200
    vr_post = r_prom.get_json()["validation_report"]
    assert vr_post["validation_status"] != "blocked"
    assert len(vr_post["harmonization_summary"]["aligned_features"]) == len(cols)


def test_duplicate_csv_headers_rejected_http_400(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    dup_csv = b"age,age,school,y\n18,19,GP,1\n20,21,MS,0\n" * 20
    clean_csv = b"age,school,y\n18,GP,1\n20,MS,0\n" * 20
    r = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(dup_csv), "dup_r.csv"),
            "synth_file": (io.BytesIO(clean_csv), "clean_s.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r.status_code == 400
    assert "duplicate column names" in r.get_json()["message"].lower()


def test_int64_vs_float64_marked_numeric_compatible(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()
    real_df = pd.DataFrame({"age": pd.Series([20, 30, 40, 50] * 10, dtype="int64"), "g": ["A", "B"] * 20})
    synth_df = pd.DataFrame({"age": pd.Series([20.0, 30.0, 40.0, 50.0] * 10, dtype="float64"), "g": ["A", "B"] * 20})
    r = cl.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(real_df.to_csv(index=False).encode()), "r.csv"),
            "synth_file": (io.BytesIO(synth_df.to_csv(index=False).encode()), "s.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r.status_code == 201
    comp = {row["column"]: row for row in r.get_json()["schema_comparison"]}
    assert comp["age"]["status"] == "MATCH"
    assert comp["age"]["norm_status"] == "numeric_compatible"

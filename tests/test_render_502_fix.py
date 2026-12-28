"""
Regression tests for Render production HTTP 502 OOM fix:
1. Importing the Flask web app must NOT eagerly load SDV / PyTorch (~194 MB RSS regression guard).
2. Lazy PEP 562 package exports remain backwards-compatible.
3. Vectorized SipHash + exact confirmation overlap produces exact counts with zero false positives.
4. Unexpected API exceptions return structured JSON (never HTML, no leaked stack traces).
5. Invalid / empty / unsupported uploads return clean 400 JSON errors.
"""
from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

from authenticity_gap.web.app import create_app
from authenticity_gap.web.validation_service import _evaluate_exact_record_overlap


def test_web_app_import_does_not_load_sdv_or_torch():
    """Subprocess guard ensuring web startup stays lightweight for 512 MB containers."""
    repo_root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root / "src")
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from authenticity_gap.web.app import create_app; "
            "assert 'sdv' not in sys.modules, 'sdv loaded eagerly!'; "
            "assert 'torch' not in sys.modules, 'torch loaded eagerly!'; "
            "print('OK')",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"STDOUT={proc.stdout}\nSTDERR={proc.stderr}"
    assert "OK" in proc.stdout


def test_lazy_package_exports_remain_compatible():
    import authenticity_gap

    assert callable(authenticity_gap.evaluate_global_fidelity)
    assert callable(authenticity_gap.quantify_authenticity_gaps)
    assert callable(authenticity_gap.evaluate_local_gaps)
    assert callable(authenticity_gap.profile_dataset)
    assert "fit_synthesizer" in authenticity_gap.__all__


def test_exact_record_overlap_hash_prefilter_exactness():
    df_real = pd.DataFrame({
        "a": [1, 2, 3, 4],
        "b": ["x", "y", "z", None],
    })
    df_synth = pd.DataFrame({
        "a": [2, 4, 5, 2],
        "b": ["y", None, "w", "y"],
    })
    res = _evaluate_exact_record_overlap(df_real, df_synth, ["a", "b"])
    assert res["exact_matches_count"] == 3  # (2,y), (4,None), (2,y)

    res_none = _evaluate_exact_record_overlap(
        pd.DataFrame({"a": [10]}),
        pd.DataFrame({"a": [20]}),
        ["a"],
    )
    assert res_none["exact_matches_count"] == 0


def test_api_unhandled_exception_returns_structured_json(tmp_path):
    app = create_app({"HISTORY_DIR": str(tmp_path / "hist"), "TESTING": False})

    @app.route("/api/_test_boom")
    def _boom():
        raise RuntimeError("sensitive internal detail")

    client = app.test_client()
    resp = client.get("/api/_test_boom")
    assert resp.status_code == 500
    assert resp.is_json
    body = resp.get_json()
    assert body["error"] is True
    assert "sensitive internal detail" not in body["message"]
    assert "Traceback" not in body["message"]


def test_upload_error_cases_return_clean_json(tmp_path):
    app = create_app({"HISTORY_DIR": str(tmp_path / "hist"), "TESTING": True})
    client = app.test_client()

    # Empty 0-byte CSV
    r1 = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(b""), "empty.csv"),
            "synth_file": (io.BytesIO(b"a,b\n1,2\n"), "s.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r1.status_code == 400 and r1.is_json and r1.get_json()["error"] is True

    # Unsupported extension
    r2 = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(b"binary"), "notes.txt"),
            "synth_file": (io.BytesIO(b"a,b\n1,2\n"), "s.csv"),
        },
        content_type="multipart/form-data",
    )
    assert r2.status_code == 400 and r2.is_json and r2.get_json()["error"] is True

    # Missing file
    r3 = client.post("/api/audit/upload", data={}, content_type="multipart/form-data")
    assert r3.status_code == 400 and r3.is_json and r3.get_json()["error"] is True

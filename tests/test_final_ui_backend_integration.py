"""Integration tests verifying unified UI + scientifically remediated backend release."""
from __future__ import annotations

import io
import numpy as np
import pandas as pd
from pypdf import PdfReader

from authenticity_gap.web.app import create_app


def _csv_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_csv(buf, index=False)
    return buf.getvalue()


def test_spa_routes_and_upload_limits(tmp_path):
    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    for route in ("/", "/home", "/results", "/profile", "/history", "/modules/global-fidelity", "/modules/local-coverage", "/modules/authenticity-gap", "/modules/downstream-utility", "/modules/robustness"):
        resp = cl.get(route)
        assert resp.status_code == 200, f"Route {route} returned {resp.status_code}"
        html = resp.get_data(as_text=True)
        assert "cfgTargetColumn" in html
        assert "cfgPositiveLabel" in html
        assert "navItemProfile" in html
        assert "mod5PdfPreviewFrame" in html
        assert 'onchange="window.switchActiveAuditSession' not in html
        assert "Up to 25 MB" in html

    # Unknown API route still 404 JSON
    assert cl.get("/api/does-not-exist").status_code == 404

    health = cl.get("/api/health").get_json()
    assert health["max_upload_mb"] == 25
    assert health["max_total_upload_mb"] == 50


def test_unified_auto_discover_vs_skip_and_8page_scientific_pdf(tmp_path):
    rng = np.random.default_rng(77)
    n = 160
    x1 = rng.normal(size=n)
    x2 = rng.normal(size=n)
    real_df = pd.DataFrame({
        "age": np.round(40 + 10 * x1, 1),
        "income_score": np.round(100 + 20 * x2, 1),
        "segment": rng.choice(["A", "B"], size=n),
        "approved": np.where(x1 + 0.4 * x2 > 0, "yes", "no"),
    })
    synth_df = real_df.sample(n=n + 40, replace=True, random_state=7).reset_index(drop=True)
    synth_df["age"] = np.round(synth_df["age"] + rng.normal(0, 0.3, size=len(synth_df)), 1)
    synth_df["income_score"] = np.round(synth_df["income_score"] + rng.normal(0, 0.5, size=len(synth_df)), 1)

    app = create_app({"TESTING": True, "HISTORY_DIR": str(tmp_path)})
    cl = app.test_client()

    up = cl.post("/api/audit/upload", data={
        "audit_name": "Unified Integration Test",
        "real_file": (io.BytesIO(_csv_bytes(real_df)), "real.csv"),
        "synth_file": (io.BytesIO(_csv_bytes(synth_df)), "synth.csv"),
    }, content_type="multipart/form-data")
    assert up.status_code == 201
    sid = up.get_json()["session_id"]

    # Explicit opt-in auto_discover_target=True runs M4 automatically & produces size-matched headline
    run = cl.post("/api/audit/run", json={
        "session_id": sid,
        "max_dimension": 1,
        "min_support": 10,
        "auto_discover_target": True,
    })
    assert run.status_code == 200
    util = cl.get(f"/api/controlled-experiments/utility?session_id={sid}").get_json()
    assert util["status"] == "completed"
    assert util["auto_selected"] is True
    assert util["target_column"] == "approved"
    assert util["comparison_basis"] == "size_matched"
    assert "uncertainty_note" in util

    # Formal 8-page A4 PDF contains scientific remediation disclosures
    pdf_resp = cl.get(f"/api/reports/pdf?session_id={sid}")
    assert pdf_resp.status_code == 200
    reader = PdfReader(io.BytesIO(pdf_resp.data))
    assert len(reader.pages) == 8
    full_txt = " ".join(" ".join((p.extract_text() or "").split()) for p in reader.pages)
    assert "CatAssocErr" in full_txt
    assert "size-matched" in full_txt.lower()
    assert "single held-out evaluation split" in full_txt.lower()
    assert "never classified as statistically supported equivalence" in full_txt.lower()
    assert "approved" in full_txt

    # Profile/history endpoint lists the completed session
    sess_list = cl.get("/api/audit/sessions").get_json()["sessions"]
    assert any(s["id"] == sid for s in sess_list)

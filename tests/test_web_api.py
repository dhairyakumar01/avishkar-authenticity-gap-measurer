"""
Unit and integration tests for Avishkar Flask REST API endpoints.
"""

from __future__ import annotations

import pytest
from authenticity_gap.web.app import create_app


@pytest.fixture
def client():
    """Create test client for Flask application."""
    app = create_app({"TESTING": True})
    with app.test_client() as client:
        yield client


def test_api_dataset_provenance(client):
    """Test /api/dataset/provenance endpoint."""
    resp = client.get("/api/dataset/provenance")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["train_rows"] == 36168
    assert data["holdout_rows"] == 9043
    assert data["synthetic_rows"] == 500
    assert data["feature_count"] == 17
    assert data["has_data"] is True


def test_api_overview_kpis(client):
    """Test /api/overview/kpis endpoint."""
    resp = client.get("/api/overview/kpis")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["total_candidates"] == 2267
    assert data["missing_count"] == 11
    assert data["underrepresented_count"] == 96
    assert data["equivalence_count"] == 393


def test_api_local_gaps_pagination(client):
    """Test /api/local-gaps default pagination and schema."""
    resp = client.get("/api/local-gaps?page=1&page_size=20")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["total"] == 2267
    assert data["page"] == 1
    assert data["page_size"] == 20
    assert len(data["data"]) == 20
    first = data["data"][0]
    assert "id" in first
    assert "description" in first
    assert "status" in first
    assert "ci_lower_95" in first
    assert "ci_upper_95" in first


def test_api_local_gaps_filtering_and_search(client):
    """Test /api/local-gaps status filtering, dimension filtering, and search."""
    # Filter by status
    resp = client.get("/api/local-gaps?status=statistically_supported_missing")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["total"] == 11
    assert all(x["status"] == "statistically_supported_missing" for x in data["data"])

    # Filter by dimension
    resp_1d = client.get("/api/local-gaps?dimension=1")
    assert resp_1d.status_code == 200
    assert all(x["dimension"] == 1 for x in resp_1d.get_json()["data"])

    # Search query
    resp_search = client.get("/api/local-gaps?search=blue-collar")
    assert resp_search.status_code == 200
    assert any("blue-collar" in x["description"].lower() for x in resp_search.get_json()["data"])


def test_api_local_gap_detail(client):
    """Test /api/local-gaps/<id> detail and 404 behavior."""
    resp = client.get("/api/local-gaps/1D_job_blue-collar")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["subgroup"]["subgroup_id"] == "1D_job_blue-collar"
    assert "reference_count" in data

    resp_404 = client.get("/api/local-gaps/non_existent_subgroup_xyz")
    assert resp_404.status_code == 404
    assert resp_404.get_json()["error"] is True


def test_api_controlled_knockouts(client):
    """Test /api/controlled-experiments/knockouts."""
    resp = client.get("/api/controlled-experiments/knockouts")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "defect_a_small_2d" in data
    assert "defect_b_large_1d" in data


def test_api_controlled_utility(client):
    """Test /api/controlled-experiments/utility."""
    resp = client.get("/api/controlled-experiments/utility")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "evaluation_seeds" in data or "associated_drop_1d_roc_auc" in data


def test_api_global_fidelity_summary(client):
    """Test /api/global-fidelity/summary."""
    resp = client.get("/api/global-fidelity/summary")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "mean_categorical_tvd" in data
    assert "categorical_metrics" in data
    assert "numerical_metrics" in data
    assert "sentinel_analysis" in data


def test_api_data_preparation_schema(client):
    """Test /api/data-preparation/schema."""
    resp = client.get("/api/data-preparation/schema")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["train_profile"]["row_count"] == 36168
    assert data["holdout_profile"]["row_count"] == 9043
    assert len(data["schema"]) == 17
    assert len(data["train_preview"]) == 5


def test_api_download_report(client):
    """Test /api/reports/download/<artifact_name>."""
    resp = client.get("/api/reports/download/local_gap_primary_report.json")
    assert resp.status_code == 200
    assert resp.mimetype == "application/json"
    assert "attachment" in resp.headers.get("Content-Disposition", "")

    resp_bad = client.get("/api/reports/download/unauthorized_file.txt")
    assert resp_bad.status_code == 404

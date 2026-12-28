import pytest
import pandas as pd
import numpy as np
from authenticity_gap.web.app import create_app
from authenticity_gap.web.services import _AUDIT_SESSIONS


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


@pytest.fixture
def session_with_data():
    session_id = "test_integration_session_42"
    
    # Generate 150 rows of real and synthetic data
    np.random.seed(42)
    n = 150
    real_df = pd.DataFrame({
        "age": np.random.randint(20, 80, size=n),
        "income": np.random.normal(50000, 15000, size=n),
        "group": np.random.choice(["A", "B", "C"], size=n),
        "outcome": np.random.choice([0, 1], size=n, p=[0.6, 0.4]),
    })
    
    synth_df = pd.DataFrame({
        "age": np.random.randint(20, 80, size=n),
        "income": np.random.normal(50000, 15000, size=n),
        "group": np.random.choice(["A", "B", "C"], size=n),
        "outcome": np.random.choice([0, 1], size=n, p=[0.55, 0.45]),
    })
    
    _AUDIT_SESSIONS[session_id] = {
        "id": session_id,
        "type": "custom",
        "name": "Integration Test Session",
        "domain": "clinical",
        "real_df": real_df,
        "synth_df": synth_df,
        "target_column": "outcome",
        "primary_report": {
            "local_gap_report": {
                "subgroups": [
                    {
                        "subgroup_id": "sg_1",
                        "name": "Group A Older",
                        "predicates": [
                            {"field": "group", "operator": "==", "value": "A"}
                        ]
                    }
                ]
            }
        },
        "status": "ready"
    }
    
    yield session_id
    
    if session_id in _AUDIT_SESSIONS:
        del _AUDIT_SESSIONS[session_id]


def test_benchmark_controlled_utility_endpoint(client):
    """GET /api/controlled-experiments/utility with benchmark returns benchmark data."""
    res = client.get("/api/controlled-experiments/utility?session_id=benchmark")
    assert res.status_code == 200
    data = res.get_json()
    assert "real_benchmark_trtr" in data or "trtr_baseline" in data


def test_evaluate_downstream_utility_endpoint(client, session_with_data):
    """POST /api/downstream-utility/evaluate executes Module 4 dual modeling."""
    payload = {
        "session_id": session_with_data,
        "target_column": "outcome",
        "task_type": "binary_classification",
        "model_family": "logistic_regression",
        "test_size": 0.2
    }
    
    res = client.post("/api/downstream-utility/evaluate", json=payload)
    assert res.status_code == 200
    data = res.get_json()
    
    assert data["status"] == "completed"
    assert "trtr_baseline" in data
    assert "tstr_synthetic" in data
    assert "utility_difference" in data
    assert "module4_result" in data
    
    m4 = data["module4_result"]
    assert m4["status"] in ("SUCCESS", "SUCCESS_WITH_LIMITATIONS", "PARTIAL_EVALUATION", "COMPLETED")
    prov = m4.get("provenance_check") or m4.get("provenance")
    assert prov["exact_record_overlap_count"] == 0
    assert prov["leakage_risk_detected"] is False
    
    subgroups = m4.get("edge_case_findings") or m4.get("subgroup_results") or m4.get("subgroup_metrics")
    assert len(subgroups) > 0
    assert subgroups[0]["subgroup_name"] == "Group A Older"


def test_controlled_utility_with_active_session(client, session_with_data):
    """GET /api/controlled-experiments/utility on active session returns evaluated result."""
    # First evaluate
    eval_res = client.post("/api/downstream-utility/evaluate", json={
        "session_id": session_with_data,
        "target_column": "outcome"
    })
    assert eval_res.status_code == 200
    
    # Then GET controlled utility
    res = client.get(f"/api/controlled-experiments/utility?session_id={session_with_data}")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "completed"
    assert "module4_result" in data


def test_evaluate_invalid_session(client):
    """POST /api/downstream-utility/evaluate with non-existent session returns 404."""
    res = client.post("/api/downstream-utility/evaluate", json={
        "session_id": "non_existent_session_12345",
        "target_column": "target"
    })
    assert res.status_code == 404

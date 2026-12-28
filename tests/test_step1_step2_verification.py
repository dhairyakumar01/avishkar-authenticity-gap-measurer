"""
End-to-End Verification Test Suite for Step 1 & Step 2 Requirements:
1. Four Distinct Validation Tiers (readable, alignable, comparable, eligible)
2. Scientific Comparability Principles & Unknown Metadata Non-Fabrication
3. Reference Reality Metadata Transitions & Session Switching
4. Harmonization Materialization (Mapping, Safe Type Resolution, Working DataFrame Integrity)
5. Multi-Session Isolation (Session A modifications do not bleed into Session B)
"""

import io
import pytest
import pandas as pd
from authenticity_gap.web.app import create_app
from authenticity_gap.web import services
from authenticity_gap.web import validation_service as vs


@pytest.fixture
def client():
    app = create_app({"TESTING": True})
    services.set_active_session_id(None)
    with app.test_client() as client:
        yield client
    services.set_active_session_id(None)


# =============================================================================
# 1. FOUR VALIDATION TIERS VERIFICATION
# =============================================================================

def test_four_validation_tiers_are_distinct():
    """Verify that all 4 validation tiers have distinct explicit states and rules."""
    real_df = pd.DataFrame({"age": [25, 40, 32], "income": [50000.0, 75000.0, 60000.0]})
    synth_df = pd.DataFrame({"age": [25, 40, 32], "income": [50000.0, 75000.0, 60000.0]})

    report = vs.evaluate_dataset_validation(
        session_id="test_tiers",
        real_df=real_df,
        synth_df=synth_df,
        domain="General",
        reference_metadata={}
    )

    tiers = report["tier_statuses"]
    assert "tier1_readable" in tiers
    assert "tier2_alignable" in tiers
    assert "tier3_comparable" in tiers
    assert "tier4_eligible" in tiers

    # Tier 1: Readability
    assert tiers["tier1_readable"]["status"] == "passed"

    # Tier 2: Structural Alignment
    assert tiers["tier2_alignable"]["status"] == "aligned"
    assert tiers["tier2_alignable"]["aligned_features_count"] == 2

    # Tier 3: Scientific Comparability
    # Matching column names & types do NOT automatically confirm comparability!
    assert tiers["tier3_comparable"]["status"] == "provisional_unverified"
    assert "Matching column names" in tiers["tier3_comparable"]["methodological_principle"]

    # Tier 4: Analytical Eligibility (partially_eligible without declared target_column for downstream utility)
    assert tiers["tier4_eligible"]["status"] in ["partially_eligible", "eligible"]


def test_scientific_comparability_requires_verified_context():
    """Verify that scientific comparability only reaches confirmed status when context is declared."""
    real_df = pd.DataFrame({"age": [25, 40, 32], "income": [50000.0, 75000.0, 60000.0]})
    synth_df = pd.DataFrame({"age": [25, 40, 32], "income": [50000.0, 75000.0, 60000.0]})

    # Without population context declared
    report_unverified = vs.evaluate_dataset_validation(
        session_id="test_unverified",
        real_df=real_df,
        synth_df=synth_df,
        domain="Banking",
        reference_metadata={"source": "Direct Upload"}
    )
    assert report_unverified["tier_statuses"]["tier3_comparable"]["status"] == "provisional_unverified"

    # With population context declared and specific domain
    report_verified = vs.evaluate_dataset_validation(
        session_id="test_verified",
        real_df=real_df,
        synth_df=synth_df,
        domain="Banking",
        reference_metadata={
            "source": "Portuguese Bank Telemarketing",
            "population_context": "Direct marketing campaign clients in Portugal (2008-2013)",
            "measurement_units": {"age": "years", "income": "euros"}
        }
    )
    assert report_verified["tier_statuses"]["tier3_comparable"]["status"] == "confirmed"


def test_reference_reality_explicit_unknown_metadata():
    """Verify that unspecified metadata fields are explicitly marked 'Unknown / Unspecified' rather than fabricated."""
    real_df = pd.DataFrame({"age": [25, 40, 32], "score": [80.0, 90.0, 85.0]})
    synth_df = pd.DataFrame({"age": [25, 40, 32], "score": [80.0, 90.0, 85.0]})

    report = vs.evaluate_dataset_validation(
        session_id="test_unknowns",
        real_df=real_df,
        synth_df=synth_df,
        domain="General",
        reference_metadata={}
    )

    ref = report["reference_reality"]
    assert ref["population_context"] == "Unknown / Unspecified"
    assert ref["sampling_strategy"] == "Unknown / Unspecified"
    assert ref["licensing"] == "Unknown / Unspecified"
    assert "population_context" in ref["unavailable_fields"]
    assert "sampling_strategy" in ref["unavailable_fields"]
    assert "licensing" in ref["unavailable_fields"]


# =============================================================================
# 2. REFERENCE METADATA TRANSITIONS & SESSION SWITCHING
# =============================================================================

def test_reference_metadata_transitions_and_session_isolation(client):
    """Test preset selection, custom upload, switching, and verify no stale metadata leakage."""
    # 1. Preset benchmark session
    resp_bench = client.get("/api/reference/reality?session_id=benchmark")
    assert resp_bench.status_code == 200
    bench_data = resp_bench.get_json()["reference_reality"]
    assert "Banking" in bench_data["domain"]

    # 2. Custom upload session
    df_real = pd.DataFrame({"patient_id": ["P1", "P2", "P3"], "bp": [120, 130, 115]})
    df_synth = pd.DataFrame({"patient_id": ["P1", "P2", "P3"], "bp": [120, 130, 115]})
    resp_up = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_real.to_csv(index=False).encode("utf-8")), "clinical_real.csv"),
            "synth_file": (io.BytesIO(df_synth.to_csv(index=False).encode("utf-8")), "clinical_synth.csv"),
            "audit_name": "Clinical Audit",
            "domain": "Healthcare",
        },
        content_type="multipart/form-data",
    )
    assert resp_up.status_code == 201
    custom_sid = resp_up.get_json()["session_id"]

    # Query custom session reference reality
    resp_custom = client.get(f"/api/reference/reality?session_id={custom_sid}")
    assert resp_custom.status_code == 200
    custom_data = resp_custom.get_json()["reference_reality"]
    assert custom_data["domain"] == "Healthcare"
    assert custom_data["observed_facts"]["row_count"] == 3
    assert custom_data["observed_facts"]["column_count"] == 2

    # 3. Switch active session to benchmark
    resp_sw1 = client.post("/api/audit/switch/benchmark")
    assert resp_sw1.status_code == 200
    assert resp_sw1.get_json()["active_session_id"] == "benchmark"

    # Active session query without explicit session_id retrieves benchmark
    resp_active_bench = client.get("/api/reference/reality")
    assert resp_active_bench.status_code == 200
    assert "Banking" in resp_active_bench.get_json()["reference_reality"]["domain"]

    # 4. Switch active session back to custom upload
    resp_sw2 = client.post(f"/api/audit/switch/{custom_sid}")
    assert resp_sw2.status_code == 200
    assert resp_sw2.get_json()["active_session_id"] == custom_sid

    # Active session query without explicit session_id retrieves custom upload (no stale benchmark data)
    resp_active_custom = client.get("/api/reference/reality")
    assert resp_active_custom.status_code == 200
    assert resp_active_custom.get_json()["reference_reality"]["domain"] == "Healthcare"


# =============================================================================
# 3. ACTUAL HARMONIZATION END-TO-END VERIFICATION
# =============================================================================

def test_actual_harmonization_materialization_and_isolation(client):
    """Verify column mapping and type resolution end-to-end with working DataFrame assertions."""
    # Session A: Has differing column name ('sal' instead of 'salary') and type mismatch ('tier' numeric vs string)
    df_real_a = pd.DataFrame({
        "salary": [50000.0, 75000.0, 60000.0],
        "tier": ["T1", "T2", "T3"],
        "unaligned_feature": [1, 2, 3]
    })
    df_synth_a = pd.DataFrame({
        "sal": [50000.0, 75000.0, 60000.0],
        "tier": [1, 2, 3],
        "synth_extra": [9, 9, 9]
    })

    resp_a = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_real_a.to_csv(index=False).encode("utf-8")), "real_a.csv"),
            "synth_file": (io.BytesIO(df_synth_a.to_csv(index=False).encode("utf-8")), "synth_a.csv"),
            "audit_name": "Harmonization Session A",
            "domain": "Finance",
        },
        content_type="multipart/form-data",
    )
    assert resp_a.status_code == 201
    sid_a = resp_a.get_json()["session_id"]

    # Session B: Independent control session
    df_real_b = pd.DataFrame({"x": [10, 20], "y": [30, 40]})
    df_synth_b = pd.DataFrame({"x": [10, 20], "y": [30, 40]})
    resp_b = client.post(
        "/api/audit/upload",
        data={
            "real_file": (io.BytesIO(df_real_b.to_csv(index=False).encode("utf-8")), "real_b.csv"),
            "synth_file": (io.BytesIO(df_synth_b.to_csv(index=False).encode("utf-8")), "synth_b.csv"),
            "audit_name": "Harmonization Session B",
            "domain": "General",
        },
        content_type="multipart/form-data",
    )
    assert resp_b.status_code == 201
    sid_b = resp_b.get_json()["session_id"]

    # Step A1: Apply column mapping {'sal': 'salary'} to Session A
    resp_map = client.post(
        "/api/validation/resolve/mapping",
        json={"session_id": sid_a, "mapping": {"sal": "salary"}}
    )
    assert resp_map.status_code == 200

    # Confirm mapped schema in backend working DataFrame
    sess_a = services.get_session(sid_a)
    harmonized_synth_a = sess_a["harmonized_synth_df"]
    assert "salary" in harmonized_synth_a.columns
    assert "sal" not in harmonized_synth_a.columns
    # Confirm original uploaded data is NOT silently overwritten
    assert "sal" in sess_a["synth_df"].columns
    assert "salary" not in sess_a["synth_df"].columns

    # Step A2: Apply approved type conversion {'tier': 'string'} to Session A
    resp_type = client.post(
        "/api/validation/resolve/type",
        json={"session_id": sid_a, "column": "tier", "target_type": "string"}
    )
    assert resp_type.status_code == 200

    # Confirm transformed values and data types in working DataFrame
    sess_a = services.get_session(sid_a)
    harmonized_synth_a = sess_a["harmonized_synth_df"]
    assert harmonized_synth_a["tier"].dtype == object or str(harmonized_synth_a["tier"].dtype) == "string"
    assert list(harmonized_synth_a["tier"]) == ["1", "2", "3"]
    # Confirm original uploaded dataset in Session A preserved its original numeric dtype
    assert pd.api.types.is_numeric_dtype(sess_a["synth_df"]["tier"])

    # Step A3: Confirm unresolved incompatibilities remain visible in validation report
    rep_a = resp_type.get_json()["validation_report"]
    # 'synth_extra' and 'unaligned_feature' should trigger Case 1 advisory findings
    case1_finding = next((f for f in rep_a["findings"] if f["case_number"] == 1), None)
    assert case1_finding is not None
    assert "synth_extra" in case1_finding["affected_columns"] or "unaligned_feature" in case1_finding["affected_columns"]

    # Step A4: Confirm Session A changes did NOT accidentally affect Session B
    sess_b = services.get_session(sid_b)
    assert "column_mapping" not in sess_b or len(sess_b.get("column_mapping") or {}) == 0
    assert "type_conversions" not in sess_b or len(sess_b.get("type_conversions") or {}) == 0
    assert list(sess_b["synth_df"].columns) == ["x", "y"]

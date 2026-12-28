"""
Unit tests for synthetic-data provenance tracking and test-set isolation verification.
Tests Category E: Known acceptable provenance, unknown provenance, generator test-set exposure,
exact row leakage audits, and status propagation.
"""

import unittest
import pandas as pd
import numpy as np

from authenticity_gap.module4.contracts import ProvenanceStatus, EvaluationTaskConfig
from authenticity_gap.module4.provenance import audit_test_set_isolation
from authenticity_gap.module4.evaluator import Module4Evaluator
from authenticity_gap.report.audit_report import CentralAuditReport


class TestProvenance(unittest.TestCase):
    """Test suite verifying test-set isolation checks and data-leakage safeguards."""

    def setUp(self):
        self.common_cols = ["age", "job", "target"]
        self.df_test = pd.DataFrame({
            "age": [25, 45, 65],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })

    def test_valid_provenance_and_isolation_passes(self):
        """When no rows match, split_before_generation=True, generator_exposed_to_test_set=False, and pipeline_documented=True, status is PASSED."""
        df_synth_clean = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        metadata = {
            "split_before_generation": True,
            "generator_exposed_to_test_set": False,
            "pipeline_documented": True
        }
        res = audit_test_set_isolation(df_synth_clean, self.df_test, self.common_cols, metadata)
        self.assertEqual(res.status, ProvenanceStatus.PASSED)
        self.assertEqual(res.exact_record_overlap_count, 0)
        self.assertFalse(res.leakage_risk_detected)
        self.assertTrue(res.generator_split_isolated)
        self.assertTrue(res.generator_pipeline_documented)

    def test_unknown_provenance_when_no_metadata(self):
        """When no provenance metadata is provided, status must be REVIEW_REQUIRED."""
        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, provenance_metadata=None)
        self.assertEqual(res.status, ProvenanceStatus.REVIEW_REQUIRED)
        self.assertIsNotNone(res.limitation_note)
        self.assertIn("provenance unknown", res.limitation_note.lower())

    def test_known_test_set_exposure_fails(self):
        """When generator is known to have been trained on full dataset including test partition, status is FAILED."""
        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        metadata = {
            "split_before_generation": False,  # Exposed to test set!
            "generator_exposed_to_test_set": True,
            "pipeline_documented": True
        }
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata)
        self.assertEqual(res.status, ProvenanceStatus.FAILED)
        self.assertTrue(res.leakage_risk_detected)
        self.assertIn("cannot rule out generator exposure", res.limitation_note.lower())

    def test_exact_overlap_detected_fails(self):
        """Detecting exact duplicate rows in test set must trigger status FAILED."""
        df_synth_leaked = pd.DataFrame({
            "age": [25, 99],  # Row 0 (25, admin, 0) matches self.df_test exactly
            "job": ["admin", "student"],
            "target": [0, 1]
        })
        res = audit_test_set_isolation(df_synth_leaked, self.df_test, self.common_cols)
        self.assertEqual(res.status, ProvenanceStatus.FAILED)
        self.assertEqual(res.exact_record_overlap_count, 1)
        self.assertTrue(res.leakage_risk_detected)

    def test_propagation_of_provenance_to_central_report(self):
        """Provenance status and limitations must propagate correctly to the Central Audit Report."""
        rng = np.random.default_rng(42)
        n = 100
        df_real = pd.DataFrame({
            "feat": rng.normal(0, 1, n),
            "y": rng.choice([0, 1], n)
        })
        df_synth = pd.DataFrame({
            "feat": rng.normal(0, 1, n),
            "y": rng.choice([0, 1], n)
        })

        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            provenance_metadata={"split_before_generation": False}  # Exposure violation!
        )
        evaluator = Module4Evaluator(config)
        result = evaluator.evaluate(df_real, df_synth)

        central = CentralAuditReport(dataset_name="Test Prov", is_demonstration_dataset=True)
        central.register_module4_result(result)

        report_dict = central.to_dict()
        m4_res = report_dict["modules"]["module_4_downstream_impact"]
        self.assertEqual(m4_res["provenance_check"]["status"], "failed")
        self.assertTrue(any("exposure" in lim.lower() for lim in m4_res["limitations"]))

    def test_contradictory_provenance_metadata_fails(self):
        """When metadata simultaneously claims isolation and test exposure, status must be FAILED."""
        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        # Contradictory claims: split=True, but exposed=True
        metadata = {
            "split_before_generation": True,
            "generator_exposed_to_test_set": True,
            "pipeline_documented": True
        }
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata)
        self.assertEqual(res.status, ProvenanceStatus.FAILED)
        self.assertTrue(res.leakage_risk_detected)
        self.assertTrue(any("contradictory" in w.lower() for w in res.warnings))

    def test_exact_matches_contradict_isolation_claim(self):
        """When metadata claims isolation but exact rows match held-out test records, status must be FAILED."""
        df_synth_leaked = pd.DataFrame({
            "age": [25, 99],  # Row (25, admin, 0) matches self.df_test[0]
            "job": ["admin", "student"],
            "target": [0, 1]
        })
        metadata = {
            "split_before_generation": True,
            "generator_exposed_to_test_set": False,
            "pipeline_documented": True
        }
        res = audit_test_set_isolation(df_synth_leaked, self.df_test, self.common_cols, metadata)
        self.assertEqual(res.status, ProvenanceStatus.FAILED)
        self.assertEqual(res.exact_record_overlap_count, 1)
        self.assertTrue(any("contradiction" in w.lower() for w in res.warnings))

    def test_missing_exposure_metadata_results_in_review_required(self):
        """split_before_generation=True and pipeline_documented=True, with exposure metadata missing, results in REVIEW_REQUIRED."""
        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        metadata = {
            "split_before_generation": True,
            "pipeline_documented": True
            # generator_exposed_to_test_set omitted
        }
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata)
        self.assertNotEqual(res.status, ProvenanceStatus.PASSED, "Missing exposure must never produce PASSED")
        self.assertEqual(res.status, ProvenanceStatus.REVIEW_REQUIRED)
        self.assertIsNone(res.generator_split_isolated)

    def test_exposure_metadata_set_to_none_results_in_review_required(self):
        """Exposure metadata set to None results in REVIEW_REQUIRED."""
        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        metadata = {
            "split_before_generation": True,
            "generator_exposed_to_test_set": None,
            "pipeline_documented": True
        }
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata)
        self.assertNotEqual(res.status, ProvenanceStatus.PASSED)
        self.assertEqual(res.status, ProvenanceStatus.REVIEW_REQUIRED)
        self.assertIsNone(res.generator_split_isolated)

    def test_explicit_exposure_set_to_true_results_in_failed(self):
        """Explicit exposure set to True results in FAILED."""
        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        # Even if split_before_generation is missing or None, exposure=True must fail
        metadata = {
            "generator_exposed_to_test_set": True
        }
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata)
        self.assertEqual(res.status, ProvenanceStatus.FAILED)
        self.assertTrue(res.leakage_risk_detected)

    def test_explicit_isolation_with_exposure_false_pipeline_documented_zero_overlap_results_in_passed(self):
        """Explicit isolation evidence with exposure set to False, documented pipeline, and zero exact overlap results in PASSED."""
        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        metadata = {
            "split_before_generation": True,
            "generator_exposed_to_test_set": False,
            "pipeline_documented": True
        }
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata)
        self.assertEqual(res.status, ProvenanceStatus.PASSED)
        self.assertEqual(res.exact_record_overlap_count, 0)
        self.assertTrue(res.generator_split_isolated)
        self.assertTrue(res.generator_pipeline_documented)
        self.assertFalse(res.leakage_risk_detected)

    def test_string_boolean_values_cannot_be_treated_as_verified_evidence(self):
        """String values such as 'false' or 'true' cannot accidentally be treated as verified Boolean evidence."""
        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })

        # Test A: String "true" and "false"
        metadata_str = {
            "split_before_generation": "true",
            "generator_exposed_to_test_set": "false",
            "pipeline_documented": "true"
        }
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata_str)
        self.assertNotEqual(res.status, ProvenanceStatus.PASSED, "Strings must never produce PASSED")
        self.assertEqual(res.status, ProvenanceStatus.REVIEW_REQUIRED)
        self.assertIsNone(res.generator_split_isolated)
        self.assertFalse(res.generator_pipeline_documented)
        self.assertTrue(any("non-boolean" in w.lower() for w in res.warnings))

        # Test B: Capitalized strings "True" and "False"
        metadata_cap = {
            "split_before_generation": "True",
            "generator_exposed_to_test_set": "False",
            "pipeline_documented": "True"
        }
        res_cap = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata_cap)
        self.assertNotEqual(res_cap.status, ProvenanceStatus.PASSED)
        self.assertEqual(res_cap.status, ProvenanceStatus.REVIEW_REQUIRED)

        # Test C: Integer 1 and 0
        metadata_int = {
            "split_before_generation": 1,
            "generator_exposed_to_test_set": 0,
            "pipeline_documented": 1
        }
        res_int = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, metadata_int)
        self.assertNotEqual(res_int.status, ProvenanceStatus.PASSED)
        self.assertEqual(res_int.status, ProvenanceStatus.REVIEW_REQUIRED)

    def test_example_config_provenance_evaluates_conservatively(self):
        """Verify that provenance_metadata from module4_config.example.json evaluates to REVIEW_REQUIRED."""
        import json
        from pathlib import Path
        config_path = Path(__file__).resolve().parent.parent / "module4_config.example.json"
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        prov_meta = cfg.get("provenance_metadata")
        self.assertIsNotNone(prov_meta)
        self.assertIn("split_before_generation", prov_meta)
        self.assertIn("generator_exposed_to_test_set", prov_meta)
        self.assertIn("pipeline_documented", prov_meta)

        df_synth = pd.DataFrame({
            "age": [26, 46, 66],
            "job": ["admin", "sales", "tech"],
            "target": [0, 1, 0]
        })
        res = audit_test_set_isolation(df_synth, self.df_test, self.common_cols, prov_meta)
        self.assertEqual(res.status, ProvenanceStatus.REVIEW_REQUIRED)
        self.assertNotEqual(res.status, ProvenanceStatus.PASSED)


if __name__ == "__main__":
    unittest.main()



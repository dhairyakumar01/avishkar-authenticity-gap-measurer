"""
Unit tests for Central Audit Report integration and upstream adapters.
Tests Category F: Central report compatibility, JSON serialization, and Markdown export.
"""

import json
import unittest
from pathlib import Path
import tempfile
import pandas as pd
import numpy as np

from authenticity_gap.module4.contracts import (
    EvaluationTaskConfig,
    SubgroupDefinition,
    SubgroupCondition
)
from authenticity_gap.module4.evaluator import Module4Evaluator
from authenticity_gap.module4.adapter import adapt_upstream_subgroup, adapt_module4_to_central_report
from authenticity_gap.report.audit_report import CentralAuditReport


class TestCentralReport(unittest.TestCase):
    """Test suite verifying central report registration and upstream adapter mechanics."""

    def test_adapt_upstream_subgroup_string_query(self):
        """String queries like 'age >= 60 and poutcome == failure' must parse into SubgroupDefinition."""
        query = "age >= 60 and poutcome == 'failure'"
        sg = adapt_upstream_subgroup(query, index=1)
        self.assertEqual(sg.gap_id, "GAP_001")
        self.assertEqual(len(sg.conditions), 2)
        self.assertEqual(sg.conditions[0].field, "age")
        self.assertEqual(sg.conditions[0].operator, ">=")
        self.assertEqual(sg.conditions[0].value, 60)
        self.assertEqual(sg.conditions[1].field, "poutcome")
        self.assertEqual(sg.conditions[1].value, "failure")

    def test_adapt_upstream_subgroup_dict(self):
        """Dictionary specification from Module 2 or 3 must adapt cleanly."""
        data = {
            "gap_id": "COVERAGE_GAP_9",
            "name": "High Conversion Subgroup",
            "conditions": [
                {"field": "poutcome", "operator": "==", "value": "success"}
            ]
        }
        sg = adapt_upstream_subgroup(data, index=9)
        self.assertEqual(sg.gap_id, "COVERAGE_GAP_9")
        self.assertEqual(sg.name, "High Conversion Subgroup")
        self.assertEqual(len(sg.conditions), 1)

    def test_central_report_registration_and_export(self):
        """Central report should register Module 4 and export valid JSON and Markdown."""
        rng = np.random.default_rng(42)
        n = 150
        df_real = pd.DataFrame({
            "x": rng.normal(0, 1, n),
            "cat": rng.choice(["A", "B"], n),
            "y": rng.choice([0, 1], n)
        })
        df_synth = pd.DataFrame({
            "x": rng.normal(0, 1, n),
            "cat": rng.choice(["A", "B"], n),
            "y": rng.choice([0, 1], n)
        })

        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            subgroups=[SubgroupDefinition("G1", "Cat A", "desc", [SubgroupCondition("cat", "==", "A")])],
            dataset_name="Test Dataset",
            is_demonstration_dataset=True
        )

        evaluator = Module4Evaluator(config)
        result = evaluator.evaluate(df_real, df_synth)

        central = CentralAuditReport(
            dataset_name="Test Integration",
            is_demonstration_dataset=True
        )
        # Register simulated Module 1 and Module 2 outputs
        central.register_module_result("module_1_global_fidelity", {"status": "SUCCESS", "fidelity_index": 96.18})
        central.register_module_result("module_2_local_coverage", {"status": "SUCCESS", "representation_gap": 0.05})

        # Register Module 4 result
        central.register_module4_result(result)

        report_dict = central.to_dict()
        self.assertIn("module_1_global_fidelity", report_dict["modules"])
        self.assertIn("module_2_local_coverage", report_dict["modules"])
        self.assertIn("module_4_downstream_impact", report_dict["modules"])

        # Test Markdown generation
        md = central.generate_markdown()
        self.assertIn("Central Authenticity Audit Report", md)
        self.assertIn("DEMONSTRATION DATA", md)
        self.assertIn("Module 4: Does Synthetic Data Affect Predictions? (Downstream Impact Evaluation)", md)
        self.assertIn("Confusion Matrix", md)
        self.assertIn("Upstream Finding Link", md)

        # Test JSON file export
        with tempfile.TemporaryDirectory() as tmpdir:
            json_path = Path(tmpdir) / "audit_report.json"
            central.export_json(json_path)
            self.assertTrue(json_path.exists())
            with open(json_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            self.assertEqual(loaded["dataset_name"], "Test Integration")


if __name__ == "__main__":
    unittest.main()

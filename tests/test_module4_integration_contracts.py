"""
Regression and integration contract verification tests for AuthentiCheck Module 4.
Validates programmatic API contracts, upstream adapter transformations,
strict metric sign conventions, and serialization schemas.
"""

import unittest
import numpy as np
import pandas as pd

from authenticity_gap.module4.contracts import (
    EvaluationTaskConfig,
    SubgroupDefinition,
    SubgroupCondition,
    SubgroupStatus,
    EvaluationStatus,
    ProvenanceStatus
)
from authenticity_gap.module4.evaluator import Module4Evaluator, calculate_metric_score
from authenticity_gap.module4.adapter import adapt_upstream_subgroup
from tests.fixtures.demo_dataset import generate_demonstration_datasets
from authenticity_gap.report.audit_report import CentralAuditReport


class TestIntegrationContracts(unittest.TestCase):
    """Verify integration contracts and programmatic execution."""

    def setUp(self):
        self.df_real, self.df_synth, self.subgroups = generate_demonstration_datasets(
            n_real=500, n_synth=500, random_state=42
        )
        self.config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            test_size=0.2,
            min_subgroup_support=20,
            min_positive_support=3,
            random_state=42,
            subgroups=self.subgroups[:3],
            dataset_name="Test Integration Fixture",
            is_demonstration_dataset=True
        )

    def test_programmatic_evaluation_execution(self):
        """Verify Module4Evaluator can be invoked programmatically without HTTP server."""
        evaluator = Module4Evaluator(self.config)
        result = evaluator.evaluate(self.df_real, self.df_synth)

        self.assertIn(
            result.status,
            (EvaluationStatus.SUCCESS, EvaluationStatus.SUCCESS_WITH_LIMITATIONS, EvaluationStatus.PARTIAL_EVALUATION)
        )
        self.assertIsNotNone(result.overall_real_metrics)
        self.assertIsNotNone(result.overall_synthetic_metrics)
        self.assertIsNotNone(result.overall_delta_metrics)

        # Convention check: Delta F1 = Real F1 - Synthetic F1
        expected_delta = result.overall_real_metrics.f1 - result.overall_synthetic_metrics.f1
        actual_delta = result.overall_delta_metrics["delta_f1"]
        self.assertAlmostEqual(actual_delta, expected_delta, places=4)

        # Percentage points check: delta_f1_percentage_points = delta_f1 * 100
        expected_pp = expected_delta * 100
        actual_pp = result.overall_delta_metrics["delta_f1_percentage_points"]
        self.assertAlmostEqual(actual_pp, expected_pp, places=2)

    def test_upstream_adapter_dict_and_string(self):
        """Verify upstream adapters correctly parse string queries and Module 2/3 dictionaries."""
        # 1. String condition
        sg_str = adapt_upstream_subgroup("age >= 60 and poutcome == 'failure'", index=1)
        self.assertEqual(sg_str.gap_id, "GAP_001")
        self.assertEqual(len(sg_str.conditions), 2)
        self.assertEqual(sg_str.conditions[0].field, "age")
        self.assertEqual(sg_str.conditions[0].operator, ">=")
        self.assertEqual(sg_str.conditions[0].value, 60)

        # 2. Module 2 style dictionary
        mod2_dict = {
            "gap_id": "MOD2_GAP_12",
            "name": "Retired Single Women",
            "upstream_module": "Module 2",
            "conditions": [
                {"field": "age", "operator": ">=", "value": 65},
                {"field": "marital", "operator": "==", "value": "single"}
            ]
        }
        sg_mod2 = adapt_upstream_subgroup(mod2_dict, index=2)
        self.assertEqual(sg_mod2.gap_id, "MOD2_GAP_12")
        self.assertEqual(sg_mod2.upstream_module, "Module 2")
        self.assertEqual(len(sg_mod2.conditions), 2)

    def test_conservative_undefined_metric_policy(self):
        """Verify that undefined precision or recall returns None, not zero."""
        # Case: Model predicts 0 positives when positive label is 1
        y_true = np.array([0, 0, 1, 1, 0])
        y_pred = np.array([0, 0, 0, 0, 0])

        score = calculate_metric_score(y_true, y_pred, pos_label=1)
        self.assertIsNone(score.precision)
        self.assertIsNone(score.f1)
        self.assertEqual(score.recall, 0.0)
        self.assertFalse(score.is_valid)

        # Case: Ground-truth has 0 positive instances
        y_true_no_pos = np.array([0, 0, 0, 0])
        y_pred_some = np.array([0, 1, 0, 0])

        score2 = calculate_metric_score(y_true_no_pos, y_pred_some, pos_label=1)
        self.assertIsNone(score2.recall)
        self.assertIsNone(score2.f1)
        self.assertFalse(score2.is_valid)

    def test_central_report_registration(self):
        """Verify that Module 4 evaluation results register cleanly with CentralAuditReport."""
        evaluator = Module4Evaluator(self.config)
        result = evaluator.evaluate(self.df_real, self.df_synth)

        central = CentralAuditReport(dataset_name="Test Bank", is_demonstration_dataset=True)
        central.register_module4_result(result)

        d = central.to_dict()
        self.assertIn("modules", d)
        self.assertIn("module_4_downstream_impact", d["modules"])
        self.assertEqual(d["modules"]["module_4_downstream_impact"]["status"], result.status.value)

        # Verify markdown export does not crash
        md = central.generate_markdown()
        self.assertIn("Module 4: Does Synthetic Data Affect Predictions?", md)

    def test_serializability_contract(self):
        """Verify that Module4EvaluationResult serializes to valid JSON without error."""
        import json
        evaluator = Module4Evaluator(self.config)
        result = evaluator.evaluate(self.df_real, self.df_synth)

        result_dict = result.to_dict()
        json_str = json.dumps(result_dict)
        self.assertIsInstance(json_str, str)
        self.assertGreater(len(json_str), 100)


if __name__ == "__main__":
    unittest.main()

"""
Unit tests for Module 4 evaluator metrics, delta sign convention, and orchestration.
Tests Category C: Precision, Recall, F1, Delta sign, training size disclosure,
and undefined metric handling.
"""

import unittest
import numpy as np
import pandas as pd

from authenticity_gap.module4.contracts import (
    EvaluationTaskConfig,
    EvaluationStatus,
    SubgroupDefinition,
    SubgroupCondition
)
from authenticity_gap.module4.evaluator import calculate_metric_score, Module4Evaluator


class TestEvaluator(unittest.TestCase):
    """Test suite verifying metric mathematical validity, delta calculations, and training-size transparency."""

    def test_calculate_metric_score_exact_values(self):
        """Verify precision, recall, and F1 calculations against ground truth."""
        # TP=3, FP=1, FN=2, TN=4 (Total positive true = 5, Total negative true = 5)
        # Precision = 3 / 4 = 0.75, Recall = 3 / 5 = 0.60, F1 = 0.6667
        y_true = np.array([1, 1, 1, 1, 1, 0, 0, 0, 0, 0])
        y_pred = np.array([1, 1, 1, 0, 0, 1, 0, 0, 0, 0])

        score = calculate_metric_score(y_true, y_pred, pos_label=1)
        self.assertEqual(score.tp, 3)
        self.assertEqual(score.fp, 1)
        self.assertEqual(score.fn, 2)
        self.assertEqual(score.tn, 4)
        self.assertEqual(score.precision, 0.75)
        self.assertEqual(score.recall, 0.60)
        self.assertAlmostEqual(score.f1, 0.6667, places=4)
        self.assertEqual(score.accuracy, 0.70)
        self.assertTrue(score.is_valid)

    def test_delta_f1_sign_convention_positive_and_negative(self):
        """
        Verify Delta-F1 sign convention:
        delta_f1 = f1_real_trained - f1_synthetic_trained
        - Positive means real-trained model performed better.
        - Negative means synthetic-trained model performed better.
        """
        # Case 1: Real is higher -> Delta positive
        f1_real = 0.82
        f1_synth = 0.71
        delta_pos = round(f1_real - f1_synth, 4)
        self.assertEqual(delta_pos, 0.11)
        self.assertGreater(delta_pos, 0)

        # Case 2: Synthetic is higher -> Delta negative
        f1_real_low = 0.65
        f1_synth_high = 0.75
        delta_neg = round(f1_real_low - f1_synth_high, 4)
        self.assertEqual(delta_neg, -0.10)
        self.assertLess(delta_neg, 0)

        # Case 3: Equal scores -> Delta zero
        f1_equal = 0.70
        delta_zero = round(f1_equal - f1_equal, 4)
        self.assertEqual(delta_zero, 0.0)

    def test_zero_division_and_undefined_metrics_serialized_as_none(self):
        """When zero positive predictions are made, precision and F1 are None, not 0.0."""
        y_true = np.array([1, 1, 0, 0])
        y_pred = np.array([0, 0, 0, 0])  # zero positive predictions

        score = calculate_metric_score(y_true, y_pred, pos_label=1)
        self.assertIsNone(score.precision)
        self.assertIsNone(score.f1)  # Conservative rule: F1 is None if precision is None
        self.assertEqual(score.recall, 0.0)
        self.assertFalse(score.is_valid)
        self.assertIn("zero predicted positives", score.validity_note.lower())

    def test_training_size_difference_disclosed(self):
        """When synthetic and real training sizes differ materially, disclosure must be recorded."""
        rng = np.random.default_rng(42)
        # Real dataset has 200 rows -> 160 train rows
        df_real = pd.DataFrame({
            "feat": rng.normal(0, 1, 200),
            "target": rng.choice([0, 1], 200)
        })
        # Synthetic dataset has 600 rows (3.75x ratio!)
        df_synth = pd.DataFrame({
            "feat": rng.normal(0, 1, 600),
            "target": rng.choice([0, 1], 600)
        })

        config = EvaluationTaskConfig(
            target_column="target",
            positive_label=1,
            test_size=0.20
        )
        evaluator = Module4Evaluator(config)
        result = evaluator.evaluate(df_real, df_synth)

        self.assertEqual(result.train_record_count_real, 160)
        self.assertEqual(result.train_record_count_synth, 600)
        # Must be flagged in limitations
        self.assertTrue(any("training sizes differ materially" in lim.lower() for lim in result.limitations))
        self.assertTrue(any("synthetic distribution alone cannot be claimed" in lim.lower() for lim in result.limitations))

    def test_reproducibility_under_configured_random_seed(self):
        """Identical random seeds must produce perfectly reproducible evaluations."""
        rng = np.random.default_rng(99)
        df_real = pd.DataFrame({
            "f1": rng.normal(0, 1, 200),
            "f2": rng.choice(["A", "B", "C"], 200),
            "y": rng.choice([0, 1], 200)
        })
        df_synth = pd.DataFrame({
            "f1": rng.normal(0, 1, 200),
            "f2": rng.choice(["A", "B", "C"], 200),
            "y": rng.choice([0, 1], 200)
        })

        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            random_state=42,
            subgroups=[SubgroupDefinition("G1", "Cat A", "desc", [SubgroupCondition("f2", "==", "A")])]
        )

        res1 = Module4Evaluator(config).evaluate(df_real, df_synth)
        res2 = Module4Evaluator(config).evaluate(df_real, df_synth)

        self.assertEqual(res1.overall_real_metrics.f1, res2.overall_real_metrics.f1)
        self.assertEqual(res1.overall_synthetic_metrics.f1, res2.overall_synthetic_metrics.f1)
        self.assertEqual(res1.subgroup_results[0].delta_f1, res2.subgroup_results[0].delta_f1)

    def test_evaluation_validation_error_state(self):
        """When input validation fails, evaluator returns status FAILED with validation_errors."""
        df_real = pd.DataFrame({"x": [1, 2, 3], "target": [0, 1, 0]})
        df_synth = pd.DataFrame({"x": [1, 2, 3], "target": [0, 1, 0]})
        config = EvaluationTaskConfig(target_column="non_existent_target")
        res = Module4Evaluator(config).evaluate(df_real, df_synth)
        self.assertEqual(res.status, EvaluationStatus.FAILED)
        self.assertTrue(len(res.validation_errors) > 0)
        self.assertIn("not found in real", res.validation_errors[0].lower())

    def test_partial_evaluation_when_all_subgroups_have_insufficient_support(self):
        """When all evaluated subgroups have insufficient support, status is PARTIAL_EVALUATION."""
        rng = np.random.default_rng(42)
        n = 100
        df_real = pd.DataFrame({
            "age": rng.integers(20, 40, size=n),
            "score": rng.normal(0, 1, size=n),
            "y": rng.choice([0, 1], size=n)
        })
        df_synth = pd.DataFrame({
            "age": rng.integers(20, 40, size=n),
            "score": rng.normal(0, 1, size=n),
            "y": rng.choice([0, 1], size=n)
        })
        # Subgroup matching 0 rows in test set
        sg = SubgroupDefinition(
            gap_id="SG_EMPTY",
            name="Empty Subgroup",
            description="desc",
            conditions=[SubgroupCondition("age", ">=", 80)]
        )
        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            test_size=0.2,
            min_subgroup_support=30,
            subgroups=[sg]
        )
        res = Module4Evaluator(config).evaluate(df_real, df_synth)
        self.assertEqual(res.status, EvaluationStatus.PARTIAL_EVALUATION)
        self.assertEqual(res.subgroup_results[0].evidence_status, "Insufficient evidence")

    def test_json_serialization_preserves_none_as_null(self):
        """Undefined metrics must serialize to None in dict and null in JSON string."""
        import json
        y_true = np.array([1, 1, 0, 0])
        y_pred = np.array([0, 0, 0, 0])
        score = calculate_metric_score(y_true, y_pred, pos_label=1)
        score_dict = score.to_dict()
        self.assertIsNone(score_dict["precision"])
        self.assertIsNone(score_dict["f1"])

        json_str = json.dumps(score_dict)
        self.assertIn('"precision": null', json_str)
        self.assertIn('"f1": null', json_str)

    def test_controlled_size_matched_comparison_executed_when_training_sizes_differ(self):
        """When real and synthetic training counts differ, a controlled size-matched comparison is computed."""
        rng = np.random.default_rng(42)
        n_real = 200
        n_synth = 300
        df_real = pd.DataFrame({
            "feat": rng.integers(10, 50, size=n_real),
            "y": rng.choice([0, 1], size=n_real)
        })
        df_synth = pd.DataFrame({
            "feat": rng.integers(10, 50, size=n_synth),
            "y": rng.choice([0, 1], size=n_synth)
        })
        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            test_size=0.2,
            random_state=42
        )
        res = Module4Evaluator(config).evaluate(df_real, df_synth)
        self.assertIsNotNone(res.size_matched_comparison)
        sm = res.size_matched_comparison
        # Real train size is 200 * 0.8 = 160. Matched size should be 160.
        self.assertEqual(sm["matched_training_size"], 160)
        self.assertEqual(sm["real_train_record_count"], 160)
        self.assertEqual(sm["synthetic_full_record_count"], 300)
        self.assertIsNotNone(sm["overall_real_f1"])
        self.assertIsNotNone(sm["overall_synthetic_matched_f1"])
        self.assertIsNotNone(sm["overall_delta_f1"])
        self.assertIn("Controlled sensitivity analysis", sm["disclosure"])

    def test_subgroup_confusion_matrices_and_upstream_traceability(self):
        """Verify confusion matrix counts and upstream traceability fields on evaluated subgroups."""
        rng = np.random.default_rng(42)
        n_real = 200
        n_synth = 200
        df_real = pd.DataFrame({
            "age": rng.integers(18, 70, size=n_real),
            "feat": rng.integers(10, 50, size=n_real),
            "y": rng.choice([0, 1], size=n_real)
        })
        df_synth = pd.DataFrame({
            "age": rng.integers(18, 70, size=n_synth),
            "feat": rng.integers(10, 50, size=n_synth),
            "y": rng.choice([0, 1], size=n_synth)
        })
        subgroups = [
            SubgroupDefinition(
                gap_id="TEST_GAP_LINKED",
                name="Older Customers (Linked)",
                description="age >= 50",
                conditions=[SubgroupCondition(field="age", operator=">=", value=50)],
                upstream_module="Module 2 (Local Coverage)",
                upstream_gap_id="GAP-COV-042",
                upstream_finding="Underrepresented in synthetic tail",
                upstream_status="LINKED"
            ),
            SubgroupDefinition(
                gap_id="TEST_GAP_INDEP",
                name="Younger Customers (Independent)",
                description="age < 30",
                conditions=[SubgroupCondition(field="age", operator="<", value=30)],
                upstream_module=None,
                upstream_gap_id=None,
                upstream_finding=None,
                upstream_status="INDEPENDENT_CANDIDATE"
            )
        ]
        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            test_size=0.2,
            random_state=42,
            min_subgroup_support=5,
            min_positive_support=2,
            subgroups=subgroups
        )
        res = Module4Evaluator(config).evaluate(df_real, df_synth)
        self.assertEqual(len(res.subgroup_results), 2)
        
        # Test linked group
        linked = next(s for s in res.subgroup_results if s.gap_id == "TEST_GAP_LINKED")
        self.assertEqual(linked.upstream_module, "Module 2 (Local Coverage)")
        self.assertEqual(linked.upstream_gap_id, "GAP-COV-042")
        self.assertEqual(linked.upstream_finding, "Underrepresented in synthetic tail")
        self.assertEqual(linked.upstream_status, "LINKED")
        
        # Test confusion matrix mathematical identity
        if linked.status.value == "evaluated":
            self.assertEqual(linked.real_tp + linked.real_fn, linked.positive_class_count)
            self.assertEqual(
                linked.real_tp + linked.real_fp + linked.real_fn + linked.real_tn,
                linked.test_sample_count
            )
            self.assertEqual(linked.synth_tp + linked.synth_fn, linked.positive_class_count)

        # Test independent group
        indep = next(s for s in res.subgroup_results if s.gap_id == "TEST_GAP_INDEP")
        self.assertIsNone(indep.upstream_module)
        self.assertEqual(indep.upstream_status, "INDEPENDENT_CANDIDATE")

    def test_transparent_summary_counts_and_delta_f1_sign(self):
        """Verify that summary counts are accurate, transparent, and obey ΔF1 = real - synthetic."""
        rng = np.random.default_rng(42)
        n = 150
        df_real = pd.DataFrame({"x": rng.normal(0, 1, size=n), "y": rng.choice([0, 1], size=n)})
        df_synth = pd.DataFrame({"x": rng.normal(0, 1, size=n), "y": rng.choice([0, 1], size=n)})
        config = EvaluationTaskConfig(target_column="y", positive_label=1, test_size=0.2, random_state=42)
        res = Module4Evaluator(config).evaluate(df_real, df_synth)
        summary = res.impact_summary
        self.assertIn("groups_real_higher", summary)
        self.assertIn("groups_synthetic_higher", summary)
        self.assertIn("groups_insufficient_support", summary)
        self.assertIn("groups_with_sufficient_support", summary)
        self.assertIn("delta_f1", res.overall_delta_metrics)
        self.assertIn("delta_f1_percentage_points", res.overall_delta_metrics)
        # Verify ΔF1 = real - synth
        expected_delta = res.overall_real_metrics.f1 - res.overall_synthetic_metrics.f1
        self.assertAlmostEqual(res.overall_delta_metrics["delta_f1"], expected_delta, places=4)
        self.assertAlmostEqual(res.overall_delta_metrics["delta_f1_percentage_points"], expected_delta * 100.0, places=2)


if __name__ == "__main__":
    unittest.main()


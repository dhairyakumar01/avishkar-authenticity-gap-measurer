"""
Integration tests for the demonstration dataset and full Module 4 execution.
Verifies that all 8 edge cases execute mathematically, flags are appropriately assigned,
and no fake or hardcoded values are substituted.
"""

import unittest
from authenticity_gap.module4.contracts import (
    EvaluationTaskConfig,
    EvaluationStatus,
    SubgroupStatus
)
from authenticity_gap.module4.evaluator import Module4Evaluator
from tests.fixtures.demo_dataset import generate_demonstration_datasets, DEMO_LABEL


class TestDemonstrationSuite(unittest.TestCase):
    """Test suite verifying end-to-end execution on the temporary demonstration dataset."""

    def test_demo_dataset_labeling_and_shapes(self):
        """Demonstration datasets must be explicitly labelled and possess sufficient records."""
        df_real, df_synth, subgroups = generate_demonstration_datasets()
        self.assertEqual(DEMO_LABEL, "DEMONSTRATION DATA — NOT A FINALIZED PROJECT DATASET")
        self.assertEqual(len(df_real), 3500)
        self.assertEqual(len(df_synth), 3500)
        self.assertEqual(len(subgroups), 8)
        self.assertIn("y", df_real.columns)
        self.assertIn("y", df_synth.columns)

    def test_demo_evaluation_produces_real_computed_outputs(self):
        """Execute full evaluation on demonstration dataset and verify real statistical output."""
        df_real, df_synth, subgroups = generate_demonstration_datasets(random_state=42)

        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            test_size=0.2,
            min_subgroup_support=30,
            min_positive_support=5,
            random_state=42,
            subgroups=subgroups,
            dataset_name="Demonstration Bank Marketing Fixture",
            is_demonstration_dataset=True,
            demonstration_label=DEMO_LABEL
        )

        evaluator = Module4Evaluator(config)
        result = evaluator.evaluate(df_real, df_synth)

        # Status must be valid execution
        self.assertIn(result.status, (EvaluationStatus.SUCCESS, EvaluationStatus.SUCCESS_WITH_LIMITATIONS))
        self.assertTrue(result.is_demonstration_dataset)
        self.assertEqual(result.demonstration_label, DEMO_LABEL)

        # Train and test record counts
        self.assertEqual(result.train_record_count_real, 2800)
        self.assertEqual(result.test_record_count, 700)
        self.assertEqual(result.train_record_count_synth, 3500)

        # Overall metrics
        self.assertIsNotNone(result.overall_real_metrics)
        self.assertIsNotNone(result.overall_synthetic_metrics)
        self.assertTrue(0.0 <= result.overall_real_metrics.f1 <= 1.0)
        self.assertTrue(0.0 <= result.overall_synthetic_metrics.f1 <= 1.0)
        self.assertIn("delta_f1", result.overall_delta_metrics)

        # Subgroups: must have evaluated all 8 candidate subgroups
        self.assertEqual(len(result.subgroup_results), 8)

        # Verify each subgroup reflects computed numbers, consistent sign, and support rules
        for sg_res in result.subgroup_results:
            self.assertEqual(
                sg_res.test_sample_count,
                sg_res.positive_class_count + sg_res.negative_class_count,
                f"Sample count mismatch in {sg_res.gap_id}"
            )

            # If both F1 scores are available, verify Delta-F1 sign: real - synth
            if sg_res.real_trained_f1 is not None and sg_res.synthetic_trained_f1 is not None:
                expected_delta = round(sg_res.real_trained_f1 - sg_res.synthetic_trained_f1, 4)
                self.assertAlmostEqual(sg_res.delta_f1, expected_delta, places=4)
                expected_pp = round(expected_delta * 100.0, 2)
                self.assertAlmostEqual(sg_res.delta_f1_percentage_points, expected_pp, places=2)

            # Rule 7: Insufficient support must never be labelled as confirmed degradation
            if sg_res.status != SubgroupStatus.EVALUATED:
                self.assertEqual(
                    sg_res.evidence_status,
                    "Insufficient evidence",
                    f"Subgroup {sg_res.gap_id} with status {sg_res.status} must be 'Insufficient evidence'"
                )

            # Subgroup screening threshold check
            if sg_res.test_sample_count < config.min_subgroup_support:
                self.assertEqual(sg_res.status, SubgroupStatus.INSUFFICIENT_TEST_SUPPORT)

        # Reliability checks
        self.assertIn("shared_held_out_test_set", result.reliability_checks)
        self.assertEqual(result.reliability_checks["shared_held_out_test_set"]["status"], "Passed")

    def test_planted_gap_test_fixture_sensitivity(self):
        """
        Controlled planted gap test fixture.
        Synthetic target is intentionally corrupted on feature_x >= 50 to confirm
        that Module 4 reliably detects degradation without conflating it with demonstration data.
        """
        from tests.fixtures.demo_dataset import generate_planted_gap_test_fixture
        df_real, df_synth, planted_sg = generate_planted_gap_test_fixture(random_state=123)

        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            test_size=0.2,
            min_subgroup_support=30,
            random_state=123,
            subgroups=[planted_sg],
            dataset_name="Planted Gap Test Fixture",
            is_demonstration_dataset=False
        )

        evaluator = Module4Evaluator(config)
        result = evaluator.evaluate(df_real, df_synth)

        self.assertEqual(len(result.subgroup_results), 1)
        res = result.subgroup_results[0]
        self.assertEqual(res.gap_id, "PLANTED_GAP_01")
        self.assertEqual(res.status, SubgroupStatus.EVALUATED)
        self.assertIsNotNone(res.delta_f1)
        # Real model learned the strong relationship; synthetic model received randomized target
        self.assertGreater(res.delta_f1, 0.10, "Evaluation pipeline must detect the planted degradation")
        self.assertEqual(res.evidence_status, "Performance decline observed")

    def test_planted_gap_conditions_isolated_from_ordinary_demo_output(self):
        """
        Regression test: planted-gap test conditions and fixtures must remain
        strictly isolated from ordinary demonstration evaluation output.
        """
        # 1. Inspect demo generator outputs directly
        df_real_demo, df_synth_demo, demo_subgroups = generate_demonstration_datasets()
        self.assertNotIn("feature_x", df_real_demo.columns)
        self.assertNotIn("feature_x", df_synth_demo.columns)
        for sg in demo_subgroups:
            self.assertFalse(sg.gap_id.startswith("PLANTED"), f"Planted ID found in demo subgroup: {sg.gap_id}")
            self.assertNotIn("feature_x", [c.field for c in sg.conditions])

        # 2. Evaluate demo dataset and ensure no planted gap finding appears
        config = EvaluationTaskConfig(
            target_column="y",
            positive_label=1,
            subgroups=demo_subgroups,
            dataset_name="Demonstration Bank Marketing Fixture",
            is_demonstration_dataset=True,
            demonstration_label="DEMONSTRATION DATA — NOT A FINALIZED PROJECT DATASET"
        )
        evaluator = Module4Evaluator(config)
        result = evaluator.evaluate(df_real_demo, df_synth_demo)

        self.assertTrue(result.is_demonstration_dataset)
        self.assertEqual(result.demonstration_label, "DEMONSTRATION DATA — NOT A FINALIZED PROJECT DATASET")
        self.assertEqual(len(result.subgroup_results), 8)
        for r in result.subgroup_results:
            self.assertFalse(r.gap_id.startswith("PLANTED"))
            self.assertNotIn("feature_x", r.subgroup_definition)


if __name__ == "__main__":
    unittest.main()

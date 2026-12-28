"""
Unit tests for edge-case subgroup parsing and evaluation.
Tests Category D: Subgroup filtering, support thresholds, zero positive instances,
zero predicted positives, weak positive-class support, and conservative metric validity.
"""

import unittest
import pandas as pd
import numpy as np

from authenticity_gap.module4.contracts import (
    SubgroupDefinition,
    SubgroupCondition,
    SubgroupStatus
)
from authenticity_gap.module4.subgroups import (
    apply_condition,
    filter_subgroup_records,
    evaluate_single_subgroup
)


class TestSubgroups(unittest.TestCase):
    """Test suite verifying edge-case subgroup evaluation and robust metric policies."""

    def setUp(self):
        np.random.seed(42)
        # 100 test records with mixed classes
        self.df_test = pd.DataFrame({
            "age": [20, 65, 70, 25, 62] * 20,
            "loan": ["no", "yes", "no", "yes", "yes"] * 20,
            "poutcome": ["failure", "failure", "success", "nonexistent", "failure"] * 20,
            "y": [0, 1, 1, 0, 0] * 20
        })
        self.y_true = self.df_test["y"].to_numpy()
        self.y_pred_real = np.array([0, 1, 1, 0, 0] * 20)  # perfect on real
        self.y_pred_synth = np.array([0, 0, 1, 0, 0] * 20)  # misses age >= 60 & failure

    def test_apply_condition_operators(self):
        """Test numeric and string operator evaluations."""
        s_num = pd.Series([10, 20, 30, 40])
        self.assertTrue(apply_condition(s_num, SubgroupCondition("age", ">=", 30)).equals(pd.Series([False, False, True, True])))
        self.assertTrue(apply_condition(s_num, SubgroupCondition("age", "<", 20)).equals(pd.Series([True, False, False, False])))

        s_str = pd.Series(["apple", "banana", "cherry"])
        self.assertTrue(apply_condition(s_str, SubgroupCondition("fruit", "==", "banana")).equals(pd.Series([False, True, False])))
        self.assertTrue(apply_condition(s_str, SubgroupCondition("fruit", "in", ["apple", "cherry"])).equals(pd.Series([True, False, True])))

    def test_filter_subgroup_records_conjunction(self):
        """Test AND conjunction across multiple conditions."""
        sg = SubgroupDefinition(
            gap_id="G1",
            name="Elderly Failures",
            description="test",
            conditions=[
                SubgroupCondition("age", ">=", 60),
                SubgroupCondition("poutcome", "==", "failure")
            ],
            conjunction="AND"
        )
        mask, err = filter_subgroup_records(self.df_test, sg)
        self.assertIsNone(err)
        # Row 1 (65, failure) and Row 4 (62, failure) -> 2 out of every 5 rows -> 40 rows
        self.assertEqual(mask.sum(), 40)

    def test_evaluate_subgroup_delta_f1_calculation(self):
        """Verify that F1 real, F1 synth, and delta F1 are calculated on identical records."""
        sg = SubgroupDefinition(
            gap_id="G1",
            name="Elderly Failures",
            description="test",
            conditions=[
                SubgroupCondition("age", ">=", 60),
                SubgroupCondition("poutcome", "==", "failure")
            ]
        )
        res = evaluate_single_subgroup(
            subgroup=sg,
            df_real_test=self.df_test,
            y_test_true=self.y_true,
            y_pred_real=self.y_pred_real,
            y_pred_synth=self.y_pred_synth,
            pos_label=1,
            min_support=20,
            min_positive_support=5
        )
        self.assertEqual(res.status, SubgroupStatus.EVALUATED)
        self.assertEqual(res.test_sample_count, 40)
        self.assertEqual(res.positive_class_count, 20)
        self.assertEqual(res.negative_class_count, 20)
        self.assertEqual(res.real_predicted_positive_count, 20)
        self.assertEqual(res.synthetic_predicted_positive_count, 0)
        self.assertEqual(res.real_trained_f1, 1.0)
        # Synthetic predicted 0 positives -> precision undefined -> F1 undefined under conservative rule
        self.assertIsNone(res.synthetic_trained_precision)
        self.assertIsNone(res.synthetic_trained_f1)
        # Rule 6: Do not compute or interpret Delta-F1 when either model's F1 is undefined!
        self.assertIsNone(res.delta_f1)
        self.assertEqual(res.evidence_status, "Insufficient evidence")

    def test_subgroup_equal_f1_zero_delta(self):
        """When real and synthetic models achieve identical F1, Delta-F1 must be zero."""
        sg = SubgroupDefinition(
            gap_id="G_EQUAL",
            name="Equal Performance Subgroup",
            description="test",
            conditions=[SubgroupCondition("poutcome", "==", "success")]
        )
        res = evaluate_single_subgroup(
            subgroup=sg,
            df_real_test=self.df_test,
            y_test_true=self.y_true,
            y_pred_real=self.y_pred_real,
            y_pred_synth=self.y_pred_real,  # Identical predictions!
            pos_label=1,
            min_support=15,
            min_positive_support=5
        )
        self.assertEqual(res.status, SubgroupStatus.EVALUATED)
        self.assertIsNotNone(res.real_trained_f1)
        self.assertIsNotNone(res.synthetic_trained_f1)
        self.assertEqual(res.delta_f1, 0.0)
        self.assertEqual(res.delta_f1_percentage_points, 0.0)
        self.assertEqual(res.evidence_status, "No clear performance decline observed")

    def test_no_ground_truth_positives_undefined_recall(self):
        """When subgroup contains zero positive ground truth examples, Recall and F1 must be None."""
        df_all_neg = self.df_test.copy()
        df_all_neg.loc[df_all_neg["age"] >= 60, "y"] = 0  # 0 positive examples in age >= 60

        sg = SubgroupDefinition(
            gap_id="G_NO_POS",
            name="No Positives Subgroup",
            description="test",
            conditions=[SubgroupCondition("age", ">=", 60)]
        )
        res = evaluate_single_subgroup(
            subgroup=sg,
            df_real_test=df_all_neg,
            y_test_true=df_all_neg["y"].to_numpy(),
            y_pred_real=self.y_pred_real,
            y_pred_synth=self.y_pred_synth,
            pos_label=1,
            min_support=20,
            min_positive_support=5
        )
        self.assertEqual(res.status, SubgroupStatus.INVALID_TARGET_SUPPORT)
        self.assertEqual(res.positive_class_count, 0)
        self.assertIsNone(res.real_trained_recall)
        self.assertIsNone(res.real_trained_f1)
        self.assertIsNone(res.delta_f1)
        self.assertEqual(res.evidence_status, "Insufficient evidence")
        self.assertIn("zero ground-truth positive", res.status_reason.lower())

    def test_subgroup_weak_positive_class_support(self):
        """Subgroup with total count >= 30 but positive count < 5 must be flagged."""
        df_weak_pos = self.df_test.copy()
        # Set all rows to 0 except 2 rows in age >= 60
        df_weak_pos["y"] = 0
        df_weak_pos.loc[1, "y"] = 1
        df_weak_pos.loc[6, "y"] = 1  # Exactly 2 positives in total

        sg = SubgroupDefinition(
            gap_id="G_WEAK",
            name="Weak Positives Subgroup",
            description="test",
            conditions=[SubgroupCondition("age", ">=", 60)]
        )
        res = evaluate_single_subgroup(
            subgroup=sg,
            df_real_test=df_weak_pos,
            y_test_true=df_weak_pos["y"].to_numpy(),
            y_pred_real=self.y_pred_real,
            y_pred_synth=self.y_pred_synth,
            pos_label=1,
            min_support=30,
            min_positive_support=5
        )
        self.assertEqual(res.status, SubgroupStatus.INVALID_TARGET_SUPPORT)
        self.assertIn("inadequate positive-class support", res.status_reason.lower())
        self.assertEqual(res.evidence_status, "Insufficient evidence")

    def test_subgroup_insufficient_sample_support(self):
        """Subgroup below minimum record threshold must be flagged as insufficient_test_support."""
        sg = SubgroupDefinition(
            gap_id="G_LOW",
            name="Small Subgroup",
            description="test",
            conditions=[SubgroupCondition("age", "==", 70)]  # Only 20 rows
        )
        res = evaluate_single_subgroup(
            subgroup=sg,
            df_real_test=self.df_test,
            y_test_true=self.y_true,
            y_pred_real=self.y_pred_real,
            y_pred_synth=self.y_pred_synth,
            pos_label=1,
            min_support=30
        )
        self.assertEqual(res.status, SubgroupStatus.INSUFFICIENT_TEST_SUPPORT)
        self.assertEqual(res.test_sample_count, 20)
        self.assertEqual(res.evidence_status, "Insufficient evidence")

    def test_subgroup_invalid_definition_unsupported_feature(self):
        """Subgroup referencing non-existent column must return invalid_subgroup_definition."""
        sg = SubgroupDefinition(
            gap_id="G_INVALID",
            name="Invalid Column Subgroup",
            description="test",
            conditions=[SubgroupCondition("non_existent_column", "==", 10)]
        )
        res = evaluate_single_subgroup(
            subgroup=sg,
            df_real_test=self.df_test,
            y_test_true=self.y_true,
            y_pred_real=self.y_pred_real,
            y_pred_synth=self.y_pred_synth,
            pos_label=1
        )
        self.assertEqual(res.status, SubgroupStatus.INVALID_SUBGROUP_DEFINITION)
        self.assertIsNone(res.delta_f1)
        self.assertIn("unavailable column", res.status_reason.lower())

    def test_subgroup_positive_and_negative_delta_f1(self):
        """
        Verify both positive Delta-F1 (real better) and negative Delta-F1 (synth better)
        on subgroups with adequate sample and positive support.
        """
        sg = SubgroupDefinition(
            gap_id="G_DELTA_TEST",
            name="Delta Test Subgroup",
            description="test",
            conditions=[SubgroupCondition("poutcome", "==", "success")]
        )
        # 20 samples matching, 20 positives
        # Positive Delta-F1 case:
        # Real predicts 20 positives (TP=20, FP=0, FN=0 -> F1=1.0)
        # Synth predicts 10 positives (TP=10, FP=0, FN=10 -> Prec=1.0, Rec=0.5, F1=0.6667)
        y_synth_sub = self.y_pred_real.copy()
        # Find indices where poutcome == success
        match_idx = np.where(self.df_test["poutcome"] == "success")[0]
        # Invert half of synthetic predictions to 0
        y_synth_sub[match_idx[:10]] = 0

        res_pos = evaluate_single_subgroup(
            subgroup=sg,
            df_real_test=self.df_test,
            y_test_true=self.y_true,
            y_pred_real=self.y_pred_real,
            y_pred_synth=y_synth_sub,
            pos_label=1,
            min_support=15,
            min_positive_support=5
        )
        self.assertEqual(res_pos.status, SubgroupStatus.EVALUATED)
        self.assertAlmostEqual(res_pos.real_trained_f1, 1.0, places=4)
        self.assertAlmostEqual(res_pos.synthetic_trained_f1, 0.6667, places=4)
        self.assertAlmostEqual(res_pos.delta_f1, 0.3333, places=4)
        self.assertGreater(res_pos.delta_f1, 0)
        self.assertEqual(res_pos.evidence_status, "Performance decline observed")

        # Negative Delta-F1 case:
        # Real is lower (0.6667), Synth is higher (1.0) -> Delta-F1 = -0.3333
        res_neg = evaluate_single_subgroup(
            subgroup=sg,
            df_real_test=self.df_test,
            y_test_true=self.y_true,
            y_pred_real=y_synth_sub,
            y_pred_synth=self.y_pred_real,
            pos_label=1,
            min_support=15,
            min_positive_support=5
        )
        self.assertEqual(res_neg.status, SubgroupStatus.EVALUATED)
        self.assertAlmostEqual(res_neg.real_trained_f1, 0.6667, places=4)
        self.assertAlmostEqual(res_neg.synthetic_trained_f1, 1.0, places=4)
        self.assertAlmostEqual(res_neg.delta_f1, -0.3333, places=4)
        self.assertLess(res_neg.delta_f1, 0)
        self.assertEqual(res_neg.evidence_status, "No clear performance decline observed")

    def test_filter_subgroup_raw_query_safe_and_unsafe(self):
        """Safe raw queries should evaluate cleanly, while unsafe injection queries are blocked."""
        sg_safe = SubgroupDefinition(
            gap_id="SG_SAFE_QUERY",
            name="Safe Query",
            description="test",
            raw_query="age >= 60 and loan == 'yes'"
        )
        mask_safe, err_safe = filter_subgroup_records(self.df_test, sg_safe)
        self.assertIsNone(err_safe)
        self.assertGreater(mask_safe.sum(), 0)

        sg_unsafe = SubgroupDefinition(
            gap_id="SG_UNSAFE_QUERY",
            name="Unsafe Query",
            description="test",
            raw_query="__import__('os').system('echo hack')"
        )
        mask_unsafe, err_unsafe = filter_subgroup_records(self.df_test, sg_unsafe)
        self.assertIsNotNone(err_unsafe)
        self.assertIn("safe condition validation failed", err_unsafe.lower())
        self.assertEqual(mask_unsafe.sum(), 0)


if __name__ == "__main__":
    unittest.main()

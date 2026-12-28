"""
Unit tests for Module 4 validation logic.
Tests Category A: Input validation, schema integrity, target cardinality, leakage prevention.
"""

import unittest
import pandas as pd
import numpy as np

from authenticity_gap.module4.contracts import (
    EvaluationTaskConfig,
    SubgroupDefinition,
    SubgroupCondition
)
from authenticity_gap.module4.validator import (
    validate_dataframe,
    validate_target_and_predictors,
    validate_train_test_split_parameters,
    validate_subgroup_definitions,
    validate_ast_expression,
    Module4ValidationError
)


class TestValidator(unittest.TestCase):
    """Test suite verifying input, schema, and configuration validators."""

    def setUp(self):
        self.df_real_valid = pd.DataFrame({
            "age": [25, 45, 65, 30, 50, 70] * 10,
            "income": [30000, 60000, 80000, 40000, 75000, 90000] * 10,
            "target": [0, 1, 0, 1, 0, 1] * 10
        })
        self.df_synth_valid = pd.DataFrame({
            "age": [24, 46, 64, 31, 49, 71] * 10,
            "income": [31000, 59000, 81000, 39000, 76000, 89000] * 10,
            "target": [0, 1, 0, 1, 0, 1] * 10
        })
        self.config_valid = EvaluationTaskConfig(
            target_column="target",
            positive_label=1,
            predictor_columns=["age", "income"],
            test_size=0.2
        )

    def test_valid_dataframes_pass(self):
        """Valid dataframes should pass validation without exceptions."""
        validate_dataframe(self.df_real_valid, "real")
        validate_dataframe(self.df_synth_valid, "synthetic")
        target, preds, pos = validate_target_and_predictors(
            self.df_real_valid, self.df_synth_valid, self.config_valid
        )
        self.assertEqual(target, "target")
        self.assertEqual(preds, ["age", "income"])
        self.assertEqual(pos, 1)

    def test_empty_dataframe_rejected(self):
        """Empty dataframes should raise Module4ValidationError."""
        with self.assertRaises(Module4ValidationError) as ctx:
            validate_dataframe(pd.DataFrame(), "Real dataset")
        self.assertIn("empty", str(ctx.exception).lower())

    def test_duplicate_column_names_rejected(self):
        """Dataframe with duplicate columns must raise Module4ValidationError."""
        df_dup = pd.DataFrame([[1, 2, 3]], columns=["a", "b", "a"])
        with self.assertRaises(Module4ValidationError) as ctx:
            validate_dataframe(df_dup, "Duplicate test")
        self.assertIn("duplicate", str(ctx.exception).lower())

    def test_missing_target_column_rejected(self):
        """Missing target in real or synthetic dataset must raise error."""
        cfg = EvaluationTaskConfig(target_column="non_existent_target")
        with self.assertRaises(Module4ValidationError) as ctx:
            validate_target_and_predictors(self.df_real_valid, self.df_synth_valid, cfg)
        self.assertIn("not found in real", str(ctx.exception).lower())

    def test_missing_predictor_column_rejected(self):
        """Missing configured predictor column in synthetic dataset must raise error."""
        cfg = EvaluationTaskConfig(
            target_column="target",
            predictor_columns=["age", "unseen_column"]
        )
        with self.assertRaises(Module4ValidationError) as ctx:
            validate_target_and_predictors(self.df_real_valid, self.df_synth_valid, cfg)
        self.assertIn("missing from real dataset", str(ctx.exception).lower())

    def test_target_leakage_into_predictors_rejected(self):
        """Target column included in predictor columns must be rejected to prevent leakage."""
        cfg = EvaluationTaskConfig(
            target_column="target",
            predictor_columns=["age", "target"]
        )
        with self.assertRaises(Module4ValidationError) as ctx:
            validate_target_and_predictors(self.df_real_valid, self.df_synth_valid, cfg)
        self.assertIn("data leakage risk", str(ctx.exception).lower())

    def test_single_class_target_rejected(self):
        """Target column with only 1 class must be rejected for classification."""
        df_single = self.df_real_valid.copy()
        df_single["target"] = 1
        with self.assertRaises(Module4ValidationError) as ctx:
            validate_target_and_predictors(df_single, self.df_synth_valid, self.config_valid)
        self.assertIn("only 1 unique class", str(ctx.exception).lower())

    def test_multiclass_target_rejected(self):
        """Target column with 3 classes must be rejected with unsupported task error."""
        df_multi = self.df_real_valid.copy()
        df_multi.loc[0, "target"] = 2
        with self.assertRaises(Module4ValidationError) as ctx:
            validate_target_and_predictors(df_multi, self.df_synth_valid, self.config_valid)
        self.assertIn("unsupported task type", str(ctx.exception).lower())

    def test_invalid_positive_label_rejected(self):
        """Configured positive label not found in target values must raise error."""
        cfg = EvaluationTaskConfig(
            target_column="target",
            positive_label="YES_NON_EXISTENT",
            predictor_columns=["age", "income"]
        )
        with self.assertRaises(Module4ValidationError) as ctx:
            validate_target_and_predictors(self.df_real_valid, self.df_synth_valid, cfg)
        self.assertIn("positive label", str(ctx.exception).lower())

    def test_train_test_split_ratio_validation(self):
        """Extreme test sizes must be rejected."""
        with self.assertRaises(Module4ValidationError):
            validate_train_test_split_parameters(n_real_records=1000, test_size=0.01)
        with self.assertRaises(Module4ValidationError):
            validate_train_test_split_parameters(n_real_records=1000, test_size=0.60)
        # Small dataset validation
        with self.assertRaises(Module4ValidationError):
            validate_train_test_split_parameters(n_real_records=25, test_size=0.20)

    def test_subgroup_validation_unavailable_features(self):
        """Subgroup referencing non-existent feature should be flagged."""
        sgs = [
            SubgroupDefinition(
                gap_id="SG1",
                name="Valid SG",
                description="test",
                conditions=[SubgroupCondition("age", ">=", 50)]
            ),
            SubgroupDefinition(
                gap_id="SG2",
                name="Invalid SG",
                description="test",
                conditions=[SubgroupCondition("missing_col", "==", "val")]
            )
        ]
        results = validate_subgroup_definitions(sgs, available_columns={"age", "income", "target"})
        self.assertTrue(results[0][1])  # SG1 is valid
        self.assertFalse(results[1][1])  # SG2 is invalid
        self.assertIn("unavailable feature", results[1][2].lower())

    def test_ast_expression_safe_queries(self):
        """Safe queries using comparison, boolean conjunction, and list membership must pass."""
        cols = {"age", "income", "poutcome", "balance"}
        safe_queries = [
            "age >= 60 and poutcome == 'failure'",
            "income > 50000 or balance < 0",
            "poutcome in ['failure', 'other']",
            "age < 25 and balance >= 1000",
            "(age >= 50) & (income <= 30000)"
        ]
        for q in safe_queries:
            is_valid, err = validate_ast_expression(q, cols)
            self.assertTrue(is_valid, f"Query '{q}' should be valid, but got error: {err}")
            self.assertIsNone(err)

    def test_ast_expression_arbitrary_code_injection_rejected(self):
        """Arbitrary code execution, function calls, and attribute access must be rejected."""
        cols = {"age", "income", "poutcome"}
        malicious_queries = [
            "__import__('os').system('dir')",
            "open('secret.txt').read()",
            "age.__class__.__subclasses__()",
            "[x for x in ().__class__.__base__.__subclasses__()]",
            "eval('1 + 1')",
            "exec('import sys')",
            "age >= 50 and exit()",
            "unknown_feature > 10"  # Identifier not in available columns
        ]
        for q in malicious_queries:
            is_valid, err = validate_ast_expression(q, cols)
            self.assertFalse(is_valid, f"Malicious/unsafe query '{q}' must be rejected.")
            self.assertIsNotNone(err)

    def test_subgroup_raw_query_ast_validation(self):
        """SubgroupDefinition using raw_query must be validated by AST validator."""
        cols = {"age", "income", "target"}
        sg_safe = SubgroupDefinition(
            gap_id="SG_SAFE",
            name="Safe query SG",
            description="test",
            raw_query="age >= 60 and income < 40000"
        )
        sg_unsafe = SubgroupDefinition(
            gap_id="SG_UNSAFE",
            name="Unsafe query SG",
            description="test",
            raw_query="__import__('sys').exit(0)"
        )
        results = validate_subgroup_definitions([sg_safe, sg_unsafe], cols)
        self.assertTrue(results[0][1], "Safe raw_query subgroup must be valid.")
        self.assertFalse(results[1][1], "Unsafe raw_query subgroup must be rejected.")
        self.assertIn("disallowed expression", results[1][2].lower())


if __name__ == "__main__":
    unittest.main()

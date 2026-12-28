"""
Unit tests for independent preprocessing pipelines.
Tests Category B: Independent transformer fitting, handling missing values,
unseen categorical levels, and zero data leakage.
"""

import unittest
import pandas as pd
import numpy as np

from authenticity_gap.module4.preprocessor import IndependentDataPreprocessor


class TestPreprocessor(unittest.TestCase):
    """Test suite verifying scikit-learn preprocessing pipeline isolation."""

    def setUp(self):
        self.df_train = pd.DataFrame({
            "age": [25, 40, np.nan, 55],
            "department": ["sales", "engineering", "sales", "hr"],
            "score": [80.5, 95.0, 70.0, np.nan]
        })
        self.df_test_unseen = pd.DataFrame({
            "age": [30, 60],
            "department": ["marketing", "sales"],  # 'marketing' is an unseen category
            "score": [88.0, 92.0]
        })
        self.predictors = ["age", "department", "score"]

    def test_independent_preprocessor_fitting(self):
        """Preprocessor should fit only on training data without errors."""
        prep = IndependentDataPreprocessor.create_for_dataframe(
            self.df_train, self.predictors, scale_numeric=False
        )
        self.assertFalse(prep.is_fitted)
        X_proc = prep.fit_transform(self.df_train)
        self.assertTrue(prep.is_fitted)
        self.assertEqual(X_proc.shape[0], 4)
        # NaN values in training set must be imputed
        self.assertFalse(np.isnan(X_proc).any())

    def test_unseen_categories_handled_gracefully(self):
        """Unseen categorical levels in test set should produce zero-encoded columns without crashing."""
        prep = IndependentDataPreprocessor.create_for_dataframe(
            self.df_train, self.predictors, scale_numeric=False
        )
        prep.fit(self.df_train)
        X_test_proc = prep.transform(self.df_test_unseen)
        self.assertEqual(X_test_proc.shape[0], 2)
        # Dimensions must match training output
        self.assertEqual(X_test_proc.shape[1], len(prep.feature_names_))
        # No NaNs in transformed test data
        self.assertFalse(np.isnan(X_test_proc).any())

    def test_two_preprocessors_maintain_separate_state(self):
        """Real and synthetic preprocessors must maintain independent vocabularies and medians."""
        df_real_train = pd.DataFrame({
            "age": [10.0, 20.0, 30.0],
            "city": ["New York", "Chicago", "New York"]
        })
        df_synth_train = pd.DataFrame({
            "age": [100.0, 200.0, 300.0],
            "city": ["London", "Paris", "London"]
        })

        prep_real = IndependentDataPreprocessor.create_for_dataframe(
            df_real_train, ["age", "city"]
        )
        prep_synth = IndependentDataPreprocessor.create_for_dataframe(
            df_synth_train, ["age", "city"]
        )

        prep_real.fit(df_real_train)
        prep_synth.fit(df_synth_train)

        # Ensure feature names reflect distinct training vocabularies
        self.assertIn("cat__city_Chicago", prep_real.feature_names_)
        self.assertNotIn("cat__city_Paris", prep_real.feature_names_)

        self.assertIn("cat__city_Paris", prep_synth.feature_names_)
        self.assertNotIn("cat__city_Chicago", prep_synth.feature_names_)

    def test_dependency_api_compatibility(self):
        """Verify scikit-learn API compatibility for sparse_output=False and zero_division=np.nan."""
        from sklearn.preprocessing import OneHotEncoder
        from sklearn.metrics import precision_score, recall_score

        # 1. OneHotEncoder sparse_output=False compatibility
        enc = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
        sample_cats = [["cat"], ["dog"], ["cat"]]
        transformed = enc.fit_transform(sample_cats)
        self.assertIsInstance(transformed, np.ndarray, "sparse_output=False must yield dense ndarray")
        self.assertEqual(transformed.shape, (3, 2))

        # 2. zero_division=np.nan compatibility
        y_true = np.array([1, 1, 0])
        y_pred = np.array([0, 0, 0])  # No positive predictions -> denominator is 0
        prec = precision_score(y_true, y_pred, pos_label=1, zero_division=np.nan)
        self.assertTrue(np.isnan(prec), "zero_division=np.nan must return float nan when denominator is zero")

        y_true_none = np.array([0, 0, 0])  # No true positives -> recall denominator is 0
        y_pred_none = np.array([0, 1, 0])
        rec = recall_score(y_true_none, y_pred_none, pos_label=1, zero_division=np.nan)
        self.assertTrue(np.isnan(rec), "zero_division=np.nan must return float nan when ground truth positives is zero")


if __name__ == "__main__":
    unittest.main()


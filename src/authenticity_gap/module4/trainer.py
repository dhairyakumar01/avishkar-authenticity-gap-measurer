"""
Model training and inference execution for Module 4 experiments.
Trains identical scikit-learn classifier configurations independently
on real and synthetic training partitions.
"""

from typing import Any, Dict, Optional, Tuple
import numpy as np
from sklearn.base import ClassifierMixin
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression


SUPPORTED_CLASSIFIER_FAMILIES = ("RandomForest", "LogisticRegression")


def instantiate_classifier(
    family: str = "RandomForest",
    params: Optional[Dict[str, Any]] = None,
    random_state: int = 42,
) -> ClassifierMixin:
    """
    Instantiate a supported scikit-learn classifier with a deterministic seed.
    Raises ValueError for unsupported classifier families instead of silently
    substituting a different model architecture.
    """
    if not isinstance(family, str) or not family.strip():
        raise ValueError(
            f"Unsupported classifier family: {family!r}. "
            f"Supported families: {', '.join(SUPPORTED_CLASSIFIER_FAMILIES)}."
        )

    params = dict(params) if params else {}
    norm = family.strip().lower()

    if norm in ("randomforest", "random_forest", "rf"):
        rf_params = {
            "n_estimators": 100,
            "max_depth": 10,
            "min_samples_split": 5,
            "random_state": random_state,
            "n_jobs": 1,
        }
        rf_params.update(params)
        return RandomForestClassifier(**rf_params)

    if norm in ("logisticregression", "logistic_regression", "lr"):
        lr_params = {
            "max_iter": 1000,
            "random_state": random_state,
        }
        lr_params.update(params)
        return LogisticRegression(**lr_params)

    raise ValueError(
        f"Unsupported classifier family: {family!r}. "
        f"Supported families: {', '.join(SUPPORTED_CLASSIFIER_FAMILIES)}. "
        "Silent fallback to a different model family is disabled."
    )


def canonical_classifier_name(family: str) -> str:
    """Normalize accepted aliases to canonical family name; raises on unsupported values."""
    if not isinstance(family, str) or not family.strip():
        raise ValueError(
            f"Unsupported classifier family: {family!r}. "
            f"Supported families: {', '.join(SUPPORTED_CLASSIFIER_FAMILIES)}."
        )
    norm = family.strip().lower()
    if norm in ("randomforest", "random_forest", "rf"):
        return "RandomForest"
    if norm in ("logisticregression", "logistic_regression", "lr"):
        return "LogisticRegression"
    raise ValueError(
        f"Unsupported classifier family: {family!r}. "
        f"Supported families: {', '.join(SUPPORTED_CLASSIFIER_FAMILIES)}."
    )


class ExperimentTrainer:
    """Trains and manages model inference for Real or Synthetic experiments."""

    def __init__(self, experiment_name: str, classifier: ClassifierMixin):
        self.experiment_name = experiment_name
        self.classifier = classifier
        self.is_trained: bool = False
        self.classes_: Optional[np.ndarray] = None

    def fit(self, X_train: np.ndarray, y_train: np.ndarray) -> "ExperimentTrainer":
        """Fit classifier on preprocessed training partition."""
        self.classifier.fit(X_train, y_train)
        self.classes_ = self.classifier.classes_
        self.is_trained = True
        return self

    def predict(self, X_test: np.ndarray) -> np.ndarray:
        """Generate class predictions on preprocessed held-out test records."""
        if not self.is_trained:
            raise RuntimeError(f"Experiment '{self.experiment_name}' model has not been trained.")
        return self.classifier.predict(X_test)

    def predict_proba(self, X_test: np.ndarray) -> Optional[np.ndarray]:
        """Generate class probabilities if supported by estimator."""
        if not self.is_trained:
            raise RuntimeError(f"Experiment '{self.experiment_name}' model has not been trained.")
        if hasattr(self.classifier, "predict_proba"):
            return self.classifier.predict_proba(X_test)
        return None

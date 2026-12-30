"""
Independent preprocessing pipeline construction for Module 4.
Ensures zero data leakage: Real and Synthetic experiments fit their own
imputation and encoding pipelines on their respective training sets only.
"""

from typing import List, Tuple, Dict, Any, Optional
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


class IndependentDataPreprocessor:
    """
    Modular preprocessing wrapper encapsulating scikit-learn transformers.
    Maintains separate, independent state for real vs synthetic training domains.
    """

    def __init__(
        self,
        predictor_columns: List[str],
        numerical_columns: Optional[List[str]] = None,
        categorical_columns: Optional[List[str]] = None,
        scale_numeric: bool = False
    ):
        self.predictor_columns = predictor_columns
        self.numerical_columns = numerical_columns or []
        self.categorical_columns = categorical_columns or []
        self.scale_numeric = scale_numeric
        self.pipeline: Optional[ColumnTransformer] = None
        self.feature_names_: List[str] = []
        self.is_fitted: bool = False

    @classmethod
    def create_for_dataframe(
        cls,
        df: pd.DataFrame,
        predictor_columns: List[str],
        scale_numeric: bool = False
    ) -> "IndependentDataPreprocessor":
        """
        Inspect dataframe dtypes and create appropriate ColumnTransformer.
        """
        num_cols = []
        cat_cols = []
        for col in predictor_columns:
            if col in df.columns:
                if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
                    num_cols.append(col)
                else:
                    cat_cols.append(col)

        return cls(
            predictor_columns=predictor_columns,
            numerical_columns=num_cols,
            categorical_columns=cat_cols,
            scale_numeric=scale_numeric
        )

    def _build_pipeline(self) -> ColumnTransformer:
        """Construct ColumnTransformer with imputation and encoding."""
        transformers = []

        if self.numerical_columns:
            num_steps = [("imputer", SimpleImputer(strategy="median"))]
            if self.scale_numeric:
                num_steps.append(("scaler", StandardScaler()))
            num_pipeline = Pipeline(steps=num_steps)
            transformers.append(("num", num_pipeline, self.numerical_columns))

        if self.categorical_columns:
            # RandomForest internally casts to float32 anyway; keep float64 for scaled linear models
            enc_dtype = np.float64 if self.scale_numeric else np.float32
            cat_pipeline = Pipeline(steps=[
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False, dtype=enc_dtype))
            ])
            transformers.append(("cat", cat_pipeline, self.categorical_columns))

        return ColumnTransformer(transformers=transformers, remainder="drop")

    def fit(self, X: pd.DataFrame) -> "IndependentDataPreprocessor":
        """
        Fit preprocessing strictly on training partition features.
        Zero test-set information is observed.
        """
        X_sub = X[self.predictor_columns]

        self.pipeline = self._build_pipeline()
        self.pipeline.fit(X_sub)

        try:
            self.feature_names_ = list(self.pipeline.get_feature_names_out())
        except Exception:
            self.feature_names_ = [f"feat_{i}" for i in range(self.pipeline.transform(X_sub[:1]).shape[1])]

        self.is_fitted = True
        return self

    def transform(self, X: pd.DataFrame) -> np.ndarray:
        """
        Transform features using parameters learned exclusively from training partition.
        Handles unseen categorical levels by setting them to zero.
        """
        if not self.is_fitted or self.pipeline is None:
            raise RuntimeError("Preprocessor must be fitted before transforming data.")

        return self.pipeline.transform(X[self.predictor_columns])

    def fit_transform(self, X: pd.DataFrame) -> np.ndarray:
        """Fit on training data and return transformed representation in one pass."""
        X_sub = X[self.predictor_columns]
        self.pipeline = self._build_pipeline()
        Xt = self.pipeline.fit_transform(X_sub)
        if not self.scale_numeric and getattr(Xt, "dtype", None) != np.float32:
            Xt = Xt.astype(np.float32, copy=False)
        try:
            self.feature_names_ = list(self.pipeline.get_feature_names_out())
        except Exception:
            self.feature_names_ = [f"feat_{i}" for i in range(Xt.shape[1])]
        self.is_fitted = True
        return Xt

"""
Strict JSON compliance utilities for Avishkar.
Enforces RFC 8259 compliance across all API endpoints, persistence layers, and exports.
Guarantees that non-finite floating point values (NaN, +Infinity, -Infinity)
and pandas/numpy missing markers (pd.NA, pd.NaT, np.nan) are safely represented
as standard JSON null values rather than non-standard tokens.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
from flask.json.provider import DefaultJSONProvider


def sanitize_for_json(obj: Any) -> Any:
    """
    Recursively sanitize objects for strict JSON compliance (RFC 8259).
    - Converts NaN, +Infinity, -Infinity, pd.NA, pd.NaT to None (which serializes as null).
    - Converts NumPy scalar types to native Python types (int, float, bool).
    - Converts NumPy ndarrays and pandas Series to lists.
    - Sanitizes nested dictionaries, lists, tuples, and sets.
    """
    if obj is None:
        return None

    # Handle pandas missing value sentinels
    try:
        if obj is pd.NA or obj is pd.NaT:
            return None
    except Exception:
        pass

    # Handle floating point and numpy floating types
    if isinstance(obj, (float, np.floating)):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return float(obj)

    # Handle booleans and numpy booleans (Must check BEFORE int because bool is a subclass of int)
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)

    # Handle integers and numpy integers
    if isinstance(obj, (int, np.integer)):
        return int(obj)

    # Handle complex numbers (if any statistical calculation returns complex)
    if isinstance(obj, complex):
        return None if (math.isnan(obj.real) or math.isinf(obj.real)) else float(obj.real)

    # Handle dictionaries
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}

    # Handle lists, tuples, sets
    if isinstance(obj, (list, tuple, set)):
        return [sanitize_for_json(x) for x in obj]

    # Handle NumPy ndarrays
    if isinstance(obj, np.ndarray):
        return [sanitize_for_json(x) for x in obj.tolist()]

    # Handle pandas Series
    if isinstance(obj, pd.Series):
        return [sanitize_for_json(x) for x in obj.tolist()]

    # Handle pandas DataFrames
    if isinstance(obj, pd.DataFrame):
        return clean_df_preview(obj, len(obj))

    return obj


def clean_df_preview(df: pd.DataFrame, n: int = 5) -> List[Dict[str, Any]]:
    """
    Safely extract first n rows of a DataFrame as a list of dicts with all
    NaN, Inf, and NA values converted to Python None (JSON null).
    """
    if df is None or df.empty:
        return []

    sub = df.head(n).copy()
    records = sub.to_dict(orient="records")
    return [{str(k): sanitize_for_json(v) for k, v in row.items()} for row in records]


class StrictJSONProvider(DefaultJSONProvider):
    """
    Custom Flask JSON provider that guarantees 100% RFC 8259 compliant JSON.
    Recursively transforms non-compliant float values (NaN, Inf) into JSON nulls
    and sets allow_nan=False to strictly catch any unhandled non-compliant tokens.
    """

    def dumps(self, obj: Any, **kwargs: Any) -> str:
        # Enforce allow_nan=False for strict compliance
        kwargs.pop("allow_nan", None)
        sanitized = sanitize_for_json(obj)
        return super().dumps(sanitized, allow_nan=False, **kwargs)

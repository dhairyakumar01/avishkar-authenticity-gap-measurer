"""
Automatic, explainable target discovery and multi-task TRTR/TSTR evaluation
for Module 4 (Predictive Performance).

Responsibilities:
- Inspect aligned real and synthetic datasets to identify scientifically
  defensible predictive targets (binary classification, multiclass
  classification, or continuous regression).
- Reject identifiers, monotonic keys, timestamps, constant/near-constant
  columns, free-text fields, high-missingness columns, and columns lacking
  usable predictors or valid class support.
- Score and rank eligible candidates with transparent, deterministic rules
  and plain-language rationales.
- Provide leak-free TRTR vs. TSTR evaluators for multiclass classification
  and continuous regression (binary classification delegates directly to the
  existing authoritative Module4Evaluator).
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    explained_variance_score,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


MIN_ROWS_FOR_EVAL = 30
MAX_MISSING_RATE = 0.30
MAX_CLASSIFICATION_CLASSES = 15
MIN_REAL_CLASS_COUNT = 5
MIN_SYNTH_CLASS_COUNT = 2
MAX_ALTERNATIVES_REPORTED = 6

# Identifier / key / PII / non-outcome patterns
_ID_NAME_RE = re.compile(
    r"(?:^|[_\-\s])(id|uuid|guid|ssn|sin|ein|nin|email|e_mail|mail|phone|mobile|tel|"
    r"fax|url|uri|link|website|ip|ip_address|mac|hash|sha|md5|token|key|index|idx|"
    r"row_num|rownum|row_id|record_id|serial|barcode|sku|zip|zipcode|postal|"
    r"postcode|pincode|account_num|account_no|card_num|passport|license_no)(?:$|[_\-\s])"
    r"|^unnamed[:\s_\d]*$|_id$|id$|^id_|\buser_?id\b|\bcust(?:omer)?_?id\b|\bpatient_?id\b|"
    r"\bstudent_?id\b|\border_?id\b|\btransaction_?id\b|\bsession_?id\b",
    re.IGNORECASE,
)

# Timestamp / date patterns
_TIME_NAME_RE = re.compile(
    r"(?:^|[_\-\s])(date|datetime|timestamp|time|created_at|updated_at|deleted_at|"
    r"modified_at|dob|birth_?date|birthdate|signup_date|order_date|event_time|"
    r"trans_date|start_date|end_date)(?:$|[_\-\s])|_at$|_dt$|_date$|_time$|timestamp$",
    re.IGNORECASE,
)

# Strong outcome / target semantic keywords
_STRONG_OUTCOME_RE = re.compile(
    r"(?:^|[_\-\s])(target|label|outcome|class|response|subscribed|subscription|"
    r"default|defaulted|churn|churned|fraud|fraudulent|approved|rejected|approval|"
    r"diagnosis|disease|diagnosed|survived|survival|readmitted|readmission|"
    r"purchased|purchase|converted|conversion|clicked|attrition|dropout|passed|"
    r"failed|result|status|loan_status|credit_risk|risk_flag|is_fraud|has_default|"
    r"deposit_subscribed|y)(?:$|[_\-\s])|^is_|^has_",
    re.IGNORECASE,
)

# Strong continuous outcome / regression keywords
_STRONG_REG_OUTCOME_RE = re.compile(
    r"(?:^|[_\-\s])(price|salary|income|revenue|sales|amount|cost|charges|charge|"
    r"profit|loss|claim|claim_amount|premium|yield|return|mpg|medv|fare|valuation|"
    r"spend|spending|expense|balance_due|payout|grade|gpa|rating|demand|target|"
    r"outcome|label|score|value|total_amount|net_income)(?:$|[_\-\s])",
    re.IGNORECASE,
)

# Generic descriptive/auxiliary numeric attributes (valid only if strongly justified or sole candidate)
_DESCRIPTOR_NAME_RE = re.compile(
    r"(?:^|[_\-\s])(age|height|weight|year|month|day|hour|minute|second|weekday|"
    r"lat|lon|lng|latitude|longitude|coord|zip|pincode|code|version|page|step|"
    r"sequence|seq|rank|duration)(?:$|[_\-\s])",
    re.IGNORECASE,
)

# Classic post-outcome / leakage-prone column hint
_LEAKAGE_HINT_RE = re.compile(
    r"(?:^|[_\-\s])(duration|post_|after_|leak|future_|next_)(?:$|[_\-\s])|^post_|^after_|^future_",
    re.IGNORECASE,
)

_HIGH_MISSING_TEXT_RE = re.compile(r"^[a-zA-Z0-9_\s\-\.\,]{20,}$")


def _looks_like_datetime(series: pd.Series, col_name: str) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    if _TIME_NAME_RE.search(col_name):
        non_null = series.dropna()
        if non_null.empty:
            return True
        if pd.api.types.is_numeric_dtype(non_null):
            # Numeric years (e.g. 2015..2025) aren't raw timestamps, but unix epoch ints are
            med = float(np.nanmedian(non_null.astype(float)))
            return med > 1e8
        sample = non_null.astype(str).head(100)
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
        return float(parsed.notna().mean()) >= 0.7
    if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
        non_null = series.dropna().astype(str)
        if non_null.empty:
            return False
        sample = non_null.head(80)
        # Only try datetime parsing if strings look date-like (avoid coercing numbers or plain text)
        date_like_frac = float(sample.str.contains(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|T\d{2}:\d{2}", regex=True).mean())
        if date_like_frac >= 0.6:
            parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
            return float(parsed.notna().mean()) >= 0.8
    return False


def _looks_like_identifier(series: pd.Series, col_name: str) -> Tuple[bool, Optional[str]]:
    if _ID_NAME_RE.search(col_name.strip()):
        return True, f"Column name '{col_name}' indicates an identifier, key, or contact field."
    non_null = series.dropna()
    n = len(non_null)
    if n == 0:
        return True, f"Column '{col_name}' contains only missing values."
    nunique = int(non_null.nunique())
    unique_ratio = nunique / n if n else 0.0

    # Integer monotonic sequence (typical surrogate primary key)
    if pd.api.types.is_integer_dtype(non_null) and nunique >= 20 and unique_ratio >= 0.95:
        if non_null.is_monotonic_increasing or non_null.is_monotonic_decreasing:
            return True, f"Column '{col_name}' is a nearly unique monotonic integer sequence (identifier-like)."
        if unique_ratio >= 0.99 and n >= 50 and not _STRONG_REG_OUTCOME_RE.search(col_name):
            return True, f"Column '{col_name}' is virtually unique ({unique_ratio*100:.0f}% distinct integers) without an outcome name."

    # High-cardinality unique strings (codes, emails, UUIDs, names)
    if (pd.api.types.is_object_dtype(non_null) or pd.api.types.is_string_dtype(non_null)) and nunique > 15:
        if unique_ratio >= 0.90:
            return True, f"Column '{col_name}' has very high unique text cardinality ({unique_ratio*100:.0f}% unique)."
    return False, None


def _is_usable_predictor(series: pd.Series, col_name: str) -> bool:
    if _ID_NAME_RE.search(col_name.strip()):
        return False
    if _looks_like_datetime(series, col_name):
        return False
    non_null = series.dropna()
    if len(non_null) == 0 or non_null.nunique() < 2:
        return False
    if float(series.isna().mean()) > 0.80:
        return False
    return True


def _canonical_value_set(series: pd.Series) -> set:
    vals = set()
    for v in series.dropna().unique():
        if isinstance(v, (bool, np.bool_)):
            vals.add(("bool", bool(v)))
        elif isinstance(v, (int, np.integer)):
            vals.add(("num", int(v)))
        elif isinstance(v, (float, np.floating)):
            fv = float(v)
            vals.add(("num", int(fv) if fv.is_integer() else round(fv, 8)))
        else:
            vals.add(("str", str(v).strip()))
    return vals


def _compute_exact_overlap(real_df: pd.DataFrame, synth_df: pd.DataFrame, cols: List[str]) -> Tuple[int, float]:
    """Compute exact row overlap between synthetic rows and real rows across aligned columns."""
    use_cols = [c for c in cols if c in real_df.columns and c in synth_df.columns]
    if not use_cols or real_df.empty or synth_df.empty:
        return 0, 0.0
    try:
        r_hashes = set(pd.util.hash_pandas_object(real_df[use_cols].fillna("__NA__").astype(str), index=False).tolist())
        s_hashes = pd.util.hash_pandas_object(synth_df[use_cols].fillna("__NA__").astype(str), index=False).tolist()
        overlap = sum(1 for h in s_hashes if h in r_hashes)
        return int(overlap), round(overlap / len(synth_df), 4)
    except Exception:
        return 0, 0.0


def _build_plain_rationale(col: str, task_type: str, n_classes: Optional[int], miss_pct: float, is_strong_name: bool, minority_pct: Optional[float]) -> str:
    if task_type == "binary_classification":
        base = f"Automatically identified '{col}' as the prediction outcome because it is a clean binary variable"
        if is_strong_name:
            base += " with an outcome-style name"
        if minority_pct is not None:
            base += f" (minority class {minority_pct:.1f}%"
            if miss_pct > 0:
                base += f", {miss_pct:.1f}% missing)"
            else:
                base += ", no missing values)"
        base += "."
        return base
    if task_type == "multiclass_classification":
        base = f"Automatically identified '{col}' as a multiclass prediction outcome ({n_classes} classes)"
        if is_strong_name:
            base += " with an outcome-style name"
        if minority_pct is not None:
            base += f" (smallest class {minority_pct:.1f}%)"
        base += "."
        return base
    base = f"Automatically identified '{col}' as a continuous prediction target for regression"
    if is_strong_name:
        base += " based on its outcome-style name and numeric distribution"
    base += f" ({miss_pct:.1f}% missing)."
    return base


def discover_eligible_targets(
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    domain: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Inspect aligned real and synthetic DataFrames and rank scientifically
    eligible predictive targets.

    Returns a JSON-serializable report dict:
    {
        "status": "eligible" | "no_eligible_target",
        "selection_policy": "...",
        "selected_target": Optional[str],
        "selected_candidate": Optional[dict],
        "eligible_count": int,
        "candidates": [...ranked eligible...],
        "alternative_candidates": [...all except selected...],
        "rejected_columns": [{"column": ..., "reason": ...}],
        "summary_reason": str,
    }
    """
    aligned_cols = [c for c in real_df.columns if c in synth_df.columns]
    rejected: List[Dict[str, str]] = []
    candidates: List[Dict[str, Any]] = []

    if len(aligned_cols) < 2:
        return {
            "status": "no_eligible_target",
            "selection_policy": "semantic_suitability_and_statistical_validity_v1",
            "selected_target": None,
            "selected_candidate": None,
            "eligible_count": 0,
            "candidates": [],
            "alternative_candidates": [],
            "rejected_columns": [{"column": c, "reason": "Insufficient aligned columns (at least 1 target + 1 predictor required)."} for c in aligned_cols],
            "summary_reason": "Predictive performance evaluation unavailable: dataset has fewer than 2 aligned columns.",
        }

    if len(real_df) < MIN_ROWS_FOR_EVAL or len(synth_df) < MIN_ROWS_FOR_EVAL:
        return {
            "status": "no_eligible_target",
            "selection_policy": "semantic_suitability_and_statistical_validity_v1",
            "selected_target": None,
            "selected_candidate": None,
            "eligible_count": 0,
            "candidates": [],
            "alternative_candidates": [],
            "rejected_columns": [{"column": c, "reason": f"Insufficient rows (real={len(real_df)}, synth={len(synth_df)}; minimum {MIN_ROWS_FOR_EVAL} required)."} for c in aligned_cols],
            "summary_reason": (
                f"Predictive performance evaluation unavailable: at least {MIN_ROWS_FOR_EVAL} rows are required "
                f"in both datasets for a valid held-out evaluation (found {len(real_df)} real, {len(synth_df)} synthetic)."
            ),
        }

    # Pre-check which columns are usable predictors
    usable_predictor_flags = {
        c: _is_usable_predictor(real_df[c], c) and _is_usable_predictor(synth_df[c], c)
        for c in aligned_cols
    }

    for idx, col in enumerate(aligned_cols):
        r_ser = real_df[col]
        s_ser = synth_df[col]
        warnings: List[str] = []

        # 1. Missingness check
        r_miss = float(r_ser.isna().mean())
        s_miss = float(s_ser.isna().mean())
        max_miss = max(r_miss, s_miss)
        if max_miss > MAX_MISSING_RATE:
            rejected.append({
                "column": col,
                "reason": f"Too many missing values (real={r_miss*100:.1f}%, synthetic={s_miss*100:.1f}%; max {MAX_MISSING_RATE*100:.0f}%).",
            })
            continue

        # 2. Valid non-null row count
        r_nn = r_ser.dropna()
        s_nn = s_ser.dropna()
        if len(r_nn) < MIN_ROWS_FOR_EVAL or len(s_nn) < MIN_ROWS_FOR_EVAL:
            rejected.append({
                "column": col,
                "reason": f"Too few non-null values (real={len(r_nn)}, synthetic={len(s_nn)}; min {MIN_ROWS_FOR_EVAL}).",
            })
            continue

        # 3. Datetime / timestamp check
        if _looks_like_datetime(r_ser, col) or _looks_like_datetime(s_ser, col):
            rejected.append({
                "column": col,
                "reason": "Timestamp or date column is not a valid supervised prediction target.",
            })
            continue

        # 4. Identifier / key check
        is_id, id_reason = _looks_like_identifier(r_ser, col)
        if is_id:
            rejected.append({"column": col, "reason": id_reason or "Identifier-like column."})
            continue

        # 5. Usable predictors remaining
        rem_predictors = [c for c in aligned_cols if c != col and usable_predictor_flags.get(c, False)]
        if not rem_predictors:
            rejected.append({
                "column": col,
                "reason": "No usable predictive feature columns remain if this column is selected as target.",
            })
            continue

        r_nunique = int(r_nn.nunique())
        s_nunique = int(s_nn.nunique())
        if r_nunique < 2 or s_nunique < 2:
            rejected.append({
                "column": col,
                "reason": f"Constant or single-value column (real unique={r_nunique}, synthetic unique={s_nunique}).",
            })
            continue

        is_numeric = pd.api.types.is_numeric_dtype(r_nn) and pd.api.types.is_numeric_dtype(s_nn) and not pd.api.types.is_bool_dtype(r_nn)
        is_strong_cls_name = bool(_STRONG_OUTCOME_RE.search(col.strip()))
        is_strong_reg_name = bool(_STRONG_REG_OUTCOME_RE.search(col.strip()))
        is_descriptor_name = bool(_DESCRIPTOR_NAME_RE.search(col.strip()))
        is_leak_hint = bool(_LEAKAGE_HINT_RE.search(col.strip()))

        task_type: Optional[str] = None
        minority_pct: Optional[float] = None
        balance_score = 0.0
        n_classes: Optional[int] = None

        # Decide task type
        if r_nunique == 2 and s_nunique == 2:
            r_keys = _canonical_value_set(r_nn)
            s_keys = _canonical_value_set(s_nn)
            if r_keys != s_keys:
                rejected.append({
                    "column": col,
                    "reason": "Binary class labels do not match between real and synthetic datasets.",
                })
                continue
            r_counts = r_nn.value_counts()
            s_counts = s_nn.value_counts()
            if int(r_counts.min()) < MIN_REAL_CLASS_COUNT or int(s_counts.min()) < MIN_SYNTH_CLASS_COUNT:
                rejected.append({
                    "column": col,
                    "reason": (
                        f"Insufficient minority-class support (real min={int(r_counts.min())}, "
                        f"synthetic min={int(s_counts.min())}; requires >= {MIN_REAL_CLASS_COUNT} real and >= {MIN_SYNTH_CLASS_COUNT} synthetic)."
                    ),
                })
                continue
            task_type = "binary_classification"
            n_classes = 2
            minority_pct = float(r_counts.min() / len(r_nn) * 100.0)
            if minority_pct < 5.0:
                warnings.append(f"Highly imbalanced binary target (minority class {minority_pct:.1f}%); interpret accuracy cautiously alongside Balanced Accuracy and PR-AUC.")
            probs = (r_counts / r_counts.sum()).values
            entropy = float(-np.sum(probs * np.log(probs + 1e-12)))
            balance_score = float(entropy / np.log(2)) * 15.0

        elif (not is_numeric and 3 <= r_nunique <= MAX_CLASSIFICATION_CLASSES) or (
            is_numeric and pd.api.types.is_integer_dtype(r_nn) and 3 <= r_nunique <= 10 and not is_strong_reg_name
        ):
            r_keys = _canonical_value_set(r_nn)
            s_keys = _canonical_value_set(s_nn)
            common_keys = r_keys & s_keys
            if len(common_keys) < 2:
                rejected.append({
                    "column": col,
                    "reason": "Multiclass labels have fewer than 2 shared classes across real and synthetic datasets.",
                })
                continue
            r_counts = r_nn.value_counts()
            s_counts = s_nn.value_counts()
            if int(r_counts.min()) < MIN_REAL_CLASS_COUNT or int(s_counts.min()) < MIN_SYNTH_CLASS_COUNT:
                rejected.append({
                    "column": col,
                    "reason": (
                        f"Insufficient per-class support for multiclass evaluation "
                        f"(smallest real class={int(r_counts.min())}, synthetic={int(s_counts.min())})."
                    ),
                })
                continue
            if r_nunique > max(1, int(0.25 * len(r_nn))):
                rejected.append({
                    "column": col,
                    "reason": f"Too many classes ({r_nunique}) relative to row count ({len(r_nn)}).",
                })
                continue
            task_type = "multiclass_classification"
            n_classes = r_nunique
            minority_pct = float(r_counts.min() / len(r_nn) * 100.0)
            if minority_pct < 5.0:
                warnings.append(f"Imbalanced multiclass target (smallest class {minority_pct:.1f}%); prioritize Macro F1 and Balanced Accuracy.")
            if r_keys != s_keys:
                missing_c = len(r_keys - s_keys)
                warnings.append(f"Synthetic dataset is missing {missing_c} class(es) present in real data; TSTR performance may degrade.")
            probs = (r_counts / r_counts.sum()).values
            entropy = float(-np.sum(probs * np.log(probs + 1e-12)))
            balance_score = float(entropy / np.log(r_nunique)) * 15.0

        elif is_numeric and r_nunique >= 3:
            r_vals = pd.to_numeric(r_nn, errors="coerce").dropna()
            s_vals = pd.to_numeric(s_nn, errors="coerce").dropna()
            r_std = float(r_vals.std()) if len(r_vals) > 1 else 0.0
            s_std = float(s_vals.std()) if len(s_vals) > 1 else 0.0
            if not np.isfinite(r_std) or r_std <= 1e-12 or not np.isfinite(s_std) or s_std <= 1e-12:
                rejected.append({
                    "column": col,
                    "reason": "Near-zero variance numeric column is not suitable for regression.",
                })
                continue
            top_share = float(r_vals.value_counts(normalize=True).iloc[0])
            if top_share >= 0.95:
                rejected.append({
                    "column": col,
                    "reason": f"Numeric column is dominated by a single value ({top_share*100:.1f}% identical).",
                })
                continue
            if top_share >= 0.80:
                warnings.append(f"Skewed target distribution ({top_share*100:.1f}% share a single value); regression R² may be unstable.")
            task_type = "regression"
            balance_score = (1.0 - min(top_share, 0.9)) * 15.0

        else:
            rejected.append({
                "column": col,
                "reason": (
                    f"Unsupported or ambiguous target type/cardinality "
                    f"(numeric={is_numeric}, real unique={r_nunique}, synthetic unique={s_nunique})."
                ),
            })
            continue

        # Score candidate transparently (0..100 scale)
        is_strong_name = is_strong_reg_name if task_type == "regression" else is_strong_cls_name
        score = 0.0
        reasons: List[str] = []

        if is_strong_name:
            score += 35.0
            reasons.append("outcome-style column name")
        elif task_type in ("binary_classification", "multiclass_classification") and is_strong_reg_name:
            score += 18.0
            reasons.append("meaningful domain name")

        if task_type == "binary_classification":
            score += 25.0
            reasons.append("binary classification (authoritative Module 4 support)")
        elif task_type == "multiclass_classification":
            score += 18.0 if (n_classes or 0) <= 10 else 12.0
            reasons.append(f"multiclass classification ({n_classes} classes)")
        else:
            score += 16.0 if is_strong_reg_name else 10.0
            reasons.append("continuous numeric regression")

        completeness_score = (1.0 - max_miss) * 20.0
        score += completeness_score
        score += balance_score

        if idx == len(aligned_cols) - 1:
            score += 5.0
            reasons.append("last column position")

        if is_descriptor_name and not is_strong_name:
            score -= 14.0
            warnings.append(f"'{col}' resembles a descriptive input attribute rather than a primary outcome.")
        if is_leak_hint:
            score -= 18.0
            warnings.append(f"'{col}' may be post-outcome or leakage-prone in some domains (review before operational use).")

        # Require a minimal defensibility bar when NO column looks like an outcome
        # (prevents picking meaningless pure-numeric noise columns in degenerate tables)
        if task_type == "regression" and is_descriptor_name and not is_strong_reg_name and score < 25.0:
            rejected.append({
                "column": col,
                "reason": "Descriptive numeric attribute without outcome justification.",
            })
            continue

        candidates.append({
            "column": col,
            "task_type": task_type,
            "score": round(score, 2),
            "n_unique_real": r_nunique,
            "n_unique_synth": s_nunique,
            "missing_rate_real": round(r_miss, 4),
            "missing_rate_synth": round(s_miss, 4),
            "minority_class_pct": round(minority_pct, 2) if minority_pct is not None else None,
            "usable_predictor_count": len(rem_predictors),
            "is_strong_outcome_name": is_strong_name,
            "signals": reasons,
            "warnings": warnings,
            "rationale": _build_plain_rationale(col, task_type, n_classes, max_miss * 100.0, is_strong_name, minority_pct),
        })

    if not candidates:
        return {
            "status": "no_eligible_target",
            "selection_policy": "semantic_suitability_and_statistical_validity_v1",
            "selected_target": None,
            "selected_candidate": None,
            "eligible_count": 0,
            "candidates": [],
            "alternative_candidates": [],
            "rejected_columns": rejected,
            "summary_reason": "Predictive performance evaluation unavailable: no suitable supervised target could be identified in this dataset.",
        }

    # Sort deterministically: highest score, then strong outcome name, then lower missingness, then column name
    candidates.sort(
        key=lambda c: (-c["score"], not c["is_strong_outcome_name"], c["missing_rate_real"], c["column"])
    )
    selected = candidates[0]
    alternatives = candidates[1: 1 + MAX_ALTERNATIVES_REPORTED]

    if len(candidates) == 1:
        summary_reason = selected["rationale"]
    else:
        alt_names = ", ".join(f"'{a['column']}'" for a in alternatives[:3])
        extra = f" (and {len(candidates) - 1 - 3} more)" if len(candidates) > 4 else ""
        summary_reason = (
            f"{selected['rationale']} Selected as the strongest of {len(candidates)} eligible candidates "
            f"(other candidates: {alt_names}{extra})."
        )

    return {
        "status": "eligible",
        "selection_policy": "semantic_suitability_and_statistical_validity_v1",
        "selected_target": selected["column"],
        "selected_candidate": selected,
        "eligible_count": len(candidates),
        "candidates": candidates[: 1 + MAX_ALTERNATIVES_REPORTED],
        "alternative_candidates": alternatives,
        "rejected_columns": rejected,
        "summary_reason": summary_reason,
    }


def _build_preprocessor(X_df: pd.DataFrame) -> ColumnTransformer:
    num_cols = X_df.select_dtypes(include=[np.number]).columns.tolist()
    cat_cols = [c for c in X_df.columns if c not in num_cols]
    transformers = []
    if num_cols:
        transformers.append((
            "num",
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
            ]),
            num_cols,
        ))
    if cat_cols:
        transformers.append((
            "cat",
            Pipeline([
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
            ]),
            cat_cols,
        ))
    return ColumnTransformer(transformers=transformers, remainder="drop")


def run_multiclass_trtr_tstr(
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    target_column: str,
    test_size: float = 0.2,
    random_state: int = 42,
    dataset_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Leak-free TRTR vs. TSTR evaluation for multiclass classification targets."""
    feature_cols = [
        c for c in real_df.columns
        if c != target_column and c in synth_df.columns and _is_usable_predictor(real_df[c], c)
    ]
    if not feature_cols:
        return {
            "status": "ineligible",
            "task_type": "multiclass_classification",
            "target_column": target_column,
            "reason": "No usable predictor columns remain for multiclass evaluation.",
        }

    r_clean = real_df[feature_cols + [target_column]].dropna(subset=[target_column]).copy()
    s_clean = synth_df[feature_cols + [target_column]].dropna(subset=[target_column]).copy()
    y_real = r_clean[target_column].astype(str)
    y_synth = s_clean[target_column].astype(str)
    X_real = r_clean[feature_cols]
    X_synth = s_clean[feature_cols]

    min_c = int(y_real.value_counts().min())
    strat = y_real if min_c >= 2 and (len(y_real) * test_size) >= y_real.nunique() else None
    X_train_r, X_test_r, y_train_r, y_test_r = train_test_split(
        X_real, y_real, test_size=test_size, random_state=random_state, stratify=strat
    )

    overlap_cnt, overlap_ratio = _compute_exact_overlap(X_test_r.assign(**{target_column: y_test_r}), s_clean, feature_cols + [target_column])

    # Independent dual preprocessing pipelines (no leakage between real & synth training)
    prep_r = _build_preprocessor(X_train_r)
    Xr_tr = prep_r.fit_transform(X_train_r)
    Xr_te = prep_r.transform(X_test_r)

    prep_s = _build_preprocessor(X_synth)
    Xs_tr = prep_s.fit_transform(X_synth)
    Xs_te = prep_s.transform(X_test_r)

    clf_r = RandomForestClassifier(n_estimators=100, max_depth=10, min_samples_split=5, random_state=random_state, n_jobs=1)
    clf_s = RandomForestClassifier(n_estimators=100, max_depth=10, min_samples_split=5, random_state=random_state, n_jobs=1)
    clf_r.fit(Xr_tr, y_train_r)
    clf_s.fit(Xs_tr, y_synth)

    pr_r = clf_r.predict(Xr_te)
    pr_s = clf_s.predict(Xs_te)

    def _cls_metrics(y_true, y_pred, clf, X_te, tr_n):
        res = {
            "balanced_accuracy": round(float(balanced_accuracy_score(y_true, y_pred)), 4),
            "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
            "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
            "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
            "roc_auc": None,
            "training_samples": int(tr_n),
            "test_samples": int(len(y_true)),
        }
        try:
            classes_true = set(y_true.unique())
            if set(clf.classes_) >= classes_true and len(clf.classes_) >= 3:
                probs = clf.predict_proba(X_te)
                # Restrict to classes aligned with clf.classes_
                if set(y_true.unique()) == set(clf.classes_):
                    res["roc_auc"] = round(float(roc_auc_score(y_true, probs, multi_class="ovr", average="macro", labels=clf.classes_)), 4)
        except Exception:
            pass
        return res

    trtr = _cls_metrics(y_test_r, pr_r, clf_r, Xr_te, len(X_train_r))
    tstr = _cls_metrics(y_test_r, pr_s, clf_s, Xs_te, len(X_synth))
    gap = lambda k: (round(tstr[k] - trtr[k], 4) if (tstr.get(k) is not None and trtr.get(k) is not None) else None)

    prov_status = "failed" if overlap_cnt > 0 else "review_required"
    prov_details = (
        f"Exact record overlap detected ({overlap_cnt} synthetic rows match held-out real test rows)."
        if overlap_cnt > 0
        else "Zero exact record overlap detected against held-out real test rows. Generator training provenance was not independently certified."
    )

    f1_gap = gap("macro_f1")
    if f1_gap is None:
        interp = "Multiclass utility comparison completed; macro F1 difference unavailable."
    elif f1_gap >= -0.03:
        interp = f"Synthetic data closely matches real-data multiclass predictive performance (Macro F1 Δ = {f1_gap:+.3f})."
    elif f1_gap >= -0.10:
        interp = f"Synthetic data shows moderate multiclass predictive loss compared to real data (Macro F1 Δ = {f1_gap:+.3f})."
    else:
        interp = f"Synthetic data loses substantial multiclass predictive utility relative to real data (Macro F1 Δ = {f1_gap:+.3f})."

    return {
        "status": "completed",
        "task_type": "multiclass_classification",
        "authoritative_engine": "MulticlassTRTRTSTREvaluator",
        "target_column": target_column,
        "classifier_family": "RandomForest",
        "evaluation_seeds": [int(random_state)],
        "classes": sorted(list(y_real.unique())),
        "trtr_baseline": trtr,
        "tstr_synthetic": tstr,
        "utility_difference": {
            "balanced_accuracy_gap": gap("balanced_accuracy"),
            "macro_f1_gap": gap("macro_f1"),
            "weighted_f1_gap": gap("weighted_f1"),
            "accuracy_gap": gap("accuracy"),
            "roc_auc_gap": gap("roc_auc"),
        },
        "interpretation": interp,
        "provenance_check": {
            "status": prov_status,
            "exact_record_overlap_count": overlap_cnt,
            "exact_overlap_ratio": overlap_ratio,
            "leakage_risk_detected": overlap_cnt > 0,
            "details": prov_details,
        },
        "module4_result": {
            "status": "SUCCESS_WITH_LIMITATIONS" if overlap_cnt == 0 else "FAILED",
            "classifier_family": "RandomForest",
            "task_config": {"target_column": target_column, "task_type": "multiclass_classification", "random_state": int(random_state)},
            "provenance_check": {
                "status": prov_status,
                "exact_record_overlap_count": overlap_cnt,
                "exact_overlap_ratio": overlap_ratio,
                "leakage_risk_detected": overlap_cnt > 0,
                "details": prov_details,
            },
            "subgroup_results": [],
            "validation_warnings": ([] if strat is not None else ["Unstratified split used due to sparse class counts."]),
            "validation_errors": ([prov_details] if overlap_cnt > 0 else []),
        },
    }


def run_regression_trtr_tstr(
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    target_column: str,
    test_size: float = 0.2,
    random_state: int = 42,
    dataset_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Leak-free TRTR vs. TSTR evaluation for continuous regression targets."""
    feature_cols = [
        c for c in real_df.columns
        if c != target_column and c in synth_df.columns and _is_usable_predictor(real_df[c], c)
    ]
    if not feature_cols:
        return {
            "status": "ineligible",
            "task_type": "regression",
            "target_column": target_column,
            "reason": "No usable predictor columns remain for regression evaluation.",
        }

    r_clean = real_df[feature_cols + [target_column]].copy()
    s_clean = synth_df[feature_cols + [target_column]].copy()
    r_clean[target_column] = pd.to_numeric(r_clean[target_column], errors="coerce")
    s_clean[target_column] = pd.to_numeric(s_clean[target_column], errors="coerce")
    r_clean = r_clean.dropna(subset=[target_column])
    s_clean = s_clean.dropna(subset=[target_column])
    if len(r_clean) < MIN_ROWS_FOR_EVAL or len(s_clean) < MIN_ROWS_FOR_EVAL:
        return {
            "status": "ineligible",
            "task_type": "regression",
            "target_column": target_column,
            "reason": "Too few valid numeric target rows remain for regression evaluation.",
        }

    X_real = r_clean[feature_cols]
    y_real = r_clean[target_column].astype(float)
    X_synth = s_clean[feature_cols]
    y_synth = s_clean[target_column].astype(float)

    X_train_r, X_test_r, y_train_r, y_test_r = train_test_split(
        X_real, y_real, test_size=test_size, random_state=random_state
    )

    overlap_cnt, overlap_ratio = _compute_exact_overlap(X_test_r.assign(**{target_column: y_test_r}), s_clean, feature_cols + [target_column])

    prep_r = _build_preprocessor(X_train_r)
    Xr_tr = prep_r.fit_transform(X_train_r)
    Xr_te = prep_r.transform(X_test_r)

    prep_s = _build_preprocessor(X_synth)
    Xs_tr = prep_s.fit_transform(X_synth)
    Xs_te = prep_s.transform(X_test_r)

    reg_r = RandomForestRegressor(n_estimators=100, max_depth=10, min_samples_split=5, random_state=random_state, n_jobs=1)
    reg_s = RandomForestRegressor(n_estimators=100, max_depth=10, min_samples_split=5, random_state=random_state, n_jobs=1)
    reg_r.fit(Xr_tr, y_train_r)
    reg_s.fit(Xs_tr, y_synth)

    pr_r = reg_r.predict(Xr_te)
    pr_s = reg_s.predict(Xs_te)

    def _reg_metrics(y_true, y_pred, tr_n):
        return {
            "r2": round(float(r2_score(y_true, y_pred)), 4),
            "rmse": round(float(np.sqrt(mean_squared_error(y_true, y_pred))), 4),
            "mae": round(float(mean_absolute_error(y_true, y_pred)), 4),
            "explained_variance": round(float(explained_variance_score(y_true, y_pred)), 4),
            "training_samples": int(tr_n),
            "test_samples": int(len(y_true)),
        }

    trtr = _reg_metrics(y_test_r, pr_r, len(X_train_r))
    tstr = _reg_metrics(y_test_r, pr_s, len(X_synth))
    r2_gap = round(tstr["r2"] - trtr["r2"], 4)
    rmse_gap = round(tstr["rmse"] - trtr["rmse"], 4)
    mae_gap = round(tstr["mae"] - trtr["mae"], 4)

    warnings = []
    if trtr["r2"] < 0.05:
        warnings.append(
            f"Even the real-trained baseline achieved very low predictability (R² = {trtr['r2']:.3f}); "
            "this column may be weakly predictable from the available features."
        )

    if r2_gap >= -0.05:
        interp = f"Synthetic data closely preserves real-data regression utility (R² Δ = {r2_gap:+.3f}, RMSE Δ = {rmse_gap:+.3f})."
    elif r2_gap >= -0.15:
        interp = f"Synthetic data shows moderate regression utility loss compared to real data (R² Δ = {r2_gap:+.3f}, RMSE Δ = {rmse_gap:+.3f})."
    else:
        interp = f"Synthetic data loses substantial regression predictive utility relative to real data (R² Δ = {r2_gap:+.3f}, RMSE Δ = {rmse_gap:+.3f})."

    prov_status = "failed" if overlap_cnt > 0 else "review_required"
    prov_details = (
        f"Exact record overlap detected ({overlap_cnt} synthetic rows match held-out real test rows)."
        if overlap_cnt > 0
        else "Zero exact record overlap detected against held-out real test rows. Generator training provenance was not independently certified."
    )

    return {
        "status": "completed",
        "task_type": "regression",
        "authoritative_engine": "RegressionTRTRTSTREvaluator",
        "target_column": target_column,
        "classifier_family": "RandomForestRegressor",
        "evaluation_seeds": [int(random_state)],
        "trtr_baseline": trtr,
        "tstr_synthetic": tstr,
        "utility_difference": {
            "r2_gap": r2_gap,
            "rmse_gap": rmse_gap,
            "mae_gap": mae_gap,
            "explained_variance_gap": round(tstr["explained_variance"] - trtr["explained_variance"], 4),
        },
        "interpretation": interp,
        "warnings": warnings,
        "provenance_check": {
            "status": prov_status,
            "exact_record_overlap_count": overlap_cnt,
            "exact_overlap_ratio": overlap_ratio,
            "leakage_risk_detected": overlap_cnt > 0,
            "details": prov_details,
        },
        "module4_result": {
            "status": "SUCCESS_WITH_LIMITATIONS" if overlap_cnt == 0 else "FAILED",
            "classifier_family": "RandomForestRegressor",
            "task_config": {"target_column": target_column, "task_type": "regression", "random_state": int(random_state)},
            "provenance_check": {
                "status": prov_status,
                "exact_record_overlap_count": overlap_cnt,
                "exact_overlap_ratio": overlap_ratio,
                "leakage_risk_detected": overlap_cnt > 0,
                "details": prov_details,
            },
            "subgroup_results": [],
            "validation_warnings": warnings,
            "validation_errors": ([prov_details] if overlap_cnt > 0 else []),
        },
    }

"""
Data and configuration validation for Module 4.
Ensures rigorous schema compliance, binary classification cardinality check,
leakage prevention, and subgroup definition verification.
"""

import ast
from typing import Any, Dict, List, Optional, Set, Tuple
import pandas as pd
import numpy as np

from .contracts import EvaluationTaskConfig, SubgroupDefinition, SubgroupCondition


class Module4ValidationError(Exception):
    """Custom exception raised when input data or configuration fails validation."""
    def __init__(self, message: str, field: Optional[str] = None, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.field = field
        self.details = details or {}


def validate_dataframe(df: pd.DataFrame, dataset_role: str = "dataset") -> None:
    """Validate that the provided object is a non-empty pandas DataFrame."""
    if df is None:
        raise Module4ValidationError(f"{dataset_role} cannot be None.", field=dataset_role)
    if not isinstance(df, pd.DataFrame):
        raise Module4ValidationError(
            f"{dataset_role} must be a pandas DataFrame, got {type(df).__name__}.",
            field=dataset_role
        )
    if df.empty:
        raise Module4ValidationError(f"{dataset_role} is empty (0 rows).", field=dataset_role)
    if len(df.columns) == 0:
        raise Module4ValidationError(f"{dataset_role} has no columns.", field=dataset_role)

    # Check for duplicate column names
    duplicated_cols = [c for c in df.columns[df.columns.duplicated()]]
    if duplicated_cols:
        raise Module4ValidationError(
            f"{dataset_role} contains duplicate column names: {list(set(duplicated_cols))}",
            field="columns"
        )


def _canonical_target_key(val: Any) -> Tuple[str, Any]:
    """
    Canonical comparison key for binary target values.
    Preserves bool vs int vs string distinctions while normalizing numeric
    representations such as int(1) == float(1.0) == np.int64(1).
    """
    if isinstance(val, (bool, np.bool_)):
        return ("bool", bool(val))
    if isinstance(val, (int, np.integer)):
        return ("num", int(val))
    if isinstance(val, (float, np.floating)):
        fv = float(val)
        if fv.is_integer():
            return ("num", int(fv))
        return ("num", fv)
    if isinstance(val, str):
        return ("str", val.strip())
    return (type(val).__name__, val)


def _try_parse_numeric_str(val: Any) -> Tuple[bool, Optional[Any]]:
    """Try parsing a numeric string (e.g. '0', '1', '1.0') without coercing arbitrary labels."""
    if not isinstance(val, str):
        return False, None
    s = val.strip()
    if not s:
        return False, None
    try:
        fv = float(s)
        if not np.isfinite(fv):
            return False, None
        return True, (int(fv) if fv.is_integer() else fv)
    except ValueError:
        return False, None


def align_and_validate_target_labels(
    df_real: pd.DataFrame,
    df_synth: pd.DataFrame,
    target: str,
) -> Tuple[Dict[Any, Any], Optional[str]]:
    """
    Validate binary target label compatibility between real and synthetic datasets.
    Returns (synth_to_real_mapping, optional_warning_message).
    Rejects:
      - Non-binary cardinality in either real or synthetic target (!= 2 classes)
      - Mismatched label sets
      - Ambiguous / colliding cross-type normalizations (e.g. {'0', '0.0'} or {'0', 0})
    Permits:
      - Exact matching binary labels
      - Unambiguous 1-to-1 numeric representation equivalence (e.g. {0, 1} vs {'0', '1'} or {0.0, 1.0})
    """
    real_vals = list(df_real[target].dropna().unique())
    synth_vals = list(df_synth[target].dropna().unique())

    if len(real_vals) < 2:
        raise Module4ValidationError(
            f"Target column '{target}' in real data has only {len(real_vals)} unique class ({real_vals}). "
            "At least 2 classes are required for binary classification.",
            field="target_column",
        )
    if len(real_vals) > 2:
        raise Module4ValidationError(
            f"Unsupported task type: target column '{target}' in real data has {len(real_vals)} classes: {real_vals}. "
            "Module 4 currently supports binary classification. Multiclass and regression tasks are rejected.",
            field="target_column",
        )
    if len(synth_vals) < 2:
        raise Module4ValidationError(
            f"Synthetic data target column '{target}' contains only {len(synth_vals)} unique class: {synth_vals}. "
            "Synthetic training requires both classes.",
            field="target_column",
        )
    if len(synth_vals) > 2:
        raise Module4ValidationError(
            f"Unsupported target mismatch: synthetic target column '{target}' has {len(synth_vals)} classes "
            f"({synth_vals}), whereas real target has 2 classes ({real_vals}). "
            "Module 4 requires matching binary classes.",
            field="target_column",
        )

    # Build canonical keys for real values and verify no internal collision
    real_key_to_val: Dict[Tuple[str, Any], Any] = {}
    for rv in real_vals:
        rk = _canonical_target_key(rv)
        if rk in real_key_to_val:
            raise Module4ValidationError(
                f"Ambiguous real target labels in '{target}': {real_vals!r} collide under normalization ({rk}).",
                field="target_column",
            )
        real_key_to_val[rk] = rv

    synth_key_to_val: Dict[Tuple[str, Any], Any] = {}
    for sv in synth_vals:
        sk = _canonical_target_key(sv)
        if sk in synth_key_to_val:
            raise Module4ValidationError(
                f"Ambiguous synthetic target labels in '{target}': {synth_vals!r} collide under normalization ({sk}).",
                field="target_column",
            )
        synth_key_to_val[sk] = sv

    # Case 1: Exact canonical key match (e.g. {0, 1} == {0.0, 1.0} or {'fraud','legit'} == {'legit','fraud'})
    if set(real_key_to_val.keys()) == set(synth_key_to_val.keys()):
        mapping = {sv: real_key_to_val[sk] for sk, sv in synth_key_to_val.items()}
        type_diff = any(type(sv) is not type(mapping[sv]) and not (isinstance(sv, np.generic) and isinstance(mapping[sv], (int, float, bool))) for sv in synth_vals)
        note = (
            f"Normalized synthetic target '{target}' label types ({synth_vals!r} -> {list(mapping.values())!r}) "
            "via exact bijective numeric/string match."
            if type_diff
            else None
        )
        return mapping, note

    # Case 2: Safe bijective numeric-string <-> numeric normalization (e.g. {0, 1} <-> {'0', '1'})
    real_all_num = all(k[0] == "num" for k in real_key_to_val)
    synth_all_num = all(k[0] == "num" for k in synth_key_to_val)
    real_all_str = all(k[0] == "str" for k in real_key_to_val)
    synth_all_str = all(k[0] == "str" for k in synth_key_to_val)

    if (real_all_num and synth_all_str) or (real_all_str and synth_all_num):
        if real_all_num and synth_all_str:
            parsed_map: Dict[Any, Any] = {}
            used_keys = set()
            for sv in synth_vals:
                ok, num_val = _try_parse_numeric_str(sv)
                if not ok:
                    raise Module4ValidationError(
                        f"Incompatible target labels for '{target}': real={real_vals!r}, synthetic={synth_vals!r}. "
                        f"Cannot safely map non-numeric synthetic label {sv!r} to numeric real classes.",
                        field="target_column",
                    )
                cand_key = ("num", num_val)
                if cand_key not in real_key_to_val or cand_key in used_keys:
                    raise Module4ValidationError(
                        f"Incompatible or ambiguous target labels for '{target}': real={real_vals!r}, synthetic={synth_vals!r}.",
                        field="target_column",
                    )
                used_keys.add(cand_key)
                parsed_map[sv] = real_key_to_val[cand_key]
            if len(parsed_map) == 2 and len(used_keys) == 2:
                note = (
                    f"Explicit bijective normalization applied to synthetic target '{target}': "
                    f"{parsed_map!r} (string representations matched numeric real classes)."
                )
                return parsed_map, note
        else:
            # real_all_str and synth_all_num: match only if every real string parses unambiguously to a synth numeric key
            real_num_map: Dict[Tuple[str, Any], Any] = {}
            for rv in real_vals:
                ok, num_val = _try_parse_numeric_str(rv)
                if not ok:
                    raise Module4ValidationError(
                        f"Incompatible target labels for '{target}': real={real_vals!r}, synthetic={synth_vals!r}. "
                        f"Cannot safely map numeric synthetic labels to non-numeric real label {rv!r}.",
                        field="target_column",
                    )
                rk = ("num", num_val)
                if rk in real_num_map or rk not in synth_key_to_val:
                    raise Module4ValidationError(
                        f"Incompatible or ambiguous target labels for '{target}': real={real_vals!r}, synthetic={synth_vals!r}.",
                        field="target_column",
                    )
                real_num_map[rk] = rv
            mapping = {synth_key_to_val[rk]: rv for rk, rv in real_num_map.items()}
            note = (
                f"Explicit bijective normalization applied to synthetic target '{target}': "
                f"{mapping!r} (numeric synthetic values matched string-encoded numeric real classes)."
            )
            return mapping, note

    raise Module4ValidationError(
        f"Incompatible target labels for '{target}': real has classes {real_vals!r} "
        f"while synthetic has classes {synth_vals!r}. Labels must represent the exact same binary classes.",
        field="target_column",
    )


def validate_feature_schema_compatibility(
    df_real: pd.DataFrame,
    df_synth: pd.DataFrame,
    predictor_cols: List[str],
) -> Tuple[List[str], List[str], List[str]]:
    """
    Validate semantic feature types (numeric vs categorical) are consistent across
    real and synthetic training data so both preprocessors align identically.
    Returns (numerical_columns, categorical_columns, warnings).
    """
    num_cols: List[str] = []
    cat_cols: List[str] = []
    warnings: List[str] = []

    for col in predictor_cols:
        r_is_bool = pd.api.types.is_bool_dtype(df_real[col])
        s_is_bool = pd.api.types.is_bool_dtype(df_synth[col])
        r_is_num = pd.api.types.is_numeric_dtype(df_real[col]) and not r_is_bool
        s_is_num = pd.api.types.is_numeric_dtype(df_synth[col]) and not s_is_bool

        if r_is_num != s_is_num:
            raise Module4ValidationError(
                f"Feature type mismatch for predictor '{col}': real dtype is '{df_real[col].dtype}' "
                f"({'numeric' if r_is_num else 'categorical/non-numeric'}), while synthetic dtype is "
                f"'{df_synth[col].dtype}' ({'numeric' if s_is_num else 'categorical/non-numeric'}). "
                "Align column types before running Module 4 evaluation.",
                field="predictor_columns",
            )

        if r_is_num:
            num_cols.append(col)
        else:
            cat_cols.append(col)
            r_cats = set(df_real[col].dropna().astype(str).unique())
            s_cats = set(df_synth[col].dropna().astype(str).unique())
            if r_cats and s_cats and r_cats.isdisjoint(s_cats):
                warnings.append(
                    f"Categorical feature '{col}' has zero overlapping category labels between real "
                    f"(e.g. {sorted(r_cats)[:3]}) and synthetic (e.g. {sorted(s_cats)[:3]}). "
                    "Encoding will produce unshared/zero-valued features across domains."
                )

    return num_cols, cat_cols, warnings


def validate_target_and_predictors(
    df_real: pd.DataFrame,
    df_synth: pd.DataFrame,
    config: EvaluationTaskConfig
) -> Tuple[str, List[str], Any]:
    """
    Validate target column and predictor features on both real and synthetic datasets.
    Validates binary classification constraints, label compatibility, leakage prevention,
    and predictor alignment.
    """
    target = config.target_column
    if not target or not isinstance(target, str):
        raise Module4ValidationError(
            "Evaluation task requires an explicitly configured target column name.",
            field="target_column"
        )

    # Verify target exists in real data
    if target not in df_real.columns:
        raise Module4ValidationError(
            f"Target column '{target}' not found in real dataset columns: {list(df_real.columns)[:10]}...",
            field="target_column"
        )

    # Verify target exists in synthetic data
    if target not in df_synth.columns:
        raise Module4ValidationError(
            f"Target column '{target}' not found in synthetic dataset columns: {list(df_synth.columns)[:10]}...",
            field="target_column"
        )

    # Check target non-null in both datasets
    real_target_series = df_real[target].dropna()
    if len(real_target_series) == 0:
        raise Module4ValidationError(f"Target column '{target}' in real data contains only null values.")

    synth_target_series = df_synth[target].dropna()
    if len(synth_target_series) == 0:
        raise Module4ValidationError(f"Target column '{target}' in synthetic data contains only null values.")

    # Strict binary compatibility & label set matching
    align_and_validate_target_labels(df_real, df_synth, target)
    unique_real = real_target_series.unique()

    # Validate configured positive label
    pos_label = config.positive_label
    real_unique_list = list(unique_real)
    if pos_label not in real_unique_list:
        pos_key = _canonical_target_key(pos_label)
        matching = [u for u in real_unique_list if _canonical_target_key(u) == pos_key]
        if not matching:
            # Allow explicit string match for numeric label only if unambiguous
            ok, num_v = _try_parse_numeric_str(pos_label)
            if ok:
                matching = [u for u in real_unique_list if _canonical_target_key(u) == ("num", num_v)]
        if len(matching) == 1:
            pos_label = matching[0]
        else:
            raise Module4ValidationError(
                f"Configured positive label '{pos_label}' was not found in real dataset target classes: {real_unique_list}",
                field="positive_label"
            )

    # Validate predictor columns
    configured_predictors = config.predictor_columns
    if configured_predictors is None:
        # Auto-derive as all columns except target
        real_candidates = [c for c in df_real.columns if c != target]
        synth_candidates = [c for c in df_synth.columns if c != target]
        predictors = [c for c in real_candidates if c in synth_candidates]
    else:
        if not isinstance(configured_predictors, list) or len(configured_predictors) == 0:
            raise Module4ValidationError(
                "Configured predictor_columns must be a non-empty list of column names.",
                field="predictor_columns"
            )
        predictors = configured_predictors

    # Rule: Target must never be among predictors (leakage prevention)
    if target in predictors:
        raise Module4ValidationError(
            f"Data leakage risk: Target column '{target}' cannot be included in predictor features.",
            field="predictor_columns"
        )

    # Verify predictors exist in both real and synthetic datasets
    missing_real = [c for c in predictors if c not in df_real.columns]
    if missing_real:
        raise Module4ValidationError(
            f"Predictor column(s) missing from real dataset: {missing_real}",
            field="predictor_columns"
        )

    missing_synth = [c for c in predictors if c not in df_synth.columns]
    if missing_synth:
        raise Module4ValidationError(
            f"Predictor column(s) missing from synthetic dataset: {missing_synth}",
            field="predictor_columns"
        )

    # Check for obvious identifier columns or single-value constants
    warnings = []
    for col in predictors:
        if df_real[col].nunique() == 1:
            warnings.append(f"Predictor '{col}' has zero variance (constant) in real data.")
        if "id" in col.lower() and df_real[col].nunique() == len(df_real):
            warnings.append(f"Predictor '{col}' appears to be a unique identifier. Consider excluding.")

    return target, predictors, pos_label


def validate_train_test_split_parameters(
    n_real_records: int,
    test_size: float
) -> None:
    """Validate that dataset size is sufficient for the configured test ratio."""
    if not (0.05 <= test_size <= 0.5):
        raise Module4ValidationError(
            f"Test set ratio must be between 0.05 and 0.50, got {test_size}.",
            field="test_size"
        )

    expected_test_records = int(n_real_records * test_size)
    expected_train_records = n_real_records - expected_test_records

    if expected_train_records < 20:
        raise Module4ValidationError(
            f"Real training set would contain only {expected_train_records} records. "
            "Insufficient records for training downstream classifier.",
            field="test_size"
        )

    if expected_test_records < 20:
        raise Module4ValidationError(
            f"Held-out real test set would contain only {expected_test_records} records. "
            "Insufficient records for statistically meaningful evaluation.",
            field="test_size"
        )


# Allowed AST node types for safe subgroup condition parsing
ALLOWED_AST_NODES = {
    ast.Expression,
    ast.Compare,
    ast.BoolOp,
    ast.UnaryOp,
    ast.BinOp,
    ast.Name,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Load,
    ast.And,
    ast.Or,
    ast.Not,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.USub,
    ast.UAdd,
}
# Backward compatibility for Python 3.7
for _compat_name in ("Num", "Str", "NameConstant"):
    if hasattr(ast, _compat_name):
        ALLOWED_AST_NODES.add(getattr(ast, _compat_name))

SAFE_LITERAL_IDENTIFIERS = {"True", "False", "None", "true", "false", "null"}


def validate_ast_expression(
    query_str: str,
    available_columns: Set[str]
) -> Tuple[bool, Optional[str]]:
    """
    Validate that a raw subgroup query string contains only safe expression nodes
    and references only available columns.
    Disallows function calls, attribute access, imports, system operations,
    and arbitrary code execution.
    """
    if not query_str or not isinstance(query_str, str):
        return False, "Query string is empty or invalid."

    try:
        tree = ast.parse(query_str.strip(), mode="eval")
    except SyntaxError as e:
        return False, f"Syntax error in subgroup query '{query_str}': {e.msg}"

    for node in ast.walk(tree):
        node_type = type(node)
        if node_type in (ast.BitAnd, ast.BitOr):
            continue

        if node_type not in ALLOWED_AST_NODES:
            return False, (
                f"Disallowed expression element '{node_type.__name__}' in subgroup query. "
                "Arbitrary code execution, function calls, and attribute access are strictly prohibited."
            )

        if isinstance(node, ast.Name):
            ident = node.id
            if ident not in available_columns and ident not in SAFE_LITERAL_IDENTIFIERS:
                return False, f"Subgroup condition references unavailable or unauthorized identifier: '{ident}'."

    return True, None


def validate_subgroup_definitions(
    subgroups: List[SubgroupDefinition],
    available_columns: Set[str]
) -> List[Tuple[SubgroupDefinition, bool, Optional[str]]]:
    """
    Validate a list of subgroup definitions against available dataset features.
    Returns list of tuples: (subgroup, is_valid, error_or_warning_message)
    """
    valid_operators = {"==", "!=", ">", ">=", "<", "<=", "in", "not_in", "between", "is_null"}
    validated = []

    for sg in subgroups:
        if not sg.gap_id or not isinstance(sg.gap_id, str):
            validated.append((sg, False, "Missing or invalid gap_id in subgroup definition."))
            continue

        if not sg.conditions and not sg.raw_query:
            validated.append((sg, False, f"Subgroup '{sg.gap_id}' has no conditions or raw query defined."))
            continue

        # 1. Validate raw query if present
        if sg.raw_query:
            is_safe, ast_err = validate_ast_expression(sg.raw_query, available_columns)
            if not is_safe:
                validated.append((sg, False, f"Subgroup '{sg.gap_id}' condition validation failed: {ast_err}"))
                continue

        # 2. Validate atomic conditions if present
        has_error = False
        error_msg = None
        for cond in sg.conditions:
            if cond.field not in available_columns:
                has_error = True
                error_msg = f"Subgroup '{sg.gap_id}' references unavailable feature: '{cond.field}'."
                break
            if cond.operator not in valid_operators:
                has_error = True
                error_msg = f"Subgroup '{sg.gap_id}' uses unsupported operator: '{cond.operator}'."
                break

        if has_error:
            validated.append((sg, False, error_msg))
        else:
            validated.append((sg, True, None))

    return validated

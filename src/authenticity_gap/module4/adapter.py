"""
Upstream and downstream adapters for Module 4.
Translates subgroup outputs from Module 2 (Local Coverage) and Module 3 (Authenticity Gap)
into validated SubgroupDefinition instances, and exports Module 4 results to the Central Report.
"""

import re
from typing import Any, Dict, List, Optional, Set, Tuple, Union
from .contracts import SubgroupDefinition, SubgroupCondition, Module4EvaluationResult


def parse_query_condition_string(cond_str: str) -> Optional[SubgroupCondition]:
    """
    Parse a single condition substring like "age >= 60" or "poutcome == 'failure'".
    """
    cond_str = cond_str.strip()
    pattern = r"^([a-zA-Z0-9_]+)\s*(==|!=|>=|<=|>|<)\s*(.+)$"
    match = re.match(pattern, cond_str)
    if not match:
        return None

    field_name, op, val_str = match.groups()
    val_str = val_str.strip()

    if (val_str.startswith("'") and val_str.endswith("'")) or (val_str.startswith('"') and val_str.endswith('"')):
        value = val_str[1:-1]
    elif val_str.lower() in ("true", "false"):
        value = val_str.lower() == "true"
    else:
        try:
            value = int(val_str) if "." not in val_str else float(val_str)
        except ValueError:
            value = val_str

    return SubgroupCondition(field=field_name, operator=op, value=value)


_BIN_PREFIX_RE = re.compile(r"^bin_\d+_(.+)$")
_INTERVAL_RE = re.compile(
    r"^\(\s*(-inf|[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*,\s*([+]?inf|[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*\]$"
)


def _parse_scalar_token(raw: str) -> Any:
    s = raw.strip()
    try:
        if "." not in s and "e" not in s.lower():
            return int(s)
        return float(s)
    except ValueError:
        return s


def resolve_binned_condition(
    field_name: str,
    operator: str,
    value: Any,
    available_columns: Optional[Set[str]] = None,
) -> Tuple[List[SubgroupCondition], bool, Optional[str]]:
    """
    Resolve Module 2 discretized feature predicates (e.g. 'age_binned' == '(-inf, 28.0]')
    back to exact raw-column atomic conditions matching pd.cut(..., right=True).

    Returns (resolved_conditions, was_resolved, diagnostic_note).
    When resolution cannot be performed safely, returns ([], False, reason) so the caller
    retains the original predicate and lets validation report it honestly (never fabricating rows).
    """
    if not isinstance(field_name, str) or not field_name.endswith("_binned"):
        return [], False, None
    if available_columns is not None and field_name in available_columns:
        return [], False, None
    base_col = field_name[:-7]
    if not base_col:
        return [], False, None
    if available_columns is not None and base_col not in available_columns:
        return [], False, f"Discretized feature '{field_name}' base column '{base_col}' is unavailable."
    if operator != "==":
        return [], False, f"Discretized feature '{field_name}' uses unsupported operator '{operator}'."

    val_str = str(value).strip()
    if val_str == "all_values":
        return [], False, f"Discretized feature '{field_name}' label 'all_values' spans the entire column and is not a subgroup filter."
    if val_str == "__missing__":
        return [SubgroupCondition(field=base_col, operator="is_null", value=True)], True, None
    if val_str.startswith("sentinel_"):
        tok = val_str[len("sentinel_"):]
        return [SubgroupCondition(field=base_col, operator="==", value=_parse_scalar_token(tok))], True, None

    # Strip optional unique-disambiguation prefix 'bin_<idx>_' emitted by local_gap.py
    m_pref = _BIN_PREFIX_RE.match(val_str)
    interval_str = m_pref.group(1) if m_pref else val_str
    m_int = _INTERVAL_RE.match(interval_str)
    if not m_int:
        return [], False, f"Unrecognized bin label '{val_str}' for discretized feature '{field_name}'."

    low_s, high_s = m_int.group(1), m_int.group(2)
    low_is_inf = low_s.lower() == "-inf"
    high_is_inf = high_s.lower() in ("+inf", "inf")
    resolved: List[SubgroupCondition] = []
    if not low_is_inf:
        resolved.append(SubgroupCondition(field=base_col, operator=">", value=float(low_s)))
    if not high_is_inf:
        resolved.append(SubgroupCondition(field=base_col, operator="<=", value=float(high_s)))
    if not resolved:
        return [], False, f"Bin interval '{val_str}' for '{field_name}' is unbounded on both ends."
    return resolved, True, None


def _append_resolved_condition(
    conditions: List[SubgroupCondition],
    field_name: str,
    operator: str,
    value: Any,
    available_columns: Optional[Set[str]] = None,
) -> None:
    resolved, was_resolved, _note = resolve_binned_condition(
        field_name, operator, value, available_columns=available_columns
    )
    if was_resolved:
        conditions.extend(resolved)
    else:
        conditions.append(SubgroupCondition(field=field_name, operator=operator, value=value))


def adapt_upstream_subgroup(
    raw_subgroup: Union[str, Dict[str, Any]],
    index: int = 1,
    available_columns: Optional[Set[str]] = None,
) -> SubgroupDefinition:
    """
    Convert raw upstream subgroup specification from Module 2 or 3 into SubgroupDefinition.
    Supports:
      - Plain string query (e.g. "poutcome == 'success'")
      - Dictionary with 'field', 'operator', 'value'
      - Dictionary with 'conditions' list
      - Module 2 style representation gap dict with 'evaluated_subgroup'
      - Module 3 style explanation dict with 'gap_id', 'feature_subspace', etc.
    """
    gap_id = f"GAP_{index:03d}"
    name = f"Edge Case {index}"
    desc = "Upstream identified subgroup"
    conditions: List[SubgroupCondition] = []
    raw_query: Optional[str] = None

    upstream_mod = None
    upstream_gid = None
    upstream_find = None
    upstream_stat = "Independently evaluated candidate subgroup"

    # If wrapped in SubgroupMetricResult or dict with inner 'subgroup'
    target_obj = raw_subgroup
    if isinstance(raw_subgroup, dict) and "subgroup" in raw_subgroup:
        target_obj = raw_subgroup["subgroup"]
        if not desc or desc == "Upstream identified subgroup":
            desc = str(raw_subgroup.get("description", desc))
    elif hasattr(raw_subgroup, "subgroup"):
        target_obj = getattr(raw_subgroup, "subgroup")

    if isinstance(raw_subgroup, str):
        raw_query = raw_subgroup.strip()
        name = raw_query
        desc = f"Subgroup defined by condition: {raw_query}"
        parts = re.split(r"\s+and\s+|\s+AND\s+|&", raw_query)
        for p in parts:
            c = parse_query_condition_string(p)
            if c:
                conditions.append(c)

    elif isinstance(raw_subgroup, dict) or isinstance(target_obj, dict):
        d = target_obj if isinstance(target_obj, dict) else raw_subgroup
        gap_id = str(d.get("gap_id", d.get("id", gap_id)))
        raw_name = d.get("name") or d.get("title") or d.get("description") or d.get("subgroup_id")
        name = str(raw_name) if raw_name else name
        desc = str(d.get("description") or desc)
        upstream_mod = d.get("upstream_module")
        upstream_gid = d.get("upstream_gap_id") or d.get("subgroup_id")
        upstream_find = d.get("upstream_finding")
        upstream_stat = d.get("upstream_status", "Independently evaluated candidate subgroup")

        if "conditions" in d and isinstance(d["conditions"], list):
            for item in d["conditions"]:
                if isinstance(item, dict) and ("field" in item or "column" in item) and "operator" in item:
                    fld = item.get("field") or item.get("column")
                    _append_resolved_condition(conditions, str(fld), str(item["operator"]), item.get("value"), available_columns)
                elif isinstance(item, str):
                    c = parse_query_condition_string(item)
                    if c:
                        _append_resolved_condition(conditions, c.field, c.operator, c.value, available_columns)
        elif ("field" in d or "column" in d) and "operator" in d:
            fld = d.get("field") or d.get("column")
            _append_resolved_condition(conditions, str(fld), str(d["operator"]), d.get("value"), available_columns)
        elif "predicates" in d and isinstance(d["predicates"], (list, tuple)):
            for p in d["predicates"]:
                if hasattr(p, "column") and hasattr(p, "operator"):
                    _append_resolved_condition(conditions, str(p.column), str(p.operator), getattr(p, "value", None), available_columns)
                elif isinstance(p, dict) and ("column" in p or "feature" in p or "field" in p) and "operator" in p:
                    fld = p.get("column") or p.get("feature") or p.get("field")
                    _append_resolved_condition(conditions, str(fld), str(p["operator"]), p.get("value"), available_columns)
            if not upstream_mod:
                upstream_mod = "Module 2 (Local Reality Coverage)"
                upstream_stat = "Linked upstream finding available"
                upstream_find = str(raw_subgroup.get("interpretation") or "Local reality representation gap identified by Module 2.") if isinstance(raw_subgroup, dict) else "Local reality representation gap identified by Module 2."
        elif "query" in d:
            raw_query = d["query"]
        elif "evaluated_subgroup" in d:
            raw_query = str(d["evaluated_subgroup"])
            parts = re.split(r"\s+and\s+|\s+AND\s+|&", raw_query)
            for p in parts:
                c = parse_query_condition_string(p)
                if c:
                    conditions.append(c)
            if not upstream_mod:
                upstream_mod = "Module 2 (Local Reality Coverage)"
                upstream_stat = "Linked upstream finding available"
                upstream_find = "Local reality representation gap identified by Module 2."

    # Also handle object with predicates attribute (e.g. SubgroupDefinition)
    if not conditions:
        preds = getattr(target_obj, "predicates", None) or getattr(raw_subgroup, "predicates", None)
        if preds and isinstance(preds, (list, tuple)):
            for p in preds:
                col = getattr(p, "column", None) or getattr(p, "feature", None) or getattr(p, "field", None)
                op = getattr(p, "operator", None)
                val = getattr(p, "value", None)
                if col and op:
                    _append_resolved_condition(conditions, str(col), str(op), val, available_columns)
            if hasattr(target_obj, "description") and target_obj.description:
                desc = str(target_obj.description)
                name = desc

    return SubgroupDefinition(
        gap_id=gap_id,
        name=name,
        description=desc,
        conditions=conditions,
        conjunction="AND",
        raw_query=raw_query,
        upstream_module=upstream_mod,
        upstream_gap_id=upstream_gid,
        upstream_finding=upstream_find,
        upstream_status=upstream_stat
    )


def adapt_module4_to_central_report(result: Module4EvaluationResult) -> Dict[str, Any]:
    """
    Format Module 4 evaluation results for inclusion in the Central Authenticity Audit Report.
    """
    return {
        "module": "module_4_downstream_impact",
        "title": "Module 4: Edge-Case-Specific Downstream Impact Evaluation",
        "status": result.status.value,
        "is_demonstration_dataset": result.is_demonstration_dataset,
        "demonstration_label": result.demonstration_label,
        "summary": {
            "edge_cases_assessed": result.impact_summary.get("edge_cases_assessed", 0),
            "notable_f1_degradation_count": result.impact_summary.get("show_notable_f1_degradation", 0),
            "insufficient_evidence_count": result.impact_summary.get("insufficient_evidence", 0),
            "largest_subgroup_delta_f1": result.impact_summary.get("largest_observed_subgroup_delta_f1", 0.0),
            "largest_subgroup_delta_f1_pp": result.impact_summary.get("largest_observed_subgroup_delta_f1_pp", 0.0),
            "overall_delta_f1": result.overall_delta_metrics.get("delta_f1"),
            "overall_delta_f1_pp": result.overall_delta_metrics.get("delta_f1_percentage_points")
        },
        "model_performance": {
            "classifier_family": result.classifier_family,
            "train_record_count_real": result.train_record_count_real,
            "train_record_count_synthetic": result.train_record_count_synth,
            "test_record_count_held_out": result.test_record_count,
            "real_trained": result.overall_real_metrics.to_dict() if result.overall_real_metrics else None,
            "synthetic_trained": result.overall_synthetic_metrics.to_dict() if result.overall_synthetic_metrics else None,
            "delta_metrics": result.overall_delta_metrics
        },
        "edge_case_findings": [s.to_dict() for s in result.subgroup_results],
        "size_matched_comparison": result.size_matched_comparison,
        "provenance_check": result.provenance_check.to_dict() if result.provenance_check else None,
        "reliability_checks": result.reliability_checks,
        "key_takeaways": result.key_takeaways,
        "validation_warnings": result.validation_warnings,
        "limitations": result.limitations,
        "timestamp": result.execution_timestamp,
        "duration_seconds": result.duration_seconds
    }

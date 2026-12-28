"""
Upstream and downstream adapters for Module 4.
Translates subgroup outputs from Module 2 (Local Coverage) and Module 3 (Authenticity Gap)
into validated SubgroupDefinition instances, and exports Module 4 results to the Central Report.
"""

import re
from typing import Any, Dict, List, Optional, Union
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


def adapt_upstream_subgroup(
    raw_subgroup: Union[str, Dict[str, Any]],
    index: int = 1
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
        name = str(d.get("name", d.get("title", name)))
        desc = str(d.get("description", desc))
        upstream_mod = d.get("upstream_module")
        upstream_gid = d.get("upstream_gap_id")
        upstream_find = d.get("upstream_finding")
        upstream_stat = d.get("upstream_status", "Independently evaluated candidate subgroup")

        if "conditions" in d and isinstance(d["conditions"], list):
            for item in d["conditions"]:
                if isinstance(item, dict) and ("field" in item or "column" in item) and "operator" in item:
                    fld = item.get("field") or item.get("column")
                    conditions.append(SubgroupCondition(
                        field=fld,
                        operator=item["operator"],
                        value=item.get("value")
                    ))
                elif isinstance(item, str):
                    c = parse_query_condition_string(item)
                    if c:
                        conditions.append(c)
        elif ("field" in d or "column" in d) and "operator" in d:
            fld = d.get("field") or d.get("column")
            conditions.append(SubgroupCondition(
                field=fld,
                operator=d["operator"],
                value=d.get("value")
            ))
        elif "predicates" in d and isinstance(d["predicates"], (list, tuple)):
            for p in d["predicates"]:
                if hasattr(p, "column") and hasattr(p, "operator"):
                    conditions.append(SubgroupCondition(
                        field=p.column,
                        operator=p.operator,
                        value=getattr(p, "value", None)
                    ))
                elif isinstance(p, dict) and ("column" in p or "feature" in p or "field" in p) and "operator" in p:
                    fld = p.get("column") or p.get("feature") or p.get("field")
                    conditions.append(SubgroupCondition(
                        field=fld,
                        operator=p["operator"],
                        value=p.get("value")
                    ))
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
                    conditions.append(SubgroupCondition(field=str(col), operator=str(op), value=val))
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

"""
Backend business logic and data caching services for Avishkar Web Application.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from authenticity_gap.data_preparation import profile_dataset
from authenticity_gap.global_fidelity import evaluate_global_fidelity

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
DATA_DIR = BASE_DIR / "data"
CONTROLLED_DIR = DATA_DIR / "controlled" / "local_gap_experiment"
PDAYS_DIR = DATA_DIR / "controlled" / "pdays_experiment"

# In-memory data caches
_DATASETS_CACHE: Dict[str, Optional[pd.DataFrame]] = {}
_REPORTS_CACHE: Dict[str, Any] = {}
_GLOBAL_FIDELITY_CACHE: Optional[Dict[str, Any]] = None


def get_cached_datasets() -> Tuple[Optional[pd.DataFrame], Optional[pd.DataFrame], Optional[pd.DataFrame]]:
    """Load canonical train, holdout, and synthetic datasets once in memory."""
    global _DATASETS_CACHE
    if "train" not in _DATASETS_CACHE:
        train_p = DATA_DIR / "processed/real_train.csv"
        holdout_p = DATA_DIR / "processed/real_holdout.csv"
        synth_p = DATA_DIR / "processed/synthetic.csv"

        _DATASETS_CACHE["train"] = pd.read_csv(train_p, sep=";") if train_p.exists() else None
        _DATASETS_CACHE["holdout"] = pd.read_csv(holdout_p, sep=";") if holdout_p.exists() else None
        _DATASETS_CACHE["synth"] = pd.read_csv(synth_p, sep=";") if synth_p.exists() else None

    return _DATASETS_CACHE["train"], _DATASETS_CACHE["holdout"], _DATASETS_CACHE["synth"]


def get_cached_report(report_name: str) -> Optional[Dict[str, Any]]:
    """Load JSON experiment reports defensively from data/controlled/."""
    global _REPORTS_CACHE
    if report_name not in _REPORTS_CACHE:
        file_path = CONTROLLED_DIR / report_name
        if not file_path.exists():
            file_path = PDAYS_DIR / report_name
        if file_path.exists():
            with open(file_path, "r", encoding="utf-8") as f:
                _REPORTS_CACHE[report_name] = json.load(f)
        else:
            _REPORTS_CACHE[report_name] = None
    return _REPORTS_CACHE[report_name]


def get_dataset_provenance() -> Dict[str, Any]:
    """Return basic row counts, column counts, and split validation status."""
    train_df, holdout_df, synth_df = get_cached_datasets()
    return {
        "train_rows": int(len(train_df)) if train_df is not None else 0,
        "holdout_rows": int(len(holdout_df)) if holdout_df is not None else 0,
        "synthetic_rows": int(len(synth_df)) if synth_df is not None else 0,
        "feature_count": int(train_df.shape[1]) if train_df is not None else 0,
        "split_ratio": "80% Train / 20% Holdout",
        "has_data": train_df is not None and holdout_df is not None and synth_df is not None,
    }


def get_overview_kpis() -> Dict[str, Any]:
    """Calculate executive KPI counts across all candidate subgroups."""
    rep = get_cached_report("local_gap_primary_report.json")
    if not rep:
        return {
            "total_candidates": 0,
            "missing_count": 0,
            "underrepresented_count": 0,
            "overrepresented_count": 0,
            "divergence_count": 0,
            "equivalence_count": 0,
            "indeterminate_count": 0,
            "unsupported_count": 0,
        }

    subgroups = rep.get("subgroup_results", [])
    statuses = [s.get("status") for s in subgroups]

    return {
        "total_candidates": len(subgroups),
        "missing_count": statuses.count("statistically_supported_missing"),
        "underrepresented_count": statuses.count("statistically_supported_underrepresented"),
        "overrepresented_count": statuses.count("statistically_supported_overrepresented"),
        "divergence_count": statuses.count("statistically_supported_divergence"),
        "equivalence_count": statuses.count("statistically_supported_equivalence"),
        "indeterminate_count": statuses.count("indeterminate_evidence"),
        "unsupported_count": sum(1 for st in statuses if "unsupported" in str(st)),
    }


def get_local_gaps(
    status_filter: Optional[str] = None,
    dimension_filter: Optional[int] = None,
    search_query: Optional[str] = None,
    sort_by: str = "gap_p_value_adjusted_bh",
    sort_order: str = "asc",
    page: int = 1,
    page_size: int = 25,
) -> Dict[str, Any]:
    """Filter, sort, and paginate candidate subgroups."""
    rep = get_cached_report("local_gap_primary_report.json")
    if not rep:
        return {"total": 0, "page": page, "page_size": page_size, "total_pages": 0, "data": []}

    raw_items = rep.get("subgroup_results", [])
    flattened: List[Dict[str, Any]] = []

    for item in raw_items:
        sg = item.get("subgroup", {})
        ci_95 = item.get("ci_absolute_difference_95") or [0.0, 0.0]

        flattened.append({
            "id": sg.get("subgroup_id", ""),
            "dimension": sg.get("dimension", 1),
            "description": sg.get("description", ""),
            "status": item.get("status", ""),
            "reference_count": item.get("reference_count", 0),
            "synthetic_count": item.get("synthetic_count", 0),
            "reference_prevalence": round(item.get("reference_prevalence", 0.0), 4),
            "synthetic_prevalence": round(item.get("synthetic_prevalence", 0.0), 4),
            "absolute_difference": round(item.get("absolute_difference", 0.0), 4),
            "ci_lower_95": round(ci_95[0], 4) if len(ci_95) > 0 else 0.0,
            "ci_upper_95": round(ci_95[1], 4) if len(ci_95) > 1 else 0.0,
            "relative_representation_ratio": round(item.get("relative_representation_ratio", 0.0), 3)
            if item.get("relative_representation_ratio") is not None else None,
            "gap_p_value_raw": item.get("gap_p_value_raw"),
            "gap_p_value_adjusted_bh": item.get("gap_p_value_adjusted_bh"),
            "tost_p_value_adjusted_bh": item.get("tost_p_value_adjusted_bh"),
            "tost_hypothesis_rejected": item.get("tost_hypothesis_rejected", False),
            "interpretation": item.get("interpretation", ""),
        })

    # 1. Filter by status
    if status_filter and status_filter.lower() != "all":
        status_list = [s.strip().lower() for s in status_filter.split(",")]
        flattened = [x for x in flattened if x["status"].lower() in status_list]

    # 2. Filter by dimension
    if dimension_filter in [1, 2]:
        flattened = [x for x in flattened if x["dimension"] == dimension_filter]

    # 3. Search query
    if search_query:
        q = search_query.lower().strip()
        flattened = [x for x in flattened if q in x["description"].lower() or q in x["id"].lower()]

    # 4. Sorting
    reverse = sort_order.lower() == "desc"

    def sort_key(x: Dict[str, Any]) -> Any:
        val = x.get(sort_by)
        if val is None:
            return float("-inf") if reverse else float("inf")
        return val

    try:
        flattened.sort(key=sort_key, reverse=reverse)
    except Exception:
        flattened.sort(key=lambda x: x.get("id", ""), reverse=reverse)

    # 5. Pagination
    total = len(flattened)
    page_size = max(1, min(page_size, 100))
    total_pages = int(np.ceil(total / page_size)) if total > 0 else 1
    page = max(1, min(page, total_pages))
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "data": flattened[start_idx:end_idx],
    }


def get_local_gap_by_id(subgroup_id: str) -> Optional[Dict[str, Any]]:
    """Fetch exact detail for a single subgroup conjunction."""
    rep = get_cached_report("local_gap_primary_report.json")
    if not rep:
        return None
    for item in rep.get("subgroup_results", []):
        if item.get("subgroup", {}).get("subgroup_id") == subgroup_id:
            return item
    return None


def get_controlled_knockouts() -> Optional[Dict[str, Any]]:
    """Return pre-computed Defect A and Defect B experimental validation data."""
    return get_cached_report("controlled_knockout_results.json")


def get_utility_results() -> Optional[Dict[str, Any]]:
    """Return downstream predictive utility evaluation benchmark data."""
    return get_cached_report("utility_results.json")


def get_global_fidelity_summary() -> Optional[Dict[str, Any]]:
    """Evaluate or retrieve macro-level global fidelity and sentinel analysis."""
    global _GLOBAL_FIDELITY_CACHE
    if _GLOBAL_FIDELITY_CACHE is not None:
        return _GLOBAL_FIDELITY_CACHE

    train_df, holdout_df, synth_df = get_cached_datasets()
    if holdout_df is None or synth_df is None:
        return None

    try:
        rep = evaluate_global_fidelity(holdout_df, synth_df, random_state=42)
        cat_tvd: Dict[str, float] = {}
        novel_categories_count = 0
        cat_rows: List[Dict[str, Any]] = []

        for col, m in rep.categorical_metrics.items():
            tvd_val = round(float(m.total_variation_distance), 4)
            cat_tvd[col] = tvd_val
            novel_categories_count += len(m.novel_categories)
            cat_rows.append({
                "column": col,
                "tvd": tvd_val,
                "novel_levels": len(m.novel_categories),
                "dropped_levels": len(m.dropped_categories),
            })

        num_rows: List[Dict[str, Any]] = []
        for col, nm in rep.numerical_metrics.items():
            num_rows.append({
                "column": col,
                "wasserstein_distance": round(float(nm.wasserstein_distance), 4),
                "holdout_mean": round(float(nm.real_mean), 2),
                "holdout_std": round(float(nm.real_std), 2),
                "synthetic_mean": round(float(nm.synthetic_mean), 2),
                "synthetic_std": round(float(nm.synthetic_std), 2),
            })

        sentinel_info = {}
        if rep.sentinel_analyses and "pdays" in rep.sentinel_analyses:
            sent = rep.sentinel_analyses["pdays"]
            sentinel_info = {
                "column": "pdays",
                "sentinel_value": -1,
                "holdout_prevalence": round(float(sent.real_sentinel_proportion) * 100, 1),
                "synthetic_prevalence": round(float(sent.synthetic_sentinel_proportion) * 100, 1),
                "prevalence_drop_percent": round(
                    (float(sent.real_sentinel_proportion) - float(sent.synthetic_sentinel_proportion)) * 100, 1
                ),
                "invalid_domain_values_count": int(sent.invalid_domain_values_count),
                "invalid_domain_values_percent": round(float(sent.invalid_domain_values_proportion) * 100, 2),
            }

        _GLOBAL_FIDELITY_CACHE = {
            "mean_categorical_tvd": round(float(np.mean(list(cat_tvd.values()))), 4) if cat_tvd else 0.0,
            "numerical_columns_count": len(rep.numerical_metrics),
            "categorical_columns_count": len(rep.categorical_metrics),
            "novel_categories_count": novel_categories_count,
            "categorical_tvd": cat_tvd,
            "categorical_metrics": cat_rows,
            "numerical_metrics": num_rows,
            "sentinel_analysis": sentinel_info,
        }
        return _GLOBAL_FIDELITY_CACHE
    except Exception as e:
        return {"error": str(e)}


def get_data_profiles() -> Dict[str, Any]:
    """Return structural profiling for training and holdout datasets."""
    train_df, holdout_df, synth_df = get_cached_datasets()
    if train_df is None or holdout_df is None:
        return {"error": "Datasets not loaded"}

    train_profile = profile_dataset(train_df)
    holdout_profile = profile_dataset(holdout_df)

    schema_rows = []
    for col in train_df.columns:
        schema_rows.append({
            "column": col,
            "train_type": str(train_df[col].dtype),
            "holdout_type": str(holdout_df[col].dtype),
            "synth_type": str(synth_df[col].dtype) if synth_df is not None and col in synth_df else "N/A",
            "unique_values_train": int(train_df[col].nunique()),
        })

    return {
        "train_profile": {
            "row_count": train_profile.row_count,
            "column_count": train_profile.column_count,
            "explicit_nulls": sum(train_profile.explicit_missing_value_counts.values()),
            "duplicate_rows": train_profile.duplicate_row_count,
        },
        "holdout_profile": {
            "row_count": holdout_profile.row_count,
            "column_count": holdout_profile.column_count,
            "explicit_nulls": sum(holdout_profile.explicit_missing_value_counts.values()),
            "duplicate_rows": holdout_profile.duplicate_row_count,
        },
        "schema": schema_rows,
        "train_preview": train_df.head(5).to_dict(orient="records"),
        "holdout_preview": holdout_df.head(5).to_dict(orient="records"),
        "synth_preview": synth_df.head(5).to_dict(orient="records") if synth_df is not None else [],
    }


def get_report_file_path(artifact_name: str) -> Optional[Path]:
    """Validate and return safe Path to downloadable JSON artifacts."""
    allowed = {
        "local_gap_primary_report.json": CONTROLLED_DIR / "local_gap_primary_report.json",
        "controlled_knockout_results.json": CONTROLLED_DIR / "controlled_knockout_results.json",
        "utility_results.json": CONTROLLED_DIR / "utility_results.json",
        "calibration_diagnostic.json": CONTROLLED_DIR / "calibration_diagnostic.json",
        "local_gap_matched_report.json": CONTROLLED_DIR / "local_gap_matched_report.json",
    }
    target = allowed.get(artifact_name)
    if target and target.exists():
        return target
    return None

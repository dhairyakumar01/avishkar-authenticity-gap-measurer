"""
Validation and Analysis Readiness Service for Avishkar.
Implements the finalized Step 2 Decision Record:
- 14 distinct validation cases with explicit finding severity (Informational, Warning, Hard Blocker).
- Per-module analysis readiness engine for the 4 core analytical modules.
- Exact-match record overlap evaluation with explicit methodological non-claims.
- Conservative, traceable resolution workflows (mapping, exclusion, casting).
- Escalation grouping (1-4, 5-9, 10+) and dataset version tracking.
"""

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Any, Optional, Set, Tuple
import pandas as pd
import numpy as np


# ---------------------------------------------------------------------------
# Enums and Constants
# ---------------------------------------------------------------------------

SEVERITY_INFORMATIONAL = "informational"
SEVERITY_WARNING = "warning"
SEVERITY_HARD_BLOCKER = "hard_blocker"

READINESS_ELIGIBLE = "eligible"
READINESS_BLOCKED = "blocked"
READINESS_INCONCLUSIVE = "inconclusive"
READINESS_PROCESSING = "processing"
READINESS_COMPLETED = "completed"
READINESS_FAILED = "failed"
READINESS_STALE = "stale"

MODULE_GLOBAL_FIDELITY = "global_fidelity"
MODULE_LOCAL_REALITY_COVERAGE = "local_reality_coverage"
MODULE_AUTHENTICITY_GAP = "authenticity_gap"
MODULE_DOWNSTREAM_UTILITY = "downstream_utility"

MODULE_NAMES = {
    MODULE_GLOBAL_FIDELITY: "1. Global Fidelity & Macro Distances",
    MODULE_LOCAL_REALITY_COVERAGE: "2. Local Reality Coverage & Subgroup Mining",
    MODULE_AUTHENTICITY_GAP: "3. Authenticity-Gap Quantification & TOST",
    MODULE_DOWNSTREAM_UTILITY: "4. Downstream Predictive Utility (TSTR)",
}


# ---------------------------------------------------------------------------
# Data Classes
# ---------------------------------------------------------------------------

@dataclass
class ValidationFinding:
    id: str
    case_number: int
    case_title: str
    severity: str  # informational, warning, hard_blocker
    affected_dataset: str  # "real", "synthetic", or "both"
    affected_columns: List[str]
    evidence: Dict[str, Any]
    affected_analyses: List[str]
    explanation: str
    available_actions: List[str]
    status: str = "unresolved"  # "unresolved", "resolved", "acknowledged"
    resolution_details: Optional[Dict[str, Any]] = None
    plain_title: str = ""
    what_observed: str = ""
    why_it_matters: str = ""
    action_state: str = "No action needed."  # "Action required", "Please review", "No action needed"
    action_reason: str = ""
    recommended_action: str = ""
    technical_explanation: str = ""


@dataclass
class AnalysisReadiness:
    module_key: str
    module_name: str
    state: str  # eligible, blocked, inconclusive, etc.
    blocking_reasons: List[str]
    prerequisites_satisfied: bool
    prerequisites_details: Dict[str, Any]


@dataclass
class ValidationReport:
    session_id: str
    dataset_version: int
    validation_status: str  # "passed", "passed_with_warnings", "blocked"
    findings: List[Dict[str, Any]]
    finding_counts: Dict[str, int]
    escalation_level: str  # "individual_review", "consolidated_review", "broad_review_recommended"
    readiness: Dict[str, Dict[str, Any]]
    record_overlap: Dict[str, Any]
    real_profile_summary: Dict[str, Any]
    synth_profile_summary: Dict[str, Any]
    next_action: str
    tier_statuses: Dict[str, Any] = field(default_factory=dict)
    reference_reality: Dict[str, Any] = field(default_factory=dict)
    harmonization_summary: Dict[str, Any] = field(default_factory=dict)
    overall_summary: Dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Evaluation Engine: 14 Validation Cases
# ---------------------------------------------------------------------------

def evaluate_dataset_validation(
    session_id: str,
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    dataset_version: int = 1,
    target_column: Optional[str] = None,
    domain: str = "General",
    source_info: Optional[Dict[str, Any]] = None,
    column_mapping: Optional[Dict[str, str]] = None,
    excluded_columns: Optional[List[str]] = None,
    type_conversions: Optional[Dict[str, str]] = None,
    reference_metadata: Optional[Dict[str, Any]] = None,
    real_profile: Optional[Any] = None,
    synth_profile: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Run full 14-case validation on real reference and synthetic datasets.
    Returns structured report conforming to the Step 2 Decision Record and 4-tier conceptual separation.
    """
    column_mapping = column_mapping or {}
    excluded_columns = set(excluded_columns or [])
    type_conversions = type_conversions or {}

    # Avoid copying the full synthetic DataFrame when no renaming/type conversion is requested
    if column_mapping or type_conversions:
        synth_eval_df = synth_df.copy()
    else:
        synth_eval_df = synth_df
    if column_mapping:
        rename_dict = {synth_col: real_col for synth_col, real_col in column_mapping.items() if synth_col in synth_eval_df.columns}
        synth_eval_df = synth_eval_df.rename(columns=rename_dict)

    # Apply explicit type conversions if requested
    for col, target_type in type_conversions.items():
        if col in synth_eval_df.columns:
            try:
                if target_type in ["int", "int64"]:
                    synth_eval_df[col] = pd.to_numeric(synth_eval_df[col], errors="coerce").astype("Int64")
                elif target_type in ["float", "float64", "numeric"]:
                    synth_eval_df[col] = pd.to_numeric(synth_eval_df[col], errors="coerce")
                elif target_type in ["str", "string", "category"]:
                    synth_eval_df[col] = synth_eval_df[col].astype(str)
            except Exception:
                pass

    # Exclude specified columns from comparison
    real_cols = [c for c in real_df.columns if c not in excluded_columns]
    synth_cols = [c for c in synth_eval_df.columns if c not in excluded_columns]

    findings: List[ValidationFinding] = []

    # -----------------------------------------------------------------------
    # Case 8: Empty or Unreadable Files (Tier 1: Readability)
    # -----------------------------------------------------------------------
    if real_df.empty or synth_df.empty:
        empty_role = "both" if (real_df.empty and synth_df.empty) else ("real" if real_df.empty else "synthetic")
        findings.append(ValidationFinding(
            id="finding_case8_empty_dataset",
            case_number=8,
            case_title="Empty or Unreadable Dataset",
            severity=SEVERITY_HARD_BLOCKER,
            affected_dataset=empty_role,
            affected_columns=[],
            evidence={"real_rows": len(real_df), "synthetic_rows": len(synth_df)},
            affected_analyses=[MODULE_GLOBAL_FIDELITY, MODULE_LOCAL_REALITY_COVERAGE, MODULE_AUTHENTICITY_GAP, MODULE_DOWNSTREAM_UTILITY],
            explanation="One or both datasets contain 0 records, preventing scientific comparison.",
            available_actions=["replace_dataset"],
            plain_title="One or both files could not be read or are empty",
            what_observed=f"The {empty_role} dataset contains 0 records (Reference: {len(real_df):,} rows, Synthetic: {len(synth_df):,} rows).",
            why_it_matters="Statistical analysis requires both files to contain at least one record. Zero records prevent any comparison or gap measurement.",
            action_state="Action required",
            action_reason="An empty dataset cannot be analyzed.",
            recommended_action="Upload a replacement dataset file containing valid data rows.",
            technical_explanation=f"Reference rows={len(real_df)}, Synthetic rows={len(synth_df)}. Failed Tier 1 (Readability & Parsing).",
        ))
        # Early return with all analyses blocked
        return _compile_validation_report(
            session_id=session_id,
            dataset_version=dataset_version,
            findings=findings,
            real_df=real_df,
            synth_df=synth_df,
            target_column=target_column,
            domain=domain,
            source_info=source_info,
            reference_metadata=reference_metadata,
            column_mapping=column_mapping,
            excluded_columns=list(excluded_columns),
            type_conversions=type_conversions,
        )

    # -----------------------------------------------------------------------
    # Case 1: Missing Required Columns
    # -----------------------------------------------------------------------
    missing_in_synth = [c for c in real_cols if c not in synth_cols]
    if missing_in_synth:
        is_mandatory_missing = (target_column is not None and target_column in missing_in_synth) or (len(missing_in_synth) == len(real_cols))
        severity = SEVERITY_HARD_BLOCKER if is_mandatory_missing else SEVERITY_WARNING
        sample_missing = ", ".join(f"'{c}'" for c in missing_in_synth[:4])
        if len(missing_in_synth) > 4:
            sample_missing += f", and {len(missing_in_synth) - 4} more"
        findings.append(ValidationFinding(
            id="finding_case1_missing_columns",
            case_number=1,
            case_title="Missing Reference Columns in Synthetic Data",
            severity=severity,
            affected_dataset="synthetic",
            affected_columns=missing_in_synth,
            evidence={
                "missing_columns": missing_in_synth,
                "missing_count": len(missing_in_synth),
                "total_reference_columns": len(real_cols),
            },
            affected_analyses=[MODULE_LOCAL_REALITY_COVERAGE, MODULE_AUTHENTICITY_GAP],
            explanation=(
                f"{len(missing_in_synth)} column(s) present in the reference dataset do not exist in the synthetic dataset. "
                "Any candidate 1D or 2D conjunctions containing these features cannot be evaluated."
            ),
            available_actions=["map_column", "exclude_column", "replace_dataset"],
            plain_title="Checking whether the columns match: Missing columns in synthetic data",
            what_observed=f"{len(missing_in_synth)} reference column(s) ({sample_missing}) are absent in the synthetic dataset.",
            why_it_matters="The audit measures whether relationships in the reference data are preserved in the synthetic data. If a reference column is missing, its distributions and relationships cannot be evaluated.",
            action_state="Action required" if severity == SEVERITY_HARD_BLOCKER else "Please review",
            action_reason="A required target column is missing or all columns are missing, blocking audit execution." if severity == SEVERITY_HARD_BLOCKER else "Missing columns will be excluded from subgroup comparison unless mapped.",
            recommended_action="If this column exists under another name in your synthetic data, map it below. Otherwise, exclude it if it is not expected in the synthetic data.",
            technical_explanation=f"Missing in synthetic: {missing_in_synth}. Total reference columns: {len(real_cols)}. Evaluated under Tier 2 Structural Alignment.",
        ))

    # -----------------------------------------------------------------------
    # Case 2: Extra Columns
    # -----------------------------------------------------------------------
    extra_in_synth = [c for c in synth_cols if c not in real_cols]
    if extra_in_synth:
        sample_extra = ", ".join(f"'{c}'" for c in extra_in_synth[:4])
        if len(extra_in_synth) > 4:
            sample_extra += f", and {len(extra_in_synth) - 4} more"
        findings.append(ValidationFinding(
            id="finding_case2_extra_columns",
            case_number=2,
            case_title="Extra Columns in Synthetic Data",
            severity=SEVERITY_WARNING,
            affected_dataset="synthetic",
            affected_columns=extra_in_synth,
            evidence={
                "extra_columns": extra_in_synth,
                "extra_count": len(extra_in_synth),
            },
            affected_analyses=[MODULE_LOCAL_REALITY_COVERAGE],
            explanation=(
                f"Synthetic data contains {len(extra_in_synth)} column(s) absent in the reference data. "
                "Unresolved extra columns are excluded from reference-conditioned subgroup comparisons."
            ),
            available_actions=["exclude_column", "map_column"],
            plain_title="Additional columns in synthetic data",
            what_observed=f"The synthetic dataset has {len(extra_in_synth)} extra column(s) ({sample_extra}) that do not exist in the reference dataset.",
            why_it_matters="The audit compares synthetic data against reference reality. Extra columns have no reference baseline to compare against, so they cannot be evaluated for authenticity.",
            action_state="Please review",
            action_reason="Extra columns will be ignored during the audit unless mapped to a reference column.",
            recommended_action="If an extra column corresponds to a reference column with a different name, map it below. Otherwise, no action is needed; it will be excluded automatically.",
            technical_explanation=f"Synthetic features without reference baseline ({len(extra_in_synth)}): {extra_in_synth}.",
        ))

    # -----------------------------------------------------------------------
    # Case 3: Differing Column Names (1-to-1 Safe Semantic Mapping Candidates)
    # -----------------------------------------------------------------------
    import difflib

    unmapped_synth = [c for c in synth_cols if c not in real_cols]
    candidate_mappings: List[Dict[str, str]] = []
    used_synth: set = set()
    for r_col in missing_in_synth:
        r_clean = r_col.lower().replace("_", "").replace(" ", "").replace("-", "")
        if not r_clean:
            continue
        best_s = None
        best_score = 0.0
        for s_col in unmapped_synth:
            if s_col in used_synth:
                continue
            s_clean = s_col.lower().replace("_", "").replace(" ", "").replace("-", "")
            if not s_clean:
                continue
            score = 0.0
            if r_clean == s_clean:
                score = 1.0
            elif min(len(r_clean), len(s_clean)) >= 3 and (r_clean in s_clean or s_clean in r_clean):
                score = 0.85 * (min(len(r_clean), len(s_clean)) / max(len(r_clean), len(s_clean)))
            elif min(len(r_clean), len(s_clean)) >= 3:
                ratio = difflib.SequenceMatcher(None, r_clean, s_clean).ratio()
                if ratio >= 0.72:
                    score = ratio
            if score > best_score:
                best_score = score
                best_s = s_col
        if best_s is not None:
            used_synth.add(best_s)
            candidate_mappings.append({
                "reference_column": r_col,
                "synthetic_candidate": best_s,
                "similarity": round(float(best_score), 3),
            })

    if candidate_mappings:
        pairs_desc = ", ".join(f"'{m['synthetic_candidate']}' → '{m['reference_column']}'" for m in candidate_mappings[:3])
        findings.append(ValidationFinding(
            id="finding_case3_differing_column_names",
            case_number=3,
            case_title="Differing Column Names (Potential Mapping Required)",
            severity=SEVERITY_WARNING,
            affected_dataset="both",
            affected_columns=[m["synthetic_candidate"] for m in candidate_mappings],
            evidence={"candidate_mappings": candidate_mappings},
            affected_analyses=[MODULE_LOCAL_REALITY_COVERAGE, MODULE_AUTHENTICITY_GAP],
            explanation="Detected columns with slight naming variations. Explicit confirmation is required to map semantic correspondences.",
            available_actions=["confirm_semantic_mapping"],
            plain_title="Possible matching columns with slightly different names",
            what_observed=f"Detected {len(candidate_mappings)} column pair(s) with close name similarity (e.g., {pairs_desc}).",
            why_it_matters="The system does not silently rename columns because doing so could create false equivalence between distinct variables. Explicit confirmation ensures data is matched correctly.",
            action_state="Please review",
            action_reason="Confirming a mapping aligns the columns for analysis; rejecting keeps them separate.",
            recommended_action="Review the suggested column pairings below and confirm or adjust each mapping.",
            technical_explanation=f"String-normalized candidate pairings: {candidate_mappings}.",
        ))

    # -----------------------------------------------------------------------
    # Case 4: Incompatible Data Types (Tier 2: Structural Alignment)
    # -----------------------------------------------------------------------
    common_cols = [c for c in real_cols if c in synth_cols]
    type_incompatibilities: List[Dict[str, Any]] = []
    has_unconvertible_conflict = False

    for col in common_cols:
        r_dtype = real_df[col].dtype
        s_dtype = synth_eval_df[col].dtype
        r_is_num = pd.api.types.is_numeric_dtype(r_dtype)
        s_is_num = pd.api.types.is_numeric_dtype(s_dtype)
        if r_is_num != s_is_num:
            can_convert = False
            suggested_type = "float64" if "float" in str(r_dtype) else ("int64" if "int" in str(r_dtype) else "numeric")
            if r_is_num and not s_is_num:
                try:
                    non_nulls = synth_eval_df[col].dropna()
                    if len(non_nulls) > 0:
                        converted = pd.to_numeric(non_nulls, errors="coerce")
                        if converted.notna().all():
                            can_convert = True
                except Exception:
                    pass
            elif s_is_num and not r_is_num:
                can_convert = True
                suggested_type = "string"

            if not can_convert:
                has_unconvertible_conflict = True

            type_incompatibilities.append({
                "column": col,
                "reference_type": str(r_dtype),
                "synthetic_type": str(s_dtype),
                "compatible": False,
                "is_safely_convertible": can_convert,
                "suggested_type": suggested_type,
            })

    if type_incompatibilities:
        severity = SEVERITY_HARD_BLOCKER if has_unconvertible_conflict else SEVERITY_WARNING
        actions = ["convert_column_type", "exclude_column"] if any(t["is_safely_convertible"] for t in type_incompatibilities) else ["exclude_column"]
        mismatch_desc = ", ".join(f"'{t['column']}' ({t['synthetic_type']} vs {t['reference_type']})" for t in type_incompatibilities[:3])
        findings.append(ValidationFinding(
            id="finding_case4_incompatible_types",
            case_number=4,
            case_title="Incompatible Column Data Types",
            severity=severity,
            affected_dataset="both",
            affected_columns=[t["column"] for t in type_incompatibilities],
            evidence={"type_mismatches": type_incompatibilities, "has_unconvertible_conflict": has_unconvertible_conflict},
            affected_analyses=[MODULE_GLOBAL_FIDELITY, MODULE_LOCAL_REALITY_COVERAGE, MODULE_AUTHENTICITY_GAP],
            explanation=(
                f"{len(type_incompatibilities)} column(s) exhibit data type divergence. "
                + ("Unconvertible type conflicts block analysis until excluded or corrected." if has_unconvertible_conflict else "Safely convertible columns can be harmonized to match the reference schema.")
            ),
            available_actions=actions,
            plain_title="Columns have incompatible data types",
            what_observed=f"{len(type_incompatibilities)} column(s) have different data types between reference and synthetic data ({mismatch_desc}).",
            why_it_matters="Numeric metrics (Wasserstein distance) require numbers, while categorical metrics (TVD) require categories. Mathematical operations cannot run on mismatched types without conversion or exclusion.",
            action_state="Action required" if has_unconvertible_conflict else "Please review",
            action_reason="Values cannot be parsed cleanly without losing information, blocking analysis." if has_unconvertible_conflict else "Data types can be safely converted to match the reference schema.",
            recommended_action="Use the conversion button below to standardize safe data types, or exclude the column if conversion would alter information.",
            technical_explanation=f"Divergences: {type_incompatibilities}. Unconvertible conflict: {has_unconvertible_conflict}.",
        ))

    # -----------------------------------------------------------------------
    # Case 5: Missing Values (Counts and Rates, No Universal Threshold)
    # -----------------------------------------------------------------------
    real_nulls = real_df[common_cols].isnull().sum()
    synth_nulls = synth_eval_df[common_cols].isnull().sum()
    null_cols = []
    for col in common_cols:
        rn, sn = int(real_nulls[col]), int(synth_nulls[col])
        if rn > 0 or sn > 0:
            null_cols.append({
                "column": col,
                "reference_nulls": rn,
                "reference_null_rate": round(rn / len(real_df), 4),
                "synthetic_nulls": sn,
                "synthetic_null_rate": round(sn / len(synth_eval_df), 4),
            })

    total_real_nulls = sum(c["reference_nulls"] for c in null_cols)
    total_synth_nulls = sum(c["synthetic_nulls"] for c in null_cols)
    common_set = set(common_cols)
    extra_real_cols = [c for c in real_df.columns if c not in common_set]
    extra_synth_cols = [c for c in synth_eval_df.columns if c not in common_set]
    report_real_nulls = total_real_nulls + (int(real_df[extra_real_cols].isna().sum().sum()) if extra_real_cols else 0)
    report_synth_nulls = total_synth_nulls + (int(synth_eval_df[extra_synth_cols].isna().sum().sum()) if extra_synth_cols else 0)
    if null_cols:
        high_nulls = [c for c in null_cols if c["reference_null_rate"] > 0.20 or c["synthetic_null_rate"] > 0.20]
        severity = SEVERITY_WARNING if high_nulls else SEVERITY_INFORMATIONAL
        total_real_cells = max(1, len(real_df) * len(real_cols))
        total_synth_cells = max(1, len(synth_eval_df) * len(synth_cols))
        findings.append(ValidationFinding(
            id="finding_case5_missing_values",
            case_number=5,
            case_title="Missing Value Prevalence",
            severity=severity,
            affected_dataset="both",
            affected_columns=[c["column"] for c in null_cols],
            evidence={
                "null_columns": null_cols,
                "real_missing_rate": round(total_real_nulls / total_real_cells, 4),
                "synth_missing_rate": round(total_synth_nulls / total_synth_cells, 4),
            },
            affected_analyses=[MODULE_LOCAL_REALITY_COVERAGE],
            explanation=(
                f"{len(null_cols)} column(s) contain missing/null cells. Missing values are evaluated as explicit categories "
                "or preserved for analysis-specific handling. No automatic imputation is applied during validation."
            ),
            available_actions=["inspect_missingness"],
            plain_title="Missing values detected in features",
            what_observed=f"Missing values found across {len(null_cols)} column(s). Reference overall missingness: {total_real_nulls / total_real_cells:.1%}; Synthetic overall missingness: {total_synth_nulls / total_synth_cells:.1%}.",
            why_it_matters="Avishkar preserves missing values transparently without silent imputation or deletion, so you can see if the synthetic generator accurately mirrors real-world missingness patterns.",
            action_state="Please review" if high_nulls else "No action needed.",
            action_reason="Some columns exceed 20% missing values; review whether high missingness is expected in your domain." if high_nulls else "Missing values will be preserved and handled transparently during analysis.",
            recommended_action="Inspect the missingness rates by column in advanced details. No manual changes are required.",
            technical_explanation=f"Null columns: {len(null_cols)}. Reference cells missing: {total_real_nulls:,} / {total_real_cells:,}. Synthetic cells missing: {total_synth_nulls:,} / {total_synth_cells:,}.",
        ))

    # -----------------------------------------------------------------------
    # Case 6: Duplicate Rows (reuse precomputed profile counts when unaltered; scan at most once)
    # -----------------------------------------------------------------------
    if real_profile is not None and hasattr(real_profile, "duplicate_row_count") and not excluded_columns:
        real_dups = int(real_profile.duplicate_row_count)
    else:
        real_dups = int(real_df.duplicated().sum())
    if synth_profile is not None and hasattr(synth_profile, "duplicate_row_count") and not column_mapping and not type_conversions and not excluded_columns:
        synth_dups = int(synth_profile.duplicate_row_count)
    else:
        synth_dups = int(synth_eval_df.duplicated().sum())
    if real_dups > 0 or synth_dups > 0:
        real_dup_pct = (real_dups / max(1, len(real_df))) * 100
        synth_dup_pct = (synth_dups / max(1, len(synth_eval_df))) * 100
        real_pct_disp = f"{real_dup_pct:.2f}%" if real_dup_pct >= 0.01 else "<0.01%"
        synth_pct_disp = f"{synth_dup_pct:.2f}%" if synth_dup_pct >= 0.01 else "<0.01%"
        findings.append(ValidationFinding(
            id="finding_case6_duplicate_rows",
            case_number=6,
            case_title="Duplicate Row Counts",
            severity=SEVERITY_INFORMATIONAL,
            affected_dataset="both",
            affected_columns=[],
            evidence={
                "real_duplicates": real_dups,
                "reference_duplicate_rows": real_dups,
                "reference_duplicate_percent": max(0.01, round(real_dup_pct, 2)) if real_dups > 0 else 0.0,
                "reference_duplicate_percent_display": real_pct_disp if real_dups > 0 else "0.0%",
                "synth_duplicates": synth_dups,
                "synthetic_duplicate_rows": synth_dups,
                "synthetic_duplicate_percent": max(0.01, round(synth_dup_pct, 2)) if synth_dups > 0 else 0.0,
                "synthetic_duplicate_percent_display": synth_pct_disp if synth_dups > 0 else "0.0%",
            },
            affected_analyses=[],
            explanation=(
                f"Duplicate rows detected (Reference: {real_dups:,} [{real_pct_disp if real_dups > 0 else '0.0%'}]; "
                f"Synthetic: {synth_dups:,} [{synth_pct_disp if synth_dups > 0 else '0.0%'}]). "
                "Recorded for transparency without silent deduplication."
            ),
            available_actions=["inspect_duplicates"],
            plain_title="Duplicate records detected within datasets",
            what_observed=f"Reference dataset contains {real_dups:,} duplicate row(s) ({real_pct_disp}); Synthetic dataset contains {synth_dups:,} duplicate row(s) ({synth_pct_disp}).",
            why_it_matters="Duplicates within a dataset may reflect natural categorical repetition or sampling quirks. Avishkar reports duplicates for transparency without silent deletion.",
            action_state="No action needed.",
            action_reason="Internal duplicates do not block analysis and original rows are preserved.",
            recommended_action="Review duplicate rates in advanced details. If unwanted, check the upstream dataset generator.",
            technical_explanation=f"Internal duplicates: Reference={real_dups:,} ({real_dup_pct:.2f}%), Synthetic={synth_dups:,} ({synth_dup_pct:.2f}%).",
        ))

    # -----------------------------------------------------------------------
    # Case 7: Invalid or Unexpected Values
    # -----------------------------------------------------------------------
    infinite_cols: List[str] = []
    for col in common_cols:
        real_inf = False
        synth_inf = False
        if pd.api.types.is_numeric_dtype(real_df[col]):
            real_inf = bool(np.isinf(real_df[col].dropna()).any())
        if pd.api.types.is_numeric_dtype(synth_eval_df[col]):
            synth_inf = bool(np.isinf(synth_eval_df[col].dropna()).any())
        if real_inf or synth_inf:
            infinite_cols.append(col)

    if infinite_cols:
        findings.append(ValidationFinding(
            id="finding_case7_invalid_values",
            case_number=7,
            case_title="Infinite or Unbounded Numerical Values",
            severity=SEVERITY_WARNING,
            affected_dataset="both",
            affected_columns=infinite_cols,
            evidence={"infinite_columns": infinite_cols},
            affected_analyses=[MODULE_GLOBAL_FIDELITY],
            explanation="Columns with infinite values detected. Values are preserved without silent clipping.",
            available_actions=["exclude_column"],
            plain_title="Infinite or unbounded numerical values detected",
            what_observed=f"Infinite values (+Inf or -Inf) detected in column(s): {', '.join(infinite_cols)}.",
            why_it_matters="Infinite numbers produce NaN or undefined results in mathematical distance calculations (e.g., Wasserstein distance).",
            action_state="Action required",
            action_reason="Infinite values will cause mathematical calculation errors during Global Fidelity analysis.",
            recommended_action="Exclude the affected column(s) from the audit or replace infinite values with valid numbers in the source file.",
            technical_explanation=f"Infinite columns: {infinite_cols}. Values detected via np.isinf().",
        ))

    # -----------------------------------------------------------------------
    # Case 9: Different Row Counts (Asymmetry Informational Rule)
    # -----------------------------------------------------------------------
    if len(real_df) != len(synth_eval_df):
        findings.append(ValidationFinding(
            id="finding_case9_different_row_counts",
            case_number=9,
            case_title="Sample Size Asymmetry",
            severity=SEVERITY_INFORMATIONAL,
            affected_dataset="both",
            affected_columns=[],
            evidence={
                "reference_rows": len(real_df),
                "synthetic_rows": len(synth_eval_df),
                "asymmetry_ratio": round(len(real_df) / max(1, len(synth_eval_df)), 2),
            },
            affected_analyses=[],
            explanation=(
                f"Reference dataset (N={len(real_df):,}) and synthetic dataset (N={len(synth_eval_df):,}) have different sample sizes. "
                "This is standard in generative evaluation; Wilson score and Newcombe hybrid intervals analytically adjust for asymmetry without artificial sample-matching."
            ),
            available_actions=[],
            plain_title="Datasets have different numbers of rows",
            what_observed=f"Reference dataset has {len(real_df):,} rows, while synthetic dataset has {len(synth_eval_df):,} rows.",
            why_it_matters="Different sample sizes are normal and expected in synthetic data evaluation. Avishkar's statistical models adjust analytically for sample size differences without artificial downsampling or row duplication.",
            action_state="No action needed.",
            action_reason="Analytical confidence intervals adjust mathematically for sample size differences.",
            recommended_action="No action needed. The audit will proceed with the actual record counts.",
            technical_explanation=f"Reference N={len(real_df):,}, Synthetic N={len(synth_eval_df):,}, Asymmetry ratio={round(len(real_df) / max(1, len(synth_eval_df)), 2)}:1.",
        ))

    # -----------------------------------------------------------------------
    # Case 10: Insufficient Data for Reliable Subgroup Mining
    # -----------------------------------------------------------------------
    MIN_REQUIRED_ROWS = 30
    if len(real_df) < MIN_REQUIRED_ROWS or len(synth_eval_df) < MIN_REQUIRED_ROWS:
        findings.append(ValidationFinding(
            id="finding_case10_insufficient_sample_size",
            case_number=10,
            case_title="Insufficient Sample Size for Subgroup Mining",
            severity=SEVERITY_HARD_BLOCKER,
            affected_dataset="both",
            affected_columns=[],
            evidence={
                "reference_rows": len(real_df),
                "synthetic_rows": len(synth_eval_df),
                "minimum_required": MIN_REQUIRED_ROWS,
            },
            affected_analyses=[MODULE_LOCAL_REALITY_COVERAGE, MODULE_AUTHENTICITY_GAP],
            explanation=f"Datasets contain fewer than {MIN_REQUIRED_ROWS} records. Subgroup conjunction support cannot be established reliably.",
            available_actions=["replace_dataset"],
            plain_title="Dataset has too few records for reliable analysis",
            what_observed=f"One or both datasets contain fewer than {MIN_REQUIRED_ROWS} records (Reference: {len(real_df):,}, Synthetic: {len(synth_eval_df):,}).",
            why_it_matters="Subgroup discovery and equivalence testing (TOST) require sufficient sample size to calculate statistical confidence intervals. Below 30 rows, statistical power is too weak to separate real gaps from random variation.",
            action_state="Action required",
            action_reason="Sample size is below the scientific minimum threshold for subgroup mining.",
            recommended_action="Upload datasets with at least 30 rows to perform valid authenticity analysis.",
            technical_explanation=f"Minimum required rows: {MIN_REQUIRED_ROWS}. Reference: {len(real_df)}, Synthetic: {len(synth_eval_df)}. Blocks Module 2 and Module 3.",
        ))

    # -----------------------------------------------------------------------
    # Case 11: Different Statistical Distributions (Not Rejected, Passed to Analysis)
    # -----------------------------------------------------------------------
    findings.append(ValidationFinding(
        id="finding_case11_distribution_differences",
        case_number=11,
        case_title="Distribution Divergence Evaluated Post-Validation",
        severity=SEVERITY_INFORMATIONAL,
        affected_dataset="both",
        affected_columns=[],
        evidence={"evaluation_target": "Passed to Module C & Module D"},
        affected_analyses=[MODULE_GLOBAL_FIDELITY, MODULE_AUTHENTICITY_GAP],
        explanation="Statistical distribution differences are not grounds for dataset rejection during validation; they represent the exact target of authenticity gap inference.",
        available_actions=[],
        plain_title="Some values are distributed differently",
        what_observed="Statistical distributions and frequencies differ between reference and synthetic records.",
        why_it_matters="Differences between real and synthetic data are precisely what the Avishkar audit is designed to measure. A difference is NOT a reason to reject a dataset. We do not alter or resolve distribution differences during validation merely to make datasets appear more similar.",
        action_state="No action needed.",
        action_reason="Measuring and explaining these distribution gaps is the core purpose of the audit.",
        recommended_action="Proceed to the audit where Global Fidelity and Local Authenticity Gaps will evaluate these differences with statistical confidence bounds.",
        technical_explanation="Passed to downstream analysis: Module 1 (Macro TVD/Wasserstein) and Module 3 (Subgroup Equivalence Bounds).",
    ))

    # -----------------------------------------------------------------------
    # Case 14: Suspected Textual Missing-Value Sentinels (e.g., '?', 'N/A')
    # Reuse precomputed DatasetProfile sentinel counts when supplied (avoids double scan).
    # -----------------------------------------------------------------------
    from authenticity_gap.data_preparation import detect_sentinel_missing_values

    if real_profile is not None and hasattr(real_profile, "suspected_sentinel_missing_counts"):
        r_sent_high = dict(real_profile.suspected_sentinel_missing_counts or {})
    else:
        r_sent_high, _r_sent_ambig = detect_sentinel_missing_values(real_df)

    if synth_profile is not None and hasattr(synth_profile, "suspected_sentinel_missing_counts"):
        s_sent_high = dict(synth_profile.suspected_sentinel_missing_counts or {})
    else:
        s_sent_high, _s_sent_ambig = detect_sentinel_missing_values(synth_eval_df)
    r_sent_total = sum(sum(v.values()) for v in r_sent_high.values())
    s_sent_total = sum(sum(v.values()) for v in s_sent_high.values())
    if r_sent_total > 0 or s_sent_total > 0:
        all_sent_cols = sorted(set(r_sent_high.keys()) | set(s_sent_high.keys()))
        found_tokens = sorted(
            {tok for d in list(r_sent_high.values()) + list(s_sent_high.values()) for tok in d.keys()}
        )
        findings.append(ValidationFinding(
            id="finding_case14_suspected_sentinels",
            case_number=14,
            case_title="Suspected Hidden Missing-Value Sentinels",
            severity=SEVERITY_WARNING,
            affected_dataset="both" if (r_sent_total > 0 and s_sent_total > 0) else ("real" if r_sent_total > 0 else "synthetic"),
            affected_columns=all_sent_cols,
            evidence={
                "real_sentinel_total": int(r_sent_total),
                "synthetic_sentinel_total": int(s_sent_total),
                "real_sentinel_counts": r_sent_high,
                "synthetic_sentinel_counts": s_sent_high,
                "detected_tokens": found_tokens,
            },
            affected_analyses=[MODULE_GLOBAL_FIDELITY, MODULE_LOCAL_REALITY_COVERAGE, MODULE_AUTHENTICITY_GAP],
            explanation=(
                f"Detected suspected textual missing-value marker(s) {found_tokens} in {len(all_sent_cols)} column(s) "
                f"(Reference: {r_sent_total:,} cells, Synthetic: {s_sent_total:,} cells). "
                "Raw values are preserved without automatic coercion; confirm sentinel normalization if these represent missing data."
            ),
            available_actions=["normalize_sentinels"],
            plain_title="Possible hidden missing values detected",
            what_observed=(
                f"Found {r_sent_total:,} reference cell(s) and {s_sent_total:,} synthetic cell(s) using placeholder marker(s) "
                f"({', '.join(repr(t) for t in found_tokens)}) across {len(all_sent_cols)} column(s)."
            ),
            why_it_matters=(
                "Placeholder text like '?' is treated as an ordinary category unless normalized, hiding true missingness "
                "and skewing completeness diagnostics and category distributions."
            ),
            action_state="Please review",
            action_reason="Confirming sentinel normalization replaces selected markers with missing values symmetrically in both working datasets.",
            recommended_action="Normalize these markers only if they represent missing values in your dataset; raw uploaded files remain unchanged.",
            technical_explanation=f"High-confidence sentinel tokens detected in string/categorical columns: ref={r_sent_high}, synth={s_sent_high}.",
        ))

    # -----------------------------------------------------------------------
    # Case 15: Banner / Misplaced Header Row Candidate (Excel / UCI style)
    # -----------------------------------------------------------------------
    def _check_banner_row(df_a: pd.DataFrame, cols_b: List[str], role: str) -> Optional[Dict[str, Any]]:
        if len(df_a) < 2 or not cols_b:
            return None
        row0 = [str(v).strip() for v in df_a.iloc[0].tolist()]
        b_set = {str(c).strip() for c in cols_b}
        cur_overlap = len({str(c).strip() for c in df_a.columns} & b_set)
        row0_overlap = len(set(row0) & b_set)
        if row0_overlap >= max(2, int(0.7 * len(b_set))) and row0_overlap > cur_overlap:
            return {
                "role": role,
                "suggested_header_row": 1,
                "row0_overlap_count": row0_overlap,
                "companion_column_count": len(b_set),
                "current_overlap_count": cur_overlap,
            }
        return None

    banner_real = _check_banner_row(real_df, list(synth_eval_df.columns), "real")
    banner_synth = _check_banner_row(synth_eval_df, list(real_df.columns), "synthetic")
    banner_hit = banner_real or banner_synth
    if banner_hit:
        findings.append(ValidationFinding(
            id="finding_case15_banner_header_row",
            case_number=15,
            case_title="Potential Misplaced Column Header Row",
            severity=SEVERITY_WARNING,
            affected_dataset=banner_hit["role"],
            affected_columns=[],
            evidence=banner_hit,
            affected_analyses=[MODULE_GLOBAL_FIDELITY, MODULE_LOCAL_REALITY_COVERAGE, MODULE_AUTHENTICITY_GAP],
            explanation=(
                f"Row 1 of the {banner_hit['role']} dataset matches {banner_hit['row0_overlap_count']}/{banner_hit['companion_column_count']} "
                "column names in the companion dataset (current header matches only "
                f"{banner_hit['current_overlap_count']}). Use header_row=1 if row 0 is a banner/metadata row."
            ),
            available_actions=["promote_header_row"],
            plain_title="Column names appear to be in the first data row",
            what_observed=(
                f"Row 1 of your {banner_hit['role']} file matches {banner_hit['row0_overlap_count']} of "
                f"{banner_hit['companion_column_count']} columns in the other dataset."
            ),
            why_it_matters="When a spreadsheet includes an extra title or code row (e.g., X1..X23), all real headers are read as data and columns fail to align.",
            action_state="Please review",
            action_reason="Promoting row 1 as the header re-aligns the working dataset cleanly without altering your uploaded file.",
            recommended_action="Confirm 'Use row 1 as header' to promote the detected header row on the working copy.",
            technical_explanation=f"Header-row candidate detection: {banner_hit}.",
        ))

    # -----------------------------------------------------------------------
    # Case 12: Real–Synthetic Exact Record Overlap
    # -----------------------------------------------------------------------
    overlap_info = _evaluate_exact_record_overlap(real_df, synth_eval_df, common_cols)
    overlap_severity = SEVERITY_WARNING if overlap_info["exact_matches_count"] > 0 else SEVERITY_INFORMATIONAL
    match_cnt = overlap_info["exact_matches_count"]
    findings.append(ValidationFinding(
        id="finding_case12_record_overlap",
        case_number=12,
        case_title="Real–Synthetic Exact Record Overlap Diagnostic",
        severity=overlap_severity,
        affected_dataset="both",
        affected_columns=common_cols[:8],
        evidence=overlap_info,
        affected_analyses=[],
        explanation=(
            f"{match_cnt} exact matching record(s) found across {overlap_info['comparison_features_count']} common features. "
            "Methodological Non-Claim: Exact record overlap alone does not establish memorization, privacy leakage, or intentional replication. "
            "Conversely, zero exact overlap does NOT prove authenticity, generative fidelity, or absence of mode collapse."
        ),
        available_actions=["investigate_overlap"],
        plain_title="Some records appear in both datasets" if match_cnt > 0 else "No identical records were found",
        what_observed=(
            f"We found {match_cnt:,} record(s) in the synthetic data that exactly match records in the reference data across {overlap_info['comparison_features_count']} common features."
            if match_cnt > 0
            else f"0 identical records were found between reference and synthetic datasets across {overlap_info['comparison_features_count']} common features."
        ),
        why_it_matters=(
            "CRITICAL METHODOLOGICAL PRINCIPLE: Identical rows alone do NOT prove memorization, privacy leakage, or intentional replication (especially in low-entropy categorical datasets). "
            "Conversely, zero identical rows do NOT prove that synthetic data is authentic, private, or statistically realistic. "
            "Exact record overlap is reported as an empirical diagnostic fact without unwarranted privacy or fidelity claims."
        ),
        action_state="Please review" if match_cnt > 0 else "No action needed.",
        action_reason="Review whether matching records are expected given the feature space cardinality." if match_cnt > 0 else "No exact tuple matches between reference and synthetic data.",
        recommended_action="Inspect the matching record details and compared feature scope in advanced details.",
        technical_explanation=f"Exact tuple hash matching: {match_cnt:,} matches out of {len(real_df):,} reference ({overlap_info.get('real_pct', 0)}%) and {len(synth_eval_df):,} synthetic ({overlap_info.get('synth_pct', 0)}%). Features compared: {overlap_info.get('comparison_features_count', 0)}.",
    ))

    # -----------------------------------------------------------------------
    # Case 13: Reference Dataset Domain / Semantic Comparability (Tier 3)
    # -----------------------------------------------------------------------
    ref_meta = reference_metadata or {}
    has_declared_context = bool(ref_meta.get("population_context") or ref_meta.get("sampling_strategy"))
    
    if len(common_cols) == 0:
        compat_status = "incompatible"
        findings.append(ValidationFinding(
            id="finding_case13_incompatible_reference",
            case_number=13,
            case_title="Incompatible Reference Dataset (Zero Common Features)",
            severity=SEVERITY_HARD_BLOCKER,
            affected_dataset="both",
            affected_columns=[],
            evidence={"common_columns": 0, "domain": domain},
            affected_analyses=[MODULE_GLOBAL_FIDELITY, MODULE_LOCAL_REALITY_COVERAGE, MODULE_AUTHENTICITY_GAP, MODULE_DOWNSTREAM_UTILITY],
            explanation="Reference and synthetic datasets share zero common column names. Subgroup alignment is impossible.",
            available_actions=["map_column", "replace_dataset"],
            plain_title="The datasets do not share any columns in common",
            what_observed="Reference and synthetic datasets share 0 common column names.",
            why_it_matters="Without shared columns, the system has no basis for comparing records or evaluating authenticity.",
            action_state="Action required",
            action_reason="Zero shared columns prevents any statistical comparison.",
            recommended_action="Use column mapping below to match corresponding columns, or upload a matching dataset.",
            technical_explanation="Common columns = 0. Tier 2 Structural Alignment and Tier 3 Scientific Comparability blocked.",
        ))
    elif len(missing_in_synth) > len(real_cols) / 2:
        compat_status = "partial_compatibility"
        findings.append(ValidationFinding(
            id="finding_case13_partial_compatibility",
            case_number=13,
            case_title="Partial Reference Compatibility (Low Feature Overlap)",
            severity=SEVERITY_WARNING,
            affected_dataset="both",
            affected_columns=common_cols,
            evidence={"common_columns_count": len(common_cols), "reference_columns_count": len(real_cols), "domain": domain},
            affected_analyses=[MODULE_LOCAL_REALITY_COVERAGE],
            explanation=f"Only {len(common_cols)} of {len(real_cols)} reference features are aligned. Subgroup discovery will be restricted to common attributes.",
            available_actions=["confirm_partial_scope"],
            plain_title="Only a portion of the columns match",
            what_observed=f"Only {len(common_cols)} of {len(real_cols)} reference columns exist in the synthetic dataset.",
            why_it_matters="Subgroup discovery and authenticity evaluation will be restricted to the common features. Features absent in synthetic data cannot be evaluated.",
            action_state="Please review",
            action_reason="Verify whether the unaligned columns are essential for your audit.",
            recommended_action="Map any missing columns if they exist under different names, or proceed with the common subset.",
            technical_explanation=f"Common columns: {len(common_cols)} / {len(real_cols)} ({len(common_cols) / max(1, len(real_cols)):.1%}). Tier 3 partial scope.",
        ))
    elif not has_declared_context:
        compat_status = "provisional_comparability"
        findings.append(ValidationFinding(
            id="finding_case13_provisional_comparability",
            case_number=13,
            case_title="Scientific Comparability: Provisional / Unverified Semantic Equivalence",
            severity=SEVERITY_WARNING,
            affected_dataset="both",
            affected_columns=common_cols[:6],
            evidence={"domain": domain, "population_context": "unspecified", "reference_metadata_provided": bool(ref_meta)},
            affected_analyses=[],
            explanation=(
                f"Reference and synthetic datasets share {len(common_cols)} aligned columns. "
                "CRITICAL PRINCIPLE: Matching column names and compatible types alone do NOT establish scientific comparability. "
                "Population context, measurement units, and sampling frames remain unverified. Proceeding will evaluate structural and distributional fidelity "
                "within the aligned features, but inferences should not be generalized to external real-world populations."
            ),
            available_actions=["confirm_semantic_context"],
            plain_title="Columns match structurally, but population context is unverified",
            what_observed=f"All {len(common_cols)} common columns have matching names and types, but population context and sampling frame have not been verified.",
            why_it_matters="CRITICAL PRINCIPLE: Matching column names and compatible types confirm structural alignment, but do NOT prove that datasets represent the same population or measure the same phenomenon. Inferences should not be generalized to external real-world populations without domain verification.",
            action_state="Please review",
            action_reason="Scientific comparability is provisional. You can proceed, but results reflect internal mathematical similarity, not verified real-world representation.",
            recommended_action="Confirm reference metadata in Step 1 or proceed with provisional status acknowledged.",
            technical_explanation=f"Structural alignment verified across {len(common_cols)} columns. Population context: 'unspecified'. Domain: '{domain}'. Tier 3 Provisional.",
        ))
    else:
        compat_status = "compatible"
        findings.append(ValidationFinding(
            id="finding_case13_verified_comparability",
            case_number=13,
            case_title="Scientific Comparability: Verified Context Alignment",
            severity=SEVERITY_INFORMATIONAL,
            affected_dataset="both",
            affected_columns=common_cols[:6],
            evidence={"domain": domain, "population_context": ref_meta.get("population_context", "Verified")},
            affected_analyses=[],
            explanation=f"Operational domain ('{domain}') and reference population context are verified. Common features support scientific comparison.",
            available_actions=[],
            plain_title="Scientific comparability verified: Population context confirmed",
            what_observed=f"Operational domain ('{domain}') and reference population context ('{ref_meta.get('population_context', 'Verified')}') are verified. {len(common_cols)} common columns are aligned.",
            why_it_matters="Declared population context and structural alignment provide evidence that both datasets represent the same target domain.",
            action_state="No action needed.",
            action_reason="Tier 3 Scientific Comparability criteria satisfied.",
            recommended_action="Proceed to audit configuration.",
            technical_explanation=f"Domain: '{domain}', Context: '{ref_meta.get('population_context', 'Verified')}'. Tier 3 Passed.",
        ))

    # -----------------------------------------------------------------------
    # Case 14: Target Variable Cardinality Mismatch
    # -----------------------------------------------------------------------
    if target_column and target_column in real_df.columns and target_column in synth_eval_df.columns:
        real_vals = real_df[target_column].dropna().unique()
        synth_vals = synth_eval_df[target_column].dropna().unique()
        real_cats = set(real_vals)
        synth_cats = set(synth_vals)
        if real_cats != synth_cats:
            missing_in_synth_cats = list(real_cats - synth_cats)
            extra_in_synth_cats = list(synth_cats - real_cats)
            common_cat_count = len(real_cats.intersection(synth_cats))
            target_severity = SEVERITY_HARD_BLOCKER if common_cat_count < 2 else SEVERITY_WARNING
            real_val_counts = {str(k): int(v) for k, v in real_df[target_column].value_counts().items()}
            synth_val_counts = {str(k): int(v) for k, v in synth_eval_df[target_column].value_counts().items()}

            findings.append(ValidationFinding(
                id="finding_case14_target_cardinality_mismatch",
                case_number=14,
                case_title="Target Variable Cardinality Mismatch",
                severity=target_severity,
                affected_dataset="both",
                affected_columns=[target_column],
                evidence={
                    "target_column": target_column,
                    "reference_categories": [str(c) for c in sorted(list(real_cats), key=str)],
                    "reference_category_counts": real_val_counts,
                    "synthetic_categories": [str(c) for c in sorted(list(synth_cats), key=str)],
                    "synthetic_category_counts": synth_val_counts,
                    "categories_missing_in_synthetic": [str(c) for c in missing_in_synth_cats],
                    "categories_extra_in_synthetic": [str(c) for c in extra_in_synth_cats],
                },
                affected_analyses=[MODULE_DOWNSTREAM_UTILITY],
                explanation=(
                    f"Outcome categories in target column '{target_column}' differ between reference and synthetic datasets. "
                    f"Reference has {len(real_cats)} category(s), synthetic has {len(synth_cats)} category(s)."
                ),
                available_actions=["review_target_categories"],
                plain_title="The outcome categories differ",
                what_observed=(
                    f"The target column '{target_column}' has different outcome categories: "
                    f"Reference has {len(real_cats)} category(s) ({', '.join(str(c) for c in sorted(list(real_cats), key=str))}), "
                    f"while synthetic has {len(synth_cats)} category(s) ({', '.join(str(c) for c in sorted(list(synth_cats), key=str))})."
                ),
                why_it_matters=(
                    "Downstream predictive utility models (Train on Synthetic, Test on Real) require matching outcome categories to evaluate whether a model trained on synthetic data "
                    "can accurately predict real-world outcomes. Differing categories prevent direct model evaluation. "
                    "Note: Categories should not be altered automatically, and this difference should not be dismissed without domain justification."
                ),
                action_state="Action required" if target_severity == SEVERITY_HARD_BLOCKER else "Please review",
                action_reason=(
                    "Fewer than 2 common outcome categories exist, blocking downstream predictive utility evaluation."
                    if target_severity == SEVERITY_HARD_BLOCKER
                    else "Outcome categories diverge. Review whether missing or extra classes are expected or if retraining/filtering is required."
                ),
                recommended_action="Ensure the synthetic generator reproduces all expected classes, or select an alternative target column.",
                technical_explanation=f"Reference categories: {real_val_counts}. Synthetic categories: {synth_val_counts}. Missing in synthetic: {missing_in_synth_cats}. Extra in synthetic: {extra_in_synth_cats}.",
            ))

    # -----------------------------------------------------------------------
    # Compile and Return Full Validation Report
    # -----------------------------------------------------------------------
    return _compile_validation_report(
        session_id=session_id,
        dataset_version=dataset_version,
        findings=findings,
        real_df=real_df,
        synth_df=synth_eval_df,
        target_column=target_column,
        record_overlap=overlap_info,
        domain=domain,
        source_info=source_info,
        reference_metadata=reference_metadata,
        column_mapping=column_mapping,
        excluded_columns=list(excluded_columns),
        real_missing_count=report_real_nulls,
        synth_missing_count=report_synth_nulls,
        real_dup_count=real_dups,
        synth_dup_count=synth_dups,
        type_conversions=type_conversions,
    )


# ---------------------------------------------------------------------------
# Helper: Exact Record Overlap Evaluation (Case 12)
# ---------------------------------------------------------------------------

def _evaluate_exact_record_overlap(
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    common_cols: List[str],
) -> Dict[str, Any]:
    """
    Computes exact tuple matching across shared features only.
    Strictly reports exact hash match without simulating approximate matching.
    """
    if not common_cols or real_df.empty or synth_df.empty:
        return {
            "exact_matches_count": 0,
            "real_percentage": 0.0,
            "synthetic_percentage": 0.0,
            "comparison_features_count": 0,
            "comparison_scope": [],
            "method": "Exact hash tuple comparison",
            "limitations": "Evaluates exact row matches only. Does not measure approximate distance or memorization.",
            "limitations_note": "Evaluates exact equality across common features only. Overlap does not prove memorization; zero overlap does not prove authenticity.",
        }

    try:
        # Memory-efficient exact overlap via incremental column-by-column 64-bit SipHash
        # (avoids allocating two full .astype(str) DataFrame copies on wide/large datasets).
        n_r = len(real_df)
        n_s = len(synth_df)
        real_hashes = np.zeros(n_r, dtype=np.uint64)
        synth_hashes = np.zeros(n_s, dtype=np.uint64)
        _mix = np.uint64(0x9E3779B97F4A7C15)
        with np.errstate(over="ignore"):
            for col in common_cols:
                r_s = real_df[col]
                s_s = synth_df[col]
                # Hash directly when dtypes match and are non-float (skips ~1.5s astype(str) copies);
                # exact .astype(str) tuple confirmation still verifies every hash-matched candidate row.
                if r_s.dtype == s_s.dtype and not pd.api.types.is_float_dtype(r_s):
                    r_col_h = pd.util.hash_pandas_object(r_s, index=False).to_numpy(dtype=np.uint64)
                    s_col_h = pd.util.hash_pandas_object(s_s, index=False).to_numpy(dtype=np.uint64)
                else:
                    r_col_h = pd.util.hash_pandas_object(r_s.astype(str), index=False).to_numpy(dtype=np.uint64)
                    s_col_h = pd.util.hash_pandas_object(s_s.astype(str), index=False).to_numpy(dtype=np.uint64)
                real_hashes = (real_hashes * _mix) ^ r_col_h
                synth_hashes = (synth_hashes * _mix) ^ s_col_h
        real_hash_set = set(real_hashes.tolist())

        candidate_positions = [
            pos for pos, h in enumerate(synth_hashes.tolist()) if h in real_hash_set
        ]
        if not candidate_positions:
            match_count = 0
        else:
            cand_hash_set = set(synth_hashes[candidate_positions].tolist())
            real_match_positions = [
                pos for pos, h in enumerate(real_hashes.tolist()) if h in cand_hash_set
            ]
            real_sub_m = real_df.iloc[real_match_positions][common_cols].astype(str).to_numpy()
            synth_sub_m = synth_df.iloc[candidate_positions][common_cols].astype(str).to_numpy()
            real_tuple_set = {tuple(x) for x in real_sub_m}
            match_count = sum(1 for row in synth_sub_m if tuple(row) in real_tuple_set)
            del real_sub_m, synth_sub_m, real_tuple_set
        del real_hashes, synth_hashes, real_hash_set
        synth_len = max(1, len(synth_df))
        real_len = max(1, len(real_df))

        return {
            "match_count": match_count,
            "exact_matches_count": match_count,
            "real_pct": round((match_count / real_len) * 100, 2),
            "real_percentage": round((match_count / real_len) * 100, 2),
            "synth_pct": round((match_count / synth_len) * 100, 2),
            "synthetic_percentage": round((match_count / synth_len) * 100, 2),
            "comparison_features_count": len(common_cols),
            "scope_columns": common_cols,
            "comparison_scope": common_cols,
            "method": f"Exact hash matching across {len(common_cols)} common features",
            "limitations_note": (
                "Evaluates exact equality only. Record overlap alone does not establish memorization, privacy leakage, or intentional replication. "
                "Zero exact overlap does NOT prove authenticity, generative fidelity, or absence of mode collapse."
            ),
            "limitations": (
                "Evaluates exact equality only. Record overlap alone does not establish memorization, privacy leakage, or intentional replication. "
                "Zero exact overlap does NOT prove authenticity, generative fidelity, or absence of mode collapse."
            ),
        }
    except Exception as e:
        return {
            "match_count": 0,
            "exact_matches_count": 0,
            "error": str(e),
            "real_pct": 0.0,
            "real_percentage": 0.0,
            "synth_pct": 0.0,
            "synthetic_percentage": 0.0,
            "comparison_features_count": len(common_cols),
            "scope_columns": common_cols,
            "comparison_scope": common_cols,
            "method": "Exact hash comparison (failed)",
            "limitations_note": "Unable to evaluate exact overlap.",
            "limitations": "Unable to evaluate exact overlap.",
        }


# ---------------------------------------------------------------------------
# Helper: Escalation and Validation Report Assembly
# ---------------------------------------------------------------------------

def _calculate_escalation_level(actionable_count: int) -> str:
    """
    Escalation Rule (Section 8.8):
    1-4: individual review
    5-9: consolidated review
    10+: broad review recommended
    """
    if actionable_count >= 10:
        return "broad_review_recommended"
    elif actionable_count >= 5:
        return "consolidated_review"
    else:
        return "individual_review"


def _compile_validation_report(
    session_id: str,
    dataset_version: int,
    findings: List[ValidationFinding],
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    target_column: Optional[str] = None,
    record_overlap: Optional[Dict[str, Any]] = None,
    domain: str = "General",
    source_info: Optional[Dict[str, Any]] = None,
    reference_metadata: Optional[Dict[str, Any]] = None,
    column_mapping: Optional[Dict[str, str]] = None,
    excluded_columns: Optional[List[str]] = None,
    real_missing_count: Optional[int] = None,
    synth_missing_count: Optional[int] = None,
    real_dup_count: Optional[int] = None,
    synth_dup_count: Optional[int] = None,
    type_conversions: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Assembles findings, computes escalation level, 4-tier status, and determines per-module readiness.
    """
    column_mapping = column_mapping or {}
    excluded_columns = excluded_columns or []
    type_conversions = type_conversions or {}
    ref_meta = reference_metadata or {}
    src_info = source_info or {}

    counts = {
        SEVERITY_INFORMATIONAL: sum(1 for f in findings if f.severity == SEVERITY_INFORMATIONAL),
        SEVERITY_WARNING: sum(1 for f in findings if f.severity == SEVERITY_WARNING),
        SEVERITY_HARD_BLOCKER: sum(1 for f in findings if f.severity == SEVERITY_HARD_BLOCKER),
    }
    counts["total"] = len(findings)
    # Actionable findings: warnings and hard blockers (informational excluded from escalation threshold)
    actionable_count = counts[SEVERITY_WARNING] + counts[SEVERITY_HARD_BLOCKER]
    counts["actionable"] = actionable_count

    escalation = _calculate_escalation_level(actionable_count)

    # Overall Status
    if counts[SEVERITY_HARD_BLOCKER] > 0:
        overall_status = "blocked"
    elif counts[SEVERITY_WARNING] > 0:
        overall_status = "passed_with_warnings"
    else:
        overall_status = "passed"

    # Module Readiness Evaluation (Tier 4)
    readiness = _evaluate_module_readiness(findings, real_df, synth_df, target_column)

    # Compute 4 Conceptual Tiers explicitly
    # Tier 1: Readability
    is_readable = len(real_df) > 0 and len(synth_df) > 0 and len(real_df.columns) > 0 and len(synth_df.columns) > 0
    tier1 = {
        "tier": 1,
        "name": "File Readability & Parsing",
        "status": "passed" if is_readable else "failed",
        "details": f"Reference: {len(real_df):,} rows x {len(real_df.columns)} cols; Synthetic: {len(synth_df):,} rows x {len(synth_df.columns)} cols."
    }

    # Tier 2: Structural Alignment
    shared_cols = [c for c in real_df.columns if c in synth_df.columns and c not in excluded_columns]
    structural_blockers = [f for f in findings if f.severity == SEVERITY_HARD_BLOCKER and f.case_number in [1, 4, 13]]
    tier2 = {
        "tier": 2,
        "name": "Structural Alignment",
        "status": "blocked" if (structural_blockers or len(shared_cols) == 0) else ("partially_aligned" if len(shared_cols) < len(real_df.columns) else "aligned"),
        "aligned_features_count": len(shared_cols),
        "total_reference_features": len(real_df.columns),
        "excluded_features_count": len(excluded_columns),
        "mapped_features_count": len(column_mapping),
        "converted_features_count": len(type_conversions),
    }

    # Tier 3: Scientific Comparability
    has_population = bool(ref_meta.get("population_context") or src_info.get("population"))
    has_units = bool(ref_meta.get("measurement_units"))
    comparability_status = "incompatible" if len(shared_cols) == 0 else ("confirmed" if (has_population and domain != "General") else "provisional_unverified")
    tier3 = {
        "tier": 3,
        "name": "Scientific Comparability",
        "status": comparability_status,
        "domain": domain,
        "population_context_declared": has_population,
        "measurement_units_declared": has_units,
        "methodological_principle": "Matching column names and compatible data types confirm structural alignment, but do not establish scientific comparability.",
    }

    # Tier 4: Analytical Eligibility
    eligible_count = sum(1 for m in readiness.values() if m.state == READINESS_ELIGIBLE)
    tier4 = {
        "tier": 4,
        "name": "Analytical Eligibility",
        "status": "eligible" if eligible_count == 4 else ("partially_eligible" if eligible_count > 0 else "blocked"),
        "eligible_modules_count": eligible_count,
        "total_modules_count": len(readiness),
    }

    tier_statuses = {
        "tier1_readable": tier1,
        "tier2_alignable": tier2,
        "tier3_comparable": tier3,
        "tier4_eligible": tier4,
    }

    # Assemble Reference Reality Specification
    unavailable_fields = []
    if not ref_meta.get("population_context") and not src_info.get("population"):
        unavailable_fields.append("population_context")
    if not ref_meta.get("sampling_strategy") and not src_info.get("sampling"):
        unavailable_fields.append("sampling_strategy")
    if not ref_meta.get("licensing") and not src_info.get("license"):
        unavailable_fields.append("licensing")
    if not ref_meta.get("measurement_units"):
        unavailable_fields.append("measurement_units")

    r_missing = int(real_missing_count) if real_missing_count is not None else int(real_df.isna().sum().sum())
    s_missing = int(synth_missing_count) if synth_missing_count is not None else int(synth_df.isna().sum().sum())
    r_dups = int(real_dup_count) if real_dup_count is not None else int(real_df.duplicated().sum())
    s_dups = int(synth_dup_count) if synth_dup_count is not None else int(synth_df.duplicated().sum())

    reference_reality = {
        "domain": domain,
        "source": ref_meta.get("source") or src_info.get("source") or "Direct User Upload",
        "repository": ref_meta.get("repository") or src_info.get("repository") or "Local Session File",
        "population_context": ref_meta.get("population_context") or src_info.get("population") or "Unknown / Unspecified",
        "sampling_strategy": ref_meta.get("sampling_strategy") or src_info.get("sampling") or "Unknown / Unspecified",
        "licensing": ref_meta.get("licensing") or src_info.get("license") or "Unknown / Unspecified",
        "target_column": target_column or "None specified",
        "observed_facts": {
            "row_count": len(real_df),
            "column_count": len(real_df.columns),
            "total_missing_cells": r_missing,
            "duplicate_row_count": r_dups,
            "inferred_types": {str(c): str(real_df[c].dtype) for c in real_df.columns},
        },
        "unavailable_fields": unavailable_fields,
    }

    harmonization_summary = {
        "column_mapping": column_mapping,
        "excluded_columns": excluded_columns,
        "type_conversions": type_conversions,
        "aligned_features": shared_cols,
        "aligned_count": len(shared_cols),
    }

    # Next actionable step
    if counts[SEVERITY_HARD_BLOCKER] > 0:
        next_action = "Resolve blocking validation issues in the Issues Center before executing the audit."
        summary_headline = "A change is required before this analysis can run."
        summary_desc = (
            f"Both files loaded, but we found {counts[SEVERITY_HARD_BLOCKER]} blocking issue(s) "
            "that prevent scientific comparison (e.g. unaligned mandatory columns or unconvertible data types). "
            "Please resolve the blocking issue(s) below before proceeding."
        )
    elif not is_readable:
        next_action = "Upload valid, readable dataset files containing at least one data row."
        summary_headline = "Files could not be interpreted or are empty."
        summary_desc = "One or both uploaded files contain 0 records or could not be parsed into tabular format."
    elif counts[SEVERITY_WARNING] > 0:
        next_action = "Review advisory warnings and confirm column mappings or exclusions, or proceed with eligible analyses."
        if comparability_status == "provisional_unverified":
            summary_headline = "The columns are aligned, but we could not verify that both datasets represent the same population."
            summary_desc = (
                f"Both datasets loaded successfully. We found {counts[SEVERITY_WARNING]} advisory item(s) to review before interpreting results. "
                "Matching column names confirm structural alignment, but population context remains unverified. You may proceed after reviewing."
            )
        else:
            summary_headline = f"Both datasets loaded. We found {counts[SEVERITY_WARNING]} issue(s) to review before interpreting the results."
            summary_desc = (
                "All required structural checks passed. No blocking issues prevent running the audit, "
                "but you should review the advisory findings below to understand how differences may affect results."
            )
    else:
        next_action = "Validation verified. All analytical modules are eligible for execution."
        if comparability_status == "confirmed":
            summary_headline = "Both datasets loaded successfully and all validation checks passed."
            summary_desc = "All features, data types, and population contexts are aligned. Ready to proceed to audit configuration."
        else:
            summary_headline = "Both datasets loaded and columns are aligned."
            summary_desc = (
                "All structural validation checks passed. Scientific comparability remains provisional (unspecified population context). "
                "You can safely proceed to audit configuration."
            )

    overall_summary = {
        "headline": summary_headline,
        "detail": summary_desc,
        "status": overall_status,
        "can_proceed": counts[SEVERITY_HARD_BLOCKER] == 0,
        "blockers_count": counts[SEVERITY_HARD_BLOCKER],
        "warnings_count": counts[SEVERITY_WARNING],
        "informational_count": counts[SEVERITY_INFORMATIONAL],
        "total_findings": len(findings),
    }

    report = ValidationReport(
        session_id=session_id,
        dataset_version=dataset_version,
        validation_status=overall_status,
        findings=[asdict(f) for f in findings],
        finding_counts=counts,
        escalation_level=escalation,
        readiness={k: asdict(v) for k, v in readiness.items()},
        record_overlap=record_overlap or {},
        real_profile_summary={
            "row_count": len(real_df),
            "rows": len(real_df),
            "column_count": len(real_df.columns),
            "columns": list(real_df.columns),
            "columns_count": len(real_df.columns),
            "total_missing_cells": r_missing,
            "explicit_nulls": r_missing,
            "duplicate_row_count": r_dups,
            "duplicate_rows": r_dups,
            "duplicates": r_dups,
            "inferred_types": {str(c): str(real_df[c].dtype) for c in real_df.columns},
        },
        synth_profile_summary={
            "row_count": len(synth_df),
            "rows": len(synth_df),
            "column_count": len(synth_df.columns),
            "columns": list(synth_df.columns),
            "columns_count": len(synth_df.columns),
            "total_missing_cells": s_missing,
            "explicit_nulls": s_missing,
            "duplicate_row_count": s_dups,
            "duplicate_rows": s_dups,
            "duplicates": s_dups,
            "inferred_types": {str(c): str(synth_df[c].dtype) for c in synth_df.columns},
        },
        next_action=next_action,
        tier_statuses=tier_statuses,
        reference_reality=reference_reality,
        harmonization_summary=harmonization_summary,
        overall_summary=overall_summary,
    )

    return asdict(report)


def _evaluate_module_readiness(
    findings: List[ValidationFinding],
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    target_column: Optional[str] = None,
) -> Dict[str, AnalysisReadiness]:
    """
    Evaluates prerequisites for each of the 4 analytical modules:
    1. Global Fidelity & Macro Distances
    2. Local Reality Coverage & Subgroup Mining
    3. Authenticity-Gap Quantification & TOST
    4. Downstream Predictive Utility (TSTR)
    """
    # Check which modules are explicitly blocked by hard blockers
    blocked_modules: Set[str] = set()
    blocking_reasons: Dict[str, List[str]] = {m: [] for m in MODULE_NAMES}

    for f in findings:
        if f.severity == SEVERITY_HARD_BLOCKER:
            for mod in f.affected_analyses:
                blocked_modules.add(mod)
                blocking_reasons[mod].append(f"{f.case_title}: {f.explanation}")

    readiness: Dict[str, AnalysisReadiness] = {}

    # 1. Global Fidelity
    mod1_blocked = MODULE_GLOBAL_FIDELITY in blocked_modules or len(real_df) == 0 or len(synth_df) == 0
    readiness[MODULE_GLOBAL_FIDELITY] = AnalysisReadiness(
        module_key=MODULE_GLOBAL_FIDELITY,
        module_name=MODULE_NAMES[MODULE_GLOBAL_FIDELITY],
        state=READINESS_BLOCKED if mod1_blocked else READINESS_ELIGIBLE,
        blocking_reasons=blocking_reasons[MODULE_GLOBAL_FIDELITY],
        prerequisites_satisfied=not mod1_blocked,
        prerequisites_details={
            "has_records": len(real_df) > 0 and len(synth_df) > 0,
            "has_common_features": len(set(real_df.columns).intersection(set(synth_df.columns))) > 0,
        },
    )

    # 2. Local Reality Coverage
    mod2_blocked = MODULE_LOCAL_REALITY_COVERAGE in blocked_modules or len(real_df) < 30
    readiness[MODULE_LOCAL_REALITY_COVERAGE] = AnalysisReadiness(
        module_key=MODULE_LOCAL_REALITY_COVERAGE,
        module_name=MODULE_NAMES[MODULE_LOCAL_REALITY_COVERAGE],
        state=READINESS_BLOCKED if mod2_blocked else READINESS_ELIGIBLE,
        blocking_reasons=blocking_reasons[MODULE_LOCAL_REALITY_COVERAGE],
        prerequisites_satisfied=not mod2_blocked,
        prerequisites_details={
            "reference_support_sufficient": len(real_df) >= 30,
            "has_aligned_features": len(set(real_df.columns).intersection(set(synth_df.columns))) > 0,
        },
    )

    # 3. Authenticity-Gap Quantification & TOST
    mod3_blocked = MODULE_AUTHENTICITY_GAP in blocked_modules or mod2_blocked
    readiness[MODULE_AUTHENTICITY_GAP] = AnalysisReadiness(
        module_key=MODULE_AUTHENTICITY_GAP,
        module_name=MODULE_NAMES[MODULE_AUTHENTICITY_GAP],
        state=READINESS_BLOCKED if mod3_blocked else READINESS_ELIGIBLE,
        blocking_reasons=blocking_reasons[MODULE_AUTHENTICITY_GAP],
        prerequisites_satisfied=not mod3_blocked,
        prerequisites_details={
            "subgroup_candidates_available": not mod2_blocked,
            "asymmetric_sample_valid": len(synth_df) > 0,
        },
    )

    # 4. Downstream Predictive Utility (TSTR)
    # Prerequisites: target_column must be non-empty and exist in both datasets with >=2 classes
    mod4_reasons = list(blocking_reasons[MODULE_DOWNSTREAM_UTILITY])
    if not target_column:
        mod4_state = READINESS_INCONCLUSIVE
        mod4_reasons.append("Optional target column not configured. Downstream utility evaluation will be skipped.")
        mod4_satisfied = False
    elif target_column not in real_df.columns or target_column not in synth_df.columns:
        mod4_state = READINESS_BLOCKED
        mod4_reasons.append(f"Target column '{target_column}' is not present in both reference and synthetic datasets.")
        mod4_satisfied = False
    elif real_df[target_column].nunique() < 2 or synth_df[target_column].nunique() < 2:
        mod4_state = READINESS_BLOCKED
        mod4_reasons.append(f"Target column '{target_column}' must have at least 2 distinct classes in both datasets.")
        mod4_satisfied = False
    elif MODULE_DOWNSTREAM_UTILITY in blocked_modules:
        mod4_state = READINESS_BLOCKED
        mod4_satisfied = False
    else:
        mod4_state = READINESS_ELIGIBLE
        mod4_satisfied = True

    readiness[MODULE_DOWNSTREAM_UTILITY] = AnalysisReadiness(
        module_key=MODULE_DOWNSTREAM_UTILITY,
        module_name=MODULE_NAMES[MODULE_DOWNSTREAM_UTILITY],
        state=mod4_state,
        blocking_reasons=mod4_reasons,
        prerequisites_satisfied=mod4_satisfied,
        prerequisites_details={
            "target_column": target_column,
            "target_in_both_datasets": target_column in real_df.columns and target_column in synth_df.columns if target_column else False,
            "binary_or_multiclass": (real_df[target_column].nunique() >= 2 and synth_df[target_column].nunique() >= 2) if (target_column and target_column in real_df.columns and target_column in synth_df.columns) else False,
        },
    )

    return readiness

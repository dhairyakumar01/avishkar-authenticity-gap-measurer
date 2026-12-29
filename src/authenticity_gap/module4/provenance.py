"""
Synthetic-data provenance tracking and test-set isolation verification.
Audits potential data leakage between the synthetic training corpus
and the held-out real test evaluation partition.

Evaluates:
  1. Exact record overlap between synthetic rows and held-out real test set.
  2. Known synthetic-data generation provenance.
  3. Whether held-out test records were exposed during synthetic generation.
  4. Whether generator training records and preprocessing steps are documented.
  5. Distinguishes 'passed', 'review_required', and 'failed' statuses.
"""

from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
import numpy as np

from .contracts import ProvenanceCheckResult, ProvenanceStatus


def _canonical_cell_value(val: Any) -> Tuple[str, Any]:
    """
    Collision-resistant canonical representation for a single cell value.
    - Missing values (None, NaN, pd.NA, NaT) map to ('__MISSING__', None).
    - Booleans map to ('__BOOL__', bool) separately from ints.
    - Numeric ints/floats normalize exact integer values so int(1) == float(1.0) == np.int64(1).
    - Strings stay exact ('__STR__', val), preserving delimiter characters like '||'.
    """
    try:
        if pd.isna(val):
            return ("__MISSING__", None)
    except (TypeError, ValueError):
        pass

    if isinstance(val, (bool, np.bool_)):
        return ("__BOOL__", bool(val))
    if isinstance(val, (int, np.integer)):
        return ("__NUM__", int(val))
    if isinstance(val, (float, np.floating)):
        fv = float(val)
        if np.isfinite(fv) and fv.is_integer():
            return ("__NUM__", int(fv))
        return ("__NUM__", fv)
    if isinstance(val, str):
        return ("__STR__", val)
    return (type(val).__name__, repr(val))


def _row_signatures(df_slice: pd.DataFrame) -> List[Tuple[Tuple[str, Any], ...]]:
    """Build collision-resistant tuple signatures for each row."""
    return [
        tuple(_canonical_cell_value(v) for v in row)
        for row in df_slice.itertuples(index=False, name=None)
    ]


def audit_test_set_isolation(
    df_synthetic: pd.DataFrame,
    df_real_test: pd.DataFrame,
    common_columns: List[str],
    provenance_metadata: Optional[Dict[str, Any]] = None
) -> ProvenanceCheckResult:
    """
    Perform a multi-dimensional audit of synthetic data provenance and test isolation.

    Distinguishes:
      - passed: Explicit evidence verifies generator was fitted strictly on real training split,
                pipeline is documented, and zero exact test-set overlaps exist.
      - review_required: Provenance metadata is absent, incomplete, or ambiguous.
      - failed: Known generator exposure to the held-out test set or exact record overlap detected.
    """
    warnings: List[str] = []
    limitation_note: Optional[str] = None

    # 1. Exact Record Overlap Evaluation (vectorized hash pre-filter + collision-resistant canonical confirmation)
    cols = [c for c in common_columns if c in df_synthetic.columns and c in df_real_test.columns]
    exact_count = 0
    overlap_ratio = 0.0

    if cols and not df_real_test.empty and not df_synthetic.empty:
        # Build canonical 64-bit hashes column-by-column without materializing all rows as Python tuple trees.
        # Matches _canonical_cell_value semantics: missing -> sentinel, bool separate from int, 1 == 1.0.
        def _canonical_col_series(s: pd.Series) -> pd.Series:
            if pd.api.types.is_bool_dtype(s):
                return s.map(lambda v: "__MISSING__" if pd.isna(v) else ("__BOOL__T" if bool(v) else "__BOOL__F"))
            if pd.api.types.is_numeric_dtype(s):
                out = s.astype(object)
                return out.map(
                    lambda v: "__MISSING__"
                    if pd.isna(v)
                    else (f"__NUM__{int(v)}" if (isinstance(v, (int, np.integer)) or (np.isfinite(float(v)) and float(v).is_integer())) else f"__NUM__{float(v)!r}")
                )
            return s.map(
                lambda v: "__MISSING__"
                if pd.isna(v)
                else (
                    "__BOOL__T" if (isinstance(v, (bool, np.bool_)) and bool(v))
                    else "__BOOL__F" if isinstance(v, (bool, np.bool_))
                    else (
                        f"__NUM__{int(v)}" if (isinstance(v, (int, np.integer)) or (isinstance(v, (float, np.floating)) and np.isfinite(float(v)) and float(v).is_integer()))
                        else f"__NUM__{float(v)!r}" if isinstance(v, (float, np.floating))
                        else (f"__STR__{v}" if isinstance(v, str) else f"{type(v).__name__}:{v!r}")
                    )
                )
            )

        n_s = len(df_synthetic)
        n_t = len(df_real_test)
        synth_h = np.zeros(n_s, dtype=np.uint64)
        test_h = np.zeros(n_t, dtype=np.uint64)
        _mix = np.uint64(0x9E3779B97F4A7C15)
        with np.errstate(over="ignore"):
            for col in cols:
                sh = pd.util.hash_pandas_object(_canonical_col_series(df_synthetic[col]), index=False).to_numpy(dtype=np.uint64)
                th = pd.util.hash_pandas_object(_canonical_col_series(df_real_test[col]), index=False).to_numpy(dtype=np.uint64)
                synth_h = (synth_h * _mix) ^ sh
                test_h = (test_h * _mix) ^ th

        test_hash_set = set(test_h.tolist())
        cand_s_pos = [i for i, h in enumerate(synth_h.tolist()) if h in test_hash_set]
        if cand_s_pos:
            cand_hashes = set(synth_h[cand_s_pos].tolist())
            cand_t_pos = [i for i, h in enumerate(test_h.tolist()) if h in cand_hashes]
            # Exact collision-resistant canonical tuple confirmation strictly on hash-matched rows
            synth_sigs = set(_row_signatures(df_synthetic.iloc[cand_s_pos][cols]))
            test_sigs_cand = set(_row_signatures(df_real_test.iloc[cand_t_pos][cols]))
            exact_count = len(synth_sigs.intersection(test_sigs_cand))
        else:
            exact_count = 0

        # Denominator matches prior semantics: count of unique canonical rows in held-out test set
        if exact_count > 0:
            if len(test_hash_set) == n_t:
                unique_test_count = n_t
            else:
                # Only resolve duplicate hashes when hashes actually collide inside test set
                unique_test_count = len(set(_row_signatures(df_real_test[cols])))
            overlap_ratio = exact_count / max(1, unique_test_count)
        else:
            overlap_ratio = 0.0

    # 2. Upstream Generator Provenance Checks
    generator_split_isolated: Optional[bool] = None
    generator_pipeline_documented: bool = False

    if provenance_metadata is not None:
        split_val = provenance_metadata.get("split_before_generation")
        exposed_val = provenance_metadata.get("generator_exposed_to_test_set")
        pipeline_val = provenance_metadata.get("pipeline_documented")

        # Explicit type validation: strict boolean only (no truthiness or string/numeric coercion)
        split_is_bool = type(split_val) is bool
        exposed_is_bool = type(exposed_val) is bool
        pipeline_is_bool = type(pipeline_val) is bool

        # Record warnings for non-boolean types when provided
        if split_val is not None and not split_is_bool:
            warnings.append(
                f"Non-boolean value for 'split_before_generation': {split_val!r} ({type(split_val).__name__}). "
                "Explicit boolean True/False is required for verified provenance evidence."
            )
        if exposed_val is not None and not exposed_is_bool:
            warnings.append(
                f"Non-boolean value for 'generator_exposed_to_test_set': {exposed_val!r} ({type(exposed_val).__name__}). "
                "Explicit boolean True/False is required for verified provenance evidence."
            )
        if pipeline_val is not None and not pipeline_is_bool:
            warnings.append(
                f"Non-boolean value for 'pipeline_documented': {pipeline_val!r} ({type(pipeline_val).__name__}). "
                "Explicit boolean True/False is required for verified provenance evidence."
            )

        if pipeline_is_bool and pipeline_val is True:
            generator_pipeline_documented = True

        # Check for exposure violations or contradictions
        if exposed_is_bool and exposed_val is True and split_is_bool and split_val is True:
            # Contradiction: claimed split before generation, but also flagged as exposed
            generator_split_isolated = False
            warnings.append(
                "Contradictory provenance metadata: Metadata declared split_before_generation=True "
                "but also generator_exposed_to_test_set=True. Treating as unisolated."
            )
        elif (exposed_is_bool and exposed_val is True) or (split_is_bool and split_val is False):
            # Known test-set exposure
            generator_split_isolated = False
        elif split_is_bool and split_val is True and exposed_is_bool and exposed_val is False:
            # Explicit, verified isolation established: split occurred before generation AND no test-set exposure
            generator_split_isolated = True
        else:
            # Incomplete, missing, null, non-boolean, or ambiguous metadata
            generator_split_isolated = None
            if split_is_bool and split_val is True and not exposed_is_bool:
                warnings.append(
                    "Incomplete provenance: 'split_before_generation' is True, but 'generator_exposed_to_test_set' "
                    "is missing, null, or not boolean. Test-set isolation cannot be verified without explicit "
                    "generator_exposed_to_test_set=False."
                )
            elif exposed_is_bool and exposed_val is False and not split_is_bool:
                warnings.append(
                    "Incomplete provenance: 'generator_exposed_to_test_set' is False, but 'split_before_generation' "
                    "is missing, null, or not boolean. Test-set isolation cannot be verified without explicit "
                    "split_before_generation=True."
                )

    # 3. Determine Rigorous Provenance Status
    if exact_count > 0:
        # Physical record leakage detected
        status = ProvenanceStatus.FAILED
        if generator_split_isolated is True:
            warnings.append(
                "Contradiction: Metadata declared generator was isolated from test set, "
                f"yet {exact_count} identical records were discovered in the held-out real test set."
            )
        warnings.append(
            f"Detected {exact_count} exact row signature matches ({overlap_ratio:.2%}) "
            "between synthetic training data and the held-out real test set across common features."
        )
        details = (
            f"Isolation failure: {exact_count} identical records found in the held-out "
            f"real test set ({len(df_real_test)} rows checked across {len(cols)} columns)."
        )
        limitation_note = (
            "Direct record duplication between synthetic training data and held-out test set "
            "invalidates strict experimental independence."
        )

    elif generator_split_isolated is False:
        # Generator was trained on the full real dataset including test records
        status = ProvenanceStatus.FAILED
        warnings.append(
            "CRITICAL: Synthetic generator was trained on the complete real dataset, "
            "including records subsequently assigned to the held-out real test set."
        )
        details = (
            "Known test-set exposure: Synthetic generator was fitted on the full dataset "
            "prior to test partitioning. Test-set distributions were exposed during generation."
        )
        limitation_note = (
            "Serious limitation: The synthetic generator was exposed to the entire real dataset, "
            "including records assigned to the held-out test partition. Exact duplicate checks "
            "cannot rule out generator exposure, nearest-neighbor memorization, or distribution encoding."
        )

    elif generator_split_isolated is True and generator_pipeline_documented is True and exact_count == 0:
        # Full verified isolation: split=True, exposed=False, pipeline=True, overlap=0
        status = ProvenanceStatus.PASSED
        details = (
            f"Verified test-set isolation: Generator fitted strictly on training partition "
            f"(split_before_generation=True, generator_exposed_to_test_set=False); "
            f"pipeline documented; 0 exact record overlaps out of {len(df_real_test)} test records audited."
        )

    elif generator_split_isolated is True and not generator_pipeline_documented:
        # Split was done and unexposed, but pipeline documentation is incomplete
        status = ProvenanceStatus.REVIEW_REQUIRED
        warnings.append(
            "Generator was reported as isolated, but generator preprocessing pipeline is not fully documented."
        )
        details = (
            "Partial isolation evidence: Split-before-generation declared and unexposed, but generator "
            "training records and preprocessing details are undocumented."
        )
        limitation_note = (
            "Generator pipeline undocumented. While declared isolated, full validation requires "
            "auditing preprocessing and hyperparameter conditioning."
        )

    else:
        # Provenance unknown, incomplete, non-boolean, or metadata absent
        status = ProvenanceStatus.REVIEW_REQUIRED
        if not warnings:
            warnings.append(
                "Synthetic data provenance is unknown or unverified. No upstream generation metadata supplied."
            )
        details = (
            f"Provenance unknown or incomplete: 0 exact record overlaps found, but generator training history "
            f"is unverified or missing required evidence. Cannot certify whether test records were exposed during generation."
        )
        limitation_note = (
            "Provenance unknown or incomplete: The evaluation proceeded because inputs were technically valid, "
            "but this evaluation cannot be characterized as fully leakage-validated without complete generator lineage records "
            "(split_before_generation=True, generator_exposed_to_test_set=False, pipeline_documented=True)."
        )


    return ProvenanceCheckResult(
        status=status,
        exact_record_overlap_count=exact_count,
        exact_overlap_ratio=overlap_ratio,
        generator_split_isolated=generator_split_isolated,
        generator_pipeline_documented=generator_pipeline_documented,
        leakage_risk_detected=(exact_count > 0 or generator_split_isolated is False),
        details=details,
        limitation_note=limitation_note,
        warnings=warnings
    )

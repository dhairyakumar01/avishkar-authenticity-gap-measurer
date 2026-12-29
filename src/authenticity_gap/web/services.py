"""
Backend business logic, in-memory multi-session data caching, and custom audit execution
for the Avishkar Web Application.
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import threading
import uuid
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from authenticity_gap.data_preparation import (
    CompatibilityReport,
    check_dataset_compatibility,
    load_dataset,
    profile_dataset,
    validate_dataset_compatibility,
)
from authenticity_gap.global_fidelity import evaluate_global_fidelity
from authenticity_gap.local_gap import (
    evaluate_local_gaps,
    extract_local_reality_coverage_findings,
    fit_discretization_schema,
    mine_candidate_subgroups,
)
from authenticity_gap.web import validation_service
from authenticity_gap.web.json_utils import clean_df_preview, sanitize_for_json

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
DATA_DIR = BASE_DIR / "data"
CONTROLLED_DIR = DATA_DIR / "controlled" / "local_gap_experiment"
PDAYS_DIR = DATA_DIR / "controlled" / "pdays_experiment"
DEFAULT_HISTORY_DIR = DATA_DIR / "history"
HISTORY_DIR = DEFAULT_HISTORY_DIR
_HISTORY_DIR_OVERRIDE: Optional[Path] = None


def get_history_dir() -> Path:
    """Return active audit history directory.

    Precedence:
    1. Explicit runtime override set via configure_history_dir(path)
    2. Direct assignment to module-level HISTORY_DIR (when changed from default)
    3. AVISHKAR_HISTORY_DIR environment variable
    4. DEFAULT_HISTORY_DIR (data/history)
    """
    if _HISTORY_DIR_OVERRIDE is not None:
        return _HISTORY_DIR_OVERRIDE
    if HISTORY_DIR != DEFAULT_HISTORY_DIR:
        return HISTORY_DIR
    env_override = os.environ.get("AVISHKAR_HISTORY_DIR", "").strip()
    if env_override:
        return Path(env_override)
    return DEFAULT_HISTORY_DIR


def configure_history_dir(history_dir: Optional[Path] = None) -> Path:
    """Configure the active audit history directory. Pass None to restore default behavior."""
    global HISTORY_DIR, _HISTORY_DIR_OVERRIDE
    if history_dir is None:
        _HISTORY_DIR_OVERRIDE = None
        HISTORY_DIR = DEFAULT_HISTORY_DIR
    else:
        resolved = Path(history_dir)
        _HISTORY_DIR_OVERRIDE = resolved
        HISTORY_DIR = resolved
    active = get_history_dir()
    if active == DEFAULT_HISTORY_DIR or _HISTORY_DIR_OVERRIDE is not None or os.environ.get("AVISHKAR_HISTORY_DIR", "").strip():
        active.mkdir(parents=True, exist_ok=True)
    return active


if not os.environ.get("AVISHKAR_HISTORY_DIR", "").strip():
    DEFAULT_HISTORY_DIR.mkdir(parents=True, exist_ok=True)

# Dynamic upload & memory admission limits (configurable via env vars; Free Tier safe defaults)
def get_max_upload_bytes() -> int:
    try:
        mb = max(1, int(os.environ.get("AVISHKAR_MAX_UPLOAD_MB", "15")))
    except ValueError:
        mb = 15
    return mb * 1024 * 1024


def get_max_total_upload_bytes() -> int:
    per_file_mb = get_max_upload_bytes() // (1024 * 1024)
    try:
        mb = max(per_file_mb, int(os.environ.get("AVISHKAR_MAX_TOTAL_UPLOAD_MB", "24")))
    except ValueError:
        mb = max(per_file_mb, 24)
    return mb * 1024 * 1024


def get_max_estimated_ram_bytes() -> int:
    try:
        mb = max(32, int(os.environ.get("AVISHKAR_MAX_ESTIMATED_RAM_MB", "180")))
    except ValueError:
        mb = 180
    return mb * 1024 * 1024


def get_max_loaded_sessions() -> int:
    try:
        return max(1, int(os.environ.get("AVISHKAR_MAX_LOADED_SESSIONS", "2")))
    except ValueError:
        return 2


def _estimate_df_ram_bytes(df: Optional[pd.DataFrame]) -> int:
    if df is None:
        return 0
    try:
        return int(df.memory_usage(deep=True).sum())
    except Exception:
        return int(df.shape[0] * max(1, df.shape[1]) * 16)


def _has_persisted_files(session_id: str) -> bool:
    sess_dir = _resolve_session_dir(session_id)
    if sess_dir is None:
        return False
    return (sess_dir / "session.json").exists() and (sess_dir / "real.csv").exists() and (sess_dir / "synth.csv").exists()


def _evict_lru_session_dataframes(protect_ids: Optional[set] = None) -> List[str]:
    """Thread-safe eviction of ONLY in-memory DataFrames from LRU non-active, non-running,
    non-pinned, disk-persisted sessions.

    Never deletes session metadata or disk files, and never evicts `benchmark`, the active session,
    any `RUNNING` session, any pinned in-flight session, or any ID in `protect_ids`.
    NOTE: This bounds RAM usage only — it does NOT provide persistence across ephemeral container restarts.
    """
    import gc as _gc

    max_loaded = get_max_loaded_sessions()
    evicted: List[str] = []

    with _SESSION_LOCK:
        protected = set(protect_ids or set())
        protected.add("benchmark")
        active = get_active_session_id()
        if active:
            protected.add(active)
        for psid, count in _SESSION_PINS.items():
            if count > 0:
                protected.add(psid)

        loaded_custom = []
        for sid, s in list(_AUDIT_SESSIONS.items()):
            if s.get("type") == "benchmark":
                continue
            has_df = any(s.get(k) is not None for k in ("real_df", "synth_df", "harmonized_real_df", "harmonized_synth_df"))
            if has_df:
                loaded_custom.append((float(s.get("_last_accessed") or 0.0), sid))

        if len(loaded_custom) <= max_loaded:
            return []

        loaded_custom.sort(key=lambda pair: pair[0])  # oldest first
        remaining = len(loaded_custom)
        for _ts, sid in loaded_custom:
            if remaining <= max_loaded:
                break
            if sid in protected:
                continue
            s = _AUDIT_SESSIONS.get(sid)
            if not s or str(s.get("lifecycle_state") or "").upper() == "RUNNING":
                continue
            if not _has_persisted_files(sid):
                continue
            s["real_row_count"] = len(s["real_df"]) if s.get("real_df") is not None else s.get("real_row_count")
            s["synth_row_count"] = len(s["synth_df"]) if s.get("synth_df") is not None else s.get("synth_row_count")
            s["real_df"] = None
            s["synth_df"] = None
            s["harmonized_real_df"] = None
            s["harmonized_synth_df"] = None
            s.pop("_cached_flattened_local_gaps", None)
            s["_evicted_from_ram"] = True
            evicted.append(sid)
            remaining -= 1

    # Run GC outside the lock so concurrent threads are not blocked
    if evicted:
        _gc.collect()
    return evicted


# Backward-compatible constant alias reflecting default 15 MB Free Tier cap
MAX_UPLOAD_SIZE_BYTES = get_max_upload_bytes()

# Session store: session_id -> AuditSession dictionary
_AUDIT_SESSIONS: Dict[str, Dict[str, Any]] = {}
_ACTIVE_SESSION_ID: Optional[str] = None
_SESSION_LOCK = threading.RLock()
_SESSION_PINS: Dict[str, int] = {}
_RELOAD_LOCKS: Dict[str, threading.Lock] = {}


def _acquire_pin(sid: str) -> None:
    with _SESSION_LOCK:
        _SESSION_PINS[sid] = _SESSION_PINS.get(sid, 0) + 1


def _release_pin(sid: str) -> None:
    with _SESSION_LOCK:
        rem = _SESSION_PINS.get(sid, 1) - 1
        if rem <= 0:
            _SESSION_PINS.pop(sid, None)
        else:
            _SESSION_PINS[sid] = rem


def _get_reload_lock(sid: str) -> threading.Lock:
    with _SESSION_LOCK:
        lk = _RELOAD_LOCKS.get(sid)
        if lk is None:
            lk = threading.Lock()
            _RELOAD_LOCKS[sid] = lk
        return lk


@contextmanager
def pin_session(session_id: Optional[str]):
    """Pin a session in RAM for the duration of an in-flight request (exception-safe)."""
    if not session_id:
        yield
        return
    sid = str(session_id).strip()
    _acquire_pin(sid)
    try:
        yield
    finally:
        _release_pin(sid)


def _apply_sentinel_tokens_only(
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    sentinel_tokens: Optional[List[str]],
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Return working copies with only sentinel_tokens replaced by NaN (preserves column names & dtypes).

    Used for validation so Case 14 reflects resolved sentinel state without double-applying
    column_mapping, excluded_columns, or type_conversions before validation checks run.
    """
    clean_tokens = [str(t).strip().lower() for t in (sentinel_tokens or []) if str(t).strip()]
    if not clean_tokens:
        return real_df, synth_df
    token_set = set(clean_tokens)
    real_w = real_df.copy()
    synth_w = synth_df.copy()
    for df_w in (real_w, synth_w):
        for col in df_w.columns:
            s = df_w[col]
            if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
                continue
            mask = s.notna() & s.astype(str).str.strip().str.lower().isin(token_set)
            if mask.any():
                df_w.loc[mask, col] = np.nan
    return real_w, synth_w


def _evaluate_session_validation(
    session: Dict[str, Any],
    target_column: Optional[str] = None,
    real_profile: Optional[Any] = None,
    synth_profile: Optional[Any] = None,
) -> Dict[str, Any]:
    """Evaluate 15-case validation consistently respecting opt-in sentinel_tokens without mutating raw DataFrames."""
    val_real, val_synth = _apply_sentinel_tokens_only(
        session["real_df"],
        session["synth_df"],
        session.get("sentinel_tokens"),
    )
    eff_target = target_column if target_column is not None else (session.get("config") or {}).get("target_column")
    return validation_service.evaluate_dataset_validation(
        session_id=session["id"],
        real_df=val_real,
        synth_df=val_synth,
        dataset_version=session.get("dataset_version", 1),
        domain=session.get("domain", "General"),
        source_info=session.get("source_info"),
        column_mapping=session.get("column_mapping"),
        excluded_columns=session.get("excluded_columns"),
        type_conversions=session.get("type_conversions"),
        reference_metadata=session.get("reference_metadata"),
        target_column=eff_target,
        real_profile=real_profile,
        synth_profile=synth_profile,
    )


def _build_resolved_details(
    session: Dict[str, Any],
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    real_prof: Any,
    synth_prof: Any,
) -> Dict[str, Any]:
    """Build API payload details returned after resolve_sentinels / resolve_header_row without scratch session state."""
    return {
        "sentinel_tokens": list(session.get("sentinel_tokens", [])),
        "schema_comparison": list(session.get("schema_comparison", [])),
        "real_profile": _format_profile_dict(real_df, real_prof),
        "synth_profile": _format_profile_dict(synth_df, synth_prof),
        "real_meta": {
            "filename": session.get("real_filename", "real.csv"),
            "rows": len(real_df),
            "columns": len(real_df.columns),
            "explicit_nulls": sum(real_prof.explicit_missing_value_counts.values()),
            "duplicates": real_prof.duplicate_row_count,
        },
        "synth_meta": {
            "filename": session.get("synth_filename", "synth.csv"),
            "rows": len(synth_df),
            "columns": len(synth_df.columns),
            "explicit_nulls": sum(synth_prof.explicit_missing_value_counts.values()),
            "duplicates": synth_prof.duplicate_row_count,
        },
        "real_preview": clean_df_preview(real_df, 5),
        "synth_preview": clean_df_preview(synth_df, 5),
    }


def _build_schema_comparison(real_df: pd.DataFrame, synth_df: pd.DataFrame) -> List[Dict[str, Any]]:
    """Build unified dtype-family-aware schema comparison rows for the Step 3 UI table."""
    from authenticity_gap.data_preparation import _classify_type_family

    rows: List[Dict[str, Any]] = []
    all_cols = sorted(list(set(real_df.columns).union(set(synth_df.columns))))
    for col in all_cols:
        in_real = col in real_df.columns
        in_synth = col in synth_df.columns
        r_type = str(real_df[col].dtype) if in_real else "—"
        s_type = str(synth_df[col].dtype) if in_synth else "—"
        if in_real and in_synth:
            if r_type == s_type:
                status = "MATCH"
                norm_status = "match"
            elif _classify_type_family(real_df[col].dtype) == _classify_type_family(synth_df[col].dtype):
                status = "MATCH"
                norm_status = "numeric_compatible" if _classify_type_family(real_df[col].dtype) == "numeric" else "match"
            else:
                status = "MISMATCH"
                norm_status = "type_mismatch"
        elif in_real:
            status = "MISMATCH"
            norm_status = "missing_in_synth"
        else:
            status = "MISMATCH"
            norm_status = "extra_in_synth"

        rows.append({
            "column": col,
            "real_column": col if in_real else "—",
            "real_type": r_type,
            "synth_type": s_type,
            "synthetic_type": s_type,
            "status": status,
            "norm_status": norm_status,
        })
    return rows


def _format_profile_dict(df: pd.DataFrame, prof: Any) -> Dict[str, Any]:
    """Serialize a DatasetProfile into the canonical API dictionary expected by the UI."""
    exp_nulls = sum(prof.explicit_missing_value_counts.values())
    return {
        "row_count": len(df),
        "rows": len(df),
        "column_count": len(df.columns),
        "columns": len(df.columns),
        "total_missing_cells": exp_nulls,
        "explicit_nulls": exp_nulls,
        "columns_with_missing": [c for c, v in prof.explicit_missing_value_counts.items() if v > 0],
        "suspected_sentinel_cells": prof.total_suspected_sentinel_cells,
        "suspected_sentinel_counts": prof.suspected_sentinel_missing_counts,
        "duplicate_row_count": prof.duplicate_row_count,
        "duplicate_rows": prof.duplicate_row_count,
        "duplicates": prof.duplicate_row_count,
        "inferred_types": prof.inferred_data_types,
    }


def _prune_stale_transforms(session: Dict[str, Any]) -> None:
    """Drop mappings/exclusions/conversions referencing columns that no longer exist after schema replacement."""
    r_cols = set(session["real_df"].columns) if session.get("real_df") is not None else set()
    s_cols = set(session["synth_df"].columns) if session.get("synth_df") is not None else set()
    if session.get("column_mapping"):
        session["column_mapping"] = {
            src: tgt for src, tgt in session["column_mapping"].items()
            if src in s_cols and tgt in r_cols
        }
    if session.get("excluded_columns"):
        session["excluded_columns"] = [c for c in session["excluded_columns"] if c in r_cols or c in s_cols]
    if session.get("type_conversions"):
        session["type_conversions"] = {c: t for c, t in session["type_conversions"].items() if c in s_cols}


def init_benchmark_session() -> None:
    """Initialize the canonical reference Bank Marketing benchmark session."""
    global _AUDIT_SESSIONS
    if "benchmark" in _AUDIT_SESSIONS:
        return

    train_p = DATA_DIR / "processed/real_train.csv"
    holdout_p = DATA_DIR / "processed/real_holdout.csv"
    synth_p = DATA_DIR / "processed/synthetic.csv"

    train_df = pd.read_csv(train_p, sep=";") if train_p.exists() else None
    holdout_df = pd.read_csv(holdout_p, sep=";") if holdout_p.exists() else None
    synth_df = pd.read_csv(synth_p, sep=";") if synth_p.exists() else None

    # Load pre-computed reports
    primary_rep = None
    rep_p = CONTROLLED_DIR / "local_gap_primary_report.json"
    if rep_p.exists():
        with open(rep_p, "r", encoding="utf-8") as f:
            primary_rep = json.load(f)

    knockouts = None
    ko_p = CONTROLLED_DIR / "controlled_knockout_results.json"
    if ko_p.exists():
        with open(ko_p, "r", encoding="utf-8") as f:
            knockouts = json.load(f)

    utility = None
    ut_p = CONTROLLED_DIR / "utility_results.json"
    if ut_p.exists():
        with open(ut_p, "r", encoding="utf-8") as f:
            utility = json.load(f)

    val_report = validation_service.evaluate_dataset_validation(
        session_id="benchmark",
        real_df=holdout_df,
        synth_df=synth_df,
        dataset_version=1,
        domain="Banking",
        source_info={
            "source": "UCI Bank Marketing (Direct Ingestion)",
            "repository": "Canonical Reference Holdout (N=9,043)",
        },
        target_column="y",
    )

    _AUDIT_SESSIONS["benchmark"] = {
        "id": "benchmark",
        "name": "Bank Marketing Benchmark (Reference)",
        "domain": "Banking",
        "type": "benchmark",
        "status": "completed",
        "lifecycle_state": "COMPLETED",
        "created_at": "2026-10-24T16:00:00",
        "real_df": holdout_df,  # Holdout acts as reference evaluation dataset
        "train_df": train_df,
        "synth_df": synth_df,
        "real_filename": "real_holdout.csv",
        "synth_filename": "synthetic.csv",
        "source_info": {
            "source": "UCI Bank Marketing (Direct Ingestion)",
            "repository": "Canonical Reference Holdout (N=9,043)",
        },
        "is_holdout_established": True,
        "dataset_version": 1,
        "column_mapping": {},
        "excluded_columns": [],
        "validation_report": val_report,
        "primary_report": primary_rep,
        "knockout_results": knockouts,
        "utility_results": utility,
        "global_fidelity_cache": None,
        "config": {
            "max_dimension": 2,
            "min_support": 10,
            "equivalence_delta": 0.015,
            "target_column": "y",
        },
    }


def _is_valid_session_id(session_id: Optional[str]) -> bool:
    """Validate session_id to prevent path traversal outside the history directory."""
    if not session_id or not isinstance(session_id, str):
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+", session_id))


def _resolve_session_dir(session_id: str) -> Optional[Path]:
    """Safely resolve a session directory inside the configured history directory."""
    if not _is_valid_session_id(session_id):
        return None
    hist_root = get_history_dir().resolve()
    candidate = (hist_root / session_id).resolve()
    try:
        candidate.relative_to(hist_root)
    except ValueError:
        return None
    if candidate == hist_root:
        return None
    return candidate


def _invalidate_session_outputs(session: Dict[str, Any]) -> None:
    """Clear all derived analytical outputs/caches when inputs or harmonization change."""
    had_outputs = any(
        session.get(k) is not None
        for k in (
            "primary_report",
            "global_fidelity_cache",
            "local_reality_coverage_cache",
            "gap_quantification_cache",
            "utility_results",
        )
    )
    session["primary_report"] = None
    session["global_fidelity_cache"] = None
    session["local_reality_coverage_cache"] = None
    session["gap_quantification_cache"] = None
    session["utility_results"] = None
    session.pop("_cached_flattened_local_gaps", None)
    if had_outputs or session.get("lifecycle_state") == "COMPLETED":
        session["lifecycle_state"] = "VALIDATED"
        session["status"] = "validated"


def _merge_column_mapping(existing: Optional[Dict[str, str]], incoming: Dict[str, str]) -> Dict[str, str]:
    """Merge column mappings, replacing any prior source key pointing to the same target column."""
    merged = dict(existing or {})
    new_targets = set(incoming.values())
    for src, tgt in list(merged.items()):
        if tgt in new_targets and src not in incoming:
            del merged[src]
    merged.update(incoming)
    return merged


def _resolve_confirmation_df(
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    rep: Optional[Dict[str, Any]],
) -> Tuple[Optional[pd.DataFrame], Optional[Dict[str, Any]]]:
    """Reconstruct the confirmation partition for cache-miss M2/M3 recomputation.

    Never silently falls back to full real_df when a report claims an independent
    discovery/confirmation split.
    """
    if not isinstance(rep, dict):
        return real_df, None

    is_conf = (
        bool(rep.get("is_independent_confirmation"))
        or rep.get("evaluation_mode") == "split_discovery_confirmation"
    )
    if not is_conf:
        return real_df, None

    random_state = rep.get("split_random_state")
    if random_state is None:
        return None, {
            "error": True,
            "has_active_audit": False,
            "status": "confirmation_unavailable",
            "message": (
                "Cannot reconstruct independent confirmation partition: missing split_random_state. "
                "Please re-run the audit instead of falling back to full real data."
            ),
        }

    aligned_cols = [c for c in real_df.columns if c in synth_df.columns]
    real_aligned = real_df[aligned_cols] if aligned_cols else real_df

    disc_n = rep.get("discovery_row_count")
    conf_n = rep.get("confirmation_row_count")
    if disc_n is not None and conf_n is not None and len(real_aligned) != int(disc_n) + int(conf_n):
        return None, {
            "error": True,
            "has_active_audit": False,
            "status": "confirmation_unavailable",
            "message": (
                f"Cannot reconstruct independent confirmation partition: real dataset row count "
                f"({len(real_aligned)}) does not match recorded split ({int(disc_n)} + {int(conf_n)}). "
                "Please re-run the audit."
            ),
        }

    from sklearn.model_selection import train_test_split
    strat_name = rep.get("split_stratify_column")
    strat_col = (
        real_aligned[strat_name]
        if (
            strat_name
            and strat_name in real_aligned.columns
            and real_aligned[strat_name].notna().all()
            and real_aligned[strat_name].value_counts().min() >= 2
        )
        else None
    )
    test_size = rep.get("split_test_size") or 0.5
    _, real_confirm = train_test_split(
        real_aligned,
        test_size=test_size,
        random_state=int(random_state),
        stratify=strat_col,
    )

    if conf_n is not None and len(real_confirm) != int(conf_n):
        return None, {
            "error": True,
            "has_active_audit": False,
            "status": "confirmation_unavailable",
            "message": (
                f"Reconstructed confirmation partition size ({len(real_confirm)}) does not match "
                f"recorded confirmation_row_count ({int(conf_n)}). Please re-run the audit."
            ),
        }
    return real_confirm, None


def persist_audit_session(session_id: str, overwrite_csvs: bool = False) -> None:
    """Safely persist custom audit session metadata, dataframes, and full reports to disk."""
    if session_id not in _AUDIT_SESSIONS:
        return
    session = _AUDIT_SESSIONS[session_id]
    if session.get("type") == "benchmark":
        return

    sess_dir = _resolve_session_dir(session_id)
    if sess_dir is None:
        return
    try:
        sess_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Warning: failed to create session directory for {session_id}: {e}")
        return

    real_path = sess_dir / "real.csv"
    if session.get("real_df") is not None and (overwrite_csvs or not real_path.exists()):
        try:
            session["real_df"].to_csv(real_path, sep=";", index=False)
        except Exception as e:
            print(f"Warning: failed to persist real_df for {session_id}: {e}")
    if real_path.exists():
        session["real_csv_path"] = str(real_path)

    synth_path = sess_dir / "synth.csv"
    if session.get("synth_df") is not None and (overwrite_csvs or not synth_path.exists()):
        try:
            session["synth_df"].to_csv(synth_path, sep=";", index=False)
        except Exception as e:
            print(f"Warning: failed to persist synth_df for {session_id}: {e}")
    if synth_path.exists():
        session["synth_csv_path"] = str(synth_path)

    harm_real_path = sess_dir / "harmonized_real.csv"
    if session.get("harmonized_real_df") is not None and (overwrite_csvs or not harm_real_path.exists()):
        try:
            session["harmonized_real_df"].to_csv(harm_real_path, sep=";", index=False)
        except Exception as e:
            print(f"Warning: failed to persist harmonized_real_df for {session_id}: {e}")
    if harm_real_path.exists():
        session["harmonized_real_csv_path"] = str(harm_real_path)

    harm_synth_path = sess_dir / "harmonized_synth.csv"
    if session.get("harmonized_synth_df") is not None and (overwrite_csvs or not harm_synth_path.exists()):
        try:
            session["harmonized_synth_df"].to_csv(harm_synth_path, sep=";", index=False)
        except Exception as e:
            print(f"Warning: failed to persist harmonized_synth_df for {session_id}: {e}")
    if harm_synth_path.exists():
        session["harmonized_synth_csv_path"] = str(harm_synth_path)

    serializable_data = {
        "id": session.get("id"),
        "name": session.get("name"),
        "domain": session.get("domain", "General"),
        "type": "custom",
        "status": session.get("status", "pending"),
        "lifecycle_state": session.get("lifecycle_state", "EMPTY"),
        "created_at": session.get("created_at"),
        "real_filename": session.get("real_filename"),
        "synth_filename": session.get("synth_filename"),
        "source_info": session.get("source_info"),
        "reference_metadata": session.get("reference_metadata", {}),
        "is_holdout_established": session.get("is_holdout_established", False),
        "dataset_version": session.get("dataset_version", 1),
        "column_mapping": session.get("column_mapping", {}),
        "excluded_columns": session.get("excluded_columns", []),
        "type_conversions": session.get("type_conversions", {}),
        "sentinel_tokens": session.get("sentinel_tokens", []),
        "real_row_count": len(session["real_df"]) if session.get("real_df") is not None else int(session.get("real_row_count") or 0),
        "synth_row_count": len(session["synth_df"]) if session.get("synth_df") is not None else int(session.get("synth_row_count") or 0),
        "transformation_audit_log": session.get("transformation_audit_log", []),
        "validation_report": session.get("validation_report"),
        "schema_comparison": session.get("schema_comparison", []),
        "config": session.get("config", {}),
        "primary_report": session.get("primary_report"),
        "global_fidelity_cache": session.get("global_fidelity_cache"),
        "local_reality_coverage_cache": session.get("local_reality_coverage_cache"),
        "gap_quantification_cache": session.get("gap_quantification_cache"),
        "utility_results": session.get("utility_results"),
        "duration_seconds": session.get("duration_seconds"),
        "error_message": session.get("error_message"),
    }

    try:
        with open(sess_dir / "session.json", "w", encoding="utf-8") as f:
            json.dump(sanitize_for_json(serializable_data), f, separators=(',', ':'), allow_nan=False)
    except Exception as e:
        print(f"Warning: failed to write session.json for {session_id}: {e}")


def _load_single_session_from_disk(item: Path) -> Optional[str]:
    session_file = item / "session.json"
    if not session_file.exists():
        return None
    try:
        with open(session_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        sid = data.get("id")
        if not sid or not _is_valid_session_id(sid) or sid in _AUDIT_SESSIONS:
            return sid if (sid and _is_valid_session_id(sid)) else None

        real_csv = item / "real.csv"
        synth_csv = item / "synth.csv"
        harm_real_csv = item / "harmonized_real.csv"
        harm_synth_csv = item / "harmonized_synth.csv"

        _AUDIT_SESSIONS[sid] = {
            "id": sid,
            "name": data.get("name", sid),
            "domain": data.get("domain", "General"),
            "type": "custom",
            "status": data.get("status", "completed"),
            "lifecycle_state": data.get("lifecycle_state", "COMPLETED"),
            "created_at": data.get("created_at"),
            "real_csv_path": str(real_csv) if real_csv.exists() else None,
            "synth_csv_path": str(synth_csv) if synth_csv.exists() else None,
            "harmonized_real_csv_path": str(harm_real_csv) if harm_real_csv.exists() else None,
            "harmonized_synth_csv_path": str(harm_synth_csv) if harm_synth_csv.exists() else None,
            "real_df": None,
            "synth_df": None,
            "harmonized_real_df": None,
            "harmonized_synth_df": None,
            "real_filename": data.get("real_filename", "real.csv"),
            "synth_filename": data.get("synth_filename", "synth.csv"),
            "source_info": data.get("source_info"),
            "is_holdout_established": data.get("is_holdout_established", False),
            "dataset_version": data.get("dataset_version", 1),
            "column_mapping": data.get("column_mapping", {}),
            "excluded_columns": data.get("excluded_columns", []),
            "type_conversions": data.get("type_conversions", {}),
            "sentinel_tokens": data.get("sentinel_tokens", []),
            "real_row_count": data.get("real_row_count"),
            "synth_row_count": data.get("synth_row_count"),
            "validation_report": data.get("validation_report"),
            "real_profile": data.get("real_profile"),
            "synth_profile": data.get("synth_profile"),
            "compatibility": data.get("compatibility"),
            "schema_comparison": data.get("schema_comparison") or [],
            "primary_report": data.get("primary_report"),
            "global_fidelity_cache": data.get("global_fidelity_cache"),
            "local_reality_coverage_cache": data.get("local_reality_coverage_cache"),
            "gap_quantification_cache": data.get("gap_quantification_cache"),
            "utility_results": data.get("utility_results"),
            "duration_seconds": data.get("duration_seconds"),
            "error_message": data.get("error_message"),
            "config": data.get("config", {}),
        }
        return sid
    except Exception as e:
        print(f"Warning: could not restore persisted session from {item}: {e}")
        return None


def load_persisted_audit_sessions(max_recent: int = 3) -> None:
    """Load the most recent completed or validated custom audit sessions from disk."""
    global _AUDIT_SESSIONS
    history_dir = get_history_dir()
    if not history_dir.exists():
        return

    session_dirs = [p for p in history_dir.iterdir() if p.is_dir() and (p / "session.json").exists()]
    session_dirs.sort(key=lambda p: (p / "session.json").stat().st_mtime, reverse=True)

    for item in session_dirs[:max_recent]:
        _load_single_session_from_disk(item)


# Initialize benchmark session and load persisted history
init_benchmark_session()
load_persisted_audit_sessions()


def get_active_session_id() -> Optional[str]:
    """Return ID of currently active audit session, or None if in clean initial state."""
    global _ACTIVE_SESSION_ID
    if _ACTIVE_SESSION_ID is not None and _ACTIVE_SESSION_ID not in _AUDIT_SESSIONS:
        _ACTIVE_SESSION_ID = None
    return _ACTIVE_SESSION_ID


def set_active_session_id(session_id: Optional[str]) -> bool:
    """Set the active audit session. Passing None, empty, or 'none' clears active session."""
    global _ACTIVE_SESSION_ID
    if session_id is None or str(session_id).strip().lower() in ["", "none", "null", "reset", "clear"]:
        _ACTIVE_SESSION_ID = None
        return True
    if session_id in _AUDIT_SESSIONS:
        _ACTIVE_SESSION_ID = session_id
        return True
    return False


def _extract_report_kpis(rep: Dict[str, Any]) -> Dict[str, int]:
    """Compute consistent formal inferential and descriptive KPIs from a Module 2-3 report."""
    sum_tbl = rep.get("summary_table")
    subgroups = rep.get("subgroup_results", []) or []

    def _cnt(key: str) -> int:
        if sum_tbl and key in sum_tbl:
            return int(sum_tbl.get(key) or 0)
        return sum(1 for sub in subgroups if sub.get("status") == key)

    missing_v = _cnt("statistically_supported_missing")
    under_v = _cnt("statistically_supported_underrepresented")
    over_v = _cnt("statistically_supported_overrepresented")
    novel_v = _cnt("statistically_supported_novel")
    div_v = _cnt("statistically_supported_divergence")
    equiv_v = _cnt("statistically_supported_equivalence")
    indet_v = _cnt("indeterminate_evidence")
    unsup_v = (
        int(sum_tbl.get("unsupported_sample_size") or 0)
        if sum_tbl and "unsupported_sample_size" in sum_tbl
        else sum(1 for sub in subgroups if "unsupported" in str(sub.get("status") or ""))
    )
    desc_gap_v = _cnt("descriptive_gap_unconfirmed")
    desc_miss_unconf_v = _cnt("descriptively_missing_unconfirmed")
    desc_miss_low_v = _cnt("descriptively_missing_low_support")
    desc_novel_low_v = _cnt("descriptively_novel_low_support")
    desc_unconf_total = desc_gap_v + desc_miss_unconf_v + desc_miss_low_v + desc_novel_low_v
    desc_only_v = _cnt("descriptive_reporting_only")
    confirmed_defects_v = missing_v + under_v + over_v + novel_v + div_v
    total_v = int(rep.get("total_candidates_mined") or len(subgroups))

    return {
        "missing": missing_v,
        "underrepresented": under_v,
        "equivalent": equiv_v,
        "total": total_v,
        "missing_count": missing_v,
        "statistically_supported_missing": missing_v,
        "underrepresented_count": under_v,
        "statistically_supported_underrepresented": under_v,
        "overrepresented_count": over_v,
        "statistically_supported_overrepresented": over_v,
        "novel_count": novel_v,
        "statistically_supported_novel": novel_v,
        "divergence_count": div_v,
        "statistically_supported_divergence": div_v,
        "equivalence_count": equiv_v,
        "statistically_supported_equivalence": equiv_v,
        "indeterminate_count": indet_v,
        "unsupported_count": unsup_v,
        "descriptive_gap_unconfirmed": desc_gap_v,
        "descriptive_unconfirmed_count": desc_unconf_total,
        "descriptive_reporting_only": desc_only_v,
        "confirmed_defects_count": confirmed_defects_v,
        "total_candidates": total_v,
    }


def get_target_column_info(session_id: Optional[str], column: str) -> Dict[str, Any]:
    """Inspect a candidate Module 4 target column and report binary classes and positive-label requirement."""
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")
    col = str(column or "").strip()
    if not col:
        return {
            "column": "",
            "n_unique": 0,
            "is_binary": False,
            "classes": [],
            "needs_explicit_positive_label": False,
            "default_positive_label": None,
            "reason": "No target column selected.",
        }

    # Apply harmonization on demand so normalized sentinels (e.g. '?') are respected
    real_df = session.get("harmonized_real_df")
    if real_df is None:
        if session.get("real_df") is not None and session.get("synth_df") is not None:
            try:
                real_df, _ = apply_harmonization(session)
            except Exception:
                real_df = session.get("real_df")
        else:
            real_df = session.get("real_df")

    if real_df is None or col not in real_df.columns:
        return {
            "column": col,
            "n_unique": 0,
            "is_binary": False,
            "classes": [],
            "needs_explicit_positive_label": False,
            "default_positive_label": None,
            "reason": f"Column '{col}' not found in reference dataset.",
        }

    y_non_null = real_df[col].dropna()
    unique_vals = sorted(list(pd.Series(y_non_null).unique()), key=lambda x: str(x))
    n_unique = len(unique_vals)
    classes_preview = [str(v) for v in unique_vals[:20]]
    is_binary = n_unique == 2
    default_pos: Optional[str] = None
    needs_explicit = False
    reason: Optional[str] = None

    if is_binary:
        try:
            chosen, _note = _select_positive_label(y_non_null, explicit_label=None)
            default_pos = str(chosen)
            needs_explicit = False
        except ValueError as err:
            needs_explicit = True
            reason = str(err)
    elif n_unique < 2:
        reason = f"Column '{col}' has fewer than 2 non-null classes ({n_unique})."
    else:
        reason = f"Column '{col}' has {n_unique} distinct classes; Module 4 currently supports binary classification only."

    return {
        "column": col,
        "n_unique": n_unique,
        "is_binary": is_binary,
        "classes": classes_preview,
        "needs_explicit_positive_label": needs_explicit,
        "default_positive_label": default_pos,
        "reason": reason,
    }


def get_audit_sessions_list() -> List[Dict[str, Any]]:
    """Return catalog of available benchmark and custom audit sessions for History view."""
    sessions = []
    active_id = get_active_session_id()
    for sid, s in _AUDIT_SESSIONS.items():
        real_rows = (
            len(s["real_df"])
            if s.get("real_df") is not None
            else int(s.get("real_row_count") or 0)
        )
        synth_rows = (
            len(s["synth_df"])
            if s.get("synth_df") is not None
            else int(s.get("synth_row_count") or 0)
        )

        kpis = None
        if s.get("status") == "completed" and s.get("primary_report"):
            kpis = _extract_report_kpis(s["primary_report"])

        sessions.append({
            "id": sid,
            "session_id": sid,
            "name": s.get("name", sid),
            "domain": s.get("domain", "Banking" if s.get("type") == "benchmark" else "General"),
            "type": s.get("type", "custom"),
            "status": s.get("status", "pending"),
            "lifecycle_state": s.get("lifecycle_state", "COMPLETED" if s.get("type") == "benchmark" else "EMPTY"),
            "created_at": s.get("created_at"),
            "real_rows": real_rows,
            "synth_rows": synth_rows,
            "real_filename": s.get("real_filename", "Reference"),
            "synth_filename": s.get("synth_filename", "Synthetic"),
            "source_info": s.get("source_info"),
            "kpis": kpis,
            "is_active": sid == active_id,
            "is_holdout_established": s.get("is_holdout_established", False),
        })
    return sessions


def _read_csv_flexible(path_str: str) -> Optional[pd.DataFrame]:
    try:
        return pd.read_csv(path_str, sep=";")
    except Exception:
        try:
            return pd.read_csv(path_str)
        except Exception:
            return None


def get_session(session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Retrieve session by explicit ID, or fallback to active session.
    NEVER silently falls back to benchmark if no session is active.

    Locking contract (FIN-06):
    - Global `_SESSION_LOCK` is held only briefly for dictionary metadata reads/writes.
    - Disk CSV reads and `apply_harmonization` run outside `_SESSION_LOCK` under a
      per-session reload lock while the session is pinned against LRU eviction.
    - Loaded DataFrames are installed only into slots that are still `None`, so stale
      disk reads can never overwrite concurrent mutations.
    """
    if session_id is not None and str(session_id).strip() != "":
        sid = str(session_id).strip()
    else:
        sid = get_active_session_id()

    if not sid:
        return None

    import time as _t_acc

    # 1. Ensure metadata exists on disk -> memory and check if any reload is needed
    with _SESSION_LOCK:
        if sid not in _AUDIT_SESSIONS:
            sess_dir = _resolve_session_dir(sid)
            if sess_dir is not None and sess_dir.is_dir() and (sess_dir / "session.json").exists():
                _load_single_session_from_disk(sess_dir)

        if sid not in _AUDIT_SESSIONS:
            return None

        sess = _AUDIT_SESSIONS[sid]
        sess["_last_accessed"] = _t_acc.monotonic()
        need_reload = any(
            sess.get(df_k) is None and sess.get(path_k)
            for df_k, path_k in (
                ("real_df", "real_csv_path"),
                ("synth_df", "synth_csv_path"),
                ("harmonized_real_df", "harmonized_real_csv_path"),
                ("harmonized_synth_df", "harmonized_synth_csv_path"),
            )
        )
        need_harm = (
            (sess.get("harmonized_real_df") is None or sess.get("harmonized_synth_df") is None)
            and sess.get("real_df") is not None
            and sess.get("synth_df") is not None
        )
        need_schema = (
            not sess.get("schema_comparison")
            and sess.get("real_df") is not None
            and sess.get("synth_df") is not None
            and sess.get("type") != "benchmark"
        )

    # Fast path: everything already in RAM
    if not need_reload and not need_harm and not need_schema:
        _evict_lru_session_dataframes(protect_ids={sid})
        return sess

    # Slow path: pin session, serialize only THIS session's reload, perform I/O outside _SESSION_LOCK
    _acquire_pin(sid)
    try:
        _evict_lru_session_dataframes(protect_ids={sid})
        reload_lock = _get_reload_lock(sid)
        with reload_lock:
            # Re-check missing slots and snapshot paths under lock
            with _SESSION_LOCK:
                if sid not in _AUDIT_SESSIONS:
                    return None
                sess = _AUDIT_SESSIONS[sid]
                to_load = {
                    df_k: sess.get(path_k)
                    for df_k, path_k in (
                        ("real_df", "real_csv_path"),
                        ("synth_df", "synth_csv_path"),
                        ("harmonized_real_df", "harmonized_real_csv_path"),
                        ("harmonized_synth_df", "harmonized_synth_csv_path"),
                    )
                    if sess.get(df_k) is None and sess.get(path_k)
                }

            # Perform disk CSV I/O outside global _SESSION_LOCK
            loaded_dfs: Dict[str, pd.DataFrame] = {}
            for df_k, path_str in to_load.items():
                loaded = _read_csv_flexible(path_str)
                if loaded is not None:
                    loaded_dfs[df_k] = loaded

            # Install loaded DataFrames only if the slot is still None (never clobber concurrent mutations)
            with _SESSION_LOCK:
                if sid not in _AUDIT_SESSIONS:
                    return None
                sess = _AUDIT_SESSIONS[sid]
                for df_k, df_val in loaded_dfs.items():
                    if sess.get(df_k) is None:
                        sess[df_k] = df_val
                do_harm = (
                    (sess.get("harmonized_real_df") is None or sess.get("harmonized_synth_df") is None)
                    and sess.get("real_df") is not None
                    and sess.get("synth_df") is not None
                )
                r_ref = sess.get("real_df")
                s_ref = sess.get("synth_df")
                do_schema = (
                    not sess.get("schema_comparison")
                    and r_ref is not None
                    and s_ref is not None
                    and sess.get("type") != "benchmark"
                )
                sess_snapshot = dict(sess) if do_harm else None

            # Harmonize and rebuild schema_comparison outside global _SESSION_LOCK
            harm_pair = None
            if do_harm and sess_snapshot is not None:
                try:
                    harm_pair = apply_harmonization(sess_snapshot)
                except Exception as e:
                    print(f"Warning: automatic harmonization on get_session failed: {e}")

            rebuilt_schema = None
            if do_schema and r_ref is not None and s_ref is not None:
                try:
                    rebuilt_schema = _build_schema_comparison(r_ref, s_ref)
                except Exception:
                    rebuilt_schema = None

            with _SESSION_LOCK:
                if sid not in _AUDIT_SESSIONS:
                    return None
                sess = _AUDIT_SESSIONS[sid]
                if harm_pair is not None:
                    if sess.get("harmonized_real_df") is None:
                        sess["harmonized_real_df"] = harm_pair[0]
                    if sess.get("harmonized_synth_df") is None:
                        sess["harmonized_synth_df"] = harm_pair[1]
                if rebuilt_schema is not None and not sess.get("schema_comparison"):
                    sess["schema_comparison"] = rebuilt_schema
                sess["_last_accessed"] = _t_acc.monotonic()
                return sess
    finally:
        _release_pin(sid)



# ---------------------------------------------------------------------------
# Upload & Pre-Audit Ingestion Workflow
# ---------------------------------------------------------------------------

def _check_csv_duplicate_headers(file_bytes: bytes, delimiter: str, encoding: str) -> None:
    """Detect genuine duplicate non-empty column names in the raw CSV header row before Pandas auto-renames them.

    Skips empty/unnamed header fields (e.g. trailing 'a;b;;') and ignores single-field splits caused by
    a wrong candidate delimiter so delimiter fallback still works cleanly.
    """
    import csv as _csv

    buf = io.StringIO(file_bytes[:65536].decode(encoding, errors="replace"), newline="")
    try:
        reader = _csv.reader(buf, delimiter=delimiter)
        header = next(reader, None)
    except Exception:
        return
    if not header or len(header) <= 1:
        return
    seen: set = set()
    dups: List[str] = []
    for raw_col in header:
        col = raw_col.lstrip("\ufeff").strip()
        if not col:
            continue
        if col in seen and col not in dups:
            dups.append(col)
        seen.add(col)
    if dups:
        raise ValueError(
            f"Dataset contains duplicate column names: {dups}. "
            "Please rename or remove duplicate headers and re-upload."
        )


def parse_uploaded_file(
    file_bytes: bytes,
    filename: str,
    delimiter: Optional[str] = None,
    header_row: int = 0,
) -> pd.DataFrame:
    """
    Parse uploaded CSV or Excel file safely in memory.
    Validates size, format, duplicate column names, and encoding.
    """
    if len(file_bytes) == 0:
        raise ValueError("Uploaded file is empty (0 bytes).")

    max_bytes = get_max_upload_bytes()
    if len(file_bytes) > max_bytes:
        raise ValueError(f"File size exceeds maximum permitted limit ({max_bytes // (1024*1024)} MB).")

    ext = Path(filename).suffix.lower()
    if ext not in [".csv", ".xlsx", ".xls"]:
        raise ValueError(f"Unsupported file format '{ext}'. Allowed formats: .csv, .xlsx, .xls")

    buffer = io.BytesIO(file_bytes)

    if ext == ".xls":
        # Fast direct xlrd read avoids pandas cell-by-cell boxing overhead (~10x faster, lower RAM)
        try:
            import xlrd
            wb = xlrd.open_workbook(file_contents=file_bytes, formatting_info=False)
            try:
                sheet = wb.sheet_by_index(0)
                if sheet.nrows <= header_row:
                    raise ValueError("Dataset parsed successfully but contains 0 rows.")
                raw_header = sheet.row_values(header_row)
                columns = [
                    str(c).strip() if str(c).strip() != "" else f"Unnamed: {idx}"
                    for idx, c in enumerate(raw_header)
                ]
                rows = [sheet.row_values(r) for r in range(header_row + 1, sheet.nrows)]
            finally:
                wb.release_resources()
            df = pd.DataFrame(rows, columns=columns)
            del rows
        except ValueError:
            raise
        except Exception:
            buffer.seek(0)
            df = pd.read_excel(buffer, header=header_row)
    elif ext == ".xlsx":
        df = pd.read_excel(buffer, header=header_row)
    else:
        # Determine candidate delimiters
        if delimiter:
            delims_to_try = [delimiter]
        else:
            sample = file_bytes[:8192].decode("utf-8", errors="ignore")
            first_line = sample.splitlines()[0] if sample.splitlines() else sample
            counts = {
                ",": first_line.count(","),
                ";": first_line.count(";"),
                "\t": first_line.count("\t"),
                "|": first_line.count("|"),
            }
            primary_delim = max(counts, key=counts.get) if any(counts.values()) else ","
            other_delims = [d for d in [",", ";", "\t", "|"] if d != primary_delim]
            delims_to_try = [primary_delim] + other_delims

        df = None
        last_exc = None
        # Try clean encodings in order of likelihood
        for enc in ["utf-8", "utf-8-sig", "latin1", "cp1252"]:
            for d in delims_to_try:
                try:
                    _check_csv_duplicate_headers(file_bytes, d, enc)
                    buffer.seek(0)
                    cand_df = pd.read_csv(buffer, sep=d, encoding=enc, low_memory=False)
                    if cand_df is not None and len(cand_df.columns) > 1:
                        df = cand_df
                        break
                    elif df is None and cand_df is not None:
                        df = cand_df
                except ValueError:
                    raise
                except Exception as e:
                    last_exc = e
            if df is not None and len(df.columns) > 1:
                break

        if df is None:
            if last_exc:
                raise ValueError(f"Failed to parse CSV file: {last_exc}")
            raise ValueError("Failed to parse CSV file into valid tabular structure.")

    if df.empty:
        raise ValueError("Dataset parsed successfully but contains 0 rows.")

    # Check for duplicate column names
    col_counts = pd.Series(df.columns).value_counts()
    dups = col_counts[col_counts > 1].index.tolist()
    if dups:
        raise ValueError(f"Dataset contains duplicate column names: {dups}")

    return df


def create_and_ingest_custom_audit(
    audit_name: str,
    real_file_bytes: bytes,
    real_filename: str,
    synth_file_bytes: bytes,
    synth_filename: str,
    domain: Optional[str] = None,
    source_info: Optional[Dict[str, Any]] = None,
    real_delimiter: Optional[str] = None,
    synth_delimiter: Optional[str] = None,
    is_holdout_established: bool = False,
) -> Dict[str, Any]:
    """
    Ingest uploaded real and synthetic datasets into a new isolated audit session.
    Generates profiles, 5-row previews, and schema compatibility checks.
    """
    total_bytes = len(real_file_bytes) + len(synth_file_bytes)
    max_total_bytes = get_max_total_upload_bytes()
    if total_bytes > max_total_bytes:
        raise ValueError(
            f"Combined upload size ({total_bytes / (1024*1024):.1f} MB) exceeds the total limit "
            f"({max_total_bytes // (1024*1024)} MB)."
        )

    real_df = parse_uploaded_file(real_file_bytes, real_filename, delimiter=real_delimiter)
    del real_file_bytes
    synth_df = parse_uploaded_file(synth_file_bytes, synth_filename, delimiter=synth_delimiter)
    del synth_file_bytes
    import gc
    gc.collect()

    # Estimated in-memory DataFrame RAM admission guard (prevents Free Tier 512 MB OOM 502 crashes)
    est_ram_bytes = _estimate_df_ram_bytes(real_df) + _estimate_df_ram_bytes(synth_df)
    max_ram_bytes = get_max_estimated_ram_bytes()
    if est_ram_bytes > max_ram_bytes:
        del real_df, synth_df
        gc.collect()
        raise ValueError(
            f"Estimated dataset memory ({est_ram_bytes / (1024*1024):.1f} MB) exceeds the server safety limit "
            f"({max_ram_bytes // (1024*1024)} MB). Reduce row/column count or deploy on a higher-RAM plan."
        )

    session_id = f"custom_{uuid.uuid4().hex[:10]}"
    name = audit_name.strip() or f"Audit: {Path(real_filename).stem} vs {Path(synth_filename).stem}"
    assigned_domain = (domain or "").strip() or "General"

    # Structural profiling
    real_profile = profile_dataset(real_df)
    synth_profile = profile_dataset(synth_df)
    compat = check_dataset_compatibility(real_df, synth_df)

    # Schema comparison rows (dtype-family aware)
    schema_comparison = _build_schema_comparison(real_df, synth_df)

    val_report = validation_service.evaluate_dataset_validation(
        session_id=session_id,
        real_df=real_df,
        synth_df=synth_df,
        dataset_version=1,
        domain=assigned_domain,
        source_info=source_info,
        real_profile=real_profile,
        synth_profile=synth_profile,
    )

    import time as _t_ing
    with pin_session(session_id):
        with _SESSION_LOCK:
            _AUDIT_SESSIONS[session_id] = {
                "id": session_id,
                "name": name,
                "domain": assigned_domain,
                "type": "custom",
                "status": "validated",
                "lifecycle_state": "VALIDATED",
                "created_at": datetime.now().isoformat(),
                "_last_accessed": _t_ing.monotonic(),
                "real_df": real_df,
                "synth_df": synth_df,
                "real_filename": real_filename,
                "synth_filename": synth_filename,
                "source_info": source_info or {"source": "Direct Upload", "repository": "Local File"},
                "is_holdout_established": is_holdout_established,
                "dataset_version": 1,
                "column_mapping": {},
                "excluded_columns": [],
                "type_conversions": {},
                "sentinel_tokens": [],
                "real_row_count": len(real_df),
                "synth_row_count": len(synth_df),
                "transformation_audit_log": [],
                "validation_report": val_report,
                "real_profile": real_profile,
                "synth_profile": synth_profile,
                "compatibility": compat,
                "schema_comparison": schema_comparison,
                "harmonized_real_df": None,
                "harmonized_synth_df": None,
                "primary_report": None,
                "knockout_results": None,
                "utility_results": None,
                "global_fidelity_cache": None,
                "local_reality_coverage_cache": None,
                "gap_quantification_cache": None,
                "config": {},
            }

        # Immediately establish harmonized working DataFrames while pinned
        apply_harmonization(_AUDIT_SESSIONS[session_id])

        # Persist session to disk while pinned
        persist_audit_session(session_id)
        with _SESSION_LOCK:
            _AUDIT_SESSIONS[session_id]["_last_accessed"] = _t_ing.monotonic()

    _evict_lru_session_dataframes(protect_ids={session_id})

    real_prof_dict = _format_profile_dict(real_df, real_profile)
    synth_prof_dict = _format_profile_dict(synth_df, synth_profile)

    return {
        "session_id": session_id,
        "active_session_id": session_id,
        "name": name,
        "domain": assigned_domain,
        "status": "validated",
        "lifecycle_state": "VALIDATED",
        "dataset_version": 1,
        "validation_report": val_report,
        "real_meta": {
            "filename": real_filename,
            "rows": len(real_df),
            "columns": len(real_df.columns),
            "explicit_nulls": sum(real_profile.explicit_missing_value_counts.values()),
            "duplicates": real_profile.duplicate_row_count,
        },
        "synth_meta": {
            "filename": synth_filename,
            "rows": len(synth_df),
            "columns": len(synth_df.columns),
            "explicit_nulls": sum(synth_profile.explicit_missing_value_counts.values()),
            "duplicates": synth_profile.duplicate_row_count,
        },
        "real_profile": real_prof_dict,
        "synth_profile": synth_prof_dict,
        "real_profile_summary": val_report.get("real_profile_summary", real_prof_dict),
        "synth_profile_summary": val_report.get("synth_profile_summary", synth_prof_dict),
        "schema_status": {
            "is_compatible": compat.is_compatible,
            "errors": compat.errors,
            "warnings": compat.warnings,
        },
        "compatibility": {
            "is_compatible": compat.is_compatible,
            "missing_in_synthetic": compat.missing_columns,
            "extra_in_synthetic": compat.extra_columns,
            "type_mismatches": compat.type_mismatches,
        },
        "schema_comparison": schema_comparison,
        "real_preview": clean_df_preview(real_df, 5),
        "synth_preview": clean_df_preview(synth_df, 5),
    }


def execute_audit_analysis(
    session_id: str,
    column_mapping: Optional[Dict[str, str]] = None,
    max_dimension: int = 2,
    min_support: int = 10,
    equivalence_delta: float = 0.015,
    target_column: Optional[str] = None,
    positive_label: Optional[Any] = None,
    auto_discover_target: bool = True,
) -> Dict[str, Any]:
    """
    Execute full scientific evaluation on the active session's uploaded datasets:
    1. Global Fidelity evaluation (Wasserstein, TVD, Cramér's V).
    2. Numerical discretization schema fitting on real reference data.
    3. Candidate conjunction mining strictly from real reference data.
    4. Local authenticity gap inference (Fisher/Score + BH/BY FDR + TOST).
    5. Optional downstream predictive utility (TSTR vs TRTR) if target is provided.
    """
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")
    if session["type"] == "benchmark":
        return {"status": "completed", "lifecycle_state": "COMPLETED", "message": "Benchmark already executed."}

    session["lifecycle_state"] = "RUNNING"
    session["status"] = "running"
    session["error_message"] = None
    import time as _time
    _t_audit_start = _time.monotonic()
    _events: list = []
    _modules: Dict[str, str] = {
        "statistical_similarity": "waiting",
        "missing_patterns": "waiting",
        "predictive_performance": "waiting",
        "authenticity_gaps": "waiting",
    }
    _metrics: Dict[str, Any] = {
        "real_rows": None,
        "synth_rows": None,
        "aligned_columns": None,
        "numerical_columns": None,
        "discovery_rows": None,
        "confirmation_rows": None,
        "evaluation_mode": None,
        "candidates_mined": None,
        "utility_status": None,
        "utility_reason": None,
    }
    _active_module = "prepare"

    def _emit_progress(
        stage_text: str,
        pct_val: int,
        active_mod: str,
        event_label: Optional[str] = None,
        tone: str = "info",
    ) -> None:
        nonlocal _active_module
        _active_module = active_mod
        elapsed = round(_time.monotonic() - _t_audit_start, 2)
        if event_label:
            _events.append({
                "t": elapsed,
                "label": event_label,
                "module": active_mod,
                "tone": tone,
            })
        session["progress"] = {
            "stage": stage_text,
            "pct": pct_val,
            "active_module": active_mod,
            "modules": dict(_modules),
            "metrics": dict(_metrics),
            "events": list(_events),
            "elapsed_seconds": elapsed,
            "failed_stage": None,
        }

    _emit_progress(
        "Harmonizing datasets & validating compatibility...",
        8,
        "prepare",
        "Harmonization and compatibility check started.",
        "info",
    )

    try:
        # Update column mapping if provided (replacing any superseded source key targeting the same column)
        if column_mapping:
            session["column_mapping"] = _merge_column_mapping(session.get("column_mapping"), column_mapping)

        # Apply harmonization pipeline to establish working datasets without mutating raw inputs
        harmonized_real, harmonized_synth = apply_harmonization(session)

        aligned_cols = [c for c in harmonized_real.columns if c in harmonized_synth.columns]

        if not aligned_cols:
            raise ValueError(
                "Cannot execute audit: Reference and synthetic datasets share zero common features. "
                "Please configure column mappings or select matching datasets."
            )

        # Enforce validation hard blockers server-side (prevents bypassing e.g. N < 30 via API)
        # Respects opt-in sentinel_tokens so resolved Case 14 warnings never silently reappear (FIN-03).
        if session.get("real_df") is not None and session.get("synth_df") is not None:
            vr = _evaluate_session_validation(session, target_column=target_column)
            session["validation_report"] = vr
            hard_blockers = [
                f for f in (vr.get("findings") or [])
                if f.get("severity") == "hard_blocker" and f.get("status") != "resolved"
            ]
            if vr.get("validation_status") == "blocked" or hard_blockers:
                reasons = "; ".join(
                    str(f.get("case_title") or f.get("plain_title") or f.get("id"))
                    for f in hard_blockers[:4]
                ) or "Unresolved validation hard blocker(s)."
                raise ValueError(f"Audit blocked by unresolved validation hard blocker(s): {reasons}")

        real_eval = harmonized_real[aligned_cols].copy()
        synth_eval = harmonized_synth[aligned_cols].copy()

        # Validate dataset compatibility on aligned comparison features
        validate_dataset_compatibility(real_eval, synth_eval)

        _metrics["real_rows"] = int(len(real_eval))
        _metrics["synth_rows"] = int(len(synth_eval))
        _metrics["aligned_columns"] = int(len(aligned_cols))

        # 1. Global Statistical Fidelity (across shared aligned features)
        _modules["statistical_similarity"] = "running"
        _emit_progress(
            "Evaluating global statistical fidelity (Wasserstein & TVD)...",
            20,
            "statistical_similarity",
            f"Prepared {len(aligned_cols)} aligned column(s) ({len(real_eval):,} real, {len(synth_eval):,} synthetic rows).",
            "ok",
        )
        glob_report = evaluate_global_fidelity(real_eval, synth_eval, random_state=42)
        _modules["statistical_similarity"] = "completed" if glob_report is not None else "unavailable"

        # 2. Discovery vs Confirmation Split (prevents post-selection / data-snooping bias)
        min_infer_support = max(min_support, 20)
        min_rows_for_split = max(100, 2 * min_infer_support)
        if len(real_eval) >= min_rows_for_split:
            from sklearn.model_selection import train_test_split
            strat_col = (
                real_eval[target_column]
                if (
                    target_column
                    and target_column in real_eval.columns
                    and real_eval[target_column].notna().all()
                    and real_eval[target_column].value_counts().min() >= 2
                )
                else None
            )
            real_discovery, real_confirmation = train_test_split(
                real_eval,
                test_size=0.5,
                random_state=42,
                stratify=strat_col,
            )
            evaluation_mode = "split_discovery_confirmation"
            is_independent_confirmation = True
            split_ratio_label = "50% discovery / 50% confirmation"
        else:
            real_discovery = real_eval
            real_confirmation = real_eval
            evaluation_mode = "exploratory_in_sample"
            is_independent_confirmation = False
            split_ratio_label = "In-sample (insufficient rows for independent split)"

        _metrics["discovery_rows"] = int(len(real_discovery))
        _metrics["confirmation_rows"] = int(len(real_confirmation))
        _metrics["evaluation_mode"] = evaluation_mode

        # Fit Discretization Schema strictly on discovery data
        _modules["missing_patterns"] = "running"
        num_cols = real_discovery.select_dtypes(include=[np.number]).columns.tolist()
        _metrics["numerical_columns"] = int(len(num_cols))
        _emit_progress(
            "Fitting discretization schema strictly on discovery partition...",
            36,
            "missing_patterns",
            "Statistical similarity evaluation completed." if _modules["statistical_similarity"] == "completed" else "Statistical similarity returned no result.",
            "ok" if _modules["statistical_similarity"] == "completed" else "warn",
        )
        schema = fit_discretization_schema(
            real_discovery,
            numerical_columns=num_cols,
            sentinel_rules={"pdays": [-1]} if "pdays" in real_discovery.columns else {},
            num_quantiles=4,
        )

        # 3. Mine Candidate Subgroups strictly on discovery data (confirmation data untouched)
        _emit_progress(
            "Mining 1D marginals & 2D candidate conjunction slices...",
            48,
            "missing_patterns",
            f"Fitted discretization schema across {len(num_cols)} numerical column(s).",
            "info",
        )
        candidates = mine_candidate_subgroups(
            train_df=real_discovery,
            schema=schema,
            max_dimension=max_dimension,
            min_training_support=min_support,
        )
        _metrics["candidates_mined"] = int(len(candidates))

        # 4. Evaluate Local Authenticity Gaps on confirmation partition (or exploratory in-sample)
        _emit_progress(
            f"Evaluating local authenticity gaps & Newcombe TOST across {len(candidates)} candidates...",
            62,
            "missing_patterns",
            f"Mined {len(candidates)} candidate subgroup pattern(s) on discovery partition.",
            "info",
        )
        local_report = evaluate_local_gaps(
            real_reference_df=real_confirmation,
            synthetic_df=synth_eval,
            schema=schema,
            candidate_subgroups=candidates,
            min_desc_support=min_support,
            min_infer_support=min_infer_support,
            equivalence_margin_delta=equivalence_delta,
            fdr_q_level=0.05,
        )
        _modules["missing_patterns"] = "completed" if local_report is not None else "unavailable"
        if not is_independent_confirmation:
            local_report.warnings.insert(
                0,
                f"EXPLORATORY / IN-SAMPLE ONLY: Real dataset has only {len(real_eval)} rows "
                f"(minimum {min_rows_for_split} required for a disjoint 50/50 discovery/confirmation split). "
                "Candidate discovery and testing used the same records; p-values are post-selection "
                "exploratory indicators and NOT independent confirmatory evidence."
            )
        else:
            local_report.warnings.append(
                f"Discovery/confirmation split applied ({len(real_discovery)} discovery / {len(real_confirmation)} confirmation, "
                "random_state=42). Confirmation p-values and BH/BY FDR control apply to the frozen candidate family "
                "discovered solely on the discovery half; halving the reference sample reduces statistical power."
            )

        # 5. Downstream Predictive Utility Evaluation (automatic target discovery when unset)
        utility_data = None
        resolved_target_col = target_column
        if target_column:
            if target_column not in aligned_cols:
                utility_data = {
                    "status": "ineligible",
                    "auto_selected": False,
                    "reason": f"Target column '{target_column}' is not present in both aligned datasets.",
                }
                _modules["predictive_performance"] = "ineligible"
                _metrics["utility_status"] = "ineligible"
                _metrics["utility_reason"] = utility_data["reason"]
                _emit_progress(
                    "Predictive performance ineligible for selected target column.",
                    78,
                    "predictive_performance",
                    "Missing patterns evaluation completed. Predictive performance ineligible (target not aligned).",
                    "warn",
                )
            elif real_eval[target_column].nunique() < 2 or synth_eval[target_column].nunique() < 2:
                utility_data = {
                    "status": "ineligible",
                    "auto_selected": False,
                    "reason": f"Target column '{target_column}' must have at least 2 distinct classes in both datasets.",
                }
                _modules["predictive_performance"] = "ineligible"
                _metrics["utility_status"] = "ineligible"
                _metrics["utility_reason"] = utility_data["reason"]
                _emit_progress(
                    "Predictive performance ineligible for selected target column.",
                    78,
                    "predictive_performance",
                    f"Missing patterns evaluation completed. Predictive performance ineligible: {utility_data['reason']}",
                    "warn",
                )
            else:
                _modules["predictive_performance"] = "running"
                _metrics["utility_status"] = "running"
                _emit_progress(
                    f"Evaluating predictive performance (TRTR vs TSTR) for '{target_column}'...",
                    76,
                    "predictive_performance",
                    f"Missing patterns evaluation completed. Starting predictive utility evaluation on '{target_column}'.",
                    "ok",
                )
                utility_data = _run_utility_evaluation(
                    real_eval,
                    synth_eval,
                    target_column=target_column,
                    upstream_report=local_report,
                    positive_label=positive_label,
                    dataset_name=session.get("name") or session["id"],
                )
                utility_data["auto_selected"] = False
                utility_data.setdefault("task_type", "binary_classification")
                utility_data.setdefault("selection_rationale", f"Manually selected target column '{target_column}'.")
                if utility_data.get("status") == "completed" and not utility_data.get("interpretation"):
                    ud = utility_data.get("utility_difference") or {}
                    rg = ud.get("roc_auc_gap")
                    if rg is not None:
                        if rg >= -0.03:
                            utility_data["interpretation"] = f"Synthetic data closely matches real-data binary classification utility (ROC-AUC Δ = {rg:+.3f})."
                        elif rg >= -0.10:
                            utility_data["interpretation"] = f"Synthetic data shows moderate binary predictive loss compared to real data (ROC-AUC Δ = {rg:+.3f})."
                        else:
                            utility_data["interpretation"] = f"Synthetic data loses substantial binary predictive utility relative to real data (ROC-AUC Δ = {rg:+.3f})."
        elif auto_discover_target:
            from authenticity_gap.module4.target_discovery import (
                discover_eligible_targets,
                run_multiclass_trtr_tstr,
                run_regression_trtr_tstr,
            )
            _modules["predictive_performance"] = "running"
            _emit_progress(
                "Discovering eligible predictive target automatically...",
                74,
                "predictive_performance",
                "Missing patterns evaluation completed. Inspecting dataset for eligible predictive targets.",
                "info",
            )
            discovery = discover_eligible_targets(real_eval, synth_eval, domain=session.get("domain"))
            if discovery.get("status") != "eligible" or not discovery.get("selected_candidate"):
                utility_data = {
                    "status": "unavailable",
                    "auto_selected": True,
                    "reason": discovery.get("summary_reason") or "Predictive performance evaluation unavailable: no suitable supervised target could be identified in this dataset.",
                    "target_discovery": discovery,
                }
                resolved_target_col = None
                _modules["predictive_performance"] = "unavailable"
                _metrics["utility_status"] = "unavailable"
                _metrics["utility_reason"] = utility_data["reason"]
                _emit_progress(
                    "Predictive performance unavailable (no eligible target identified).",
                    82,
                    "predictive_performance",
                    utility_data["reason"],
                    "warn",
                )
            else:
                sel = discovery["selected_candidate"]
                sel_col = sel["column"]
                sel_task = sel["task_type"]
                resolved_target_col = sel_col
                _emit_progress(
                    f"Evaluating predictive performance on auto-selected target '{sel_col}' ({sel_task.replace('_', ' ')})...",
                    78,
                    "predictive_performance",
                    f"Auto-selected '{sel_col}' ({sel_task.replace('_', ' ')}) from {discovery['eligible_count']} eligible candidate(s).",
                    "ok",
                )
                if sel_task == "binary_classification":
                    # Auto-pick positive label cleanly if non-standard labels are present
                    auto_pos = positive_label
                    auto_pos_note = None
                    if auto_pos is None:
                        try:
                            auto_pos, auto_pos_note = _select_positive_label(real_eval[sel_col].dropna(), explicit_label=None)
                        except ValueError:
                            vc = real_eval[sel_col].dropna().value_counts()
                            auto_pos = vc.index[-1]
                            auto_pos_note = (
                                f"Auto-selected minority class '{auto_pos}' as the positive outcome because labels "
                                "are non-standard; you can override it in Module 4."
                            )
                    utility_data = _run_utility_evaluation(
                        real_eval,
                        synth_eval,
                        target_column=sel_col,
                        upstream_report=local_report,
                        positive_label=auto_pos,
                        dataset_name=session.get("name") or session["id"],
                    )
                    if utility_data.get("status") == "completed":
                        utility_data["task_type"] = "binary_classification"
                        if auto_pos_note and not utility_data.get("positive_label_selection_note"):
                            utility_data["positive_label_selection_note"] = auto_pos_note
                        ud = utility_data.get("utility_difference") or {}
                        rg = ud.get("roc_auc_gap")
                        if rg is not None:
                            if rg >= -0.03:
                                utility_data["interpretation"] = f"Synthetic data closely matches real-data binary classification utility (ROC-AUC Δ = {rg:+.3f})."
                            elif rg >= -0.10:
                                utility_data["interpretation"] = f"Synthetic data shows moderate binary predictive loss compared to real data (ROC-AUC Δ = {rg:+.3f})."
                            else:
                                utility_data["interpretation"] = f"Synthetic data loses substantial binary predictive utility relative to real data (ROC-AUC Δ = {rg:+.3f})."
                elif sel_task == "multiclass_classification":
                    utility_data = run_multiclass_trtr_tstr(
                        real_eval, synth_eval, target_column=sel_col, dataset_name=session.get("name") or session["id"]
                    )
                else:
                    utility_data = run_regression_trtr_tstr(
                        real_eval, synth_eval, target_column=sel_col, dataset_name=session.get("name") or session["id"]
                    )

                utility_data["auto_selected"] = True
                utility_data["target_discovery"] = discovery
                utility_data["selection_rationale"] = discovery.get("summary_reason") or sel.get("rationale")
                utility_data["alternative_candidates"] = discovery.get("alternative_candidates", [])
                merged_warnings = list(utility_data.get("warnings") or [])
                for w in (sel.get("warnings") or []):
                    if w not in merged_warnings:
                        merged_warnings.append(w)
                if utility_data.get("positive_label_selection_note") and "non-standard" in str(utility_data.get("positive_label_selection_note")):
                    merged_warnings.append(utility_data["positive_label_selection_note"])
                utility_data["warnings"] = merged_warnings

                # When multiple strong eligible targets exist, also evaluate 1 secondary candidate cleanly
                secondary_evals = []
                alts = discovery.get("alternative_candidates") or []
                if alts and alts[0].get("score", 0) >= 60.0 and len(real_eval) <= 15000:
                    alt = alts[0]
                    alt_col, alt_task = alt["column"], alt["task_type"]
                    try:
                        if alt_task == "binary_classification":
                            try:
                                alt_pos, _ = _select_positive_label(real_eval[alt_col].dropna(), explicit_label=None)
                            except ValueError:
                                alt_pos = real_eval[alt_col].dropna().value_counts().index[-1]
                            alt_res = _run_utility_evaluation(real_eval, synth_eval, target_column=alt_col, positive_label=alt_pos, dataset_name=session.get("name") or session["id"])
                        elif alt_task == "multiclass_classification":
                            alt_res = run_multiclass_trtr_tstr(real_eval, synth_eval, target_column=alt_col, dataset_name=session.get("name") or session["id"])
                        else:
                            alt_res = run_regression_trtr_tstr(real_eval, synth_eval, target_column=alt_col, dataset_name=session.get("name") or session["id"])
                        if alt_res.get("status") == "completed":
                            secondary_evals.append({
                                "column": alt_col,
                                "task_type": alt_task,
                                "rationale": alt.get("rationale"),
                                "trtr_baseline": alt_res.get("trtr_baseline"),
                                "tstr_synthetic": alt_res.get("tstr_synthetic"),
                                "utility_difference": alt_res.get("utility_difference"),
                                "interpretation": alt_res.get("interpretation"),
                            })
                    except Exception:
                        pass
                if secondary_evals:
                    utility_data["secondary_evaluations"] = secondary_evals
        else:
            utility_data = {
                "status": "skipped",
                "auto_selected": False,
                "reason": "No target column specified (unsupervised audit).",
            }
            _modules["predictive_performance"] = "skipped"
            _metrics["utility_status"] = "skipped"
            _metrics["utility_reason"] = utility_data["reason"]
            _emit_progress(
                "Predictive performance skipped (automatic discovery disabled).",
                78,
                "authenticity_gaps",
                "Missing patterns evaluation completed. Predictive performance skipped.",
                "info",
            )

        # Reconcile Predictive Performance progress state from actual utility_data result
        if utility_data and _modules["predictive_performance"] not in ("skipped",):
            u_status_raw = str(utility_data.get("status", "")).strip().lower()
            u_reason = utility_data.get("reason") or utility_data.get("message") or utility_data.get("error_message")
            if u_status_raw == "completed":
                _modules["predictive_performance"] = "completed"
                _metrics["utility_status"] = "completed"
                _metrics["utility_reason"] = None
                _emit_progress(
                    f"Predictive performance completed for '{resolved_target_col}'.",
                    84,
                    "predictive_performance",
                    f"Predictive performance completed for '{resolved_target_col}' ({str(utility_data.get('task_type', 'classification')).replace('_', ' ')}).",
                    "ok",
                )
            elif u_status_raw == "ineligible":
                _modules["predictive_performance"] = "ineligible"
                _metrics["utility_status"] = "ineligible"
                _metrics["utility_reason"] = u_reason
                _emit_progress(
                    "Predictive performance ineligible for target column.",
                    84,
                    "predictive_performance",
                    f"Predictive performance ineligible: {u_reason or 'Target column is not eligible.'}",
                    "warn",
                )
            elif u_status_raw in ("unavailable", "not_available"):
                _modules["predictive_performance"] = "unavailable"
                _metrics["utility_status"] = "unavailable"
                _metrics["utility_reason"] = u_reason
                _emit_progress(
                    "Predictive performance unavailable (no eligible target).",
                    84,
                    "predictive_performance",
                    u_reason or "Predictive performance unavailable: no suitable supervised target could be identified.",
                    "warn",
                )
            elif u_status_raw == "skipped":
                _modules["predictive_performance"] = "skipped"
                _metrics["utility_status"] = "skipped"
                _metrics["utility_reason"] = u_reason
            else:
                _modules["predictive_performance"] = "failed"
                _metrics["utility_status"] = u_status_raw or "failed"
                _metrics["utility_reason"] = u_reason
                _emit_progress(
                    "Predictive performance evaluation failed.",
                    84,
                    "predictive_performance",
                    f"Predictive performance failed: {u_reason or 'Evaluation could not be completed.'}",
                    "error",
                )

        # Structure and serialize results (including explicit discovery/confirmation provenance)
        primary_rep_dict = local_report.to_dict()
        primary_rep_dict["evaluation_mode"] = evaluation_mode
        primary_rep_dict["is_independent_confirmation"] = is_independent_confirmation
        primary_rep_dict["discovery_row_count"] = int(len(real_discovery))
        primary_rep_dict["confirmation_row_count"] = int(len(real_confirmation))
        primary_rep_dict["split_ratio"] = split_ratio_label
        primary_rep_dict["split_random_state"] = 42 if is_independent_confirmation else None
        primary_rep_dict["split_test_size"] = 0.5 if is_independent_confirmation else None
        primary_rep_dict["split_stratify_column"] = strat_col.name if (is_independent_confirmation and strat_col is not None) else None
        session["primary_report"] = primary_rep_dict
        session.pop("_cached_flattened_local_gaps", None)
        session["duration_seconds"] = round(_time.monotonic() - _t_audit_start, 2)
        session["global_fidelity_cache"] = _format_global_fidelity_dict(glob_report, session=session)
        session["utility_results"] = utility_data

        # Precompute and cache Module 2 (Local Reality Coverage) findings strictly from confirmation data
        lrc_findings = extract_local_reality_coverage_findings(
            local_report, real_df=real_confirmation, synth_df=synth_eval
        )
        lrc_findings["session_id"] = session["id"]
        lrc_findings["session_name"] = session["name"]
        lrc_findings["has_active_audit"] = True
        lrc_findings["status"] = "Completed"
        lrc_findings["evaluation_mode"] = evaluation_mode
        lrc_findings["is_independent_confirmation"] = is_independent_confirmation
        lrc_findings["discovery_row_count"] = int(len(real_discovery))
        lrc_findings["confirmation_row_count"] = int(len(real_confirmation))
        lrc_findings["split_ratio"] = split_ratio_label
        session["local_reality_coverage_cache"] = lrc_findings

        # Precompute and cache Module 3 (Authenticity Gap Quantification) findings
        _modules["authenticity_gaps"] = "running"
        _emit_progress(
            "Quantifying authenticity gaps across global and local findings...",
            88,
            "authenticity_gaps",
            "Starting authenticity gap quantification.",
            "info",
        )
        from authenticity_gap.gap_quantification import quantify_authenticity_gaps
        domain = session.get("domain", "General")
        agq_findings = quantify_authenticity_gaps(
            real_df=real_confirmation,
            synth_df=synth_eval,
            global_fidelity=session["global_fidelity_cache"],
            local_coverage=session["local_reality_coverage_cache"],
            domain=domain,
            session_id=session["id"],
        )
        agq_findings["session_id"] = session["id"]
        agq_findings["session_name"] = session["name"]
        agq_findings["has_active_audit"] = True
        agq_findings["evaluation_mode"] = evaluation_mode
        agq_findings["is_independent_confirmation"] = is_independent_confirmation
        agq_findings["discovery_row_count"] = int(len(real_discovery))
        agq_findings["confirmation_row_count"] = int(len(real_confirmation))
        agq_findings["split_ratio"] = split_ratio_label
        session["gap_quantification_cache"] = agq_findings
        _modules["authenticity_gaps"] = "completed" if agq_findings is not None else "unavailable"

        _emit_progress(
            "Saving audit artifacts to workspace history...",
            95,
            "persist",
            "Authenticity gap quantification completed. Saving audit results.",
            "ok",
        )

        # Reconcile final module statuses strictly from actual saved caches before finalizing
        _modules["statistical_similarity"] = "completed" if session.get("global_fidelity_cache") else "unavailable"
        _modules["missing_patterns"] = "completed" if (session.get("primary_report") and session.get("local_reality_coverage_cache")) else "unavailable"
        _modules["authenticity_gaps"] = "completed" if session.get("gap_quantification_cache") else "unavailable"
        if not session.get("utility_results"):
            _modules["predictive_performance"] = "unavailable"

        session["status"] = "completed"
        session["lifecycle_state"] = "COMPLETED"
        session["duration_seconds"] = round(_time.monotonic() - _t_audit_start, 2)
        session["error_message"] = None
        resolved_pos_label = (
            utility_data.get("positive_class")
            if isinstance(utility_data, dict) and utility_data.get("positive_class") is not None
            else positive_label
        )
        session["config"] = {
            "max_dimension": max_dimension,
            "min_support": min_support,
            "equivalence_delta": equivalence_delta,
            "target_column": resolved_target_col,
            "positive_label": resolved_pos_label,
            "auto_discover_target": bool(auto_discover_target and not target_column),
        }

        # ONLY NOW activate this completed custom session
        set_active_session_id(session_id)

        # Persist completed audit session & scientific reports to disk
        persist_audit_session(session_id)

        _emit_progress(
            "Audit completed. Results are ready to review.",
            100,
            "done",
            "Audit completed and saved to session history.",
            "ok",
        )

        import gc as _gc_done
        _gc_done.collect()
        _evict_lru_session_dataframes(protect_ids={session_id})

        return {
            "status": "completed",
            "lifecycle_state": "COMPLETED",
            "evaluated_subgroups": len(candidates),
            "kpis": get_overview_kpis(session_id),
            "progress": session["progress"],
        }
    except Exception as e:
        failed_mod = _active_module if _active_module in _modules else None
        if failed_mod:
            _modules[failed_mod] = "failed"
        elapsed = round(_time.monotonic() - _t_audit_start, 2)
        _events.append({
            "t": elapsed,
            "label": f"Audit failed during {_active_module.replace('_', ' ')}: {str(e)}",
            "module": _active_module,
            "tone": "error",
        })
        _invalidate_session_outputs(session)
        session["status"] = "failed"
        session["lifecycle_state"] = "FAILED"
        session["progress"] = {
            "stage": f"Audit failed: {str(e)}",
            "pct": 100,
            "active_module": "failed",
            "failed_stage": _active_module,
            "modules": dict(_modules),
            "metrics": dict(_metrics),
            "events": list(_events),
            "elapsed_seconds": elapsed,
        }
        session["error_message"] = str(e)
        try:
            persist_audit_session(session_id)
        except Exception as persist_err:
            print(f"Warning: failed to persist failed audit state for {session_id}: {persist_err}")
        raise


def _derive_module_statuses(session: Dict[str, Any]) -> Dict[str, str]:
    """Derive truthful per-module statuses strictly from actual persisted outputs."""
    is_done = session.get("status") == "completed"
    util = session.get("utility_results")
    if isinstance(util, dict):
        u_st = str(util.get("status") or "").strip().lower()
        if u_st == "completed" or (util.get("trtr_baseline") and util.get("tstr_synthetic")):
            pred_status = "completed"
        elif u_st in ("skipped", "ineligible", "unavailable", "failed"):
            pred_status = u_st
        elif u_st == "error":
            pred_status = "failed"
        else:
            pred_status = "unavailable"
    else:
        pred_status = "skipped" if is_done else "waiting"

    return {
        "statistical_similarity": "completed" if session.get("global_fidelity_cache") else ("unavailable" if is_done else "waiting"),
        "missing_patterns": "completed" if (session.get("primary_report") or session.get("local_reality_coverage_cache")) else ("unavailable" if is_done else "waiting"),
        "predictive_performance": pred_status,
        "authenticity_gaps": "completed" if session.get("gap_quantification_cache") else ("unavailable" if is_done else "waiting"),
    }


def get_audit_status(session_id: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve execution status, lifecycle state, and progress for the given or active session."""
    session = get_session(session_id)
    if not session:
        return {
            "session_id": session_id,
            "status": "not_found",
            "lifecycle_state": "EMPTY",
            "progress": {"pct": 0, "stage": "No active session", "modules": {}},
        }
    progress = session.get("progress")
    if not isinstance(progress, dict):
        progress = {
            "pct": 100 if session.get("status") == "completed" else 0,
            "stage": "Ready" if session.get("status") != "failed" else session.get("error_message", "Failed"),
            "modules": _derive_module_statuses(session),
        }
    elif not progress.get("modules"):
        progress = dict(progress)
        progress["modules"] = _derive_module_statuses(session)
    return {
        "session_id": session["id"],
        "name": session.get("name", session["id"]),
        "status": session.get("status", "pending"),
        "lifecycle_state": session.get("lifecycle_state", "EMPTY"),
        "progress": progress,
        "error_message": session.get("error_message"),
        "has_active_audit": session.get("status") == "completed",
    }



def _select_positive_label(
    y_non_null: pd.Series,
    explicit_label: Any = None,
) -> Tuple[Any, str]:
    """
    Deterministically select binary positive class independent of row ordering.
    Rules (in order):
      1. Use explicit_label if provided and present in dataset classes.
      2. Match ONLY unambiguous known binary label pairs:
         {0, 1}, {'0', '1'}, {False, True}, {'false', 'true'},
         {'no', 'yes'}, {'negative', 'positive'}, {'neg', 'pos'}, {'n', 'y'}.
      3. Reject ambiguous pairs (e.g. {'fraud', 'legitimate'}, {'x', 'y'}, {'A', 'B'})
         with ValueError so callers must configure positive_label explicitly.
    """
    unique_vals = sorted(list(pd.Series(y_non_null).unique()), key=lambda x: str(x))

    if explicit_label is not None:
        if explicit_label in unique_vals:
            return explicit_label, f"Explicitly configured positive_label={explicit_label!r}."
        matches = [v for v in unique_vals if str(v) == str(explicit_label)]
        if matches:
            return matches[0], f"Explicitly configured positive_label={explicit_label!r} (matched {matches[0]!r})."
        raise ValueError(
            f"Configured positive_label {explicit_label!r} not found in target classes {unique_vals!r}."
        )

    if len(unique_vals) != 2:
        raise ValueError(
            f"Expected exactly 2 target classes for binary positive-label selection, found {len(unique_vals)}: {unique_vals!r}."
        )

    # Exact unambiguous binary conventions (keyed by frozenset of lowercase string forms)
    unambiguous_pairs: Dict[frozenset, str] = {
        frozenset({"0", "1"}): "1",
        frozenset({"0.0", "1.0"}): "1.0",
        frozenset({"false", "true"}): "true",
        frozenset({"no", "yes"}): "yes",
        frozenset({"negative", "positive"}): "positive",
        frozenset({"neg", "pos"}): "pos",
        frozenset({"n", "y"}): "y",
    }
    norm_pair = frozenset(str(v).strip().lower() for v in unique_vals)
    target_tok = unambiguous_pairs.get(norm_pair)
    if target_tok is not None:
        chosen = next(v for v in unique_vals if str(v).strip().lower() == target_tok)
        return chosen, (
            f"Deterministic unambiguous binary convention matched ({unique_vals!r}): "
            f"positive_label={chosen!r}."
        )

    raise ValueError(
        f"Ambiguous binary target labels {unique_vals!r}: cannot safely infer the positive class "
        "without domain input. Please specify positive_label explicitly."
    )


def _run_utility_evaluation(
    real_df: pd.DataFrame,
    synth_df: pd.DataFrame,
    target_column: str,
    upstream_report: Optional[Any] = None,
    classifier_family: str = "RandomForest",
    positive_label: Any = None,
    test_size: float = 0.2,
    random_state: int = 42,
    provenance_metadata: Optional[Dict[str, Any]] = None,
    dataset_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Single authoritative Module 4 downstream predictive utility evaluation.
    Executes ONLY Module4Evaluator (no duplicate legacy HistGradientBoosting loop).
    Overall metrics (trtr_baseline, tstr_synthetic, utility_difference) are derived
    strictly from the exact same Module4Evaluator held-out test predictions.
    """
    try:
        from authenticity_gap.module4 import (
            EvaluationStatus,
            EvaluationTaskConfig,
            Module4Evaluator,
        )
        from authenticity_gap.module4.adapter import adapt_upstream_subgroup
        from authenticity_gap.module4.trainer import canonical_classifier_name

        # Validate classifier family explicitly (never silently substitute)
        try:
            canon_family = canonical_classifier_name(classifier_family)
        except ValueError as cfg_err:
            return {
                "status": "error",
                "error_type": "invalid_classifier_family",
                "message": str(cfg_err),
                "target_column": target_column,
            }

        if target_column not in real_df.columns or target_column not in synth_df.columns:
            return {
                "status": "ineligible",
                "reason": f"Target column '{target_column}' must exist in both real and synthetic datasets.",
                "target_column": target_column,
            }

        # Exclude missing targets before checking class cardinality (never coerce NaN to class 0)
        y_real_non_null = real_df[target_column].dropna()
        y_synth_non_null = synth_df[target_column].dropna()
        unique_real = sorted(list(pd.Series(y_real_non_null).unique()), key=lambda x: str(x))
        if len(unique_real) != 2:
            return {
                "status": "ineligible",
                "reason": f"Target column '{target_column}' must have exactly 2 distinct non-null classes in real data (found {len(unique_real)}).",
                "target_column": target_column,
                "classes_found": [str(c) for c in unique_real],
            }
        unique_synth = sorted(list(pd.Series(y_synth_non_null).unique()), key=lambda x: str(x))
        if len(unique_synth) < 2:
            return {
                "status": "ineligible",
                "reason": f"Target column '{target_column}' in synthetic data has fewer than 2 non-null classes (found {len(unique_synth)}).",
                "target_column": target_column,
                "classes_found": [str(c) for c in unique_synth],
            }

        try:
            pos_label, pos_label_note = _select_positive_label(y_real_non_null, explicit_label=positive_label)
        except ValueError as lbl_err:
            return {
                "status": "ineligible",
                "reason": str(lbl_err),
                "target_column": target_column,
                "classes_found": [str(c) for c in unique_real],
            }

        feature_cols = [c for c in real_df.columns if c != target_column and c in synth_df.columns]

        # Prioritized, traceable adaptation of upstream subgroups from Module 2
        subgroups = []
        subgroup_adaptation_diagnostics: List[str] = []
        if upstream_report is not None:
            raw_sgs = []
            if hasattr(upstream_report, "subgroup_results"):
                raw_sgs = list(upstream_report.subgroup_results)
            elif isinstance(upstream_report, dict):
                raw_sgs = list(
                    upstream_report.get("subgroup_results")
                    or upstream_report.get("candidate_subgroups")
                    or upstream_report.get("subgroups")
                    or (upstream_report.get("local_reality_coverage") or {}).get("candidate_subgroups")
                    or (upstream_report.get("local_gap_report") or {}).get("subgroups")
                    or []
                )

            _SG_STATUS_RANK = {
                "statistically_supported_missing": 0,
                "statistically_supported_underrepresented": 1,
                "statistically_supported_overrepresented": 2,
                "statistically_supported_novel": 2,
                "statistically_supported_divergence": 3,
                "descriptively_missing_unconfirmed": 4,
                "descriptively_missing_low_support": 5,
                "descriptive_gap_unconfirmed": 6,
                "statistically_supported_equivalence": 7,
                "indeterminate_evidence": 8,
                "descriptive_reporting_only": 9,
                "unsupported_sample_size": 10,
            }

            def _sg_priority_key(item: Any) -> Tuple[int, int, float, float, str]:
                d = item if isinstance(item, dict) else (item.to_dict() if hasattr(item, "to_dict") else {})
                tier = str(d.get("support_tier") or "")
                is_inferential = 0 if "inferential" in tier else (1 if "descriptive" in tier else 2)
                st_rank = _SG_STATUS_RANK.get(str(d.get("status") or ""), 20)
                p_adj = d.get("gap_p_value_adjusted_bh")
                p_key = float(p_adj) if isinstance(p_adj, (int, float)) and not isinstance(p_adj, bool) and math.isfinite(p_adj) else 2.0
                ad = d.get("absolute_difference")
                ad_key = -abs(float(ad)) if isinstance(ad, (int, float)) and not isinstance(ad, bool) and math.isfinite(ad) else 0.0
                sub_meta = d.get("subgroup") if isinstance(d.get("subgroup"), dict) else {}
                label = str(sub_meta.get("subgroup_id") or d.get("subgroup_id") or d.get("name") or "")
                return (is_inferential, st_rank, p_key, ad_key, label)

            prioritized_sgs = sorted(raw_sgs, key=_sg_priority_key)
            max_selected = 15
            if len(prioritized_sgs) > max_selected:
                subgroup_adaptation_diagnostics.append(
                    f"Prioritized top {max_selected} of {len(prioritized_sgs)} upstream subgroups by inferential tier, "
                    "confirmation status, BH-adjusted gap p-value, and |Δ prevalence| "
                    f"({len(prioritized_sgs) - max_selected} lower-priority subgroups omitted from Module 4)."
                )

            for idx, item in enumerate(prioritized_sgs[:max_selected], 1):
                try:
                    raw_dict = item if isinstance(item, dict) else item.to_dict()
                    adapted_sg = adapt_upstream_subgroup(
                        raw_dict,
                        index=idx,
                        available_columns=set(feature_cols),
                    )
                    subgroups.append(adapted_sg)
                except Exception as adapt_err:
                    err_msg = f"Excluded upstream subgroup #{idx} due to adapter error: {type(adapt_err).__name__}: {adapt_err}"
                    subgroup_adaptation_diagnostics.append(err_msg)

        n_real_clean = len(y_real_non_null)
        min_sg_supp = 20 if n_real_clean >= 100 else max(5, int(n_real_clean * 0.05))
        min_pos_supp = 5 if n_real_clean >= 100 else 2

        task_cfg = EvaluationTaskConfig(
            target_column=target_column,
            positive_label=pos_label,
            predictor_columns=feature_cols,
            test_size=float(test_size),
            random_state=int(random_state),
            min_subgroup_support=min_sg_supp,
            min_positive_support=min_pos_supp,
            classifier_family=canon_family,
            classifier_params={"random_state": int(random_state)} if canon_family == "LogisticRegression" else {
                "n_estimators": 100,
                "max_depth": 10,
                "min_samples_split": 5,
                "random_state": int(random_state),
                "n_jobs": 1,
            },
            subgroups=subgroups,
            is_demonstration_dataset=False,
            dataset_name=str(dataset_name or target_column),
            provenance_metadata=provenance_metadata,
        )
        evaluator = Module4Evaluator(task_cfg)
        eval_res = evaluator.evaluate(real_df, synth_df)
        eval_res.positive_label_selection_note = pos_label_note
        for diag in subgroup_adaptation_diagnostics:
            eval_res.validation_warnings.append(diag)
        mod4_result_dict = eval_res.to_dict()

        real_m = eval_res.overall_real_metrics
        synth_m = eval_res.overall_synthetic_metrics

        def _gap(s_val: Optional[float], r_val: Optional[float]) -> Optional[float]:
            if s_val is not None and r_val is not None:
                return round(s_val - r_val, 4)
            return None

        if eval_res.status == EvaluationStatus.FAILED and real_m is None and synth_m is None:
            return {
                "status": "failed",
                "target_column": target_column,
                "positive_class": str(pos_label),
                "positive_label_selection_note": pos_label_note,
                "classifier_family": canon_family,
                "message": "; ".join(eval_res.validation_errors) or "Module 4 evaluation failed.",
                "module4_result": mod4_result_dict,
            }

        top_status = "failed" if eval_res.status == EvaluationStatus.FAILED else "completed"

        return {
            "status": top_status,
            "authoritative_engine": "Module4Evaluator",
            "target_column": target_column,
            "positive_class": str(pos_label),
            "positive_label_selection_note": pos_label_note,
            "classifier_family": canon_family,
            "evaluation_seeds": [int(random_state)],
            "trtr_baseline": {
                "balanced_accuracy": real_m.balanced_accuracy if real_m else None,
                "macro_f1": real_m.macro_f1 if real_m else None,
                "roc_auc": real_m.roc_auc if real_m else None,
                "pr_auc": real_m.pr_auc if real_m else None,
                "precision": real_m.precision if real_m else None,
                "recall": real_m.recall if real_m else None,
                "f1": real_m.f1 if real_m else None,
                "accuracy": real_m.accuracy if real_m else None,
                "training_samples": eval_res.train_record_count_real,
                "test_samples": eval_res.test_record_count,
            },
            "tstr_synthetic": {
                "balanced_accuracy": synth_m.balanced_accuracy if synth_m else None,
                "macro_f1": synth_m.macro_f1 if synth_m else None,
                "roc_auc": synth_m.roc_auc if synth_m else None,
                "pr_auc": synth_m.pr_auc if synth_m else None,
                "precision": synth_m.precision if synth_m else None,
                "recall": synth_m.recall if synth_m else None,
                "f1": synth_m.f1 if synth_m else None,
                "accuracy": synth_m.accuracy if synth_m else None,
                "training_samples": eval_res.train_record_count_synth,
                "test_samples": eval_res.test_record_count,
            },
            "utility_difference": {
                "balanced_accuracy_gap": _gap(synth_m.balanced_accuracy if synth_m else None, real_m.balanced_accuracy if real_m else None),
                "macro_f1_gap": _gap(synth_m.macro_f1 if synth_m else None, real_m.macro_f1 if real_m else None),
                "roc_auc_gap": _gap(synth_m.roc_auc if synth_m else None, real_m.roc_auc if real_m else None),
                "pr_auc_gap": _gap(synth_m.pr_auc if synth_m else None, real_m.pr_auc if real_m else None),
            },
            "protocol_summary": eval_res.protocol_summary,
            "subgroup_adaptation_diagnostics": subgroup_adaptation_diagnostics,
            "module4_result": mod4_result_dict,
        }
    except Exception as e:
        return {"status": "error", "message": f"Downstream utility computation failed: {str(e)}"}


def _format_global_fidelity_dict(rep: Any, session: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Helper to convert GlobalFidelityReport to standardized UI dictionary."""
    cat_tvd = {}
    novel_count = 0
    cat_rows = []
    feature_dists = {}

    for col, m in rep.categorical_metrics.items():
        tvd_val = round(float(m.total_variation_distance), 4)
        cat_tvd[col] = tvd_val
        novel_count += len(m.novel_categories)
        severity = "Large" if tvd_val >= 0.15 else ("Moderate" if tvd_val >= 0.05 else "Low")
        
        cat_rows.append({
            "column": col,
            "tvd": tvd_val,
            "novel_levels": len(m.novel_categories),
            "dropped_levels": len(m.dropped_categories),
            "severity": severity,
            "interpretation": m.interpretation,
        })

        # Identify largest category shift
        largest_cat = None
        largest_diff = -1.0
        largest_signed_diff = 0.0
        for c_name, diff_amount in getattr(m, "absolute_differences", {}).items():
            if diff_amount > largest_diff:
                largest_diff = diff_amount
                largest_cat = c_name
                r_p = m.category_proportions_real.get(c_name, 0.0)
                s_p = m.category_proportions_synthetic.get(c_name, 0.0)
                largest_signed_diff = s_p - r_p

        feature_dists[col] = {
            "name": col,
            "type": "categorical",
            "tvd": tvd_val,
            "max_difference": round(float(m.max_absolute_difference), 4) if not math.isnan(m.max_absolute_difference) else 0.0,
            "severity": severity,
            "comparison_context": f"Comparing categorical proportions and Total Variation Distance of '{col}' between Real Reference and Synthetic datasets.",
            "interpretation": m.interpretation,
            "chart_data": getattr(m, "category_chart_data", None) or {
                "categories": list(m.category_proportions_real.keys()),
                "real_proportions": [round(v, 4) for v in m.category_proportions_real.values()],
                "synthetic_proportions": [round(m.category_proportions_synthetic.get(k, 0.0), 4) for k in m.category_proportions_real.keys()],
            },
            "novel_categories": list(m.novel_categories),
            "dropped_categories": list(m.dropped_categories),
            "category_proportions_real": m.category_proportions_real,
            "category_proportions_synthetic": m.category_proportions_synthetic,
            "detailed_stats": {
                "real_missing": m.real_missing_count,
                "synthetic_missing": m.synthetic_missing_count,
                "total_categories": len(m.category_proportions_real),
                "novel_categories": list(m.novel_categories),
                "dropped_categories": list(m.dropped_categories),
                "largest_shift_cat": largest_cat,
                "largest_shift_diff": round(largest_diff, 4) if largest_diff >= 0 else 0.0,
                "largest_shift_signed_diff": round(largest_signed_diff, 4),
            },
        }

    num_rows = []
    for col, nm in rep.numerical_metrics.items():
        norm_w = getattr(nm, "normalized_wasserstein_distance", None)
        if norm_w is None:
            norm_w = (nm.wasserstein_distance / nm.real_std) if nm.real_std > 1e-12 else 0.0
        norm_w = round(float(norm_w), 4)
        severity = "Large" if norm_w >= 0.25 else ("Moderate" if norm_w >= 0.10 else "Low")

        num_rows.append({
            "column": col,
            "wasserstein_distance": round(float(nm.wasserstein_distance), 4),
            "normalized_wasserstein_distance": norm_w,
            "holdout_mean": round(float(nm.real_mean), 2),
            "holdout_std": round(float(nm.real_std), 2),
            "synthetic_mean": round(float(nm.synthetic_mean), 2),
            "synthetic_std": round(float(nm.synthetic_std), 2),
            "mean_difference": round(float(nm.mean_difference), 2),
            "severity": severity,
            "interpretation": nm.interpretation,
        })

        unit = " years" if col.lower() == "age" else (" €" if col.lower() == "balance" else (" sec" if col.lower() == "duration" else ""))
        feature_dists[col] = {
            "name": col,
            "type": "numerical",
            "real_mean": round(float(nm.real_mean), 1) if not math.isnan(nm.real_mean) else None,
            "synthetic_mean": round(float(nm.synthetic_mean), 1) if not math.isnan(nm.synthetic_mean) else None,
            "mean_difference": round(float(nm.mean_difference), 2) if not math.isnan(nm.mean_difference) else 0.0,
            "difference_unit": unit,
            "severity": severity,
            "comparison_context": f"Comparing central tendency, spread, and histogram distribution of '{col}' between Real Reference and Synthetic datasets.",
            "wasserstein_distance": round(float(nm.wasserstein_distance), 4) if not math.isnan(nm.wasserstein_distance) else 0.0,
            "normalized_wasserstein_distance": norm_w,
            "interpretation": nm.interpretation,
            "chart_data": getattr(nm, "histogram_bins", None),
            "detailed_stats": {
                "real_std": round(float(nm.real_std), 2) if not math.isnan(nm.real_std) else None,
                "synthetic_std": round(float(nm.synthetic_std), 2) if not math.isnan(nm.synthetic_std) else None,
                "real_median": round(float(nm.real_median), 2) if not math.isnan(nm.real_median) else None,
                "synthetic_median": round(float(nm.synthetic_median), 2) if not math.isnan(nm.synthetic_median) else None,
                "real_q25": round(float(nm.real_q25), 2) if not math.isnan(nm.real_q25) else None,
                "synthetic_q25": round(float(nm.synthetic_q25), 2) if not math.isnan(nm.synthetic_q25) else None,
                "real_q75": round(float(nm.real_q75), 2) if not math.isnan(nm.real_q75) else None,
                "synthetic_q75": round(float(nm.synthetic_q75), 2) if not math.isnan(nm.synthetic_q75) else None,
                "real_iqr": round(float(nm.real_iqr), 2) if not math.isnan(nm.real_iqr) else None,
                "synthetic_iqr": round(float(nm.synthetic_iqr), 2) if not math.isnan(nm.synthetic_iqr) else None,
                "real_min": round(float(getattr(nm, "real_min", 0.0)), 2) if getattr(nm, "real_min", None) is not None else None,
                "real_max": round(float(getattr(nm, "real_max", 0.0)), 2) if getattr(nm, "real_max", None) is not None else None,
                "synthetic_min": round(float(getattr(nm, "synthetic_min", 0.0)), 2) if getattr(nm, "synthetic_min", None) is not None else None,
                "synthetic_max": round(float(getattr(nm, "synthetic_max", 0.0)), 2) if getattr(nm, "synthetic_max", None) is not None else None,
                "real_missing": nm.real_missing_count,
                "synthetic_missing": nm.synthetic_missing_count,
            },
        }

    sentinel_info = {}
    if rep.sentinel_analyses:
        for sent_col, sent in rep.sentinel_analyses.items():
            sentinel_info = {
                "column": sent_col,
                "sentinel_value": getattr(sent, "sentinel_value", -1),
                "holdout_prevalence": round(float(sent.real_sentinel_proportion) * 100, 1),
                "synthetic_prevalence": round(float(sent.synthetic_sentinel_proportion) * 100, 1),
                "prevalence_drop_percent": round(
                    (float(sent.real_sentinel_proportion) - float(sent.synthetic_sentinel_proportion)) * 100, 1
                ),
                "invalid_domain_values_count": int(sent.invalid_domain_values_count),
                "invalid_domain_values_percent": round(float(sent.invalid_domain_values_proportion) * 100, 2),
            }
            break

    assoc_rows = []
    if hasattr(rep, "association_metrics") and rep.association_metrics:
        for idx, am in enumerate(rep.association_metrics, start=1):
            col1 = getattr(am, "column_a", getattr(am, "column1", ""))
            col2 = getattr(am, "column_b", getattr(am, "column2", ""))
            r_val = round(float(am.real_value), 2) if am.real_value is not None else None
            s_val = round(float(am.synthetic_value), 2) if am.synthetic_value is not None else None
            
            signed_diff = round(float(am.synthetic_value - am.real_value), 2) if (am.real_value is not None and am.synthetic_value is not None) else None
            abs_diff = round(float(abs(am.synthetic_value - am.real_value)), 2) if signed_diff is not None else None
            
            # Metric labels and descriptions
            m_type = getattr(am, "metric_type", "pearson_correlation")
            if m_type == "pearson_correlation":
                m_label = "Pearson (r)"
                m_full = "Pearson Linear Correlation"
                pair_type = "numerical-numerical"
                m_desc = "Measures linear relationship direction and strength between continuous numerical features."
            elif m_type == "spearman_correlation":
                m_label = "Spearman (ρ)"
                m_full = "Spearman Rank Correlation"
                pair_type = "numerical-numerical"
                m_desc = "Measures monotonic rank relationship direction and strength, robust to outliers."
            else:
                m_label = "Cramér's V"
                m_full = "Cramér's V Association"
                pair_type = "categorical-categorical"
                m_desc = "Measures association strength between categorical features bounded in [0.0, 1.0]."

            # Neutral descriptive status
            if abs_diff is None:
                status = "Undefined"
                status_desc = "Could not evaluate"
            elif abs_diff < 0.05:
                status = "Preserved"
                status_desc = "Minimal change (|Δ| < 0.05)"
            elif abs_diff < 0.15:
                status = "Slight Shift"
                status_desc = f"Shift: {signed_diff:+0.2f}"
            else:
                status = "Shifted"
                status_desc = f"Shift: {signed_diff:+0.2f}"

            interp = (
                f"{m_full} between {col1} and {col2}: Reference is {r_val}, Synthetic is {s_val} (signed shift: {signed_diff:+0.2f})."
                if signed_diff is not None
                else f"{m_full} could not be computed for this pair."
            )

            assoc_rows.append({
                "index": idx,
                "feature_pair": f"{col1} ↔ {col2}",
                "column1": col1,
                "column2": col2,
                "metric_type": m_type,
                "metric_label": m_label,
                "metric_full_name": m_full,
                "pair_type": pair_type,
                "metric_description": m_desc,
                "real_value": r_val,
                "synthetic_value": s_val,
                "signed_difference": signed_diff,
                "absolute_difference": abs_diff,
                "status": status,
                "status_desc": status_desc,
                "interpretation": interp,
            })

    # Sort association pairs by absolute difference descending for Section 3 table
    assoc_rows.sort(key=lambda r: (r["absolute_difference"] if r["absolute_difference"] is not None else -1), reverse=True)
    # Re-index after sorting
    for idx, r in enumerate(assoc_rows, start=1):
        r["index"] = idx

    gfi = getattr(rep, "global_fidelity_index", {}) or {}
    integrity = getattr(rep, "domain_integrity", {}) or {}
    reliability = getattr(rep, "validation_reliability", []) or []
    findings = getattr(rep, "key_findings", []) or []

    # Synthesize plain-language executive summary from actual calculations
    high_drift_cols = []
    for r in num_rows:
        if (r.get("normalized_wasserstein_distance") or 0) >= 0.20:
            high_drift_cols.append(f"{r['column']} (W₁={r['wasserstein_distance']})")
    for r in cat_rows:
        if (r.get("tvd") or 0) >= 0.15:
            high_drift_cols.append(f"{r['column']} (TVD={r['tvd']})")
    
    if high_drift_cols:
        dist_summary = f"Distribution differences observed in {len(high_drift_cols)} feature(s), notably {', '.join(high_drift_cols[:3])}. Other evaluated features show closer alignment with reference baseline distributions."
    else:
        dist_summary = f"Marginal feature distributions closely match reference baseline distributions across all {len(feature_dists)} evaluated features (low TVD and normalized Wasserstein distance)."

    sig_shifts = [r for r in assoc_rows if r.get("absolute_difference") is not None and r["absolute_difference"] >= 0.20]
    if sig_shifts:
        sample = sig_shifts[0]
        rel_summary = f"{len(sig_shifts)} pairwise relationship(s) shifted noticeably between datasets (e.g. {sample['feature_pair']}, Δ={sample['signed_difference']:+0.2f}). Other pairwise associations were largely maintained."
    else:
        rel_summary = "Pairwise feature relationships are well preserved, with minimal correlation drift across evaluated numerical and categorical pairs."

    viol_count = integrity.get("with_violations", 0)
    aff_count = integrity.get("affected_records", 0)
    if viol_count > 0:
        integ_summary = f"{viol_count} domain integrity rule(s) recorded violations affecting {aff_count} synthetic records (e.g. call duration or uncontacted sentinel boundary constraints)."
    else:
        integ_summary = f"All {integrity.get('total_rules', 0)} evaluated domain integrity rules passed with zero detected domain violations."

    exec_summary = {
        "title": "Executive Statistical Audit Summary",
        "distributions_summary": dist_summary,
        "relationships_summary": rel_summary,
        "integrity_summary": integ_summary,
        "methodological_boundary": "Methodological Boundary: Global Fidelity measures macro marginal distribution similarity and linear feature correlations across the entire dataset. It does not evaluate localized subgroup reality coverage or privacy memorization. Local subgroup fidelity is evaluated separately in Module 2.",
    }

    created_at_str = "12 Oct 2026, 14:32"
    if session and session.get("created_at"):
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(session["created_at"].replace("Z", "+00:00"))
            created_at_str = dt.strftime("%d %b %Y, %H:%M")
        except Exception:
            created_at_str = str(session.get("created_at"))

    audit_summary = {
        "real_records": rep.reference_row_count,
        "synthetic_records": rep.synthetic_row_count,
        "features_analyzed": len(rep.numerical_metrics) + len(rep.categorical_metrics),
        "numerical_features_count": len(rep.numerical_metrics),
        "categorical_features_count": len(rep.categorical_metrics),
        "integrity_rules_count": integrity.get("total_rules", 0),
        "integrity_rules_passed": integrity.get("passed", 0),
        "integrity_rules_violations": integrity.get("with_violations", 0),
        "dataset_name": session.get("name", "Bank Marketing (bank-full)") if session else "Bank Marketing (bank-full)",
        "run_date": created_at_str,
        "duration_seconds": session.get("duration_seconds") if session else None,
        "duration": (
            (
                f"{int(session['duration_seconds']) // 60} min {int(round(session['duration_seconds'])) % 60} sec"
                if session["duration_seconds"] >= 60
                else f"{session['duration_seconds']:.1f} sec"
            )
            if (session and isinstance(session.get("duration_seconds"), (int, float)) and session["duration_seconds"] >= 0)
            else "Not recorded"
        ),
        "status": "Completed",
    }

    sum_stats = getattr(rep, "summary_statistics", {}) or {}
    return {
        "mean_categorical_tvd": round(float(np.mean(list(cat_tvd.values()))), 4) if cat_tvd else 0.0,
        "numerical_columns_count": len(rep.numerical_metrics),
        "categorical_columns_count": len(rep.categorical_metrics),
        "novel_categories_count": novel_count,
        "categorical_tvd": cat_tvd,
        "categorical_metrics": cat_rows,
        "numerical_metrics": num_rows,
        "association_metrics": assoc_rows,
        "sentinel_analysis": sentinel_info,
        "global_fidelity_index": gfi,
        "summary_statistics": sum_stats,
        "max_missing_rate_diff": sum_stats.get("max_missing_rate_diff", gfi.get("max_missing_rate_diff")),
        "max_numerical_w_norm": sum_stats.get("max_numerical_normalized_wasserstein_distance", gfi.get("max_numerical_w_norm")),
        "max_categorical_tvd": sum_stats.get("max_categorical_tvd", gfi.get("max_categorical_tvd")),
        "max_association_diff": sum_stats.get("max_association_difference", gfi.get("max_association_diff")),
        "critical_defects": gfi.get("critical_defects"),
        "domain_integrity": integrity,
        "audit_summary": audit_summary,
        "feature_distributions": feature_dists,
        "feature_relationships": assoc_rows,
        "data_integrity": integrity,
        "validation_reliability": reliability,
        "key_findings": findings,
        "executive_summary": exec_summary,
    }


# ---------------------------------------------------------------------------
# Session-Aware Queries for Frontend Consumption
# ---------------------------------------------------------------------------

def get_dataset_provenance(session_id: Optional[str] = None) -> Dict[str, Any]:
    """Return provenance metadata for the requested or active audit session."""
    session = get_session(session_id)
    if not session:
        return {
            "session_id": None,
            "session_name": "No Active Session",
            "is_benchmark": False,
            "is_holdout_established": False,
            "real_filename": "None",
            "synth_filename": "None",
            "train_rows": 0,
            "holdout_rows": 0,
            "synthetic_rows": 0,
            "feature_count": 0,
            "split_ratio": "No active session",
            "has_data": False,
            "status": "empty",
        }

    real_df = session.get("harmonized_real_df") if session.get("harmonized_real_df") is not None else session.get("real_df")
    synth_df = session.get("harmonized_synth_df") if session.get("harmonized_synth_df") is not None else session.get("synth_df")
    train_df = session.get("train_df")

    return {
        "session_id": session["id"],
        "session_name": session["name"],
        "is_benchmark": session["type"] == "benchmark",
        "is_holdout_established": session.get("is_holdout_established", False),
        "real_filename": session.get("real_filename", "Reference Dataset"),
        "synth_filename": session.get("synth_filename", "Synthetic Dataset"),
        "real_file": session.get("real_filename", "Reference Dataset"),
        "synth_file": session.get("synth_filename", "Synthetic Dataset"),
        "train_file": session.get("real_filename", "Reference Dataset"),
        "train_rows": int(len(train_df)) if train_df is not None else (int(len(real_df)) if real_df is not None else 0),
        "holdout_rows": int(len(real_df)) if real_df is not None else 0,
        "real_rows": int(len(real_df)) if real_df is not None else 0,
        "synthetic_rows": int(len(synth_df)) if synth_df is not None else 0,
        "feature_count": int(real_df.shape[1]) if real_df is not None else 0,
        "split_ratio": "80% Train / 20% Holdout" if session["type"] == "benchmark" else "User-Provided Reference vs Synthetic",
        "has_data": real_df is not None and synth_df is not None,
        "status": session.get("status", "empty"),
    }


def get_overview_kpis(session_id: Optional[str] = None) -> Dict[str, Any]:
    """Calculate executive KPI counts across candidate subgroups for the session."""
    session = get_session(session_id)
    if not session:
        return {
            "session_id": None,
            "session_name": "No Active Audit",
            "has_active_audit": False,
            "total_candidates": 0,
            "missing_count": 0,
            "underrepresented_count": 0,
            "overrepresented_count": 0,
            "divergence_count": 0,
            "equivalence_count": 0,
            "indeterminate_count": 0,
            "unsupported_count": 0,
            "status": "empty",
        }

    rep = session.get("primary_report")
    if not rep:
        return {
            "session_id": session["id"],
            "session_name": session["name"],
            "has_active_audit": False,
            "total_candidates": 0,
            "total_evaluated": 0,
            "missing_count": 0,
            "statistically_supported_missing": 0,
            "underrepresented_count": 0,
            "statistically_supported_underrepresented": 0,
            "overrepresented_count": 0,
            "statistically_supported_overrepresented": 0,
            "divergence_count": 0,
            "statistically_supported_divergence": 0,
            "equivalence_count": 0,
            "statistically_supported_equivalence": 0,
            "indeterminate_count": 0,
            "unsupported_count": 0,
            "status": session.get("status", "empty"),
        }

    kpis = _extract_report_kpis(rep)
    subgroups = rep.get("subgroup_results", [])
    return {
        "session_id": session["id"],
        "session_name": session["name"],
        "has_active_audit": True,
        "total_evaluated": len(subgroups),
        **kpis,
        "status": session.get("status", "completed"),
    }


def get_local_gaps(
    session_id: Optional[str] = None,
    status_filter: Optional[str] = None,
    dimension_filter: Optional[int] = None,
    search_query: Optional[str] = None,
    sort_by: str = "gap_p_value_adjusted_bh",
    sort_order: str = "asc",
    page: int = 1,
    page_size: int = 25,
) -> Dict[str, Any]:
    """Filter, sort, and paginate candidate subgroups for the session."""
    session = get_session(session_id)
    if not session:
        return {
            "session_id": None,
            "session_name": "No Active Session",
            "has_active_audit": False,
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
            "data": [],
            "status": "empty",
            "message": "No active audit session.",
        }

    rep = session.get("primary_report")
    if not rep:
        return {
            "session_id": session["id"],
            "session_name": session["name"],
            "has_active_audit": False,
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
            "data": [],
            "status": session.get("status", "empty"),
            "message": "Audit has not been run or completed for this session.",
        }

    ref_n = rep.get("reference_sample_size") or (len(session["real_df"]) if session.get("real_df") is not None else None)
    synth_n = rep.get("synthetic_sample_size") or (len(session["synth_df"]) if session.get("synth_df") is not None else None)

    flattened = session.get("_cached_flattened_local_gaps")
    if flattened is None:
        raw_items = rep.get("subgroup_results", [])
        flattened = []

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
                "reference_total": ref_n,
                "synthetic_total": synth_n,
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
        session["_cached_flattened_local_gaps"] = flattened

    # Filter by status
    if status_filter and status_filter.lower() != "all":
        status_list = [s.strip().lower() for s in status_filter.split(",")]
        flattened = [x for x in flattened if x["status"].lower() in status_list]

    # Filter by dimension
    if dimension_filter in [1, 2]:
        flattened = [x for x in flattened if x["dimension"] == dimension_filter]

    # Search query
    if search_query:
        q = search_query.lower().strip()
        flattened = [x for x in flattened if q in x["description"].lower() or q in x["id"].lower()]

    # Sorting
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

    total = len(flattened)
    page_size = max(1, min(page_size, 100))
    total_pages = int(np.ceil(total / page_size)) if total > 0 else 1
    page = max(1, min(page, total_pages))
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size

    return {
        "session_id": session["id"],
        "session_name": session["name"],
        "has_active_audit": True,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "reference_total": ref_n,
        "synthetic_total": synth_n,
        "items": flattened[start_idx:end_idx],
        "data": flattened[start_idx:end_idx],
    }


def get_local_gap_by_id(session_id: Optional[str], subgroup_id: str) -> Optional[Dict[str, Any]]:
    """Fetch exact detail for a single subgroup conjunction in the session."""
    session = get_session(session_id)
    if not session:
        return None
    rep = session.get("primary_report")
    if not rep:
        return None
    for item in rep.get("subgroup_results", []):
        if item.get("subgroup", {}).get("subgroup_id") == subgroup_id:
            res = dict(item)
            res["reference_total"] = rep.get("reference_sample_size") or (len(session["real_df"]) if session.get("real_df") is not None else None)
            res["synthetic_total"] = rep.get("synthetic_sample_size") or (len(session["synth_df"]) if session.get("synth_df") is not None else None)
            return res
    return None


def get_controlled_knockouts(session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Return knockout results for the session (only applicable for benchmark)."""
    session = get_session(session_id)
    if not session:
        return {"has_active_audit": False, "status": "empty", "is_custom_audit": False}
    if session.get("type") == "benchmark":
        return session.get("knockout_results")
    return {
        "is_custom_audit": True,
        "has_active_audit": True,
        "notice": "Controlled knockout experiments are pre-computed on the Bank Marketing benchmark to demonstrate ground-truth defect recovery.",
    }


def _sanitize_user_reason(raw: Any, fallback: str) -> str:
    """Return a concise, plain-language reason without leaking tracebacks or internal codes."""
    if not raw:
        return fallback
    txt = str(raw).strip()
    if not txt:
        return fallback
    low = txt.lower()
    if any(tok in low for tok in ("traceback", "file \"", "keyerror", "valueerror", "typeerror", "attributeerror", "indexerror", "runtimeerror", "exception")):
        return fallback
    if len(txt) > 220:
        txt = txt[:217].rstrip() + "..."
    return txt


def describe_module_availability(session_id: Optional[str], module_key: str) -> Dict[str, Any]:
    """Inspect actual session state and return a structured, truthful reason when results are unavailable."""
    session = get_session(session_id)
    if not session:
        return {
            "status": "unavailable",
            "status_label": "Session Unavailable",
            "reason_code": "session_not_found",
            "reason": "The requested audit session could not be found or is no longer loaded.",
            "required_action": "Select an available audit project from Profile or start a new audit.",
        }

    lifecycle = str(session.get("lifecycle_state") or session.get("status") or "").upper()
    has_real = session.get("real_df") is not None or session.get("harmonized_real_df") is not None
    has_synth = session.get("synth_df") is not None or session.get("harmonized_synth_df") is not None
    has_primary = session.get("primary_report") is not None

    if not has_real or not has_synth:
        return {
            "status": "unavailable",
            "status_label": "Missing Required Dataset",
            "reason_code": "missing_datasets",
            "reason": "The reference or synthetic dataset required for this analysis is not available in this session.",
            "required_action": "Upload both the reference and synthetic datasets before running the audit.",
        }

    if module_key == "utility":
        ur = session.get("utility_results")
        if isinstance(ur, dict) and ur:
            raw_st = str(ur.get("status") or "").lower()
            raw_reason = ur.get("reason") or ur.get("message") or ur.get("error_message")
            if raw_st in ("failed", "error"):
                return {
                    "status": raw_st,
                    "status_label": "Evaluation Failed",
                    "reason_code": ur.get("reason_code") or "evaluation_failed",
                    "reason": _sanitize_user_reason(raw_reason, "Predictive evaluation could not be completed due to a processing error."),
                    "required_action": "Review dataset column types and class balance, then re-run the audit.",
                }
            if raw_st == "skipped":
                return {
                    "status": "skipped",
                    "status_label": "Evaluation Skipped",
                    "reason_code": ur.get("reason_code") or "evaluation_skipped",
                    "reason": _sanitize_user_reason(raw_reason, "Predictive evaluation was skipped for this audit configuration."),
                    "required_action": None,
                }
            if raw_st == "ineligible":
                return {
                    "status": "ineligible",
                    "status_label": "Target Ineligible",
                    "reason_code": ur.get("reason_code") or "target_ineligible",
                    "reason": _sanitize_user_reason(raw_reason, "The selected outcome variable did not meet the requirements for predictive evaluation."),
                    "required_action": "Provide a dataset with a valid supervised outcome variable containing at least two distinct values.",
                }
            if raw_st in ("unavailable", "not_available"):
                return {
                    "status": "unavailable",
                    "status_label": "Unavailable",
                    "reason_code": ur.get("reason_code") or "no_eligible_target",
                    "reason": _sanitize_user_reason(raw_reason, "No eligible supervised target variable was identified in this dataset."),
                    "required_action": "Include a meaningful outcome column with usable predictive features if predictive evaluation is needed.",
                }
        if not has_primary and lifecycle in ("CREATED", "UPLOADED", "VALIDATED", "PENDING", ""):
            return {
                "status": "not_executed",
                "status_label": "Evaluation Not Performed",
                "reason_code": "audit_not_executed",
                "reason": "The audit has not been executed yet for this dataset pair, so predictive performance has not been computed.",
                "required_action": "Run the audit from the workflow to generate predictive utility results.",
            }
        if lifecycle in ("FAILED", "ERROR"):
            return {
                "status": "failed",
                "status_label": "Prerequisite Failed",
                "reason_code": "prerequisite_failed",
                "reason": "Predictive evaluation was not produced because the audit failed before this step completed.",
                "required_action": "Review the audit validation results and re-run the analysis.",
            }
        return {
            "status": "unavailable",
            "status_label": "Results Not Generated",
            "reason_code": "results_not_generated",
            "reason": "No predictive utility results were recorded for this audit session.",
            "required_action": "Re-run the audit to compute predictive performance when an eligible target is present.",
        }

    if module_key in ("global_fidelity", "local_coverage", "authenticity_gap"):
        if lifecycle in ("FAILED", "ERROR"):
            return {
                "status": "failed",
                "status_label": "Evaluation Failed",
                "reason_code": "prerequisite_failed",
                "reason": "This analysis could not complete because the audit encountered an error.",
                "required_action": "Check dataset validation messages and re-run the audit.",
            }
        if not has_primary and lifecycle in ("CREATED", "UPLOADED", "VALIDATED", "PENDING", ""):
            return {
                "status": "not_executed",
                "status_label": "Evaluation Not Performed",
                "reason_code": "audit_not_executed",
                "reason": "Audit evaluation has not been executed yet for this dataset pair.",
                "required_action": "Run the audit from the workflow to generate results.",
            }
        return {
            "status": "unavailable",
            "status_label": "Results Not Generated",
            "reason_code": "results_not_generated",
            "reason": "No saved results were found for this analysis in the current session.",
            "required_action": "Re-run the audit to populate this section.",
        }

    return {
        "status": "unavailable",
        "status_label": "Unavailable",
        "reason_code": "results_not_generated",
        "reason": "Results for this section are not currently available for this session.",
        "required_action": None,
    }


def get_utility_results(session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Return predictive utility evaluation benchmark or custom data with structured availability metadata."""
    session = get_session(session_id)
    if not session:
        return {"has_active_audit": False, "status": "empty", **describe_module_availability(session_id, "utility")}
    ur = session.get("utility_results")
    if isinstance(ur, dict) and ur:
        raw_st = str(ur.get("status") or "").lower()
        if raw_st in ("unavailable", "ineligible", "skipped", "failed", "error", "not_available"):
            enriched = dict(ur)
            meta = describe_module_availability(session_id, "utility")
            enriched.setdefault("status_label", meta["status_label"])
            enriched.setdefault("reason_code", meta["reason_code"])
            enriched["reason"] = meta["reason"]
            if "message" in enriched:
                enriched["message"] = meta["reason"]
            if "error_message" in enriched:
                enriched["error_message"] = meta["reason"]
            if meta.get("required_action") is not None:
                enriched.setdefault("required_action", meta["required_action"])
            return enriched
    return ur


def get_global_fidelity_summary(session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Retrieve global statistical fidelity and sentinel analysis for the session."""
    session = get_session(session_id)
    if not session:
        return {"has_active_audit": False, "status": "empty", "error": "No active session."}
    if session.get("global_fidelity_cache") is not None:
        return session["global_fidelity_cache"]

    real_df = session.get("harmonized_real_df") if session.get("harmonized_real_df") is not None else session.get("real_df")
    synth_df = session.get("harmonized_synth_df") if session.get("harmonized_synth_df") is not None else session.get("synth_df")
    if real_df is None or synth_df is None:
        return {"has_active_audit": False, "status": "empty", "error": "Datasets not loaded."}

    try:
        rep = evaluate_global_fidelity(real_df, synth_df, random_state=42)
        formatted = _format_global_fidelity_dict(rep, session=session)
        session["global_fidelity_cache"] = formatted
        return formatted
    except Exception as e:
        return {"error": True, "message": str(e)}


def get_local_reality_coverage_summary(session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Retrieve Local Reality Coverage findings, cards, and visualization data for Module 2."""
    session = get_session(session_id)
    if not session:
        return {"has_active_audit": False, "status": "empty", "error": "No active session."}
    if session.get("local_reality_coverage_cache") is not None:
        return session["local_reality_coverage_cache"]

    real_df = session.get("harmonized_real_df") if session.get("harmonized_real_df") is not None else session.get("real_df")
    synth_df = session.get("harmonized_synth_df") if session.get("harmonized_synth_df") is not None else session.get("synth_df")

    rep = session.get("primary_report")
    if rep is None:
        # Do not block single-threaded server with heavy mining on synchronous GET request
        return {
            "has_active_audit": False,
            "status": "pending_audit",
            "session_id": session["id"],
            "session_name": session.get("name", session["id"]),
            "summary_banner": {
                "headline": "Audit Not Executed",
                "subtitle": "Click 'Run Authenticity-Gap Audit' in the New Audit Workspace to evaluate candidate subgroups and representation gaps.",
                "total_regions_examined": 0,
                "regions_not_flagged": 0,
                "regions_flagged": 0,
            },
            "flagged_cards": [],
            "visualizations": {
                "representation_gap": {"ranks": [], "values": [], "full_names": []},
                "share_of_records": {"real_share_pct": 0, "synth_share_pct": 0, "note": "Audit not executed yet."},
                "real_vs_synthetic": {"labels": [], "names": [], "real_percentages": [], "synthetic_percentages": []},
                "distribution_by_category": {"categories": [], "counts": [], "percentages": []},
            },
            "key_takeaway": "No audit has been executed for this dataset pair yet. Please run the audit from the New Audit Workspace.",
        }

    real_for_m2, confirm_err = _resolve_confirmation_df(real_df, synth_df, rep)
    if confirm_err is not None:
        return confirm_err

    try:
        findings = extract_local_reality_coverage_findings(rep, real_df=real_for_m2, synth_df=synth_df)
        findings["session_id"] = session["id"]
        findings["session_name"] = session["name"]
        findings["has_active_audit"] = True
        findings["status"] = "Completed"
        if isinstance(rep, dict):
            for k in ("evaluation_mode", "is_independent_confirmation", "discovery_row_count", "confirmation_row_count", "split_ratio"):
                if k in rep:
                    findings[k] = rep[k]
        session["local_reality_coverage_cache"] = findings
        return findings
    except Exception as e:
        return {"error": True, "message": f"Failed to extract local reality coverage findings: {str(e)}"}


def get_authenticity_gap_quantification_summary(session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Retrieve Authenticity Gap Quantification findings, cards, and visualization data for Module 3."""
    session = get_session(session_id)
    if not session:
        return {"has_active_audit": False, "status": "empty", "error": "No active session."}
    if session.get("gap_quantification_cache") is not None:
        return session["gap_quantification_cache"]

    real_df = session.get("harmonized_real_df") if session.get("harmonized_real_df") is not None else session.get("real_df")
    synth_df = session.get("harmonized_synth_df") if session.get("harmonized_synth_df") is not None else session.get("synth_df")
    if real_df is None or synth_df is None:
        return {"has_active_audit": False, "status": "empty", "error": "Datasets not loaded."}

    if session.get("primary_report") is None:
        return {
            "has_active_audit": False,
            "status": "pending_audit",
            "session_id": session["id"],
            "session_name": session.get("name", session["id"]),
            "audit_summary": {
                "affected_features_count": 0,
                "total_features": 0,
                "affected_features_pct": 0,
                "summary_sentence": "Audit evaluation pending execution.",
                "gaps_identified": 0,
                "supported_by_evidence": 0,
                "need_further_review": 0,
            },
            "findings": [],
            "detailed_view": {"finding": None, "default_finding_id": None},
            "evidence_quality": [],
            "key_takeaways": [],
            "message": "Audit evaluation has not been executed yet for this dataset pair.",
        }

    # Get GFI and LRC summaries
    gfi = get_global_fidelity_summary(session_id)
    lrc = get_local_reality_coverage_summary(session_id)
    if isinstance(lrc, dict) and lrc.get("error"):
        return lrc

    rep = session.get("primary_report") if isinstance(session.get("primary_report"), dict) else {}
    real_for_m3, confirm_err = _resolve_confirmation_df(real_df, synth_df, rep)
    if confirm_err is not None:
        return confirm_err

    domain = session.get("domain", "Banking")
    try:
        from authenticity_gap.gap_quantification import quantify_authenticity_gaps
        summary = quantify_authenticity_gaps(
            real_df=real_for_m3,
            synth_df=synth_df,
            global_fidelity=gfi,
            local_coverage=lrc,
            domain=domain,
            session_id=session["id"],
        )
        summary["session_id"] = session["id"]
        summary["session_name"] = session["name"]
        summary["has_active_audit"] = True
        for k in ("evaluation_mode", "is_independent_confirmation", "discovery_row_count", "confirmation_row_count", "split_ratio"):
            if k in rep:
                summary[k] = rep[k]
        session["gap_quantification_cache"] = summary
        return summary
    except Exception as e:
        return {"error": True, "message": f"Failed to compute authenticity gap quantification: {str(e)}"}


def get_data_profiles(session_id: Optional[str] = None) -> Dict[str, Any]:
    """Return structural profiling for datasets in the session."""
    session = get_session(session_id)
    if not session:
        return {"has_active_audit": False, "status": "empty", "error": "No active session"}

    real_df = session.get("real_df")
    synth_df = session.get("synth_df")
    train_df = session.get("train_df")

    if real_df is None or synth_df is None:
        return {"has_active_audit": False, "status": session.get("status", "empty"), "error": "Datasets not loaded"}

    real_profile = profile_dataset(real_df)
    synth_profile = profile_dataset(synth_df)

    schema_rows = []
    for col in real_df.columns:
        schema_rows.append({
            "column": col,
            "train_type": str(train_df[col].dtype) if train_df is not None and col in train_df else "N/A",
            "holdout_type": str(real_df[col].dtype),
            "synth_type": str(synth_df[col].dtype) if col in synth_df else "N/A",
            "unique_values_train": int(real_df[col].nunique()),
        })

    return {
        "session_id": session["id"],
        "session_name": session["name"],
        "has_active_audit": True,
        "is_benchmark": session["type"] == "benchmark",
        "train_profile": {
            "row_count": len(train_df) if train_df is not None else len(real_df),
            "column_count": train_df.shape[1] if train_df is not None else real_df.shape[1],
            "explicit_nulls": int(train_df.isna().sum().sum()) if train_df is not None else int(real_df.isna().sum().sum()),
            "duplicate_rows": int(train_df.duplicated().sum()) if train_df is not None else int(real_df.duplicated().sum()),
        },
        "holdout_profile": {
            "row_count": real_profile.row_count,
            "column_count": real_profile.column_count,
            "explicit_nulls": sum(real_profile.explicit_missing_value_counts.values()),
            "duplicate_rows": real_profile.duplicate_row_count,
        },
        "schema": schema_rows,
        "train_preview": clean_df_preview(train_df if train_df is not None else real_df, 5),
        "holdout_preview": clean_df_preview(real_df, 5),
        "synth_preview": clean_df_preview(synth_df, 5),
    }


def get_report_file_path(session_id: Optional[str], artifact_name: str) -> Optional[Path]:
    """Return local path to benchmark JSON report files."""
    session = get_session(session_id)
    if not session:
        return None
    if session.get("type") == "benchmark":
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


def get_session_export_json(session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Return full JSON report object for custom or benchmark session."""
    session = get_session(session_id)
    if not session:
        return None
    return session.get("primary_report")


def generate_session_pdf_report(session_id: Optional[str] = None) -> Optional[io.BytesIO]:
    """Generate high-fidelity multi-page PDF audit report for custom or benchmark session."""
    session = get_session(session_id)
    if not session:
        return None
    from authenticity_gap.report.pdf_generator import generate_audit_pdf
    return generate_audit_pdf(session)


# ---------------------------------------------------------------------------
# Validation & Resolution Services (Step 2 Decision Record)
# ---------------------------------------------------------------------------

def get_validation_report(session_id: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve or compute the structured 14-case validation report for the session."""
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")

    if not session.get("validation_report"):
        if session.get("real_df") is not None and session.get("synth_df") is not None:
            session["validation_report"] = validation_service.evaluate_dataset_validation(
                session_id=session["id"],
                real_df=session["real_df"],
                synth_df=session["synth_df"],
                dataset_version=session.get("dataset_version", 1),
                domain=session.get("domain", "General"),
                source_info=session.get("source_info"),
                column_mapping=session.get("column_mapping"),
                excluded_columns=session.get("excluded_columns"),
                target_column=session.get("config", {}).get("target_column"),
            )
        else:
            return {"error": True, "message": "No dataset available in session for validation."}

    return session["validation_report"]


def apply_harmonization(session: Dict[str, Any]) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Transforms the raw uploaded real and synthetic datasets into their explicit analysis-ready
    harmonized representations:
    1. Applies column renamings to synthetic data.
    2. Applies validated type conversions.
    3. Removes excluded columns.
    4. Filters to common aligned attributes.
    Stores the harmonized DataFrames in session and updates transformation audit log.
    """
    real_df = session["real_df"]
    synth_df = session["synth_df"]
    mapping = session.get("column_mapping") or {}
    excluded = set(session.get("excluded_columns") or [])
    conversions = session.get("type_conversions") or {}
    sentinel_tokens = [str(t).strip().lower() for t in (session.get("sentinel_tokens") or []) if str(t).strip()]

    if not mapping and not conversions and not excluded and not sentinel_tokens:
        harmonized_real = real_df
        harmonized_synth = synth_df
    else:
        real_df_work = real_df.copy()
        synth_df_work = synth_df.copy()

        # 0. Symmetric opt-in sentinel normalization (applied identically to both working copies)
        if sentinel_tokens:
            token_set = set(sentinel_tokens)
            for df_w in (real_df_work, synth_df_work):
                for col in df_w.columns:
                    s = df_w[col]
                    if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
                        continue
                    mask = s.notna() & s.astype(str).str.strip().str.lower().isin(token_set)
                    if mask.any():
                        df_w.loc[mask, col] = np.nan

        # 1. Rename mapped columns
        if mapping:
            rename_dict = {s_col: r_col for s_col, r_col in mapping.items() if s_col in synth_df_work.columns}
            synth_df_work = synth_df_work.rename(columns=rename_dict)

        # 2. Type conversions
        for col, target_type in conversions.items():
            if col in synth_df_work.columns:
                try:
                    if target_type in ["int", "int64"]:
                        synth_df_work[col] = pd.to_numeric(synth_df_work[col], errors="coerce").astype("Int64")
                    elif target_type in ["float", "float64", "numeric"]:
                        synth_df_work[col] = pd.to_numeric(synth_df_work[col], errors="coerce")
                    elif target_type in ["str", "string", "category"]:
                        synth_df_work[col] = synth_df_work[col].astype(str)
                except Exception as e:
                    print(f"Warning: type conversion failed on {col} -> {target_type}: {e}")

        # 3. Exclude unaligned or user-excluded columns
        real_cols = [c for c in real_df_work.columns if c not in excluded]
        synth_cols = [c for c in synth_df_work.columns if c not in excluded]
        common_cols = [c for c in real_cols if c in synth_cols]

        harmonized_real = real_df_work[common_cols].copy() if common_cols else real_df_work[real_cols].copy()
        harmonized_synth = synth_df_work[common_cols].copy() if common_cols else synth_df_work[synth_cols].copy()

    session["harmonized_real_df"] = harmonized_real
    session["harmonized_synth_df"] = harmonized_synth

    return harmonized_real, harmonized_synth


def resolve_column_mapping(session_id: str, mapping: Dict[str, str]) -> Dict[str, Any]:
    """Explicitly map synthetic column(s) to reference column(s), recalculating validation and harmonizing data."""
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")

    session["column_mapping"] = _merge_column_mapping(session.get("column_mapping"), mapping)

    if "transformation_audit_log" not in session or session["transformation_audit_log"] is None:
        session["transformation_audit_log"] = []
    session["transformation_audit_log"].append({
        "timestamp": datetime.now().isoformat(),
        "action": "column_mapping",
        "mapping": mapping,
    })

    # Invalidate all stale analytical outputs if mapping modified
    _invalidate_session_outputs(session)

    apply_harmonization(session)

    session["validation_report"] = _evaluate_session_validation(session)
    persist_audit_session(session_id, overwrite_csvs=True)
    return session["validation_report"]


def resolve_exclude_column(session_id: str, column: str, reason: str = "User exclusion") -> Dict[str, Any]:
    """Explicitly exclude extra or unaligned column from comparison scope."""
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")

    if "excluded_columns" not in session or session["excluded_columns"] is None:
        session["excluded_columns"] = []
    if column not in session["excluded_columns"]:
        session["excluded_columns"].append(column)

    if "transformation_audit_log" not in session or session["transformation_audit_log"] is None:
        session["transformation_audit_log"] = []
    session["transformation_audit_log"].append({
        "timestamp": datetime.now().isoformat(),
        "action": "column_exclusion",
        "column": column,
        "reason": reason,
    })

    _invalidate_session_outputs(session)

    apply_harmonization(session)

    session["validation_report"] = _evaluate_session_validation(session)
    persist_audit_session(session_id, overwrite_csvs=True)
    return session["validation_report"]


def resolve_type_conversion(session_id: str, column: str, target_type: str) -> Dict[str, Any]:
    """
    Safely resolve a data type mismatch by converting a column to the specified target type.
    Validates that the conversion does not introduce unexpected missing values.
    """
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")

    synth_df = session.get("synth_df")
    if synth_df is None:
        raise ValueError("Synthetic dataset not loaded.")

    reverse_map = {v: k for k, v in (session.get("column_mapping") or {}).items()}
    synth_col_name = reverse_map.get(column, column)
    if synth_col_name not in synth_df.columns and column in synth_df.columns:
        synth_col_name = column

    if synth_col_name not in synth_df.columns:
        raise ValueError(f"Column '{column}' not found in synthetic dataset.")

    # Validate safe conversion
    target_norm = target_type.strip().lower()
    if target_norm in ["int", "int64", "float", "float64", "numeric"]:
        series_clean = synth_df[synth_col_name].dropna()
        if len(series_clean) > 0:
            converted = pd.to_numeric(series_clean, errors="coerce")
            if converted.isna().any():
                failed_count = int(converted.isna().sum())
                raise ValueError(
                    f"Cannot safely convert '{column}' to {target_type}: {failed_count} non-numeric value(s) cannot be parsed."
                )

    if "type_conversions" not in session or session["type_conversions"] is None:
        session["type_conversions"] = {}
    session["type_conversions"][synth_col_name] = target_type

    if "transformation_audit_log" not in session or session["transformation_audit_log"] is None:
        session["transformation_audit_log"] = []
    session["transformation_audit_log"].append({
        "timestamp": datetime.now().isoformat(),
        "action": "type_conversion",
        "column": synth_col_name,
        "target_type": target_type,
    })

    _invalidate_session_outputs(session)

    apply_harmonization(session)

    session["validation_report"] = _evaluate_session_validation(session)
    persist_audit_session(session_id, overwrite_csvs=True)
    return session["validation_report"]


def resolve_sentinels_with_details(session_id: str, tokens: List[str]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Opt-in symmetric sentinel missing-value normalization on working copies only.

    Returns (validation_report, refreshed_details) with no mutable scratch key on `session`.
    """
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")
    clean_tokens = sorted({str(t).strip() for t in tokens if str(t).strip()})
    if not clean_tokens:
        raise ValueError("Provide at least one non-empty sentinel token to normalize.")

    # Guard against accidental coercion of common valid categorical labels
    forbidden = {"no", "yes", "n", "y", "m", "f", "0", "1", "-1", "true", "false"}
    bad = [t for t in clean_tokens if t.lower() in forbidden]
    if bad:
        raise ValueError(f"Refusing to normalize ambiguous valid value(s) as missing sentinels: {bad}")

    with _SESSION_LOCK:
        existing = set(session.get("sentinel_tokens") or [])
        session["sentinel_tokens"] = sorted(existing | set(clean_tokens))
        session.setdefault("transformation_audit_log", []).append({
            "timestamp": datetime.now().isoformat(),
            "action": "normalize_sentinels",
            "tokens": clean_tokens,
        })
        _invalidate_session_outputs(session)

    harm_real, harm_synth = apply_harmonization(session)
    val_real, val_synth = _apply_sentinel_tokens_only(
        session["real_df"], session["synth_df"], session.get("sentinel_tokens")
    )
    val_real_prof = profile_dataset(val_real)
    val_synth_prof = profile_dataset(val_synth)
    session["schema_comparison"] = _build_schema_comparison(harm_real, harm_synth)
    session["validation_report"] = _evaluate_session_validation(
        session, real_profile=val_real_prof, synth_profile=val_synth_prof
    )
    details = _build_resolved_details(session, val_real, val_synth, val_real_prof, val_synth_prof)
    persist_audit_session(session_id, overwrite_csvs=True)
    return session["validation_report"], details


def resolve_sentinels(session_id: str, tokens: List[str]) -> Dict[str, Any]:
    """Backward-compatible wrapper returning only the updated validation_report."""
    report, _details = resolve_sentinels_with_details(session_id, tokens)
    return report


def resolve_header_row_with_details(
    session_id: str, role: str = "real", header_row: int = 1
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Promote row `header_row` (currently row 0 of parsed DataFrame) to column headers.

    Returns (validation_report, refreshed_details) with no mutable scratch key on `session`.
    """
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")
    if role not in ("real", "synthetic"):
        raise ValueError("role must be 'real' or 'synthetic'.")
    if header_row != 1:
        raise ValueError("Only promoting row 1 (index 0 of current table) is supported after ingestion.")

    key = "real_df" if role == "real" else "synth_df"
    df = session.get(key)
    if df is None or len(df) < 2:
        raise ValueError(f"Cannot promote header row on {role} dataset: insufficient rows.")

    new_cols = [str(c).strip() if str(c).strip() != "" else f"Unnamed: {i}" for i, c in enumerate(df.iloc[0].tolist())]
    # Reject duplicate promoted column names
    dups = pd.Series(new_cols).value_counts()
    dup_names = dups[dups > 1].index.tolist()
    if dup_names:
        raise ValueError(f"Promoted header row contains duplicate column names: {dup_names}")

    promoted = df.iloc[1:].copy().reset_index(drop=True)
    promoted.columns = new_cols
    # Attempt safe numeric inference per column after removing text header row
    for col in promoted.columns:
        try:
            promoted[col] = pd.to_numeric(promoted[col])
        except (ValueError, TypeError):
            pass

    with _SESSION_LOCK:
        session[key] = promoted
        session["real_row_count"] = len(session["real_df"])
        session["synth_row_count"] = len(session["synth_df"])
        session["dataset_version"] = session.get("dataset_version", 1) + 1
        session.setdefault("transformation_audit_log", []).append({
            "timestamp": datetime.now().isoformat(),
            "action": "promote_header_row",
            "role": role,
            "header_row": header_row,
        })
        _prune_stale_transforms(session)
        _invalidate_session_outputs(session)

    apply_harmonization(session)
    session["real_profile"] = profile_dataset(session["real_df"])
    session["synth_profile"] = profile_dataset(session["synth_df"])
    session["compatibility"] = check_dataset_compatibility(session["real_df"], session["synth_df"])
    session["schema_comparison"] = _build_schema_comparison(session["real_df"], session["synth_df"])
    val_real, val_synth = _apply_sentinel_tokens_only(
        session["real_df"], session["synth_df"], session.get("sentinel_tokens")
    )
    if session.get("sentinel_tokens"):
        val_real_prof = profile_dataset(val_real)
        val_synth_prof = profile_dataset(val_synth)
    else:
        val_real_prof = session["real_profile"]
        val_synth_prof = session["synth_profile"]
    session["validation_report"] = _evaluate_session_validation(
        session, real_profile=val_real_prof, synth_profile=val_synth_prof
    )
    details = _build_resolved_details(session, val_real, val_synth, val_real_prof, val_synth_prof)
    persist_audit_session(session_id, overwrite_csvs=True)
    return session["validation_report"], details


def resolve_header_row(session_id: str, role: str = "real", header_row: int = 1) -> Dict[str, Any]:
    """Backward-compatible wrapper returning only the updated validation_report."""
    report, _details = resolve_header_row_with_details(session_id, role=role, header_row=header_row)
    return report


def update_reference_metadata(session_id: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
    """
    Update established reference reality metadata (population context, sampling strategy,
    licensing, measurement units, target definition).
    """
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")

    if "reference_metadata" not in session or session["reference_metadata"] is None:
        session["reference_metadata"] = {}
    session["reference_metadata"].update(metadata)

    if "domain" in metadata and metadata["domain"]:
        session["domain"] = metadata["domain"]

    target_override = metadata.get("target_column") or session.get("config", {}).get("target_column")
    session["validation_report"] = _evaluate_session_validation(session, target_column=target_override)
    persist_audit_session(session_id)
    return session["validation_report"]


def revalidate_session(session_id: str) -> Dict[str, Any]:
    """Force revalidation calculation of active session datasets (preserving opt-in sentinel normalization)."""
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")

    session["validation_report"] = _evaluate_session_validation(session)
    persist_audit_session(session_id)
    return session["validation_report"]


def replace_session_dataset(session_id: str, role: str, file_bytes: bytes, filename: str) -> Dict[str, Any]:
    """
    Safely replace reference or synthetic dataset.
    - If analysis is running, defers/rejects replacement.
    - Validates file before mutating session; on failure, preserves previous valid data.
    - Increments dataset_version, clears stale results, and triggers revalidation.
    """
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session '{session_id}' not found.")

    if session.get("lifecycle_state") == "RUNNING":
        raise ValueError("Dataset replacement deferred: an analysis is actively running on this dataset.")

    if role not in ("real", "synthetic"):
        raise ValueError(f"Invalid dataset role '{role}'. Expected 'real' or 'synthetic'.")

    # Enforce per-file size limit & total payload limit against companion file BEFORE mutating session
    max_file_bytes = get_max_upload_bytes()
    if len(file_bytes) > max_file_bytes:
        raise ValueError(f"File size exceeds maximum permitted limit ({max_file_bytes // (1024*1024)} MB).")

    companion_path_key = "synth_csv_path" if role == "real" else "real_csv_path"
    companion_size = 0
    cp = session.get(companion_path_key)
    if cp and Path(cp).exists():
        try:
            companion_size = Path(cp).stat().st_size
        except OSError:
            companion_size = 0
    max_total_bytes = get_max_total_upload_bytes()
    if (len(file_bytes) + companion_size) > max_total_bytes:
        raise ValueError(
            f"Combined dataset size ({(len(file_bytes) + companion_size) / (1024*1024):.1f} MB) "
            f"exceeds the total limit ({max_total_bytes // (1024*1024)} MB)."
        )

    # Parse and validate candidate file before touching existing state
    new_df = parse_uploaded_file(file_bytes, filename)
    companion_df = session.get("synth_df" if role == "real" else "real_df")
    est_ram_bytes = _estimate_df_ram_bytes(new_df) + _estimate_df_ram_bytes(companion_df)
    max_ram_bytes = get_max_estimated_ram_bytes()
    if est_ram_bytes > max_ram_bytes:
        del new_df
        import gc as _gc_rep
        _gc_rep.collect()
        raise ValueError(
            f"Estimated dataset memory ({est_ram_bytes / (1024*1024):.1f} MB) exceeds the server safety limit "
            f"({max_ram_bytes // (1024*1024)} MB). Reduce row/column count or deploy on a higher-RAM plan."
        )

    with _SESSION_LOCK:
        if role == "real":
            session["real_df"] = new_df
            session["real_filename"] = filename
            session["real_row_count"] = len(new_df)
        else:
            session["synth_df"] = new_df
            session["synth_filename"] = filename
            session["synth_row_count"] = len(new_df)

        # Increment dataset version (Section 8.4 & 8.7)
        session["dataset_version"] = session.get("dataset_version", 1) + 1
        _prune_stale_transforms(session)

        # Invalidate all stale analytical outputs
        _invalidate_session_outputs(session)
        session["lifecycle_state"] = "VALIDATED"
        session["status"] = "validated"

    # Re-harmonize working datasets
    apply_harmonization(session)

    # Re-profile & rebuild schema comparison
    session["real_profile"] = profile_dataset(session["real_df"])
    session["synth_profile"] = profile_dataset(session["synth_df"])
    session["compatibility"] = check_dataset_compatibility(session["real_df"], session["synth_df"])
    session["schema_comparison"] = _build_schema_comparison(session["real_df"], session["synth_df"])

    # Revalidate (respecting any opt-in sentinel_tokens; reusing profiles when raw)
    if session.get("sentinel_tokens"):
        val_real, val_synth = _apply_sentinel_tokens_only(
            session["real_df"], session["synth_df"], session.get("sentinel_tokens")
        )
        val_real_prof = profile_dataset(val_real)
        val_synth_prof = profile_dataset(val_synth)
    else:
        val_real_prof = session["real_profile"]
        val_synth_prof = session["synth_profile"]
    session["validation_report"] = _evaluate_session_validation(
        session,
        real_profile=val_real_prof,
        synth_profile=val_synth_prof,
    )

    persist_audit_session(session_id, overwrite_csvs=True)
    return {
        "status": "replaced",
        "dataset_version": session["dataset_version"],
        "validation_report": session["validation_report"],
        "schema_comparison": session["schema_comparison"],
        "real_profile": _format_profile_dict(session["real_df"], session["real_profile"]),
        "synth_profile": _format_profile_dict(session["synth_df"], session["synth_profile"]),
    }


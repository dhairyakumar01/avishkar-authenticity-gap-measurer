"""Optional durable PostgreSQL persistence backend for Avishkar audit sessions.

Design goals:
- Zero external dependency or connection attempt unless `DATABASE_URL` is set.
- Lightweight metadata stored separately (`metadata_json JSONB`) from compressed
  full audit payloads (`payload_gzip BYTEA`), keeping Profile History fast and
  RAM usage bounded even with dozens of large audits on constrained Free Tier hosts.
- Safe automatic table initialization (`CREATE TABLE IF NOT EXISTS`).
- Local filesystem (`data/history/<session_id>/session.json`) continues to work
  identically as the primary cache and default local backend.
"""
from __future__ import annotations

import gzip
import json
import os
import threading
from typing import Any, Callable, Dict, List, Optional

_INIT_LOCK = threading.Lock()
_SCHEMA_INITIALIZED = False
_LAST_ERROR: Optional[str] = None


def _get_database_url() -> str:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://"):]
    return raw


def is_postgres_enabled() -> bool:
    """Return True when DATABASE_URL is configured and psycopg is importable."""
    dsn = _get_database_url()
    if not dsn or not dsn.startswith("postgresql://"):
        return False
    try:
        import psycopg  # noqa: F401
        return True
    except ImportError:
        return False


def get_backend_name() -> str:
    return "postgres" if is_postgres_enabled() else "filesystem"


def get_last_error() -> Optional[str]:
    return _LAST_ERROR


def _connect():
    import psycopg
    dsn = _get_database_url()
    return psycopg.connect(dsn, connect_timeout=10)


def ensure_schema() -> bool:
    """Ensure the single session storage table exists. Safe to call repeatedly."""
    global _SCHEMA_INITIALIZED, _LAST_ERROR
    if not is_postgres_enabled():
        return False
    if _SCHEMA_INITIALIZED:
        return True
    with _INIT_LOCK:
        if _SCHEMA_INITIALIZED:
            return True
        try:
            with _connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS avishkar_audit_sessions (
                            session_id TEXT PRIMARY KEY,
                            name TEXT,
                            domain TEXT,
                            status TEXT,
                            lifecycle_state TEXT,
                            overall_status TEXT,
                            created_at TEXT,
                            metadata_json JSONB NOT NULL,
                            payload_gzip BYTEA,
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        )
                        """
                    )
                    cur.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_avishkar_sessions_updated
                        ON avishkar_audit_sessions (updated_at DESC)
                        """
                    )
                conn.commit()
            _SCHEMA_INITIALIZED = True
            _LAST_ERROR = None
            return True
        except Exception as exc:
            _LAST_ERROR = str(exc)
            print(f"Warning: Postgres persistence schema init failed: {exc}")
            return False


def build_session_metadata(
    data: Dict[str, Any],
    kpi_extractor: Optional[Callable[[Dict[str, Any]], Dict[str, int]]] = None,
) -> Dict[str, Any]:
    """Build a compact (<2 KB) metadata summary safe to hold in RAM for Profile History."""
    sid = str(data.get("id") or data.get("session_id") or "")
    progress = data.get("progress") if isinstance(data.get("progress"), dict) else None
    mods = progress.get("modules") if isinstance(progress, dict) else None
    if not mods and isinstance(data.get("utility_results"), dict):
        if str(data["utility_results"].get("status") or "").lower() == "failed":
            mods = {"predictive_performance": "failed"}

    kpis = None
    if data.get("status") == "completed" and data.get("primary_report") and kpi_extractor is not None:
        try:
            kpis = kpi_extractor(data["primary_report"])
        except Exception:
            kpis = None

    return {
        "id": sid,
        "session_id": sid,
        "name": data.get("name", sid),
        "domain": data.get("domain", "General"),
        "type": data.get("type", "custom"),
        "status": data.get("status", "pending"),
        "lifecycle_state": data.get("lifecycle_state", "EMPTY"),
        "overall_status": data.get("overall_status"),
        "module_statuses": mods,
        "created_at": data.get("created_at"),
        "real_rows": int(data.get("real_row_count") or data.get("real_rows") or 0),
        "synth_rows": int(data.get("synth_row_count") or data.get("synth_rows") or 0),
        "real_filename": data.get("real_filename", "Reference"),
        "synth_filename": data.get("synth_filename", "Synthetic"),
        "source_info": data.get("source_info"),
        "kpis": kpis,
        "is_holdout_established": bool(data.get("is_holdout_established", False)),
    }


def save_session_record(
    session_id: str,
    metadata: Dict[str, Any],
    payload_dict: Dict[str, Any],
) -> bool:
    """Upsert metadata + gzip-compressed full payload into PostgreSQL when enabled."""
    global _LAST_ERROR
    if not ensure_schema():
        return False
    try:
        raw_bytes = json.dumps(payload_dict, separators=(",", ":"), allow_nan=False).encode("utf-8")
        compressed = gzip.compress(raw_bytes, compresslevel=6)
        meta_json = json.dumps(metadata, separators=(",", ":"), allow_nan=False)
        with _connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO avishkar_audit_sessions (
                        session_id, name, domain, status, lifecycle_state,
                        overall_status, created_at, metadata_json, payload_gzip, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, NOW())
                    ON CONFLICT (session_id) DO UPDATE SET
                        name = EXCLUDED.name,
                        domain = EXCLUDED.domain,
                        status = EXCLUDED.status,
                        lifecycle_state = EXCLUDED.lifecycle_state,
                        overall_status = EXCLUDED.overall_status,
                        created_at = EXCLUDED.created_at,
                        metadata_json = EXCLUDED.metadata_json,
                        payload_gzip = EXCLUDED.payload_gzip,
                        updated_at = NOW()
                    """,
                    (
                        session_id,
                        metadata.get("name"),
                        metadata.get("domain"),
                        metadata.get("status"),
                        metadata.get("lifecycle_state"),
                        metadata.get("overall_status"),
                        metadata.get("created_at"),
                        meta_json,
                        compressed,
                    ),
                )
            conn.commit()
        _LAST_ERROR = None
        return True
    except Exception as exc:
        _LAST_ERROR = str(exc)
        print(f"Warning: Postgres save failed for {session_id}: {exc}")
        return False


def list_session_metadata(limit: int = 200) -> List[Dict[str, Any]]:
    """Return compact metadata dicts ordered newest-first from PostgreSQL."""
    global _LAST_ERROR
    if not ensure_schema():
        return []
    try:
        with _connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT metadata_json
                    FROM avishkar_audit_sessions
                    ORDER BY updated_at DESC
                    LIMIT %s
                    """,
                    (int(max(1, limit)),),
                )
                rows = cur.fetchall()
        out: List[Dict[str, Any]] = []
        for (meta_val,) in rows:
            if isinstance(meta_val, dict):
                out.append(meta_val)
            elif isinstance(meta_val, str):
                out.append(json.loads(meta_val))
        _LAST_ERROR = None
        return out
    except Exception as exc:
        _LAST_ERROR = str(exc)
        print(f"Warning: Postgres metadata list failed: {exc}")
        return []


def load_session_payload(session_id: str) -> Optional[Dict[str, Any]]:
    """Fetch and decompress full persisted session JSON from PostgreSQL."""
    global _LAST_ERROR
    if not ensure_schema():
        return None
    try:
        with _connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT payload_gzip FROM avishkar_audit_sessions WHERE session_id = %s",
                    (session_id,),
                )
                row = cur.fetchone()
        if not row or row[0] is None:
            return None
        raw = gzip.decompress(bytes(row[0]))
        data = json.loads(raw.decode("utf-8"))
        _LAST_ERROR = None
        return data if isinstance(data, dict) else None
    except Exception as exc:
        _LAST_ERROR = str(exc)
        print(f"Warning: Postgres payload load failed for {session_id}: {exc}")
        return None


def reset_schema_flag_for_tests() -> None:
    """Reset initialization flag for isolated unit tests."""
    global _SCHEMA_INITIALIZED, _LAST_ERROR
    _SCHEMA_INITIALIZED = False
    _LAST_ERROR = None

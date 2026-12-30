"""
Flask REST API route blueprints for Avishkar web application.
Supports multi-session dataset upload, interactive schema validation,
and real-time local gap analysis.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from flask import Blueprint, jsonify, request, send_file, Response

from authenticity_gap.web import services
from authenticity_gap.web.json_utils import sanitize_for_json

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _parse_json_dict_body(allow_empty: bool = False):
    """Parse and require a JSON object (dict) body for parameter-bearing POST routes."""
    raw = request.get_data(cache=True)
    if not raw or not raw.strip():
        if allow_empty:
            return {}, None
        return None, (
            jsonify({
                "error": True,
                "message": "Invalid or missing JSON request body; expected a JSON object.",
            }),
            400,
        )
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None, (
            jsonify({
                "error": True,
                "message": "Invalid JSON request body; expected a JSON object.",
            }),
            400,
        )
    return payload, None


# ---------------------------------------------------------------------------
# Session & Ingestion Management Endpoints
# ---------------------------------------------------------------------------

@api_bp.route("/audit/sessions", methods=["GET"])
def list_audit_sessions():
    """List all available benchmark and user-created audit sessions."""
    return jsonify({
        "active_session_id": services.get_active_session_id(),
        "sessions": services.get_audit_sessions_list(),
        "persistence_backend": services.get_persistence_backend(),
        "durable_persistence": services.is_durable_persistence_enabled(),
    })


@api_bp.route("/audit/switch/<session_id>", methods=["POST"])
def switch_active_session(session_id: str):
    """Switch active session context for the UI."""
    if str(session_id).lower() in ["none", "null", "reset", "clear"]:
        services.set_active_session_id(None)
        return jsonify({
            "status": "success",
            "active_session_id": None,
            "session": "None",
        })
    success = services.set_active_session_id(session_id)
    if not success:
        return jsonify({"error": True, "message": f"Session '{session_id}' not found."}), 404
    active_sess = services.get_session(session_id)
    return jsonify({
        "status": "success",
        "active_session_id": services.get_active_session_id(),
        "session": active_sess["name"] if active_sess else "Unknown",
    })


@api_bp.route("/audit/reset", methods=["POST"])
def reset_workspace():
    """Reset workspace to clean empty initial state with no active session."""
    services.set_active_session_id(None)
    return jsonify({
        "status": "success",
        "active_session_id": None,
        "message": "Workspace reset to clean initial state.",
    })



@api_bp.route("/audit/upload", methods=["POST"])
def upload_datasets():
    """
    Upload real reference and synthetic datasets.
    Accepts multipart/form-data:
    - real_file: FileStorage
    - synth_file: FileStorage
    - audit_name: Optional[str]
    - domain: Optional[str]
    - source_info: Optional[str] (JSON or label)
    - real_delimiter: Optional[str]
    - synth_delimiter: Optional[str]
    - is_holdout_established: Optional[bool]
    """
    real_file = request.files.get("real_file")
    cached_ref_path = request.form.get("cached_reference_path")
    synth_file = request.files.get("synth_file")

    if not synth_file or not synth_file.filename:
        return jsonify({"error": True, "message": "Synthetic dataset file ('synth_file') must be provided."}), 400

    if not real_file and not cached_ref_path:
        return jsonify({"error": True, "message": "A reference dataset must be provided (either 'real_file' or 'cached_reference_path')."}), 400

    if real_file:
        if not real_file.filename:
            return jsonify({"error": True, "message": "Reference file must have a non-empty filename."}), 400
        real_filename = real_file.filename
        real_bytes = real_file.read()
    else:
        from authenticity_gap.web import huggingface_service
        if "\x00" in cached_ref_path:
            return jsonify({"error": True, "message": "Invalid or expired cached reference dataset path."}), 400
        try:
            p = Path(cached_ref_path).resolve()
            cache_root = huggingface_service.CACHE_DIR.resolve()
            is_safe = p.is_relative_to(cache_root) and p.is_file()
        except (ValueError, OSError):
            is_safe = False
        if not is_safe:
            return jsonify({"error": True, "message": "Invalid or expired cached reference dataset path."}), 400
        real_filename = request.form.get("cached_reference_filename") or p.name
        real_bytes = p.read_bytes()

    audit_name = request.form.get("audit_name", "")
    domain = request.form.get("domain", "")
    source_info_raw = request.form.get("source_info")
    source_info = None
    if source_info_raw:
        try:
            source_info = json.loads(source_info_raw)
        except Exception:
            source_info = {"source": source_info_raw}

    real_delim = request.form.get("real_delimiter") or None
    synth_delim = request.form.get("synth_delimiter") or None
    is_holdout = request.form.get("is_holdout_established", "false").lower() in ["true", "1", "yes"]

    try:
        synth_bytes = synth_file.read()
        synth_filename = synth_file.filename

        max_total_bytes = services.get_max_total_upload_bytes()
        if (len(real_bytes) + len(synth_bytes)) > max_total_bytes:
            return jsonify({
                "error": True,
                "message": (
                    f"Combined upload size ({(len(real_bytes) + len(synth_bytes)) / (1024*1024):.1f} MB) "
                    f"exceeds the {max_total_bytes // (1024*1024)} MB total server limit."
                ),
            }), 413

        ingest_res = services.create_and_ingest_custom_audit(
            audit_name=audit_name,
            real_file_bytes=real_bytes,
            real_filename=real_filename,
            synth_file_bytes=synth_bytes,
            synth_filename=synth_filename,
            domain=domain,
            source_info=source_info,
            real_delimiter=real_delim,
            synth_delimiter=synth_delim,
            is_holdout_established=is_holdout,
        )
        del real_bytes, synth_bytes
        return jsonify(ingest_res), 201
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except MemoryError:
        return jsonify({"error": True, "message": "Dataset exceeded available server memory during ingestion."}), 413
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Dataset ingestion failed for %s / %s", real_filename, getattr(synth_file, "filename", ""))
        return jsonify({"error": True, "message": "Failed to ingest datasets. Please verify the file format and try again."}), 500


# ---------------------------------------------------------------------------
# Validation & Issues Center Endpoints (Step 2 Decision Record)
# ---------------------------------------------------------------------------

@api_bp.route("/validation/report", methods=["GET"])
def validation_report():
    """Retrieve structured 14-case validation report for active or specified session."""
    session_id = request.args.get("session_id") or services.get_active_session_id()
    if not session_id:
        return jsonify({"error": True, "message": "No active audit session selected."}), 400

    try:
        with services.pin_session(session_id):
            report = services.get_validation_report(session_id)
        return jsonify({"status": "ok", "validation_report": report, **report})
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 404
    except Exception as e:
        return jsonify({"error": True, "message": f"Failed to retrieve validation report: {str(e)}"}), 500


@api_bp.route("/validation/resolve/mapping", methods=["POST"])
def resolve_column_mapping():
    """Confirm semantic column mapping between synthetic and reference dataset."""
    payload, err_resp = _parse_json_dict_body(allow_empty=False)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or services.get_active_session_id()
    mapping = payload.get("mapping", {})

    if not session_id:
        return jsonify({"error": True, "message": "Missing 'session_id'."}), 400
    if not mapping or not isinstance(mapping, dict):
        return jsonify({"error": True, "message": "Expected non-empty 'mapping' object."}), 400

    try:
        with services.pin_session(session_id):
            updated_report = services.resolve_column_mapping(session_id, mapping)
            sess = services.get_session(session_id)
            col_mapping = dict(sess.get("column_mapping", {})) if sess else mapping
        return jsonify({
            "status": "resolved",
            "validation_report": updated_report,
            "column_mapping": col_mapping,
        })
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"error": True, "message": f"Mapping resolution failed: {str(e)}"}), 500


@api_bp.route("/validation/resolve/exclude", methods=["POST"])
def resolve_exclude_column():
    """Confirm exclusion of extra/unaligned column from comparison scope."""
    payload, err_resp = _parse_json_dict_body(allow_empty=False)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or services.get_active_session_id()
    column = payload.get("column")

    if not session_id or not column:
        return jsonify({"error": True, "message": "Missing 'session_id' or 'column'."}), 400

    try:
        with services.pin_session(session_id):
            updated_report = services.resolve_exclude_column(session_id, column)
            sess = services.get_session(session_id)
            excluded = list(sess.get("excluded_columns", [])) if sess else [column]
        return jsonify({
            "status": "resolved",
            "validation_report": updated_report,
            "excluded_columns": excluded,
        })
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"error": True, "message": f"Exclusion resolution failed: {str(e)}"}), 500


@api_bp.route("/validation/resolve/type", methods=["POST"])
def resolve_column_type():
    """Safely convert synthetic column data type to match reference schema."""
    payload, err_resp = _parse_json_dict_body(allow_empty=False)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or services.get_active_session_id()
    column = payload.get("column")
    target_type = payload.get("target_type") or "numeric"

    if not session_id or not column:
        return jsonify({"error": True, "message": "Missing 'session_id' or 'column'."}), 400

    try:
        with services.pin_session(session_id):
            updated_report = services.resolve_type_conversion(session_id, column, target_type)
            sess = services.get_session(session_id)
            conversions = dict(sess.get("type_conversions", {})) if sess else {column: target_type}
        return jsonify({
            "status": "resolved",
            "validation_report": updated_report,
            "type_conversions": conversions,
        })
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"error": True, "message": f"Type conversion failed: {str(e)}"}), 500


@api_bp.route("/validation/resolve/sentinels", methods=["POST"])
def resolve_sentinels_route():
    """Opt-in symmetric sentinel missing-value normalization on working copies."""
    payload, err_resp = _parse_json_dict_body(allow_empty=False)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or services.get_active_session_id()
    tokens = payload.get("tokens")

    if not session_id or not isinstance(tokens, list) or not tokens:
        return jsonify({"error": True, "message": "Missing 'session_id' or non-empty 'tokens' list."}), 400

    try:
        with services.pin_session(session_id):
            updated_report, details = services.resolve_sentinels_with_details(session_id, tokens)
            resp_payload = {
                "status": "resolved",
                "validation_report": updated_report,
                **details,
            }
        return jsonify(resp_payload)
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"error": True, "message": f"Sentinel normalization failed: {str(e)}"}), 500


@api_bp.route("/validation/resolve/header-row", methods=["POST"])
def resolve_header_row_route():
    """Promote misplaced header row (row 1) on the specified dataset working copy."""
    payload, err_resp = _parse_json_dict_body(allow_empty=False)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or services.get_active_session_id()
    role = payload.get("role") or "real"
    raw_header_row = payload.get("header_row", 1)

    if not session_id:
        return jsonify({"error": True, "message": "Missing 'session_id'."}), 400
    if isinstance(raw_header_row, bool):
        return jsonify({"error": True, "message": "Invalid 'header_row': must be integer 1."}), 400
    try:
        if isinstance(raw_header_row, float):
            if not raw_header_row.is_integer():
                raise ValueError("non-integer float")
            header_row = int(raw_header_row)
        elif isinstance(raw_header_row, int):
            header_row = raw_header_row
        elif isinstance(raw_header_row, str) and raw_header_row.strip().lstrip("+-").isdigit():
            header_row = int(raw_header_row.strip())
        else:
            raise ValueError("invalid header_row type")
    except (ValueError, TypeError):
        return jsonify({"error": True, "message": f"Invalid 'header_row' value {raw_header_row!r}: must be integer 1."}), 400

    try:
        with services.pin_session(session_id):
            updated_report, details = services.resolve_header_row_with_details(session_id, role=role, header_row=header_row)
            resp_payload = {
                "status": "resolved",
                "validation_report": updated_report,
                **details,
            }
        return jsonify(resp_payload)
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"error": True, "message": f"Header row promotion failed: {str(e)}"}), 500


@api_bp.route("/reference/reality", methods=["GET"])
def get_reference_reality():
    """Retrieve established reference reality specification, observed facts, and tier statuses."""
    session_id = request.args.get("session_id") or services.get_active_session_id()
    if not session_id:
        return jsonify({"error": True, "message": "No active audit session selected."}), 400

    try:
        with services.pin_session(session_id):
            report = services.get_validation_report(session_id)
            sess = services.get_session(session_id)
            tx_log = list(sess.get("transformation_audit_log", [])) if sess else []
        return jsonify({
            "status": "ok",
            "reference_reality": report.get("reference_reality", {}),
            "tier_statuses": report.get("tier_statuses", {}),
            "harmonization_summary": report.get("harmonization_summary", {}),
            "transformation_audit_log": tx_log,
        })
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 404
    except Exception as e:
        return jsonify({"error": True, "message": f"Failed to retrieve reference reality: {str(e)}"}), 500


@api_bp.route("/reference/metadata", methods=["POST"])
def update_reference_metadata():
    """Update reference reality declared metadata (population context, licensing, sampling)."""
    payload, err_resp = _parse_json_dict_body(allow_empty=False)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or services.get_active_session_id()
    metadata = payload.get("metadata", {})

    if not session_id:
        return jsonify({"error": True, "message": "Missing 'session_id'."}), 400
    if not isinstance(metadata, dict):
        return jsonify({"error": True, "message": "Expected 'metadata' to be a JSON object."}), 400

    try:
        with services.pin_session(session_id):
            updated_report = services.update_reference_metadata(session_id, metadata)
        return jsonify({
            "status": "updated",
            "validation_report": updated_report,
            "reference_reality": updated_report.get("reference_reality", {}),
        })
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"error": True, "message": f"Failed to update reference metadata: {str(e)}"}), 500


@api_bp.route("/validation/revalidate", methods=["POST"])
def revalidate_datasets():
    """Recalculate 14-case validation rules and analysis readiness."""
    payload, err_resp = _parse_json_dict_body(allow_empty=True)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or services.get_active_session_id()

    if not session_id:
        return jsonify({"error": True, "message": "Missing 'session_id'."}), 400

    try:
        with services.pin_session(session_id):
            updated_report = services.revalidate_session(session_id)
        return jsonify({"status": "revalidated", "validation_report": updated_report})
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"error": True, "message": f"Revalidation failed: {str(e)}"}), 500


@api_bp.route("/validation/replace-dataset", methods=["POST"])
def replace_dataset():
    """Safely replace a dataset in the active session, creating a new dataset version."""
    session_id = request.form.get("session_id") or services.get_active_session_id()
    role = request.form.get("role")  # "real" or "synthetic"
    file = request.files.get("file")

    if not session_id or not role or not file or not file.filename:
        return jsonify({"error": True, "message": "Requires 'session_id', 'role' ('real'/'synthetic'), and 'file'."}), 400

    try:
        file_bytes = file.read()
        max_file_bytes = services.get_max_upload_bytes()
        if len(file_bytes) > max_file_bytes:
            return jsonify({
                "error": True,
                "message": f"File size exceeds maximum permitted limit ({max_file_bytes // (1024*1024)} MB).",
            }), 413
        with services.pin_session(session_id):
            res = services.replace_session_dataset(session_id, role, file_bytes, file.filename)
        return jsonify(res)
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except MemoryError:
        return jsonify({"error": True, "message": "Dataset exceeded available server memory during replacement."}), 413
    except Exception as e:
        return jsonify({"error": True, "message": f"Dataset replacement failed: {str(e)}"}), 500


# ---------------------------------------------------------------------------
# Dynamic Public Reference Discovery (Hugging Face Hub Integration)
# ---------------------------------------------------------------------------

@api_bp.route("/public-datasets/search", methods=["GET"])
def search_public_datasets():
    """Dynamically query Hugging Face Hub for public tabular reference datasets."""
    domain = request.args.get("domain", "General")
    query = request.args.get("query")
    limit = int(request.args.get("limit", 15))

    try:
        from authenticity_gap.web import huggingface_service
        candidates = huggingface_service.search_public_tabular_datasets(
            domain=domain, query=query, limit=limit
        )
        return jsonify({
            "status": "success",
            "domain": domain,
            "count": len(candidates),
            "candidates": candidates,
        })
    except Exception as e:
        return jsonify({"error": True, "message": f"Dataset discovery failed: {str(e)}"}), 502


@api_bp.route("/public-datasets/inspect", methods=["GET"])
def inspect_public_dataset():
    """Inspect files in a Hugging Face repository to check available tabular formats and size limits."""
    repo_id = request.args.get("repo_id")
    if not repo_id or repo_id.strip() in ("", "undefined", "null"):
        return jsonify({"error": True, "message": "Missing or invalid 'repo_id' query parameter."}), 400

    try:
        from authenticity_gap.web import huggingface_service
        inspection = huggingface_service.inspect_repository_files(repo_id=repo_id)
        return jsonify({
            "status": "success",
            "inspection": inspection,
        })
    except Exception as e:
        return jsonify({"error": True, "message": f"Failed to inspect repository: {str(e)}"}), 500


@api_bp.route("/public-datasets/retrieve", methods=["POST"])
def retrieve_public_dataset():
    """Safely download selected tabular reference data file from Hugging Face Hub."""
    payload, err_resp = _parse_json_dict_body(allow_empty=False)
    if err_resp is not None:
        return err_resp
    repo_id = payload.get("repo_id")
    file_path = payload.get("file_path")

    if not repo_id:
        return jsonify({"error": True, "message": "Missing 'repo_id' in request body."}), 400

    try:
        from authenticity_gap.web import huggingface_service
        file_bytes, filename, metadata = huggingface_service.retrieve_reference_dataset_file(
            repo_id=repo_id, file_path=file_path
        )
        return jsonify({
            "status": "success",
            "filename": filename,
            "size_bytes": len(file_bytes),
            "metadata": metadata,
        })
    except Exception as e:
        return jsonify({"error": True, "message": f"Dataset retrieval failed: {str(e)}"}), 500


@api_bp.route("/audit/run", methods=["POST"])
def run_audit():
    """
    Execute full scientific evaluation on the active session's uploaded datasets.
    Accepts JSON body:
    - session_id: Optional[str]
    - column_mapping: Optional[Dict[str, str]]
    - max_dimension: Optional[int] (1 or 2)
    - min_support: Optional[int]
    - equivalence_delta: Optional[float]
    - target_column: Optional[str]
    - positive_label: Optional[Any]
    """
    payload, err_resp = _parse_json_dict_body(allow_empty=True)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or request.args.get("session_id") or services.get_active_session_id()

    col_mapping = payload.get("column_mapping")
    max_dim = int(payload.get("max_dimension", 2))
    min_supp = int(payload.get("min_support", 10))
    eq_delta = float(payload.get("equivalence_delta", 0.015))
    target_col = payload.get("target_column") or None
    pos_label = payload.get("positive_label")
    if pos_label == "":
        pos_label = None
    async_mode = bool(payload.get("async_mode", False))
    auto_discover_raw = payload.get("auto_discover_target", False)
    auto_discover = (
        auto_discover_raw
        if isinstance(auto_discover_raw, bool)
        else str(auto_discover_raw).strip().lower() not in ("0", "false", "no")
    )

    try:
        if async_mode:
            status_code, res = services.start_audit_analysis_async(
                session_id=session_id,
                column_mapping=col_mapping,
                max_dimension=max_dim,
                min_support=min_supp,
                equivalence_delta=eq_delta,
                target_column=target_col,
                positive_label=pos_label,
                auto_discover_target=auto_discover,
            )
            return jsonify(res), status_code
        with services.pin_session(session_id):
            res = services.execute_audit_analysis(
                session_id=session_id,
                column_mapping=col_mapping,
                max_dimension=max_dim,
                min_support=min_supp,
                equivalence_delta=eq_delta,
                target_column=target_col,
                positive_label=pos_label,
                auto_discover_target=auto_discover,
            )
        return jsonify(res)
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"error": True, "message": f"Audit execution failed: {str(e)}"}), 500


@api_bp.route("/audit/status", methods=["GET"])
def audit_status():
    """Retrieve audit execution lifecycle state, progress, and error status."""
    session_id = request.args.get("session_id") or services.get_active_session_id()
    return jsonify(services.get_audit_status(session_id))


# ---------------------------------------------------------------------------
# Core Analysis & Presentation Endpoints (Session-Aware)
# ---------------------------------------------------------------------------

@api_bp.route("/dataset/provenance", methods=["GET"])
def dataset_provenance():
    """Dataset sample sizes, dimensions, and split validation status."""
    session_id = request.args.get("session_id")
    return jsonify(services.get_dataset_provenance(session_id))


@api_bp.route("/overview/kpis", methods=["GET"])
def overview_kpis():
    """Summary counts of candidate subgroups across classification statuses."""
    session_id = request.args.get("session_id")
    return jsonify(services.get_overview_kpis(session_id))


@api_bp.route("/local-gaps", methods=["GET"])
def local_gaps():
    """Search, filter, sort, and paginate candidate subgroups."""
    session_id = request.args.get("session_id")
    status_filter = request.args.get("status", "all")
    dimension_arg = request.args.get("dimension")
    dimension_filter = int(dimension_arg) if dimension_arg and dimension_arg.isdigit() else None
    search_query = request.args.get("search")
    sort_by = request.args.get("sort_by", "gap_p_value_adjusted_bh")
    sort_order = request.args.get("sort_order", "asc")
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("page_size", 25))

    results = services.get_local_gaps(
        session_id=session_id,
        status_filter=status_filter,
        dimension_filter=dimension_filter,
        search_query=search_query,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )
    return jsonify(results)


@api_bp.route("/local-gaps/<path:subgroup_id>", methods=["GET"])
def local_gap_detail(subgroup_id: str):
    """Retrieve full statistical report for a single subgroup conjunction."""
    session_id = request.args.get("session_id")
    detail = services.get_local_gap_by_id(session_id, subgroup_id)
    if not detail:
        return jsonify({"error": True, "message": f"Subgroup '{subgroup_id}' not found."}), 404
    return jsonify(detail)


@api_bp.route("/local-reality-coverage/summary", methods=["GET"])
def local_reality_coverage_summary():
    """Retrieve high-level Local Reality Coverage overview, flagged cards, and charts for Module 2."""
    session_id = request.args.get("session_id")
    summary = services.get_local_reality_coverage_summary(session_id)
    if summary is None:
        return jsonify({"error": True, "message": "No active session or data available."}), 404
    return jsonify(summary)


@api_bp.route("/authenticity-gap/summary", methods=["GET"])
def authenticity_gap_summary():
    """Retrieve Module 3 Authenticity Gap Quantification overview, findings, and distribution charts."""
    session_id = request.args.get("session_id")
    summary = services.get_authenticity_gap_quantification_summary(session_id)
    if summary is None:
        return jsonify({"error": True, "message": "No active session or data available."}), 404
    return jsonify(summary)


@api_bp.route("/controlled-experiments/knockouts", methods=["GET"])
def controlled_knockouts():
    """Ground truth Defect A and Defect B experimental recovery data."""
    session_id = request.args.get("session_id")
    data = services.get_controlled_knockouts(session_id)
    if not data:
        return jsonify({"error": True, "message": "Knockout experiment results not found."}), 404
    return jsonify(data)


@api_bp.route("/controlled-experiments/utility", methods=["GET"])
def controlled_utility():
    """Downstream predictive utility (TSTR vs TRTR) evaluation results."""
    session_id = request.args.get("session_id")
    data = services.get_utility_results(session_id)
    if not data:
        meta = services.describe_module_availability(session_id, "utility")
        return jsonify({
            "error": True,
            "message": meta["reason"],
            **meta,
        }), 404
    return jsonify(data)


@api_bp.route("/downstream-utility/target-info", methods=["GET"])
def downstream_utility_target_info():
    """Return distinct classes and positive-label requirement for a candidate target column."""
    session_id = request.args.get("session_id") or services.get_active_session_id()
    column = request.args.get("column", "")
    try:
        with services.pin_session(session_id):
            info = services.get_target_column_info(session_id, column)
        return jsonify(info)
    except ValueError as e:
        return jsonify({"error": True, "message": str(e)}), 404


@api_bp.route("/downstream-utility/evaluate", methods=["POST"])
def evaluate_downstream_utility():
    """Execute ad-hoc Module 4 downstream utility evaluation on active session datasets."""
    payload, err_resp = _parse_json_dict_body(allow_empty=True)
    if err_resp is not None:
        return err_resp
    session_id = payload.get("session_id") or request.args.get("session_id") or services.get_active_session_id()
    with services.pin_session(session_id):
        session = services.get_session(session_id)
        if not session:
            return jsonify({"error": True, "message": f"Session '{session_id}' not found."}), 404

        real_df = session.get("harmonized_real_df") if session.get("harmonized_real_df") is not None else session.get("real_df")
        synth_df = session.get("harmonized_synth_df") if session.get("harmonized_synth_df") is not None else session.get("synth_df")
        if real_df is None or synth_df is None:
            return jsonify({"error": True, "message": "Datasets not loaded for this session."}), 400

        target_col = payload.get("target_column") or session.get("target_column") or (session.get("config") or {}).get("target_column")
        if not target_col:
            return jsonify({"error": True, "message": "No target column specified for downstream evaluation."}), 400

        import math as _math

        def _parse_test_size(raw: Any) -> float:
            if raw is None:
                return 0.2
            if isinstance(raw, bool):
                raise ValueError("test_size must be a numeric value between 0.05 and 0.50, not a boolean.")
            try:
                val = float(raw)
            except (TypeError, ValueError):
                raise ValueError(f"Invalid test_size {raw!r}: must be a numeric value between 0.05 and 0.50.")
            if not _math.isfinite(val):
                raise ValueError(f"Invalid test_size {raw!r}: must be finite (NaN/Infinity not allowed).")
            if not (0.05 <= val <= 0.50):
                raise ValueError(f"test_size must be between 0.05 and 0.50 (got {val}).")
            return val

        def _parse_random_state(raw: Any) -> int:
            if raw is None:
                return 42
            if isinstance(raw, bool):
                raise ValueError("random_state must be a non-negative integer, not a boolean.")
            if isinstance(raw, float):
                if not _math.isfinite(raw) or not raw.is_integer():
                    raise ValueError(f"Invalid random_state {raw!r}: must be a non-negative integer.")
                val = int(raw)
            elif isinstance(raw, int):
                val = raw
            elif isinstance(raw, str):
                s = raw.strip()
                try:
                    val = int(s)
                except ValueError:
                    raise ValueError(f"Invalid random_state {raw!r}: must be a non-negative integer.")
            else:
                raise ValueError(f"Invalid random_state {raw!r}: must be a non-negative integer.")
            if val < 0:
                raise ValueError(f"random_state must be non-negative (got {val}).")
            return val

        classifier_family = payload.get("classifier_family") or payload.get("model_family") or "RandomForest"
        positive_label = payload.get("positive_label")
        if positive_label == "":
            positive_label = None
        try:
            test_size = _parse_test_size(payload.get("test_size"))
            random_state = _parse_random_state(payload.get("random_state"))
        except ValueError as param_err:
            return jsonify({"error": True, "message": str(param_err)}), 400
        provenance_metadata = payload.get("provenance_metadata")
        async_mode = bool(payload.get("async_mode", False))

        if async_mode:
            status_code, async_res = services.start_m4_evaluation_async(
                session_id=session_id,
                target_column=target_col,
                classifier_family=classifier_family,
                positive_label=positive_label,
                test_size=test_size,
                random_state=random_state,
                provenance_metadata=provenance_metadata,
            )
            return jsonify(async_res), status_code

        local_report = session.get("primary_report")
        res = services._run_utility_evaluation(
            real_df,
            synth_df,
            target_column=target_col,
            upstream_report=local_report,
            classifier_family=classifier_family,
            positive_label=positive_label,
            test_size=test_size,
            random_state=random_state,
            provenance_metadata=provenance_metadata,
            dataset_name=session.get("name") or session_id,
        )
        if res.get("error_type") == "invalid_classifier_family":
            return jsonify({"error": True, "message": res.get("message")}), 400
        session["utility_results"] = res
        if session.get("type") != "benchmark":
            cfg = session.setdefault("config", {})
            if isinstance(cfg, dict):
                cfg["target_column"] = target_col
                if res.get("positive_class") is not None:
                    cfg["positive_label"] = res.get("positive_class")
                elif positive_label is not None:
                    cfg["positive_label"] = positive_label
            services.persist_audit_session(session_id)
        return jsonify(res)


@api_bp.route("/global-fidelity/summary", methods=["GET"])
def global_fidelity_summary():
    """Macro-level TVD, Wasserstein distance, and sentinel distribution metrics."""
    session_id = request.args.get("session_id")
    data = services.get_global_fidelity_summary(session_id)
    if not data:
        meta = services.describe_module_availability(session_id, "global_fidelity")
        return jsonify({
            "error": True,
            "message": meta["reason"],
            **meta,
        }), 404
    return jsonify(data)


@api_bp.route("/data-preparation/schema", methods=["GET"])
def data_preparation_schema():
    """Profiles, schema compatibility, and first-5-rows previews for datasets."""
    session_id = request.args.get("session_id") or services.get_active_session_id()
    with services.pin_session(session_id):
        data = services.get_data_profiles(session_id)
    return jsonify(data)


@api_bp.route("/reports/pdf", methods=["GET"])
def download_pdf_report():
    """Download or inline-preview the publication-quality PDF audit report for active or specified session."""
    session_id = request.args.get("session_id") or services.get_active_session_id()
    inline_param = str(request.args.get("inline", "")).strip().lower()
    inline_mode = inline_param in ("1", "true", "yes")
    with services.pin_session(session_id):
        session = services.get_session(session_id)
        if not session:
            return jsonify({"error": True, "message": f"Session '{session_id}' not found."}), 404

        try:
            pdf_bio = services.generate_session_pdf_report(session_id)
            if not pdf_bio:
                return jsonify({"error": True, "message": "Failed to generate PDF report."}), 500

            download_name = f"authenticheck_{session['id']}_audit_report.pdf"
            response = send_file(
                pdf_bio,
                mimetype="application/pdf",
                as_attachment=not inline_mode,
                download_name=download_name,
            )
            response.headers["Cache-Control"] = "no-store"
            return response
        except Exception as e:
            return jsonify({"error": True, "message": f"PDF Generation Error: {str(e)}"}), 500


@api_bp.route("/reports/download/<artifact_name>", methods=["GET"])
def download_report(artifact_name: str):
    """Download verified JSON or PDF research artifact file safely."""
    session_id = request.args.get("session_id") or services.get_active_session_id()
    with services.pin_session(session_id):
        session = services.get_session(session_id)
        if not session:
            return jsonify({"error": True, "message": "No active session found for download."}), 404

        if artifact_name.lower().endswith(".pdf"):
            pdf_bio = services.generate_session_pdf_report(session_id)
            if not pdf_bio:
                return jsonify({"error": True, "message": "Failed to generate PDF report."}), 500
            return send_file(
                pdf_bio,
                mimetype="application/pdf",
                as_attachment=True,
                download_name=artifact_name,
            )

        if session["type"] == "benchmark":
            path = services.get_report_file_path(session_id, artifact_name)
            if not path or not path.exists():
                return jsonify({"error": True, "message": f"Artifact '{artifact_name}' not available."}), 404
            return send_file(
                path,
                mimetype="application/json",
                as_attachment=True,
                download_name=artifact_name,
            )
        else:
            # Dynamically stream custom session report
            export_data = services.get_session_export_json(session_id)
            if not export_data:
                return jsonify({"error": True, "message": "Custom audit report not yet generated."}), 404

            clean_export = sanitize_for_json(export_data)
            bio = io.BytesIO(json.dumps(clean_export, indent=2, allow_nan=False).encode("utf-8"))
            return send_file(
                bio,
                mimetype="application/json",
                as_attachment=True,
                download_name=f"{session['id']}_authenticity_gap_report.json",
            )

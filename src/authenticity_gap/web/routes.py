"""
Flask REST API route blueprints for Avishkar web application.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request, send_file

from authenticity_gap.web import services

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/dataset/provenance", methods=["GET"])
def dataset_provenance():
    """Dataset sample sizes, dimensions, and split validation status."""
    return jsonify(services.get_dataset_provenance())


@api_bp.route("/overview/kpis", methods=["GET"])
def overview_kpis():
    """Summary counts of candidate subgroups across classification statuses."""
    return jsonify(services.get_overview_kpis())


@api_bp.route("/local-gaps", methods=["GET"])
def local_gaps():
    """
    Search, filter, sort, and paginate candidate subgroups.
    Query parameters:
    - status: comma-separated statuses (or 'all')
    - dimension: 1 or 2
    - search: text search query
    - sort_by: column name
    - sort_order: 'asc' or 'desc'
    - page: page integer (1-indexed)
    - page_size: items per page
    """
    status_filter = request.args.get("status", "all")
    dimension_arg = request.args.get("dimension")
    dimension_filter = int(dimension_arg) if dimension_arg and dimension_arg.isdigit() else None
    search_query = request.args.get("search")
    sort_by = request.args.get("sort_by", "gap_p_value_adjusted_bh")
    sort_order = request.args.get("sort_order", "asc")
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("page_size", 25))

    results = services.get_local_gaps(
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
    detail = services.get_local_gap_by_id(subgroup_id)
    if not detail:
        return jsonify({"error": True, "message": f"Subgroup '{subgroup_id}' not found."}), 404
    return jsonify(detail)


@api_bp.route("/controlled-experiments/knockouts", methods=["GET"])
def controlled_knockouts():
    """Pre-computed ground truth Defect A and Defect B experimental recovery data."""
    data = services.get_controlled_knockouts()
    if not data:
        return jsonify({"error": True, "message": "Knockout experiment results not found."}), 404
    return jsonify(data)


@api_bp.route("/controlled-experiments/utility", methods=["GET"])
def controlled_utility():
    """Downstream predictive utility (TSTR vs TRTR) evaluation results."""
    data = services.get_utility_results()
    if not data:
        return jsonify({"error": True, "message": "Downstream utility results not found."}), 404
    return jsonify(data)


@api_bp.route("/global-fidelity/summary", methods=["GET"])
def global_fidelity_summary():
    """Macro-level TVD, Wasserstein distance, and sentinel distribution metrics."""
    data = services.get_global_fidelity_summary()
    if not data:
        return jsonify({"error": True, "message": "Global fidelity data not available."}), 404
    return jsonify(data)


@api_bp.route("/data-preparation/schema", methods=["GET"])
def data_preparation_schema():
    """Profiles, schema compatibility, and first-5-rows previews for datasets."""
    data = services.get_data_profiles()
    return jsonify(data)


@api_bp.route("/reports/download/<artifact_name>", methods=["GET"])
def download_report(artifact_name: str):
    """Download verified JSON research artifact file safely."""
    path = services.get_report_file_path(artifact_name)
    if not path or not path.exists():
        return jsonify({"error": True, "message": f"Artifact '{artifact_name}' not available."}), 404
    return send_file(
        path,
        mimetype="application/json",
        as_attachment=True,
        download_name=artifact_name,
    )

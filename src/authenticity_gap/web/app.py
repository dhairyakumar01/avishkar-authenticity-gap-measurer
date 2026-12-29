"""
Flask Application Factory for Avishkar Synthetic-Data Authenticity Gap Measurer.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from authenticity_gap.web.routes import api_bp

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
TEMPLATE_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"


def create_app(test_config: dict = None) -> Flask:
    """Create and configure an instance of the Flask application."""
    app = Flask(
        __name__,
        template_folder=str(TEMPLATE_DIR),
        static_folder=str(STATIC_DIR),
        static_url_path="/static",
    )

    # Safe upload size cap (configurable via AVISHKAR_MAX_UPLOAD_MB; default 25 MB per file / 50 MB total)
    try:
        max_upload_mb = max(1, int(os.environ.get("AVISHKAR_MAX_UPLOAD_MB", "25")))
    except ValueError:
        max_upload_mb = 25
    try:
        max_total_upload_mb = max(max_upload_mb, int(os.environ.get("AVISHKAR_MAX_TOTAL_UPLOAD_MB", "50")))
    except ValueError:
        max_total_upload_mb = max(max_upload_mb, 50)
    try:
        max_estimated_ram_mb = max(32, int(os.environ.get("AVISHKAR_MAX_ESTIMATED_RAM_MB", "180")))
    except ValueError:
        max_estimated_ram_mb = 180
    # Add small multipart overhead allowance above total upload cap
    app.config["MAX_CONTENT_LENGTH"] = (max_total_upload_mb + 1) * 1024 * 1024

    if test_config:
        app.config.update(test_config)
        if "HISTORY_DIR" in test_config:
            from authenticity_gap.web import services
            services.configure_history_dir(Path(test_config["HISTORY_DIR"]) if test_config["HISTORY_DIR"] is not None else None)

    is_prod = os.environ.get("AVISHKAR_ENV", "").strip().lower() == "production"
    app.config["TEMPLATES_AUTO_RELOAD"] = not is_prod
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 300 if is_prod else 0

    # Enforce strict RFC 8259 JSON provider across all endpoints
    from authenticity_gap.web.json_utils import StrictJSONProvider
    app.json = StrictJSONProvider(app)

    @app.errorhandler(413)
    def handle_file_too_large(_err):
        return jsonify({
            "error": True,
            "message": f"Uploaded payload exceeds the {max_total_upload_mb} MB total server limit ({max_upload_mb} MB per file).",
        }), 413

    @app.errorhandler(HTTPException)
    def handle_http_exception(err: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify({
                "error": True,
                "message": err.description or err.name,
            }), err.code or 500
        return err

    @app.errorhandler(Exception)
    def handle_unexpected_exception(err: Exception):
        if request.path.startswith("/api/"):
            logger.exception("Unhandled API error on %s %s", request.method, request.path)
            return jsonify({
                "error": True,
                "message": "An unexpected server error occurred while processing the request.",
            }), 500
        raise err

    app.register_blueprint(api_bp)

    @app.route("/api/health", methods=["GET"])
    def health_check():
        return jsonify({
            "status": "ok",
            "service": "avishkar-authenticity-gap-measurer",
            "max_upload_mb": max_upload_mb,
            "max_total_upload_mb": max_total_upload_mb,
            "max_estimated_ram_mb": max_estimated_ram_mb,
        })

    # Explicit SPA entry routes for real URL-based navigation and browser refresh.
    # Backend /api/* and /static/* routes are never intercepted, and unknown paths return 404.
    @app.route("/")
    @app.route("/home")
    @app.route("/results")
    @app.route("/profile")
    @app.route("/history")
    @app.route("/modules/global-fidelity")
    @app.route("/modules/local-coverage")
    @app.route("/modules/authenticity-gap")
    @app.route("/modules/downstream-utility")
    @app.route("/modules/robustness")
    def index():
        return render_template("index.html")

    return app


if __name__ == "__main__":
    app = create_app()
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "0").strip().lower() in ("1", "true", "yes")
    app.run(host="0.0.0.0", port=port, debug=debug)

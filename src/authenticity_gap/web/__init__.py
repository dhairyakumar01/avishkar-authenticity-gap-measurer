"""
Web service package for Avishkar Synthetic-Data Authenticity Gap Measurer.
Provides REST API endpoints and web presentation services.
"""

from authenticity_gap.web.app import create_app

__all__ = ["create_app"]

"""Regression tests ensuring switchActiveAuditSession() synchronizes and reloads M1-M5."""
from __future__ import annotations

import pathlib
import re

APP_JS = pathlib.Path(__file__).resolve().parent.parent / "static" / "js" / "app.js"


def _extract_switch_active_session_body() -> str:
    src = APP_JS.read_text(encoding="utf-8")
    m = re.search(
        r"export async function switchActiveAuditSession\(sessionId\)\s*\{(?P<body>.*?)\n\}",
        src,
        flags=re.DOTALL,
    )
    assert m is not None, "switchActiveAuditSession() not found in static/js/app.js"
    return m.group("body")


def test_switch_active_session_syncs_all_five_dataset_dropdowns():
    body = _extract_switch_active_session_body()
    for select_id in (
        "gfiDatasetSelect",
        "lrcDatasetSelect",
        "agqDatasetSelect",
        "mod4DatasetSelect",
        "mod5DatasetSelect",
    ):
        assert f'getElementById("{select_id}")' in body, (
            f"switchActiveAuditSession() must synchronize #{select_id}"
        )


def test_switch_active_session_reloads_all_five_module_tabs():
    body = _extract_switch_active_session_body()
    expected = {
        "global-fidelity": "loadGlobalFidelityDashboard(sessionId)",
        "local-coverage": "loadLocalRealityCoverageDashboard(sessionId)",
        "authenticity-gap": "loadAuthenticityGapDashboard(sessionId)",
        "downstream-utility": "loadDownstreamUtilityTab(sessionId)",
        "robustness": "loadRobustnessTab(sessionId)",
    }
    for tab, loader in expected.items():
        assert f'"{tab}"' in body, f"switchActiveAuditSession() missing branch for tab '{tab}'"
        assert loader in body, f"switchActiveAuditSession() missing reload call '{loader}'"

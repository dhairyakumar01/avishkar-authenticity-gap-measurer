"""
Avishkar — Publication-Quality PDF Audit Report Generator
Generates a concise, readable, evidence-based 6-page audit report (plus a
concise optional Technical Appendix) strictly from the selected session's
persisted results across Modules 1–4.

Design principles:
  - Executive, stakeholder-readable language (no internal class/route names,
    no raw JSON, no debug output).
  - Strict scientific integrity: zero fabricated metrics, valid zeros (0, 0.0)
    preserved verbatim, clear distinction between Not Evaluated, Unavailable,
    and No Findings Detected, and no universal authenticity percentage.
  - Consistent Avishkar palette: Forest Green (#0e3e2d), Sage (#7d9e8b),
    Warm Off-White (#faf8f3), Neutral Stone Greys, restrained Amber/Red.
"""

from __future__ import annotations

import io
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# ---------------------------------------------------------------------------
# Brand Palette (matches Avishkar UI)
# ---------------------------------------------------------------------------
FOREST = colors.HexColor("#0e3e2d")
FOREST_DARK = colors.HexColor("#10261d")
SAGE = colors.HexColor("#7d9e8b")
SAGE_LIGHT = colors.HexColor("#edf3ef")
IVORY = colors.HexColor("#faf8f3")
RULE = colors.HexColor("#ded7c7")
RULE_LIGHT = colors.HexColor("#ece6d8")
INK = colors.HexColor("#182c23")
MUTED = colors.HexColor("#5b6d64")
AMBER = colors.HexColor("#8a560b")
AMBER_BG = colors.HexColor("#fdf3df")
RED = colors.HexColor("#922a22")
RED_BG = colors.HexColor("#fbeae7")
GREEN_OK = colors.HexColor("#1b5c3d")
GREEN_OK_BG = colors.HexColor("#e8f3ec")
NEUTRAL_BG = colors.HexColor("#f3f1ec")

PAGE_W, PAGE_H = letter
MARGIN_X = 42  # ~0.58 in
MARGIN_TOP = 44
MARGIN_BOT = 38
CONTENT_W = PAGE_W - 2 * MARGIN_X

# ---------------------------------------------------------------------------
# Pure Helpers
# ---------------------------------------------------------------------------

def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _first_not_none(*values: Any) -> Any:
    for v in values:
        if v is not None:
            return v
    return None


def _esc(val: Any) -> str:
    return xml_escape(str(val))


def _fmt_num(val: Any, fmt: str = ".3f", na: str = "—") -> str:
    return format(float(val), fmt) if _is_number(val) else na


def _fmt_int(val: Any, na: str = "—") -> str:
    return f"{int(val):,}" if _is_number(val) else na


def _fmt_pct(val: Any, digits: int = 1, na: str = "—") -> str:
    if not _is_number(val):
        return na
    return f"{float(val) * 100:.{digits}f}%"


def _fmt_signed(val: Any, digits: int = 3, suffix: str = "") -> str:
    if not _is_number(val):
        return "—"
    v = float(val)
    return f"{'+' if v > 0 else ''}{v:.{digits}f}{suffix}"


def _fmt_date(raw: Any) -> str:
    if not raw:
        return datetime.now(timezone.utc).strftime("%B %d, %Y")
    s = str(raw).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.strftime("%B %d, %Y")
    except Exception:
        return s[:24]


def _humanize_expr(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return "Unnamed group"
    s = re.sub(r"\bsentinel_-?1\b", "not previously contacted", s, flags=re.I)
    s = re.sub(r"\s*\bAND\b\s*", " & ", s, flags=re.I)
    s = re.sub(r"\s*==\s*", ": ", s)
    s = re.sub(r"\s*<=\s*", " ≤ ", s)
    s = re.sub(r"\s*>=\s*", " ≥ ", s)
    s = s.replace("__AND__", " & ").replace("_", " ")
    s = re.sub(r"(\d)\.0\b", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _clip(text: str, max_len: int = 140) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    return s if len(s) <= max_len else s[: max_len - 1].rstrip() + "…"


# Friendly evidence labels (consistent across the whole report)
_M2_STATUS_MAP: Dict[str, Tuple[str, colors.Color, int]] = {
    "statistically_supported_missing": ("Confirmed Finding", RED, 0),
    "statistically_supported_underrepresented": ("Confirmed Finding", AMBER, 1),
    "statistically_supported_overrepresented": ("Confirmed Finding", AMBER, 2),
    "statistically_supported_novel": ("Confirmed Finding", AMBER, 2),
    "statistically_supported_divergence": ("Confirmed Finding", AMBER, 3),
    "descriptively_missing_unconfirmed": ("Needs Review", AMBER, 4),
    "descriptively_missing_low_support": ("Needs Review", AMBER, 4),
    "statistically_supported_equivalence": ("Comparable", GREEN_OK, 7),
    "descriptive_gap_unconfirmed": ("Exploratory Finding", MUTED, 5),
    "descriptively_novel_low_support": ("Exploratory Finding", MUTED, 6),
    "indeterminate_evidence": ("Needs Review", MUTED, 6),
    "descriptive_reporting_only": ("Exploratory Finding", MUTED, 8),
    "unsupported_sample_size": ("Insufficient Data", MUTED, 9),
}


def _m2_direction_word(status: str) -> str:
    if "missing" in status:
        return "Absent"
    if "underrepresented" in status:
        return "Underrepresented"
    if "overrepresented" in status:
        return "Overrepresented"
    if "novel" in status:
        return "Only in synthetic"
    if "divergence" in status:
        return "Differs"
    if "equivalence" in status:
        return "Comparable"
    return "Observed shift"


def _agq_evidence_label(raw: Any) -> Tuple[str, colors.Color]:
    s = str(raw or "").strip().lower()
    if s in ("supported", "confirmed"):
        return ("Confirmed Finding", RED)
    if s in ("needs review", "review"):
        return ("Needs Review", AMBER)
    return ("Exploratory Finding", MUTED)


# ---------------------------------------------------------------------------
# Running Header / Footer Canvas
# ---------------------------------------------------------------------------

class _AvishkarCanvas(canvas.Canvas):
    def __init__(self, *args, session_id: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[Dict[str, Any]] = []
        self._session_id = session_id

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_chrome(total)
            super().showPage()
        super().save()

    def _draw_chrome(self, total_pages: int):
        p = self._pageNumber
        self.saveState()
        # Running header on pages 2+
        if p > 1:
            self.setStrokeColor(RULE)
            self.setLineWidth(0.5)
            self.line(MARGIN_X, PAGE_H - 34, PAGE_W - MARGIN_X, PAGE_H - 34)
            self.setFillColor(FOREST)
            self.setFont("Helvetica-Bold", 7.2)
            self.drawString(MARGIN_X, PAGE_H - 28, "AVISHKAR")
            self.setFillColor(MUTED)
            self.setFont("Helvetica", 7.2)
            self.drawString(MARGIN_X + 46, PAGE_H - 28, "·  Synthetic Dataset Audit Report")
            if self._session_id:
                self.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 28, f"Ref: {self._session_id}")
        # Running footer on all pages
        self.setStrokeColor(RULE)
        self.setLineWidth(0.5)
        self.line(MARGIN_X, 30, PAGE_W - MARGIN_X, 30)
        self.setFillColor(MUTED)
        self.setFont("Helvetica", 7.2)
        left_txt = "Avishkar · Synthetic Data Authenticity Assessment"
        if self._session_id:
            left_txt += f"  |  Session: {self._session_id}"
        self.drawString(MARGIN_X, 19, left_txt)
        self.drawRightString(PAGE_W - MARGIN_X, 19, f"Page {p} of {total_pages}")
        self.restoreState()


# ---------------------------------------------------------------------------
# Typography Styles
# ---------------------------------------------------------------------------

def _build_styles() -> Dict[str, ParagraphStyle]:
    return {
        "brand": ParagraphStyle("brand", fontName="Helvetica-Bold", fontSize=11, leading=13, textColor=colors.white, letterSpacing=1.2),
        "brand_sub": ParagraphStyle("brand_sub", fontName="Helvetica", fontSize=8, leading=10, textColor=colors.HexColor("#cfe0d5")),
        "cover_title": ParagraphStyle("cover_title", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=FOREST_DARK, spaceAfter=4),
        "cover_sub": ParagraphStyle("cover_sub", fontName="Helvetica", fontSize=9.2, leading=13, textColor=MUTED, spaceAfter=8),
        "sec_title": ParagraphStyle("sec_title", fontName="Helvetica-Bold", fontSize=14.2, leading=18, textColor=FOREST, spaceAfter=3),
        "sec_intro": ParagraphStyle("sec_intro", fontName="Helvetica", fontSize=8.4, leading=11.5, textColor=MUTED, spaceAfter=7),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=9.8, leading=12.5, textColor=FOREST_DARK, spaceBefore=7, spaceAfter=3),
        "body": ParagraphStyle("body", fontName="Helvetica", fontSize=8.6, leading=12.6, textColor=INK, spaceAfter=4),
        "body_sm": ParagraphStyle("body_sm", fontName="Helvetica", fontSize=7.8, leading=10.8, textColor=MUTED, spaceAfter=3),
        "kpi_label": ParagraphStyle("kpi_label", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=MUTED, spaceAfter=2),
        "kpi_val": ParagraphStyle("kpi_val", fontName="Helvetica-Bold", fontSize=14, leading=16.5, textColor=FOREST_DARK),
        "th": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=7.4, leading=9.5, textColor=FOREST_DARK),
        "th_r": ParagraphStyle("th_r", fontName="Helvetica-Bold", fontSize=7.4, leading=9.5, textColor=FOREST_DARK, alignment=2),
        "td": ParagraphStyle("td", fontName="Helvetica", fontSize=7.7, leading=10.3, textColor=INK),
        "td_b": ParagraphStyle("td_b", fontName="Helvetica-Bold", fontSize=7.7, leading=10.3, textColor=FOREST_DARK),
        "td_r": ParagraphStyle("td_r", fontName="Helvetica", fontSize=7.7, leading=10.3, textColor=INK, alignment=2),
        "td_muted": ParagraphStyle("td_muted", fontName="Helvetica", fontSize=7.4, leading=9.8, textColor=MUTED),
        "callout": ParagraphStyle("callout", fontName="Helvetica", fontSize=8.7, leading=13, textColor=FOREST_DARK),
        "meta_lbl": ParagraphStyle("meta_lbl", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=MUTED),
        "meta_val": ParagraphStyle("meta_val", fontName="Helvetica", fontSize=8.1, leading=10.5, textColor=FOREST_DARK),
        "badge_ok": ParagraphStyle("badge_ok", fontName="Helvetica-Bold", fontSize=7.4, leading=9, textColor=GREEN_OK),
        "badge_warn": ParagraphStyle("badge_warn", fontName="Helvetica-Bold", fontSize=7.4, leading=9, textColor=AMBER),
        "badge_err": ParagraphStyle("badge_err", fontName="Helvetica-Bold", fontSize=7.4, leading=9, textColor=RED),
        "badge_muted": ParagraphStyle("badge_muted", fontName="Helvetica-Bold", fontSize=7.4, leading=9, textColor=MUTED),
        "bullet": ParagraphStyle("bullet", fontName="Helvetica", fontSize=8.4, leading=12, textColor=INK),
    }


def _callout_box(text_html: str, st: Dict[str, ParagraphStyle], accent: colors.Color = FOREST, bg: colors.Color = IVORY) -> Table:
    tbl = Table([[Paragraph(text_html, st["callout"])]], colWidths=[CONTENT_W])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3, accent),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    return tbl


def _styled_table(rows: List[List[Any]], widths: Sequence[float], header_bg: colors.Color = SAGE_LIGHT, repeat_header: bool = True) -> Table:
    tbl = Table(rows, colWidths=list(widths), repeatRows=1 if repeat_header else 0)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, FOREST),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, RULE_LIGHT),
        ("LINEBELOW", (0, -1), (-1, -1), 0.6, RULE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, IVORY]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 3.6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
    ]))
    return tbl


# ---------------------------------------------------------------------------
# Vector Charts (ReportLab Drawings)
# ---------------------------------------------------------------------------

def _make_feature_shift_chart(items: List[Dict[str, Any]]) -> Optional[Drawing]:
    """Horizontal bar chart comparing normalized distribution shift for top features."""
    if not items:
        return None
    top = items[:6]
    height = max(112, 21 * len(top) + 38)
    d = Drawing(CONTENT_W, height)
    d.add(String(0, height - 12, "Largest Observed Feature Distribution Shifts (0 = identical, higher = larger shift)", fontName="Helvetica-Bold", fontSize=8, fillColor=FOREST_DARK))
    d.add(String(0, height - 22, "Numerical features: normalized Wasserstein distance  ·  Categorical features: Total Variation Distance", fontName="Helvetica", fontSize=6.8, fillColor=MUTED))

    chart = HorizontalBarChart()
    chart.x = 128
    chart.y = 22
    chart.width = CONTENT_W - 165
    chart.height = height - 54
    vals = [max(0.0, min(1.0, float(x["dist"]))) for x in top]
    # Reverse so largest appears at top
    vals_rev = list(reversed(vals))
    names_rev = [_clip(str(x["name"]), 22) for x in reversed(top)]
    chart.data = [vals_rev]
    chart.categoryAxis.categoryNames = names_rev
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 7.3
    chart.categoryAxis.labels.fillColor = INK
    chart.categoryAxis.strokeColor = RULE
    chart.valueAxis.valueMin = 0
    max_v = max(vals) if vals else 1.0
    chart.valueAxis.valueMax = min(1.0, max(0.1, round(max_v * 1.2 + 0.02, 2)))
    chart.valueAxis.valueStep = round(chart.valueAxis.valueMax / 4, 2) or 0.25
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labels.fillColor = MUTED
    chart.valueAxis.strokeColor = RULE
    chart.valueAxis.gridStrokeColor = RULE_LIGHT
    chart.valueAxis.visibleGrid = True
    chart.bars[0].fillColor = FOREST
    chart.bars[0].strokeColor = None
    chart.barLabelFormat = "%.3f"
    chart.barLabels.nudge = 6
    chart.barLabels.fontName = "Helvetica-Bold"
    chart.barLabels.fontSize = 6.8
    chart.barLabels.fillColor = FOREST_DARK
    chart.groupSpacing = 6
    chart.barSpacing = 1
    d.add(chart)
    return d


def _make_utility_bar_chart(metrics: List[Dict[str, Any]], title: str) -> Optional[Drawing]:
    """Grouped vertical bar chart for TRTR vs TSTR (0–1 bounded metrics only)."""
    bounded = [m for m in metrics if not m.get("unbounded") and _is_number(m.get("real")) and _is_number(m.get("synth"))]
    if not bounded:
        return None
    d = Drawing(CONTENT_W, 146)
    d.add(String(0, 134, title, fontName="Helvetica-Bold", fontSize=8.0, fillColor=FOREST_DARK))
    # Inline legend
    d.add(Rect(CONTENT_W - 188, 132, 8, 8, fillColor=FOREST, strokeColor=None))
    d.add(String(CONTENT_W - 176, 133, "Real-trained (TRTR)", fontName="Helvetica", fontSize=7.0, fillColor=INK))
    d.add(Rect(CONTENT_W - 96, 132, 8, 8, fillColor=SAGE, strokeColor=None))
    d.add(String(CONTENT_W - 84, 133, "Synth-trained (TSTR)", fontName="Helvetica", fontSize=7.0, fillColor=INK))

    chart = VerticalBarChart()
    chart.x = 34
    chart.y = 22
    chart.width = CONTENT_W - 50
    chart.height = 98
    chart.data = [
        [float(m["real"]) for m in bounded],
        [float(m["synth"]) for m in bounded],
    ]
    chart.categoryAxis.categoryNames = [m["name"] for m in bounded]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 7.6
    chart.categoryAxis.labels.fillColor = INK
    chart.categoryAxis.strokeColor = RULE
    min_val = min(min(float(m["real"]), float(m["synth"])) for m in bounded)
    chart.valueAxis.valueMin = 0.0 if min_val >= 0 else round(min_val - 0.1, 1)
    chart.valueAxis.valueMax = 1.0
    chart.valueAxis.valueStep = 0.2
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labels.fillColor = MUTED
    chart.valueAxis.strokeColor = RULE
    chart.valueAxis.gridStrokeColor = RULE_LIGHT
    chart.valueAxis.visibleGrid = True
    chart.bars[0].fillColor = FOREST
    chart.bars[0].strokeColor = None
    chart.bars[1].fillColor = SAGE
    chart.bars[1].strokeColor = None
    chart.barSpacing = 3
    chart.groupSpacing = 22
    d.add(chart)
    return d


# ---------------------------------------------------------------------------
# Data Extraction Layer (strictly persisted session data, zero fallbacks)
# ---------------------------------------------------------------------------

def _extract_datasets(session: Dict[str, Any]) -> Dict[str, Any]:
    real_df = session.get("real_df")
    synth_df = session.get("synth_df")
    h_real = session.get("harmonized_real_df")
    real_rows = _first_not_none(
        real_df.shape[0] if real_df is not None else None,
        session.get("real_row_count"),
        (session.get("primary_report") or {}).get("reference_row_count"),
    )
    synth_rows = _first_not_none(
        synth_df.shape[0] if synth_df is not None else None,
        session.get("synth_row_count"),
        (session.get("primary_report") or {}).get("synthetic_row_count"),
    )
    real_cols = real_df.shape[1] if real_df is not None else None
    synth_cols = synth_df.shape[1] if synth_df is not None else None
    matched_cols = h_real.shape[1] if h_real is not None else (
        min(real_cols, synth_cols) if (_is_number(real_cols) and _is_number(synth_cols) and real_cols == synth_cols) else None
    )
    return {
        "real_name": session.get("real_filename") or "Reference dataset",
        "synth_name": session.get("synth_filename") or "Synthetic dataset",
        "real_rows": real_rows,
        "synth_rows": synth_rows,
        "real_cols": real_cols,
        "synth_cols": synth_cols,
        "matched_cols": matched_cols,
    }


def _extract_m1(session: Dict[str, Any]) -> Dict[str, Any]:
    cache = session.get("global_fidelity_cache")
    if not isinstance(cache, dict) or not cache:
        return {"available": False}
    idx = cache.get("global_fidelity_index") or {}
    score = idx.get("score")
    if not _is_number(score) and not cache.get("numerical_metrics") and not cache.get("categorical_metrics"):
        return {"available": False}

    shifted: List[Dict[str, Any]] = []
    for nm in cache.get("numerical_metrics") or []:
        if not isinstance(nm, dict):
            continue
        w = _first_not_none(nm.get("normalized_wasserstein_distance"), nm.get("wasserstein_distance"))
        shifted.append({
            "name": nm.get("column") or "Feature",
            "kind": "Numerical",
            "real_val": f"mean {_fmt_num(nm.get('holdout_mean'), '.2f')}" if _is_number(nm.get("holdout_mean")) else "—",
            "synth_val": f"mean {_fmt_num(nm.get('synthetic_mean'), '.2f')}" if _is_number(nm.get("synthetic_mean")) else "—",
            "dist": float(w) if _is_number(w) else 0.0,
            "diff_label": f"Shift {_fmt_num(w, '.3f')}" if _is_number(w) else "—",
            "interp": _clip(nm.get("interpretation") or "Observed numerical distribution difference.", 120),
        })
    for cm in cache.get("categorical_metrics") or []:
        if not isinstance(cm, dict):
            continue
        tvd = cm.get("tvd")
        shifted.append({
            "name": cm.get("column") or "Feature",
            "kind": "Categorical",
            "real_val": "Category mix",
            "synth_val": f"{int(cm.get('novel_levels') or 0)} new / {int(cm.get('dropped_levels') or 0)} dropped" if (cm.get("novel_levels") or cm.get("dropped_levels")) else "Aligned categories",
            "dist": float(tvd) if _is_number(tvd) else 0.0,
            "diff_label": f"TVD {_fmt_num(tvd, '.3f')}" if _is_number(tvd) else "—",
            "interp": _clip(cm.get("interpretation") or "Observed category proportion shift.", 120),
        })
    shifted.sort(key=lambda x: x["dist"], reverse=True)

    return {
        "available": True,
        "score": float(score) if _is_number(score) else None,
        "w_norm_mean": idx.get("w_norm_mean"),
        "tvd_mean": _first_not_none(idx.get("tvd_mean"), cache.get("mean_categorical_tvd")),
        "corr_err_f": idx.get("corr_err_f"),
        "is_partial": bool(idx.get("is_partially_weighted")),
        "has_critical": bool((idx.get("critical_defects") or {}).get("has_critical_defects")),
        "num_count": cache.get("numerical_columns_count"),
        "cat_count": cache.get("categorical_columns_count"),
        "features": shifted,
        "limitations": idx.get("limitations") or "",
    }


def _extract_m2(session: Dict[str, Any]) -> Dict[str, Any]:
    pr = session.get("primary_report")
    if not isinstance(pr, dict) or not pr:
        return {"available": False}
    st = pr.get("summary_table") or {}
    confirmed_missing = int(st.get("statistically_supported_missing") or 0)
    confirmed_under = int(st.get("statistically_supported_underrepresented") or 0)
    confirmed_over = int(st.get("statistically_supported_overrepresented") or 0)
    confirmed_div = int(st.get("statistically_supported_divergence") or 0)
    confirmed_novel = int(st.get("statistically_supported_novel") or 0)
    confirmed_eq = int(st.get("statistically_supported_equivalence") or 0)
    confirmed_issues = confirmed_missing + confirmed_under + confirmed_over + confirmed_div + confirmed_novel
    review_cnt = int(st.get("descriptively_missing_unconfirmed") or 0) + int(st.get("descriptively_missing_low_support") or 0) + int(st.get("indeterminate_evidence") or 0)
    exploratory_cnt = int(st.get("descriptive_gap_unconfirmed") or 0) + int(st.get("descriptively_novel_low_support") or 0) + int(st.get("descriptive_reporting_only") or 0)

    raw_sgs = [x for x in (pr.get("subgroup_results") or []) if isinstance(x, dict)]
    raw_sgs.sort(key=lambda x: (
        _M2_STATUS_MAP.get(str(x.get("status") or ""), ("", MUTED, 9))[2],
        -abs(float(x["absolute_difference"])) if _is_number(x.get("absolute_difference")) else 0.0,
    ))
    return {
        "available": True,
        "total_mined": pr.get("total_candidates_mined"),
        "evaluated": _first_not_none(pr.get("evaluated_subgroups_count"), len(raw_sgs)),
        "inferential": pr.get("inferential_subgroups_count"),
        "descriptive": pr.get("descriptive_subgroups_count"),
        "unsupported": pr.get("unsupported_subgroups_count"),
        "confirmed_missing": confirmed_missing,
        "confirmed_under": confirmed_under,
        "confirmed_over": confirmed_over,
        "confirmed_div": confirmed_div,
        "confirmed_eq": confirmed_eq,
        "confirmed_issues": confirmed_issues,
        "review_cnt": review_cnt,
        "exploratory_cnt": exploratory_cnt,
        "subgroups": raw_sgs,
        "eval_mode": pr.get("evaluation_mode"),
        "warnings": pr.get("warnings") or [],
    }


def _extract_m3(session: Dict[str, Any]) -> Dict[str, Any]:
    gq = session.get("gap_quantification_cache")
    if not isinstance(gq, dict) or not gq:
        # Fallback: compute read-only if primary_report has data? Never fabricate — report unavailable.
        return {"available": False}
    if gq.get("has_active_audit") is False or str(gq.get("status") or "").lower() == "pending_audit":
        return {"available": False}
    summ = gq.get("audit_summary") or {}
    findings = [x for x in (gq.get("findings") or []) if isinstance(x, dict)]
    cat_counts: Dict[str, int] = {
        "Groups less represented": 0,
        "Different feature patterns": 0,
        "Changed relationships": 0,
        "Data rule violations": 0,
    }
    for c in (gq.get("gap_types_distribution") or {}).get("categories") or []:
        k = c.get("name") or c.get("category")
        if k in cat_counts:
            cat_counts[k] = int(c.get("count") or 0)
    if findings and sum(cat_counts.values()) == 0:
        for f in findings:
            k = f.get("gap_category")
            if k in cat_counts:
                cat_counts[k] += 1

    ev_conf = sum(1 for f in findings if _agq_evidence_label(f.get("evidence_status"))[0] == "Confirmed Finding")
    ev_rev = sum(1 for f in findings if _agq_evidence_label(f.get("evidence_status"))[0] == "Needs Review")
    ev_exp = sum(1 for f in findings if _agq_evidence_label(f.get("evidence_status"))[0] == "Exploratory Finding")
    ev_rank = {"Confirmed Finding": 0, "Needs Review": 1, "Exploratory Finding": 2}
    findings.sort(key=lambda f: (ev_rank[_agq_evidence_label(f.get("evidence_status"))[0]], int(f.get("rank") or 9999)))

    return {
        "available": True,
        "total": _first_not_none(summ.get("gaps_identified"), len(findings)),
        "confirmed": ev_conf if findings else int(summ.get("supported_by_evidence") or 0),
        "review": ev_rev,
        "exploratory": ev_exp if findings else int(summ.get("exploratory_findings") or 0),
        "affected_features": summ.get("affected_features_count"),
        "omitted_rels": int(summ.get("relationship_findings_omitted") or 0),
        "cat_counts": cat_counts,
        "findings": findings,
        "evidence_quality": gq.get("evidence_quality") or [],
        "eval_mode": gq.get("evaluation_mode"),
        "rel_family": summ.get("relationship_fdr_family_size"),
        "num_family": summ.get("numeric_fdr_family_size"),
    }


def _extract_m4(session: Dict[str, Any]) -> Dict[str, Any]:
    ur = session.get("utility_results")
    if not isinstance(ur, dict) or not ur:
        return {"status": "Not Evaluated", "reason": "Predictive utility evaluation was not run for this session."}
    raw_st = str(ur.get("status") or "").lower()
    if raw_st in ("failed", "error"):
        return {"status": "Evaluation Failed", "reason": ur.get("message") or "Model evaluation failed."}
    if raw_st in ("unavailable", "skipped", "ineligible"):
        label = "Evaluation Unavailable" if raw_st in ("unavailable", "ineligible") else "Not Evaluated"
        return {"status": label, "reason": ur.get("reason") or "No suitable prediction outcome was available for evaluation."}

    task = str(ur.get("task_type") or "binary_classification").lower()
    metrics: List[Dict[str, Any]] = []
    test_n: Optional[int] = None
    train_r: Optional[int] = None
    train_s: Optional[int] = None
    is_bench = False

    if ur.get("trtr_baseline") and ur.get("tstr_synthetic"):
        tr, ts = ur["trtr_baseline"], ur["tstr_synthetic"]
        test_n = tr.get("test_samples")
        train_r = tr.get("training_samples")
        train_s = ts.get("training_samples")
        if task == "regression":
            specs = [("R² Score", "r2", False, False), ("RMSE", "rmse", True, True), ("MAE", "mae", True, True), ("Explained Variance", "explained_variance", False, False)]
        elif task == "multiclass_classification":
            specs = [("Balanced Accuracy", "balanced_accuracy", False, False), ("Macro F1", "macro_f1", False, False), ("Weighted F1", "weighted_f1", False, False), ("Accuracy", "accuracy", False, False)]
        else:
            specs = [("Balanced Accuracy", "balanced_accuracy", False, False), ("Macro F1", "macro_f1", False, False), ("ROC-AUC", "roc_auc", False, False), ("PR-AUC", "pr_auc", False, False)]
        for lbl, key, lower_better, unbounded in specs:
            rv, sv = tr.get(key), ts.get(key)
            if _is_number(rv) or _is_number(sv):
                delta = (float(sv) - float(rv)) if (_is_number(rv) and _is_number(sv)) else None
                metrics.append({"name": lbl, "real": rv, "synth": sv, "delta": delta, "lower_better": lower_better, "unbounded": unbounded})
    elif ur.get("real_benchmark_trtr") and ur.get("synthetic_baseline_tstr"):
        is_bench = True
        br, bs = ur["real_benchmark_trtr"], ur["synthetic_baseline_tstr"]
        test_n = br.get("test_samples")
        train_r = br.get("training_samples")
        train_s = bs.get("training_samples")
        for lbl, key in [("Balanced Accuracy", "balanced_accuracy_mean"), ("Macro F1", "macro_f1_mean"), ("ROC-AUC", "roc_auc_mean"), ("PR-AUC", "pr_auc_mean")]:
            rv, sv = br.get(key), bs.get(key)
            if _is_number(rv) or _is_number(sv):
                delta = (float(sv) - float(rv)) if (_is_number(rv) and _is_number(sv)) else None
                metrics.append({"name": lbl, "real": rv, "synth": sv, "delta": delta, "lower_better": False, "unbounded": False})
    else:
        return {"status": "Not Evaluated", "reason": "No predictive evaluation metrics were recorded for this session."}

    m4r = ur.get("module4_result") or {}
    subgroups = [x for x in (m4r.get("subgroup_results") or []) if isinstance(x, dict)]
    prov = m4r.get("provenance_check") or m4r.get("provenance") or {}
    return {
        "status": "Evaluated",
        "is_bench": is_bench,
        "target": ur.get("target_column") or "outcome",
        "task_label": {"binary_classification": "Binary Classification", "multiclass_classification": "Multiclass Classification", "regression": "Regression"}.get(task, task.replace("_", " ").title()),
        "metrics": metrics,
        "test_n": test_n,
        "train_r": train_r,
        "train_s": train_s,
        "subgroups": subgroups,
        "model_family": m4r.get("classifier_family") or ur.get("classifier_family") or ("HistGradientBoosting" if is_bench else None),
        "seed": (m4r.get("task_config") or {}).get("random_state") or (ur.get("evaluation_seeds") if is_bench else None),
        "prov_status": prov.get("status"),
        "overlap_count": prov.get("exact_record_overlap_count"),
        "size_matched": m4r.get("size_matched_comparison"),
        "selection_rationale": ur.get("selection_rationale"),
    }


def _word_cap(text: str, max_words: int) -> str:
    words = text.split()
    return text if len(words) <= max_words else " ".join(words[:max_words]).rstrip(".,;") + "."


def _compose_m4_summary(m4: Dict[str, Any]) -> Tuple[str, str]:
    """Return (short_result_label, accurate_interpretation)."""
    if m4["status"] != "Evaluated":
        return m4["status"], m4.get("reason") or "Predictive utility was not evaluated."
    metrics = m4["metrics"]
    favs = [(-m["delta"] if m["lower_better"] else m["delta"]) for m in metrics if _is_number(m["delta"])]
    if not favs:
        return "Evaluated", "Metrics were recorded, but direct real-versus-synthetic differences were unavailable."
    higher = sum(1 for v in favs if v > 0.005)
    lower = sum(1 for v in favs if v < -0.005)
    dvals = [float(m["delta"]) for m in metrics if _is_number(m["delta"])]
    dmin, dmax = min(dvals), max(dvals)
    split_note = f"on {m4['test_n']:,} held-out real records" if _is_number(m4.get("test_n")) else "on the held-out real split"

    if lower == len(favs):
        short = f"Lower utility ({_fmt_signed(dmin)} to {_fmt_signed(dmax)})"
        interp = (
            f"The synthetic-trained model scored lower than the real-trained baseline across all {len(favs)} displayed metrics "
            f"{split_note} (differences from {_fmt_signed(dmin)} to {_fmt_signed(dmax)}). "
            f"Downstream models trained solely on this synthetic dataset may lose predictive reliability."
        )
    elif higher == len(favs):
        short = f"Higher on this split ({_fmt_signed(dmin)} to {_fmt_signed(dmax)})"
        interp = (
            f"The synthetic-trained model scored higher than the real-trained baseline across all {len(favs)} displayed metrics "
            f"{split_note} (differences from {_fmt_signed(dmin)} to {_fmt_signed(dmax)}). "
            f"This single audit does not establish that the synthetic data is generally superior or more authentic."
        )
    elif higher > 0 or lower > 0:
        short = f"Mixed ({higher} higher, {lower} lower)"
        interp = (
            f"Results were mixed {split_note}: the synthetic-trained model scored higher on {higher} of {len(favs)} metrics "
            f"and lower on {lower} (range {_fmt_signed(dmin)} to {_fmt_signed(dmax)})."
        )
    else:
        short = "Close point estimates"
        interp = (
            f"Differences across displayed metrics were within ±0.005 {split_note}. "
            f"Close point estimates alone do not establish statistical equivalence across all use cases."
        )
    if _is_number(m4.get("train_r")) and _is_number(m4.get("train_s")) and m4["train_r"] != m4["train_s"]:
        interp += f" Note: training sizes differed ({m4['train_r']:,} real vs {m4['train_s']:,} synthetic records)."
    return short, interp


def _compose_executive_summary(m1: Dict[str, Any], m2: Dict[str, Any], m3: Dict[str, Any], m4: Dict[str, Any]) -> str:
    """Strictly 3–5 sentences, <= 100 words, grounded entirely in session findings."""
    parts: List[str] = []
    if m1["available"] and _is_number(m1.get("score")):
        s = m1["score"]
        band = "strong" if s >= 85 else ("moderate" if s >= 65 else "limited")
        parts.append(f"Overall statistical similarity scored {s:.1f} out of 100, indicating {band} aggregate resemblance to the reference dataset.")
    else:
        parts.append("Overall statistical similarity was not evaluated for this session.")

    if m2["available"] and m2["confirmed_issues"] > 0:
        parts.append(f"Representation screening confirmed {m2['confirmed_issues']:,} subgroup discrepancy(ies), including {m2['confirmed_missing']} missing and {m2['confirmed_under']} underrepresented group(s).")
    elif m2["available"]:
        parts.append("No confirmed subgroup representation discrepancies were flagged within the evaluated scope.")

    if m3["available"] and m3["total"] > 0:
        parts.append(f"Authenticity gap analysis identified {m3['total']} finding(s) ({m3['confirmed']} confirmed, {m3['review'] + m3['exploratory']} requiring review or exploratory).")

    if m4["status"] == "Evaluated":
        m4_short, _ = _compose_m4_summary(m4)
        parts.append(f"Predictive utility was evaluated on '{m4['target']}': {m4_short.lower()}.")
    else:
        parts.append(f"Predictive utility status: {m4['status'].lower()}.")

    return _word_cap(" ".join(parts), 98)


# ---------------------------------------------------------------------------
# Main Public Entry Point
# ---------------------------------------------------------------------------

def generate_audit_pdf(session_data: Dict[str, Any]) -> io.BytesIO:
    """Generate the redesigned 6-page (+ optional concise appendix) Avishkar PDF report."""
    session = session_data if isinstance(session_data, dict) else {}
    session_id = str(session.get("id") or "audit")
    session_name = str(session.get("name") or f"Audit {session_id}")
    domain = str(session.get("domain") or "Not specified")
    report_date = _fmt_date(session.get("created_at"))
    cfg = session.get("config") or {}

    ds = _extract_datasets(session)
    m1 = _extract_m1(session)
    m2 = _extract_m2(session)
    m3 = _extract_m3(session)
    m4 = _extract_m4(session)
    m4_short, m4_interp = _compose_m4_summary(m4)

    st = _build_styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=MARGIN_TOP,
        bottomMargin=MARGIN_BOT,
        title=f"Avishkar Audit Report — {session_name}",
        author="Avishkar",
    )
    story: List[Any] = []

    # =====================================================================
    # PAGE 1 — COVER HEADER & EXECUTIVE SUMMARY
    # =====================================================================
    banner = Table([
        [Paragraph("<b>AVISHKAR</b>", st["brand"]), Paragraph("Synthetic Data Authenticity Assessment", st["brand_sub"])]
    ], colWidths=[120, CONTENT_W - 120])
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), FOREST),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(banner)
    story.append(Spacer(1, 14))

    story.append(Paragraph("Synthetic Dataset Audit Report", st["cover_title"]))
    story.append(Paragraph(
        "An evidence-based assessment of how closely synthetic data preserves the characteristics, "
        "patterns, and analytical utility of real-world data.",
        st["cover_sub"],
    ))

    # Compact metadata bar
    meta_rows = [[
        Paragraph("<b>REPORT DATE</b><br/>" + _esc(report_date), st["meta_val"]),
        Paragraph("<b>AUDIT SESSION</b><br/>" + _esc(_clip(session_name, 38)), st["meta_val"]),
        Paragraph("<b>DOMAIN</b><br/>" + _esc(domain), st["meta_val"]),
        Paragraph("<b>AUDIT REFERENCE</b><br/>" + _esc(session_id), st["meta_val"]),
    ]]
    meta_tbl = Table(meta_rows, colWidths=[CONTENT_W * 0.23, CONTENT_W * 0.34, CONTENT_W * 0.17, CONTENT_W * 0.26])
    meta_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), IVORY),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE_LIGHT),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 12))

    # Dataset Overview
    story.append(Paragraph("Dataset Overview", st["h2"]))
    ds_rows = [
        [Paragraph("", st["th"]), Paragraph("Real-world Reference", st["th"]), Paragraph("Synthetic Dataset", st["th"])],
        [Paragraph("Dataset name", st["td_b"]), Paragraph(_esc(_clip(ds["real_name"], 46)), st["td"]), Paragraph(_esc(_clip(ds["synth_name"], 46)), st["td"])],
        [Paragraph("Number of records", st["td_b"]), Paragraph(_fmt_int(ds["real_rows"]), st["td"]), Paragraph(_fmt_int(ds["synth_rows"]), st["td"])],
        [Paragraph("Number of features", st["td_b"]), Paragraph(_fmt_int(ds["real_cols"]), st["td"]), Paragraph(_fmt_int(ds["synth_cols"]), st["td"])],
    ]
    if _is_number(ds["matched_cols"]):
        ds_rows.append([
            Paragraph("Comparable features", st["td_b"]),
            Paragraph(f"{int(ds['matched_cols']):,} aligned columns evaluated jointly", st["td"]),
            Paragraph(f"{int(ds['matched_cols']):,} aligned columns evaluated jointly", st["td"]),
        ])
    story.append(_styled_table(ds_rows, [CONTENT_W * 0.28, CONTENT_W * 0.36, CONTENT_W * 0.36], repeat_header=False))
    story.append(Spacer(1, 12))

    # Executive Assessment
    story.append(Paragraph("Overall Audit Assessment", st["h2"]))
    exec_text = _compose_executive_summary(m1, m2, m3, m4)
    has_severe = (m2["available"] and m2["confirmed_missing"] > 0) or (m3["available"] and m3["cat_counts"].get("Data rule violations", 0) > 0)
    story.append(_callout_box(_esc(exec_text), st, accent=RED if has_severe else FOREST, bg=IVORY))
    story.append(Spacer(1, 12))

    # Audit Results at a Glance (exact 5 rows)
    story.append(Paragraph("Audit Results at a Glance", st["h2"]))
    m1_res = (f"{m1['score']:.1f} / 100 similarity index" if _is_number(m1.get("score")) else "Computed (index unavailable)") if m1["available"] else "Not Evaluated"
    m2_res = (f"{m2['confirmed_issues']:,} confirmed discrepancy(ies)" if m2["confirmed_issues"] > 0 else "No confirmed discrepancies") if m2["available"] else "Not Evaluated"
    m3_res = (f"{m3['total']} finding(s) ({m3['confirmed']} confirmed)" if m3["total"] > 0 else "No discrepancies flagged") if m3["available"] else "Not Evaluated"
    if not m1["available"] and not m2["available"] and not m3["available"] and m4["status"] != "Evaluated":
        overall_res = "Incomplete — no module results recorded"
        overall_ind = "Run the audit before drawing conclusions about this synthetic dataset."
    elif has_severe or (m3["available"] and m3["confirmed"] >= 5):
        overall_res = "Material discrepancies identified"
        overall_ind = "Confirmed gaps remain; review affected features and groups before relying on the synthetic data."
    elif (m2["available"] and m2["confirmed_issues"] > 0) or (m3["available"] and m3["confirmed"] > 0):
        overall_res = "Moderate discrepancies identified"
        overall_ind = "Selected patterns differ measurably from the reference dataset and warrant targeted review."
    else:
        overall_res = "No major confirmed discrepancies"
        overall_ind = "Within the evaluated scope, no severe confirmed defects were flagged; this does not certify full authenticity."

    glance_rows = [
        [Paragraph("Assessment Area", st["th"]), Paragraph("Result", st["th"]), Paragraph("What It Indicates", st["th"])],
        [Paragraph("Statistical Similarity", st["td_b"]), Paragraph(_esc(m1_res), st["td"]), Paragraph("How closely overall column distributions and correlations match the reference.", st["td_muted"])],
        [Paragraph("Missing Patterns / Representation", st["td_b"]), Paragraph(_esc(m2_res), st["td"]), Paragraph("Whether important subgroups or combinations are absent or underrepresented.", st["td_muted"])],
        [Paragraph("Predictive Performance", st["td_b"]), Paragraph(_esc(m4_short), st["td"]), Paragraph("Whether models trained on synthetic data retain predictive utility on real records.", st["td_muted"])],
        [Paragraph("Authenticity Gaps", st["td_b"]), Paragraph(_esc(m3_res), st["td"]), Paragraph("Whether meaningful discrepancies remain across groups, features, relationships, or rules.", st["td_muted"])],
        [Paragraph("Overall Assessment", st["td_b"]), Paragraph(_esc(overall_res), st["td_b"]), Paragraph(_esc(overall_ind), st["td"])],
    ]
    story.append(_styled_table(glance_rows, [CONTENT_W * 0.29, CONTENT_W * 0.28, CONTENT_W * 0.43], repeat_header=False))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "<i>Note:</i> This report presents actual saved outputs only. Unavailable or unrun modules are never treated as zero findings or successful outcomes, and no composite authenticity percentage is invented.",
        st["body_sm"],
    ))

    # =====================================================================
    # PAGE 2 — 1. STATISTICAL SIMILARITY
    # =====================================================================
    story.append(PageBreak())
    story.append(Paragraph("1. Statistical Similarity", st["sec_title"]))
    story.append(Paragraph("Assessment of how closely the synthetic dataset reproduces the statistical characteristics of the real-world reference.", st["sec_intro"]))

    if not m1["available"]:
        story.append(_callout_box(
            "<b>Not Evaluated.</b> Overall statistical similarity metrics were not generated or saved for this audit session. "
            "No placeholder or benchmark similarity values have been substituted.",
            st, accent=MUTED, bg=NEUTRAL_BG,
        ))
    else:
        score = m1.get("score")
        if _is_number(score):
            band = "strong" if score >= 85 else ("moderate" if score >= 65 else "limited")
            note = " (partially weighted because some metric families were unavailable)" if m1.get("is_partial") else ""
            main_txt = (
                f"<b>Overall Similarity Index: {score:.1f} / 100</b>{note}. "
                f"This indicates <b>{band} aggregate statistical resemblance</b> to the reference dataset. "
                f"It is a mean similarity index across aligned columns — <i>not</i> a percentage of authenticity, "
                f"and it does not capture localized subgroup absence or domain rule violations."
            )
            story.append(_callout_box(main_txt, st, accent=FOREST if score >= 65 else RED, bg=IVORY))
        else:
            story.append(_callout_box("<b>Feature-level similarity metrics are available</b>; no composite index score was computed for this session.", st, accent=FOREST, bg=IVORY))
        story.append(Spacer(1, 10))

        # Key component snapshot (3 simple metrics)
        comp_rows = [[
            Paragraph("<b>Mean Distribution Shift (Numeric)</b><br/>" + (_fmt_num(m1.get("w_norm_mean"), ".4f") if _is_number(m1.get("w_norm_mean")) else "Not available"), st["meta_val"]),
            Paragraph("<b>Mean Category Shift (TVD)</b><br/>" + (_fmt_num(m1.get("tvd_mean"), ".4f") if _is_number(m1.get("tvd_mean")) else "Not available"), st["meta_val"]),
            Paragraph("<b>Relationship Drift</b><br/>" + (_fmt_num(m1.get("corr_err_f"), ".4f") if _is_number(m1.get("corr_err_f")) else "Not available"), st["meta_val"]),
        ]]
        comp_tbl = Table(comp_rows, colWidths=[CONTENT_W / 3] * 3)
        comp_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), SAGE_LIGHT),
            ("BOX", (0, 0), (-1, -1), 0.5, RULE),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        story.append(comp_tbl)
        story.append(Spacer(1, 12))

        feats = m1.get("features") or []
        chart = _make_feature_shift_chart(feats)
        if chart:
            story.append(KeepTogether([chart, Spacer(1, 10)]))

        if feats:
            story.append(Paragraph("Highlighted Feature Differences", st["h2"]))
            shown = feats[:6]
            f_rows = [[
                Paragraph("Feature", st["th"]),
                Paragraph("Type", st["th"]),
                Paragraph("Reference", st["th"]),
                Paragraph("Synthetic", st["th"]),
                Paragraph("Difference", st["th_r"]),
                Paragraph("What It Means", st["th"]),
            ]]
            for f in shown:
                f_rows.append([
                    Paragraph(_esc(_clip(f["name"], 24)), st["td_b"]),
                    Paragraph(_esc(f["kind"]), st["td_muted"]),
                    Paragraph(_esc(f["real_val"]), st["td"]),
                    Paragraph(_esc(f["synth_val"]), st["td"]),
                    Paragraph(_esc(f["diff_label"]), st["td_r"]),
                    Paragraph(_esc(f["interp"]), st["td_muted"]),
                ])
            story.append(_styled_table(f_rows, [CONTENT_W * 0.16, CONTENT_W * 0.11, CONTENT_W * 0.14, CONTENT_W * 0.15, CONTENT_W * 0.13, CONTENT_W * 0.31]))
            if len(feats) > len(shown):
                story.append(Spacer(1, 5))
                story.append(Paragraph(f"Showing the {len(shown)} largest shifts out of {len(feats)} evaluated features. Smaller differences were omitted for readability.", st["body_sm"]))

    # =====================================================================
    # PAGE 3 — 2. REPRESENTATION AND MISSING PATTERNS
    # =====================================================================
    story.append(PageBreak())
    story.append(Paragraph("2. Representation and Missing Patterns", st["sec_title"]))
    story.append(Paragraph("Whether the synthetic dataset adequately represents important populations, subgroups, and patterns present in the real dataset.", st["sec_intro"]))

    if not m2["available"]:
        story.append(_callout_box("<b>Not Evaluated.</b> Subgroup representation and missing-pattern analysis results were not recorded for this session.", st, accent=MUTED, bg=NEUTRAL_BG))
    else:
        if m2["confirmed_issues"] > 0:
            m2_msg = (
                f"<b>{m2['confirmed_issues']:,} confirmed representation discrepancy(ies)</b> were detected among "
                f"{_fmt_int(m2['evaluated'])} evaluated subgroups: {m2['confirmed_missing']:,} absent, "
                f"{m2['confirmed_under']:,} underrepresented, {m2['confirmed_over']:,} overrepresented, "
                f"and {m2['confirmed_div']:,} divergent. Additionally, {m2['confirmed_eq']:,} subgroup(s) met equivalence criteria."
            )
            m2_acc = RED if m2["confirmed_missing"] > 0 else AMBER
        else:
            m2_msg = (
                f"<b>No confirmed representation discrepancies were detected</b> across {_fmt_int(m2['evaluated'])} evaluated subgroups. "
                f"{m2['confirmed_eq']:,} subgroup(s) met equivalence criteria within the tested scope."
            )
            m2_acc = GREEN_OK
        story.append(_callout_box(m2_msg, st, accent=m2_acc, bg=IVORY))
        story.append(Spacer(1, 10))

        # Key Findings Table (prioritized, capped at 12 rows on page 3)
        sgs = m2["subgroups"]
        if sgs:
            story.append(Paragraph("Key Subgroup Findings", st["h2"]))
            max_m2 = 10
            shown_sgs = sgs[:max_m2]
            sg_rows = [[
                Paragraph("Group or Pattern", st["th"]),
                Paragraph("Real Dataset", st["th_r"]),
                Paragraph("Synthetic Dataset", st["th_r"]),
                Paragraph("Difference", st["th_r"]),
                Paragraph("Evidence", st["th"]),
            ]]
            for sg in shown_sgs:
                sub = sg.get("subgroup") if isinstance(sg.get("subgroup"), dict) else {}
                desc = _humanize_expr(sub.get("description") or sg.get("description") or sub.get("subgroup_id") or "Subgroup")
                raw_st = str(sg.get("status") or "")
                lbl, col, _ = _M2_STATUS_MAP.get(raw_st, ("Observed", MUTED, 9))
                dir_w = _m2_direction_word(raw_st)
                ev_style = ParagraphStyle("ev_tmp", parent=st["td_b"], textColor=col)
                r_prev = _fmt_pct(sg.get("reference_prevalence"))
                s_prev = _fmt_pct(sg.get("synthetic_prevalence"))
                diff = sg.get("absolute_difference")
                diff_txt = _fmt_signed(diff * 100, 1, " pp") if _is_number(diff) else "—"
                sg_rows.append([
                    Paragraph(_esc(_clip(desc, 64)) + f"<br/><font size='6.7' color='#64746c'>{_esc(dir_w)}</font>", st["td"]),
                    Paragraph(_esc(r_prev), st["td_r"]),
                    Paragraph(_esc(s_prev), st["td_r"]),
                    Paragraph(_esc(diff_txt), st["td_r"]),
                    Paragraph(_esc(lbl), ev_style),
                ])
            story.append(_styled_table(sg_rows, [CONTENT_W * 0.42, CONTENT_W * 0.13, CONTENT_W * 0.14, CONTENT_W * 0.12, CONTENT_W * 0.19]))
            if len(sgs) > max_m2:
                story.append(Spacer(1, 5))
                story.append(Paragraph(
                    f"Showing the {max_m2} highest-priority subgroups out of {len(sgs):,} evaluated ({len(sgs) - max_m2:,} additional subgroup(s) omitted from this summary table).",
                    st["body_sm"],
                ))

            # Impact explanation (concise bullets for top 3 confirmed issues)
            top_confirmed = [x for x in sgs if str(x.get("status") or "").startswith("statistically_supported_") and "equivalence" not in str(x.get("status") or "")][:3]
            if top_confirmed:
                story.append(Paragraph("What These Differences Mean", st["h2"]))
                bullets = []
                for sg in top_confirmed:
                    sub = sg.get("subgroup") if isinstance(sg.get("subgroup"), dict) else {}
                    desc = _humanize_expr(sub.get("description") or "This group")
                    raw_st = str(sg.get("status") or "")
                    if "missing" in raw_st:
                        msg = f"<b>{_esc(_clip(desc, 55))}</b> does not appear in the synthetic dataset; analyses relying on this population will lack synthetic examples."
                    elif "underrepresented" in raw_st:
                        msg = f"<b>{_esc(_clip(desc, 55))}</b> appears less often than in the reference data, which can reduce analytical fidelity for this segment."
                    elif "overrepresented" in raw_st or "novel" in raw_st:
                        msg = f"<b>{_esc(_clip(desc, 55))}</b> appears more frequently than in the reference data, shifting the sample composition."
                    else:
                        msg = f"<b>{_esc(_clip(desc, 55))}</b> shows a measurable prevalence difference relative to the reference dataset."
                    bullets.append(ListItem(Paragraph(msg, st["bullet"]), leftIndent=12))
                story.append(ListFlowable(bullets, bulletType="bullet", start="•", leftIndent=12))

        story.append(Spacer(1, 10))
        story.append(_callout_box(
            "<b>Evidence Classification Guide:</b> "
            "<b>Confirmed Finding</b> = met multiplicity-controlled statistical criteria against sampling variation. "
            "<b>Needs Review</b> = potential discrepancy with limited precision or incomplete confirmation. "
            "<b>Exploratory Finding</b> = descriptive pattern that did not meet confirmatory criteria and should not be treated as an established defect.",
            st, accent=SAGE, bg=SAGE_LIGHT,
        ))

    # =====================================================================
    # PAGE 4 — 3. PREDICTIVE UTILITY
    # =====================================================================
    story.append(PageBreak())
    story.append(Paragraph("3. Predictive Utility", st["sec_title"]))
    story.append(Paragraph(
        "Predictive utility compares a model trained on real data with a model trained on synthetic data, "
        "using the same held-out real records for evaluation.",
        st["sec_intro"],
    ))

    st_color = GREEN_OK if m4["status"] == "Evaluated" else (RED if m4["status"] == "Evaluation Failed" else MUTED)
    st_bg = GREEN_OK_BG if m4["status"] == "Evaluated" else (RED_BG if m4["status"] == "Evaluation Failed" else NEUTRAL_BG)
    badge_tbl = Table([[
        Paragraph(f"<b>Evaluation Status:</b> {_esc(m4['status'])}", ParagraphStyle("m4st", fontName="Helvetica-Bold", fontSize=8.6, textColor=st_color)),
        Paragraph(_esc(f"Target: {m4['target']}  ·  {m4['task_label']}" if m4["status"] == "Evaluated" else ""), ParagraphStyle("m4tg", fontName="Helvetica", fontSize=8.0, textColor=INK, alignment=2)),
    ]], colWidths=[CONTENT_W * 0.48, CONTENT_W * 0.52])
    badge_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), st_bg),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(badge_tbl)
    story.append(Spacer(1, 10))

    if m4["status"] != "Evaluated":
        story.append(_callout_box(_esc(m4.get("reason") or "Predictive utility was not evaluated for this session."), st, accent=st_color, bg=IVORY))
    else:
        m_rows = [[
            Paragraph("Metric", st["th"]),
            Paragraph("Real-Trained Model (TRTR)", st["th_r"]),
            Paragraph("Synthetic-Trained Model (TSTR)", st["th_r"]),
            Paragraph("Difference (TSTR − TRTR)", st["th_r"]),
        ]]
        for m in m4["metrics"]:
            dir_note = " (lower better)" if m["lower_better"] else ""
            m_rows.append([
                Paragraph(_esc(m["name"] + dir_note), st["td_b"]),
                Paragraph(_fmt_num(m["real"], ".4f"), st["td_r"]),
                Paragraph(_fmt_num(m["synth"], ".4f"), st["td_r"]),
                Paragraph(_fmt_signed(m["delta"], 4), st["td_r"]),
            ])
        story.append(_styled_table(m_rows, [CONTENT_W * 0.34, CONTENT_W * 0.22, CONTENT_W * 0.23, CONTENT_W * 0.21], repeat_header=False))
        story.append(Spacer(1, 12))

        uc = _make_utility_bar_chart(m4["metrics"], f"Model Performance on Held-Out Real Data (Target: {m4['target']})")
        if uc:
            story.append(KeepTogether([uc, Spacer(1, 8)]))

        story.append(Paragraph("Interpretation", st["h2"]))
        story.append(_callout_box(_esc(m4_interp), st, accent=FOREST, bg=IVORY))
        story.append(Spacer(1, 10))

        story.append(Paragraph("Subgroup Predictive Performance", st["h2"]))
        m4_sgs = m4["subgroups"]
        if not m4_sgs:
            story.append(Paragraph("Subgroup predictive performance was not evaluated for this audit session.", st["body_sm"]))
        else:
            # Show up to 8 most meaningful (decline / concern / largest |delta| with n>=20 first)
            m4_sorted = sorted(
                m4_sgs,
                key=lambda x: (
                    0 if "decline" in str(x.get("evidence_status") or "").lower() and "no " not in str(x.get("evidence_status") or "").lower() else (
                        1 if "concern" in str(x.get("evidence_status") or "").lower() else (
                            3 if "insufficient" in str(x.get("evidence_status") or "").lower() else 2
                        )
                    ),
                    -abs(float(x["delta_f1"])) if _is_number(x.get("delta_f1")) else 0.0,
                ),
            )
            sg4_rows = [[
                Paragraph("Subgroup", st["th"]),
                Paragraph("Test n", st["th_r"]),
                Paragraph("Real F1", st["th_r"]),
                Paragraph("Synth F1", st["th_r"]),
                Paragraph("Gap (R−S)", st["th_r"]),
                Paragraph("Status", st["th"]),
            ]]
            for sg in m4_sorted[:6]:
                raw_es = str(sg.get("evidence_status") or "")
                es_lbl = "Insufficient data" if "insufficient" in raw_es.lower() else (
                    "Observed concern" if "concern" in raw_es.lower() else (
                        "Comparable" if "no clear" in raw_es.lower() else raw_es
                    )
                )
                sg4_rows.append([
                    Paragraph(_esc(_clip(_humanize_expr(sg.get("subgroup_definition") or sg.get("subgroup_name") or "Subgroup"), 40)), st["td"]),
                    Paragraph(_fmt_int(sg.get("test_sample_count")), st["td_r"]),
                    Paragraph(_fmt_num(sg.get("real_trained_f1"), ".3f"), st["td_r"]),
                    Paragraph(_fmt_num(sg.get("synthetic_trained_f1"), ".3f"), st["td_r"]),
                    Paragraph(_fmt_signed(sg.get("delta_f1"), 3), st["td_r"]),
                    Paragraph(_esc(es_lbl), st["td_muted"]),
                ])
            story.append(_styled_table(sg4_rows, [CONTENT_W * 0.34, CONTENT_W * 0.09, CONTENT_W * 0.11, CONTENT_W * 0.11, CONTENT_W * 0.12, CONTENT_W * 0.23]))
            if len(m4_sgs) > 6:
                story.append(Spacer(1, 3))
                story.append(Paragraph(f"Showing 6 of {len(m4_sgs)} evaluated subgroups. Small-sample subgroups carry high estimation variance.", st["body_sm"]))

    # =====================================================================
    # PAGE 5 — 4. AUTHENTICITY GAP ASSESSMENT
    # =====================================================================
    story.append(PageBreak())
    story.append(Paragraph("4. Authenticity Gap Assessment", st["sec_title"]))
    story.append(Paragraph("Specific discrepancies identified between the real-world reference and synthetic dataset across groups, patterns, relationships, and domain rules.", st["sec_intro"]))

    if not m3["available"]:
        story.append(_callout_box("<b>Not Evaluated.</b> Authenticity gap quantification results were not saved for this audit session.", st, accent=MUTED, bg=NEUTRAL_BG))
    else:
        aff = f" across {_fmt_int(m3['affected_features'])} affected feature(s)" if _is_number(m3.get("affected_features")) else ""
        story.append(_callout_box(
            f"<b>{m3['total']} finding(s) evaluated</b>{aff}: "
            f"<b>{m3['confirmed']}</b> confirmed, <b>{m3['review']}</b> requiring review, and <b>{m3['exploratory']}</b> exploratory.",
            st, accent=RED if m3["cat_counts"].get("Data rule violations", 0) > 0 else FOREST, bg=IVORY,
        ))
        story.append(Spacer(1, 10))

        # 4-Category Table (always show all 4!)
        cat_labels = [
            ("Groups less represented", "Underrepresented Groups", "Real-world segments appearing less often in synthetic data."),
            ("Different feature patterns", "Shifted Feature Patterns", "Single-column distributions whose typical values or spread shifted."),
            ("Changed relationships", "Altered Relationships", "Paired variables whose joint relationship weakened or changed."),
            ("Data rule violations", "Data Rule Violations", "Synthetic records violating domain or integrity constraints."),
        ]
        c_rows = [[Paragraph("Category", st["th"]), Paragraph("Count", st["th_r"]), Paragraph("Description", st["th"])]]
        for key, label, desc in cat_labels:
            cnt = int(m3["cat_counts"].get(key, 0))
            cnt_txt = f"{cnt}" if cnt > 0 else "No findings detected"
            c_rows.append([
                Paragraph(_esc(label), st["td_b"]),
                Paragraph(_esc(cnt_txt), st["td_r"] if cnt > 0 else st["td_muted"]),
                Paragraph(_esc(desc), st["td_muted"]),
            ])
        story.append(_styled_table(c_rows, [CONTENT_W * 0.28, CONTENT_W * 0.20, CONTENT_W * 0.52], repeat_header=False))
        story.append(Spacer(1, 10))

        # Priority Findings Table (capped at 10; remainder noted for Appendix)
        all_f = m3["findings"]
        main_f = all_f[:8]
        if main_f:
            story.append(Paragraph("Priority Findings", st["h2"]))
            p_rows = [[
                Paragraph("Finding", st["th"]),
                Paragraph("Real", st["th_r"]),
                Paragraph("Synthetic", st["th_r"]),
                Paragraph("Difference", st["th_r"]),
                Paragraph("Evidence", st["th"]),
                Paragraph("Implication", st["th"]),
            ]]
            for f in main_f:
                ev_lbl, ev_col = _agq_evidence_label(f.get("evidence_status"))
                ev_style = ParagraphStyle("ev3", parent=st["td_b"], textColor=ev_col, fontSize=7.0)
                callout = (f.get("callouts") or [{}])[0].get("bold") if isinstance(f.get("callouts"), list) and f.get("callouts") else None
                diff_txt = str(callout or f.get("diff_display") or "—")
                title = _humanize_expr(f.get("title") or f.get("modal_title") or f.get("feature_or_group") or "Finding")
                imp = _clip(f.get("why_might_matter") or f.get("how_different_summary") or "", 76)
                p_rows.append([
                    Paragraph(_esc(_clip(title, 46)), st["td_b"]),
                    Paragraph(_esc(str(f.get("real_measurement") or "—")), st["td_r"]),
                    Paragraph(_esc(str(f.get("synthetic_measurement") or "—")), st["td_r"]),
                    Paragraph(_esc(_clip(diff_txt, 18)), st["td_r"]),
                    Paragraph(_esc(ev_lbl.replace(" Finding", "")), ev_style),
                    Paragraph(_esc(imp), st["td_muted"]),
                ])
            story.append(_styled_table(p_rows, [CONTENT_W * 0.23, CONTENT_W * 0.09, CONTENT_W * 0.10, CONTENT_W * 0.12, CONTENT_W * 0.13, CONTENT_W * 0.33]))
            if len(all_f) > len(main_f):
                story.append(Spacer(1, 5))
                story.append(Paragraph(f"Showing the {len(main_f)} highest-priority findings of {len(all_f)}. Additional findings appear in the Appendix.", st["body_sm"]))

        story.append(Spacer(1, 10))
        story.append(Paragraph("Scope and Limitations", st["h2"]))
        lim_bits: List[str] = []
        if m3.get("eval_mode") == "exploratory_in_sample":
            lim_bits.append("Due to sample size, this session used in-sample evaluation without an independent confirmation split.")
        if m3["omitted_rels"] > 0:
            lim_bits.append(f"{m3['omitted_rels']} lower-ranked relationship shift(s) were omitted from the main summary list.")
        if m3["review"] + m3["exploratory"] > 0:
            lim_bits.append("Exploratory and review-stage items did not meet full confirmatory criteria and should be interpreted cautiously.")
        for eq in m3.get("evidence_quality") or []:
            if str(eq.get("status") or "").lower() in ("moderate", "present"):
                lim_bits.append(f"{eq.get('title') or eq.get('name')}: {eq.get('subtitle') or eq.get('desc')}")
        if not lim_bits:
            lim_bits.append("Findings reflect observed differences within the aligned features and tested sample sizes; rare unexamined combinations may still differ.")
        story.append(Paragraph(_esc(" ".join(lim_bits)), st["body"]))

    # =====================================================================
    # PAGE 6 — 5. CONCLUSION AND RECOMMENDED ACTIONS
    # =====================================================================
    story.append(PageBreak())
    story.append(Paragraph("5. Conclusion and Recommended Actions", st["sec_title"]))
    story.append(Spacer(1, 4))

    story.append(Paragraph("Final Conclusion", st["h2"]))
    concl_parts: List[str] = []
    if m1["available"] and _is_number(m1.get("score")):
        concl_parts.append(f"The synthetic dataset achieved an aggregate statistical similarity index of {m1['score']:.1f} out of 100 across aligned features.")
    else:
        concl_parts.append("Aggregate statistical similarity was not evaluated in this session.")
    if m2["available"] and m2["confirmed_issues"] > 0:
        concl_parts.append(f"Important representation concerns remain, including {m2['confirmed_issues']:,} confirmed subgroup discrepancy(ies) ({m2['confirmed_missing']} absent, {m2['confirmed_under']} underrepresented).")
    elif m2["available"]:
        concl_parts.append("No confirmed subgroup representation gaps were flagged within the evaluated scope.")
    if m3["available"] and m3["confirmed"] > 0:
        concl_parts.append(f"Module 3 confirmed {m3['confirmed']} authenticity gap(s) across the evaluated categories.")
    if m4["status"] == "Evaluated":
        concl_parts.append(f"Predictive utility on '{m4['target']}' showed: {m4_short.lower()}.")
    else:
        concl_parts.append(f"Predictive utility was not confirmed ({m4['status'].lower()}).")
    concl_parts.append("These findings describe observable discrepancies against the provided reference dataset; they do not establish universal authenticity, absence of bias, or suitability for every downstream use case.")
    story.append(_callout_box(_esc(_word_cap(" ".join(concl_parts), 145)), st, accent=FOREST, bg=IVORY))
    story.append(Spacer(1, 10))

    story.append(Paragraph("Recommended Actions", st["h2"]))
    recs: List[str] = []
    if m2["available"] and m2["confirmed_missing"] > 0:
        recs.append(f"Investigate the {m2['confirmed_missing']} absent subgroup(s) identified in Section 2 and adjust synthetic generation or sampling to restore coverage before using the dataset for those populations.")
    elif m2["available"] and m2["confirmed_under"] > 0:
        recs.append(f"Review the {m2['confirmed_under']} underrepresented subgroup(s) and verify whether lower representation materially affects intended analytical conclusions.")
    if m3["available"] and m3["cat_counts"].get("Data rule violations", 0) > 0:
        recs.append(f"Resolve the {m3['cat_counts']['Data rule violations']} domain rule violation(s) flagged in Section 4 by enforcing schema constraints or post-generation validation.")
    if m1["available"] and m1.get("features") and m1["features"][0]["dist"] >= 0.15:
        top_f = m1["features"][0]["name"]
        recs.append(f"Inspect feature '{top_f}', which exhibited the largest observed distribution shift ({m1['features'][0]['diff_label']}), and reassess generation hyperparameters or preprocessing.")
    if m3["available"] and m3["cat_counts"].get("Changed relationships", 0) > 0:
        recs.append("Examine the altered variable relationships in Section 4 to confirm whether joint dependencies matter for planned modeling or reporting.")
    if m4["status"] != "Evaluated":
        recs.append("If this synthetic dataset will train downstream models, run a predictive utility evaluation against a suitable held-out outcome column.")
    elif m4["status"] == "Evaluated":
        if any(_is_number(m["delta"]) and (m["delta"] > 0.005 if m["lower_better"] else m["delta"] < -0.005) for m in m4["metrics"]):
            recs.append("Reassess downstream predictive utility on held-out real records after addressing the leading representation and distribution discrepancies.")
    if not m1["available"]:
        recs.append("Run the Statistical Similarity evaluation so aggregate column-level resemblance can be reviewed alongside subgroup checks.")
    if not recs:
        recs.append("Continue monitoring future synthetic data releases with independent held-out real evaluations, especially for rare subgroups or newly introduced features.")

    story.append(ListFlowable([ListItem(Paragraph(_esc(r), st["bullet"]), leftIndent=12) for r in recs[:6]], bulletType="bullet", start="•", leftIndent=12))
    story.append(Spacer(1, 14))

    story.append(Paragraph("Scope of Assurance", st["h2"]))
    story.append(_callout_box(
        "This report assesses the synthetic dataset against the provided reference data within the scope of the "
        "implemented statistical and predictive evaluations. Results do not establish universal authenticity, "
        "guarantee downstream model performance, or certify suitability for every application.",
        st, accent=SAGE, bg=SAGE_LIGHT,
    ))

    # =====================================================================
    # OPTIONAL APPENDIX — TECHNICAL DETAILS & SUPPLEMENTARY FINDINGS
    # =====================================================================
    story.append(PageBreak())
    story.append(Paragraph("Appendix: Methodology & Additional Findings", st["sec_title"]))
    story.append(Paragraph("Concise methodological parameters supporting reproducibility of the results presented in Sections 1–4.", st["sec_intro"]))

    eq_delta = cfg.get("equivalence_delta")
    seed_cfg = cfg.get("random_state")
    app_rows = [
        [Paragraph("Parameter", st["th"]), Paragraph("Value / Method", st["th"])],
        [Paragraph("Distribution Metrics", st["td_b"]), Paragraph("Normalized Wasserstein-1 distance (numerical features); Total Variation Distance (categorical features); Frobenius correlation error (relationships).", st["td"])],
        [Paragraph("Subgroup Uncertainty", st["td_b"]), Paragraph("Wilson 95% score intervals for proportions; two-proportion comparison with Benjamini–Hochberg False Discovery Rate control (q = 0.05, distinct from family-wise error rate).", st["td"])],
        [Paragraph("Equivalence Testing", st["td_b"]), Paragraph(f"Two One-Sided Tests (TOST) with margin ±{_fmt_num(eq_delta, '.3f')}" if _is_number(eq_delta) else "Two One-Sided Tests (TOST) equivalence screening where configured.", st["td"])],
        [Paragraph("Evaluation Split Sizes", st["td_b"]), Paragraph(f"Reference: {_fmt_int(ds['real_rows'])} records  ·  Synthetic: {_fmt_int(ds['synth_rows'])} records" + (f"  ·  Held-out test: {_fmt_int(m4['test_n'])} records" if _is_number(m4.get("test_n")) else ""), st["td"])],
        [Paragraph("Predictive Protocol", st["td_b"]), Paragraph(f"TRTR vs TSTR on shared held-out real records. Model: {_esc(m4.get('model_family') or 'Not evaluated')}. Seed: {_esc(m4.get('seed') if m4.get('seed') is not None else (seed_cfg if seed_cfg is not None else 'Not configured'))}.", st["td"])],
        [Paragraph("Test-Set Isolation", st["td_b"]), Paragraph(
            f"Status: {_esc(str(m4.get('prov_status') or 'Unverified').replace('_', ' ').title())}. Exact record overlaps: {_fmt_int(m4.get('overlap_count'), 'Not recorded')}." if m4["status"] == "Evaluated" else "Not applicable (predictive evaluation not performed).",
            st["td"],
        )],
    ]
    story.append(_styled_table(app_rows, [CONTENT_W * 0.28, CONTENT_W * 0.72], repeat_header=False))

    extra_m3 = m3["findings"][8:] if m3["available"] and len(m3["findings"]) > 8 else []
    if extra_m3:
        story.append(Spacer(1, 12))
        story.append(Paragraph(f"Additional Authenticity Findings ({len(extra_m3)} items beyond Section 4)", st["h2"]))
        ex_rows = [[
            Paragraph("Finding", st["th"]),
            Paragraph("Category", st["th"]),
            Paragraph("Real", st["th_r"]),
            Paragraph("Synthetic", st["th_r"]),
            Paragraph("Evidence", st["th"]),
        ]]
        cat_short = {
            "Groups less represented": "Underrepresented",
            "Different feature patterns": "Pattern shift",
            "Changed relationships": "Relationship",
            "Data rule violations": "Rule violation",
        }
        for f in extra_m3[:25]:
            ev_lbl, _ = _agq_evidence_label(f.get("evidence_status"))
            ex_rows.append([
                Paragraph(_esc(_clip(_humanize_expr(f.get("title") or f.get("feature_or_group") or "Finding"), 52)), st["td"]),
                Paragraph(_esc(cat_short.get(str(f.get("gap_category") or ""), str(f.get("gap_category") or ""))), st["td_muted"]),
                Paragraph(_esc(str(f.get("real_measurement") or "—")), st["td_r"]),
                Paragraph(_esc(str(f.get("synthetic_measurement") or "—")), st["td_r"]),
                Paragraph(_esc(ev_lbl.replace(" Finding", "")), st["td_muted"]),
            ])
        story.append(_styled_table(ex_rows, [CONTENT_W * 0.42, CONTENT_W * 0.17, CONTENT_W * 0.12, CONTENT_W * 0.13, CONTENT_W * 0.16]))

    doc.build(story, canvasmaker=lambda *a, **kw: _AvishkarCanvas(*a, session_id=session_id, **kw))
    buf.seek(0)
    return buf


class AuthentiCheckPdfGenerator:
    """Backwards-compatible class wrapper around generate_audit_pdf()."""

    def __init__(self, session_data: Dict[str, Any]):
        self.session_data = session_data if isinstance(session_data, dict) else {}

    def generate(self) -> io.BytesIO:
        return generate_audit_pdf(self.session_data)

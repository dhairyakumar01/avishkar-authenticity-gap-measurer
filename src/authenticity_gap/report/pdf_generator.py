"""
Avishkar — Formal Technical Evaluation PDF Audit Report Generator
Generates a formal, publication-grade 8-page A4 portrait audit report
strictly from the selected session's persisted evaluation outputs.

Structure:
  Page 1 — Cover & Executive Summary
  Page 2 — Evaluation Scope & Dataset Profile
  Page 3 — Statistical Fidelity
  Page 4 — Representation Integrity
  Page 5 — Authenticity Gap Assessment
  Page 6 — Predictive Utility
  Page 7 — Audit Conclusion & Recommended Actions
  Page 8 — Evaluation Framework & Methodological Limitations

Scientific & engineering guarantees:
  - Zero fabricated metrics, findings, or benchmark fallbacks.
  - Valid zeros (0, 0.0) are preserved verbatim via explicit numeric checks.
  - Unavailable, Not Evaluated, and No Discrepancies Detected stay distinct.
  - Standard A4 portrait with consistent ~22–24 mm four-sided margins.
  - Preview (?inline=1) and download serve the exact same generated PDF bytes.
"""

from __future__ import annotations

import hashlib
import io
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# ---------------------------------------------------------------------------
# Brand Palette (restrained formal forest / sage / ivory editorial palette)
# ---------------------------------------------------------------------------
FOREST = colors.HexColor("#0e3e2d")
FOREST_DARK = colors.HexColor("#10261d")
SAGE = colors.HexColor("#6f917d")
SAGE_LIGHT = colors.HexColor("#f2f6f3")
SAGE_MID = colors.HexColor("#cddbd2")
IVORY = colors.HexColor("#faf9f5")
WHITE = colors.white
RULE = colors.HexColor("#d6d0c3")
RULE_LIGHT = colors.HexColor("#e9e4d8")
INK = colors.HexColor("#1c2b24")
MUTED = colors.HexColor("#596860")
AMBER = colors.HexColor("#8a560b")
AMBER_BG = colors.HexColor("#fdf7ea")
AMBER_BORDER = colors.HexColor("#e3d2ab")
RED = colors.HexColor("#8f2b23")
RED_BG = colors.HexColor("#fcf0ee")
RED_BORDER = colors.HexColor("#e2c5c1")
GREEN_OK = colors.HexColor("#1a593b")
GREEN_OK_BG = colors.HexColor("#eff6f1")
NEUTRAL_BG = colors.HexColor("#f4f2ee")

# ---------------------------------------------------------------------------
# Standard A4 Portrait Page Geometry (22–24 mm four-sided margins)
# ---------------------------------------------------------------------------
MM = 72.0 / 25.4
PAGE_W, PAGE_H = A4          # 210 × 297 mm  (595.28 × 841.89 pt)
MARGIN_X = 22.0 * MM         # 22 mm left & right (~62.4 pt)
MARGIN_TOP = 24.0 * MM       # 24 mm top (~68.0 pt) — accommodates running header
MARGIN_BOT = 22.0 * MM       # 22 mm bottom (~62.4 pt) — accommodates running footer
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


def _plural(count: Any, singular: str, plural: Optional[str] = None) -> str:
    n = int(count) if _is_number(count) else 0
    if n == 1:
        return singular
    return plural if plural is not None else f"{singular}s"


def _fmt_num(val: Any, fmt: str = ".3f", na: str = "Not available") -> str:
    return format(float(val), fmt) if _is_number(val) else na


def _fmt_int(val: Any, na: str = "Not recorded") -> str:
    return f"{int(val):,}" if _is_number(val) else na


def _fmt_pct(val: Any, digits: int = 1, na: str = "Not available") -> str:
    if not _is_number(val):
        return na
    return f"{float(val) * 100:.{digits}f}%"


def _fmt_signed(val: Any, digits: int = 3, suffix: str = "") -> str:
    if not _is_number(val):
        return "Not available"
    v = float(val)
    return f"{'+' if v > 0 else ''}{v:.{digits}f}{suffix}"


def _fmt_date(raw: Any) -> str:
    if not raw:
        return datetime.now(timezone.utc).strftime("%d %B %Y")
    s = str(raw).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.strftime("%d %B %Y")
    except Exception:
        return s[:24]


def _make_report_id(session_id: str, created_at: Any) -> str:
    yr = str(created_at or "")[:4]
    if not yr.isdigit():
        yr = datetime.now(timezone.utc).strftime("%Y")
    digest = hashlib.sha1(f"{session_id}:{created_at}".encode("utf-8")).hexdigest()[:4].upper()
    return f"AGQ-{yr}-{digest}"


def _clean_bound(num_str: str) -> str:
    try:
        v = float(num_str)
        if v.is_integer():
            return str(int(v))
        return f"{v:g}"
    except Exception:
        return num_str


def _humanize_expr(raw: Any, compact: bool = False) -> str:
    """Convert raw binned interval strings into readable notation while preserving exact meaning."""
    s = str(raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"\bAND\b", " & ", s, flags=re.IGNORECASE)
    s = s.replace("__AND__", " & ")
    s = re.sub(r"sentinel_(-?\d+)", r"\1", s)
    # Humanize pandas-style interval bins: =(-inf, 0.0], =(3.0, +inf], =(12.0, 14.0]
    s = re.sub(
        r"=\s*[\(\[]\s*-inf\s*,\s*([+-]?\d+(?:\.\d+)?)\s*[\]\)]",
        lambda m: f" <= {_clean_bound(m.group(1))}",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"=\s*[\(\[]\s*([+-]?\d+(?:\.\d+)?)\s*,\s*\+?inf\s*[\]\)]",
        lambda m: f" > {_clean_bound(m.group(1))}",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"=\s*[\(\[]\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*[\]\)]",
        lambda m: f": {_clean_bound(m.group(1))}–{_clean_bound(m.group(2))}",
        s,
    )
    s = s.replace("==", ": ")
    s = s.replace("_", " ")
    s = re.sub(r"\s+", " ", s).strip()
    if compact:
        s = s.replace(" <= ", "≤").replace(" >= ", "≥").replace(" > ", ">").replace(" < ", "<")
    return s


def _humanize_model_name(raw: Any) -> str:
    s = str(raw or "").strip()
    mapping = {
        "RandomForest": "Random Forest",
        "RandomForestClassifier": "Random Forest",
        "RandomForestRegressor": "Random Forest",
        "HistGradientBoosting": "Histogram Gradient Boosting",
        "HistGradientBoostingClassifier": "Histogram Gradient Boosting",
        "HistGradientBoostingRegressor": "Histogram Gradient Boosting",
        "LogisticRegression": "Logistic Regression",
        "Ridge": "Ridge Regression",
        "GradientBoosting": "Gradient Boosting",
    }
    return mapping.get(s, s if s and s != "Not recorded" else "Not recorded")


def _clip(text: Any, max_len: int = 140) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    return s if len(s) <= max_len else s[: max_len - 1].rstrip() + "…"


def _clean_cat_label(raw: Any) -> str:
    mapping = {
        "Groups less represented": "Population Representation",
        "Different feature patterns": "Feature Distribution",
        "Changed relationships": "Feature Relationships",
        "Data rule violations": "Data Consistency",
    }
    return mapping.get(str(raw or ""), str(raw or "Discrepancy"))


_M2_STATUS_MAP: Dict[str, Tuple[str, colors.Color, int]] = {
    "statistically_supported_missing": ("Confirmed Missing", RED, 0),
    "statistically_supported_underrepresented": ("Underrepresented", RED, 1),
    "statistically_supported_overrepresented": ("Overrepresented", AMBER, 2),
    "statistically_supported_divergence": ("Prevalence Shift", AMBER, 3),
    "statistically_supported_novel": ("Novel (Confirmed)", AMBER, 4),
    "descriptively_missing_unconfirmed": ("Missing (Review)", AMBER, 5),
    "descriptively_missing_low_support": ("Missing (Low Support)", MUTED, 6),
    "descriptive_gap_unconfirmed": ("Gap (Unconfirmed)", MUTED, 7),
    "descriptively_novel_low_support": ("Novel (Low Support)", MUTED, 8),
    "indeterminate_evidence": ("Indeterminate", MUTED, 9),
    "statistically_supported_equivalence": ("Equivalent", GREEN_OK, 10),
    "descriptive_reporting_only": ("Descriptive Only", MUTED, 11),
}

_METRIC_DEFINITIONS: Dict[str, str] = {
    "Balanced Accuracy": "Average recall across outcome groups, giving each group equal weight. Higher values indicate stronger performance.",
    "Macro F1": "Harmonic mean of precision and recall per outcome group, averaged equally. Higher values indicate better class balance.",
    "ROC-AUC": "Ability to separate outcome groups across decision thresholds. Higher values indicate stronger discrimination.",
    "PR-AUC": "Precision–recall trade-off for identifying positive cases while limiting false alarms. Particularly informative for imbalanced outcomes.",
    "Weighted F1": "Precision–recall balance across classes weighted by real test frequency. Higher values indicate stronger overall fit.",
    "Accuracy": "Proportion of held-out real records predicted correctly. Higher values indicate fewer misclassifications.",
    "R² Score": "Share of variance in the real outcome explained relative to predicting the mean. Higher values indicate stronger fit.",
    "RMSE": "Root mean squared error, penalizing larger prediction misses more heavily. Lower values indicate better accuracy.",
    "MAE": "Average absolute difference between predicted and actual real outcomes. Lower values indicate better accuracy.",
    "Explained Variance": "How closely predicted values track the dispersion of actual outcomes. Higher values indicate stronger fit.",
}


def _agq_evidence_info(raw: Any) -> Tuple[str, colors.Color, colors.Color]:
    s = str(raw or "").strip().lower()
    if s in ("supported", "confirmed"):
        return "Confirmed", GREEN_OK, GREEN_OK_BG
    if s in ("needs review", "review"):
        return "Review Required", AMBER, AMBER_BG
    return "Exploratory", MUTED, NEUTRAL_BG


def _m1_band(score: Any) -> Tuple[str, colors.Color, colors.Color]:
    if not _is_number(score):
        return "Not Computed", MUTED, NEUTRAL_BG
    v = float(score)
    if v >= 85.0:
        return "High Similarity", GREEN_OK, GREEN_OK_BG
    if v >= 65.0:
        return "Moderate Similarity", AMBER, AMBER_BG
    return "Low Similarity", RED, RED_BG


# ---------------------------------------------------------------------------
# Formal A4 Page Chrome (Restrained Running Header & Footer Inside Margins)
# ---------------------------------------------------------------------------

class _AvishkarCanvas(canvas.Canvas):
    def __init__(self, *args, report_id: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_states: List[Dict[str, Any]] = []
        self._report_id = report_id

    def showPage(self):
        self._saved_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_states)
        for st in self._saved_states:
            self.__dict__.update(st)
            self._draw_chrome(total)
            super().showPage()
        super().save()

    def _draw_chrome(self, total_pages: int):
        page_num = self._pageNumber
        self.saveState()

        if page_num == 1:
            # Restrained forest-green letterhead rule inside top margin
            self.setStrokeColor(FOREST)
            self.setLineWidth(2.0)
            self.line(MARGIN_X, PAGE_H - 16.0 * MM, PAGE_W - MARGIN_X, PAGE_H - 16.0 * MM)
        else:
            # Quiet running header strictly within the 24 mm top margin
            y_hdr = PAGE_H - 13.5 * MM
            self.setFont("Helvetica-Bold", 7.1)
            self.setFillColor(FOREST)
            self.drawString(MARGIN_X, y_hdr, "AVISHKAR")
            self.setFont("Helvetica", 7.1)
            self.setFillColor(MUTED)
            self.drawString(MARGIN_X + 43, y_hdr, "  |  Synthetic Data Authenticity & Utility Audit")
            if self._report_id:
                self.drawRightString(PAGE_W - MARGIN_X, y_hdr, f"Report {self._report_id}")
            self.setStrokeColor(RULE)
            self.setLineWidth(0.5)
            self.line(MARGIN_X, PAGE_H - 16.5 * MM, PAGE_W - MARGIN_X, PAGE_H - 16.5 * MM)

        # Quiet running footer strictly within the 22 mm bottom margin
        y_rule = 15.5 * MM
        y_txt = 11.2 * MM
        self.setStrokeColor(RULE_LIGHT)
        self.setLineWidth(0.5)
        self.line(MARGIN_X, y_rule, PAGE_W - MARGIN_X, y_rule)
        self.setFont("Helvetica", 6.9)
        self.setFillColor(MUTED)
        footer_left = "Avishkar · Synthetic Data Evaluation Report"
        if self._report_id:
            footer_left += f"  ·  {self._report_id}"
        self.drawString(MARGIN_X, y_txt, footer_left)
        self.drawRightString(PAGE_W - MARGIN_X, y_txt, f"Page {page_num} of {total_pages}")
        self.restoreState()


# ---------------------------------------------------------------------------
# Formal Editorial Typography & Reusable Flowables
# ---------------------------------------------------------------------------

def _build_styles() -> Dict[str, ParagraphStyle]:
    return {
        "brand": ParagraphStyle("brand", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=FOREST, spaceAfter=2),
        "cover_kicker": ParagraphStyle("cover_kicker", fontName="Helvetica-Bold", fontSize=7.3, leading=9.5, textColor=SAGE, spaceAfter=4),
        "cover_title": ParagraphStyle("cover_title", fontName="Times-Bold", fontSize=24.0, leading=28.5, textColor=FOREST_DARK, spaceAfter=6),
        "cover_sub": ParagraphStyle("cover_sub", fontName="Times-Italic", fontSize=10.6, leading=14.6, textColor=MUTED, spaceAfter=14),
        "sec_num": ParagraphStyle("sec_num", fontName="Helvetica-Bold", fontSize=7.2, leading=9.5, textColor=SAGE, spaceAfter=2),
        "h1": ParagraphStyle("h1", fontName="Times-Bold", fontSize=16.0, leading=19.8, textColor=FOREST_DARK, spaceAfter=3),
        "h1_sub": ParagraphStyle("h1_sub", fontName="Helvetica", fontSize=8.6, leading=12.0, textColor=MUTED, spaceAfter=7),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=9.3, leading=12.6, textColor=FOREST, spaceBefore=12, spaceAfter=4),
        "body": ParagraphStyle("body", fontName="Helvetica", fontSize=8.7, leading=13.0, textColor=INK, spaceAfter=5),
        "body_sm": ParagraphStyle("body_sm", fontName="Helvetica", fontSize=8.0, leading=11.6, textColor=INK, spaceAfter=3),
        "fig_note": ParagraphStyle("fig_note", fontName="Helvetica", fontSize=8.1, leading=11.8, textColor=INK, spaceBefore=2, spaceAfter=8),
        "muted": ParagraphStyle("muted", fontName="Helvetica", fontSize=7.3, leading=10.1, textColor=MUTED),
        "caption": ParagraphStyle("caption", fontName="Helvetica-Oblique", fontSize=7.2, leading=9.8, textColor=MUTED, spaceBefore=4, spaceAfter=2),
        "meta_k": ParagraphStyle("meta_k", fontName="Helvetica-Bold", fontSize=6.8, leading=8.8, textColor=MUTED),
        "meta_v": ParagraphStyle("meta_v", fontName="Helvetica", fontSize=8.2, leading=10.8, textColor=INK),
        "th": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=7.3, leading=9.6, textColor=FOREST_DARK),
        "th_r": ParagraphStyle("th_r", fontName="Helvetica-Bold", fontSize=7.3, leading=9.6, textColor=FOREST_DARK, alignment=2),
        "td": ParagraphStyle("td", fontName="Helvetica", fontSize=7.7, leading=10.5, textColor=INK),
        "td_b": ParagraphStyle("td_b", fontName="Helvetica-Bold", fontSize=7.7, leading=10.5, textColor=FOREST_DARK),
        "td_r": ParagraphStyle("td_r", fontName="Helvetica", fontSize=7.7, leading=10.5, textColor=INK, alignment=2),
        "td_m": ParagraphStyle("td_m", fontName="Helvetica", fontSize=7.4, leading=10.1, textColor=MUTED),
        "finding_t": ParagraphStyle("finding_t", fontName="Helvetica-Bold", fontSize=8.6, leading=11.4, textColor=FOREST_DARK),
        "callout": ParagraphStyle("callout", fontName="Helvetica", fontSize=8.2, leading=12.0, textColor=INK),
        "final_stmt": ParagraphStyle("final_stmt", fontName="Times-Bold", fontSize=11.0, leading=15.4, textColor=FOREST_DARK),
        "col_h": ParagraphStyle("col_h", fontName="Helvetica-Bold", fontSize=7.5, leading=9.8, textColor=FOREST_DARK, spaceAfter=4),
        "bullet": ParagraphStyle("bullet", fontName="Helvetica", fontSize=8.1, leading=11.8, textColor=INK, leftIndent=11, firstLineIndent=-7, spaceAfter=3),
    }


def _section_header(num: str, title: str, subtitle: str, st: Dict[str, ParagraphStyle]) -> List[Any]:
    return [
        Paragraph(num.upper(), st["sec_num"]),
        Paragraph(_esc(title), st["h1"]),
        Paragraph(_esc(subtitle), st["h1_sub"]),
        HRFlowable(width="100%", thickness=0.8, color=SAGE_MID, spaceAfter=11, spaceBefore=0),
    ]


def _notice_box(
    html_text: str,
    st: Dict[str, ParagraphStyle],
    accent: colors.Color = FOREST,
    bg: colors.Color = IVORY,
    border: colors.Color = RULE,
) -> Table:
    tbl = Table([[Paragraph(html_text, st["callout"])]], colWidths=[CONTENT_W])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 2.5, accent),
        ("BOX", (0, 0), (-1, -1), 0.4, border),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("RIGHTPADDING", (0, 0), (-1, -1), 11),
    ]))
    return tbl


def _styled_table(
    rows: List[List[Any]],
    widths: Sequence[float],
    header_bg: colors.Color = SAGE_LIGHT,
    pad_v: int = 5.5,
) -> Table:
    tbl = Table(rows, colWidths=list(widths), repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("LINEABOVE", (0, 0), (-1, 0), 0.8, FOREST),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, SAGE_MID),
        ("LINEBELOW", (0, 1), (-1, -2), 0.35, RULE_LIGHT),
        ("LINEBELOW", (0, -1), (-1, -1), 0.7, RULE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, colors.HexColor("#fcfcf9")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
    ]))
    return tbl


def _center_figure(drawing: Drawing) -> Table:
    """Place a drawing centered strictly within CONTENT_W without stretching into margins."""
    tbl = Table([[drawing]], colWidths=[CONTENT_W])
    tbl.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return tbl


# ---------------------------------------------------------------------------
# Restrained Vector Figures (always inside CONTENT_W, dynamic from real data)
# ---------------------------------------------------------------------------

def _chart_record_volume(real_n: Optional[int], synth_n: Optional[int]) -> Optional[Drawing]:
    if not (_is_number(real_n) and _is_number(synth_n)):
        return None
    w = CONTENT_W * 0.90
    h = 92
    d = Drawing(w, h)
    d.add(Rect(0, 0, w, h, fillColor=IVORY, strokeColor=RULE_LIGHT, strokeWidth=0.6))
    d.add(String(14, h - 18, "Dataset Record Volume Comparison", fontName="Helvetica-Bold", fontSize=8.0, fillColor=FOREST_DARK))
    max_v = max(float(real_n), float(synth_n), 1.0)
    bar_left = 108
    bar_max = w - bar_left - 86
    for idx, (label, val, col) in enumerate([
        ("Reference Dataset", float(real_n), FOREST),
        ("Synthetic Dataset", float(synth_n), SAGE),
    ]):
        y = h - 46 - idx * 28
        d.add(String(14, y + 4, label, fontName="Helvetica", fontSize=7.6, fillColor=INK))
        d.add(Rect(bar_left, y, bar_max, 13, fillColor=RULE_LIGHT, strokeColor=None))
        bw = max(2.5, (val / max_v) * bar_max)
        d.add(Rect(bar_left, y, bw, 13, fillColor=col, strokeColor=None))
        d.add(String(bar_left + bar_max + 8, y + 3.5, f"{int(val):,} records", fontName="Helvetica-Bold", fontSize=7.3, fillColor=FOREST_DARK))
    return d


def _chart_feature_shifts(items: List[Dict[str, Any]]) -> Optional[Drawing]:
    top = [x for x in items if _is_number(x.get("dist"))][:5]
    if not top:
        return None
    w = CONTENT_W * 0.96
    h = 162
    d = Drawing(w, h)
    d.add(Rect(0, 0, w, h, fillColor=WHITE, strokeColor=RULE_LIGHT, strokeWidth=0.6))
    d.add(String(14, h - 18, "Largest Feature-Level Distribution Distances", fontName="Helvetica-Bold", fontSize=8.1, fillColor=FOREST_DARK))
    chart = HorizontalBarChart()
    chart.x = 112
    chart.y = 32
    chart.width = w - 156
    chart.height = h - 62
    chart.data = [[round(float(x["dist"]), 4) for x in reversed(top)]]
    chart.categoryAxis.categoryNames = [_clip(x["name"], 20) for x in reversed(top)]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 7.3
    chart.categoryAxis.labels.fillColor = INK
    chart.categoryAxis.strokeColor = RULE
    chart.valueAxis.valueMin = 0
    max_d = max(float(x["dist"]) for x in top)
    chart.valueAxis.valueMax = max(0.1, round(max_d * 1.28, 2))
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 6.9
    chart.valueAxis.labels.fillColor = MUTED
    chart.valueAxis.strokeColor = RULE_LIGHT
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.gridStrokeColor = RULE_LIGHT
    chart.valueAxis.gridStrokeWidth = 0.4
    chart.bars[0].fillColor = FOREST
    chart.bars[0].strokeColor = None
    chart.barLabelFormat = "%.3f"
    chart.barLabels.fontName = "Helvetica-Bold"
    chart.barLabels.fontSize = 6.8
    chart.barLabels.fillColor = FOREST_DARK
    chart.barLabels.nudge = 14
    d.add(chart)
    d.add(String(chart.x + chart.width / 2 - 58, 9, "Normalized Distance (0 = identical)", fontName="Helvetica", fontSize=6.9, fillColor=MUTED))
    return d


def _chart_subgroup_shares(subgroups: List[Dict[str, Any]]) -> Optional[Drawing]:
    valid = []
    for sg in subgroups:
        rp = sg.get("reference_prevalence")
        sp = sg.get("synthetic_prevalence")
        if _is_number(rp) and _is_number(sp):
            desc = _humanize_expr((sg.get("subgroup") or {}).get("description") or sg.get("description") or sg.get("subgroup_id") or "Subgroup", compact=True)
            valid.append((_clip(desc, 28), float(rp) * 100.0, float(sp) * 100.0))
        if len(valid) >= 6:
            break
    if not valid:
        return None
    w = CONTENT_W * 0.98
    h = 196
    d = Drawing(w, h)
    d.add(Rect(0, 0, w, h, fillColor=WHITE, strokeColor=RULE_LIGHT, strokeWidth=0.6))
    d.add(String(12, h - 17, "Reference vs. Synthetic Share (%) — Prioritized Subgroups", fontName="Helvetica-Bold", fontSize=8.0, fillColor=FOREST_DARK))
    # Inline legend inside figure frame
    d.add(Rect(w - 158, h - 19, 7, 7, fillColor=FOREST, strokeColor=None))
    d.add(String(w - 147, h - 18, "Reference (%)", fontName="Helvetica", fontSize=6.9, fillColor=INK))
    d.add(Rect(w - 82, h - 19, 7, 7, fillColor=SAGE, strokeColor=None))
    d.add(String(w - 71, h - 18, "Synthetic (%)", fontName="Helvetica", fontSize=6.9, fillColor=INK))

    chart = HorizontalBarChart()
    chart.x = 148
    chart.y = 33
    chart.width = w - 172
    chart.height = h - 62
    chart.data = [
        [round(v[1], 2) for v in reversed(valid)],
        [round(v[2], 2) for v in reversed(valid)],
    ]
    chart.categoryAxis.categoryNames = [v[0] for v in reversed(valid)]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 6.9
    chart.categoryAxis.labels.fillColor = INK
    chart.categoryAxis.strokeColor = RULE
    chart.valueAxis.valueMin = 0
    max_p = max(max(v[1], v[2]) for v in valid)
    chart.valueAxis.valueMax = min(100, max(10, math.ceil(max_p * 1.18 / 5) * 5))
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 6.8
    chart.valueAxis.labels.fillColor = MUTED
    chart.valueAxis.labelTextFormat = "%d%%"
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.gridStrokeColor = RULE_LIGHT
    chart.valueAxis.gridStrokeWidth = 0.4
    chart.bars[0].fillColor = FOREST
    chart.bars[0].strokeColor = None
    chart.bars[1].fillColor = SAGE
    chart.bars[1].strokeColor = None
    chart.groupSpacing = 7
    chart.barSpacing = 1.5
    d.add(chart)
    d.add(String(chart.x + chart.width / 2 - 42, 9, "Share of Dataset Records (%)", fontName="Helvetica", fontSize=6.9, fillColor=MUTED))
    return d


def _chart_m3_categories(cat_counts: Dict[str, int]) -> Optional[Drawing]:
    cats = [
        ("Representation", int(cat_counts.get("Groups less represented", 0))),
        ("Distribution", int(cat_counts.get("Different feature patterns", 0))),
        ("Relationships", int(cat_counts.get("Changed relationships", 0))),
        ("Consistency", int(cat_counts.get("Data rule violations", 0))),
    ]
    if sum(c[1] for c in cats) == 0:
        return None
    w = CONTENT_W * 0.84
    h = 128
    d = Drawing(w, h)
    d.add(Rect(0, 0, w, h, fillColor=WHITE, strokeColor=RULE_LIGHT, strokeWidth=0.6))
    d.add(String(14, h - 17, "Reported Discrepancy Findings by Category", fontName="Helvetica-Bold", fontSize=8.0, fillColor=FOREST_DARK))
    chart = VerticalBarChart()
    chart.x = 56
    chart.y = 24
    chart.width = w - 78
    chart.height = h - 50
    chart.data = [[c[1] for c in cats]]
    chart.categoryAxis.categoryNames = [c[0] for c in cats]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 7.3
    chart.categoryAxis.labels.fillColor = INK
    chart.categoryAxis.strokeColor = RULE
    chart.valueAxis.valueMin = 0
    max_c = max(c[1] for c in cats)
    chart.valueAxis.valueMax = max(2, int(math.ceil(max_c * 1.28)))
    chart.valueAxis.valueStep = max(1, int(math.ceil(chart.valueAxis.valueMax / 4)))
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 6.9
    chart.valueAxis.labels.fillColor = MUTED
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.gridStrokeColor = RULE_LIGHT
    chart.valueAxis.gridStrokeWidth = 0.4
    chart.bars[0].fillColor = FOREST
    chart.bars[0].strokeColor = None
    chart.barLabelFormat = "%d"
    chart.barLabels.fontName = "Helvetica-Bold"
    chart.barLabels.fontSize = 7.1
    chart.barLabels.fillColor = FOREST_DARK
    chart.barLabels.nudge = 6
    d.add(chart)
    d.add(String(12, chart.y + chart.height / 2 - 3, "Count", fontName="Helvetica", fontSize=6.9, fillColor=MUTED))
    return d


def _chart_predictive_utility(metrics: List[Dict[str, Any]], target_name: str) -> Optional[Drawing]:
    valid = [m for m in metrics if _is_number(m.get("real")) and _is_number(m.get("synth"))]
    if not valid:
        return None
    w = CONTENT_W * 0.94
    h = 194
    d = Drawing(w, h)
    d.add(Rect(0, 0, w, h, fillColor=WHITE, strokeColor=RULE_LIGHT, strokeWidth=0.6))
    d.add(String(14, h - 18, "Model Performance on Held-Out Real Data", fontName="Helvetica-Bold", fontSize=8.0, fillColor=FOREST_DARK))
    d.add(Rect(w - 178, h - 19, 7, 7, fillColor=FOREST, strokeColor=None))
    d.add(String(w - 167, h - 18, "Real-Trained", fontName="Helvetica", fontSize=6.9, fillColor=INK))
    d.add(Rect(w - 100, h - 19, 7, 7, fillColor=SAGE, strokeColor=None))
    d.add(String(w - 89, h - 18, "Synthetic-Trained", fontName="Helvetica", fontSize=6.9, fillColor=INK))

    chart = VerticalBarChart()
    chart.x = 46
    chart.y = 35
    chart.width = w - 68
    chart.height = h - 66
    chart.data = [
        [float(m["real"]) for m in valid],
        [float(m["synth"]) for m in valid],
    ]
    chart.categoryAxis.categoryNames = [m["name"] for m in valid]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 7.3
    chart.categoryAxis.labels.fillColor = INK
    chart.categoryAxis.strokeColor = RULE
    has_unbounded = any(m.get("unbounded") for m in valid)
    max_v = max(max(float(m["real"]), float(m["synth"])) for m in valid)
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = round(max_v * 1.22, 2) if has_unbounded else 1.0
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 6.9
    chart.valueAxis.labels.fillColor = MUTED
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.gridStrokeColor = RULE_LIGHT
    chart.valueAxis.gridStrokeWidth = 0.4
    chart.bars[0].fillColor = FOREST
    chart.bars[0].strokeColor = None
    chart.bars[1].fillColor = SAGE
    chart.bars[1].strokeColor = None
    chart.groupSpacing = 14
    chart.barSpacing = 2.5
    chart.barLabelFormat = "%.2f"
    chart.barLabels.fontName = "Helvetica"
    chart.barLabels.fontSize = 6.4
    chart.barLabels.fillColor = INK
    chart.barLabels.nudge = 6
    d.add(chart)
    d.add(String(chart.x + chart.width / 2 - 48, 9, "Evaluation Measure", fontName="Helvetica", fontSize=6.9, fillColor=MUTED))
    d.add(String(12, chart.y + chart.height / 2 - 4, "Score", fontName="Helvetica", fontSize=6.8, fillColor=MUTED))
    return d


# ---------------------------------------------------------------------------
# Strict Session Data Extractors (zero fabrication, zeros preserved)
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
    gf_cache = session.get("global_fidelity_cache") or {}
    num_cols = gf_cache.get("numerical_columns_count")
    cat_cols = gf_cache.get("categorical_columns_count")
    if num_cols is None and real_df is not None:
        num_cols = int(real_df.select_dtypes(include="number").shape[1])
    if cat_cols is None and real_df is not None:
        cat_cols = int(real_df.shape[1] - (num_cols or 0))
    return {
        "real_name": session.get("real_filename") or "Reference dataset",
        "synth_name": session.get("synth_filename") or "Synthetic dataset",
        "audit_name": session.get("name") or session.get("id") or "Audit Session",
        "real_rows": real_rows,
        "synth_rows": synth_rows,
        "real_cols": real_cols,
        "synth_cols": synth_cols,
        "matched_cols": matched_cols,
        "num_cols": num_cols,
        "cat_cols": cat_cols,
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
            "real_val": f"mean {_fmt_num(nm.get('holdout_mean'), '.2f')}" if _is_number(nm.get("holdout_mean")) else "Not available",
            "synth_val": f"mean {_fmt_num(nm.get('synthetic_mean'), '.2f')}" if _is_number(nm.get("synthetic_mean")) else "Not available",
            "dist": float(w) if _is_number(w) else 0.0,
            "diff_label": f"{_fmt_num(w, '.3f')} (W<sub>1</sub>)" if _is_number(w) else "Not available",
            "metric_name": "normalized Wasserstein-1 distance",
        })
    for cm in cache.get("categorical_metrics") or []:
        if not isinstance(cm, dict):
            continue
        tvd = cm.get("tvd")
        novel = int(cm.get("novel_levels") or 0)
        dropped = int(cm.get("dropped_levels") or 0)
        shifted.append({
            "name": cm.get("column") or "Feature",
            "kind": "Categorical",
            "real_val": "Category shares",
            "synth_val": f"{novel} new / {dropped} absent" if (novel or dropped) else "Matching categories",
            "dist": float(tvd) if _is_number(tvd) else 0.0,
            "diff_label": f"{_fmt_num(tvd, '.3f')} (TVD)" if _is_number(tvd) else "Not available",
            "metric_name": "Total Variation Distance",
        })
    shifted.sort(key=lambda x: x["dist"], reverse=True)

    return {
        "available": True,
        "score": float(score) if _is_number(score) else None,
        "w_norm_mean": idx.get("w_norm_mean"),
        "tvd_mean": _first_not_none(idx.get("tvd_mean"), cache.get("mean_categorical_tvd")),
        "corr_err_f": idx.get("corr_err_f"),
        "combined_assoc_err": idx.get("combined_assoc_err"),
        "is_partial": bool(idx.get("is_partially_weighted")),
        "has_critical": bool((idx.get("critical_defects") or {}).get("has_critical_defects")),
        "critical_defects": idx.get("critical_defects") or {},
        "max_missing_rate_diff": cache.get("max_missing_rate_diff"),
        "equalized_sample_size": bool(cache.get("equalized_sample_size", False)),
        "comparison_sample_size": cache.get("comparison_sample_size"),
        "reference_row_count": cache.get("reference_row_count"),
        "synthetic_row_count": cache.get("synthetic_row_count"),
        "warnings": list(cache.get("warnings") or []),
        "ref_viols": int((idx.get("critical_defects") or {}).get("reference_integrity_violations_count") or (cache.get("domain_integrity") or {}).get("with_real_violations") or 0),
        "synth_viols": int((cache.get("domain_integrity") or {}).get("with_synthetic_violations") or 0),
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
    c_miss = int(st.get("statistically_supported_missing") or 0)
    c_under = int(st.get("statistically_supported_underrepresented") or 0)
    c_over = int(st.get("statistically_supported_overrepresented") or 0)
    c_div = int(st.get("statistically_supported_divergence") or 0)
    c_novel = int(st.get("statistically_supported_novel") or 0)
    c_eq = int(st.get("statistically_supported_equivalence") or 0)
    confirmed_issues = c_miss + c_under + c_over + c_div + c_novel
    review_cnt = (
        int(st.get("descriptively_missing_unconfirmed") or 0)
        + int(st.get("descriptively_missing_low_support") or 0)
        + int(st.get("indeterminate_evidence") or 0)
    )

    raw_sgs = [x for x in (pr.get("subgroup_results") or []) if isinstance(x, dict)]
    raw_sgs.sort(key=lambda x: (
        _M2_STATUS_MAP.get(str(x.get("status") or ""), ("", MUTED, 99))[2],
        -abs(float(x["absolute_difference"])) if _is_number(x.get("absolute_difference")) else 0.0,
    ))
    return {
        "available": True,
        "total_mined": pr.get("total_candidates_mined"),
        "evaluated": _first_not_none(pr.get("evaluated_subgroups_count"), len(raw_sgs)),
        "inferential": pr.get("inferential_subgroups_count"),
        "confirmed_missing": c_miss,
        "confirmed_under": c_under,
        "confirmed_over": c_over,
        "confirmed_div": c_div,
        "confirmed_novel": c_novel,
        "confirmed_eq": c_eq,
        "confirmed_issues": confirmed_issues,
        "review_cnt": review_cnt,
        "subgroups": raw_sgs,
        "ref_total": pr.get("reference_row_count"),
        "synth_total": pr.get("synthetic_row_count"),
    }


def _extract_m3(session: Dict[str, Any]) -> Dict[str, Any]:
    gq = session.get("gap_quantification_cache")
    if not isinstance(gq, dict) or not gq:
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

    ev_rank = {"Confirmed": 0, "Review Required": 1, "Exploratory": 2}
    findings.sort(key=lambda f: (ev_rank[_agq_evidence_info(f.get("evidence_status"))[0]], int(f.get("rank") or 9999)))
    ev_conf = sum(1 for f in findings if _agq_evidence_info(f.get("evidence_status"))[0] == "Confirmed")
    ev_rev = len(findings) - ev_conf
    return {
        "available": True,
        "total": _first_not_none(summ.get("gaps_identified"), len(findings)),
        "confirmed": ev_conf if findings else int(summ.get("supported_by_evidence") or 0),
        "review": ev_rev if findings else int(summ.get("need_further_review") or 0),
        "omitted_rels": int(summ.get("relationship_findings_omitted") or 0),
        "rel_family": summ.get("relationship_fdr_family_size"),
        "num_family": summ.get("numeric_fdr_family_size"),
        "cat_counts": cat_counts,
        "findings": findings,
    }


def _extract_m4(session: Dict[str, Any]) -> Dict[str, Any]:
    ur = session.get("utility_results")
    if not isinstance(ur, dict) or not ur:
        return {"status": "Not Evaluated", "reason": "Predictive utility evaluation was not performed for this session."}
    raw_st = str(ur.get("status") or "").lower()
    if raw_st in ("failed", "error"):
        _prov_f = ((ur.get("module4_result") or {}).get("provenance_check") or {})
        _p_flag = " (FAILED / RISK DETECTED — provenance overlap or test-set exposure)" if str(_prov_f.get("status") or "").lower() == "failed" else ""
        return {"status": "Evaluation Failed", "reason": f"{ur.get('message') or 'Model evaluation failed.'}{_p_flag}"}
    if raw_st in ("unavailable", "skipped", "ineligible"):
        lbl = "Unavailable" if raw_st in ("unavailable", "ineligible") else "Not Evaluated"
        return {"status": lbl, "reason": ur.get("reason") or "No suitable prediction outcome was available for evaluation."}

    task = str(ur.get("task_type") or "binary_classification").lower()
    metrics: List[Dict[str, Any]] = []
    test_n: Optional[int] = None
    train_r: Optional[int] = None
    train_s: Optional[int] = None
    is_bench = False

    m4r = ur.get("module4_result") or {}
    sm_raw = m4r.get("size_matched_comparison") if isinstance(m4r.get("size_matched_comparison"), dict) else None
    is_size_matched = False
    unadjusted_note = None
    if sm_raw and sm_raw.get("matched_training_size") is not None and task == "binary_classification":
        is_size_matched = True
        matched_n = int(sm_raw["matched_training_size"])
        tr_orig = ur.get("trtr_baseline") or {}
        ts_orig = ur.get("tstr_synthetic") or {}
        test_n = _first_not_none(m4r.get("test_record_count"), tr_orig.get("test_samples"))
        train_r = matched_n
        train_s = matched_n
        tr = {
            "balanced_accuracy": sm_raw.get("overall_real_balanced_accuracy"),
            "macro_f1": sm_raw.get("overall_real_macro_f1"),
            "roc_auc": sm_raw.get("overall_real_roc_auc"),
            "pr_auc": sm_raw.get("overall_real_pr_auc"),
        }
        ts = {
            "balanced_accuracy": sm_raw.get("overall_synthetic_matched_balanced_accuracy"),
            "macro_f1": sm_raw.get("overall_synthetic_matched_macro_f1"),
            "roc_auc": sm_raw.get("overall_synthetic_matched_roc_auc"),
            "pr_auc": sm_raw.get("overall_synthetic_matched_pr_auc"),
        }
        specs = [("Balanced Accuracy", "balanced_accuracy", False, False), ("Macro F1", "macro_f1", False, False), ("ROC-AUC", "roc_auc", False, False), ("PR-AUC", "pr_auc", False, False)]
        for lbl, key, lower_better, unbounded in specs:
            rv, sv = tr.get(key), ts.get(key)
            if _is_number(rv) or _is_number(sv):
                delta = (float(sv) - float(rv)) if (_is_number(rv) and _is_number(sv)) else None
                metrics.append({"name": lbl, "real": rv, "synth": sv, "delta": delta, "lower_better": lower_better, "unbounded": unbounded})
        unadj = ur.get("unadjusted_comparison")
        if isinstance(unadj, dict) and unadj.get("real_train_samples") and unadj.get("synth_train_samples"):
            unadjusted_note = (
                f"Unadjusted full-sample comparison used {unadj['real_train_samples']:,} real vs {unadj['synth_train_samples']:,} "
                "synthetic training rows; headline metrics above are size-matched to remove training-size confounding."
            )
    elif ur.get("trtr_baseline") and ur.get("tstr_synthetic"):
        tr, ts = ur["trtr_baseline"], ur["tstr_synthetic"]
        test_n, train_r, train_s = tr.get("test_samples"), tr.get("training_samples"), ts.get("training_samples")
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
        test_n, train_r, train_s = br.get("test_samples"), br.get("training_samples"), bs.get("training_samples")
        for lbl, key in [("Balanced Accuracy", "balanced_accuracy_mean"), ("Macro F1", "macro_f1_mean"), ("ROC-AUC", "roc_auc_mean"), ("PR-AUC", "pr_auc_mean")]:
            rv, sv = br.get(key), bs.get(key)
            if _is_number(rv) or _is_number(sv):
                delta = (float(sv) - float(rv)) if (_is_number(rv) and _is_number(sv)) else None
                metrics.append({"name": lbl, "real": rv, "synth": sv, "delta": delta, "lower_better": False, "unbounded": False})
    else:
        return {"status": "Not Evaluated", "reason": "No predictive evaluation metrics were recorded for this session."}

    prov = m4r.get("provenance_check") or m4r.get("provenance") or {}
    raw_model = m4r.get("classifier_family") or ur.get("classifier_family") or ("HistGradientBoosting" if is_bench else "Not recorded")
    return {
        "status": "Evaluated",
        "is_bench": is_bench,
        "is_size_matched": is_size_matched,
        "unadjusted_note": unadjusted_note,
        "uncertainty_note": ur.get("uncertainty_note"),
        "target": ur.get("target_column") or ("y" if is_bench else "outcome"),
        "positive_label": ur.get("positive_class") or ur.get("positive_label"),
        "task_label": {"binary_classification": "Binary Classification", "multiclass_classification": "Multiclass Classification", "regression": "Regression"}.get(task, task.replace("_", " ").title()),
        "metrics": metrics,
        "test_n": test_n,
        "train_r": train_r,
        "train_s": train_s,
        "model_family": _humanize_model_name(raw_model),
        "seed": (m4r.get("task_config") or {}).get("random_state") or (ur.get("evaluation_seeds") if is_bench else None),
        "prov_status": prov.get("status"),
        "overlap_count": prov.get("exact_record_overlap_count"),
        "subgroups": [x for x in (m4r.get("subgroup_results") or []) if isinstance(x, dict)],
    }


def _m4_assessment(m4: Dict[str, Any]) -> Tuple[str, str, colors.Color, colors.Color]:
    if m4["status"] != "Evaluated":
        return m4["status"], m4.get("reason") or "Predictive evaluation was not performed.", MUTED, NEUTRAL_BG
    paired = [m for m in m4["metrics"] if _is_number(m.get("delta"))]
    if not paired:
        return "Incomplete", "Paired metric differences were not available for comparison.", MUTED, NEUTRAL_BG
    favs = [(-float(m["delta"]) if m["lower_better"] else float(m["delta"])) for m in paired]
    higher = sum(1 for v in favs if v > 0.005)
    lower = sum(1 for v in favs if v < -0.005)
    largest = max(paired, key=lambda m: abs(float(m["delta"])))
    if lower == len(paired):
        return (
            "Lower Utility",
            f"The synthetic-trained model scored below the real-trained baseline across all {len(paired)} evaluated measures, most notably on {largest['name']} ({_fmt_signed(largest['delta'], 4)}). Assess downstream risk before relying on synthetic training data for this outcome.",
            AMBER,
            AMBER_BG,
        )
    if higher == len(paired):
        return (
            "Higher on Split",
            f"The synthetic-trained model scored above the real-trained baseline across all {len(paired)} evaluated measures, with the largest gain on {largest['name']} ({_fmt_signed(largest['delta'], 4)}). Because this reflects a single held-out split, it does not establish universal equivalence or superiority over real data.",
            GREEN_OK,
            GREEN_OK_BG,
        )
    if higher > 0 and lower > 0:
        return (
            "Mixed Results",
            f"Results varied by measure ({higher} favorable, {lower} lower), with the largest difference in {largest['name']} ({_fmt_signed(largest['delta'], 4)}). Selection of synthetic training data should be guided by the metric most aligned with the intended decision task.",
            AMBER,
            AMBER_BG,
        )
    return (
        "Similar Utility",
        f"The synthetic-trained model performed closely to the real-trained baseline across evaluated measures on this held-out split (largest difference: {largest['name']} {_fmt_signed(largest['delta'], 4)}).",
        GREEN_OK,
        GREEN_OK_BG,
    )


def _overall_status(m1: Dict[str, Any], m2: Dict[str, Any], m3: Dict[str, Any], m4: Dict[str, Any]) -> str:
    done = sum([m1["available"], m2["available"], m3["available"], m4["status"] == "Evaluated"])
    if done == 0:
        return "Incomplete (No Results)"
    if done == 4:
        return "Completed"
    return f"Partial ({done} of 4 Dimensions)"


# ---------------------------------------------------------------------------
# Concise, Natural-Prose Figure Interpretations (evidence-driven, no templates)
# ---------------------------------------------------------------------------

def _explain_volume_chart(ds: Dict[str, Any]) -> str:
    rn, sn = ds.get("real_rows"), ds.get("synth_rows")
    if not (_is_number(rn) and _is_number(sn)):
        return ""
    if int(rn) == int(sn):
        return (
            f"The reference and synthetic datasets are identically sized at {int(rn):,} records each. "
            "Equal record counts simplify direct prevalence comparisons and avoid artificial precision imbalance between the two cohorts."
        )
    ratio = max(rn, sn) / max(min(rn, sn), 1)
    larger = "reference" if rn > sn else "synthetic"
    return (
        f"This comparison contrasts total record counts between the reference ({int(rn):,}) and synthetic ({int(sn):,}) datasets. "
        f"The {larger} dataset is {ratio:.1f}× larger; differences in sample size should be considered when interpreting confidence intervals and small-subgroup coverage."
    )


def _explain_m1_chart(m1: Dict[str, Any]) -> str:
    feats = [f for f in (m1.get("features") or []) if _is_number(f.get("dist"))]
    if not feats:
        return ""
    top = feats[0]
    if top["dist"] < 0.05:
        return (
            f"Feature-level distances are uniformly small across the {len(feats)} evaluated attributes, "
            f"with the largest deviation in '{top['name']}' ({top['dist']:.3f} {top['metric_name']}). "
            "This suggests marginal distributions are closely aligned within the evaluated scope."
        )
    second = f" and '{feats[1]['name']}' ({feats[1]['dist']:.3f})" if len(feats) > 1 and feats[1]["dist"] >= 0.05 else ""
    return (
        f"This chart ranks individual attributes by marginal distribution distance between the reference and synthetic datasets. "
        f"The largest shift appears in '{top['name']}' ({top['dist']:.3f} {top['metric_name']}){second}. "
        "Even when aggregate similarity is favorable, localized marginal shifts can affect downstream analyses relying on these features."
    )


def _explain_m2_chart(m2: Dict[str, Any]) -> str:
    sgs = m2.get("subgroups") or []
    if not sgs:
        return ""
    lead = sgs[0]
    desc = _humanize_expr((lead.get("subgroup") or {}).get("description") or lead.get("description") or "top segment")
    rp, sp, ad = lead.get("reference_prevalence"), lead.get("synthetic_prevalence"), lead.get("absolute_difference")
    if m2["confirmed_issues"] > 0 and _is_number(rp) and _is_number(sp) and _is_number(ad):
        direction = "lower" if float(ad) < 0 else "higher"
        return (
            f"The comparison contrasts dataset shares across prioritized population segments. "
            f"The highest-priority discrepancy occurs in '{_clip(desc, 56)}', which is {abs(float(ad))*100:.1f} percentage points {direction} in the synthetic data ({float(rp)*100:.1f}% reference vs. {float(sp)*100:.1f}% synthetic). "
            "Reduced coverage warrants targeted review, though a prevalence shift alone does not establish real-world bias or downstream harm."
        )
    return (
        f"The comparison displays dataset shares for prioritized segments drawn from {_fmt_int(m2['evaluated'])} evaluated subgroups. "
        "No statistically confirmed missingness or representation gap exceeded confirmatory thresholds among the evaluated slices; rare unexamined intersections may still differ."
    )


def _explain_m3_chart(m3: Dict[str, Any]) -> str:
    cc = m3["cat_counts"]
    nonzero = [
        (lbl, cc[key])
        for lbl, key in [
            ("population representation", "Groups less represented"),
            ("feature distribution", "Different feature patterns"),
            ("feature relationships", "Changed relationships"),
            ("data consistency", "Data rule violations"),
        ]
        if cc.get(key, 0) > 0
    ]
    if not nonzero:
        return (
            "No discrepancy findings exceeded reporting thresholds across the four evaluated categories. "
            "Absence of flagged items indicates no detected threshold breach, not proof that unexamined structural constraints are preserved."
        )
    summary = ", ".join(f"{cnt} {lbl}" for lbl, cnt in nonzero)
    rel_note = (
        " No altered pairwise relationships were flagged among the evaluated pairs."
        if cc.get("Changed relationships", 0) == 0 and m3.get("rel_family") not in (None, 0)
        else ""
    )
    return (
        f"Findings are grouped by type of structural or distributional discrepancy: {summary}.{rel_note} "
        "Concentrating review on confirmed items ensures remediation addresses supported deviations rather than exploratory noise."
    )


def _explain_m4_chart(m4: Dict[str, Any]) -> str:
    lbl, interp, _, _ = _m4_assessment(m4)
    return (
        f"This comparison evaluates a model trained on reference data against an identically configured model trained on synthetic data, "
        f"both tested on the same held-out real records. {interp}"
    )


def _build_recommendations(m1: Dict[str, Any], m2: Dict[str, Any], m3: Dict[str, Any], m4: Dict[str, Any]) -> List[Tuple[str, str]]:
    recs: List[Tuple[str, str]] = []
    if m3["available"]:
        if m3["cat_counts"].get("Data rule violations", 0) > 0:
            recs.append(("High", "Apply validation constraints to remove synthetic records that violate domain rules documented in Section 05."))
        rels = [f for f in m3["findings"] if f.get("gap_category") == "Changed relationships"]
        if rels:
            nm = _humanize_expr(rels[0].get("feature_or_group") or rels[0].get("title") or "paired features")
            recs.append(("High", f"Inspect joint dependency modeling for {nm}, the strongest confirmed relationship discrepancy."))
    if m2["available"] and (m2["confirmed_missing"] > 0 or m2["confirmed_under"] > 0):
        top = m2["subgroups"][0] if m2["subgroups"] else None
        desc = _humanize_expr((top or {}).get("subgroup", {}).get("description") or (top or {}).get("description") or "flagged subgroups")
        recs.append(("High", f"Review generator coverage for underrepresented segments starting with '{_clip(desc, 68)}'."))
    if m1["available"] and m1["features"] and m1["features"][0]["dist"] > 0.15:
        recs.append(("Moderate", f"Inspect marginal distribution calibration for '{m1['features'][0]['name']}', which exhibits the largest single-feature shift ({m1['features'][0]['dist']:.3f})."))
    if m4["status"] == "Evaluated":
        lbl, _, _, _ = _m4_assessment(m4)
        if lbl in ("Lower Utility", "Mixed Results"):
            recs.append(("High", f"Verify whether observed predictive differences on outcome '{m4['target']}' affect intended decision thresholds prior to deployment."))
        if str(m4.get("prov_status") or "").lower() == "failed":
            recs.append(("High", "Investigate exact record overlaps between synthetic training data and the held-out real test split before relying on utility scores."))
        elif m4.get("prov_status") is None:
            recs.append(("Moderate", "Verify generator training-split provenance and confirm zero record overlap with held-out evaluation data."))
    else:
        recs.append(("Moderate", "Conduct predictive utility evaluation with a suitable supervised outcome if downstream modeling is planned."))
    if not recs:
        recs.append(("Moderate", "Repeat this audit whenever the synthetic dataset, generator version, or intended analytical use case changes."))
    return recs[:5]


# ---------------------------------------------------------------------------
# Main PDF Builder (Formal 8-Page A4 Technical Evaluation Report)
# ---------------------------------------------------------------------------

def generate_audit_pdf(session_data: Dict[str, Any]) -> io.BytesIO:
    """Generate the formal 8-page A4 Avishkar PDF audit report for session_data."""
    session = session_data if isinstance(session_data, dict) else {}
    session_id = str(session.get("id") or session.get("session_id") or "audit")
    created_at = session.get("created_at") or session.get("completed_at")
    report_id = _make_report_id(session_id, created_at)
    audit_date = _fmt_date(created_at)

    ds = _extract_datasets(session)
    m1 = _extract_m1(session)
    m2 = _extract_m2(session)
    m3 = _extract_m3(session)
    m4 = _extract_m4(session)
    eval_status = _overall_status(m1, m2, m3, m4)
    cfg = session.get("config") or {}
    domain_label = str(session.get("domain") or "Tabular").strip().title()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=MARGIN_TOP,
        bottomMargin=MARGIN_BOT,
        title=f"Avishkar Audit Report — {ds['real_name']}",
        author="Avishkar — Synthetic Data Authenticity Gap Auditor",
    )
    st = _build_styles()
    story: List[Any] = []

    # =======================================================================
    # PAGE 1 — COVER & EXECUTIVE SUMMARY
    # =======================================================================
    story.append(Paragraph("AVISHKAR  ·  SYNTHETIC DATA AUTHENTICITY GAP AUDITOR", st["brand"]))
    story.append(Spacer(1, 20))
    story.append(Paragraph("TECHNICAL EVALUATION REPORT", st["cover_kicker"]))
    story.append(Paragraph("Synthetic Data Authenticity<br/>&amp; Utility Audit", st["cover_title"]))
    story.append(Paragraph(
        "An evidence-based evaluation of statistical fidelity, population representation, structural discrepancies, and downstream predictive utility.",
        st["cover_sub"],
    ))
    story.append(HRFlowable(width="100%", thickness=1.2, color=FOREST, spaceAfter=14))

    meta_rows = [
        [Paragraph("REPORT REFERENCE / AUDIT ID", st["meta_k"]), Paragraph("AUDIT DATE", st["meta_k"]), Paragraph("EVALUATION STATUS", st["meta_k"])],
        [Paragraph(f"{_esc(report_id)}<br/><font size='7' color='#5a6b62'>ID: {_esc(session_id)}</font>", st["meta_v"]), Paragraph(_esc(audit_date), st["meta_v"]), Paragraph(f"<b>{_esc(eval_status)}</b>", st["meta_v"])],
        [Paragraph("REFERENCE DATASET", st["meta_k"]), Paragraph("EVALUATED (SYNTHETIC) DATASET", st["meta_k"]), Paragraph("DATA DOMAIN", st["meta_k"])],
        [Paragraph(_esc(_clip(ds["real_name"], 64)), st["meta_v"]), Paragraph(_esc(_clip(ds["synth_name"], 64)), st["meta_v"]), Paragraph(_esc(domain_label), st["meta_v"])],
    ]
    meta_tbl = Table(meta_rows, colWidths=[CONTENT_W * 0.34, CONTENT_W * 0.40, CONTENT_W * 0.26])
    meta_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), IVORY),
        ("LINEABOVE", (0, 0), (-1, 0), 0.7, RULE),
        ("LINEBELOW", (0, 1), (-1, 1), 0.4, RULE_LIGHT),
        ("LINEBELOW", (0, -1), (-1, -1), 0.7, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 24))

    story.append(Paragraph("01. EXECUTIVE SUMMARY", st["sec_num"]))
    story.append(Paragraph("Executive Summary", st["h1"]))
    story.append(HRFlowable(width="100%", thickness=0.7, color=SAGE_MID, spaceAfter=10))

    exec_parts: List[str] = []
    if eval_status.startswith("Incomplete"):
        exec_parts.append(
            "This report records an audit session for which no completed evaluation results are available across the four assessment dimensions. "
            "Consequently, no scores, discrepancy findings, or suitability conclusions can be stated."
        )
    else:
        exec_parts.append(
            f"This evaluation compared the synthetic dataset <i>{_esc(_clip(ds['synth_name'], 72))}</i> against the real-world reference dataset "
            f"<i>{_esc(_clip(ds['real_name'], 72))}</i> across statistical similarity, subgroup representation, authenticity discrepancies, and predictive utility."
        )
        if m1["available"] and _is_number(m1["score"]):
            b_lbl, _, _ = _m1_band(m1["score"])
            exec_parts.append(
                f"Overall marginal similarity yielded a Global Fidelity Index of <b>{m1['score']:.1f} / 100</b> ({b_lbl.lower()}), "
                "summarizing average alignment across evaluated features."
            )
        if m2["available"]:
            if m2["confirmed_issues"] > 0:
                exec_parts.append(
                    f"Subgroup screening detected <b>{m2['confirmed_issues']}</b> statistically supported {_plural(m2['confirmed_issues'], 'discrepancy', 'discrepancies')} "
                    f"among {_fmt_int(m2['evaluated'])} evaluated population segments."
                )
            else:
                exec_parts.append(
                    f"No statistically confirmed missing, underrepresented, overrepresented, or divergent subgroups were identified across {_fmt_int(m2['evaluated'])} evaluated segments."
                )
        if m3["available"]:
            if m3["confirmed"] > 0:
                exec_parts.append(
                    f"Targeted discrepancy analysis confirmed <b>{m3['confirmed']}</b> {_plural(m3['confirmed'], 'finding')} "
                    f"out of {m3['total']} flagged {_plural(m3['total'], 'item')}."
                )
            else:
                exec_parts.append(
                    f"Targeted discrepancy analysis reported {m3['total']} {_plural(m3['total'], 'item')} with none exceeding confirmatory thresholds."
                )
        m4_lbl, _, _, _ = _m4_assessment(m4)
        if m4["status"] == "Evaluated":
            exec_parts.append(
                f"On downstream predictive evaluation for outcome <b>{_esc(m4['target'])}</b>, the synthetic-trained model outcome was classified as <b>{_esc(m4_lbl)}</b>."
            )
        else:
            exec_parts.append(f"Predictive utility evaluation status: <b>{_esc(m4['status'])}</b>.")
    story.append(Paragraph(" ".join(exec_parts), st["body"]))
    story.append(Spacer(1, 14))

    story.append(Paragraph("Evaluation Summary", st["h2"]))

    def _sum_row(dim: str, result_str: str, note: str, col: colors.Color) -> List[Any]:
        return [
            Paragraph(_esc(dim), st["td_b"]),
            Paragraph(f"<font color='{col.hexval()}'><b>{_esc(result_str)}</b></font>", st["td"]),
            Paragraph(_esc(note), st["td_m"]),
        ]

    sum_rows: List[List[Any]] = [
        [Paragraph("Evaluation Dimension", st["th"]), Paragraph("Principal Result", st["th"]), Paragraph("Summary Interpretation", st["th"])],
    ]
    if m1["available"] and _is_number(m1["score"]):
        m1_lbl, m1_col, _ = _m1_band(m1["score"])
        sum_rows.append(_sum_row("Statistical Fidelity", f"{m1['score']:.1f} / 100", f"{m1_lbl} (aggregate index; not % authenticity)", m1_col))
    else:
        sum_rows.append(_sum_row("Statistical Fidelity", "Not Computed", "No fidelity results recorded for this session.", MUTED))

    if m2["available"]:
        if m2["confirmed_issues"] > 0:
            sum_rows.append(_sum_row(
                "Representation Integrity",
                f"{m2['confirmed_issues']} Confirmed",
                f"Of {_fmt_int(m2['evaluated'])} evaluated subgroups ({m2['confirmed_missing']} missing, {m2['confirmed_under']} underrepresented)",
                AMBER,
            ))
        else:
            sum_rows.append(_sum_row(
                "Representation Integrity",
                "0 Confirmed Gaps",
                f"Across {_fmt_int(m2['evaluated'])} evaluated subgroups ({m2['confirmed_eq']} equivalent)",
                GREEN_OK,
            ))
    else:
        sum_rows.append(_sum_row("Representation Integrity", "Not Computed", "No subgroup screening results recorded.", MUTED))

    if m3["available"]:
        c_col = RED if m3["cat_counts"].get("Data rule violations", 0) > 0 else (AMBER if m3["confirmed"] > 0 else GREEN_OK)
        c_note = (
            f"{m3['confirmed']} confirmed, including data rule {_plural(m3['cat_counts'].get('Data rule violations', 0), 'violation')}"
            if m3["cat_counts"].get("Data rule violations", 0) > 0
            else (f"{m3['confirmed']} confirmed · {m3['review']} review/exploratory" if m3["confirmed"] > 0 else "No confirmed discrepancies within evaluated scope")
        )
        sum_rows.append(_sum_row("Authenticity Discrepancies", f"{m3['total']} {_plural(m3['total'], 'Finding')}", c_note, c_col))
    else:
        sum_rows.append(_sum_row("Authenticity Discrepancies", "Not Computed", "No authenticity discrepancy results recorded.", MUTED))

    m4_lbl, _, m4_col, _ = _m4_assessment(m4)
    if m4["status"] == "Evaluated":
        sum_rows.append(_sum_row("Predictive Utility", m4_lbl, f"Outcome: {m4['target']} ({m4['task_label']})", m4_col))
    else:
        sum_rows.append(_sum_row("Predictive Utility", m4["status"], _clip(m4.get("reason") or "Not evaluated.", 72), MUTED))

    story.append(_styled_table(sum_rows, [CONTENT_W * 0.28, CONTENT_W * 0.23, CONTENT_W * 0.49], pad_v=7.5))
    story.append(Spacer(1, 16))

    story.append(_notice_box(
        f"<b>{'Audit Status: COMPLETED WITH LIMITATIONS. ' if (m1.get('has_critical') or str(m4.get('prov_status') or '').lower() == 'failed') else 'Scope of Summary: '}</b>The four dimensions above evaluate distinct properties of synthetic data. "
        "This report provides a qualitative synthesis rather than a single composite authenticity score or certification.",
        st, accent=(AMBER if m1.get("has_critical") else SAGE), bg=(AMBER_BG if m1.get("has_critical") else IVORY), border=(AMBER_BORDER if m1.get("has_critical") else RULE),
    ))

    # =======================================================================
    # PAGE 2 — EVALUATION SCOPE & DATASET PROFILE
    # =======================================================================
    story.append(PageBreak())
    story.extend(_section_header(
        "02. Dataset Profile",
        "Evaluation Scope & Dataset Profile",
        "Structural overview of the reference and synthetic datasets compared in this audit.",
        st,
    ))

    story.append(Paragraph(
        "A credible synthetic-data evaluation begins with verifying structural comparability between the original reference dataset and the generated dataset. "
        "The table below summarizes record volume, feature composition, comparable attributes, and the evaluated prediction outcome where applicable.",
        st["body"],
    ))
    story.append(Spacer(1, 6))

    prof_rows = [
        [Paragraph("Dataset Characteristic", st["th"]), Paragraph("Reference Dataset", st["th"]), Paragraph("Synthetic Dataset", st["th"])],
        [Paragraph("Audit Name", st["td_b"]), Paragraph(_esc(_clip(ds["audit_name"], 60)), st["td"]), Paragraph(_esc(str(report_id)), st["td_m"])],
        [Paragraph("Dataset Name", st["td_b"]), Paragraph(_esc(_clip(ds["real_name"], 34)), st["td"]), Paragraph(_esc(_clip(ds["synth_name"], 34)), st["td"])],
        [Paragraph("Total Records", st["td_b"]), Paragraph(_fmt_int(ds["real_rows"]), st["td"]), Paragraph(_fmt_int(ds["synth_rows"]), st["td"])],
        [Paragraph("Total Features", st["td_b"]), Paragraph(_fmt_int(ds["real_cols"], "Not recorded"), st["td"]), Paragraph(_fmt_int(ds["synth_cols"], "Not recorded"), st["td"])],
        [Paragraph("Numerical Features", st["td_b"]), Paragraph(_fmt_int(ds["num_cols"], "Not recorded"), st["td"]), Paragraph(_fmt_int(ds["num_cols"], "Not recorded"), st["td"])],
        [Paragraph("Categorical Features", st["td_b"]), Paragraph(_fmt_int(ds["cat_cols"], "Not recorded"), st["td"]), Paragraph(_fmt_int(ds["cat_cols"], "Not recorded"), st["td"])],
        [Paragraph("Matched Comparable Features", st["td_b"]), Paragraph(_fmt_int(ds["matched_cols"], "Not recorded"), st["td"]), Paragraph(_fmt_int(ds["matched_cols"], "Not recorded"), st["td"])],
        [Paragraph("Supervised Target Variable", st["td_b"]), Paragraph(_esc(m4["target"] if m4["status"] == "Evaluated" else "Not evaluated"), st["td"]), Paragraph(_esc(m4["target"] if m4["status"] == "Evaluated" else "Not evaluated"), st["td"])],
    ]
    story.append(_styled_table(prof_rows, [CONTENT_W * 0.36, CONTENT_W * 0.32, CONTENT_W * 0.32], pad_v=6.5))
    story.append(Spacer(1, 16))

    vol_chart = _chart_record_volume(ds["real_rows"], ds["synth_rows"])
    if vol_chart:
        story.append(KeepTogether([
            _center_figure(vol_chart),
            Paragraph("Figure 1: Total record counts in the reference dataset and evaluated synthetic dataset.", st["caption"]),
            Paragraph(_esc(_explain_volume_chart(ds)), st["fig_note"]),
        ]))

    if _is_number(ds["real_rows"]) and _is_number(ds["synth_rows"]) and min(ds["real_rows"], ds["synth_rows"]) > 0:
        ratio = max(ds["real_rows"], ds["synth_rows"]) / min(ds["real_rows"], ds["synth_rows"])
        if ratio >= 2.0:
            story.append(Spacer(1, 6))
            story.append(_notice_box(
                f"<b>Sample-Size Asymmetry Notice:</b> The reference dataset contains <b>{_fmt_int(ds['real_rows'])}</b> records while the synthetic dataset contains <b>{_fmt_int(ds['synth_rows'])}</b> records "
                f"({ratio:.1f}× difference). Sample-size-sensitive metrics and subgroup counts should be interpreted with appropriate caution.",
                st, accent=AMBER, bg=AMBER_BG, border=AMBER_BORDER,
            ))

    story.append(Spacer(1, 8))
    story.append(Paragraph("Evaluation Objective", st["h2"]))
    story.append(Paragraph(
        "This audit examines whether the synthetic dataset retains the statistical distributions, population representation, structural dependencies, "
        "and predictive information of the reference data. Evaluating these four dimensions independently ensures localized discrepancies remain visible "
        "even when aggregate similarity measures appear favorable.",
        st["body"],
    ))

    # =======================================================================
    # PAGE 3 — STATISTICAL FIDELITY
    # =======================================================================
    story.append(PageBreak())
    story.extend(_section_header(
        "03. Statistical Fidelity",
        "Preservation of Data Characteristics",
        "Aggregate and feature-level similarity between reference and synthetic distributions.",
        st,
    ))

    if not m1["available"]:
        story.append(_notice_box(
            "<b>Module 1 Status: Not Computed.</b> Global statistical fidelity metrics were not saved for this audit session. "
            "No fidelity index or feature-level distances are reported or inferred.",
            st, accent=MUTED, bg=NEUTRAL_BG, border=RULE,
        ))
    else:
        b_lbl, b_col, b_bg = _m1_band(m1["score"])
        story.append(Paragraph(
            f"The evaluated synthetic dataset recorded a Global Fidelity Index of <b>{_fmt_num(m1['score'], '.1f')} / 100</b> "
            f"(<font color='{b_col.hexval()}'><b>{_esc(b_lbl)}</b></font>), reflecting average similarity across evaluated numerical and categorical attributes. "
            f"Component measures were Normalized Wasserstein-1 Mean: <b>{_fmt_num(m1['w_norm_mean'], '.4f')}</b>, "
            f"Mean Categorical TVD: <b>{_fmt_num(m1['tvd_mean'], '.4f')}</b>, and "
            f"Correlation Error (Frobenius): <b>{_fmt_num(m1['corr_err_f'], '.4f')}</b>. "
            "The index operates on a canonical [0, 100] scale (lower distances indicate closer alignment) and does not represent a percentage of authenticity.",
            st["body"],
        ))
        story.append(Spacer(1, 8))

        if m1.get("equalized_sample_size") and _is_number(m1.get("comparison_sample_size")):
            _n_eq = int(m1["comparison_sample_size"])
            _n_r_orig = int(m1["reference_row_count"]) if _is_number(m1.get("reference_row_count")) else None
            _n_s_orig = int(m1["synthetic_row_count"]) if _is_number(m1.get("synthetic_row_count")) else None
            _orig_txt = f" (from {_n_r_orig:,} reference and {_n_s_orig:,} synthetic rows)" if (_n_r_orig and _n_s_orig) else ""
            story.append(Paragraph(
                f"<i>Sampling note:</i> Sample sizes were equalized to <b>{_n_eq:,} rows per dataset</b>{_orig_txt} for unbiased distributional and association comparisons.",
                st["muted"],
            ))
            story.append(Spacer(1, 5))

        if m1.get("has_critical"):
            cd = m1.get("critical_defects") or {}
            reasons = []
            sev_nums = cd.get("severe_numerical_shifts") or []
            sev_cats = cd.get("severe_categorical_shifts") or []
            sev_rels = cd.get("severe_relationship_shifts") or []
            miss_shifts = cd.get("missingness_shifts") or []
            if sev_nums:
                top_n = sev_nums[0]
                reasons.append(f"severe numerical shift ({_esc(top_n.get('column', 'feature'))}, W<sub>1</sub>/std={_fmt_num(top_n.get('normalized_wasserstein_distance'), '.2f')})")
            if sev_cats:
                top_c = sev_cats[0]
                reasons.append(f"severe categorical shift ({_esc(top_c.get('column', 'feature'))}, TVD={_fmt_num(top_c.get('tvd'), '.2f')})")
            if sev_rels:
                top_r = sev_rels[0]
                reasons.append(f"severe relationship shift ({_esc(top_r.get('pair', 'pair'))}, |&#916;|={_fmt_num(top_r.get('absolute_difference'), '.3f')})")
            if miss_shifts or (_is_number(m1.get("max_missing_rate_diff")) and float(m1["max_missing_rate_diff"]) >= 0.05):
                reasons.append(f"missingness rate difference up to {float(m1.get('max_missing_rate_diff') or 0)*100:.1f}% (excluded from GFI)")
            if int(m1.get("synth_viols") or 0) > 0:
                reasons.append(f"{int(m1['synth_viols'])} domain integrity rule violation(s)")
            detail_txt = "; ".join(reasons) if reasons else "one or more severe column, relationship, missingness, or integrity defects"
            story.append(_notice_box(
                f"<b>Critical Defect Warning:</b> Detected {detail_txt}. "
                "Do not read the composite GFI score alone as evidence of high fidelity.",
                st, accent=AMBER, bg=AMBER_BG, border=AMBER_BORDER,
            ))
            story.append(Spacer(1, 5))
        elif m1.get("ref_viols", 0) > 0 and m1.get("synth_viols", 0) == 0:
            story.append(_notice_box(
                f"<b>Reference (Real) Data Integrity Note:</b> {m1['ref_viols']} domain-rule violation(s) occurred strictly in the <b>Reference (Real)</b> dataset "
                "(0 synthetic violations); this anomaly is not attributed to the synthetic data.",
                st, accent=SAGE, bg=SAGE_LIGHT, border=SAGE_MID,
            ))
            story.append(Spacer(1, 5))

        shift_chart = _chart_feature_shifts(m1["features"])
        if shift_chart:
            story.append(KeepTogether([
                _center_figure(shift_chart),
                Paragraph("Figure 2: Features exhibiting the largest marginal distribution distances between reference and synthetic data.", st["caption"]),
                Paragraph(_esc(_explain_m1_chart(m1)), st["fig_note"]),
            ]))

        top_feats = m1["features"][:5]
        if top_feats:
            story.append(Paragraph("Principal Feature-Level Observations", st["h2"]))
            f_rows = [[
                Paragraph("Feature", st["th"]),
                Paragraph("Type", st["th"]),
                Paragraph("Reference", st["th"]),
                Paragraph("Synthetic", st["th"]),
                Paragraph("Distance", st["th_r"]),
            ]]
            for ft in top_feats:
                f_rows.append([
                    Paragraph(_esc(ft["name"]), st["td_b"]),
                    Paragraph(_esc(ft["kind"]), st["td_m"]),
                    Paragraph(_esc(ft["real_val"]), st["td"]),
                    Paragraph(_esc(ft["synth_val"]), st["td"]),
                    Paragraph(ft["diff_label"], st["td_r"]),
                ])
            story.append(_styled_table(f_rows, [CONTENT_W * 0.25, CONTENT_W * 0.14, CONTENT_W * 0.20, CONTENT_W * 0.21, CONTENT_W * 0.20]))
            if len(m1["features"]) > 5:
                story.append(Paragraph(f"Showing the 5 largest shifts of {len(m1['features'])} evaluated features.", st["caption"]))

        if m1.get("limitations"):
            story.append(Spacer(1, 8))
            story.append(Paragraph(f"<i>Methodological note:</i> {_esc(str(m1['limitations']).strip())}", st["muted"]))

    # =======================================================================
    # PAGE 4 — REPRESENTATION INTEGRITY
    # =======================================================================
    story.append(PageBreak())
    story.extend(_section_header(
        "04. Representation Integrity",
        "Preservation of Population Characteristics",
        "Subgroup coverage and prevalence comparison across evaluated population segments.",
        st,
    ))

    if not m2["available"]:
        story.append(_notice_box(
            "<b>Module 2 Status: Not Computed.</b> Subgroup representation screening results were not saved for this audit session.",
            st, accent=MUTED, bg=NEUTRAL_BG, border=RULE,
        ))
    else:
        story.append(Paragraph(
            f"Population screening evaluated <b>{_fmt_int(m2['evaluated'])}</b> candidate subgroups to determine whether combinations of attributes "
            "are missing, underrepresented, overrepresented, or statistically equivalent in the synthetic dataset.",
            st["body"],
        ))
        story.append(Spacer(1, 4))

        _pr_raw = session.get("primary_report") or {}
        if _pr_raw.get("evaluation_mode") == "exploratory_in_sample" or _pr_raw.get("is_independent_confirmation") is False:
            story.append(_notice_box(
                "<b>Exploratory / In-Sample Only:</b> Reference dataset did not allow a disjoint discovery/confirmation split. "
                "Subgroup findings and p-values are post-selection exploratory indicators, not independent confirmatory evidence.",
                st, accent=AMBER, bg=AMBER_BG, border=AMBER_BORDER,
            ))
            story.append(Spacer(1, 5))

        m2_sum_rows = [
            [
                Paragraph("Evaluated Subgroups", st["th_r"]),
                Paragraph("Confirmed Missing", st["th_r"]),
                Paragraph("Underrepresented", st["th_r"]),
                Paragraph("Shifted / Overrep.", st["th_r"]),
                Paragraph("Equivalent (TOST)", st["th_r"]),
            ],
            [
                Paragraph(f"<b>{_fmt_int(m2['evaluated'])}</b>", st["td_r"]),
                Paragraph(f"<b>{m2['confirmed_missing']}</b>", st["td_r"]),
                Paragraph(f"<b>{m2['confirmed_under']}</b>", st["td_r"]),
                Paragraph(f"<b>{m2['confirmed_div'] + m2['confirmed_over']}</b>", st["td_r"]),
                Paragraph(f"<b>{m2['confirmed_eq']}</b>", st["td_r"]),
            ],
        ]
        story.append(_styled_table(m2_sum_rows, [CONTENT_W / 5] * 5, header_bg=IVORY, pad_v=6))
        story.append(Spacer(1, 14))

        sg_chart = _chart_subgroup_shares(m2["subgroups"])
        if sg_chart:
            story.append(KeepTogether([
                _center_figure(sg_chart),
                Paragraph("Figure 3: Reference versus synthetic dataset share (%) for up to six prioritized subgroups.", st["caption"]),
                Paragraph(_esc(_explain_m2_chart(m2)), st["fig_note"]),
            ]))

        top_sgs = m2["subgroups"][:6]
        if top_sgs:
            story.append(Paragraph("Prioritized Coverage Findings", st["h2"]))
            s_rows = [[
                Paragraph("Population Segment", st["th"]),
                Paragraph("Reference", st["th_r"]),
                Paragraph("Synthetic", st["th_r"]),
                Paragraph("Difference", st["th_r"]),
                Paragraph("Status", st["th"]),
            ]]
            for sg in top_sgs:
                desc = _humanize_expr((sg.get("subgroup") or {}).get("description") or sg.get("description") or sg.get("subgroup_id") or "Subgroup")
                rp = sg.get("reference_prevalence")
                sp = sg.get("synthetic_prevalence")
                ad = sg.get("absolute_difference")
                st_lbl, st_col, _ = _M2_STATUS_MAP.get(str(sg.get("status") or ""), (str(sg.get("status") or "Review").replace("_", " ").title(), MUTED, 99))
                s_rows.append([
                    Paragraph(_esc(_clip(desc, 42)), st["td"]),
                    Paragraph(_fmt_pct(rp, 1, "—"), st["td_r"]),
                    Paragraph(_fmt_pct(sp, 1, "—"), st["td_r"]),
                    Paragraph(_fmt_signed(float(ad) * 100.0, 1, " pp") if _is_number(ad) else "—", st["td_r"]),
                    Paragraph(f"<font color='{st_col.hexval()}'><b>{_esc(st_lbl)}</b></font>", st["td"]),
                ])
            story.append(_styled_table(s_rows, [CONTENT_W * 0.41, CONTENT_W * 0.12, CONTENT_W * 0.12, CONTENT_W * 0.13, CONTENT_W * 0.22], pad_v=5.5))
            total_ev = int(m2["evaluated"]) if _is_number(m2["evaluated"]) else len(m2["subgroups"])
            if total_ev > len(top_sgs):
                story.append(Paragraph(f"Showing {len(top_sgs)} prioritized subgroups of {total_ev:,} evaluated ({total_ev - len(top_sgs):,} omitted from summary view).", st["caption"]))

    # =======================================================================
    # PAGE 5 — AUTHENTICITY GAP ASSESSMENT
    # =======================================================================
    story.append(PageBreak())
    story.extend(_section_header(
        "05. Authenticity Gap Assessment",
        "Specific Authenticity Discrepancies",
        "Prioritized structural, distributional, relational, and consistency deviations.",
        st,
    ))

    if not m3["available"]:
        story.append(_notice_box(
            "<b>Module 3 Status: Not Computed.</b> Detailed authenticity gap findings were not saved for this audit session.",
            st, accent=MUTED, bg=NEUTRAL_BG, border=RULE,
        ))
    else:
        rel_fam = m3.get("rel_family")
        cat_rows = [
            [Paragraph("Discrepancy Category", st["th"]), Paragraph("Findings", st["th_r"]), Paragraph("Evaluation Outcome", st["th"])],
            [Paragraph("Population Representation", st["td_b"]), Paragraph(str(m3["cat_counts"]["Groups less represented"]), st["td_r"]), Paragraph("Findings reported" if m3["cat_counts"]["Groups less represented"] > 0 else "No discrepancies detected within evaluated scope", st["td_m"])],
            [Paragraph("Feature Distribution", st["td_b"]), Paragraph(str(m3["cat_counts"]["Different feature patterns"]), st["td_r"]), Paragraph("Findings reported" if m3["cat_counts"]["Different feature patterns"] > 0 else ("Not evaluated" if m3.get("num_family") == 0 else "No discrepancies detected within evaluated scope"), st["td_m"])],
            [Paragraph("Feature Relationships", st["td_b"]), Paragraph(str(m3["cat_counts"]["Changed relationships"]), st["td_r"]), Paragraph("Findings reported" if m3["cat_counts"]["Changed relationships"] > 0 else ("Not evaluated (insufficient eligible pairs)" if rel_fam == 0 else f"None detected ({rel_fam} feature pairs evaluated)" if _is_number(rel_fam) else "No discrepancies detected"), st["td_m"])],
            [Paragraph("Data Consistency", st["td_b"]), Paragraph(str(m3["cat_counts"]["Data rule violations"]), st["td_r"]), Paragraph("Rule violations detected" if m3["cat_counts"]["Data rule violations"] > 0 else "No rule violations detected", st["td_m"])],
        ]
        story.append(_styled_table(cat_rows, [CONTENT_W * 0.34, CONTENT_W * 0.12, CONTENT_W * 0.54], pad_v=5))
        story.append(Spacer(1, 10))

        m3_chart = _chart_m3_categories(m3["cat_counts"])
        if m3_chart:
            story.append(KeepTogether([
                _center_figure(m3_chart),
                Paragraph("Figure 4: Reported authenticity discrepancy counts across the four evaluated categories.", st["caption"]),
                Paragraph(_esc(_explain_m3_chart(m3)), st["fig_note"]),
            ]))

        top_findings = m3["findings"][:5]
        if top_findings:
            story.append(Paragraph("Prioritized Findings", st["h2"]))
            for idx, f in enumerate(top_findings, start=1):
                ev_lbl, ev_col, _ = _agq_evidence_info(f.get("evidence_status"))
                cat_lbl = _clean_cat_label(f.get("gap_category"))
                title = _clip(_humanize_expr(f.get("title") or f.get("modal_title") or f.get("feature_or_group") or "Authenticity finding"), 72)
                real_m = str(f.get("real_measurement") or "—")
                synth_m = str(f.get("synthetic_measurement") or "—")
                callouts = f.get("callouts") if isinstance(f.get("callouts"), list) else []
                diff_txt = str((callouts[0] or {}).get("bold") or "") if callouts else ""
                interp = _clip(f.get("how_different_summary") or f.get("what_did_we_find") or "", 175)
                meta_line = f"{_esc(cat_lbl)}  ·  Reference: <b>{_esc(real_m)}</b> vs. Synthetic: <b>{_esc(synth_m)}</b>"
                if diff_txt and "vs" not in diff_txt.lower() and f.get("difference_unit") != "years":
                    meta_line += f"  ({_esc(diff_txt)})"
                card_inner = [
                    [
                        Paragraph(f"<b>{idx}. {_esc(title)}</b>", st["finding_t"]),
                        Paragraph(f"<font color='{ev_col.hexval()}'><b>{_esc(ev_lbl)}</b></font>", st["th_r"]),
                    ],
                    [Paragraph(meta_line, st["muted"]), Paragraph("", st["muted"])],
                    [Paragraph(_esc(interp), st["body_sm"]), Paragraph("", st["muted"])],
                ]
                ct = Table(card_inner, colWidths=[CONTENT_W * 0.78, CONTENT_W * 0.22])
                ct.setStyle(TableStyle([
                    ("SPAN", (0, 1), (1, 1)),
                    ("SPAN", (0, 2), (1, 2)),
                    ("BACKGROUND", (0, 0), (-1, -1), IVORY),
                    ("LINEBEFORE", (0, 0), (0, -1), 2.2, ev_col),
                    ("LINEBELOW", (0, -1), (-1, -1), 0.4, RULE_LIGHT),
                    ("TOPPADDING", (0, 0), (-1, 0), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 1.5),
                    ("TOPPADDING", (0, 1), (-1, 1), 1),
                    ("BOTTOMPADDING", (0, 1), (-1, 1), 2),
                    ("TOPPADDING", (0, 2), (-1, 2), 1),
                    ("BOTTOMPADDING", (0, 2), (-1, 2), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 9),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ]))
                story.append(KeepTogether([ct, Spacer(1, 5)]))

            rem = len(m3["findings"]) - len(top_findings)
            omitted = int(m3.get("omitted_rels") or 0)
            if rem > 0 or omitted > 0:
                bits = []
                if rem > 0:
                    bits.append(f"{rem} additional {_plural(rem, 'finding')} omitted from this summary page")
                if omitted > 0:
                    bits.append(f"{omitted} lower-ranked relationship {_plural(omitted, 'pair')} omitted from the summary")
                story.append(Paragraph(" · ".join(bits) + ".", st["caption"]))
        else:
            story.append(_notice_box(
                "No authenticity discrepancy findings exceeded reporting thresholds within the evaluated categories. "
                "Absence of flagged findings does not establish absence of distortion in unexamined constraints.",
                st, accent=GREEN_OK, bg=GREEN_OK_BG, border=SAGE_MID,
            ))

    # =======================================================================
    # PAGE 6 — PREDICTIVE UTILITY
    # =======================================================================
    story.append(PageBreak())
    story.extend(_section_header(
        "06. Predictive Utility",
        "Preservation of Analytical Performance",
        "Comparison of models trained on reference versus synthetic data and tested on held-out real records.",
        st,
    ))

    if m4["status"] != "Evaluated":
        story.append(_notice_box(
            f"<b>Module 4 Status: {_esc(m4['status'])}.</b> {_esc(m4.get('reason') or 'Predictive evaluation was not performed.')} "
            "No predictive scores or retention conclusions are reported for this session.",
            st, accent=MUTED, bg=NEUTRAL_BG, border=RULE,
        ))
    else:
        lbl, _, col, bg = _m4_assessment(m4)
        _pos_cls_note = (
            f" (positive class: <b>{_esc(str(m4['positive_label']))}</b>)"
            if m4.get("positive_label") is not None
            else ""
        )
        story.append(Paragraph(
            f"The predictive assessment compares a <b>{_esc(m4['model_family'])}</b> model trained on reference data with an identically configured model trained on synthetic data "
            f"for the <b>{_esc(m4['task_label'].lower())}</b> outcome <b>{_esc(m4['target'])}</b>"
            f"{_pos_cls_note}"
            f"{' (<b>size-matched headline comparison</b>)' if m4.get('is_size_matched') else ''}. "
            f"Both models were evaluated on the exact same held-out real test set of <b>{_fmt_int(m4['test_n'], 'an unrecorded number of')}</b> records.",
            st["body"],
        ))
        story.append(Spacer(1, 5))

        if m4.get("unadjusted_note"):
            story.append(_notice_box(
                f"<b>Size-Matched Protocol:</b> {_esc(m4['unadjusted_note'])}",
                st, accent=FOREST, bg=SAGE_LIGHT, border=RULE,
            ))
            story.append(Spacer(1, 5))
        if m4.get("uncertainty_note"):
            story.append(Paragraph(f"<i>{_esc(m4['uncertainty_note'])}</i>", st["muted"]))
            story.append(Spacer(1, 4))

        if _is_number(m4["train_r"]) and _is_number(m4["train_s"]) and min(m4["train_r"], m4["train_s"]) > 0:
            if max(m4["train_r"], m4["train_s"]) / min(m4["train_r"], m4["train_s"]) >= 2.0:
                story.append(_notice_box(
                    f"<b>Training-Size Asymmetry Notice:</b> Real-trained model used <b>{_fmt_int(m4['train_r'])}</b> training records while the synthetic-trained model used <b>{_fmt_int(m4['train_s'])}</b> records. "
                    "Observed score differences may reflect sample size in addition to synthetic-data fidelity.",
                    st, accent=AMBER, bg=AMBER_BG, border=AMBER_BORDER,
                ))
                story.append(Spacer(1, 6))

        prov_st = str(m4.get("prov_status") or "").lower()
        if prov_st == "failed":
            story.append(_notice_box(
                f"<b>Test-Set Isolation Warning (FAILED / RISK DETECTED):</b> Overlap check flagged potential leakage (exact record overlaps: <b>{_fmt_int(m4['overlap_count'])}</b>). "
                "Predictive results should be treated as potentially contaminated until re-split.",
                st, accent=RED, bg=RED_BG, border=RED_BORDER,
            ))
            story.append(Spacer(1, 6))

        util_chart = _chart_predictive_utility(m4["metrics"], m4["target"])
        if util_chart:
            story.append(KeepTogether([
                _center_figure(util_chart),
                Paragraph("Figure 5: Real-trained versus synthetic-trained model performance evaluated on identical held-out real test records.", st["caption"]),
                Paragraph(_esc(_explain_m4_chart(m4)), st["fig_note"]),
            ]))

        story.append(Paragraph("Comparative Performance &amp; Measure Definitions", st["h2"]))
        p_rows = [[
            Paragraph("Evaluation Measure", st["th"]),
            Paragraph("Real", st["th_r"]),
            Paragraph("Synthetic", st["th_r"]),
            Paragraph("Difference", st["th_r"]),
            Paragraph("Interpretation", st["th"]),
        ]]
        for m in m4["metrics"]:
            p_rows.append([
                Paragraph(_esc(m["name"]), st["td_b"]),
                Paragraph(_fmt_num(m["real"], ".4f"), st["td_r"]),
                Paragraph(_fmt_num(m["synth"], ".4f"), st["td_r"]),
                Paragraph(_fmt_signed(m["delta"], 4), st["td_r"]),
                Paragraph(_esc(_METRIC_DEFINITIONS.get(m["name"], "Evaluated predictive utility measure.")), st["td_m"]),
            ])
        story.append(_styled_table(p_rows, [CONTENT_W * 0.21, CONTENT_W * 0.10, CONTENT_W * 0.11, CONTENT_W * 0.12, CONTENT_W * 0.46], pad_v=5.5))
        story.append(Spacer(1, 8))
        story.append(Paragraph(
            f"<b>Summary classification:</b> {_esc(lbl)}. Comparable or higher scores on a single model family and held-out split do not establish complete statistical authenticity, privacy protection, or universal task suitability.",
            st["muted"],
        ))

    # =======================================================================
    # PAGE 7 — AUDIT CONCLUSION & RECOMMENDED ACTIONS
    # =======================================================================
    story.append(PageBreak())
    story.extend(_section_header(
        "07. Audit Conclusion",
        "Overall Evaluation & Recommended Actions",
        "Synthesis of evaluation findings, principal limitations, and evidence-linked actions.",
        st,
    ))

    strengths: List[str] = []
    limits: List[str] = []
    if m1["available"] and _is_number(m1["score"]):
        if m1["score"] >= 85:
            strengths.append(f"Strong overall statistical similarity (Global Fidelity Index {m1['score']:.1f} / 100).")
        else:
            limits.append(f"Moderate or low aggregate statistical similarity (Global Fidelity Index {m1['score']:.1f} / 100).")
    if m2["available"]:
        if m2["confirmed_issues"] == 0:
            strengths.append("No confirmed subgroup missingness or underrepresentation among evaluated slices.")
        else:
            limits.append(f"{m2['confirmed_issues']} statistically confirmed subgroup representation {_plural(m2['confirmed_issues'], 'discrepancy', 'discrepancies')}.")
    if m3["available"]:
        if m3["confirmed"] == 0:
            strengths.append("No confirmed authenticity discrepancies within evaluated rules and thresholds.")
        else:
            limits.append(f"{m3['confirmed']} confirmed authenticity discrepancy {_plural(m3['confirmed'], 'finding')} across evaluated categories.")
    if m4["status"] == "Evaluated":
        m4_lbl, _, _, _ = _m4_assessment(m4)
        if m4_lbl in ("Similar Utility", "Higher on Split"):
            strengths.append(f"Predictive signal retained on outcome '{m4['target']}' ({m4_lbl.lower()}).")
        else:
            limits.append(f"Predictive performance difference observed on outcome '{m4['target']}' ({m4_lbl.lower()}).")
    else:
        limits.append(f"Predictive utility was not established ({m4['status'].lower()}).")
    if not strengths:
        strengths.append("Available evidence is insufficient to document verified strengths.")
    if not limits:
        limits.append("Findings are bounded by the tested datasets, thresholds, and single evaluation split.")

    if eval_status.startswith("Incomplete"):
        synth_para = (
            "This session contains insufficient completed results to formulate an evidence-based synthesis. "
            "Complete the required evaluation dimensions before drawing conclusions regarding dataset suitability."
        )
    elif (m2["available"] and m2["confirmed_issues"] > 0) or (m3["available"] and m3["confirmed"] > 0):
        synth_para = (
            "Taken together, the evaluation shows that the synthetic dataset reproduces selected global properties of the reference data "
            "while exhibiting localized, statistically supported discrepancies in specific features or population segments. "
            "Any downstream analytical use should account for these limitations directly rather than relying solely on aggregate similarity or predictive scores."
        )
    else:
        synth_para = (
            "Across the completed evaluation dimensions, no major confirmed discrepancies exceeded reporting thresholds. "
            "This outcome supports cautious consideration within the evaluated scope, subject to domain-specific review and separate privacy assessment."
        )
    story.append(Paragraph(synth_para, st["body"]))
    story.append(Spacer(1, 10))

    col_w = (CONTENT_W - 14) / 2
    sl_tbl = Table([
        [
            Table(
                [[Paragraph("PRINCIPAL STRENGTHS", st["col_h"])]] + [[Paragraph(f"•  {_esc(x)}", st["bullet"])] for x in strengths],
                colWidths=[col_w],
                style=[
                    ("BACKGROUND", (0, 0), (-1, -1), IVORY),
                    ("LINEABOVE", (0, 0), (-1, 0), 1.6, GREEN_OK),
                    ("LINEBELOW", (0, -1), (-1, -1), 0.5, RULE),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 9),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ],
            ),
            "",
            Table(
                [[Paragraph("KEY LIMITATIONS &amp; RISKS", st["col_h"])]] + [[Paragraph(f"•  {_esc(x)}", st["bullet"])] for x in limits],
                colWidths=[col_w],
                style=[
                    ("BACKGROUND", (0, 0), (-1, -1), IVORY),
                    ("LINEABOVE", (0, 0), (-1, 0), 1.6, AMBER),
                    ("LINEBELOW", (0, -1), (-1, -1), 0.5, RULE),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 9),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ],
            ),
        ]
    ], colWidths=[col_w, 14, col_w])
    sl_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("PADDING", (0, 0), (-1, -1), 0)]))
    story.append(sl_tbl)
    story.append(Spacer(1, 16))

    story.append(Paragraph("Recommended Actions", st["h2"]))
    recs = _build_recommendations(m1, m2, m3, m4)
    r_rows = [[Paragraph("Priority", st["th"]), Paragraph("Action Linked to Audit Evidence", st["th"])]]
    for pri, txt in recs:
        p_col = RED if pri == "High" else AMBER
        r_rows.append([
            Paragraph(f"<font color='{p_col.hexval()}'><b>{_esc(pri)}</b></font>", st["td"]),
            Paragraph(_esc(txt), st["td"]),
        ])
    story.append(_styled_table(r_rows, [CONTENT_W * 0.15, CONTENT_W * 0.85], pad_v=6.5))
    story.append(Spacer(1, 18))

    story.append(Paragraph("Final Assessment", st["h2"]))
    if eval_status.startswith("Incomplete"):
        final_txt = "No deployment or suitability conclusion can be drawn because completed audit results are unavailable."
    elif (m3["available"] and m3["cat_counts"].get("Data rule violations", 0) > 0) or (m4["status"] == "Evaluated" and str(m4.get("prov_status") or "").lower() == "failed"):
        final_txt = "Targeted remediation and re-auditing are required before relying on this synthetic dataset for analytical or predictive use."
    elif (m2["available"] and m2["confirmed_issues"] > 0) or (m3["available"] and m3["confirmed"] > 0):
        final_txt = "The synthetic dataset preserves selected analytical properties, but documented discrepancies require targeted validation before treating it as a representative substitute."
    else:
        final_txt = "Within the evaluated scope, no major confirmed discrepancies were flagged. Suitability for any specific application remains subject to domain validation and privacy assessment."
    final_tbl = Table([[Paragraph(_esc(final_txt), st["final_stmt"])]], colWidths=[CONTENT_W])
    final_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SAGE_LIGHT),
        ("LINEBEFORE", (0, 0), (0, -1), 3.0, FOREST),
        ("LINEABOVE", (0, 0), (-1, 0), 0.5, SAGE_MID),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, SAGE_MID),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
    ]))
    story.append(KeepTogether([final_tbl]))

    # =======================================================================
    # PAGE 8 — EVALUATION FRAMEWORK & METHODOLOGICAL LIMITATIONS
    # =======================================================================
    story.append(PageBreak())
    story.extend(_section_header(
        "08. Evaluation Framework",
        "Scope, Methodology & Interpretation Limits",
        "Reference summary of the four assessment dimensions, evaluation conditions, and known limitations.",
        st,
    ))

    story.append(Paragraph(
        "Each assessment dimension applies complementary statistical procedures designed to capture distinct failure modes of synthetic tabular data. "
        "No single measure establishes complete authenticity; findings must be interpreted alongside sample size, testing thresholds, and intended analytical use.",
        st["body"],
    ))
    story.append(Spacer(1, 6))

    fw_rows = [
        [Paragraph("Dimension", st["th"]), Paragraph("What It Evaluates", st["th"])],
        [Paragraph("Statistical Fidelity", st["td_b"]), Paragraph("Composite index GFI = 100 × [1 − 0.4·W_norm − 0.3·TVD − 0.3·AssocErr], where AssocErr = 0.5·CorrErr_F + 0.5·CatAssocErr (Pearson Frobenius error normalized by 2·√valid_pairs, blended with mean |Δ Cramér's V| when both exist).", st["td"])],
        [Paragraph("Representation Integrity", st["td_b"]), Paragraph("Population and subgroup coverage using Wilson 95% score intervals, two-proportion comparison with Benjamini–Hochberg False Discovery Rate (FDR, q = 0.05; distinct from family-wise error rate), and TOST equivalence screening (zero synthetic records or extreme relative shifts RR ≤ 0.25 or ≥ 4.00 are never declared equivalent).", st["td"])],
        [Paragraph("Authenticity Discrepancies", st["td_b"]), Paragraph("Targeted identification of underrepresented groups, shifted numeric patterns, altered pairwise relationships (studentized bootstrap below N=2,000; asymptotic influence-function sandwich z-test at larger N), and deterministic data-consistency rule violations.", st["td"])],
        [Paragraph("Predictive Utility", st["td_b"]), Paragraph("Comparison of a model trained on reference data against an identically configured model trained on synthetic data on the same held-out real test records. Size-matched TRTR/TSTR metrics are promoted as the headline comparison when available.", st["td"])],
    ]
    story.append(_styled_table(fw_rows, [CONTENT_W * 0.27, CONTENT_W * 0.73], pad_v=4.2))
    story.append(Spacer(1, 7))

    eq_delta = cfg.get("equivalence_delta")
    seed_cfg = m4.get("seed") if m4.get("seed") is not None else cfg.get("random_state")
    prov_lbl = str(m4.get("prov_status") or "Unverified").replace("_", " ").title() if m4["status"] == "Evaluated" else "Not applicable"
    cond_rows = [
        [Paragraph("Evaluation Condition", st["th"]), Paragraph("Recorded Value", st["th"])],
        [Paragraph("Dataset Sizes", st["td_b"]), Paragraph(f"Reference: {_fmt_int(ds['real_rows'])} records  ·  Synthetic: {_fmt_int(ds['synth_rows'])} records", st["td"])],
        [Paragraph("Equivalence Margin", st["td_b"]), Paragraph(f"±{_fmt_num(eq_delta, '.3f')} (where configured)" if _is_number(eq_delta) else "Default configured margin", st["td"])],
        [Paragraph("Random Seed", st["td_b"]), Paragraph(_esc(seed_cfg) if seed_cfg is not None else "Not recorded", st["td"])],
        [Paragraph("Test-Set Isolation Check", st["td_b"]), Paragraph(f"{_esc(prov_lbl)}" + (f" (exact record overlaps: {_fmt_int(m4.get('overlap_count'))})" if m4["status"] == "Evaluated" else ""), st["td"])],
    ]
    story.append(_styled_table(cond_rows, [CONTENT_W * 0.30, CONTENT_W * 0.70], pad_v=4.0))
    story.append(Spacer(1, 7))

    story.append(Paragraph("Methodological Limitations", st["h2"]))
    limitations = [
        "Statistical similarity, subgroup coverage, authenticity discrepancies, and predictive utility measure distinct facets of synthetic-data quality. No single metric serves as a universal certification of authenticity.",
        "This report does not evaluate differential privacy, membership inference, or re-identification risk.",
        "Subgroup tests apply Benjamini–Hochberg False Discovery Rate control (expected proportion of false discoveries among flagged items), which is distinct from family-wise error rate control.",
        "Predictive utility results reflect a single held-out evaluation split (no overall confidence interval across splits) and one selected outcome; generalization to alternative models, thresholds, or deployment environments is not established.",
        "Zero synthetic subgroup count or extreme relative representation shift (RR ≤ 0.25 or RR ≥ 4.00) is never classified as statistically supported equivalence, regardless of raw absolute difference.",
        "The absence of a flagged discrepancy indicates no issue exceeded the evaluated thresholds and does not prove absence of all possible distortions.",
    ]
    for lim in limitations:
        story.append(Paragraph(f"•  {_esc(lim)}", st["bullet"]))

    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE, spaceAfter=6))
    story.append(Paragraph(
        "<b>AVISHKAR</b>  ·  Synthetic Data Authenticity Gap Auditor",
        ParagraphStyle("end_t", fontName="Helvetica-Bold", fontSize=8.2, textColor=FOREST, alignment=1, spaceAfter=2),
    ))
    story.append(Paragraph(
        f"End of Report  ·  Reference: {_esc(report_id)}",
        ParagraphStyle("end_s", fontName="Helvetica", fontSize=7.2, textColor=MUTED, alignment=1),
    ))

    doc.build(story, canvasmaker=lambda *a, **kw: _AvishkarCanvas(*a, report_id=report_id, **kw))
    buf.seek(0)
    return buf


class AuthentiCheckPdfGenerator:
    """Backwards-compatible class wrapper around generate_audit_pdf()."""

    def __init__(self, session_data: Dict[str, Any]):
        self.session_data = session_data if isinstance(session_data, dict) else {}

    def generate(self) -> io.BytesIO:
        return generate_audit_pdf(self.session_data)

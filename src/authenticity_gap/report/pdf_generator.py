"""
AuthentiCheck — Scientific PDF Audit Report Generator
Module 5: Executive & Deep Scientific Audit PDF Export

Generates evidence-based, multi-page PDF audit reports summarizing:
  - Module 1: Global Statistical Fidelity
  - Module 2: Local Reality Coverage & Subgroup Mining
  - Module 3: Authenticity Gap Quantification & TOST Equivalence
  - Module 4: Downstream Predictive Utility (TSTR vs TRTR)

Strict scientific integrity guarantees:
  - Zero fabricated fallback metrics, subgroup rows, p-values, CIs, or overlaps.
  - Valid zero values (0, 0.0) are preserved verbatim via explicit None checks.
  - Missing, skipped, ineligible, or failed modules are reported transparently.
  - Interpretations, status badges, and deployment advisories are computed from
    actual reported data and configuration only.
"""

from __future__ import annotations

import io
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def _is_number(val: Any) -> bool:
    """Return True only for finite real numbers (excluding bool, NaN, inf)."""
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _first_not_none(*values: Any) -> Any:
    """Return the first value that is not None (preserves 0, 0.0, False, '')."""
    for v in values:
        if v is not None:
            return v
    return None


def _safe_text(val: Any) -> str:
    """Escape dynamic text for safe inclusion inside ReportLab Paragraph XML."""
    return xml_escape(str(val))


def _fmt_num(val: Any, fmt: str = ".4f", na: str = "Not available") -> str:
    """Format a finite numeric value without replacing missing values with defaults."""
    if _is_number(val):
        return format(float(val), fmt)
    return na


def _fmt_int(val: Any, na: str = "—") -> str:
    """Format an integer count while preserving zero."""
    if _is_number(val):
        return f"{int(val):,}"
    return na


# Mapping from authoritative Module 2/3 status strings (local_gap.py) to display label & color.
_SUBGROUP_STATUS_DISPLAY: Dict[str, Tuple[str, str]] = {
    "statistically_supported_missing": ("Confirmed Missing", "#dc2626"),
    "statistically_supported_underrepresented": ("Confirmed Underrepresented", "#b45309"),
    "statistically_supported_overrepresented": ("Confirmed Overrepresented", "#2563eb"),
    "statistically_supported_divergence": ("Confirmed Divergence", "#b45309"),
    "statistically_supported_novel": ("Confirmed Novel (Zero Ref)", "#2563eb"),
    "statistically_supported_equivalence": ("Confirmed Equivalence", "#059669"),
    "descriptive_gap_unconfirmed": ("Descriptive Gap (Unconfirmed)", "#64748b"),
    "descriptively_missing_unconfirmed": ("Missing (Unconfirmed)", "#b45309"),
    "descriptively_missing_low_support": ("Missing (Low Support)", "#b45309"),
    "descriptively_novel_low_support": ("Novel (Low Support)", "#64748b"),
    "descriptive_reporting_only": ("Descriptive Only", "#64748b"),
    "indeterminate_evidence": ("Indeterminate Evidence", "#64748b"),
    "unsupported_sample_size": ("Unsupported Sample Size", "#64748b"),
}

# Statistical priority ordering for truncating large subgroup tables.
_SUBGROUP_STATUS_PRIORITY: Dict[str, int] = {
    "statistically_supported_missing": 0,
    "statistically_supported_underrepresented": 1,
    "statistically_supported_overrepresented": 2,
    "statistically_supported_novel": 2,
    "statistically_supported_divergence": 3,
    "descriptively_missing_unconfirmed": 4,
    "descriptively_missing_low_support": 4,
    "statistically_supported_equivalence": 5,
    "descriptive_gap_unconfirmed": 6,
    "descriptively_novel_low_support": 7,
    "indeterminate_evidence": 8,
    "descriptive_reporting_only": 9,
    "unsupported_sample_size": 10,
}

_SUPPORT_TIER_DISPLAY: Dict[str, str] = {
    "tier_a3_inferential": "Inferential",
    "tier_a2_descriptive": "Descriptive",
    "tier_a1_unsupported": "Unsupported",
    "tier_b3_inferential_novel": "Inferential (Novel)",
    "tier_b2_descriptive_novel": "Descriptive (Novel)",
    "tier_b1_unsupported_novel": "Unsupported (Novel)",
}

_SUMMARY_TABLE_LABELS: List[Tuple[str, str]] = [
    ("statistically_supported_missing", "Confirmed Missing"),
    ("statistically_supported_underrepresented", "Confirmed Underrepresented"),
    ("statistically_supported_overrepresented", "Confirmed Overrepresented"),
    ("statistically_supported_divergence", "Confirmed Divergence"),
    ("statistically_supported_novel", "Confirmed Novel"),
    ("statistically_supported_equivalence", "Confirmed Equivalence"),
    ("descriptive_gap_unconfirmed", "Descriptive Gap (Unconfirmed)"),
    ("descriptively_missing_unconfirmed", "Missing (Unconfirmed)"),
    ("descriptively_missing_low_support", "Missing (Low Support)"),
    ("descriptively_novel_low_support", "Novel (Low Support)"),
    ("descriptive_reporting_only", "Descriptive Reporting Only"),
    ("indeterminate_evidence", "Indeterminate Evidence"),
    ("unsupported_sample_size", "Unsupported Sample Size"),
]


class NumberedCanvas(canvas.Canvas):
    """
    Two-pass canvas that computes total page count dynamically
    and draws running headers and 'Page X of Y' footers without
    hardcoding unverified status claims.
    """

    def __init__(self, *args, footer_status: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[Dict[str, Any]] = []
        self._footer_status = footer_status

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count: int):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748b"))

        # Running header on pages 2+
        if self._pageNumber > 1:
            self.drawString(54, 752, "AuthentiCheck — Synthetic-Data Authenticity Gap Audit Report")
            self.setStrokeColor(colors.HexColor("#e2e8f0"))
            self.setLineWidth(0.6)
            self.line(54, 746, 558, 746)

        # Running footer on all pages (status-accurate, never falsely 'AUDIT-VERIFIED')
        page_str = f"Page {self._pageNumber} of {page_count}"
        footer_left = "Avishkar AuthentiCheck Report"
        if self._footer_status:
            footer_left += f" • Status: {self._footer_status}"
        self.drawRightString(558, 34, page_str)
        self.drawString(54, 34, footer_left)
        self.setStrokeColor(colors.HexColor("#e2e8f0"))
        self.setLineWidth(0.6)
        self.line(54, 44, 558, 44)
        self.restoreState()


class AuthentiCheckPdfGenerator:
    """
    Builds an evidence-based, multi-page PDF audit report using ReportLab flowables.
    Reads strictly from authoritative upstream result schemas without fabricated fallbacks.
    """

    MAX_SUBGROUP_ROWS = 10

    def __init__(self, session_data: Dict[str, Any]):
        self.session = session_data if isinstance(session_data, dict) else {}
        self.session_id = str(_first_not_none(self.session.get("id"), "unknown_session"))
        self.session_name = str(_first_not_none(self.session.get("name"), "Unnamed Audit Session"))
        raw_domain = self.session.get("domain")
        self.domain = str(raw_domain).strip() if raw_domain else "Not specified"
        self.is_benchmark = self.session.get("type") == "benchmark"
        raw_created = self.session.get("created_at")
        self.created_at = str(raw_created) if raw_created else "Not recorded"
        self.config = self.session.get("config") if isinstance(self.session.get("config"), dict) else {}

        # Analytical components (explicitly default to empty dicts only as containers, never fake values)
        self.primary_report = self.session.get("primary_report") if isinstance(self.session.get("primary_report"), dict) else {}
        self.global_fidelity = self.session.get("global_fidelity_cache") if isinstance(self.session.get("global_fidelity_cache"), dict) else {}
        self.utility_results = self.session.get("utility_results") if isinstance(self.session.get("utility_results"), dict) else {}
        self.knockouts = self.session.get("knockout_results") if isinstance(self.session.get("knockout_results"), dict) else {}
        self.validation = self.session.get("validation_report") if isinstance(self.session.get("validation_report"), dict) else {}

        # Extract normalized, single-source-of-truth summaries shared across sections
        self._m1 = self._extract_module1_metrics()
        self._m23 = self._extract_module23_summary()
        self._m4 = self._extract_module4_summary()
        self._prov = self._extract_provenance_summary()
        self._overall_status_label, self._overall_status_color = self._compute_overall_status()

        # Palettes
        self.c_primary = colors.HexColor("#0e3e2d")      # Deep Emerald
        self.c_secondary = colors.HexColor("#0f172a")    # Slate 900
        self.c_text = colors.HexColor("#1e293b")         # Slate 800
        self.c_muted = colors.HexColor("#64748b")        # Slate 500
        self.c_bg_subtle = colors.HexColor("#f8fafc")    # Slate 50
        self.c_border = colors.HexColor("#e2e8f0")       # Slate 200
        self.c_success = colors.HexColor("#059669")      # Emerald 600
        self.c_warning = colors.HexColor("#b45309")      # Amber 700
        self.c_danger = colors.HexColor("#dc2626")       # Red 600

        self.styles = self._setup_styles()

    # =========================================================================
    # Extraction Helpers (Single Source of Truth Across All Sections)
    # =========================================================================
    def _extract_module1_metrics(self) -> Dict[str, Any]:
        """
        Extract real Module 1 metrics from GlobalFidelityReport / _format_global_fidelity_dict().
        Canonical GFI scale is strictly [0, 100]; never infers scale from magnitude.
        """
        gf = self.global_fidelity
        gfi_raw = gf.get("global_fidelity_index")
        gfi_idx = gfi_raw if isinstance(gfi_raw, dict) else {}

        # Canonical GFI score on [0, 100]
        if isinstance(gfi_raw, dict):
            gfi_score = gfi_raw.get("score")
        elif _is_number(gfi_raw):
            gfi_score = float(gfi_raw)
        else:
            gfi_score = None

        gfi_score = float(gfi_score) if _is_number(gfi_score) else None

        tvd_mean = _first_not_none(gfi_idx.get("tvd_mean"), gf.get("mean_categorical_tvd"))
        tvd_mean = float(tvd_mean) if _is_number(tvd_mean) else None

        w_norm_mean = gfi_idx.get("w_norm_mean")
        w_norm_mean = float(w_norm_mean) if _is_number(w_norm_mean) else None

        corr_err_f = gfi_idx.get("corr_err_f")
        corr_err_f = float(corr_err_f) if _is_number(corr_err_f) else None

        is_partially_weighted = bool(gfi_idx.get("is_partially_weighted", False))
        gfi_status = gfi_idx.get("status")
        sum_stats = gf.get("summary_statistics") if isinstance(gf.get("summary_statistics"), dict) else {}

        max_miss_diff = _first_not_none(
            gf.get("max_missing_rate_diff"),
            sum_stats.get("max_missing_rate_diff"),
            gfi_idx.get("max_missing_rate_diff"),
        )
        max_miss_diff = float(max_miss_diff) if _is_number(max_miss_diff) else None

        max_w_norm = _first_not_none(
            gf.get("max_numerical_w_norm"),
            sum_stats.get("max_numerical_normalized_wasserstein_distance"),
            gfi_idx.get("max_numerical_w_norm"),
        )
        max_w_norm = float(max_w_norm) if _is_number(max_w_norm) else None

        max_tvd = _first_not_none(
            gf.get("max_categorical_tvd"),
            sum_stats.get("max_categorical_tvd"),
            gfi_idx.get("max_categorical_tvd"),
        )
        max_tvd = float(max_tvd) if _is_number(max_tvd) else None

        max_assoc_diff = _first_not_none(
            gf.get("max_association_diff"),
            sum_stats.get("max_association_difference"),
            gfi_idx.get("max_association_diff"),
        )
        max_assoc_diff = float(max_assoc_diff) if _is_number(max_assoc_diff) else None

        integ = gf.get("domain_integrity") if isinstance(gf.get("domain_integrity"), dict) else (
            gf.get("data_integrity") if isinstance(gf.get("data_integrity"), dict) else {}
        )
        # S3A-D2: Track synthetic violations separately from reference-data anomalies
        integ_viols = integ.get("with_synthetic_violations")
        if integ_viols is None:
            integ_viols = integ.get("with_violations")
        integ_viols = int(integ_viols) if _is_number(integ_viols) else None
        integ_affected = integ.get("affected_records")
        integ_affected = int(integ_affected) if _is_number(integ_affected) else None
        real_integ_viols = integ.get("with_real_violations")
        real_integ_viols = int(real_integ_viols) if _is_number(real_integ_viols) else 0

        crit = _first_not_none(gf.get("critical_defects"), gfi_idx.get("critical_defects"))
        if isinstance(crit, dict):
            has_crit = bool(crit.get("has_critical_defects", False))
            crit_detail = crit
        else:
            has_crit = bool(
                (max_miss_diff is not None and max_miss_diff >= 0.05)
                or (max_w_norm is not None and max_w_norm >= 0.50)
                or (max_tvd is not None and max_tvd >= 0.20)
                or (max_assoc_diff is not None and max_assoc_diff >= 0.30)
                or (integ_viols is not None and integ_viols > 0)
            )
            crit_detail = {}

        has_any = any(v is not None for v in (gfi_score, tvd_mean, w_norm_mean, corr_err_f, max_miss_diff))

        return {
            "available": has_any,
            "gfi_score_100": gfi_score,
            "gfi_status": gfi_status,
            "is_partially_weighted": is_partially_weighted,
            "tvd_mean": tvd_mean,
            "w_norm_mean": w_norm_mean,
            "corr_err_f": corr_err_f,
            "max_missing_rate_diff": max_miss_diff,
            "max_w_norm": max_w_norm,
            "max_tvd": max_tvd,
            "max_assoc_diff": max_assoc_diff,
            "integ_viols": integ_viols,
            "integ_affected": integ_affected,
            "real_integ_viols": real_integ_viols,
            "has_critical_defects": has_crit,
            "critical_defects": crit_detail,
            "limitations": gfi_idx.get("limitations"),
        }

    def _normalize_subgroup(self, sg: Any) -> Dict[str, Any]:
        """Normalize a SubgroupMetricResult dict or object using real upstream fields."""
        if isinstance(sg, dict):
            d = sg
        elif hasattr(sg, "to_dict"):
            d = sg.to_dict()
        else:
            d = {}

        sub_meta = d.get("subgroup") if isinstance(d.get("subgroup"), dict) else {}
        description = _first_not_none(
            sub_meta.get("description"),
            sub_meta.get("subgroup_id"),
            d.get("subgroup_id"),
            d.get("description"),
        )
        description = str(description) if description is not None else "Unnamed subgroup"

        raw_tier = d.get("support_tier")
        tier_display = _SUPPORT_TIER_DISPLAY.get(str(raw_tier), str(raw_tier)) if raw_tier else "Not specified"

        r_cnt = d.get("reference_count")
        r_cnt = int(r_cnt) if _is_number(r_cnt) else None
        s_cnt = d.get("synthetic_count")
        s_cnt = int(s_cnt) if _is_number(s_cnt) else None

        rr = d.get("relative_representation_ratio")
        rr = float(rr) if _is_number(rr) else None

        abs_diff = d.get("absolute_difference")
        abs_diff = float(abs_diff) if _is_number(abs_diff) else None

        ci95 = d.get("ci_absolute_difference_95")
        if isinstance(ci95, (list, tuple)) and len(ci95) == 2 and _is_number(ci95[0]) and _is_number(ci95[1]):
            ci95_pair: Optional[Tuple[float, float]] = (float(ci95[0]), float(ci95[1]))
        else:
            ci95_pair = None

        gap_p_adj = d.get("gap_p_value_adjusted_bh")
        gap_p_adj = float(gap_p_adj) if _is_number(gap_p_adj) else None

        tost_p_adj = d.get("tost_p_value_adjusted_bh")
        tost_p_adj = float(tost_p_adj) if _is_number(tost_p_adj) else None

        raw_status = d.get("status")
        status_key = str(raw_status) if raw_status else None
        if status_key and status_key in _SUBGROUP_STATUS_DISPLAY:
            status_label, status_color = _SUBGROUP_STATUS_DISPLAY[status_key]
        elif status_key:
            status_label, status_color = (status_key.replace("_", " ").capitalize(), "#64748b")
        else:
            status_label, status_color = ("Status unavailable", "#64748b")

        return {
            "description": description,
            "tier_display": tier_display,
            "reference_count": r_cnt,
            "synthetic_count": s_cnt,
            "rr": rr,
            "absolute_difference": abs_diff,
            "ci_95": ci95_pair,
            "gap_p_adj": gap_p_adj,
            "tost_p_adj": tost_p_adj,
            "status_key": status_key,
            "status_label": status_label,
            "status_color": status_color,
            "priority": _SUBGROUP_STATUS_PRIORITY.get(status_key or "", 99),
        }

    def _extract_module23_summary(self) -> Dict[str, Any]:
        """Extract real Module 2 & 3 counts and prioritized subgroups."""
        rep = self.primary_report
        raw_subgroups = rep.get("subgroup_results") if isinstance(rep.get("subgroup_results"), list) else []
        subgroups = [self._normalize_subgroup(sg) for sg in raw_subgroups]

        # Defensible statistical priority sort: confirmed missing/under/over/div first, then lowest adjusted p, then |Δp|
        subgroups_sorted = sorted(
            subgroups,
            key=lambda s: (
                s["priority"],
                s["gap_p_adj"] if s["gap_p_adj"] is not None else 2.0,
                -(abs(s["absolute_difference"]) if s["absolute_difference"] is not None else -1.0),
                s["description"],
            ),
        )

        summary_tbl = rep.get("summary_table") if isinstance(rep.get("summary_table"), dict) else {}
        total_candidates = rep.get("total_candidates_mined")
        total_candidates = int(total_candidates) if _is_number(total_candidates) else None
        eval_count = rep.get("evaluated_subgroups_count")
        eval_count = int(eval_count) if _is_number(eval_count) else None
        inf_count = rep.get("inferential_subgroups_count")
        inf_count = int(inf_count) if _is_number(inf_count) else None
        desc_count = rep.get("descriptive_subgroups_count")
        desc_count = int(desc_count) if _is_number(desc_count) else None
        unsupp_count = rep.get("unsupported_subgroups_count")
        unsupp_count = int(unsupp_count) if _is_number(unsupp_count) else None

        warnings = rep.get("warnings") if isinstance(rep.get("warnings"), list) else []

        def _sum_count(key: str) -> Optional[int]:
            v = summary_tbl.get(key)
            return int(v) if _is_number(v) else None

        available = bool(
            subgroups_sorted
            or summary_tbl
            or total_candidates is not None
            or eval_count is not None
        )

        return {
            "available": available,
            "evaluation_mode": rep.get("evaluation_mode"),
            "is_independent_confirmation": rep.get("is_independent_confirmation"),
            "discovery_row_count": int(rep["discovery_row_count"]) if _is_number(rep.get("discovery_row_count")) else None,
            "confirmation_row_count": int(rep["confirmation_row_count"]) if _is_number(rep.get("confirmation_row_count")) else None,
            "total_candidates": total_candidates,
            "evaluated_count": eval_count,
            "inferential_count": inf_count,
            "descriptive_count": desc_count,
            "unsupported_count": unsupp_count,
            "summary_table": summary_tbl,
            "n_missing": _sum_count("statistically_supported_missing"),
            "n_under": _sum_count("statistically_supported_underrepresented"),
            "n_over": _sum_count("statistically_supported_overrepresented"),
            "n_div": _sum_count("statistically_supported_divergence"),
            "n_novel": _sum_count("statistically_supported_novel"),
            "n_equiv": _sum_count("statistically_supported_equivalence"),
            "n_indeterminate": _sum_count("indeterminate_evidence"),
            "subgroups_sorted": subgroups_sorted,
            "warnings": [str(w) for w in warnings],
        }

    def _extract_module4_summary(self) -> Dict[str, Any]:
        """
        Extract real Module 4 downstream utility results without fabricating values.
        Computes gaps from raw unrounded floats before formatting.
        """
        ut = self.utility_results
        raw_status = str(ut.get("status")).strip().lower() if ut.get("status") else None
        reason = _first_not_none(ut.get("reason"), ut.get("message"))

        if not ut:
            return {"state": "unavailable", "status": None, "reason": "No downstream utility results recorded.", "metrics": {}, "protocol_notes": []}

        if raw_status in ("skipped", "ineligible", "error", "failed"):
            return {
                "state": raw_status,
                "status": raw_status,
                "reason": str(reason) if reason else f"Module 4 status: {raw_status}.",
                "metrics": {},
                "protocol_notes": [],
            }

        # Prefer the single authoritative Module4Evaluator result when it carries metrics
        m4_res = ut.get("module4_result") if isinstance(ut.get("module4_result"), dict) else {}
        m4_status = str(m4_res.get("status")).strip().upper() if m4_res.get("status") else None

        if m4_status == "FAILED" and raw_status not in ("skipped", "ineligible"):
            m4_errs = m4_res.get("validation_errors") if isinstance(m4_res.get("validation_errors"), list) else []
            fail_reason = "; ".join(str(e) for e in m4_errs) if m4_errs else (str(reason) if reason else "Module 4 evaluation failed.")
            return {
                "state": "failed",
                "status": "failed",
                "reason": fail_reason,
                "metrics": {},
                "protocol_notes": [],
            }

        sm_raw = m4_res.get("size_matched_comparison") if isinstance(m4_res.get("size_matched_comparison"), dict) else None
        if isinstance(sm_raw, dict) and sm_raw.get("matched_training_size") is not None:
            matched_n = int(sm_raw["matched_training_size"])
            test_n_sm = _first_not_none(
                m4_res.get("test_record_count"),
                (ut.get("trtr_baseline") or {}).get("test_samples") if isinstance(ut.get("trtr_baseline"), dict) else None,
            )
            trtr = {
                "balanced_accuracy": sm_raw.get("overall_real_balanced_accuracy"),
                "macro_f1": sm_raw.get("overall_real_macro_f1"),
                "roc_auc": sm_raw.get("overall_real_roc_auc"),
                "pr_auc": sm_raw.get("overall_real_pr_auc"),
                "training_samples": matched_n,
                "test_samples": test_n_sm,
            }
            tstr = {
                "balanced_accuracy": sm_raw.get("overall_synthetic_matched_balanced_accuracy"),
                "macro_f1": sm_raw.get("overall_synthetic_matched_macro_f1"),
                "roc_auc": sm_raw.get("overall_synthetic_matched_roc_auc"),
                "pr_auc": sm_raw.get("overall_synthetic_matched_pr_auc"),
                "training_samples": matched_n,
                "test_samples": test_n_sm,
            }
            schema_kind = "authoritative_module4_size_matched"
        elif isinstance(m4_res.get("overall_real_metrics"), dict) or isinstance(m4_res.get("overall_synthetic_metrics"), dict):
            trtr = m4_res.get("overall_real_metrics") if isinstance(m4_res.get("overall_real_metrics"), dict) else {}
            tstr = m4_res.get("overall_synthetic_metrics") if isinstance(m4_res.get("overall_synthetic_metrics"), dict) else {}
            schema_kind = "authoritative_module4"
        elif isinstance(ut.get("trtr_baseline"), dict) or isinstance(ut.get("tstr_synthetic"), dict):
            trtr = ut.get("trtr_baseline") if isinstance(ut.get("trtr_baseline"), dict) else {}
            tstr = ut.get("tstr_synthetic") if isinstance(ut.get("tstr_synthetic"), dict) else {}
            schema_kind = "legacy_summary"
        elif isinstance(ut.get("real_benchmark_trtr"), dict) or isinstance(ut.get("synthetic_baseline_tstr"), dict):
            trtr = ut.get("real_benchmark_trtr") if isinstance(ut.get("real_benchmark_trtr"), dict) else {}
            tstr = ut.get("synthetic_baseline_tstr") if isinstance(ut.get("synthetic_baseline_tstr"), dict) else {}
            schema_kind = "benchmark_json"
        else:
            return {
                "state": "unavailable",
                "status": raw_status,
                "reason": str(reason) if reason else "Downstream utility payload contains no recognized TRTR/TSTR metrics.",
                "metrics": {},
                "protocol_notes": [],
            }

        diff_dict = ut.get("utility_difference") if isinstance(ut.get("utility_difference"), dict) else {}

        metric_specs = [
            ("balanced_accuracy", "Balanced Accuracy", "balanced_accuracy", "balanced_accuracy_mean", "balanced_accuracy_gap"),
            ("macro_f1", "Macro F1-Score", "macro_f1", "macro_f1_mean", "macro_f1_gap"),
            ("roc_auc", "ROC-AUC (Discriminative)", "roc_auc", "roc_auc_mean", "roc_auc_gap"),
            ("pr_auc", "PR-AUC (Precision-Recall)", "pr_auc", "pr_auc_mean", "pr_auc_gap"),
        ]

        metrics: Dict[str, Dict[str, Any]] = {}
        has_any_metric = False
        for key, label, k_plain, k_mean, k_gap in metric_specs:
            r_raw = _first_not_none(trtr.get(k_plain), trtr.get(k_mean))
            s_raw = _first_not_none(tstr.get(k_plain), tstr.get(k_mean))
            r_val = float(r_raw) if _is_number(r_raw) else None
            s_val = float(s_raw) if _is_number(s_raw) else None

            # Always prefer unrounded difference computed directly from raw values when both exist
            if r_val is not None and s_val is not None:
                d_val: Optional[float] = s_val - r_val
            else:
                d_raw = diff_dict.get(k_gap)
                d_val = float(d_raw) if _is_number(d_raw) else None

            if any(v is not None for v in (r_val, s_val, d_val)):
                has_any_metric = True

            metrics[key] = {
                "label": label,
                "trtr": r_val,
                "tstr": s_val,
                "gap": d_val,
            }

        if not has_any_metric:
            return {
                "state": "unavailable",
                "status": raw_status,
                "reason": "TRTR/TSTR containers present, but no finite metric values were recorded.",
                "metrics": {},
                "protocol_notes": [],
            }

        protocol_notes: List[str] = []
        trtr_train_n = trtr.get("training_samples") if _is_number(trtr.get("training_samples")) else None
        tstr_train_n = tstr.get("training_samples") if _is_number(tstr.get("training_samples")) else None
        test_n = _first_not_none(
            trtr.get("test_samples") if _is_number(trtr.get("test_samples")) else None,
            tstr.get("test_samples") if _is_number(tstr.get("test_samples")) else None,
        )
        seeds = ut.get("evaluation_seeds") if isinstance(ut.get("evaluation_seeds"), list) else None

        if schema_kind == "benchmark_json":
            if trtr_train_n is not None and tstr_train_n is not None:
                ratio = (float(trtr_train_n) / float(tstr_train_n)) if tstr_train_n > 0 else None
                ratio_note = f" ({ratio:.1f}x training-size asymmetry)" if ratio and (ratio >= 1.5 or ratio <= 0.67) else ""
                protocol_notes.append(
                    f"Benchmark artifact training sizes: TRTR={int(trtr_train_n):,}, "
                    f"TSTR={int(tstr_train_n):,}{ratio_note}; test set={_fmt_int(test_n)} rows."
                )
            if seeds:
                protocol_notes.append(f"Evaluation seeds recorded: {', '.join(str(s) for s in seeds)}.")
            if trtr_train_n is not None and tstr_train_n is not None and abs(trtr_train_n - tstr_train_n) > 0:
                protocol_notes.append(
                    "Observed TRTR–TSTR gaps reflect both synthetic data quality and unequal training sample sizes; "
                    "they should not be read as a size-matched causal comparison."
                )
        elif schema_kind in ("authoritative_module4", "authoritative_module4_size_matched"):
            if schema_kind == "authoritative_module4_size_matched":
                protocol_notes.append(
                    f"Headline comparison is SIZE-MATCHED (TRTR train n={_fmt_int(trtr_train_n)}, "
                    f"TSTR train n={_fmt_int(tstr_train_n)}, held-out real test n={_fmt_int(test_n)})."
                )
            if m4_res.get("protocol_summary"):
                protocol_notes.append(str(m4_res["protocol_summary"]))
            if ut.get("positive_label_selection_note"):
                protocol_notes.append(str(ut["positive_label_selection_note"]))
            sm = m4_res.get("size_matched_comparison")
            if isinstance(sm, dict) and sm.get("disclosure"):
                protocol_notes.append(str(sm["disclosure"]))
            if ut.get("uncertainty_note"):
                protocol_notes.append(str(ut["uncertainty_note"]))
            for lim in (m4_res.get("validation_warnings") or [])[:4]:
                protocol_notes.append(f"Warning: {lim}")
        elif schema_kind == "legacy_summary":
            protocol_notes.append(
                "Source container: top-level trtr_baseline/tstr_synthetic summary (no typed module4_result metrics attached)."
            )

        if ut.get("scientific_notes"):
            protocol_notes.append(str(ut["scientific_notes"]))

        return {
            "state": "computed",
            "status": raw_status or "completed",
            "schema_kind": schema_kind,
            "target_column": ut.get("target_column"),
            "metrics": metrics,
            "protocol_notes": protocol_notes,
            "reason": None,
        }

    def _extract_provenance_summary(self) -> Dict[str, Any]:
        """Extract provenance check without ever defaulting missing overlaps to zero."""
        m4_res = self.utility_results.get("module4_result") if isinstance(self.utility_results.get("module4_result"), dict) else {}
        prov = (
            m4_res.get("provenance_check")
            if isinstance(m4_res.get("provenance_check"), dict)
            else (
                m4_res.get("provenance")
                if isinstance(m4_res.get("provenance"), dict)
                else (
                    self.utility_results.get("provenance_check")
                    if isinstance(self.utility_results.get("provenance_check"), dict)
                    else None
                )
            )
        )

        if not prov:
            return {
                "state": "unavailable",
                "status_label": "Unverified (not performed)",
                "color": "#64748b",
                "overlap_count": None,
                "details": "No provenance check result was recorded for this session. Test-set isolation is not verified.",
                "limitation": "Zero overlap cannot be assumed when provenance verification has not been executed.",
            }

        raw_status = str(prov.get("status")).strip().lower() if prov.get("status") else None
        overlap_raw = prov.get("exact_record_overlap_count")
        overlap_cnt = int(overlap_raw) if _is_number(overlap_raw) else None
        leakage_detected = bool(prov.get("leakage_risk_detected", False))
        details = str(prov.get("details")) if prov.get("details") else ""
        limitation = str(prov.get("limitation_note")) if prov.get("limitation_note") else ""

        if raw_status == "failed" or leakage_detected or (overlap_cnt is not None and overlap_cnt > 0):
            return {
                "state": "failed",
                "status_label": "FAILED — Leakage / Overlap Risk",
                "color": "#dc2626",
                "overlap_count": overlap_cnt,
                "details": details or "Leakage risk or exact record overlap was detected.",
                "limitation": limitation or "Results may be compromised by train/test contamination or generator exposure.",
            }

        if raw_status == "review_required":
            return {
                "state": "review_required",
                "status_label": "Review Required",
                "color": "#b45309",
                "overlap_count": overlap_cnt,
                "details": details or "Generator provenance is incomplete or unknown; test-set isolation cannot be confirmed.",
                "limitation": limitation or "Zero exact record overlap does not prove the generator was isolated from the test split.",
            }

        if raw_status == "passed" and overlap_cnt == 0:
            return {
                "state": "passed",
                "status_label": "Passed (Zero Exact Overlap)",
                "color": "#059669",
                "overlap_count": 0,
                "details": details or "Recorded provenance check reports passed status with 0 exact record overlaps.",
                "limitation": limitation or "Zero exact record overlap does not prove formal differential privacy or rule out non-exact generator memorization.",
            }

        return {
            "state": "unverified",
            "status_label": f"Unverified ({raw_status or 'unknown status'})",
            "color": "#64748b",
            "overlap_count": overlap_cnt,
            "details": details or "Provenance check status is incomplete or did not confirm zero-overlap isolation.",
            "limitation": limitation or "Zero exact record overlap does not prove absence of generator leakage.",
        }

    def _compute_overall_status(self) -> Tuple[str, str]:
        """Compute honest overall report status strictly from actual module states."""
        m1_ok = self._m1["available"]
        m23_ok = self._m23["available"]
        m4_state = self._m4["state"]
        prov_state = self._prov["state"]

        if m4_state in ("error", "failed") or prov_state == "failed":
            return ("FAILED / RISK DETECTED", "#dc2626")

        if not m1_ok and not m23_ok and m4_state != "computed":
            return ("INCOMPLETE (NO RESULTS)", "#dc2626")

        if m1_ok and m23_ok and m4_state == "computed":
            if (
                prov_state == "passed"
                and not self._m23["warnings"]
                and not self._m1["is_partially_weighted"]
                and not self._m1["has_critical_defects"]
            ):
                return ("COMPLETED (PROVENANCE PASSED)", "#059669")
            return ("COMPLETED WITH LIMITATIONS", "#b45309")

        return ("PARTIAL / INCOMPLETE", "#b45309")

    def _setup_styles(self) -> Dict[str, ParagraphStyle]:
        base_styles = getSampleStyleSheet()
        return {
            "DocTitle": ParagraphStyle(
                "DocTitle",
                parent=base_styles["Heading1"],
                fontName="Helvetica-Bold",
                fontSize=20,
                leading=24,
                textColor=self.c_primary,
                spaceAfter=4,
            ),
            "DocSubtitle": ParagraphStyle(
                "DocSubtitle",
                parent=base_styles["Normal"],
                fontName="Helvetica",
                fontSize=10,
                leading=14,
                textColor=self.c_muted,
                spaceAfter=12,
            ),
            "SectionHeading": ParagraphStyle(
                "SectionHeading",
                parent=base_styles["Heading2"],
                fontName="Helvetica-Bold",
                fontSize=13,
                leading=17,
                textColor=self.c_primary,
                spaceBefore=14,
                spaceAfter=6,
                keepWithNext=True,
            ),
            "SubSectionHeading": ParagraphStyle(
                "SubSectionHeading",
                parent=base_styles["Heading3"],
                fontName="Helvetica-Bold",
                fontSize=9.5,
                leading=13,
                textColor=self.c_secondary,
                spaceBefore=8,
                spaceAfter=4,
                keepWithNext=True,
            ),
            "Body": ParagraphStyle(
                "Body",
                parent=base_styles["Normal"],
                fontName="Helvetica",
                fontSize=8.5,
                leading=12,
                textColor=self.c_text,
                spaceAfter=6,
            ),
            "BodyMuted": ParagraphStyle(
                "BodyMuted",
                parent=base_styles["Normal"],
                fontName="Helvetica",
                fontSize=8,
                leading=11,
                textColor=self.c_muted,
                spaceAfter=4,
            ),
            "TableHeader": ParagraphStyle(
                "TableHeader",
                parent=base_styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=7.5,
                leading=10,
                textColor=colors.white,
                alignment=0,
            ),
            "TableCell": ParagraphStyle(
                "TableCell",
                parent=base_styles["Normal"],
                fontName="Helvetica",
                fontSize=7.3,
                leading=9.6,
                textColor=self.c_text,
                alignment=0,
            ),
            "TableCellBold": ParagraphStyle(
                "TableCellBold",
                parent=base_styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=7.3,
                leading=9.6,
                textColor=self.c_secondary,
                alignment=0,
            ),
            "TableCellNum": ParagraphStyle(
                "TableCellNum",
                parent=base_styles["Normal"],
                fontName="Helvetica",
                fontSize=7.3,
                leading=9.6,
                textColor=self.c_text,
                alignment=2,
            ),
            "TableCellCode": ParagraphStyle(
                "TableCellCode",
                parent=base_styles["Normal"],
                fontName="Courier",
                fontSize=6.8,
                leading=8.8,
                textColor=self.c_secondary,
            ),
            "CalloutText": ParagraphStyle(
                "CalloutText",
                parent=base_styles["Normal"],
                fontName="Helvetica",
                fontSize=8.3,
                leading=12,
                textColor=self.c_text,
            ),
            "MetaKey": ParagraphStyle(
                "MetaKey",
                fontName="Helvetica-Bold",
                fontSize=8,
                leading=11,
                textColor=self.c_muted,
            ),
            "MetaVal": ParagraphStyle(
                "MetaVal",
                fontName="Helvetica",
                fontSize=8,
                leading=11,
                textColor=self.c_secondary,
            ),
        }

    def build_pdf(self) -> io.BytesIO:
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            leftMargin=54,
            rightMargin=54,
            topMargin=54,
            bottomMargin=54,
        )

        story: List[Any] = []
        story.extend(self._build_header())
        story.append(Spacer(1, 10))
        story.extend(self._build_executive_summary())
        story.append(Spacer(1, 12))
        story.extend(self._build_module1_section())
        story.append(Spacer(1, 12))
        story.extend(self._build_module2_section())
        story.append(Spacer(1, 12))
        story.extend(self._build_module3_section())
        story.append(Spacer(1, 12))
        story.extend(self._build_module4_section())
        story.append(Spacer(1, 12))
        story.extend(self._build_interpretation_section())
        story.append(Spacer(1, 12))
        story.extend(self._build_methodology_section())

        footer_status = self._overall_status_label
        doc.build(story, canvasmaker=lambda *a, **kw: NumberedCanvas(*a, footer_status=footer_status, **kw))
        buffer.seek(0)
        return buffer

    # =========================================================================
    # Section 1: Header Block
    # =========================================================================
    def _build_header(self) -> List[Any]:
        elements: List[Any] = []
        elements.append(Paragraph("AUTHENTICHECK AUDIT REPORT", self.styles["DocTitle"]))
        elements.append(
            Paragraph(
                "Empirical Evaluation of Synthetic Data Authenticity, Local Reality Coverage &amp; Downstream Utility",
                self.styles["DocSubtitle"],
            )
        )
        elements.append(HRFlowable(width="100%", thickness=1.5, color=self.c_primary, spaceBefore=0, spaceAfter=8))

        real_fn = _safe_text(_first_not_none(self.session.get("real_filename"), "Not recorded"))
        synth_fn = _safe_text(_first_not_none(self.session.get("synth_filename"), "Not recorded"))

        real_df = self.session.get("real_df")
        synth_df = self.session.get("synth_df")
        r_rows_raw = _first_not_none(
            self.session.get("real_rows"),
            len(real_df) if real_df is not None else None,
        )
        s_rows_raw = _first_not_none(
            self.session.get("synthetic_rows"),
            len(synth_df) if synth_df is not None else None,
        )
        r_rows_str = f"{_fmt_int(r_rows_raw)} rows" if _is_number(r_rows_raw) else "row count unavailable"
        s_rows_str = f"{_fmt_int(s_rows_raw)} rows" if _is_number(s_rows_raw) else "row count unavailable"

        eq_delta = self.config.get("equivalence_delta")
        if _is_number(eq_delta):
            spec_str = f"BH FDR q=0.05, TOST ±{float(eq_delta):.3f}"
        else:
            spec_str = "BH FDR q=0.05, TOST margin not recorded"

        seeds = self.utility_results.get("evaluation_seeds") if isinstance(self.utility_results.get("evaluation_seeds"), list) else None
        if seeds:
            seed_str = f"Seeds: {_safe_text(', '.join(str(s) for s in seeds))}"
        elif _is_number(self.config.get("random_state")):
            seed_str = f"<code>random_state={int(self.config['random_state'])}</code>"
        else:
            seed_str = "Not recorded"

        meta_data = [
            [
                Paragraph("<b>Audit Session:</b>", self.styles["MetaKey"]),
                Paragraph(f"{_safe_text(self.session_name)} (<code>{_safe_text(self.session_id)}</code>)", self.styles["MetaVal"]),
                Paragraph("<b>Audit Date:</b>", self.styles["MetaKey"]),
                Paragraph(_safe_text(self.created_at), self.styles["MetaVal"]),
            ],
            [
                Paragraph("<b>Operational Domain:</b>", self.styles["MetaKey"]),
                Paragraph(_safe_text(self.domain), self.styles["MetaVal"]),
                Paragraph("<b>Evaluation Status:</b>", self.styles["MetaKey"]),
                Paragraph(
                    f"<font color='{self._overall_status_color}'><b>{_safe_text(self._overall_status_label)}</b></font>",
                    self.styles["MetaVal"],
                ),
            ],
            [
                Paragraph("<b>Reference Data:</b>", self.styles["MetaKey"]),
                Paragraph(f"{real_fn} ({r_rows_str})", self.styles["MetaVal"]),
                Paragraph("<b>Synthetic Data:</b>", self.styles["MetaKey"]),
                Paragraph(f"{synth_fn} ({s_rows_str})", self.styles["MetaVal"]),
            ],
            [
                Paragraph("<b>Statistical Spec:</b>", self.styles["MetaKey"]),
                Paragraph(spec_str, self.styles["MetaVal"]),
                Paragraph("<b>Evaluation Seed:</b>", self.styles["MetaKey"]),
                Paragraph(seed_str, self.styles["MetaVal"]),
            ],
        ]

        meta_table = Table(meta_data, colWidths=[95, 175, 95, 139])
        meta_table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), self.c_bg_subtle),
                ("BOX", (0, 0), (-1, -1), 0.5, self.c_border),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, self.c_border),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ])
        )
        elements.append(meta_table)
        return elements

    # =========================================================================
    # Section 2: Executive Summary
    # =========================================================================
    def _build_executive_summary(self) -> List[Any]:
        elements: List[Any] = []
        elements.append(Paragraph("1. Executive Summary", self.styles["SectionHeading"]))

        sentences: List[str] = []

        # Module 1 sentence (GFI-F1: never equate GFI >= 80 with absence of defects or % authenticity)
        if self._m1["available"] and self._m1["gfi_score_100"] is not None:
            gfi_s = f"{self._m1['gfi_score_100']:.1f} / 100"
            if self._m1["gfi_score_100"] >= 80.0 and self._m1["has_critical_defects"]:
                qual = (
                    "high mean score, <b>but critical single-column, relationship, missingness, or integrity defects "
                    "were detected separately</b> (not % authenticity)"
                )
            elif self._m1["gfi_score_100"] >= 80.0:
                qual = "high mean similarity across evaluated columns (aggregate average only; not % authenticity)"
            elif self._m1["gfi_score_100"] >= 60.0:
                qual = "moderate aggregate mean similarity (not % authenticity)"
            else:
                qual = "low aggregate fidelity indicating substantial macro drift"
            pw_note = " (partially weighted due to unavailable sub-metrics)" if self._m1["is_partially_weighted"] else ""
            miss_note = (
                f" Max missing-value rate shift: <b>{self._m1['max_missing_rate_diff']*100:.1f}%</b> "
                f"(excluded from GFI composite)."
                if self._m1["max_missing_rate_diff"] is not None and self._m1["max_missing_rate_diff"] >= 0.05
                else ""
            )
            sentences.append(
                f"<b>Global Statistical Fidelity (Module 1):</b> Global Fidelity Index (GFI) = <b>{gfi_s}</b>{pw_note}, "
                f"reflecting {qual}.{miss_note}"
            )
        elif self._m1["available"]:
            sentences.append(
                "<b>Global Statistical Fidelity (Module 1):</b> Partial distribution metrics are available, "
                "but the composite GFI score is not available."
            )
        else:
            sentences.append(
                "<b>Global Statistical Fidelity (Module 1):</b> Not computed for this session."
            )

        # Module 2 & 3 sentence
        if self._m23["available"]:
            parts: List[str] = []
            if self._m23["total_candidates"] is not None:
                parts.append(f"<b>{self._m23['total_candidates']:,}</b> candidate subgroups mined")
            if self._m23["n_missing"] is not None:
                parts.append(f"<b>{self._m23['n_missing']:,}</b> confirmed missing")
            if self._m23["n_under"] is not None:
                parts.append(f"<b>{self._m23['n_under']:,}</b> confirmed underrepresented")
            if self._m23["n_over"] is not None:
                parts.append(f"<b>{self._m23['n_over']:,}</b> confirmed overrepresented")
            if self._m23["n_div"] is not None:
                parts.append(f"<b>{self._m23['n_div']:,}</b> confirmed divergent")
            if self._m23["n_equiv"] is not None:
                parts.append(f"<b>{self._m23['n_equiv']:,}</b> confirmed equivalent")
            body = ", ".join(parts) if parts else "subgroup evaluation records are present without summary totals"
            eq_delta = self.config.get("equivalence_delta")
            margin_note = f" (±{float(eq_delta):.3f} TOST margin)" if _is_number(eq_delta) else ""
            sentences.append(
                f"<b>Local Reality Coverage &amp; Authenticity Gaps (Modules 2–3):</b> {body}{margin_note}."
            )
        else:
            sentences.append(
                "<b>Local Reality Coverage &amp; Authenticity Gaps (Modules 2–3):</b> Not computed for this session."
            )

        # Module 4 sentence (single source of truth with Section 5!)
        if self._m4["state"] == "computed":
            f1_entry = self._m4["metrics"].get("macro_f1", {})
            gap = f1_entry.get("gap")
            tgt_name = self._m4.get("target_column")
            tgt_clause = f" for target '{xml_escape(str(tgt_name))}'" if tgt_name else ""
            if gap is not None:
                basis_lbl = " [size-matched]" if self._m4.get("schema_kind") == "authoritative_module4_size_matched" else ""
                sentences.append(
                    f"<b>Downstream Predictive Utility (Module 4):</b> Observed Macro F1 gap (TSTR − TRTR){tgt_clause}{basis_lbl} is "
                    f"<b>{gap:+.4f}</b> (TRTR={_fmt_num(f1_entry.get('trtr'))}, TSTR={_fmt_num(f1_entry.get('tstr'))}; single split, no overall CI)."
                )
            else:
                sentences.append(
                    "<b>Downstream Predictive Utility (Module 4):</b> Computed, but Macro F1 gap is not available."
                )
        elif self._m4["state"] in ("skipped", "ineligible", "error", "failed"):
            sentences.append(
                f"<b>Downstream Predictive Utility (Module 4):</b> {_safe_text(self._m4['state'].capitalize())} — "
                f"{_safe_text(self._m4['reason'])}"
            )
        else:
            sentences.append("<b>Downstream Predictive Utility (Module 4):</b> Not computed for this session.")

        # Provenance sentence
        ov = self._prov["overlap_count"]
        ov_str = f" (exact overlaps: {ov:,})" if ov is not None else ""
        sentences.append(
            f"<b>Provenance &amp; Leakage Status:</b> "
            f"<font color='{self._prov['color']}'><b>{_safe_text(self._prov['status_label'])}</b></font>{ov_str}."
        )

        # Card color tracks overall status honestly
        if self._overall_status_color == "#059669":
            bg_hex, border_color = "#f0fdf4", self.c_success
        elif self._overall_status_color == "#dc2626":
            bg_hex, border_color = "#fef2f2", self.c_danger
        else:
            bg_hex, border_color = "#fffbeb", self.c_warning

        t = Table([[Paragraph(" ".join(sentences), self.styles["CalloutText"])]], colWidths=[504])
        t.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg_hex)),
                ("BOX", (0, 0), (-1, -1), 1, border_color),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ])
        )
        elements.append(t)
        return elements

    # =========================================================================
    # Section 3: Module 1 — Global Statistical Fidelity
    # =========================================================================
    def _build_module1_section(self) -> List[Any]:
        elements: List[Any] = []
        elements.append(Paragraph("2. Module 1 — Global Statistical Fidelity", self.styles["SectionHeading"]))
        elements.append(
            Paragraph(
                "Evaluates macro distribution similarity across aligned columns. The Global Fidelity Index (GFI) is defined on "
                "a <b>0–100 scale</b>: <code>GFI = 100 × [1 − 0.4·W_norm − 0.3·TVD − 0.3·AssocErr]</code>, "
                "where <code>AssocErr = 0.5·CorrErr_F + 0.5·CatAssocErr</code> (numeric Frobenius normalized by "
                "<code>2·√valid_pairs</code> + mean |Δ Cramér's V| when both exist) "
                "(re-weighted proportionally if a component is unavailable).",
                self.styles["Body"],
            )
        )

        if not self._m1["available"]:
            elements.append(self._make_notice_box(
                "<b>Module 1 Status: Not computed.</b> No global statistical fidelity results are cached or present "
                "for this session. No fallback values are substituted.",
                bg_hex="#f8fafc",
                border_color=self.c_border,
            ))
            return elements

        gfi = self._m1["gfi_score_100"]
        tvd = self._m1["tvd_mean"]
        w_norm = self._m1["w_norm_mean"]
        corr_f = self._m1["corr_err_f"]

        def _interp_gfi(v: Optional[float]) -> str:
            if v is None:
                return "<font color='#64748b'>Not computed</font>"
            if v >= 80.0 and self._m1["has_critical_defects"]:
                return (
                    "<font color='#b45309'>High mean index, but critical defect(s) detected separately "
                    "(do not treat as overall pass)</font>"
                )
            if v >= 80.0:
                return (
                    "<font color='#059669'>High mean similarity across evaluated columns "
                    "(macro average only — not % authenticity)</font>"
                )
            if v >= 60.0:
                return "<font color='#b45309'>Moderate mean similarity (not % authenticity)</font>"
            return "<font color='#dc2626'>Low aggregate fidelity (substantial macro drift)</font>"

        def _interp_tvd(v: Optional[float]) -> str:
            if v is None:
                return "<font color='#64748b'>Not computed</font>"
            if v <= 0.05:
                return "<font color='#059669'>Low categorical marginal divergence</font>"
            if v <= 0.15:
                return "<font color='#b45309'>Moderate categorical marginal divergence</font>"
            return "<font color='#dc2626'>Large categorical marginal divergence</font>"

        def _interp_wnorm(v: Optional[float]) -> str:
            if v is None:
                return "<font color='#64748b'>Not computed</font>"
            if v <= 0.10:
                return "<font color='#059669'>Low normalized numerical shift</font>"
            if v <= 0.25:
                return "<font color='#b45309'>Moderate normalized numerical shift</font>"
            return "<font color='#dc2626'>Large normalized numerical shift</font>"

        def _interp_corr(v: Optional[float]) -> str:
            if v is None:
                return "<font color='#64748b'>Not computed</font>"
            if v <= 0.15:
                return "<font color='#059669'>Pairwise correlation structure largely preserved</font>"
            if v <= 0.30:
                return "<font color='#b45309'>Moderate correlation structure shift</font>"
            return "<font color='#dc2626'>Large correlation structure shift</font>"

        gfi_str = f"{gfi:.1f} / 100" if gfi is not None else "Not available"
        tvd_str = _fmt_num(tvd, ".4f", na="Not available")
        wnorm_str = _fmt_num(w_norm, ".4f", na="Not available")
        corr_str = _fmt_num(corr_f, ".4f", na="Not available")

        table_data = [
            [
                Paragraph("Fidelity Dimension / Metric", self.styles["TableHeader"]),
                Paragraph("Reference Band", self.styles["TableHeader"]),
                Paragraph("Observed Value", self.styles["TableHeader"]),
                Paragraph("Data-Driven Interpretation", self.styles["TableHeader"]),
            ],
            [
                Paragraph("<b>Global Fidelity Index (GFI, 0–100)</b>", self.styles["TableCellBold"]),
                Paragraph("&ge; 80.0 / 100", self.styles["TableCellNum"]),
                Paragraph(f"<b>{gfi_str}</b>", self.styles["TableCellNum"]),
                Paragraph(_interp_gfi(gfi), self.styles["TableCell"]),
            ],
            [
                Paragraph("Total Variation Distance (TVD Mean)", self.styles["TableCell"]),
                Paragraph("&le; 0.0500", self.styles["TableCellNum"]),
                Paragraph(tvd_str, self.styles["TableCellNum"]),
                Paragraph(_interp_tvd(tvd), self.styles["TableCell"]),
            ],
            [
                Paragraph("Normalized Wasserstein-1 Mean (W_norm)", self.styles["TableCell"]),
                Paragraph("&le; 0.1000", self.styles["TableCellNum"]),
                Paragraph(wnorm_str, self.styles["TableCellNum"]),
                Paragraph(_interp_wnorm(w_norm), self.styles["TableCell"]),
            ],
            [
                Paragraph("Association Gap (AssocErr: CorrErr_F + Cramér's V)", self.styles["TableCell"]),
                Paragraph("&le; 0.1500", self.styles["TableCellNum"]),
                Paragraph(corr_str, self.styles["TableCellNum"]),
                Paragraph(_interp_corr(corr_f), self.styles["TableCell"]),
            ],
            [
                Paragraph("Jensen-Shannon Divergence", self.styles["TableCell"]),
                Paragraph("—", self.styles["TableCellNum"]),
                Paragraph("Not computed", self.styles["TableCellNum"]),
                Paragraph("<font color='#64748b'>Not implemented in upstream Module 1 pipeline</font>", self.styles["TableCell"]),
            ],
            [
                Paragraph("Max Missing-Value Rate Shift", self.styles["TableCell"]),
                Paragraph("&lt; 5.0% (outside GFI)", self.styles["TableCellNum"]),
                Paragraph(
                    f"{self._m1['max_missing_rate_diff']*100:.1f}%"
                    if self._m1["max_missing_rate_diff"] is not None
                    else "Not available",
                    self.styles["TableCellNum"],
                ),
                Paragraph(
                    "<font color='#dc2626'>Material missingness shift (excluded from GFI composite)</font>"
                    if (self._m1["max_missing_rate_diff"] is not None and self._m1["max_missing_rate_diff"] >= 0.05)
                    else (
                        "<font color='#059669'>No material missingness shift (excluded from GFI composite)</font>"
                        if self._m1["max_missing_rate_diff"] is not None
                        else "<font color='#64748b'>Not computed (missingness is excluded from GFI composite)</font>"
                    ),
                    self.styles["TableCell"],
                ),
            ],
        ]

        t = Table(table_data, colWidths=[168, 72, 82, 182], repeatRows=1)
        t.setStyle(self._standard_table_style(pad_v=4, pad_h=6))
        elements.append(t)

        # Explicit GFI interpretation & critical-defect disclosure (GFI-F1)
        elements.append(Spacer(1, 4))
        elements.append(Paragraph(
            "<i>Note: GFI is a sample-size-dependent mean index (not '% authenticity') and excludes missing-value shifts, "
            "domain integrity violations, and localized subgroup absence. Do not compare GFI across unequal sample sizes.</i>",
            self.styles["BodyMuted"],
        ))

        if self._m1["has_critical_defects"]:
            crit_bits: List[str] = []
            cd = self._m1["critical_defects"]
            if cd.get("severe_numerical_shifts"):
                top_n = cd["severe_numerical_shifts"][0]
                crit_bits.append(
                    f"{len(cd['severe_numerical_shifts'])} numeric column(s) with W_norm &ge; 0.50 "
                    f"(worst: {_safe_text(top_n['column'])}, {top_n['normalized_wasserstein_distance']:.3f})"
                )
            elif self._m1["max_w_norm"] is not None and self._m1["max_w_norm"] >= 0.50:
                crit_bits.append(f"max W_norm = {self._m1['max_w_norm']:.3f} (&ge; 0.50)")
            if cd.get("severe_categorical_shifts"):
                top_c = cd["severe_categorical_shifts"][0]
                crit_bits.append(
                    f"{len(cd['severe_categorical_shifts'])} categorical column(s) with TVD &ge; 0.20 or dropped levels "
                    f"(worst: {_safe_text(top_c['column'])}, TVD={top_c['tvd']:.3f})"
                )
            elif self._m1["max_tvd"] is not None and self._m1["max_tvd"] >= 0.20:
                crit_bits.append(f"max TVD = {self._m1['max_tvd']:.3f} (&ge; 0.20)")
            if cd.get("severe_relationship_shifts"):
                top_r = cd["severe_relationship_shifts"][0]
                crit_bits.append(
                    f"{len(cd['severe_relationship_shifts'])} relationship pair(s) with |&Delta;| &ge; 0.30 "
                    f"(worst: {_safe_text(top_r['pair'])}, {top_r['absolute_difference']:.3f})"
                )
            elif self._m1["max_assoc_diff"] is not None and self._m1["max_assoc_diff"] >= 0.30:
                crit_bits.append(f"max association shift = {self._m1['max_assoc_diff']:.3f} (&ge; 0.30)")
            if self._m1["max_missing_rate_diff"] is not None and self._m1["max_missing_rate_diff"] >= 0.05:
                crit_bits.append(
                    f"max missing-value rate shift = {self._m1['max_missing_rate_diff']*100:.1f}% (excluded from GFI)"
                )
            if self._m1["integ_viols"] is not None and self._m1["integ_viols"] > 0:
                aff_s = f" affecting {self._m1['integ_affected']:,} rows" if self._m1["integ_affected"] is not None else ""
                crit_bits.append(f"{self._m1['integ_viols']:,} synthetic domain integrity rule violation(s){aff_s}")
            elements.append(Spacer(1, 4))
            elements.append(self._make_notice_box(
                "<b>Critical Defect Warning (Independent of Mean GFI):</b> "
                + "; ".join(crit_bits)
                + ". Composite GFI averages across all columns and cannot guarantee absence of severe defects.",
                bg_hex="#fffbeb",
                border_color=self.c_warning,
            ))

        # Separate non-critical informational notices for rare-category omissions and reference-data anomalies (S3A-D2, S3A-C2)
        cd = self._m1["critical_defects"]
        info_notes: List[str] = []
        if cd.get("rare_category_omissions"):
            info_notes.append(
                f"{len(cd['rare_category_omissions'])} column(s) had rare-category omissions "
                f"(&lt;1% reference prevalence; tracked separately from major category drops)"
            )
        if self._m1.get("real_integ_viols", 0) > 0:
            info_notes.append(
                f"{self._m1['real_integ_viols']:,} rule(s) flagged anomalies in the <b>reference (real)</b> dataset "
                f"(tracked separately from synthetic-data violations)"
            )
        if info_notes:
            elements.append(Spacer(1, 3))
            elements.append(Paragraph(
                "<i>Data-quality note: " + "; ".join(info_notes) + ".</i>",
                self.styles["BodyMuted"],
            ))

        if self._m1["is_partially_weighted"]:
            elements.append(Spacer(1, 4))
            elements.append(Paragraph(
                "<i>Note: GFI was re-weighted over a subset of components because one or more sub-metrics were unavailable.</i>",
                self.styles["BodyMuted"],
            ))
        return elements

    # =========================================================================
    # Section 4: Module 2 — Local Reality Coverage
    # =========================================================================
    def _build_module2_section(self) -> List[Any]:
        elements: List[Any] = []
        elements.append(Paragraph("3. Module 2 — Local Reality Coverage &amp; Subgroup Mining", self.styles["SectionHeading"]))
        elements.append(
            Paragraph(
                "Screens 1D and 2D conditional subspaces for localized absence, underrepresentation, overrepresentation, "
                "and divergence. Descriptive support counts and relative representation ratio (RR) are shown separately "
                "from the formal inferential classification produced by Modules 2–3.",
                self.styles["Body"],
            )
        )

        if not self._m23["available"]:
            elements.append(self._make_notice_box(
                "<b>Module 2 Status: Not computed.</b> No local reality coverage report or subgroup results are available "
                "for this session. No example subgroups are substituted.",
                bg_hex="#f8fafc",
                border_color=self.c_border,
            ))
            return elements

        # Explicit discovery / confirmation status disclosure
        eval_mode = self._m23.get("evaluation_mode")
        if eval_mode == "split_discovery_confirmation":
            d_n = _fmt_int(self._m23.get("discovery_row_count"))
            c_n = _fmt_int(self._m23.get("confirmation_row_count"))
            elements.append(Paragraph(
                f"<font color='#059669'><b>Inference Mode:</b></font> Split discovery/confirmation "
                f"(discovery n={d_n}, disjoint confirmation n={c_n}).",
                self.styles["BodyMuted"],
            ))
        elif eval_mode == "exploratory_in_sample":
            elements.append(Paragraph(
                "<font color='#b45309'><b>Inference Mode: Exploratory / In-Sample Only</b></font> — "
                "insufficient real rows for a disjoint discovery/confirmation split; p-values are post-selection descriptive indicators.",
                self.styles["BodyMuted"],
            ))

        # High-level mining counts
        count_line = (
            f"<b>Candidates mined:</b> {_fmt_int(self._m23['total_candidates'])} &nbsp;|&nbsp; "
            f"<b>Evaluated:</b> {_fmt_int(self._m23['evaluated_count'])} &nbsp;|&nbsp; "
            f"<b>Inferential tier:</b> {_fmt_int(self._m23['inferential_count'])} &nbsp;|&nbsp; "
            f"<b>Descriptive tier:</b> {_fmt_int(self._m23['descriptive_count'])} &nbsp;|&nbsp; "
            f"<b>Unsupported tier:</b> {_fmt_int(self._m23['unsupported_count'])}"
        )
        elements.append(Paragraph(count_line, self.styles["BodyMuted"]))

        for w in self._m23["warnings"]:
            elements.append(Paragraph(f"<font color='#b45309'><b>Warning:</b> {_safe_text(w)}</font>", self.styles["BodyMuted"]))

        # Full classification summary counts if available
        summary_tbl = self._m23["summary_table"]
        if summary_tbl:
            sum_rows: List[List[Any]] = [
                [
                    Paragraph("Classification Taxonomy", self.styles["TableHeader"]),
                    Paragraph("Count", self.styles["TableHeader"]),
                    Paragraph("Classification Taxonomy", self.styles["TableHeader"]),
                    Paragraph("Count", self.styles["TableHeader"]),
                ]
            ]
            items = [(label, summary_tbl.get(k)) for k, label in _SUMMARY_TABLE_LABELS if _is_number(summary_tbl.get(k))]
            for i in range(0, len(items), 2):
                left_label, left_val = items[i]
                if i + 1 < len(items):
                    right_label, right_val = items[i + 1]
                else:
                    right_label, right_val = ("", None)
                sum_rows.append([
                    Paragraph(_safe_text(left_label), self.styles["TableCell"]),
                    Paragraph(_fmt_int(left_val), self.styles["TableCellNum"]),
                    Paragraph(_safe_text(right_label), self.styles["TableCell"]),
                    Paragraph(_fmt_int(right_val) if right_label else "", self.styles["TableCellNum"]),
                ])
            if len(sum_rows) > 1:
                st = Table(sum_rows, colWidths=[192, 60, 192, 60], repeatRows=1)
                st.setStyle(self._standard_table_style(pad_v=2.5, pad_h=5))
                elements.append(st)
                elements.append(Spacer(1, 6))

        subgroups = self._m23["subgroups_sorted"]
        if not subgroups:
            elements.append(self._make_notice_box(
                "No individual subgroup evaluation rows are available for this session.",
                bg_hex="#f8fafc",
                border_color=self.c_border,
            ))
            return elements

        shown = subgroups[: self.MAX_SUBGROUP_ROWS]
        omitted = len(subgroups) - len(shown)

        table_data = [
            [
                Paragraph("Subgroup Definition", self.styles["TableHeader"]),
                Paragraph("Support Tier", self.styles["TableHeader"]),
                Paragraph("Ref n", self.styles["TableHeader"]),
                Paragraph("Synth n", self.styles["TableHeader"]),
                Paragraph("RR (Desc.)", self.styles["TableHeader"]),
                Paragraph("Formal Status", self.styles["TableHeader"]),
            ]
        ]

        for sg in shown:
            if sg["rr"] is not None:
                rr_str = f"{sg['rr']:.3f}"
            elif sg["reference_count"] == 0:
                rr_str = "Undef. (ref=0)"
            elif sg["synthetic_count"] == 0:
                rr_str = "Undef. (syn=0)"
            else:
                rr_str = "Not avail."

            table_data.append([
                Paragraph(f"<code>{_safe_text(sg['description'])}</code>", self.styles["TableCellCode"]),
                Paragraph(_safe_text(sg["tier_display"]), self.styles["TableCell"]),
                Paragraph(_fmt_int(sg["reference_count"]), self.styles["TableCellNum"]),
                Paragraph(_fmt_int(sg["synthetic_count"]), self.styles["TableCellNum"]),
                Paragraph(rr_str, self.styles["TableCellNum"]),
                Paragraph(
                    f"<font color='{sg['status_color']}'><b>{_safe_text(sg['status_label'])}</b></font>",
                    self.styles["TableCell"],
                ),
            ])

        t = Table(table_data, colWidths=[168, 66, 44, 46, 68, 112], repeatRows=1)
        t.setStyle(self._standard_table_style(pad_v=3.5, pad_h=4.5))
        elements.append(t)

        if omitted > 0:
            elements.append(Spacer(1, 3))
            elements.append(Paragraph(
                f"<i>Showing {len(shown)} of {len(subgroups):,} evaluated subgroups "
                f"({omitted:,} omitted from this detail table; sorted by inferential confirmation priority, "
                f"BH-adjusted gap p-value, and |Δ prevalence|). Full counts are shown in the summary table above.</i>",
                self.styles["BodyMuted"],
            ))
        return elements

    # =========================================================================
    # Section 5: Module 3 — Authenticity Gap Quantification
    # =========================================================================
    def _build_module3_section(self) -> List[Any]:
        elements: List[Any] = []
        elements.append(Paragraph("4. Module 3 — Authenticity Gap Quantification &amp; TOST", self.styles["SectionHeading"]))
        eq_delta = self.config.get("equivalence_delta")
        margin_txt = f"[&minus;{float(eq_delta):.3f}, +{float(eq_delta):.3f}]" if _is_number(eq_delta) else "configured &plusmn;&delta; (margin not recorded)"
        elements.append(
            Paragraph(
                f"Reports prevalence differences (&Delta; = p_synth &minus; p_ref), 95% Newcombe hybrid score confidence "
                f"intervals for independent proportions, Benjamini-Hochberg False Discovery Rate (FDR) adjusted p-values, "
                f"and Two One-Sided Tests (TOST) equivalence bounds {margin_txt}.",
                self.styles["Body"],
            )
        )

        subgroups = self._m23["subgroups_sorted"]
        if not subgroups:
            elements.append(self._make_notice_box(
                "<b>Module 3 Status: Not available.</b> No subgroup inferential statistics are available "
                "for this session. No fallback p-values, CIs, or example findings are substituted.",
                bg_hex="#f8fafc",
                border_color=self.c_border,
            ))
            return elements

        shown = subgroups[: self.MAX_SUBGROUP_ROWS]
        omitted = len(subgroups) - len(shown)

        table_data = [
            [
                Paragraph("Evaluated Subgroup", self.styles["TableHeader"]),
                Paragraph("&Delta; Prev.", self.styles["TableHeader"]),
                Paragraph("95% Newcombe CI", self.styles["TableHeader"]),
                Paragraph("Gap Adj P (BH)", self.styles["TableHeader"]),
                Paragraph("TOST Adj P (BH)", self.styles["TableHeader"]),
                Paragraph("Formal Status", self.styles["TableHeader"]),
            ]
        ]

        for sg in shown:
            diff_str = f"{sg['absolute_difference']:+.4f}" if sg["absolute_difference"] is not None else "Not avail."
            ci_str = (
                f"[{sg['ci_95'][0]:.3f}, {sg['ci_95'][1]:.3f}]"
                if sg["ci_95"] is not None
                else "Not avail."
            )
            gap_p_str = f"{sg['gap_p_adj']:.2e}" if sg["gap_p_adj"] is not None else "N/A (not tested)"
            tost_p_str = f"{sg['tost_p_adj']:.2e}" if sg["tost_p_adj"] is not None else "N/A (not tested)"

            table_data.append([
                Paragraph(f"<code>{_safe_text(sg['description'])}</code>", self.styles["TableCellCode"]),
                Paragraph(diff_str, self.styles["TableCellNum"]),
                Paragraph(ci_str, self.styles["TableCellNum"]),
                Paragraph(gap_p_str, self.styles["TableCellNum"]),
                Paragraph(tost_p_str, self.styles["TableCellNum"]),
                Paragraph(
                    f"<font color='{sg['status_color']}'><b>{_safe_text(sg['status_label'])}</b></font>",
                    self.styles["TableCell"],
                ),
            ])

        t = Table(table_data, colWidths=[148, 48, 76, 62, 62, 108], repeatRows=1)
        t.setStyle(self._standard_table_style(pad_v=3.5, pad_h=4))
        elements.append(t)

        if omitted > 0:
            elements.append(Spacer(1, 3))
            elements.append(Paragraph(
                f"<i>Showing {len(shown)} of {len(subgroups):,} evaluated subgroups "
                f"({omitted:,} omitted; prioritized by inferential confirmation status, BH-adjusted gap p-value, "
                f"and |Δ prevalence|).</i>",
                self.styles["BodyMuted"],
            ))
        return elements

    # =========================================================================
    # Section 6: Module 4 — Downstream Utility (TSTR)
    # =========================================================================
    def _build_module4_section(self) -> List[Any]:
        elements: List[Any] = []
        elements.append(Paragraph("5. Module 4 — Downstream Predictive Utility (TSTR)", self.styles["SectionHeading"]))
        elements.append(
            Paragraph(
                "Reports downstream classification utility comparing Train-on-Synthetic, Test-on-Real (TSTR) against "
                "Train-on-Real, Test-on-Real (TRTR). Metric differences are computed from raw unrounded values before display formatting.",
                self.styles["Body"],
            )
        )

        if self._m4["state"] != "computed":
            label = self._m4["state"].replace("_", " ").capitalize()
            elements.append(self._make_notice_box(
                f"<b>Module 4 Status: {_safe_text(label)}.</b> {_safe_text(self._m4['reason'])} "
                "No fallback TRTR/TSTR metrics are substituted.",
                bg_hex="#f8fafc" if self._m4["state"] in ("unavailable", "skipped", "ineligible") else "#fef2f2",
                border_color=self.c_border if self._m4["state"] in ("unavailable", "skipped", "ineligible") else self.c_danger,
            ))
        else:
            table_data = [
                [
                    Paragraph("Evaluation Metric", self.styles["TableHeader"]),
                    Paragraph("TRTR Baseline", self.styles["TableHeader"]),
                    Paragraph("TSTR Synthetic", self.styles["TableHeader"]),
                    Paragraph("Difference (&Delta; TSTR &minus; TRTR)", self.styles["TableHeader"]),
                ]
            ]
            for key in ("balanced_accuracy", "macro_f1", "roc_auc", "pr_auc"):
                m = self._m4["metrics"][key]
                gap_str = f"{m['gap']:+.4f}" if m["gap"] is not None else "Not available"
                table_data.append([
                    Paragraph(f"<b>{_safe_text(m['label'])}</b>", self.styles["TableCellBold"]),
                    Paragraph(_fmt_num(m["trtr"]), self.styles["TableCellNum"]),
                    Paragraph(_fmt_num(m["tstr"]), self.styles["TableCellNum"]),
                    Paragraph(f"<b>{gap_str}</b>", self.styles["TableCellNum"]),
                ])

            t = Table(table_data, colWidths=[164, 110, 110, 120], repeatRows=1)
            t.setStyle(self._standard_table_style(pad_v=4, pad_h=6))
            elements.append(t)

            # Binary classification metrics & subgroup summary when authoritative Module4Evaluator output is present
            m4_res = self.utility_results.get("module4_result") if isinstance(self.utility_results.get("module4_result"), dict) else {}
            m4_real = m4_res.get("overall_real_metrics") if isinstance(m4_res.get("overall_real_metrics"), dict) else {}
            m4_synth = m4_res.get("overall_synthetic_metrics") if isinstance(m4_res.get("overall_synthetic_metrics"), dict) else {}
            if any(_is_number(m4_real.get(k)) or _is_number(m4_synth.get(k)) for k in ("precision", "recall", "f1", "accuracy")):
                elements.append(Spacer(1, 6))
                elements.append(Paragraph("Module 4 Binary Classification Metrics (Positive Class)", self.styles["SubSectionHeading"]))
                bin_rows = [[
                    Paragraph("Metric", self.styles["TableHeader"]),
                    Paragraph("TRTR Real", self.styles["TableHeader"]),
                    Paragraph("TSTR Synthetic", self.styles["TableHeader"]),
                    Paragraph("Gap (Real &minus; Synth)", self.styles["TableHeader"]),
                ]]
                for bk, bl in [("precision", "Precision"), ("recall", "Recall"), ("f1", "F1-Score"), ("accuracy", "Accuracy")]:
                    rv = m4_real.get(bk)
                    sv = m4_synth.get(bk)
                    gv = (float(rv) - float(sv)) if (_is_number(rv) and _is_number(sv)) else None
                    bin_rows.append([
                        Paragraph(bl, self.styles["TableCell"]),
                        Paragraph(_fmt_num(rv), self.styles["TableCellNum"]),
                        Paragraph(_fmt_num(sv), self.styles["TableCellNum"]),
                        Paragraph(f"{gv:+.4f}" if gv is not None else "Not available", self.styles["TableCellNum"]),
                    ])
                bt = Table(bin_rows, colWidths=[164, 110, 110, 120], repeatRows=1)
                bt.setStyle(self._standard_table_style(pad_v=3, pad_h=6))
                elements.append(bt)

            m4_sgs = m4_res.get("subgroup_results") if isinstance(m4_res.get("subgroup_results"), list) else []
            if m4_sgs:
                def _m4_sg_key(item: Any) -> Tuple[int, float, str]:
                    d = item if isinstance(item, dict) else {}
                    ev = 0 if d.get("status") == "evaluated" else 1
                    df1 = d.get("delta_f1")
                    mag = -abs(float(df1)) if _is_number(df1) else 0.0
                    return (ev, mag, str(d.get("subgroup_name") or ""))

                sorted_m4_sgs = sorted(m4_sgs, key=_m4_sg_key)
                shown_m4 = sorted_m4_sgs[: self.MAX_SUBGROUP_ROWS]
                omitted_m4 = len(sorted_m4_sgs) - len(shown_m4)
                elements.append(Spacer(1, 6))
                elements.append(Paragraph("Module 4 Subgroup Utility Summary (Delta = Real &minus; Synth)", self.styles["SubSectionHeading"]))
                sg_rows = [[
                    Paragraph("Subgroup", self.styles["TableHeader"]),
                    Paragraph("Test n", self.styles["TableHeader"]),
                    Paragraph("Real F1", self.styles["TableHeader"]),
                    Paragraph("Synth F1", self.styles["TableHeader"]),
                    Paragraph("&Delta; (Real&minus;Syn)", self.styles["TableHeader"]),
                    Paragraph("Evidence Status", self.styles["TableHeader"]),
                ]]
                for sg in shown_m4:
                    d = sg if isinstance(sg, dict) else {}
                    df1 = d.get("delta_f1")
                    sg_rows.append([
                        Paragraph(_safe_text(d.get("subgroup_name") or d.get("gap_id") or "Unnamed"), self.styles["TableCell"]),
                        Paragraph(_fmt_int(d.get("test_sample_count")), self.styles["TableCellNum"]),
                        Paragraph(_fmt_num(d.get("real_trained_f1"), na="—"), self.styles["TableCellNum"]),
                        Paragraph(_fmt_num(d.get("synthetic_trained_f1"), na="—"), self.styles["TableCellNum"]),
                        Paragraph(f"{float(df1):+.4f}" if _is_number(df1) else "—", self.styles["TableCellNum"]),
                        Paragraph(_safe_text(d.get("evidence_status") or d.get("status") or "Unavailable"), self.styles["TableCell"]),
                    ])
                sgt = Table(sg_rows, colWidths=[150, 44, 54, 54, 62, 140], repeatRows=1)
                sgt.setStyle(self._standard_table_style(pad_v=3, pad_h=4))
                elements.append(sgt)
                if omitted_m4 > 0:
                    elements.append(Spacer(1, 2))
                    elements.append(Paragraph(
                        f"<i>Showing {len(shown_m4)} of {len(sorted_m4_sgs)} Module 4 subgroups "
                        f"({omitted_m4} omitted; prioritized by evaluated status and |Δ F1|).</i>",
                        self.styles["BodyMuted"],
                    ))

            if self._m4["protocol_notes"]:
                elements.append(Spacer(1, 4))
                for note in self._m4["protocol_notes"]:
                    elements.append(Paragraph(f"<i>Protocol note: {_safe_text(note)}</i>", self.styles["BodyMuted"]))

        # Provenance Callout (always honest about unverified / missing / failed states)
        ov = self._prov["overlap_count"]
        ov_phrase = f"Exact record overlaps: <b>{ov:,}</b>. " if ov is not None else "Exact record overlap count: <b>Not recorded</b>. "
        prov_html = (
            f"<b>Provenance &amp; Leakage Audit:</b> "
            f"<font color='{self._prov['color']}'><b>{_safe_text(self._prov['status_label'])}</b></font>. "
            f"{ov_phrase}{_safe_text(self._prov['details'])} "
            f"<i>{_safe_text(self._prov['limitation'])}</i>"
        )
        if self._prov["state"] == "passed":
            p_bg, p_border = "#f0fdf4", self.c_success
        elif self._prov["state"] == "failed":
            p_bg, p_border = "#fef2f2", self.c_danger
        elif self._prov["state"] == "review_required":
            p_bg, p_border = "#fffbeb", self.c_warning
        else:
            p_bg, p_border = "#f8fafc", self.c_border

        elements.append(Spacer(1, 5))
        elements.append(self._make_notice_box(prov_html, bg_hex=p_bg, border_color=p_border))
        return elements

    # =========================================================================
    # Section 7: Final Interpretation & Deployment Guidance
    # =========================================================================
    def _build_interpretation_section(self) -> List[Any]:
        elements: List[Any] = []
        elements.append(Paragraph("6. Final Synthesis &amp; Deployment Interpretation", self.styles["SectionHeading"]))

        points: List[str] = []
        if not self._m1["available"] and not self._m23["available"] and self._m4["state"] != "computed":
            points.append(
                "No completed evaluation modules are present in this session. "
                "<b>No deployment conclusion or fidelity claim can be made.</b>"
            )
            bg_hex, border_color = "#fef2f2", self.c_danger
        else:
            # Module 1 observation (GFI-F1: never equate GFI >= 80 with absence of severe defects)
            if self._m1["available"] and self._m1["gfi_score_100"] is not None:
                gfi = self._m1["gfi_score_100"]
                if gfi >= 80.0 and self._m1["has_critical_defects"]:
                    points.append(
                        f"Aggregate mean GFI is {gfi:.1f} / 100 (not % authenticity), <b>but critical single-column, "
                        f"relationship, missingness, or domain-integrity defects were detected separately</b>; "
                        f"do not treat the composite score as an overall pass."
                    )
                elif gfi >= 80.0:
                    points.append(
                        f"Aggregate mean GFI is {gfi:.1f} / 100 (macro average across evaluated columns; not % authenticity). "
                        f"Check localized subgroups and downstream utility separately."
                    )
                elif gfi >= 60.0:
                    points.append(f"Aggregate mean GFI is {gfi:.1f} / 100 (moderate macro drift); review marginal shifts before broad use.")
                else:
                    points.append(f"Aggregate mean GFI is {gfi:.1f} / 100 (low aggregate fidelity); substantial macro distributional drift is present.")
            else:
                points.append("Global fidelity (Module 1) was not computed, so macro distributional preservation is unassessed.")

            # Module 2/3 observation
            n_miss = self._m23["n_missing"]
            n_under = self._m23["n_under"]
            n_div = self._m23["n_div"]
            n_over = self._m23["n_over"]
            if self._m23["available"]:
                confirmed_defects = sum(x for x in (n_miss, n_under, n_div, n_over) if x is not None)
                if confirmed_defects > 0:
                    detail_bits = []
                    if n_miss:
                        detail_bits.append(f"{n_miss:,} missing")
                    if n_under:
                        detail_bits.append(f"{n_under:,} underrepresented")
                    if n_over:
                        detail_bits.append(f"{n_over:,} overrepresented")
                    if n_div:
                        detail_bits.append(f"{n_div:,} divergent")
                    points.append(
                        f"Local subgroup screening detected statistically confirmed representation defects "
                        f"({', '.join(detail_bits)}). Avoid relying on this dataset as the sole training source for "
                        f"affected subpopulations without targeted remediation and validation."
                    )
                elif any(x is not None for x in (n_miss, n_under, n_div, n_over)):
                    indet_note = (
                        f" Note: {self._m23['n_indeterminate']:,} subgroup(s) remain indeterminate due to limited evidence."
                        if self._m23["n_indeterminate"]
                        else ""
                    )
                    points.append(
                        f"No statistically confirmed missing, underrepresented, overrepresented, or divergent subgroups "
                        f"were identified among evaluated candidates.{indet_note}"
                    )
                else:
                    points.append("Subgroup evaluation rows are present, but taxonomy summary counts were not recorded.")
            else:
                points.append("Local reality coverage (Modules 2–3) was not computed, so localized subgroup defects are unassessed.")

            # Module 4 / Provenance caveat
            if self._m4["state"] == "computed":
                f1_gap = self._m4["metrics"].get("macro_f1", {}).get("gap")
                if f1_gap is not None and f1_gap < -0.05:
                    points.append(f"Downstream Macro F1 shows a notable negative gap ({f1_gap:+.4f}, TSTR − TRTR); investigate utility loss and sample-size differences.")
                elif f1_gap is not None:
                    points.append(f"Downstream Macro F1 gap is {f1_gap:+.4f} (TSTR − TRTR).")
            else:
                points.append(f"Downstream predictive utility (Module 4) is {self._m4['state']}.")

            if self._prov["state"] == "failed":
                points.append("<b>Leakage / overlap risk was flagged</b> by provenance checking; treat downstream utility results as potentially contaminated.")
            elif self._prov["state"] != "passed":
                points.append("Generator-to-test provenance is unverified; downstream utility results must be interpreted cautiously.")

            has_red = (
                self._prov["state"] == "failed"
                or (self._m1["gfi_score_100"] is not None and self._m1["gfi_score_100"] < 60.0)
                or self._m4["state"] in ("error", "failed")
            )
            has_amber = (
                not self._m1["available"]
                or self._m1["has_critical_defects"]
                or not self._m23["available"]
                or self._m4["state"] != "computed"
                or self._prov["state"] != "passed"
                or bool(n_miss)
                or bool(n_under)
                or bool(n_div)
                or bool(n_over)
            )
            if has_red:
                bg_hex, border_color = "#fef2f2", self.c_danger
            elif has_amber:
                bg_hex, border_color = "#fffbeb", self.c_warning
            else:
                bg_hex, border_color = "#f0fdf4", self.c_success

        advisory_html = "<b>Deployment Advisory:</b> " + " ".join(points)
        elements.append(self._make_notice_box(advisory_html, bg_hex=bg_hex, border_color=border_color))
        return elements

    # =========================================================================
    # Section 8: Methodology, Boundaries & Limitations
    # =========================================================================
    def _build_methodology_section(self) -> List[Any]:
        elements: List[Any] = []
        elements.append(Paragraph("7. Methodology Reference &amp; Analytical Boundaries", self.styles["SectionHeading"]))
        elements.append(
            Paragraph(
                "Statistical definitions follow <code>docs/methodology.md</code> and "
                "<code>docs/metric_definitions.md</code>:",
                self.styles["Body"],
            )
        )

        eq_delta = self.config.get("equivalence_delta")
        delta_desc = f"&delta; = {float(eq_delta):.3f}" if _is_number(eq_delta) else "configured &delta; (not recorded in this session)"

        bullets = [
            f"<b>Two One-Sided Tests (TOST):</b> Symmetrical equivalence bounds [&minus;&delta;, +&delta;] with {delta_desc}.",
            "<b>Uncertainty Estimation:</b> 95% Newcombe hybrid score confidence intervals for <b>independent</b> proportions (Wilson score bounds combined across reference and synthetic samples).",
            "<b>Multiple Testing Correction:</b> Benjamini-Hochberg procedure controlling the expected <b>False Discovery Rate (FDR)</b> at q = 0.05 (distinct from family-wise error rate control).",
            "<b>Global Fidelity Index (GFI):</b> Defined on [0, 100] as 100 × [1 − 0.4·W_norm − 0.3·TVD − 0.3·AssocErr], where W_norm = min(1, W₁/std_real), TVD is mean categorical total variation distance, and AssocErr blends normalized Pearson Frobenius gap (÷ 2·√valid_pairs) with mean |Δ Cramér's V|. High GFI does not rule out localized subgroup omissions.",
            "<b>Relative Representation Ratio (RR):</b> Descriptive multiplicative ratio (p_synth / p_ref); undefined when either reference or synthetic count is zero. Never substituted for formal hypothesis testing.",
            "<b>Limitations:</b> Zero exact record overlap does not prove formal differential privacy or rule out non-exact generator leakage; absence of statistical rejection (indeterminate evidence) does not confirm equivalence.",
        ]

        list_items = [ListItem(Paragraph(b, self.styles["BodyMuted"])) for b in bullets]
        elements.append(ListFlowable(list_items, bulletType="bullet", start="square", leftIndent=14, spaceAfter=4))
        return elements

    # =========================================================================
    # Helpers
    # =========================================================================
    def _make_notice_box(self, html: str, bg_hex: str, border_color: Any) -> Table:
        t = Table([[Paragraph(html, self.styles["CalloutText"])]], colWidths=[504])
        t.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg_hex)),
                ("BOX", (0, 0), (-1, -1), 0.8, border_color),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ])
        )
        return t

    def _standard_table_style(self, pad_v: float = 4, pad_h: float = 5) -> TableStyle:
        return TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), self.c_primary),
            ("BOX", (0, 0), (-1, -1), 0.5, self.c_border),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, self.c_border),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, self.c_bg_subtle]),
            ("TOPPADDING", (0, 0), (-1, -1), pad_v),
            ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
            ("LEFTPADDING", (0, 0), (-1, -1), pad_h),
            ("RIGHTPADDING", (0, 0), (-1, -1), pad_h),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("NOSPLIT", (0, 0), (-1, 1)),
        ])


def generate_audit_pdf(session_data: Dict[str, Any]) -> io.BytesIO:
    """Public entry point to generate an evidence-based PDF audit report."""
    generator = AuthentiCheckPdfGenerator(session_data)
    return generator.build_pdf()

"""
Central Audit Report aggregator for AuthentiCheck (AVISHKAR).
Maintains structured findings across all analysis modules:
  - Module 1: Global Fidelity
  - Module 2: Local Reality Coverage
  - Module 3: Authenticity Gap Explanation
  - Module 4: Edge-Case Downstream Impact
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from authenticity_gap.module4.contracts import Module4EvaluationResult
from authenticity_gap.module4.adapter import adapt_module4_to_central_report


class CentralAuditReport:
    """
    Central repository for comprehensive authenticity and downstream audit results.
    """

    def __init__(
        self,
        dataset_name: str = "Demo Dataset",
        is_demonstration_dataset: bool = True,
        demonstration_label: str = "DEMONSTRATION DATA — NOT A FINALIZED PROJECT DATASET"
    ):
        self.dataset_name = dataset_name
        self.is_demonstration_dataset = is_demonstration_dataset
        self.demonstration_label = demonstration_label
        self.created_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.module_results: Dict[str, Any] = {}

    def register_module_result(self, module_key: str, result_dict: Dict[str, Any]) -> None:
        """Register generic module evaluation dictionary."""
        self.module_results[module_key] = result_dict

    def register_module4_result(self, result: Module4EvaluationResult) -> None:
        """Register typed Module 4 evaluation outcome via adapter."""
        adapted = adapt_module4_to_central_report(result)
        self.module_results["module_4_downstream_impact"] = adapted

    def get_overall_status(self) -> str:
        """Determine aggregated audit status across registered modules."""
        if not self.module_results:
            return "UNINITIALIZED"

        statuses = [m.get("status", "UNKNOWN") for m in self.module_results.values()]
        if any(s in ("FAILED", "ERROR") for s in statuses):
            return "FAILED"
        if any(s in ("PARTIAL_EVALUATION", "PARTIAL") for s in statuses):
            return "PARTIAL_EVALUATION"
        if any(s in ("SUCCESS_WITH_LIMITATIONS", "WARNING") for s in statuses):
            return "SUCCESS_WITH_LIMITATIONS"
        if all(s in ("SUCCESS", "COMPLETED", "PASSED") for s in statuses):
            return "COMPLETED"
        return "IN_PROGRESS"

    def to_dict(self) -> Dict[str, Any]:
        """Serialize full audit report to a structured dictionary."""
        return {
            "report_title": "AuthentiCheck Central Authenticity Audit Report",
            "dataset_name": self.dataset_name,
            "is_demonstration_dataset": self.is_demonstration_dataset,
            "demonstration_label": self.demonstration_label,
            "audit_timestamp": self.created_at,
            "overall_status": self.get_overall_status(),
            "modules": self.module_results
        }

    def export_json(self, filepath: Path) -> None:
        """Save audit report as pretty-printed JSON file."""
        filepath.parent.mkdir(parents=True, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)

    def generate_markdown(self) -> str:
        """Generate human-readable markdown version of the central report."""
        status = self.get_overall_status()
        m4 = self.module_results.get("module_4_downstream_impact")

        lines = [
            f"# AuthentiCheck — Central Authenticity Audit Report",
            f"**Audit Status:** `{status}`  ",
            f"**Dataset:** {self.dataset_name}  ",
            f"**Timestamp:** {self.created_at}  \n",
        ]

        if self.is_demonstration_dataset:
            lines.extend([
                "> [!IMPORTANT]",
                f"> **NOTICE:** {self.demonstration_label}",
                "> Results displayed in this report are produced from a temporary demonstration fixture.",
                "> Finalized project datasets for Modules 1–3 are preserved independently and not replaced.\n"
            ])

        if m4:
            summary = m4.get("summary", {})
            perf = m4.get("model_performance", {})
            findings = m4.get("edge_case_findings", [])
            prov = m4.get("provenance_check", {})
            real_perf = perf.get("real_trained") or {}
            synth_perf = perf.get("synthetic_trained") or {}

            rf1 = f"{real_perf.get('f1'):.4f}" if real_perf.get('f1') is not None else "Not available"
            sf1 = f"{synth_perf.get('f1'):.4f}" if synth_perf.get('f1') is not None else "Not available"
            df1_val = summary.get('overall_delta_f1')
            df1_pp_val = summary.get('overall_delta_f1_pp')
            overall_df1_str = f"+{df1_val:.4f} (+{df1_pp_val:.2f} percentage points)" if df1_val is not None and df1_val >= 0 else (
                f"{df1_val:.4f} ({df1_pp_val:.2f} percentage points)" if df1_val is not None else "Not available"
            )

            lines.extend([
                "## Module 4: Does Synthetic Data Affect Predictions? (Downstream Impact Evaluation)",
                f"- **Evaluation Status:** `{m4.get('status')}`",
                f"- **Type of Prediction Model:** `{perf.get('classifier_family')}`",
                f"- **Number of Records Used for Training:** Real = {perf.get('train_record_count_real')}, Synthetic = {perf.get('train_record_count_synthetic')}",
                f"- **Real Records Kept Aside for Testing:** {perf.get('test_record_count_held_out')}",
                f"- **Specific Groups Evaluated:** {summary.get('edge_cases_assessed')}",
                f"- **Groups where Real-Trained Model Scored Higher:** {summary.get('groups_real_higher', summary.get('notable_f1_degradation_count', 0))}",
                f"- **Groups where Synthetic-Trained Model Scored Higher:** {summary.get('groups_synthetic_higher', 0)}",
                f"- **Groups with Too Few Records for Reliable Conclusion:** {summary.get('insufficient_evidence_count')}",
                f"- **Overall Prediction-Quality Score (F1):** Real-Trained = `{rf1}`, Synthetic-Trained = `{sf1}`, Difference = **`{overall_df1_str}`**\n",
                "### Detailed Group-by-Group Findings",
                r"| # | Group of Records | Upstream Finding Link | Real F1 | Synth F1 | Difference (ΔF1) | Test Records (n) | Confusion Matrix (Real: TP/FP/FN vs Synth: TP/FP/FN) | Evidence Status |",
                "| :-: | :--- | :--- | :-: | :-: | :-: | :-: | :--- | :--- |"
            ])

            for idx, f in enumerate(findings, 1):
                rf1_sg = f"{f.get('real_trained_f1'):.4f}" if f.get('real_trained_f1') is not None else "Not available"
                sf1_sg = f"{f.get('synthetic_trained_f1'):.4f}" if f.get('synthetic_trained_f1') is not None else "Not available"
                delta_val = f.get('delta_f1')
                delta_pp = f.get('delta_f1_percentage_points')
                if delta_val is not None and delta_pp is not None:
                    sign = "+" if delta_val >= 0 else ""
                    df1_sg = f"**{sign}{delta_val:.4f} ({sign}{delta_pp:.2f} pp)**"
                else:
                    df1_sg = "Not available"

                upstream_desc = f.get('upstream_finding') or f.get('upstream_status') or "No linked coverage finding"
                cm_counts = f"Real: {f.get('real_tp', 0)}/{f.get('real_fp', 0)}/{f.get('real_fn', 0)} | Synth: {f.get('synth_tp', 0)}/{f.get('synth_fp', 0)}/{f.get('synth_fn', 0)}"

                lines.append(
                    f"| {idx} | **{f.get('subgroup_name')}** (`{f.get('gap_id')}`) | {upstream_desc} | {rf1_sg} | {sf1_sg} | {df1_sg} | {f.get('test_sample_count')} (pos: {f.get('positive_class_count')}) | `{cm_counts}` | {f.get('evidence_status')} |"
                )

            lines.append("\n### Data Origin & Reliability Audits")
            if prov:
                lines.append(f"- **Data Origin Status:** `{prov.get('status')}`")
                overlap_count = prov.get("exact_record_overlap_count")
                held_out_count = perf.get("test_record_count_held_out")
                if overlap_count is not None and held_out_count is not None and held_out_count > 0:
                    overlap_pct_str = f"{(overlap_count / held_out_count) * 100.0:.1f}% overlap"
                else:
                    overlap_pct_str = "overlap % unavailable"
                lines.append(
                    f"- **Identical Records Found:** {overlap_count} out of {held_out_count} test records ({overlap_pct_str})"
                )
                lines.append("- **Important Notice on Data Origin:** Zero identical records found does **not** prove the data generator was kept separate from the test data. Generative models can approximate patterns and distributions without emitting exact verbatim copies.")
                if prov.get('limitation_note'):
                    lines.append(f"- **Data Origin Limitation:** {prov.get('limitation_note')}")

            for key, chk in m4.get("reliability_checks", {}).items():
                lines.append(f"- **{chk.get('name')}:** `{chk.get('status')}` — {chk.get('details')}")

            sm = m4.get("size_matched_comparison")
            if sm:
                lines.append("\n### Controlled Sensitivity Analysis: Equal Training Records")
                lines.append(f"- **Methodology:** {sm.get('disclosure')}")
                lines.append(f"- **Matched Number of Training Records:** {sm.get('matched_training_size')} records each (Real vs Synthetic)")
                lines.append(f"- **Real-Trained Score ({sm.get('matched_training_size')} records):** `{sm.get('overall_real_f1'):.4f}`")
                lines.append(f"- **Synthetic-Trained Score ({sm.get('matched_training_size')} records):** `{sm.get('overall_synthetic_matched_f1'):.4f}`")
                delta_m_str = f"+{sm.get('overall_delta_f1'):.4f} (+{sm.get('overall_delta_f1_percentage_points'):.2f} percentage points)" if sm.get('overall_delta_f1') is not None and sm.get('overall_delta_f1') >= 0 else f"{sm.get('overall_delta_f1')} ({sm.get('overall_delta_f1_percentage_points')} pp)"
                lines.append(f"- **Controlled Difference (Real - Synth):** **`{delta_m_str}`**")
                lines.append(f"- **Sensitivity Interpretation:** Matching training sizes helps assess whether the observed difference is attributable simply to unequal training-set sizes. It does not prove statistical reliability, exclude generator leakage, or establish causality.")

            lines.append("\n### Plain-Language Summary of Limitations")
            for lim in m4.get("limitations", []):
                lines.append(f"- {lim}")

        return "\n".join(lines)

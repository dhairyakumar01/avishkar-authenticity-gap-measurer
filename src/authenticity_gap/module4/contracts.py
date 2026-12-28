"""
Data contracts, configuration specifications, and typed results for Module 4.
Revised with rigorous provenance distinctions, conservative metric validity,
and explicit sample and positive-class support tracking.
"""

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional, Union


class EvaluationStatus(str, Enum):
    """Execution status for the overall Module 4 evaluation."""
    SUCCESS = "SUCCESS"
    SUCCESS_WITH_LIMITATIONS = "SUCCESS_WITH_LIMITATIONS"
    PARTIAL_EVALUATION = "PARTIAL_EVALUATION"
    FAILED = "FAILED"


class SubgroupStatus(str, Enum):
    """
    Subgroup-level evaluation outcome status.
    Explicitly distinguishes valid calculation, low record support,
    invalid target/class support, or invalid subgroup definitions.
    """
    EVALUATED = "evaluated"
    INSUFFICIENT_TEST_SUPPORT = "insufficient_test_support"
    INVALID_TARGET_SUPPORT = "invalid_target_support"
    INVALID_SUBGROUP_DEFINITION = "invalid_subgroup_definition"
    EVALUATION_ERROR = "evaluation_error"


class ProvenanceStatus(str, Enum):
    """
    Rigorous status of synthetic data isolation from the held-out real test partition.
    - passed: Verified isolation evidence available, generator trained strictly on training split, zero exact overlaps.
    - review_required: Provenance unknown, incomplete, or cannot establish required isolation.
    - failed: Known test-set exposure, leakage violation, or exact record overlap detected.
    """
    PASSED = "passed"
    REVIEW_REQUIRED = "review_required"
    FAILED = "failed"


@dataclass
class SubgroupCondition:
    """Individual atomic condition on a dataset column."""
    field: str
    operator: str  # '==', '!=', '>', '>=', '<', '<=', 'in', 'not_in', 'between'
    value: Any

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SubgroupDefinition:
    """Machine-readable definition of an edge case identified upstream or independently."""
    gap_id: str
    name: str
    description: str
    conditions: List[SubgroupCondition] = field(default_factory=list)
    conjunction: str = "AND"
    raw_query: Optional[str] = None
    upstream_module: Optional[str] = None
    upstream_gap_id: Optional[str] = None
    upstream_finding: Optional[str] = None
    upstream_status: str = "Independently evaluated candidate subgroup"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gap_id": self.gap_id,
            "name": self.name,
            "description": self.description,
            "conditions": [c.to_dict() for c in self.conditions],
            "conjunction": self.conjunction,
            "raw_query": self.raw_query,
            "upstream_module": self.upstream_module,
            "upstream_gap_id": self.upstream_gap_id,
            "upstream_finding": self.upstream_finding,
            "upstream_status": self.upstream_status
        }


@dataclass
class EvaluationTaskConfig:
    """Explicit configuration for the predictive downstream evaluation."""
    target_column: str
    positive_label: Any = 1
    predictor_columns: Optional[List[str]] = None
    test_size: float = 0.2
    random_state: int = 42
    min_subgroup_support: int = 30  # Minimum record screening threshold
    min_positive_support: int = 5   # Minimum positive-class support threshold
    stratify: bool = True
    classifier_family: str = "RandomForest"
    classifier_params: Dict[str, Any] = field(default_factory=dict)
    subgroups: List[SubgroupDefinition] = field(default_factory=list)
    dataset_name: str = "Demo Dataset"
    is_demonstration_dataset: bool = True
    demonstration_label: str = "DEMONSTRATION DATA — NOT A FINALIZED PROJECT DATASET"
    provenance_metadata: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        res = asdict(self)
        res["subgroups"] = [s.to_dict() for s in self.subgroups]
        return res


@dataclass
class MetricScore:
    """Computed classification performance metrics for a specific dataset/subgroup."""
    precision: Optional[float]
    recall: Optional[float]
    f1: Optional[float]
    accuracy: Optional[float]
    tp: int
    fp: int
    fn: int
    tn: int
    support: int
    positive_support: int
    negative_support: int
    is_valid: bool = True
    validity_note: Optional[str] = None
    balanced_accuracy: Optional[float] = None
    macro_f1: Optional[float] = None
    roc_auc: Optional[float] = None
    pr_auc: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SubgroupEvaluationResult:
    """Detailed evaluation result for an individual edge-case subgroup."""
    gap_id: str
    subgroup_name: str
    subgroup_definition: str
    status: SubgroupStatus
    status_reason: Optional[str]
    test_sample_count: int
    positive_class_count: int
    negative_class_count: int
    real_predicted_positive_count: int
    synthetic_predicted_positive_count: int
    real_trained_precision: Optional[float]
    real_trained_recall: Optional[float]
    real_trained_f1: Optional[float]
    synthetic_trained_precision: Optional[float]
    synthetic_trained_recall: Optional[float]
    synthetic_trained_f1: Optional[float]
    delta_precision: Optional[float]
    delta_recall: Optional[float]
    delta_f1: Optional[float]  # None if either F1 is undefined
    delta_f1_percentage_points: Optional[float]  # e.g. +11.0 pp
    evidence_status: str  # 'Performance decline observed', 'No clear performance decline observed', 'Insufficient evidence'
    warnings: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    # Traceability to Modules 2 & 3
    upstream_module: Optional[str] = None
    upstream_gap_id: Optional[str] = None
    upstream_finding: Optional[str] = None
    upstream_status: str = "Independently evaluated candidate subgroup"
    # Subgroup confusion matrix counts
    real_tp: int = 0
    real_fp: int = 0
    real_fn: int = 0
    real_tn: int = 0
    synth_tp: int = 0
    synth_fp: int = 0
    synth_fn: int = 0
    synth_tn: int = 0
    delta_f1_ci_95_low: Optional[float] = None
    delta_f1_ci_95_high: Optional[float] = None
    delta_f1_bootstrap_p: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value if isinstance(self.status, SubgroupStatus) else str(self.status)
        return data


@dataclass
class ProvenanceCheckResult:
    """Rigorous audit result verifying synthetic-data test-set isolation and provenance."""
    status: ProvenanceStatus
    exact_record_overlap_count: int
    exact_overlap_ratio: float
    generator_split_isolated: Optional[bool]  # True if generator trained on train split only; False if trained on full data; None if unknown
    generator_pipeline_documented: bool
    leakage_risk_detected: bool
    details: str
    limitation_note: Optional[str] = None
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value if isinstance(self.status, ProvenanceStatus) else str(self.status)
        return data


@dataclass
class SizeMatchedComparisonResult:
    """
    Controlled sensitivity analysis evaluating real vs synthetic performance
    under equal effective training sizes on the identical held-out test partition.
    """
    matched_training_size: int
    real_train_record_count: int
    synthetic_full_record_count: int
    overall_real_f1: Optional[float]
    overall_synthetic_matched_f1: Optional[float]
    overall_delta_f1: Optional[float]
    overall_delta_f1_percentage_points: Optional[float]
    overall_real_precision: Optional[float]
    overall_synthetic_matched_precision: Optional[float]
    overall_real_recall: Optional[float]
    overall_synthetic_matched_recall: Optional[float]
    subgroup_deltas: List[Dict[str, Any]] = field(default_factory=list)
    disclosure: str = ""
    random_state: Optional[int] = None
    real_subsampled: bool = False
    synthetic_subsampled: bool = False
    overall_real_balanced_accuracy: Optional[float] = None
    overall_synthetic_matched_balanced_accuracy: Optional[float] = None
    overall_delta_balanced_accuracy: Optional[float] = None
    overall_real_macro_f1: Optional[float] = None
    overall_synthetic_matched_macro_f1: Optional[float] = None
    overall_delta_macro_f1: Optional[float] = None
    overall_real_roc_auc: Optional[float] = None
    overall_synthetic_matched_roc_auc: Optional[float] = None
    overall_delta_roc_auc: Optional[float] = None
    overall_real_pr_auc: Optional[float] = None
    overall_synthetic_matched_pr_auc: Optional[float] = None
    overall_delta_pr_auc: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Module4EvaluationResult:
    """Complete structured output for Module 4, ready for central report aggregation."""
    module_id: str = "module_4_downstream_impact"
    status: EvaluationStatus = EvaluationStatus.SUCCESS
    dataset_name: str = "Demo Dataset"
    is_demonstration_dataset: bool = True
    demonstration_label: str = "DEMONSTRATION DATA — NOT A FINALIZED PROJECT DATASET"
    task_config: Dict[str, Any] = field(default_factory=dict)
    train_record_count_real: int = 0
    train_record_count_synth: int = 0
    test_record_count: int = 0
    classifier_family: str = "RandomForest"
    overall_real_metrics: Optional[MetricScore] = None
    overall_synthetic_metrics: Optional[MetricScore] = None
    overall_delta_metrics: Dict[str, Optional[float]] = field(default_factory=dict)
    subgroup_results: List[SubgroupEvaluationResult] = field(default_factory=list)
    provenance_check: Optional[ProvenanceCheckResult] = None
    reliability_checks: Dict[str, Any] = field(default_factory=dict)
    impact_summary: Dict[str, Any] = field(default_factory=dict)
    size_matched_comparison: Optional[Dict[str, Any]] = None
    key_takeaways: List[Dict[str, str]] = field(default_factory=list)
    validation_warnings: List[str] = field(default_factory=list)
    validation_errors: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    execution_timestamp: str = ""
    duration_seconds: float = 0.0
    positive_label_selection_note: Optional[str] = None
    protocol_summary: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "module_id": self.module_id,
            "status": self.status.value if isinstance(self.status, EvaluationStatus) else str(self.status),
            "dataset_name": self.dataset_name,
            "is_demonstration_dataset": self.is_demonstration_dataset,
            "demonstration_label": self.demonstration_label,
            "task_config": self.task_config,
            "train_record_count_real": self.train_record_count_real,
            "train_record_count_synth": self.train_record_count_synth,
            "test_record_count": self.test_record_count,
            "classifier_family": self.classifier_family,
            "overall_real_metrics": self.overall_real_metrics.to_dict() if self.overall_real_metrics else None,
            "overall_synthetic_metrics": self.overall_synthetic_metrics.to_dict() if self.overall_synthetic_metrics else None,
            "overall_delta_metrics": self.overall_delta_metrics,
            "subgroup_results": [s.to_dict() for s in self.subgroup_results],
            "provenance_check": self.provenance_check.to_dict() if self.provenance_check else None,
            "reliability_checks": self.reliability_checks,
            "impact_summary": self.impact_summary,
            "size_matched_comparison": self.size_matched_comparison,
            "key_takeaways": self.key_takeaways,
            "validation_warnings": self.validation_warnings,
            "validation_errors": self.validation_errors,
            "limitations": self.limitations,
            "execution_timestamp": self.execution_timestamp,
            "duration_seconds": self.duration_seconds,
            "positive_label_selection_note": self.positive_label_selection_note,
            "protocol_summary": self.protocol_summary,
        }

"""
Module 4: Edge-Case-Specific Downstream Impact Evaluation.
Evaluates whether machine learning models trained on synthetic data perform
worse than models trained on real data, specifically on real-world edge-case subgroups.
"""

from .contracts import (
    EvaluationTaskConfig,
    SubgroupCondition,
    SubgroupDefinition,
    MetricScore,
    SubgroupEvaluationResult,
    ProvenanceCheckResult,
    Module4EvaluationResult,
    EvaluationStatus,
    SubgroupStatus
)
from .evaluator import Module4Evaluator

__all__ = [
    "EvaluationTaskConfig",
    "SubgroupCondition",
    "SubgroupDefinition",
    "MetricScore",
    "SubgroupEvaluationResult",
    "ProvenanceCheckResult",
    "Module4EvaluationResult",
    "EvaluationStatus",
    "SubgroupStatus",
    "Module4Evaluator"
]

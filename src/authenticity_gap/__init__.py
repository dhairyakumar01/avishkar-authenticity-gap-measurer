"""
Synthetic-Data Authenticity Gap Measurer.

Core package providing:
- Dataset preparation, profiling, and schema compatibility checks.
- Reproducible train/holdout partitioning and tabular synthetic data generation.
- Global statistical fidelity evaluation and sentinel analysis.

Uses PEP 562 lazy attribute loading so importing lightweight subpackages (e.g.
the Flask web server) does NOT eagerly pull in heavy optional libraries such as
SDV / PyTorch (~194 MB RSS savings on memory-constrained containers).
"""

from __future__ import annotations

import importlib
from typing import Dict, Tuple

_LAZY_EXPORTS: Dict[str, Tuple[str, str]] = {
    # Data Preparation & Profiling
    "CompatibilityReport": ("authenticity_gap.data_preparation", "CompatibilityReport"),
    "DataLoadingError": ("authenticity_gap.data_preparation", "DataLoadingError"),
    "DataPreparationError": ("authenticity_gap.data_preparation", "DataPreparationError"),
    "DatasetProfile": ("authenticity_gap.data_preparation", "DatasetProfile"),
    "SchemaCompatibilityError": ("authenticity_gap.data_preparation", "SchemaCompatibilityError"),
    "UnsupportedFileFormatError": ("authenticity_gap.data_preparation", "UnsupportedFileFormatError"),
    "check_dataset_compatibility": ("authenticity_gap.data_preparation", "check_dataset_compatibility"),
    "load_dataset": ("authenticity_gap.data_preparation", "load_dataset"),
    "profile_dataset": ("authenticity_gap.data_preparation", "profile_dataset"),
    "validate_dataset_compatibility": ("authenticity_gap.data_preparation", "validate_dataset_compatibility"),
    # Global Fidelity Evaluation
    "AssociationMetricResult": ("authenticity_gap.global_fidelity", "AssociationMetricResult"),
    "CategoricalMetricResult": ("authenticity_gap.global_fidelity", "CategoricalMetricResult"),
    "FidelityError": ("authenticity_gap.global_fidelity", "FidelityError"),
    "FidelityValidationError": ("authenticity_gap.global_fidelity", "FidelityValidationError"),
    "GlobalFidelityReport": ("authenticity_gap.global_fidelity", "GlobalFidelityReport"),
    "NumericalMetricResult": ("authenticity_gap.global_fidelity", "NumericalMetricResult"),
    "SentinelAnalysisResult": ("authenticity_gap.global_fidelity", "SentinelAnalysisResult"),
    "analyze_sentinel_column": ("authenticity_gap.global_fidelity", "analyze_sentinel_column"),
    "compute_association_fidelity": ("authenticity_gap.global_fidelity", "compute_association_fidelity"),
    "compute_categorical_fidelity": ("authenticity_gap.global_fidelity", "compute_categorical_fidelity"),
    "compute_numerical_fidelity": ("authenticity_gap.global_fidelity", "compute_numerical_fidelity"),
    "equalize_samples": ("authenticity_gap.global_fidelity", "equalize_samples"),
    "evaluate_global_fidelity": ("authenticity_gap.global_fidelity", "evaluate_global_fidelity"),
    # Synthetic Generation & Splitting (imports SDV / PyTorch — lazy!)
    "DataSplitError": ("authenticity_gap.synthetic_generation", "DataSplitError"),
    "EvaluationSplit": ("authenticity_gap.synthetic_generation", "EvaluationSplit"),
    "ModelFitError": ("authenticity_gap.synthetic_generation", "ModelFitError"),
    "SamplingError": ("authenticity_gap.synthetic_generation", "SamplingError"),
    "SyntheticGenerationError": ("authenticity_gap.synthetic_generation", "SyntheticGenerationError"),
    "fit_synthesizer": ("authenticity_gap.synthetic_generation", "fit_synthesizer"),
    "generate_and_validate": ("authenticity_gap.synthetic_generation", "generate_and_validate"),
    "generate_synthetic_data": ("authenticity_gap.synthetic_generation", "generate_synthetic_data"),
    "run_pipeline": ("authenticity_gap.synthetic_generation", "run_pipeline"),
    "save_processed_datasets": ("authenticity_gap.synthetic_generation", "save_processed_datasets"),
    "split_dataset": ("authenticity_gap.synthetic_generation", "split_dataset"),
    # Local Authenticity Gap Detection
    "CalibrationDiagnosticResult": ("authenticity_gap.local_gap", "CalibrationDiagnosticResult"),
    "CandidateMiningError": ("authenticity_gap.local_gap", "CandidateMiningError"),
    "DiscretizationError": ("authenticity_gap.local_gap", "DiscretizationError"),
    "DiscretizationSchema": ("authenticity_gap.local_gap", "DiscretizationSchema"),
    "EvaluationError": ("authenticity_gap.local_gap", "EvaluationError"),
    "LocalGapError": ("authenticity_gap.local_gap", "LocalGapError"),
    "LocalGapReport": ("authenticity_gap.local_gap", "LocalGapReport"),
    "SubgroupDefinition": ("authenticity_gap.local_gap", "SubgroupDefinition"),
    "SubgroupMetricResult": ("authenticity_gap.local_gap", "SubgroupMetricResult"),
    "SubgroupPredicate": ("authenticity_gap.local_gap", "SubgroupPredicate"),
    "compute_newcombe_tost_p": ("authenticity_gap.local_gap", "compute_newcombe_tost_p"),
    "compute_representation_gap": ("authenticity_gap.local_gap", "compute_representation_gap"),
    "compute_representation_metrics": ("authenticity_gap.local_gap", "compute_representation_metrics"),
    "evaluate_local_gaps": ("authenticity_gap.local_gap", "evaluate_local_gaps"),
    "extract_local_reality_coverage_findings": ("authenticity_gap.local_gap", "extract_local_reality_coverage_findings"),
    "fit_discretization_schema": ("authenticity_gap.local_gap", "fit_discretization_schema"),
    "mine_candidate_subgroups": ("authenticity_gap.local_gap", "mine_candidate_subgroups"),
    "newcombe_hybrid_score_interval": ("authenticity_gap.local_gap", "newcombe_hybrid_score_interval"),
    "run_calibration_resampling_diagnostic": ("authenticity_gap.local_gap", "run_calibration_resampling_diagnostic"),
    "wilson_score_interval": ("authenticity_gap.local_gap", "wilson_score_interval"),
    # Authenticity Gap Quantification
    "quantify_authenticity_gaps": ("authenticity_gap.gap_quantification", "quantify_authenticity_gaps"),
}

__all__ = list(_LAZY_EXPORTS.keys())


def __getattr__(name: str):
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = importlib.import_module(mod_name)
    value = getattr(mod, attr_name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals().keys()).union(_LAZY_EXPORTS.keys()))

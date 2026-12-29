"""
Core evaluation orchestrator for Module 4: Edge-Case Downstream Impact Evaluation.
Executes real vs synthetic comparative experiments, overall held-out evaluation,
subgroup-specific metric differences, reliability audits, and structured reporting.
"""

from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from .contracts import (
    EvaluationTaskConfig,
    EvaluationStatus,
    MetricScore,
    Module4EvaluationResult,
    ProvenanceCheckResult,
    ProvenanceStatus,
    SubgroupStatus,
    SizeMatchedComparisonResult
)
from .validator import (
    align_and_validate_target_labels,
    validate_dataframe,
    validate_feature_schema_compatibility,
    validate_target_and_predictors,
    validate_train_test_split_parameters,
    validate_subgroup_definitions,
    Module4ValidationError
)
from .preprocessor import IndependentDataPreprocessor
from .provenance import audit_test_set_isolation
from .trainer import instantiate_classifier, canonical_classifier_name, ExperimentTrainer
from .subgroups import evaluate_single_subgroup


def _subsample_balanced_if_possible(
    df: pd.DataFrame,
    target_col: str,
    n_samples: int,
    random_state: int,
) -> pd.DataFrame:
    """
    Reproducibly subsample a DataFrame to exact size `n_samples`.
    Prefers stratified sampling to preserve both classes; falls back to
    uniform random sampling only when stratification is infeasible.
    """
    if len(df) <= n_samples:
        return df.copy()
    try:
        sub, _ = train_test_split(
            df,
            train_size=n_samples,
            random_state=random_state,
            stratify=df[target_col],
        )
        return sub
    except ValueError:
        return df.sample(n=n_samples, random_state=random_state)


def _calculate_metric_score_with_raw(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    pos_label: Any,
    y_score: Optional[np.ndarray] = None,
) -> Tuple[MetricScore, Dict[str, Optional[float]]]:
    """
    Calculate binary classification performance metrics with conservative
    undefined handling. Returns (rounded MetricScore, unrounded raw floats)
    so downstream deltas are always computed from full-precision values.
    """
    total_samples = len(y_true)
    pos_support = int(np.sum(y_true == pos_label))
    neg_support = total_samples - pos_support

    y_true_binary = (y_true == pos_label).astype(int)
    y_pred_binary = (y_pred == pos_label).astype(int)

    try:
        tn, fp, fn, tp = confusion_matrix(y_true_binary, y_pred_binary, labels=[0, 1]).ravel()
    except Exception:
        tn, fp, fn, tp = 0, 0, 0, 0

    acc_raw = float(accuracy_score(y_true_binary, y_pred_binary)) if total_samples > 0 else None

    pred_positives = int(np.sum(y_pred_binary == 1))
    precision_raw: Optional[float] = None
    if pred_positives > 0:
        val = float(precision_score(y_true_binary, y_pred_binary, pos_label=1, zero_division=np.nan))
        precision_raw = val if not np.isnan(val) else None

    recall_raw: Optional[float] = None
    if pos_support > 0:
        val = float(recall_score(y_true_binary, y_pred_binary, pos_label=1, zero_division=np.nan))
        recall_raw = val if not np.isnan(val) else None

    f1_raw: Optional[float] = None
    if precision_raw is not None and recall_raw is not None:
        if (precision_raw + recall_raw) > 0:
            f1_raw = float(2.0 * (precision_raw * recall_raw) / (precision_raw + recall_raw))
        else:
            f1_raw = 0.0

    bal_acc_raw: Optional[float] = None
    macro_f1_raw: Optional[float] = None
    roc_auc_raw: Optional[float] = None
    pr_auc_raw: Optional[float] = None
    if total_samples > 0 and pos_support > 0 and neg_support > 0:
        bal_acc_raw = float(balanced_accuracy_score(y_true_binary, y_pred_binary))
        macro_f1_raw = float(f1_score(y_true_binary, y_pred_binary, average="macro", zero_division=0))
        if y_score is not None and len(y_score) == total_samples and np.all(np.isfinite(y_score)):
            roc_auc_raw = float(roc_auc_score(y_true_binary, y_score))
            pr_auc_raw = float(average_precision_score(y_true_binary, y_score))

    validity_note = None
    is_valid = True
    if precision_raw is None or recall_raw is None:
        is_valid = False
        validity_note = (
            f"Metric partially undefined: "
            f"{'Zero predicted positives' if pred_positives == 0 else ''}"
            f"{' and ' if (pred_positives == 0 and pos_support == 0) else ''}"
            f"{'Zero ground-truth positive instances' if pos_support == 0 else ''}."
        )

    score = MetricScore(
        precision=round(precision_raw, 4) if precision_raw is not None else None,
        recall=round(recall_raw, 4) if recall_raw is not None else None,
        f1=round(f1_raw, 4) if f1_raw is not None else None,
        accuracy=round(acc_raw, 4) if acc_raw is not None else None,
        tp=int(tp),
        fp=int(fp),
        fn=int(fn),
        tn=int(tn),
        support=total_samples,
        positive_support=pos_support,
        negative_support=neg_support,
        is_valid=is_valid,
        validity_note=validity_note,
        balanced_accuracy=round(bal_acc_raw, 4) if bal_acc_raw is not None else None,
        macro_f1=round(macro_f1_raw, 4) if macro_f1_raw is not None else None,
        roc_auc=round(roc_auc_raw, 4) if roc_auc_raw is not None else None,
        pr_auc=round(pr_auc_raw, 4) if pr_auc_raw is not None else None,
    )
    raw = {
        "precision": precision_raw,
        "recall": recall_raw,
        "f1": f1_raw,
        "accuracy": acc_raw,
        "balanced_accuracy": bal_acc_raw,
        "macro_f1": macro_f1_raw,
        "roc_auc": roc_auc_raw,
        "pr_auc": pr_auc_raw,
    }
    return score, raw


def calculate_metric_score(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    pos_label: Any,
    y_score: Optional[np.ndarray] = None,
) -> MetricScore:
    """
    Calculate binary classification performance metrics with conservative
    undefined handling. F1 is computed strictly from UNROUNDED precision and
    recall before display rounding.
    """
    score, _ = _calculate_metric_score_with_raw(y_true, y_pred, pos_label, y_score=y_score)
    return score


class Module4Evaluator:
    """
    Main evaluation class orchestrating the entire downstream comparative analysis.
    """

    def __init__(self, config: EvaluationTaskConfig):
        self.config = config

    def evaluate(
        self,
        df_real: pd.DataFrame,
        df_synth: pd.DataFrame
    ) -> Module4EvaluationResult:
        """
        Execute full end-to-end downstream impact evaluation.
        """
        start_time = time.time()
        exec_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        validation_warnings: List[str] = []
        validation_errors: List[str] = []
        limitations: List[str] = [
            "Downstream performance differences represent empirical associations for the evaluated model family.",
            "Results do not prove causal defect of synthetic data or equal importance across all gaps.",
            "Subgroup sample sizes and class imbalances affect estimation uncertainty."
        ]

        # 1. Input Data, Target Label & Feature Schema Validation
        try:
            validate_dataframe(df_real, dataset_role="Real dataset")
            validate_dataframe(df_synth, dataset_role="Synthetic dataset")
            target_col, predictor_cols, pos_label = validate_target_and_predictors(
                df_real, df_synth, self.config
            )
            clf_family = canonical_classifier_name(self.config.classifier_family)
            synth_target_map, target_norm_note = align_and_validate_target_labels(
                df_real, df_synth, target_col
            )
            shared_num_cols, shared_cat_cols, schema_warnings = validate_feature_schema_compatibility(
                df_real, df_synth, predictor_cols
            )
        except (Module4ValidationError, ValueError) as e:
            duration = round(time.time() - start_time, 2)
            msg = e.message if isinstance(e, Module4ValidationError) else str(e)
            return Module4EvaluationResult(
                status=EvaluationStatus.FAILED,
                dataset_name=self.config.dataset_name,
                is_demonstration_dataset=self.config.is_demonstration_dataset,
                demonstration_label=self.config.demonstration_label,
                task_config=self.config.to_dict(),
                validation_errors=[f"Validation Error: {msg}"],
                limitations=limitations,
                execution_timestamp=exec_timestamp,
                duration_seconds=duration
            )

        for sw in schema_warnings:
            validation_warnings.append(sw)
            limitations.append(sw)

        # 1B. Drop rows with missing target labels explicitly (never coerce NaN to negative class)
        n_real_null_target = int(df_real[target_col].isna().sum())
        n_synth_null_target = int(df_synth[target_col].isna().sum())
        if n_real_null_target > 0:
            df_real = df_real[df_real[target_col].notna()].copy()
        if n_synth_null_target > 0:
            df_synth = df_synth[df_synth[target_col].notna()].copy()
        elif target_norm_note:
            df_synth = df_synth.copy()
        if n_real_null_target > 0:
            msg = f"Excluded {n_real_null_target} real row(s) with missing target '{target_col}' before splitting and evaluation."
            validation_warnings.append(msg)
            limitations.append(msg)
        if n_synth_null_target > 0:
            msg = f"Excluded {n_synth_null_target} synthetic row(s) with missing target '{target_col}' before training."
            validation_warnings.append(msg)
            limitations.append(msg)

        # Apply explicit, bijective target normalization to synthetic target when types differ (e.g. '0'/'1' -> 0/1)
        if target_norm_note:
            df_synth[target_col] = df_synth[target_col].map(synth_target_map)
            validation_warnings.append(target_norm_note)
            limitations.append(target_norm_note)

        try:
            validate_train_test_split_parameters(len(df_real), self.config.test_size)
        except Module4ValidationError as e:
            duration = round(time.time() - start_time, 2)
            return Module4EvaluationResult(
                status=EvaluationStatus.FAILED,
                dataset_name=self.config.dataset_name,
                is_demonstration_dataset=self.config.is_demonstration_dataset,
                demonstration_label=self.config.demonstration_label,
                task_config=self.config.to_dict(),
                validation_warnings=validation_warnings,
                validation_errors=[f"Validation Error: {e.message}"],
                limitations=limitations,
                execution_timestamp=exec_timestamp,
                duration_seconds=duration
            )

        # 2. Real Data Partitioning (Disjoint Train / Held-out Real Test)
        y_real_all = df_real[target_col].to_numpy()
        stratify_labels = y_real_all if self.config.stratify else None

        try:
            df_real_train, df_real_test = train_test_split(
                df_real,
                test_size=self.config.test_size,
                random_state=self.config.random_state,
                stratify=stratify_labels
            )
        except ValueError as split_err:
            validation_warnings.append(
                f"Stratified split failed due to low class support ({split_err}). "
                "Fell back to standard non-stratified random split."
            )
            df_real_train, df_real_test = train_test_split(
                df_real,
                test_size=self.config.test_size,
                random_state=self.config.random_state,
                stratify=None
            )

        n_real_train = len(df_real_train)
        n_real_test = len(df_real_test)
        n_synth_train = len(df_synth)

        # Disclose effective training sizes and potential sample size confounding
        size_ratio = n_synth_train / max(1, n_real_train)
        if size_ratio > 1.25 or size_ratio < 0.80:
            msg = (
                f"Effective training sizes differ materially: Synthetic has {n_synth_train} records "
                f"vs Real training partition with {n_real_train} records (ratio {size_ratio:.2f}:1). "
                "Observed performance differences may reflect both training-set size and data distributions; "
                "synthetic distribution alone cannot be claimed to have caused the difference."
            )
            validation_warnings.append(msg)
            limitations.append(msg)

        # 3. Provenance & Test-set Isolation Audit
        provenance_result = audit_test_set_isolation(
            df_synthetic=df_synth,
            df_real_test=df_real_test,
            common_columns=predictor_cols + [target_col],
            provenance_metadata=self.config.provenance_metadata
        )
        if provenance_result.limitation_note:
            limitations.append(f"Provenance Limitation: {provenance_result.limitation_note}")
        for w in provenance_result.warnings:
            validation_warnings.append(f"Provenance: {w}")

        # 4. Independent Preprocessing Pipelines & Model Training (sequential to halve peak RAM on 512 MB hosts)
        scale_numeric = clf_family == "LogisticRegression"
        y_real_train = df_real_train[target_col].to_numpy()
        y_real_test = df_real_test[target_col].to_numpy()
        y_synth_train = df_synth[target_col].to_numpy()

        def _positive_proba(trainer: ExperimentTrainer, X: np.ndarray) -> Optional[np.ndarray]:
            probs = trainer.predict_proba(X)
            if probs is None or trainer.classes_ is None:
                return None
            classes_list = list(trainer.classes_)
            if pos_label in classes_list:
                return probs[:, classes_list.index(pos_label)]
            matching = [i for i, c in enumerate(classes_list) if str(c) == str(pos_label)]
            return probs[:, matching[0]] if matching else None

        # 4a/5a. Real-Trained (TRTR): preprocess, fit, predict, then immediately free matrices
        prep_real = IndependentDataPreprocessor(
            predictor_columns=predictor_cols,
            numerical_columns=list(shared_num_cols),
            categorical_columns=list(shared_cat_cols),
            scale_numeric=scale_numeric,
        )
        X_real_train_proc = prep_real.fit_transform(df_real_train)
        clf_real = instantiate_classifier(
            clf_family, self.config.classifier_params, self.config.random_state
        )
        trainer_real = ExperimentTrainer("Real-Trained", clf_real)
        trainer_real.fit(X_real_train_proc, y_real_train)
        del X_real_train_proc
        X_real_test_proc = prep_real.transform(df_real_test)
        y_pred_real = trainer_real.predict(X_real_test_proc)
        y_score_real = _positive_proba(trainer_real, X_real_test_proc)
        del X_real_test_proc

        # 4b/5b. Synthetic-Trained (TSTR): preprocess, fit, predict, then immediately free matrices
        prep_synth = IndependentDataPreprocessor(
            predictor_columns=predictor_cols,
            numerical_columns=list(shared_num_cols),
            categorical_columns=list(shared_cat_cols),
            scale_numeric=scale_numeric,
        )
        X_synth_train_proc = prep_synth.fit_transform(df_synth)
        clf_synth = instantiate_classifier(
            clf_family, self.config.classifier_params, self.config.random_state
        )
        trainer_synth = ExperimentTrainer("Synthetic-Trained", clf_synth)
        trainer_synth.fit(X_synth_train_proc, y_synth_train)
        del X_synth_train_proc
        X_synth_test_proc = prep_synth.transform(df_real_test)
        y_pred_synth = trainer_synth.predict(X_synth_test_proc)
        y_score_synth = _positive_proba(trainer_synth, X_synth_test_proc)
        del X_synth_test_proc

        overall_real_metrics, raw_real = _calculate_metric_score_with_raw(
            y_real_test, y_pred_real, pos_label, y_score=y_score_real
        )
        overall_synth_metrics, raw_synth = _calculate_metric_score_with_raw(
            y_real_test, y_pred_synth, pos_label, y_score=y_score_synth
        )

        # Compute ALL deltas from full-precision UNROUNDED floats before rounding to 4 decimals
        def _raw_diff(key: str) -> Optional[float]:
            a = raw_real.get(key)
            b = raw_synth.get(key)
            return round(a - b, 4) if (a is not None and b is not None) else None

        raw_delta_f1 = (
            (raw_real["f1"] - raw_synth["f1"])
            if (raw_real["f1"] is not None and raw_synth["f1"] is not None)
            else None
        )
        overall_deltas = {
            "delta_precision": _raw_diff("precision"),
            "delta_recall": _raw_diff("recall"),
            "delta_f1": round(raw_delta_f1, 4) if raw_delta_f1 is not None else None,
            "delta_f1_percentage_points": round(raw_delta_f1 * 100.0, 2) if raw_delta_f1 is not None else None,
            "delta_accuracy": _raw_diff("accuracy"),
            "delta_balanced_accuracy": _raw_diff("balanced_accuracy"),
            "delta_macro_f1": _raw_diff("macro_f1"),
            "delta_roc_auc": _raw_diff("roc_auc"),
            "delta_pr_auc": _raw_diff("pr_auc"),
        }

        # 7. Subgroup Evaluation
        available_cols = set(df_real.columns)
        validated_sgs = validate_subgroup_definitions(self.config.subgroups, available_cols)

        subgroup_results = []
        low_support_flagged_count = 0
        notable_degradation_count = 0
        exploratory_concern_count = 0
        insufficient_evidence_count = 0
        largest_signed_delta_f1: Optional[float] = None
        largest_abs_delta_f1: Optional[float] = None
        largest_pos_delta_f1: Optional[float] = None
        most_neg_delta_f1: Optional[float] = None

        for sg, is_valid, msg in validated_sgs:
            if not is_valid:
                err_text = msg or f"Invalid subgroup definition for '{sg.gap_id}'."
                validation_warnings.append(err_text)
                from .contracts import SubgroupEvaluationResult
                res = SubgroupEvaluationResult(
                    gap_id=sg.gap_id or "INVALID",
                    subgroup_name=sg.name or "Invalid subgroup",
                    subgroup_definition=sg.raw_query or "",
                    status=SubgroupStatus.INVALID_SUBGROUP_DEFINITION,
                    status_reason=err_text,
                    test_sample_count=0,
                    positive_class_count=0,
                    negative_class_count=0,
                    real_predicted_positive_count=0,
                    synthetic_predicted_positive_count=0,
                    real_trained_precision=None,
                    real_trained_recall=None,
                    real_trained_f1=None,
                    synthetic_trained_precision=None,
                    synthetic_trained_recall=None,
                    synthetic_trained_f1=None,
                    delta_precision=None,
                    delta_recall=None,
                    delta_f1=None,
                    delta_f1_percentage_points=None,
                    evidence_status="Insufficient evidence",
                    warnings=[err_text],
                    limitations=["Subgroup failed validation and was not evaluated."],
                    upstream_module=sg.upstream_module,
                    upstream_gap_id=sg.upstream_gap_id,
                    upstream_finding=sg.upstream_finding,
                    upstream_status=sg.upstream_status,
                )
                subgroup_results.append(res)
                insufficient_evidence_count += 1
                continue

            res = evaluate_single_subgroup(
                subgroup=sg,
                df_real_test=df_real_test,
                y_test_true=y_real_test,
                y_pred_real=y_pred_real,
                y_pred_synth=y_pred_synth,
                pos_label=pos_label,
                min_support=self.config.min_subgroup_support,
                min_positive_support=self.config.min_positive_support
            )
            subgroup_results.append(res)

            if res.status != SubgroupStatus.EVALUATED:
                insufficient_evidence_count += 1
                if res.status in (SubgroupStatus.INSUFFICIENT_TEST_SUPPORT, SubgroupStatus.INVALID_TARGET_SUPPORT):
                    low_support_flagged_count += 1
            else:
                if res.delta_f1 is not None:
                    if res.evidence_status == "Performance decline observed":
                        notable_degradation_count += 1
                    elif res.evidence_status == "Exploratory subgroup concern (CI spans zero)":
                        exploratory_concern_count += 1
                    abs_d = abs(res.delta_f1)
                    if largest_abs_delta_f1 is None or abs_d > largest_abs_delta_f1:
                        largest_abs_delta_f1 = abs_d
                        largest_signed_delta_f1 = res.delta_f1
                    if largest_pos_delta_f1 is None or res.delta_f1 > largest_pos_delta_f1:
                        largest_pos_delta_f1 = res.delta_f1
                    if most_neg_delta_f1 is None or res.delta_f1 < most_neg_delta_f1:
                        most_neg_delta_f1 = res.delta_f1

        # 7B. Controlled Training-Size-Matched Comparison (Sensitivity Analysis)
        # BOTH real and synthetic training partitions are subsampled to min(n_real_train, n_synth_train).
        size_matched_comparison = None
        if n_synth_train != n_real_train and n_synth_train > 0 and n_real_train > 0:
            matched_n = min(n_real_train, n_synth_train)
            real_subsampled = n_real_train > matched_n
            synth_subsampled = n_synth_train > matched_n

            if real_subsampled:
                df_real_matched = _subsample_balanced_if_possible(
                    df_real_train, target_col, matched_n, self.config.random_state
                )
                prep_real_m = IndependentDataPreprocessor(
                    predictor_columns=predictor_cols,
                    numerical_columns=list(shared_num_cols),
                    categorical_columns=list(shared_cat_cols),
                    scale_numeric=scale_numeric,
                )
                X_real_m_train = prep_real_m.fit_transform(df_real_matched)
                X_real_m_test = prep_real_m.transform(df_real_test)
                y_real_m_train = df_real_matched[target_col].to_numpy()
                clf_real_m = instantiate_classifier(
                    clf_family, self.config.classifier_params, self.config.random_state
                )
                trainer_real_m = ExperimentTrainer("Real-Trained-SizeMatched", clf_real_m)
                trainer_real_m.fit(X_real_m_train, y_real_m_train)
                y_pred_real_m = trainer_real_m.predict(X_real_m_test)
                y_score_real_m = _positive_proba(trainer_real_m, X_real_m_test)
                real_m_metrics, raw_real_m = _calculate_metric_score_with_raw(
                    y_real_test, y_pred_real_m, pos_label, y_score=y_score_real_m
                )
            else:
                df_real_matched = df_real_train
                y_pred_real_m = y_pred_real
                real_m_metrics, raw_real_m = overall_real_metrics, raw_real

            if synth_subsampled:
                df_synth_matched = _subsample_balanced_if_possible(
                    df_synth, target_col, matched_n, self.config.random_state
                )
                prep_synth_m = IndependentDataPreprocessor(
                    predictor_columns=predictor_cols,
                    numerical_columns=list(shared_num_cols),
                    categorical_columns=list(shared_cat_cols),
                    scale_numeric=scale_numeric,
                )
                X_synth_m_train = prep_synth_m.fit_transform(df_synth_matched)
                X_synth_m_test = prep_synth_m.transform(df_real_test)
                y_synth_m_train = df_synth_matched[target_col].to_numpy()
                clf_synth_m = instantiate_classifier(
                    clf_family, self.config.classifier_params, self.config.random_state
                )
                trainer_synth_m = ExperimentTrainer("Synthetic-Trained-SizeMatched", clf_synth_m)
                trainer_synth_m.fit(X_synth_m_train, y_synth_m_train)
                y_pred_synth_m = trainer_synth_m.predict(X_synth_m_test)
                y_score_synth_m = _positive_proba(trainer_synth_m, X_synth_m_test)
                synth_m_metrics, raw_synth_m = _calculate_metric_score_with_raw(
                    y_real_test, y_pred_synth_m, pos_label, y_score=y_score_synth_m
                )
            else:
                df_synth_matched = df_synth
                y_pred_synth_m = y_pred_synth
                synth_m_metrics, raw_synth_m = overall_synth_metrics, raw_synth

            def _raw_m_diff(key: str) -> Optional[float]:
                a = raw_real_m.get(key)
                b = raw_synth_m.get(key)
                return round(a - b, 4) if (a is not None and b is not None) else None

            raw_delta_m_f1 = (
                (raw_real_m["f1"] - raw_synth_m["f1"])
                if (raw_real_m["f1"] is not None and raw_synth_m["f1"] is not None)
                else None
            )
            delta_m_f1 = round(raw_delta_m_f1, 4) if raw_delta_m_f1 is not None else None
            delta_m_f1_pp = round(raw_delta_m_f1 * 100.0, 2) if raw_delta_m_f1 is not None else None

            subgroup_matched_deltas = []
            for sg, is_valid, msg in validated_sgs:
                if is_valid:
                    res_m = evaluate_single_subgroup(
                        subgroup=sg,
                        df_real_test=df_real_test,
                        y_test_true=y_real_test,
                        y_pred_real=y_pred_real_m,
                        y_pred_synth=y_pred_synth_m,
                        pos_label=pos_label,
                        min_support=self.config.min_subgroup_support,
                        min_positive_support=self.config.min_positive_support
                    )
                    subgroup_matched_deltas.append({
                        "gap_id": sg.gap_id,
                        "subgroup_name": sg.name,
                        "real_f1": res_m.real_trained_f1,
                        "synthetic_matched_f1": res_m.synthetic_trained_f1,
                        "delta_f1": res_m.delta_f1,
                        "delta_f1_percentage_points": res_m.delta_f1_percentage_points,
                        "evidence_status": res_m.evidence_status
                    })

            if real_subsampled and synth_subsampled:
                action = f"Both real ({n_real_train}) and synthetic ({n_synth_train}) training sets were subsampled"
            elif real_subsampled:
                action = f"Real training partition was subsampled from {n_real_train} to {matched_n} records (synthetic retained at {len(df_synth_matched)} records)"
            else:
                action = f"Synthetic training set was subsampled from {n_synth_train} to {matched_n} records (real training partition retained at {len(df_real_matched)} records)"

            size_matched_comparison = SizeMatchedComparisonResult(
                matched_training_size=matched_n,
                real_train_record_count=n_real_train,
                synthetic_full_record_count=n_synth_train,
                overall_real_f1=real_m_metrics.f1,
                overall_synthetic_matched_f1=synth_m_metrics.f1,
                overall_delta_f1=delta_m_f1,
                overall_delta_f1_percentage_points=delta_m_f1_pp,
                overall_real_precision=real_m_metrics.precision,
                overall_synthetic_matched_precision=synth_m_metrics.precision,
                overall_real_recall=real_m_metrics.recall,
                overall_synthetic_matched_recall=synth_m_metrics.recall,
                subgroup_deltas=subgroup_matched_deltas,
                disclosure=(
                    f"Controlled sensitivity analysis (random_state={self.config.random_state}, stratified when feasible): "
                    f"{action}. Both models were fitted on {matched_n} training records each and evaluated on the "
                    f"identical {n_real_test} held-out real test records."
                ),
                random_state=self.config.random_state,
                real_subsampled=real_subsampled,
                synthetic_subsampled=synth_subsampled,
                overall_real_balanced_accuracy=real_m_metrics.balanced_accuracy,
                overall_synthetic_matched_balanced_accuracy=synth_m_metrics.balanced_accuracy,
                overall_delta_balanced_accuracy=_raw_m_diff("balanced_accuracy"),
                overall_real_macro_f1=real_m_metrics.macro_f1,
                overall_synthetic_matched_macro_f1=synth_m_metrics.macro_f1,
                overall_delta_macro_f1=_raw_m_diff("macro_f1"),
                overall_real_roc_auc=real_m_metrics.roc_auc,
                overall_synthetic_matched_roc_auc=synth_m_metrics.roc_auc,
                overall_delta_roc_auc=_raw_m_diff("roc_auc"),
                overall_real_pr_auc=real_m_metrics.pr_auc,
                overall_synthetic_matched_pr_auc=synth_m_metrics.pr_auc,
                overall_delta_pr_auc=_raw_m_diff("pr_auc"),
            ).to_dict()

        # 8. Reliability Checks
        isolation_status_label = "Passed"
        if provenance_result.status == ProvenanceStatus.REVIEW_REQUIRED:
            isolation_status_label = "Review required"
        elif provenance_result.status == ProvenanceStatus.FAILED:
            isolation_status_label = "Failed (Leakage/Exposure)"

        reliability_checks = {
            "shared_held_out_test_set": {
                "name": "Shared held-out real test set",
                "status": "Passed",
                "details": f"Both models evaluated on the same {n_real_test} test records."
            },
            "feature_target_compatibility": {
                "name": "Feature/target compatibility",
                "status": "Passed",
                "details": f"Features ({len(predictor_cols)}) and target ('{target_col}') aligned."
            },
            "test_set_isolation": {
                "name": "Test-set isolation / provenance",
                "status": isolation_status_label,
                "details": provenance_result.details
            },
            "subgroup_sample_sizes": {
                "name": "Subgroup support screening",
                "status": f"{low_support_flagged_count} flagged" if low_support_flagged_count > 0 else "Passed",
                "details": f"{low_support_flagged_count} subgroups have test counts < {self.config.min_subgroup_support} or positive counts < {self.config.min_positive_support}."
            }
        }

        # Keep observed (all non-None deltas) and supported (status == EVALUATED only) counts strictly separate
        supported_results = [r for r in subgroup_results if r.status == SubgroupStatus.EVALUATED and r.delta_f1 is not None]
        positive_delta_count = sum(1 for r in subgroup_results if r.delta_f1 is not None and r.delta_f1 > 0.005)
        negative_delta_count = sum(1 for r in subgroup_results if r.delta_f1 is not None and r.delta_f1 < -0.005)
        zero_delta_count = sum(1 for r in subgroup_results if r.delta_f1 is not None and abs(r.delta_f1) <= 0.005)

        positive_delta_supported = sum(1 for r in supported_results if r.delta_f1 > 0.005)
        negative_delta_supported = sum(1 for r in supported_results if r.delta_f1 < -0.005)
        zero_delta_supported = sum(1 for r in supported_results if abs(r.delta_f1) <= 0.005)

        impact_summary = {
            "edge_cases_assessed": len(subgroup_results),
            "total_groups_assessed": len(subgroup_results),
            "groups_with_sufficient_support": len(subgroup_results) - insufficient_evidence_count,
            "groups_insufficient_support": insufficient_evidence_count,
            "groups_real_higher": positive_delta_count,
            "groups_synthetic_higher": negative_delta_count,
            "groups_comparable_or_zero": zero_delta_count,
            "groups_real_higher_supported": positive_delta_supported,
            "groups_synthetic_higher_supported": negative_delta_supported,
            "groups_comparable_or_zero_supported": zero_delta_supported,
            "show_notable_f1_degradation": notable_degradation_count,
            "groups_with_notable_degradation": notable_degradation_count,
            "groups_with_exploratory_concern": exploratory_concern_count,
            "degradation_screening_threshold_pp": 8.0,
            "insufficient_evidence": insufficient_evidence_count,
            "largest_observed_subgroup_delta_f1": round(largest_signed_delta_f1, 4) if largest_signed_delta_f1 is not None else None,
            "largest_observed_subgroup_delta_f1_pp": round(largest_signed_delta_f1 * 100.0, 2) if largest_signed_delta_f1 is not None else None,
            "largest_abs_subgroup_delta_f1": round(largest_abs_delta_f1, 4) if largest_abs_delta_f1 is not None else None,
            "largest_positive_subgroup_delta_f1": round(largest_pos_delta_f1, 4) if largest_pos_delta_f1 is not None else None,
            "most_negative_subgroup_delta_f1": round(most_neg_delta_f1, 4) if most_neg_delta_f1 is not None else None,
            "delta_sign_convention": "Real - Synthetic (positive = real-trained higher; negative = synthetic-trained higher)",
        }

        # 10. Key Takeaways (Plain Language — reports largest magnitude gap in EITHER direction)
        top_sg = None
        if largest_signed_delta_f1 is not None:
            for r in supported_results:
                if round(r.delta_f1, 4) == round(largest_signed_delta_f1, 4):
                    top_sg = r
                    break

        key_takeaways = []
        if top_sg is not None and largest_signed_delta_f1 is not None and abs(largest_signed_delta_f1) > 0.0:
            if largest_signed_delta_f1 > 0:
                key_takeaways.append({
                    "title": f"Model trained on real data scored {largest_signed_delta_f1*100:.1f} percentage points higher for '{top_sg.subgroup_name}'",
                    "subtitle": f"For this group, synthetic-trained F1 was {top_sg.synthetic_trained_f1:.3f} vs real-trained F1 {top_sg.real_trained_f1:.3f} (Δ Real − Synth = {largest_signed_delta_f1:+.4f}).",
                    "type": "degradation"
                })
            else:
                key_takeaways.append({
                    "title": f"Model trained on synthetic data scored {abs(largest_signed_delta_f1)*100:.1f} percentage points higher for '{top_sg.subgroup_name}'",
                    "subtitle": f"For this group, synthetic-trained F1 was {top_sg.synthetic_trained_f1:.3f} vs real-trained F1 {top_sg.real_trained_f1:.3f} (Δ Real − Synth = {largest_signed_delta_f1:+.4f}).",
                    "type": "info"
                })
        else:
            key_takeaways.append({
                "title": "No confirmed performance difference across groups",
                "subtitle": "Evaluated groups with adequate record support performed comparably across both models (or no evaluated subgroups had valid F1).",
                "type": "neutral"
            })

        if insufficient_evidence_count > 0:
            key_takeaways.append({
                "title": f"{insufficient_evidence_count} groups have too few records to draw dependable conclusions",
                "subtitle": f"These groups had fewer than {self.config.min_subgroup_support} test records or fewer than {self.config.min_positive_support} positive cases. They are not treated as confirmed failures.",
                "type": "warning"
            })

        key_takeaways.append({
            "title": "Performance differences are observed patterns, not proof of cause",
            "subtitle": "Observed differences show how this specific prediction model performed on these test records. They do not prove that missing synthetic-data coverage caused the difference.",
            "type": "info"
        })

        # Overall Status — provenance FAILURE is NEVER reported as ordinary success with minor limitations
        if provenance_result.status == ProvenanceStatus.FAILED:
            overall_status = EvaluationStatus.FAILED
            validation_errors.append(
                f"Provenance / Test-set Isolation Failure: {provenance_result.details}"
            )
        elif insufficient_evidence_count == len(subgroup_results) and len(subgroup_results) > 0:
            overall_status = EvaluationStatus.PARTIAL_EVALUATION
        elif provenance_result.status == ProvenanceStatus.REVIEW_REQUIRED or validation_warnings or low_support_flagged_count > 0:
            overall_status = EvaluationStatus.SUCCESS_WITH_LIMITATIONS
        else:
            overall_status = EvaluationStatus.SUCCESS

        duration = round(time.time() - start_time, 2)
        scale_note = " + StandardScaler (numeric)" if scale_numeric else ""
        protocol_summary = (
            f"Single held-out split ({int(round(self.config.test_size * 100))}% real test, n={n_real_test}), "
            f"classifier={clf_family}, random_state={self.config.random_state}, "
            f"positive_label={pos_label!r}, TRTR train n={n_real_train}, TSTR train n={n_synth_train}, "
            f"independent preprocessing fitted on respective training splits (median imputation{scale_note} + "
            f"one-hot encoding, handle_unknown='ignore')."
        )

        return Module4EvaluationResult(
            module_id="module_4_downstream_impact",
            status=overall_status,
            dataset_name=self.config.dataset_name,
            is_demonstration_dataset=self.config.is_demonstration_dataset,
            demonstration_label=self.config.demonstration_label,
            task_config=self.config.to_dict(),
            train_record_count_real=n_real_train,
            train_record_count_synth=n_synth_train,
            test_record_count=n_real_test,
            classifier_family=clf_family,
            overall_real_metrics=overall_real_metrics,
            overall_synthetic_metrics=overall_synth_metrics,
            overall_delta_metrics=overall_deltas,
            subgroup_results=subgroup_results,
            provenance_check=provenance_result,
            reliability_checks=reliability_checks,
            impact_summary=impact_summary,
            size_matched_comparison=size_matched_comparison,
            key_takeaways=key_takeaways,
            validation_warnings=validation_warnings,
            validation_errors=validation_errors,
            limitations=limitations,
            execution_timestamp=exec_timestamp,
            duration_seconds=duration,
            protocol_summary=protocol_summary,
        )

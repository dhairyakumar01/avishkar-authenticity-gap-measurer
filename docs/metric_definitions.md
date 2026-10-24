# Metric Definitions & Interpretation Reference

This document provides explicit definitions, formulas, interpretations, and known limitations for every metric implemented in the **Synthetic-Data Authenticity Gap Measurer**.

---

## 1. Local Authenticity Gap Metrics (Module D)

### Absolute Prevalence Difference ($\Delta p$)
* **Formula:** $\Delta p = p_{synth}(S) - p_{ref}(S) = \frac{n_{synth}}{N_{synth}} - \frac{n_{ref}}{N_{ref}}$
* **Range:** $[-1.0, +1.0]$
* **Interpretation:** Direct probability shift in representation mass. Negative values indicate underrepresentation; positive values indicate overrepresentation.
* **Limitation:** Does not capture relative impact on minority subpopulations.

### Relative Representation Ratio ($RR$)
* **Formula:** $\widehat{RR} = \frac{p_{synth}(S)}{p_{ref}(S)} = \frac{n_{synth} \cdot N_{ref}}{n_{ref} \cdot N_{synth}}$
* **Range:** $[0, +\infty)$
* **Interpretation:** Multiplicative scaling factor. $RR = 1.0$ indicates identical proportional representation; $RR \le 0.25$ indicates $> 75\%$ loss of representation; $RR \ge 4.0$ indicates $> 4\times$ inflation.
* **Limitation:** Undefined when either count is zero; highly unstable for small sample sizes.

### Smoothed Representation Ratio ($RR_{smooth}$)
* **Formula:** $RR_{smooth} = \frac{(n_{synth} + 0.5) / (N_{synth} + 1.0)}{(n_{ref} + 0.5) / (N_{ref} + 1.0)}$
* **Interpretation:** Laplace-smoothed ordering heuristic to allow tabular sorting when zero counts occur.
* **Limitation:** Strictly descriptive; **never used for formal hypothesis testing or missingness claims.**

### Newcombe Hybrid Score Interval (90% & 95% CI for $\Delta p$)
* **Formula:** Combination of Wilson score bounds $[L_s, U_s]$ and $[L_r, U_r]$:
  $$L_{\Delta} = \Delta p - \sqrt{(p_s - L_s)^2 + (U_r - p_r)^2}, \quad U_{\Delta} = \Delta p + \sqrt{(U_s - p_s)^2 + (p_r - L_r)^2}$$
* **Interpretation:** Bounded interval estimate of the true prevalence difference.
* **Limitation:** Interval width is dominated by the smaller synthetic sample size ($N_{synth}=500$).

### Two One-Sided Tests (TOST) Equivalence
* **Formula:** Tests $H_{01}: \Delta p \le -\delta$ and $H_{02}: \Delta p \ge +\delta$ with $\delta = 0.015$ ($1.5\%$).
  Inverted directly from the Newcombe Hybrid Score Interval:
  $$p_{\text{TOST}} = \frac{1 - C^*}{2}, \quad C^* = \sup \{ C \in (0, 1) : CI_C^{\text{Newcombe}} \subseteq (-\delta, +\delta) \}$$
* **Mathematical Parity:** For $\alpha = 0.05$, $p_{\text{TOST}} < 0.05$ holds if and only if the $(1 - 2\alpha) = 90\%$ two-sided Newcombe Hybrid Score Interval lies strictly inside $(-\delta, +\delta)$.
* **Interpretation:** Rejection of $H_0$ confirms that the difference lies strictly within $[-\delta, +\delta]$ with statistical confidence under FDR control.
* **Limitation:** Requires adequate sample size; small samples will yield non-rejection even if true difference is 0. Absence of rejection is labeled `indeterminate_evidence`, never `balanced`.

---

## 2. Global Statistical Fidelity Metrics (Module C)

### Wasserstein Distance (1D Earth Mover's Distance)
* **Formula:** $W_1(u, v) = \int_{-\infty}^{\infty} |U(x) - V(x)| dx$, where $U, V$ are empirical CDFs.
* **Units:** Original units of the numerical variable.
* **Interpretation:** Minimal work required to transform the synthetic distribution into the real distribution.
* **Limitation:** Non-comparable across variables with different units or scales; sensitive to extreme outliers.

### Total Variation Distance (TVD)
* **Formula:** $TVD(P, Q) = \frac{1}{2} \sum_{x \in \mathcal{X}} |P(x) - Q(x)|$
* **Range:** $[0.0, 1.0]$
* **Interpretation:** Maximum difference in probability assigned to any event by real versus synthetic distributions.
* **Limitation:** Treats all categories as equidistant; does not reflect semantic similarity between levels.

### Cramér's V
* **Formula:** $V = \sqrt{\frac{\chi^2}{n \min(r-1, c-1)}}$
* **Range:** $[0.0, 1.0]$
* **Interpretation:** Measure of association between categorical pairs.
* **Limitation:** Does not distinguish positive from negative directional relationships.

---

## 3. Downstream Utility Metrics (TSTR)

### Balanced Accuracy
* **Formula:** $\frac{1}{2} \left( \frac{TP}{P} + \frac{TN}{N} \right)$
* **Interpretation:** Arithmetic mean of sensitivity and specificity; avoids misleading high accuracy on imbalanced datasets.

### PR-AUC (Average Precision)
* **Formula:** $\sum_k (R_k - R_{k-1}) P_k$ under the Precision-Recall curve.
* **Interpretation:** Key utility metric for rare positive classes (e.g. Bank Marketing subscription `y = yes`, $11.7\%$ prevalence). Evaluates true positive ranking quality without false negative masking.

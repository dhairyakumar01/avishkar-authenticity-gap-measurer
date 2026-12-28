# Statistical Methodology & Inferential Architecture

This document provides the formal mathematical and statistical methodology underlying the **Avishkar Synthetic-Data Authenticity Gap Measurer**.

---

## 1. Candidate Region Discovery & Frozen Transformations

To prevent data snooping, hypothesis contamination, and the *Texas sharpshooter fallacy*, Module D separates candidate generation from gap evaluation.

### A. Candidate Subgroup Mining Strictly on `real_train.csv`
1. **Scope:** Discovers one-way marginal features ($k=1$) and two-way feature conjunctions ($k=2$).
2. **Numerical & Sentinel Discretization:**
   - Numerical columns with domain sentinels (e.g., `pdays = -1`, `previous = 0`) segregate the sentinel into an isolated discrete category (`pdays = 'sentinel_-1'`).
   - The remaining positive values are binned into empirical quantiles (default: quartiles $q_{25}, q_{50}, q_{75}$) with open-ended boundary intervals:
     $$(-\infty, q_{25}], \quad (q_{25}, q_{50}], \quad (q_{50}, q_{75}], \quad (q_{75}, +\infty)$$
   - Out-of-bounds values in synthetic data naturally fall into the open intervals without throwing exceptions.
   - Novel categorical levels in synthetic data are mapped to `__novel_category__` and audited.
3. **Training Support Filtering:**
   Candidates must satisfy a minimum occurrence count in training data ($N_{train}(S) \ge 30$, default: $100$ in production) to enter the candidate registry.

---

## 2. Statistical Metrics & Uncertainty Intervals

For an evaluated candidate $S$ across independent reference ($N_{ref} = 9,043$) and synthetic ($N_{synth} = 500$) samples:

### A. Point Estimates
* Reference Prevalence: $\hat{p}_{ref} = n_{ref} / N_{ref}$
* Synthetic Prevalence: $\hat{p}_{synth} = n_{synth} / N_{synth}$
* Absolute Difference: $\Delta p = \hat{p}_{synth} - \hat{p}_{ref}$

### B. Wilson Score Interval for Individual Proportions
$$\tilde{p} = \frac{n + z^2 / 2}{N + z^2}, \quad SE_w = \frac{z \sqrt{N}}{N + z^2} \sqrt{\hat{p}(1 - \hat{p}) + \frac{z^2}{4N}}$$
$$CI_{Wilson} = [\max(0.0, \tilde{p} - SE_w), \min(1.0, \tilde{p} + SE_w)]$$
Boundary conditions ($n=0 \implies lower=0.0$, $n=N \implies upper=1.0$) are enforced exactly.

### C. Newcombe Hybrid Score Interval for $\Delta p$
Combines the independent Wilson score bounds $[L_{ref}, U_{ref}]$ and $[L_{synth}, U_{synth}]$:
$$L_{\Delta} = \Delta p - \sqrt{(\hat{p}_{synth} - L_{synth})^2 + (U_{ref} - \hat{p}_{ref})^2}$$
$$U_{\Delta} = \Delta p + \sqrt{(U_{synth} - \hat{p}_{synth})^2 + (\hat{p}_{ref} - L_{ref})^2}$$
Maintains nominal coverage under severe sample size asymmetry ($N_{ref} = 9,043$ vs $N_{synth} = 500$).

### D. Representation Ratio ($RR$) & Descriptive Wald Interval
When $n_{synth} > 0$ and $n_{ref} > 0$:
$$\widehat{RR} = \frac{\hat{p}_{synth}}{\hat{p}_{ref}} = \frac{n_{synth} \cdot N_{ref}}{n_{ref} \cdot N_{synth}}$$
$$SE(\ln \widehat{RR}) = \sqrt{\frac{1 - \hat{p}_{synth}}{n_{synth}} + \frac{1 - \hat{p}_{ref}}{n_{ref}}}$$
$$CI_{Wald} = [\exp(\ln \widehat{RR} - 1.96 \cdot SE), \exp(\ln \widehat{RR} + 1.96 \cdot SE)]$$
* **Crucial Restriction:** The Wald interval is strictly an **approximate descriptive interval**; it is suppressed when $n_{synth}=0$ or $n_{ref}=0$, and is **never** used as the primary hypothesis test.

---

## 3. Independent Parallel Inferential Pipelines

Gap testing and equivalence testing are computed independently for every eligible candidate:

### A. Pipeline 1: Gap Hypothesis Testing ($H_0: \Delta p = 0$)
* Evaluated via **Fisher's exact test** on the $2 \times 2$ contingency table whenever expected cell counts are $< 5.0$ or $n_{synth} = 0$.
* Evaluated via pooled two-proportion score test when all expected cell counts $\ge 5.0$.
* Adjusted via Benjamini-Hochberg FDR: $p_{diff\_adj}$.
* Flagged as significant if $p_{diff\_adj} < 0.05$ and $|\Delta p| \ge \Delta p_{thresh}$ ($0.01$).

### B. Pipeline 2: TOST Equivalence Testing ($H_0: |\Delta p| \ge \delta$)
* **Practical equivalence margin:** $\delta = 0.015$ ($1.5\%$).
* **Two One-Sided Tests:** $H_{01}: \Delta p \le -\delta$ and $H_{02}: \Delta p \ge +\delta$.
* **Exact Newcombe CI Inversion:** Rather than relying on an unpooled Wald z-approximation, the TOST p-value is computed by directly inverting the Newcombe Hybrid Score Interval:
  $$p_{\text{TOST}} = \frac{1 - C^*}{2}$$
  where $C^* = \sup \{ C \in (0, 1) : CI_C^{\text{Newcombe}} \subseteq (-\delta, +\delta) \}$.
  By Schuirmann's equivalence theorem, for test size $\alpha = 0.05$, $p_{\text{TOST}} < 0.05$ holds if and only if the $(1 - 2\alpha) = 90\%$ two-sided Newcombe Hybrid Score Interval lies strictly inside $(-\delta, +\delta)$. This guarantees 100% mathematical parity between hypothesis rejection and confidence interval inclusion.
* **Multiplicity Adjustment:** Adjusted via Benjamini-Hochberg FDR: $p_{TOST\_adj}$.

### C. Master Classification Taxonomy & Conflict Resolution

| Gap Significant ($p_{diff\_adj} < 0.05, |\Delta p| \ge 0.01$) | TOST Significant ($p_{TOST\_adj} < 0.05$) | Final Status |
| :---: | :---: | :--- |
| **YES** | **NO** | `statistically_supported_missing` ($n_{synth}=0$)<br>`statistically_supported_underrepresented` ($RR \le 0.25$)<br>`statistically_supported_overrepresented` ($RR \ge 4.00$)<br>`statistically_supported_divergence` ($0.25 < RR < 4.00$) |
| **NO** | **YES** | `statistically_supported_equivalence` (Practical equivalence confirmed within $\pm \delta$) |
| **YES** | **YES** | `statistically_supported_equivalence` (Conflict resolution: statistically detectable difference, but practically negligible since 90% CI is strictly within $\pm \delta$) |
| **NO** | **NO** | `descriptive_gap_unconfirmed` (if descriptive divergence observed)<br>`indeterminate_evidence` (if sample size is insufficient to confirm difference or practical equivalence) |

---

## 4. Multiple-Testing Multiplicity Policies

1. **Independent Multiplicity Correction Families:**
   - **Family 1 (Confirmatory Gap Tests):** Hypotheses mined strictly from training data and evaluated on holdout vs synthetic data are adjusted within their own family.
   - **Family 2 (Exploratory Novelty Tests):** Subgroups with zero reference count in holdout are evaluated in a separate exploratory family, preventing conservative dilution of confirmatory candidates.
   - **Family 3 (Equivalence Tests):** TOST equivalence hypotheses are adjusted independently within their own family.
2. **Primary Control:** Benjamini-Hochberg (BH) False Discovery Rate at $q = 0.05$.
3. **Sensitivity Control:** Benjamini-Yekutieli (BY) adjustment to audit resilience against arbitrary multi-attribute dependency structures.

---

## 5. Controlled Validation: Local vs. Global Detection

Empirical controlled experiments demonstrate the complementary roles of local gap detection and global fidelity metrics:

1. **Small Conditional Defect (2D: `job = 'blue-collar' & marital = 'single'`, 30 rows / 6.0% of synthetic):**
   - **Local Gap Detection:** Complete deletion is detected with $p_{\text{adj}} = 8.11 \times 10^{-10}$ (`statistically_supported_missing`). 75% downsampling is detected with $p_{\text{adj}} = 2.57 \times 10^{-3}$ (`statistically_supported_divergence`).
   - **Global Fidelity Metrics:** Mean categorical TVD shift is $+0.0064$, TVD(`job`) shift is $+0.0229$, and TVD(`marital`) shift is $+0.0354$. These shifts are smaller than ordinary sampling fluctuations ($< 0.03$). Global fidelity metrics cannot detect this localized defect.
2. **Large Marginal Defect (1D: `housing = 'no'`, 230 rows / 46.0% of synthetic):**
   - **Local Gap Detection:** Complete deletion is detected with $p_{\text{adj}} = 6.95 \times 10^{-70}$ (`statistically_supported_missing`).
   - **Global Fidelity Metrics:** TVD(`housing`) shifts from $0.0260$ to $0.4481$ ($+0.4221$), and mean TVD shifts by $+0.0471$. Both local detection and global fidelity successfully flag this large marginal shift.

---

## 6. Calibration Scope & Scientific Non-Claims

1. **Calibration Diagnostic Limits:**
   - A 50-resample null calibration on holdout partitions characterizes empirical resampling variability under the real-versus-real null.
   - Observing zero false discoveries demonstrates conservative behavior under the empirical distribution, but **does not constitute mathematical proof of nominal 5% FDR control** across all arbitrary population distributions.
2. **Downstream Utility Associations (TSTR):**
   - Performance drops in downstream ML classifiers (Train on Synthetic, Test on Real) under controlled knockouts are reported as **empirical associations**, not universal causal laws.
   - Observational gaps between synthetic and real data reflect generative artifacts; they should not be conflated with interventional or causal effects without formal identification assumptions.
3. **Aggregate Index Caveats (GFI):**
   - Module 1 computes a bounded mean **Global Fidelity Index (GFI, 0–100)** strictly as an aggregate summary alongside separate worst-case, missingness, relationship, rare-category, and domain-integrity disclosures.
   - GFI is **not** a percentage of authenticity, is sample-size dependent, excludes missingness shifts and local subgroup absence, and cannot guarantee the absence of severe defects. Module 2 reports subgroup gaps individually with explicit effect sizes, confidence intervals, and multiplicity-adjusted p-values.
4. **Adversarial Statistical Limits (Phase 10–11):**
   - Fixed-test-set paired bootstrap CIs for Module 4 subgroup `ΔF1` omit training-split variance (`SE_emp / SE_boot = 1.05–1.45`), causing undercoverage (`0.81–0.85`) and residual RF false positives (`0.08`) under imbalanced (`15%`) targets.
   - Within-sample centered permutation correlation tests show FPR inflation under strong nonlinear monotonic curvature (`monotonic_exp_H0`: Pearson `0.20`, Spearman `0.12`) and miss symmetric non-monotonic relationships (`y = x²`, power `0.01–0.10`).
   - Pairwise M1/M3 metrics cannot detect pure higher-order interactions (e.g., 3-way XOR) or tiny-minority conditional label inversions.

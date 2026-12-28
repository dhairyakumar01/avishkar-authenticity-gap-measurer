# Avishkar — Stage 2: Scientific Calibration & Statistical Validation Report

**Date:** 2026-12-28 (UTC run timestamp: `2026-12-28T10:36:23Z`)  
**Repository:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer` (`main` @ `170e170a1800a98cf5eda12cc9c7b82625c0af10`, built on Stage 1 verified baseline `410 passed, 1 deselected, 17 warnings`)  
**Experiment Script:** [run_stage2_calibration.py](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/run_stage2_calibration.py) (`167.38s` total runtime; zero production source modifications)  
**Raw Outputs:** [results_stage2.json](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/results_stage2.json) | [m1_dose_response.csv](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/m1_dose_response.csv) | [m2_power_grid.csv](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/m2_power_grid.csv)  
**Plots:** [fig1_m1_dose_response_saturation.svg](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/fig1_m1_dose_response_saturation.svg) | [fig2_m2_rare_omission_power.svg](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/fig2_m2_rare_omission_power.svg) | [fig3_m3_pearson_if_calibration.svg](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/fig3_m3_pearson_if_calibration.svg) | [fig4_m4_subgroup_flip_detection.svg](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/fig4_m4_subgroup_flip_detection.svg)

---

## 1. Executive Summary

This empirical calibration campaign ran controlled Monte Carlo experiments across **Modules 1–4** without altering any metric definitions, thresholds, or estimators in production code. Every empirical rate is reported with a **Wilson score 95% binomial confidence interval**.

### Three Major New Empirical Findings (Reproduced & Root-Caused)

1. **`CAL-D01` (HIGH — Module 3 False-Positive Inflation `43.3%` under Null):**  
   On `null_mixed_n400` (`R = 30`, `conf = 200`, `synth = 400`, identical DGP), the full Module 3 pipeline reported `supported_by_evidence >= 1` in **`13 / 30 = 43.3%` (`95% CI [27.4%, 60.8%]`)** of null runs, even though Module 2 BH-FDR itself controlled FWER at **`3.75%–6.25%`**.  
   - **Root cause located verbatim:**
     - [local_gap.py:1863–1865](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/src/authenticity_gap/local_gap.py#L1863-L1865) labels `tier_a2_descriptive` subgroups (explicitly *too small for formal inference*) or `p_adj < 0.10` as `evidence_strength = "Moderate"`.
     - [gap_quantification.py:816–817](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/src/authenticity_gap/gap_quantification.py#L816-L817) promotes **every** `"Moderate"` card directly to `evidence_status = "Supported"`!
2. **`CAL-D02` (MEDIUM — Module 1 `critical_defects` Small-Sample False Alarms `18.3%` at `n = 100`):**  
   Fixed sample-size-independent thresholds (`norm_w >= 0.50`, `tvd >= 0.20`, `corr_diff >= 0.30`) triggered **`11 / 60 = 18.3%` (`95% CI [10.6%, 29.9%]`)** false critical alarms on identical null distributions at `n = 100`, dropping to `0 / 60 = 0.0%` (`[0.0%, 6.0%]`) at `n = 300` and `n = 1000`.
3. **`CAL-D03` (MEDIUM — Studentized Pearson IF Bootstrap Inflates Under Heavy Tails):**  
   At `n = 400`, `R = 60`, `_studentized_boot_corr_diff_p()` controlled `normal_null_r07` (`6.7%`, `[2.6%, 15.9%]`) and `monotonic_exp_null` (`5.0%`, `[1.7%, 13.7%]`) with `100%` power on `r=0.7 → 0.3` (`[94.0%, 100%]`), **but inflated on `heavy_tail_t4_null` (`Student-t, df=4`): `8 / 60 = 13.3%` (`95% CI [6.9%, 24.2%]`, lower bound exceeds nominal `0.05`)**.

### Additional Confirmed Behaviors
- **`CAL-D04` (Module 1 `W_norm` Clipping at `1.0`):** Confirmed across `R = 40` replicates (`global_fidelity.py:1023`). `norm_w_x1` saturates at `1.0000` (`sd = 0.0`) from `Δ = 1.5σ` onward, plateauing composite `GFI` around `85.8–86.5` even as `raw_w_x1` rises cleanly (`1.004 → 1.517 → 2.001 → 2.996`).
- **Module 2 BH/BY FDR & Newcombe 90%/95% CIs are well calibrated** on clean categorical regimes: null FWER `3.75%–6.25%` (BH) and `2.5%` (BY); simultaneous `K=10` (3 alt, 7 null) empirical FDR **`0.020`** (BH) / **`0.005`** (BY) at **`100%` power**; Newcombe Method 10 empirical coverage **`89.5%–92.5%`** (nominal `90%`) and **`93.0%–96.5%`** (nominal `95%`).
- **Module 4 model-family blind spot (`SD-16`) quantified:** On a 20% minority subgroup label flip (`cat == 'C'`, `n=600`, `R=25`), `LogisticRegression` detected decline only **`2 / 25 = 8.0%`** (`[2.2%, 25.0%]`), while `RandomForest` detected **`10 / 25 = 40.0%`** (`[23.4%, 59.3%]`) — 5× higher yet still underpowered at `n_test ≈ 24`.
- **`CAL-D05` (Bonus inspection finding):** `extract_local_reality_coverage_findings()` at [local_gap.py:1984–1989](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/src/authenticity_gap/local_gap.py#L1984-L1989) retains a hardcoded `* 0.45` overlap heuristic when `real_df`/`synth_df` are omitted.

---

## 2. Experimental Design, Seeds & Hypotheses

- **Random seed discipline:** All experiments use explicit `numpy.random.default_rng(seed)` seeds anchored to distinct base offsets: `M1 = 202601`, `M2 = 204000`, `M3 = 208000`, `M4 = 210000`.
- **No threshold tuning performed:** Zero production parameters were adjusted; all evaluations test existing shipped defaults verbatim.
- **Uncertainty quantification:** Binomial rates use Wilson score 95% CIs (`z = 1.959964`). Continuous metrics report `mean`, `sd`, `median`, `q05`, `q95`.
- **Primary metric/threshold map verified in source:**
  - M1 (`global_fidelity.py`): `GFI = 100·[1 - 0.4·W̄_norm - 0.3·TVD̄ - 0.3·CorrErr_F]` (`L375`); `norm_w = min(1.0, W / r_std)` (`L1023`); `critical_defects` triggers on `norm_w >= 0.50` (`L1722`), `tvd >= 0.20` or dropped category `>= 1%` (`L1729–1731`), `|corr_diff| >= 0.30` (`L1761`), `missing_rate_diff >= 0.05` (`L1687/1700`), or synthetic domain violations (`> 0`).
  - M2 (`local_gap.py`): `min_desc_support=10`, `min_infer_support=30`, `equivalence_margin_delta=0.015`, `fdr_q_level=0.05`, `relative_ratio_lower=0.25`, `relative_ratio_upper=4.00` (`L959–967`).
  - M3 (`gap_quantification.py`): `_FDR_Q_LEVEL=0.05`, `_MIN_COHENS_D_SUPPORTED=0.20`, `_MIN_W_NORM_SUPPORTED=0.15`, `_MIN_KS_STAT_SUPPORTED=0.10`, `_MIN_ASSOC_DIFF_SUPPORTED=0.15` (`L31–38`); studentized Pearson IF bootstrap (`L152–245`, `n_boot=299`, adaptive `599`).
  - M4 (`module4/contracts.py`, `subgroups.py`): `test_size=0.2`, `min_subgroup_support=15` (override in experiment for `cat=='C'` tracking; default `30`), `delta_f1 >= 0.08` AND paired-bootstrap 95% CI excluding `0` (`n_boot=400`).

---

## 3. Module 1 — Global Statistical Fidelity Results

### 3.1 Null Distribution & Sample-Size Dependence (`R = 60` per `n`)
- **Null hypothesis:** Real and synthetic are independent draws from `_mixed_sample` (`3` numeric + `1` categorical + binary `y`).

| `n` | `GFI` Mean ± SD | `GFI` `[q05, q95]` | `W̄_norm` Mean | `TVD̄` Mean | `CorrErr_F` Mean | `critical_defects` FPR (`k/n`) | Wilson 95% CI |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `100` | `89.69 ± 1.80` | `[87.10, 92.70]` | `0.1611` | `0.0685` | `0.0605` | **`0.1833` (`11/60`)** | **`[0.1056, 0.2992]`** |
| `300` | `93.74 ± 1.41` | `[91.19, 95.51]` | `0.0975` | `0.0453` | `0.0334` | `0.0000` (`0/60`) | `[0.0000, 0.0602]` |
| `1000` | `96.67 ± 0.65` | `[95.59, 97.61]` | `0.0529` | `0.0221` | `0.0182` | `0.0000` (`0/60`) | `[0.0000, 0.0602]` |

**Interpretation:** `GFI` increases by **`+7.0` points** from `n = 100` to `n = 1000` under the *exact same* null DGP — empirically validating the built-in caveat *"do not compare GFI scores across audits with unequal sample sizes."* Moreover, `critical_defects` has an elevated **`18.3%` false-alarm rate at `n = 100` (`CAL-D02`)**.

### 3.2 Mean-Shift Dose–Response & `W_norm` Clipping (`n = 500`, `R = 40`)
*(See [fig1_m1_dose_response_saturation.svg](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/fig1_m1_dose_response_saturation.svg))*

| `Δσ` on `x1` | `raw_w_x1` Mean ± SD | `norm_w_x1` Mean ± SD | `GFI` Mean ± SD | `severe_numerical_shifts` Power | Wilson 95% CI |
| :---: | :---: | :---: | :---: | :---: | :---: |
| `0.00` | `0.0726 ± 0.0222` | `0.0727 ± 0.0214` | `95.26 ± 0.80` | `0.000` (`0/40`) | `[0.000, 0.088]` |
| `0.25` | `0.2526 ± 0.0632` | `0.2511 ± 0.0642` | `93.49 ± 1.11` | `0.000` (`0/40`) | `[0.000, 0.088]` |
| `0.50` | `0.4959 ± 0.0769` | `0.5029 ± 0.0772` | `90.89 ± 1.19` | `0.475` (`19/40`) | `[0.329, 0.625]` |
| `0.75` | `0.7443 ± 0.0599` | `0.7473 ± 0.0671` | `88.59 ± 0.83` | `1.000` (`40/40`) | `[0.912, 1.000]` |
| `1.00` | `1.0044 ± 0.0608` | `0.9758 ± 0.0411` | `86.53 ± 0.83` | `1.000` (`40/40`) | `[0.912, 1.000]` |
| `1.50` | `1.5174 ± 0.0670` | **`1.0000 ± 0.0000`** | **`85.92 ± 0.84`** | `1.000` (`40/40`) | `[0.912, 1.000]` |
| `2.00` | `2.0005 ± 0.0590` | **`1.0000 ± 0.0000`** | **`86.00 ± 0.83`** | `1.000` (`40/40`) | `[0.912, 1.000]` |
| `3.00` | `2.9958 ± 0.0721` | **`1.0000 ± 0.0000`** | **`85.79 ± 1.13`** | `1.000` (`40/40`) | `[0.912, 1.000]` |

**Key finding (`CAL-D04`):** Clipping `norm_w` at `1.0` destroys magnitude discrimination for shifts `>= 1.5σ`. Severe detection (`>= 0.50`) achieves `47.5%` power right at `0.5σ` and `100%` by `0.75σ`, while composite `GFI` remains `>= 85.8` even at a `3.0σ` shift on `x1`.

### 3.3 Shape, Association, Categorical & Masking Scenarios (`n = 500–1000`, `R = 40`)

| Scenario | `GFI` Mean ± SD | `CorrErr_F` Mean | `critical_defects` Rate | Wilson 95% CI | Interpretation |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `var_x2` | `52.77 ± 3.65` | `0.0000` | `1.000` (`40/40`) | `[0.912, 1.000]` | Strong detection |
| `var_x4` | `41.65 ± 0.78` | `0.0000` | `1.000` (`40/40`) | `[0.912, 1.000]` | Strong detection |
| `skew_exp_vs_normal` | `67.78 ± 3.13` | `0.0000` | **`0.000` (`0/40`)** | `[0.000, 0.088]` | GFI drops markedly (`−27` pts) though `norm_w < 0.50` so `crit=False` |
| `tail_5pct_outlier` | `45.66 ± 4.74` | `0.0000` | `0.800` (`32/40`) | `[0.652, 0.895]` | Sensitive; `20%` below `0.50` cutoff |
| `bimodal_mode_shift` | `46.01 ± 3.74` | `0.0000` | `0.875` (`35/40`) | `[0.739, 0.945]` | Sensitive; `r_std` wide in bimodal mix |
| `corr_null_r07` | `94.92 ± 1.64` | `0.0128` | `0.000` (`0/40`) | `[0.000, 0.088]` | Null controlled |
| `corr_broken_r07_to_0` | `80.37 ± 1.29` | `0.3529` | `1.000` (`40/40`) | `[0.912, 1.000]` | Full power |
| `corr_reversal_r07_to_neg07` | `65.58 ± 1.21` | `0.7013` | `1.000` (`40/40`) | `[0.912, 1.000]` | Full power |
| `quadratic_broken` (`y=x²`) | **`94.16 ± 2.03`** | `0.0354` | **`0.000` (`0/40`)** | `[0.000, 0.088]` | **Confirmed blind spot (`SD-04`)** |
| `xor3_broken` (3-way XOR) | **`97.28 ± 0.93`** | `0.0305` | **`0.000` (`0/40`)** | `[0.000, 0.088]` | **Confirmed blind spot (`SD-05`)** |
| `rare_cat_drop_0.5pct` | `98.18 ± 1.08` | `0.0000` | `0.050` (`2/40`) | `[0.014, 0.165]` | Intentionally below `1%` major-drop rule |
| `major_cat_drop_5pct` | `94.72 ± 0.69` | `0.0000` | `1.000` (`40/40`) | `[0.912, 1.000]` | Full power despite high `GFI` |
| `mask_10col_1_shifted_2sd` | **`88.83 ± 0.42`** | `0.0307` | `1.000` (`40/40`) | `[0.912, 1.000]` | High `GFI`, saved by `critical_defects` |
| `mask_2d_conj_omission` | `81.69 ± 1.10` | `0.3036` | `1.000` (`40/40`) | `[0.912, 1.000]` | Caught via association change |

---

## 4. Module 2 — Local Reality Coverage Results

### 4.1 Null Family-Wise Error Rate (`R = 80` per `n`, 50/50 split)
| `n_total` (`conf_n`) | BH FWER (`q=0.05`) | Wilson 95% CI | BY FWER (`q=0.05`) | Wilson 95% CI | Mean Equivalent Count |
| :---: | :---: | :---: | :---: | :---: | :---: |
| `200` (`100`) | `0.0625` (`5/80`) | `[0.0270, 0.1381]` | `0.0250` (`2/80`) | `[0.0069, 0.0866]` | `0.00` |
| `600` (`300`) | `0.0375` (`3/80`) | `[0.0128, 0.1045]` | `0.0250` (`2/80`) | `[0.0069, 0.0866]` | `0.00` |
| `1200` (`600`) | `0.0500` (`4/80`) | `[0.0196, 0.1216]` | `0.0250` (`2/80`) | `[0.0069, 0.0866]` | `0.00` |

**Note:** At `n <= 1200`, `TOST ±0.015` has zero power to certify equivalence (`mean_equivalent_count = 0.00`) because the 90% Newcombe CI width exceeds `0.030`!

### 4.2 Rare-Category Omission Power Grid (`R = 60` per cell)
*(See [fig2_m2_rare_omission_power.svg](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/fig2_m2_rare_omission_power.svg))*

| `n_total` (`conf_n`) | Prevalence | Supported Missing Power (CI95) | Low-Support Descriptive Rate (CI95) |
| :---: | :---: | :---: | :---: |
| `200` (`100`) | `0.03` | `0.000` (`[0.000, 0.060]`) | `0.000` (`[0.000, 0.060]`) |
| `200` (`100`) | `0.06` | `0.000` (`[0.000, 0.060]`) | `0.017` (`[0.003, 0.089]`) |
| `200` (`100`) | `0.10` | `0.000` (`[0.000, 0.060]`) | `0.217` (`[0.131, 0.336]`) |
| `200` (`100`) | `0.15` | `0.000` (`[0.000, 0.060]`) | `0.833` (`[0.720, 0.907]`) |
| `200` (`100`) | `0.20` | `0.000` (`[0.000, 0.060]`) | `1.000` (`[0.940, 1.000]`) |
| `600` (`300`) | `0.03` | `0.000` (`[0.000, 0.060]`) | `0.200` (`[0.118, 0.318]`) |
| `600` (`300`) | `0.06` | `0.000` (`[0.000, 0.060]`) | `1.000` (`[0.940, 1.000]`) |
| `600` (`300`) | `0.10` | `0.517` (`[0.393, 0.638]`) | `0.483` (`[0.362, 0.607]`) |
| `600` (`300`) | `0.15`–`0.20` | `1.000` (`[0.940, 1.000]`) | `0.000` (`[0.000, 0.060]`) |
| `1200` (`600`) | `0.03` | `0.017` (`[0.003, 0.089]`) | `0.933` (`[0.841, 0.974]`) |
| `1200` (`600`) | `0.06` | `0.867` (`[0.758, 0.931]`) | `0.133` (`[0.069, 0.242]`) |
| `1200` (`600`) | `0.10`–`0.20` | `1.000` (`[0.940, 1.000]`) | `0.000` (`[0.000, 0.060]`) |

**Key takeaway:** With the default `min_infer_support = 30` and 50/50 split, **power requires roughly `n_total × prevalence >= 60`** (`conf_n × prevalence >= 30`). At `n = 200` (`conf = 100`), even a **20%** subgroup completely dropped to `0%` yields **0% confirmatory power** and lands exclusively in `descriptively_missing_low_support`!

### 4.3 Newcombe Method 10 CI Coverage (`n_conf = n_synth = 400`, `R = 200`) & Simultaneous FDR (`K = 10`, `3` Alt, `R = 50`)
- **CI Coverage:**
  - `p = 0.05`: 90% CI = `0.895` (`[0.845, 0.930]`); 95% CI = `0.930` (`[0.886, 0.958]`)
  - `p = 0.10`: 90% CI = `0.910` (`[0.862, 0.942]`); 95% CI = `0.950` (`[0.910, 0.973]`)
  - `p = 0.25`: 90% CI = `0.925` (`[0.880, 0.954]`); 95% CI = `0.965` (`[0.930, 0.983]`)
  - `p = 0.50`: 90% CI = `0.915` (`[0.868, 0.946]`); 95% CI = `0.945` (`[0.904, 0.969]`)
- **Simultaneous Alternatives FDR (`K = 10`, 3 true shifts `0.30 → 0.05`, 7 nulls, `n = 1000`, `R = 50`):**
  - **BH (`q = 0.05`):** mean FDR = **`0.0200`**, mean power = **`1.0000`**
  - **BY (`q = 0.05`):** mean FDR = **`0.0050`**, mean power = **`1.0000`**

---

## 5. Module 3 — Authenticity Gap Quantification Results

### 5.1 Studentized Pearson IF Bootstrap (`n = 400`, `R = 60`, `n_boot = 299/599`)
*(See [fig3_m3_pearson_if_calibration.svg](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/fig3_m3_pearson_if_calibration.svg))*

| Regime | Rejections (`p <= 0.05`) | Rate | Wilson 95% CI | Calibration Status |
| :--- | :---: | :---: | :---: | :--- |
| `normal_null_r07` | `4 / 60` | `0.0667` | `[0.0262, 0.1593]` | Nominal (covers `0.05`) |
| `heavy_tail_t4_null` (`df = 4`) | **`8 / 60`** | **`0.1333`** | **`[0.0691, 0.2417]`** | **Inflated (`CAL-D03`: CI > `0.05`!)** |
| `monotonic_exp_null` (`y = exp(x)`) | `3 / 60` | `0.0500` | `[0.0171, 0.1370]` | Well controlled (`SD-01` fix holds) |
| `alt_r07_to_03` | `60 / 60` | `1.0000` | `[0.9398, 1.0000]` | Full power |

### 5.2 Full M3 Pipeline Scenarios (`R = 30`, `conf = 200`, `synth = 400`)

| Scenario | Any `Supported` Rate (`k/n`) | Wilson 95% CI | Mean Supported Count | Mean `GFI` |
| :--- | :---: | :---: | :---: | :---: |
| **`null_mixed_n400`** | **`0.4333` (`13/30`)** | **`[0.2738, 0.6080]`** | `0.50` | `94.43 ± 0.91` |
| `drop_cat_c_20pct` | `1.0000` (`30/30`) | `[0.8865, 1.0000]` | `1.40` | `89.75 ± 1.01` |
| `cond_shift_catB_2sd` | `1.0000` (`30/30`) | `[0.8865, 1.0000]` | `3.60` | `88.75 ± 1.01` |
| `global_mask_2d_10pct_drop` | `1.0000` (`30/30`) | `[0.8865, 1.0000]` | `2.70` | `88.46 ± 1.33` |
| `sparse_2pct_null` | `0.0000` (`0/30`) | `[0.0000, 0.1135]` | `0.00` | `93.99 ± 2.26` |

**Critical Root-Cause Diagnosis (`CAL-D01`):** A follow-up diagnostic (`task-2109`) confirmed **all 22** false `"Supported"` cards across `null_mixed_n400` were **`Groups less represented`** cards originating from `local_gap.py:1863–1865` (`evidence_strength = "Moderate"` assigned to `tier_a2_descriptive` or `p_adj < 0.10`) blindly promoted to `evidence_status = "Supported"` by `gap_quantification.py:816–817`!

---

## 6. Module 4 — Downstream Predictive Utility Results

### 6.1 Null, Permuted Signal & Minority Label Flip (`n = 600`, `R = 25`, `min_subgroup_support = 15`)
*(See [fig4_m4_subgroup_flip_detection.svg](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/experiments/stage2_calibration/outputs/fig4_m4_subgroup_flip_detection.svg))*

| Scenario | Overall `ΔF1` (Real − Synth) | Overall `ΔROC-AUC` | `cat=='C'` Decline Rate (CI95) | `cat=='C'` 95% CI Covers `0` |
| :--- | :---: | :---: | :---: | :---: |
| `null_LR_n600` | `-0.0025 ± 0.0261` | `-0.0009 ± 0.0121` | `0.04` (`1/25`, `[0.007, 0.195]`) | `0.92` (`23/25`, `[0.750, 0.978]`) |
| `null_RF_n600` | `-0.0078 ± 0.0332` | `-0.0044 ± 0.0335` | `0.00` (`0/25`, `[0.000, 0.133]`) | `1.00` (`25/25`, `[0.867, 1.000]`) |
| `permuted_y_LR_n600` | `+0.1117 ± 0.1032` | **`+0.3300 ± 0.1382`** | — | — |
| `flip_catC_LR_n600` | `+0.0077 ± 0.0284` | `+0.0112 ± 0.0229` | **`0.08` (`2/25`, `[0.022, 0.250]`)** | `0.80` (`20/25`, `[0.609, 0.911]`) |
| `flip_catC_RF_n600` | `+0.0524 ± 0.0473` | `+0.0834 ± 0.0481` | **`0.40` (`10/25`, `[0.234, 0.593]`)** | `0.60` (`15/25`, `[0.407, 0.766]`) |

### 6.2 Sample-Size Sensitivity, Cross-Split Variance (`SD-02`) & Size Matching
- **Null `ΔF1` SD by `n` (LR, `R = 20`):**
  - `n = 150`: `-0.0046 ± 0.0756` (`[q05, q95] = [-0.116, +0.122]`)
  - `n = 300`: `-0.0030 ± 0.0489` (`[-0.059, +0.049]`)
  - `n = 600`: `+0.0011 ± 0.0203` (`[-0.022, +0.038]`)
  - `n = 1200`: `+0.0093 ± 0.0163` (`[-0.014, +0.040]`)
  *(Shows clean `~1/√n` variance shrinkage: `0.0756 → 0.0163` across `8×` sample size!)*
- **Fixed-dataset cross-split variance (`n = 800`, 25 split seeds, balanced target, `cat == 'C'`):**
  - `emp_cross_split_se = 0.0555` vs `median_bootstrap_se = 0.0620` (`ratio = 0.895`). Under balanced classes, the paired test-set bootstrap SE is slightly conservative (`< 1.0×`), reinforcing that the `1.1–1.5×` under-coverage disclosed in `subgroups.py:373` arises specifically under **class imbalance** (not universally).
- **Size-matching (`800` real vs `200` synth, `R = 15`):** `observed_matched_sizes = [200]`, **`all_equal_200 = true`** (`15/15` verified).

---

## 7. Updated Scientific Calibration & Limitations Registry

| ID | Module | Status | Severity | Empirical Evidence | Recommended Stage 3 Action |
| :--- | :---: | :--- | :---: | :--- | :--- |
| **`CAL-D01`** | M2 → M3 | **CONFIRMED DEFECT** | **High** | `null_mixed_n400` M3 FPR = **`43.3%`** (`13/30`, `[27.4%, 60.8%]`); `local_gap.py:1863` + `gap_quantification.py:817` promote `tier_a2_descriptive` / `p_adj < 0.10` to `"Supported"` | **Priority 1:** Restrict `evidence_status = "Supported"` strictly to inferential `p_adj < 0.05` (matching M2), then re-run independent confirmation Monte Carlo! |
| **`CAL-D02`** | M1 | **CONFIRMED CALIBRATION GAP** | **Medium** | `critical_defects` FPR = **`18.3%`** at `n = 100` (`[10.6%, 29.9%]`), `0.0%` at `n >= 300` | Gate or add sample-size uncertainty warning when `n < 200` (do not silently weaken thresholds without separate calibration set) |
| **`CAL-D03`** | M3 | **CONFIRMED TAIL INFLATION** | **Medium** | Pearson IF bootstrap `heavy_tail_t4_null` FPR = **`13.3%`** (`8/60`, `[6.9%, 24.2%]`) | Consider rank/winsorized sensitivity flag or heavier-tail caveat / alternative robust test evaluated on held-out calibration grid |
| **`CAL-D04`** | M1 | **CONFIRMED SATURATION** | **Low–Med** | `norm_w_x1 = 1.0000` (`sd=0.0`) at `Δ >= 1.5σ`; `GFI` plateaus at `~85.8` | Expose unclipped `max_raw_wasserstein_zscore` alongside clipped `W_norm` |
| **`CAL-D05`** | M2 | **FALLBACK HEURISTIC** | **Low–Med** | `local_gap.py:1984–1989` multiplies summed percentages by `0.45` if `real_df`/`synth_df` absent | Mark heuristic explicitly unavailable (`None`) when raw frames absent |
| **`SD-02`** | M4 | Verified context | Low–Med | Balanced `ratio = 0.895` (`25` splits); imbalance caveat remains valid | Keep existing disclosure; optionally add multi-seed evaluation mode |
| **`SD-04` / `SD-05`** | M1 | Re-verified | Known limit | `quadratic_broken` `0/40`, `xor3_broken` `0/40` (`GFI = 94.2, 97.3`) | Keep documented; consider optional distance-correlation / MI screen in future research |
| **`SD-16`** | M4 | Quantified | Known limit | `flip_catC`: LR `8.0%` vs RF `40.0%` (`n=600`, `R=25`) | Encourage running both linear + tree-based families when auditing subgroup utility |

---

## 8. Demonstrated Facts vs Unresolved Hypotheses & Stage 3 Handoff

- **Demonstrated facts:**
  1. M3 `CAL-D01` (`43.3%` null FPR) is a concrete, verified label-promotion mismatch between `local_gap.py:1863` and `gap_quantification.py:817`.
  2. M1 `critical_defects` (`18.3%` FPR at `n = 100`) is sensitive to small-sample noise (`CAL-D02`).
  3. Studentized Pearson IF bootstrap inflates under `t(df=4)` heavy tails (`13.3%`, `CAL-D03`) while holding nominal rates under normal (`6.7%`) and monotonic exponential (`5.0%`) nulls.
  4. M2 BH/BY FDR (`3.75%–6.25%` / `2.5%` null FWER; `0.020` / `0.005` empirical FDR on `K=10`) and Newcombe Method 10 CIs (`89.5%–92.5%` / `93.0%–96.5%`) are empirically well calibrated on clean categorical fixtures.
  5. M4 `ΔF1` variance shrinks cleanly with `n` (`0.0756 → 0.0163`), `size_matching` hits `200` on `15/15` runs, and RF detects 5× more minority flips than LR (`40%` vs `8%`).
- **Unresolved / untested in Stage 2:**
  - M3 `CAL-D01` **after repair** (must be validated on a *separate* fresh seed bank in Stage 3!).
  - Extreme class imbalance (`95/5`), high dimensionality (`p = 50–100`), correlated continuous predictors under `t(df=3)`, and non-synthetic real-world benchmark datasets (already partially covered in prior Phase 10–14 reports).
  - Exact power curves for `TOST ±0.015` at `n = 5,000–50,000` (beyond fast CPU runtime budget).
- **Stage 3 Priority List:**
  1. Fix **`CAL-D01`** (`local_gap.py:1863` & `gap_quantification.py:817`) and verify on a fresh seed bank that M3 null FPR drops from `~43%` to `<= ~7%` without losing alternative detection power (`drop_cat_c_20pct`, `cond_shift_catB_2sd`, `global_mask_2d_10pct_drop`).
  2. Fix **`CAL-D05`** (remove hardcoded `* 0.45` overlap fallback in `local_gap.py:1984–1989`).
  3. Add sample-size warning/caveat for **`CAL-D02`** (`n < 200`), consider unclipped Wasserstein display for **`CAL-D04`**, and evaluate heavy-tail safeguard for **`CAL-D03`**.

---

## 9. Repository & Safety Verification

- **Production source files modified in Stage 2:** **Zero** (`src/` untouched since Stage 1).
- **Fast deterministic pytest suite untouched:** All Stage 2 scripts and outputs live strictly under `experiments/stage2_calibration/`.
- **Production `data/history/`:** **`1,535` directories** (unchanged).
- **Recovery checkpoint (`checkpoint_before_hardening_20261227`):** `LastWriteTime = 2026-10-31 20:14:03` (unchanged).
- **Git commits / pushes / deploys:** **None.**

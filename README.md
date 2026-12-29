# Avishkar — Synthetic-Data Authenticity Gap Measurer

[![Python: 3.11](https://img.shields.io/badge/python-3.11-blue.svg)]()
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)]()
[![Framework: Flask](https://img.shields.io/badge/UI-Flask-lightgrey.svg)]()

> **Avishkar Research Project**: A statistically grounded auditing and evaluation system that discovers, quantifies, and visualizes local representation gaps in tabular synthetic data.

---

## 1. Project Purpose & Scope

Modern synthetic data evaluation predominantly relies on **global statistical fidelity metrics** (e.g., Wasserstein distance, Total Variation Distance, pairwise correlations) or sample-level density estimates. However, generative models frequently suffer from **localized blind spots**: specific multi-attribute subpopulations (e.g. `housing = 'no' ∧ marital = 'married'` or `job = 'retired'`) can be severely depleted or completely missing, even when global marginal distributions appear virtually identical.

The **Synthetic-Data Authenticity Gap Measurer** answers:
1. **Which interpretable subgroups or combinations of attributes are missing or underrepresented?**
2. **How large are the representation gaps?**
3. **Which findings have sufficient statistical evidence?**
4. **Which differences are practically meaningful?**
5. **How much apparent discrepancy could arise from ordinary sampling variation?**
6. **Can the detector recover deliberately introduced gaps in controlled experiments?**
7. **Can local analysis reveal failures that global fidelity metrics do not adequately characterize?**
8. **Does a detected gap affect downstream predictive utility in a real-world task?**

> [!IMPORTANT]
> **Primary System Definition:** This project is an **auditing and evaluation system**, not a generative synthesizer. Module 1 reports a bounded mean **Global Fidelity Index (GFI, 0–100)** strictly alongside separate critical-defect warnings (missingness shifts, domain-integrity violations, worst-case column/pair shifts, and rare-category omissions). **GFI is NOT a percentage of authenticity**, is sample-size dependent, and cannot rule out localized subgroup gaps or downstream utility failures.

---

## 2. System Architecture & Module Responsibilities

The system is organized into modular, test-covered components:

```
src/authenticity_gap/
├── __init__.py                     # Clean package exports
├── data_preparation.py             # Module A: Loading, profiling, literal 'unknown', schema compatibility
├── synthetic_generation.py         # Module B: 80/20 train/holdout split, SDV Gaussian Copula fitting & sampling
├── global_fidelity.py              # Module C: Marginal Wasserstein/TVD, correlation matrix shifts, sentinels
├── local_gap.py                    # Module D: Candidate mining, parallel inference, TOST, BH/BY FDR
├── pdays_experiment.py             # Controlled Experiment: Two-part semi-continuous sentinel analysis
├── module4/                        # Authoritative Module 4 downstream utility engine (RandomForest / LogisticRegression)
├── report/                         # Module 5 evidence-based PDF audit report generator (ReportLab)
└── run_controlled_experiments.py   # Automated reproducible evaluation & validation benchmark
```

```mermaid
flowchart TD
    Raw[Raw Bank Marketing Data\ndata/raw/bank-full.csv\n45,211 rows] --> ModA[Module A: Data Preparation\nProfile, Sentinel Audit & Schema Check]
    ModA --> Split[Module B: Stratified 80/20 Split]
    Split --> Train[real_train.csv\n36,168 rows]
    Split --> Holdout[real_holdout.csv\n9,043 rows]
    
    Train --> Gen[Gaussian Copula Synthesizer]
    Gen --> Synth[synthetic.csv\n500 rows]

    Train --> Mine[Module D: Candidate Mining & Discretization\nFrozen Schema: 2,267 candidates]
    
    Synth --> ModC[Module C: Global Fidelity\nWasserstein, TVD, Associations, Sentinels]
    Holdout --> ModC

    Mine --> ModD[Module D: Local Authenticity Gap Evaluation\nParallel Inference: Gap Fisher/Score + TOST Equivalence]
    Holdout --> ModD
    Synth --> ModD

    ModD --> App[Flask Web Dashboard\nauthenticity_gap/web/app.py]
    ModC --> App
```

---

## 3. Dataset Provenance & Split Roles

Evaluated against the canonical **Bank Marketing Dataset** (UCI Machine Learning Repository):

| Dataset Artifact | File Path | Row Count | Column Count | Methodological Role |
| :--- | :--- | :---: | :---: | :--- |
| **Raw Dataset** | `data/raw/bank-full.csv` | 45,211 | 17 | Unmodified source data (semicolon-delimited). |
| **Real Training Split** | `data/processed/real_train.csv` | 36,168 | 17 | **Training Only:** Used to fit synthetic generators, estimate quantile cutoffs, and mine candidate subgroups. **Never evaluated.** |
| **Real Holdout Split** | `data/processed/real_holdout.csv` | 9,043 | 17 | **Independent Reference:** Preserved strictly for evaluation. Zero leakage into candidate mining or model tuning. |
| **Synthetic Dataset** | `data/processed/synthetic.csv` | 500 | 17 | Tabular synthetic sample generated by SDV Gaussian Copula under seed 42. |

---

## 4. Key Empirical Findings

### A. Local Gap Detection on Baseline Synthetic Data (2,267 Subgroups Evaluated)
* **`statistically_supported_missing`:** **11 subgroups** completely vanished in synthetic data with statistical significance under FDR control ($p_{adj} < 0.05$).
* **`statistically_supported_underrepresented`:** **96 subgroups** suffered severe relative depletion ($RR \le 0.25$, $> 75\%$ loss of representation).
* **`statistically_supported_overrepresented`:** **59 subgroups** suffered severe artificial inflation ($RR \ge 4.00$).
* **`statistically_supported_divergence`:** **297 subgroups** had statistically significant shifts outside practical equivalence bounds.
* **`statistically_supported_equivalence`:** **393 subgroups** were statistically confirmed equivalent within practical margin $\delta = \pm 1.5\%$ via exact Newcombe TOST.
* **`indeterminate_evidence`:** **661 subgroups** could not be definitively classified as different or equivalent due to sampling variance at $N_{synth}=500$, proving the necessity of distinguishing inconclusive evidence from true equivalence.

### B. Controlled Ground-Truth Defect Recovery Benchmark
1. **Defect A: Small Conditional 2D Defect (`job = 'blue-collar' & marital = 'single'`, 30 rows / 6.0% of synthetic):**
   * **100% Deletion (Knockout):** Local detector recovered the missingness with $p_{adj} = 8.11 \times 10^{-10}$ (`statistically_supported_missing`).
   * **75% Downsampling:** Local detector recovered the underrepresentation with $RR = 0.365$ and $p_{adj} = 2.57 \times 10^{-3}$ (`statistically_supported_divergence`).
   * **Comparison with Global Metrics:** Global mean categorical TVD shifted by only $+0.0064$, TVD(`job`) shifted by $+0.0229$, and TVD(`marital`) shifted by $+0.0354$. Global fidelity metrics show practically no change ($< 0.025$, within sampling noise). **Local gap detection succeeds where global metrics fail to flag the defect.**
2. **Defect B: Large Marginal 1D Defect (`housing = 'no'`, 230 rows / 46.0% of synthetic):**
   * **100% Deletion (Knockout):** Local detector recovered missingness with $p_{adj} = 6.95 \times 10^{-70}$ (`statistically_supported_missing`).
   * **80% Downsampling:** Local detector recovered underrepresentation with $RR = 0.321$ and $p_{adj} \approx 0.00$.
   * **Comparison with Global Metrics:** Global TVD on `housing` shifted by $+0.4221$. Both local detection and global fidelity flag this large marginal shift.

### C. Downstream Predictive Utility
- **Precomputed Bank Marketing Benchmark Artifact (`utility_results.json`, 3 seeds: 42, 123, 999)** predicting `y` ('yes' vs 'no') on `real_holdout.csv` using `HistGradientBoosting` (`36,168` real vs `500` synthetic training rows — asymmetric training sizes; not directly comparable with custom `Module4Evaluator` runs):
- **Custom Web Audit Module 4 Engine (`src/authenticity_gap/module4/`):** Uses `Module4Evaluator` with **only `RandomForest` and `LogisticRegression`** (`lightgbm` is not installed/supported), shared held-out real test split, independent training-only preprocessing (`StandardScaler` enabled for `LogisticRegression`), strict target/feature validation, size-matched subsampling on **both** sides, and collision-resistant provenance overlap checks. Overall utility delta reports `TSTR − TRTR`; subgroup utility gap reports `Real − Synthetic`.
- **Custom Web Audit Discovery vs. Confirmation:** When `N_real >= max(100, 2 * max(min_support, 20))`, custom web audits split real data 50/50 into disjoint **discovery** (schema & mining) and **confirmation** (evaluation & BH/BY FDR) partitions. Smaller datasets run explicitly labeled **`EXPLORATORY — IN-SAMPLE ONLY`**.

| Training Regime | Balanced Accuracy | Macro F1 | ROC-AUC | PR-AUC (Average Precision) |
| :--- | :---: | :---: | :---: | :---: |
| **1. Real Training Data (TRTR Benchmark)** | **0.7074 ± 0.0027** | **0.7594 ± 0.0031** | **0.9312 ± 0.0008** | **0.6238 ± 0.0005** |
| **2. Synthetic Control Baseline (TSTR)** | **0.5029 ± 0.0000** | **0.4907 ± 0.0000** | **0.7348 ± 0.0000** | **0.2560 ± 0.0000** |
| **3. Synthetic 2D Knockout (TSTR-2D-Gap)** | **0.5028 ± 0.0000** | **0.4906 ± 0.0000** | **0.7127 ± 0.0000** | **0.2388 ± 0.0000** |
| **4. Synthetic 1D Knockout (TSTR-1D-Gap)** | **0.5015 ± 0.0000** | **0.4883 ± 0.0000** | **0.6819 ± 0.0000** | **0.2088 ± 0.0000** |
| **Associated Degradation (2D Gap)** | $-0.0001$ | $-0.0001$ | **$-0.0221$** | **$-0.0172$** |
| **Associated Degradation (1D Gap)** | $-0.0014$ | $-0.0024$ | **$-0.0529$** | **$-0.0472$** |

---

## 5. Research Traceability Table

| Research Foundation | Core Insight / Technique | Module Implementation in Avishkar |
| :--- | :--- | :--- |
| **Alaa et al. (2022)** | Distinguishes sample-level fidelity, coverage, and memorization ($\alpha$-Precision, $\beta$-Recall). | Acknowledges global sample coverage limits; establishes that sample-level metrics do not provide interpretable attribute conjunction gaps. |
| **SynthEval (2025)** | Standardized benchmarking framework for tabular synthetic evaluation. | Adopts standard TSTR (Train on Synthetic, Test on Real) downstream utility protocols; evaluates ROC-AUC and PR-AUC on real holdout test data. |
| **Naeem et al. (2020)** | Density and coverage diagnostic concepts. | Adapted for mixed tabular data by isolating sparse multi-attribute regions without transplanting image-specific distance metrics. |
| **Schuirmann (1987) / TOST** | Two One-Sided Tests for bioequivalence and practical similarity. | Implements parallel equivalence testing ($H_0: |\Delta p| \ge \delta$); bans naive non-significant difference tests from claiming equivalence. |
| **Newcombe (1998)** | Method 10 hybrid score interval for difference of proportions. | Used for asymmetric sample sizes ($N_{ref}=9,043$ vs $N_{synth}=500$) to provide bounded $[-1, 1]$ intervals without Wald breakdown. |
| **Benjamini & Hochberg (1995)** | False Discovery Rate (FDR) control under independent or PRDS tests. | Controls multiple testing across thousands of candidate conjunctions at level $q = 0.05$. |
| **Benjamini & Yekutieli (2001)** | FDR control under arbitrary and complex dependency structures. | Included as a conservative sensitivity check to highlight findings sensitive to overlapping subgroup dependencies. |
| **Efron & Tibshirani (1986)** | Bootstrap and resampling methods for empirical uncertainty. | Implemented in `run_calibration_resampling_diagnostic()` to evaluate empirical null distributions under split-half resampling. |

---

## 6. Installation & Execution Guide

### Prerequisites
- Python 3.11+
- Virtual environment in `.venv`

### Step 1: Install Dependencies
```bash
pip install -r requirements.txt
```

### Step 2: Run the Test Suite (Offline)
```powershell
$env:PYTHONPATH = "src"
pytest tests/ -q --ignore=tests/test_live_render.py -m "not live"
```
*(Latest verified release-candidate run: **`517 passed, 0 failed, 19 warnings`**. Use `AVISHKAR_HISTORY_DIR` pointing to a temp directory for isolated runs.)*

### Step 3: Reproduce Controlled Experiments
```powershell
$env:PYTHONPATH = "src"
python src/authenticity_gap/run_controlled_experiments.py
```

### Step 4: Launch the Flask Dashboard Locally
```powershell
$env:PYTHONPATH = "src"
python -m authenticity_gap.web.app
```
*(Alternatively, run `python wsgi.py` or `gunicorn wsgi:app` which add `src/` automatically. Served at `http://127.0.0.1:5000/`.)*

---

## 7. Screenshots & Verified Real-Dataset Results

### Verified Web Interface Screenshots
| Local Reality Coverage (Module 2) | Downstream Utility (Module 4) |
| :---: | :---: |
| ![Module 2 Local Reality Coverage](docs/screenshots/m2_local_coverage.png) | ![Module 4 Predictive Utility](docs/screenshots/m4_predictive_utility.png) |

| Subgroup Utility Evaluation (Module 4) | Audit History (Separated KPIs) |
| :---: | :---: |
| ![Module 4 Subgroup Utility](docs/screenshots/m4_subgroup_utility.png) | ![Audit History](docs/screenshots/audit_history.png) |

### Additional Verified Real-Dataset Audits (Task 5, Chrome 159)
| Dataset Pair | Shape | GFI (M1) | M2 Formal Defects / Equiv. / Unconfirmed | M4 Target & Positive Class | M4 TRTR → TSTR Macro F1 | M4 Subgroups (Non-Zero `Test n`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Adult Census** (`adult.csv` vs `adult_synthetic.csv`) | `32,561 × 15` | `99.3 / 100` | `58` (`3` overrep, `55` div) / `2,243` / `8` | `income` (`>50K`, explicit) | `0.7871 → 0.7933` (`+0.0062`) | `15 / 15` (`11` evaluated; `Married-civ-spouse & age ≤ 28` drop `+0.0944`) |
| **Banking Additional Full** (`bank-additional-full.csv` vs synthetic) | `41,188 × 21` | *(see Task 6 matrix)* | `466` (`7` underrep, `37` overrep, `422` div) / `2,734` / `0` | `y` (`yes`, auto-default) | `0.7019 → 0.4702` (`−0.2317`) | `15 / 15` (`13` evaluated) |

---

## 8. Implemented Functionality vs. Future Work

**Implemented in this release candidate:**
- Upload, validation (14+ checks including duplicate headers, `?` sentinel detection/normalization, Excel banner rows, schema mismatch), and harmonization for CSV / XLS / XLSX pairs (subject to `15 MB` per-file / `24 MB` total caps).
- Modules 1–4 web analytics (Global Fidelity, Local Reality Coverage with 50/50 discovery/confirmation split, Authenticity Gap Quantification, Downstream Predictive Utility for binary classification with explicit `positive_label` selector and `*_binned` subgroup resolution).
- Audit History with separated formal inferential vs descriptive KPI pills, persistent local disk storage via `AVISHKAR_HISTORY_DIR`, PDF report download (`/api/reports/pdf`), and Module 2–3 JSON export (`/api/reports/download/local_gap_primary_report.json`).
- Offline SDV Gaussian Copula generation module (`src/authenticity_gap/synthetic_generation.py`).

**Not implemented (future work):**
- In-browser SDV synthetic-data generation endpoint/UI (web app audits uploaded real + synthetic pairs only).
- Multiclass classification and regression support in Module 4 (currently returns explicit `Ineligible` notice).
- Markdown report web download route and unified M1–M4 combined JSON export.
- Durable external object/database storage for free-tier cloud deployments.

---

## 9. Production Deployment & Parallel Development

The active web application is **Flask** (`wsgi:app`), served in production via **Gunicorn** inside Docker (compatible with Render, Railway, Fly.io, Cloud Run, and Hugging Face Spaces Docker).

### Deployment Artifacts
- `Dockerfile` & `.dockerignore` — Python 3.11-slim container running `gunicorn wsgi:app --workers 1 --threads 4 --timeout 180`
- `render.yaml` — One-click Render Blueprint (`healthCheckPath: /api/health`, `AVISHKAR_MAX_UPLOAD_MB=15`, `AVISHKAR_MAX_TOTAL_UPLOAD_MB=24`, `AVISHKAR_MAX_ESTIMATED_RAM_MB=180`, `AVISHKAR_MAX_LOADED_SESSIONS=1`)
- `Procfile` — Native Python PaaS command (`web: gunicorn wsgi:app ...`)
- `wsgi.py` — Production WSGI entrypoint with safe upload limits and JSON `413` error handling

### Environment Variables
| Variable | Default | Purpose |
| :--- | :---: | :--- |
| `AVISHKAR_ENV` | *(empty)* | Set to `production` to disable template auto-reload and enable static caching. |
| `AVISHKAR_HISTORY_DIR` | `data/history` | Directory for persisted audit sessions (set before importing `authenticity_gap` for isolated runs/tests). |
| `AVISHKAR_MAX_UPLOAD_MB` | `15` | Per-file upload size limit enforced by both frontend and backend. |
| `AVISHKAR_MAX_TOTAL_UPLOAD_MB` | `24` | Combined payload cap across real + synthetic files. |
| `AVISHKAR_MAX_ESTIMATED_RAM_MB` | `180` | Estimated DataFrame memory admission guard before ingestion. |
| `AVISHKAR_MAX_LOADED_SESSIONS` | `1` (Render) | LRU cap on in-memory session DataFrames. |

> **Persistence & Security Note:** Uploaded custom audits stored in `data/history/` are **ephemeral** on free container tiers unless backed by a persistent disk volume. Do **not** upload confidential or regulated personal data to a publicly accessible demo instance.

### Parallel Two-Workspace Development
- **Main integration / deployment branch:** `main`
- **Scientific / backend workstream:** `scientific-validation`
- **UI/UX workstream (friend's AG workspace):** `ui-redesign`

See [`docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md`](docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md) for the REST API contract and [`FRIEND_UI_UX_HANDOFF.md`](FRIEND_UI_UX_HANDOFF.md) for the quickstart handoff guide.

---

## 10. Explicit Non-Claims & Ethical Constraints

1. **GFI Is Not "% Authenticity":** Module 1's Global Fidelity Index (0–100) is a mean aggregate similarity index over evaluated columns and pairs. It excludes missingness shifts, domain-integrity violations, and localized subgroup absence, and must not be compared across unequal sample sizes.
2. **No Causal Inferences:** Observed representation shifts and downstream utility gaps reflect empirical associations, not causal mechanisms.
3. **No Unsupported Privacy Guarantees:** Authenticity gap detection measures representation fidelity; zero exact record overlap does not prove formal differential privacy ($\epsilon, \delta$) or absence of non-exact memorization.
4. **Validation Scope Limits:** Local offline validation covers **9 distinct real-world datasets across 8 independent domains** (Bank Marketing, Adult Census Income, Breast Cancer Wisconsin, Wine, Student-Por Education, Credit Default Finance, Diabetic Data Healthcare, Chicago 311 Government, and Online Retail). High-cardinality ID/free-text columns should be excluded prior to comparison, and the system does not claim universal cross-domain validity.
5. **Subgroup Uncertainty & Coverage:** Module 4 subgroup warnings require a paired bootstrap 95% CI excluding zero (`ΔF1 ≥ 0.08` and `CI_low > 0`); CI-spanning flags are labeled exploratory. Because the bootstrap resamples fixed held-out test rows only, it omits training-split variance (`SE_emp / SE_boot = 1.05–1.45`), yielding `0.81–0.85` empirical coverage and up to `0.08` RF false-positive rate under imbalanced (`15%`) targets in controlled null simulations.
6. **Correlation & Higher-Order Blind Spots:** The within-sample centered permutation correlation test exhibits FPR inflation under strong exponential curvature (`monotonic_exp_H0`: Pearson `0.20`, Spearman `0.12`) and quadratic dependence (Spearman `0.10`). Global pairwise checks also miss pure higher-order interactions (e.g., 3-way XOR), symmetric non-monotonic curves (`y = x²`), and tiny-minority conditional target flips.

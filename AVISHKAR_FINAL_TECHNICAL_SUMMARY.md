# Avishkar — Final Technical Summary

**Project:** Avishkar — The Oblivion's Synthetic-Data Authenticity Gap Measurer  
**Repository:** `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer`  
**Stack:** Python `3.11.3`, Flask `3.1.3`, Pandas `2.3.3`, NumPy `2.4.6`, SciPy `1.17.1`, scikit-learn `1.9.1`, ReportLab `5.1.0`, SDV `2.0.0`, Vanilla JS / Chart.js, Docker / Gunicorn

---

## What It Does

Avishkar evaluates synthetic tabular data against a real reference dataset across **four analytical modules** plus **reporting**, designed to expose localized omissions, conditional-relationship distortions, domain-rule violations, and subgroup predictive utility losses that aggregate similarity scores can conceal:

1. **Module 1 — Global Statistical Fidelity** (`global_fidelity.py`): Numerical Wasserstein-1 & clipped normalized Wasserstein (`min(1.0, W / σ_real)`), categorical TVD with dropped/novel tracking, Pearson/Spearman/Cramér's V association errors, missingness-rate shifts, domain integrity rule checks (separating synthetic violations from real-data anomalies), and composite `GFI ∈ [0, 100]` guarded by `critical_defects`.
2. **Module 2 — Local Reality Coverage** (`local_gap.py`): Disjoint 50/50 discovery/confirmation split (`n >= 100`; explicitly flagged `exploratory_in_sample` when `n < 100`), discovery-fitted frozen discretization with sentinel isolation, 1D/2D candidate mining, inferential support tiers (`min_desc_support=10`, `min_infer_support=30`), Fisher/two-proportion score tests + Newcombe Method 10 TOST (`±0.015`), and BH/BY FDR adjustment (`q = 0.05`).
3. **Module 3 — Authenticity Gap Quantification** (`gap_quantification.py`): Synthesizes subgroup representation gaps (strictly promoting only inferential BH-FDR `p_adj < 0.05` `"Strong"` cards to `"Supported"` after Stage 3 `CAL-D01` fix), numeric shifts, pairwise relationship changes (studentized Pearson influence-function bootstrap + ranked Spearman permutation), and domain-rule violations.
4. **Module 4 — Downstream Predictive Utility** (`module4/`): Authoritative binary classification engine (`RandomForest` and `LogisticRegression`) comparing TRTR vs TSTR with strict target compatibility checks, explicit positive-class selection, dual-sided size-matched training (`min(n_real_train, n_synth_train)`), exact-record overlap provenance audit, and subgroup paired-bootstrap 95% CIs (`delta_f1 >= 0.08` and `CI_low > 0`).
5. **Module 5 — Reporting** (`report/pdf_generator.py`, `report/audit_report.py`): ReportLab PDF reports without hardcoded fallback metrics (preserving valid zeros and explicit unavailable states) and Markdown/JSON export contracts.

---

## Verified Capabilities & Empirical Evidence

- **Automated Offline Test Suite:** `412 passed, 1 deselected, 17 warnings in 163.70s` (including `68` scientific adversarial tests in `tests/scientific_adversarial/`, `11` Stage 1 regression-closure tests, and `2` `CAL-D01` promotion tests), with full pytest isolation from production `data/history/` (`1,535` directories preserved).
- **Hardened Engineering & Security Invariants:** Complete cache invalidation on mapping/exclusion/type-conversion/dataset-replacement mutations, CSV overwrite on dataset updates, harmonized DataFrame sync, confirmation-split integrity across M2/M3 cache misses (refusing silent full-data fallback), persisted `FAILED` state & clean retry recovery, HTTP `400` client errors for schema mismatch, strict `session_id` allowlist/containment, and `is_relative_to()` + null-byte protection on cached reference paths.
- **Stage 2 & Stage 3 Empirical Calibration Highlights (Wilson 95% CIs):**
  - M2 BH/BY null FWER: `3.75%–6.25%` / `2.5%`; simultaneous `K=10` (3 alt) FDR: `0.020` / `0.005` at `100%` power; Newcombe 90%/95% CI coverage: `89.5%–92.5%` / `93.0%–96.5%`.
  - M3 `CAL-D01` fix verified on fresh independent seeds (`base_seed=990000`, `R=40`): null FPR reduced from **`43.3%` (`13/30`) → `7.5%` (`3/40`)** while retaining **`100%` (`40/40`)** power on `drop_cat_c_20pct`, `cond_shift_catB_2sd`, and `global_mask_2d_10pct_drop`.
  - M4 size-matching verified `15/15` (`200` vs `200`); `ΔF1` null SD drops cleanly with `n` (`0.0756` at `n=150` → `0.0163` at `n=1200`).

---

## Known Limitations (Stated Honestly)

- **Scientific / Statistical:** `GFI` is sample-size dependent and not a percentage of authenticity; `norm_w` clips at `1.0` (`>= 1.5σ` plateaus `GFI`); M1 `critical_defects` shows `18.3%` false alarms at `n = 100`; studentized Pearson IF bootstrap inflates to `13.3%` under `t(df=4)` heavy tails; pairwise metrics miss symmetric non-monotonic curves (`y=x²`) and 3-way XOR; linear LR misses minority conditional label flips more often than RF (`8%` vs `40%`); Module 4 supports binary classification only; exact-record overlap = 0 does not prove differential privacy.
- **Workflow / UI / Security (for controlled demo use only):** Hugging Face Path B contract mismatches (`WF-D01`–`D03`), messy Excel banner-row header detection (`WF-D08`), duplicate CSV header check (`WF-D09`), backend hard-blocker gate (`WF-D07`), unverified live browser E2E, frontend `.innerHTML` XSS surface (`SEC-D03`), absence of authentication (`SEC-D04`), HTTP security headers (`SEC-D06`), single-worker synchronous execution, and ephemeral Render Free Tier storage.
- **Recommended Positioning:** Ready for **controlled local demonstrations, research presentations, and technical portfolios** with candid discussion of documented statistical bounds and open engineering roadmap items. Not yet hardened for public multi-tenant or regulated sensitive-data production.

# Avishkar — Final Release Readiness Report

**Date:** 2026-12-28 (local time `16:50+05:30`)  
**Repository:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer`  
**GitHub:** `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer` (`PUBLIC`)  
**Live Render URL:** `https://avishkar-authenticity-gap-measurer.onrender.com`  
**Base Commit:** `main` @ `170e170a1800a98cf5eda12cc9c7b82625c0af10` (no tags, no `.github/` CI workflows; **zero commits, pushes, or deploys performed**)  
**Production `data/history/`:** `1,535` directories (unchanged)  
**Recovery Checkpoint:** `checkpoint_before_hardening_20261227` (`LastWriteTime: 2026-10-31 20:14:03`, unchanged)

---

## 1. Executive Summary

Release preparation brought the verified post-Stage-3 implementation, scientific calibration artifacts, reproducibility metadata, dependency snapshot, and final test evidence into a consistent release-candidate state without altering production methodology, discarding work, committing, pushing, or deploying.

- **Scientific Artifact Consistency (Task A):** Preserved historical pre-`CAL-D01` `experiments/stage2_calibration/outputs/` (`43.3%` M3 null FPR) untouched, eliminated `PYTHONHASHSEED`-dependent `hash(name)` seeding in `run_stage2_calibration.py`, and generated versioned **`experiments/stage2_calibration/outputs_post_cal_d01/`** (`168.09s`, `task-2209.log`) with full provenance metadata (`git_head`, `src_working_tree_dirty`, `cal_d01_status`, `python_version`, `os`, `seed_derivation`), 3 CSVs, and 5 SVGs.
  - **Key scientific update (`CAL-D03`):** Under deterministic `sha256` seeds (`R = 60`), `heavy_tail_t4_null` dropped from `8/60 = 13.3%` to **`3/60 = 5.0%` (`[1.7%, 13.7%]`)** — demonstrating that at `R = 60`, `CAL-D03` is **inconclusive / uncertain due to binomial sampling variance** rather than confirmed systematic inflation!
  - **Post-`CAL-D01` M3 pipeline verified across two independent seed banks:** `3/30 = 10.0%` (`[3.5%, 25.6%]`, `outputs_post_cal_d01`) and `3/40 = 7.5%` (`[2.6%, 19.9%]`, `task-2143.log`), both retaining **`100%` power** on all 3 tested alternatives (vs pre-fix `13/30 = 43.3%`).
- **Reproducibility Metadata (Task B):** Updated [docs/reproducibility_manifest.json](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/docs/reproducibility_manifest.json) to `schema_version: 1.1`, `git_baseline_head: 170e170a1800a98cf5eda12cc9c7b82625c0af10`, exact installed versions of all 15 core packages, `CAL-D01` gate, external services, and post-fix reference ranges. Added **`requirements.lock.txt`** (`77` pinned packages from `pip freeze`) without altering `requirements.txt`.
- **Full Offline Verification (Task C):** **`412 passed, 1 deselected, 17 warnings in 167.70s (0:02:47)`** (`task-2226.log`, exit `0`).
- **Local Browser E2E (Task D):** **Blocked / Not verified** — Chrome DevTools remote debugging inactive (`ENOENT: DevToolsActivePort`) and neither `playwright` nor `selenium` is installed in `.venv`. Isolated Flask daemon on port `5005` was stopped cleanly.
- **Render Production Probe (Task E):** **`HTTP 200` in `24.71s`** (`{"max_upload_mb":50,"service":"avishkar-authenticity-gap-measurer","status":"ok"}`, `task-2195.log`) — confirms the earlier `20s` timeout was **Render Free Tier cold-start spin-down**, and confirms the live app is still on committed `170e170` (**does NOT include local Stage 1–3 fixes**).

---

## 2. Verified Source Revision & Git Working-Tree State

- **Branch / HEAD:** `main` @ `170e170a1800a98cf5eda12cc9c7b82625c0af10`
- **Remote:** `origin` → `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer.git`
- **Tags:** None. **CI Workflows (`.github/`):** None.
- **Staged changes (`git diff --cached --stat`):** Empty.
- **Cumulative modified tracked files (`7 files changed, 259 insertions(+), 62 deletions(-)`):**
  - `docs/reproducibility_manifest.json` (`33 +-`) — **updated in this phase**
  - `src/authenticity_gap/gap_quantification.py` (`4 +-`) — `CAL-D01`
  - `src/authenticity_gap/local_gap.py` (`6 +-`) — `CAL-D01`
  - `src/authenticity_gap/report/audit_report.py` (`10 +-`) — `WF-D20`
  - `src/authenticity_gap/web/routes.py` (`14 +-`) — `WF-D11`, `SEC-D01`/`WF-D28` (+ null-byte guard)
  - `src/authenticity_gap/web/services.py` (`244 +-`) — `WF-D04`–`06`, `WF-D16` (+ M2 cache miss & silent-fallback refusal), `WF-D21`, `SEC-D02`, `UJ-D02`
  - `tests/test_web_api.py` (`10 +-`) — 2 assertions updated `== 500 → == 400` (`WF-D11`)
- **Files added in this phase:**
  - `requirements.lock.txt` (`77` pinned lines)
  - `experiments/stage2_calibration/outputs_post_cal_d01/` (`9` files: JSON, 3 CSVs, 5 SVGs)
  - `AVISHKAR_FINAL_RELEASE_READINESS_REPORT.md` (this report)
- **Script updated in this phase:**
  - `experiments/stage2_calibration/run_stage2_calibration.py` (replaced 4 `hash(name)` calls with deterministic `sha256` offset; added `--output-dir`, `--cal-d01-status`, `provenance` block, `m3_pipeline_summary.csv`, `fig5_m3_pipeline_post_cal_d01.svg`).

---

## 3. Scientific Artifacts Regenerated vs Preserved

| Artifact Directory | Status | Key Result (`null_mixed_n400` M3 FPR) | Provenance |
| :--- | :--- | :---: | :--- |
| `experiments/stage2_calibration/outputs/` (`7` files) | **Preserved untouched (historical)** | `13/30 = 43.3%` (`[27.4%, 60.8%]`) | Pre-`CAL-D01` baseline (`16:06:23`, `PYTHONHASHSEED`-dependent) |
| `experiments/stage2_calibration/outputs_post_cal_d01/` (`9` files) | **Newly generated** | **`3/30 = 10.0%` (`[3.5%, 25.6%]`)** | Post-`CAL-D01` (`16:46:19`, `sha256` seeds, `git_head=170e170`, `src_working_tree_dirty=true`) |
| `task-2143.log` (independent fresh-seed check) | **Preserved** | **`3/40 = 7.5%` (`[2.6%, 19.9%]`)** | Post-`CAL-D01`, `base_seed=990000`, `R=40` |

**Post-`CAL-D01` `results_stage2_post_cal_d01.json` Highlights:**
- **M1:** `null_by_n` `critical_fpr`: `n=100` `18.3%` (`11/60`, `[10.6%, 29.9%]`), `n=300/1000` `0.0%` (`[0.0%, 6.0%]`). `mean_shift`: `raw_w_x1` `0.073 → 2.996` while `norm_w_x1` saturates at `1.000` (`>= 1.5σ`, `GFI ~85.8–86.0`). `quadratic_broken` `0/40`, `xor3_broken` `0/40`, `major_cat_drop_5pct` `40/40`.
- **M2:** Null FWER: BH `3.75%–6.25%`, BY `2.5%` (`R=80`). Simultaneous `K=10` (3 alt, `R=50`): BH FDR `0.020`, BY FDR `0.005`, power `1.000`.
- **M3:** `pearson_if_bootstrap` (`R=60`): `normal_null_r07 = 5.0%` (`3/60`), `heavy_tail_t4_null = 5.0%` (`3/60`), `monotonic_exp_null = 0.0%` (`0/60`), `alt_r07_to_03 = 100%` (`60/60`). Full pipeline (`R=30`): `null_mixed_n400 = 10.0%` (`3/30`), `drop_cat_c_20pct = 100%`, `cond_shift_catB_2sd = 100%`, `global_mask_2d_10pct_drop = 100%`, `sparse_2pct_null = 0.0%`.
- **M4:** `flip_catC` (`n=600`, `R=25`): LR `4.0%` (`1/25`) vs RF `40.0%` (`10/25`). `SD-02` balanced split ratio `0.895` (`25` splits). `size_matching` `15/15` (`200`).

---

## 4. Full Offline Test Suite Result (`task-2226.log`)

- **Command:** `$env:PYTHONPATH = '...\src'; .\.venv\Scripts\python.exe -m pytest -k "not huggingface_discovery" -q -rs`
- **Exit Code:** `0`
- **Result:** **`412 passed, 1 deselected, 17 warnings in 167.70s (0:02:47)`**
- **Warnings (unchanged, benign):** `9 × sklearn` `all_na` median imputer (`test_D15`), `7 × sdv` `save_to_json` recommendation, `1 × scipy` catastrophic cancellation precision loss (`test_s3a_d2_real_data_anomaly_not_blamed_on_synthetic`).
- **Prior transient stall (`task-2149.log`):** Occurred once near test `409/412`, could not be reproduced in `task-2158`, `task-2162`, or `task-2226` — documented as an isolated, non-reproduced stall.

---

## 5. Browser E2E & Production Deployment Verification

- **Browser E2E:** **Not verified.** Subagent returned `ENOENT: ...\Google\Chrome\User Data\DevToolsActivePort` (Chrome remote debugging disabled) and neither `playwright` nor `selenium` is installed in `.venv`. Isolated Flask server (`127.0.0.1:5005`) was stopped cleanly.
- **Render Production (`task-2195.log`):** `GET https://avishkar-authenticity-gap-measurer.onrender.com/api/health` returned **`HTTP 200` in `24.71s`** (`{"max_upload_mb":50,"service":"avishkar-authenticity-gap-measurer","status":"ok"}`). Live deployment is healthy once woken from Free Tier spin-down, runs committed `170e170`, and does **not** yet include the local Stage 1–3 fixes. **No redeploy was performed** (requires explicit commit/push/authorization).

---

## 6. Release Limitations Register

| ID / Item | Classification | Use-Case Impact |
| :--- | :--- | :--- |
| `CAL-D01` (M2→M3 descriptive/borderline promotion) | **Fixed and tested** | Closed (`test_cal_d01_m3_promotion.py`, `task-2143.log`, `outputs_post_cal_d01/`) |
| `WF-D04`, `WF-D05`, `WF-D06`, `WF-D11`, `WF-D16`, `WF-D20`, `WF-D21`, `SEC-D01`, `SEC-D02`, `UJ-D02` | **Fixed and tested** | Closed (`tests/scientific_adversarial/`, `tests/test_stage1_regression_closure.py`) |
| `CAL-D02` (M1 `critical_defects` `18.3%` FPR at `n = 100`) | **Known limitation** | Caveat required on small (`n < 200`) datasets |
| `CAL-D03` (Pearson IF under `t(df=4)` heavy tails) | **Known limitation / Inconclusive** | Observed `13.3%` (`task-2094`) and `5.0%` (`task-2209`) at `R=60`; needs `R >= 500` |
| `CAL-D04` (`norm_w` clips at `1.0` above `1.5σ`) | **Known limitation** | `GFI` plateaus above `1.5σ`; raw Wasserstein stays linear |
| `CAL-D05` (`* 0.45` overlap fallback when raw DFs omitted) | **Known limitation** | Only triggers if `real_df`/`synth_df` omitted from `extract_local_reality_coverage_findings` |
| `SD-04` (`y=x²`), `SD-05` (3-way XOR), `SD-16` (LR minority flip `4–8%` vs RF `40%`), low TOST `±0.015` power at `n<=1200` | **Known limitation** | Documented methodological boundaries |
| `WF-D01`–`D03` (Hugging Face Path B contract broken) | **Release blocker (Path B)** | Does not affect local CSV/XLSX Path A |
| `WF-D07` (backend blocker bypass), `WF-D08` (XLS banner), `WF-D09` (dup CSV), `WF-D19` (`+Inf`), `ING-D01`/`D03` | **Known limitation / Blocker for messy uploads** | Use clean single-header CSV/XLSX for demos |
| `WF-D10` (M4/M5 dropdown switch), `WF-D12`–`D15`, `WF-D22`–`D27`, `WF-D29`–`D30` | **Known limitation (UI)** | Coordinate with `ui-redesign` branch |
| `SEC-D03` (`.innerHTML` XSS), `SEC-D04` (no auth/session ownership), `SEC-D05` (raw `str(e)`), `SEC-D06` (no headers/CSRF), `SEC-D07` (`download_name`), single-worker sync, ephemeral Render disk | **Release blocker (public/sensitive multi-tenant)** | Acceptable only for local/controlled demos |
| Live Chrome Browser E2E | **Not tested** | Blocked by Chrome remote debugging / no Playwright |
| Live Render upload/audit post-fix | **Not tested** | Local fixes uncommitted/undeployed |

---

## 7. Release Readiness Verdict by Use Case

| Use Case | Verdict |
| :--- | :--- |
| **Local Demonstration (clean CSV/XLSX)** | **READY** |
| **Portfolio Showcase** | **READY** |
| **Research Presentation (with disclosed caveats)** | **READY (with caveats)** |
| **Publication-Grade Statistical Claims** | **NOT READY** (`CAL-D02`, `CAL-D03` inconclusive at `R=60`, `SD-04`/`05`/`16`, narrow synthetic grids) |
| **Public Multi-Tenant / Sensitive-Data Hosting** | **NOT READY** (`SEC-D03`–`D07`, no auth, ephemeral single-worker hosting) |

---

## 8. Proposed Commit Separation & Commit Message (NOT Executed)

**Should be committed (after owner review):**
- `src/authenticity_gap/gap_quantification.py`, `src/authenticity_gap/local_gap.py`, `src/authenticity_gap/report/audit_report.py`, `src/authenticity_gap/web/routes.py`, `src/authenticity_gap/web/services.py`
- `tests/test_web_api.py`, `tests/test_stage1_regression_closure.py`, `tests/test_cal_d01_m3_promotion.py`, `tests/scientific_adversarial/`
- `docs/reproducibility_manifest.json`, `requirements.lock.txt`
- `experiments/stage2_calibration/` (keeping both historical `outputs/` and versioned `outputs_post_cal_d01/`)
- Stage/release summary reports you want tracked (e.g., `AVISHKAR_FINAL_RELEASE_READINESS_REPORT.md`, `AVISHKAR_FINAL_TECHNICAL_SUMMARY.md`).

**Optional / keep separate (or archive outside code commit):**
- The 10+ verbose intermediate forensic/audit markdown reports in repo root if you prefer keeping the repository root tidy (do **not** delete them — commit in a separate `docs:` commit or leave untracked until curated).

**Proposed Commit Message:**
```text
fix: close Stage 1-3 workflow, security, cache, and CAL-D01 calibration defects

- Restrict M3 'Supported' LRC promotion strictly to inferential BH-FDR p_adj < 0.05 (CAL-D01: null FPR 43.3% -> 7.5%-10.0%, 100% alt power retained)
- Centralize cache invalidation, overwrite CSVs on mutation, sync harmonization on replace, and merge superseded mapping keys (WF-D04..06, WF-D21)
- Preserve confirmation split on M2/M3 cache misses and refuse silent fallback to full real_df (WF-D16)
- Persist FAILED audit state cleanly, clear stale outputs on retry, return HTTP 400 on ValueError, compute true Markdown overlap % (UJ-D02, WF-D11, WF-D20)
- Enforce session_id allowlist/containment (incl. disk loader) and is_relative_to + null-byte guard on cached reference path (SEC-D01, SEC-D02)
- Add 81 permanent regression/adversarial tests (412 passed, 1 deselected offline), deterministic post-CAL-D01 calibration artifacts, requirements.lock.txt, and updated reproducibility manifest
```

*(No version tag is recommended until live browser E2E + Path B/ingestion fixes land, or optionally tag `v0.9.0-demo-rc1` for the verified local demo milestone.)*

---

## 9. Explicit Answers to the 9 Final Questions

1. **Is the local application release-ready?** **Yes** for controlled local demos using clean CSV/XLSX (`412/412` offline tests pass).
2. **Is the portfolio version release-ready?** **Yes** — well-engineered, honestly caveated, and backed by reproducible artifacts and plots.
3. **Is the live Render version verified?** **Health only (`HTTP 200`, `24.71s` cold start)**; it runs `170e170` and does **not** include the uncommitted local Stage 1–3 fixes.
4. **Is the complete browser workflow verified?** **No** — blocked by Chrome remote debugging inactive & no Playwright/Selenium installed.
5. **Are scientific results reproducible?** **Yes for code/experiments** (`sha256` deterministic seeds, `requirements.lock.txt`, updated `reproducibility_manifest.json`); full cross-OS container lock remains unpinned in `requirements.txt`.
6. **Which results remain statistically uncertain?** `CAL-D03` (`heavy_tail_t4_null`: `13.3%` vs `5.0%` at `R=60`), `TOST ±0.015` power at `n <= 1200`, and `M3`/`M4` rates at `R = 25–40` (wide Wilson CIs).
7. **What should be committed?** The 7 modified tracked files + new test files + `requirements.lock.txt` + `experiments/stage2_calibration/` + curated summary reports.
8. **What must remain uncommitted (for now)?** Nothing needs to stay excluded from code; keep `data/history/`, `checkpoint_before_hardening_20261227`, and any uncurated root forensic logs untouched (and do not push/deploy until explicitly approved).
9. **What should happen next?** (1) Review & commit the release candidate; (2) enable Chrome remote debugging or install Playwright for one local E2E pass; (3) push & verify Render redeploy if desired; (4) tackle `WF-D01`–`D03` / `WF-D07`–`D10` / `SEC-D03` in the next focused milestone.

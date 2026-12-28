# Avishkar — Final Pre-Commit Verification Report

**Date:** 2026-12-28 (local time `18:32+05:30`)  
**Repository:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer`  
**Branch / HEAD:** `main` @ `170e170a1800a98cf5eda12cc9c7b82625c0af10` (**zero staged changes, zero commits, zero pushes, zero tags, zero deploys**)  
**Predecessor:** [AVISHKAR_RELEASE_CANDIDATE_INDEPENDENT_AUDIT.md](file:///C:/Users/DHAIRYA/Desktop/AVISHKAR/authenticity-gap-measurer/AVISHKAR_RELEASE_CANDIDATE_INDEPENDENT_AUDIT.md)  
**Production `data/history/`:** `1,535` directories (untouched)  
**Recovery Checkpoint:** `checkpoint_before_hardening_20261227` (`LastWriteTime: 2026-10-31 20:14:03`, untouched)

---

## 1. Exact Changes Made

Only the **two verified hygiene defects** from the independent audit were repaired — zero changes to `src/` or `tests/`:

1. **SVG XML Escaping (`experiments/stage2_calibration/run_stage2_calibration.py`):**
   - Imported stdlib `html`.
   - Escaped all dynamic `<text>` nodes (`title`, `x_label`, `y_label`, legend `label`, bar `lbl`) with `html.escape(..., quote=True)` inside `_write_svg_line_plot()` and `_write_svg_bar_plot()`.
   - Regenerated the 5 SVG plots in **`experiments/stage2_calibration/outputs_post_cal_d01/`** directly from the unchanged saved `results_stage2_post_cal_d01.json` (zero recalculation or seed changes).
   - **Historical `experiments/stage2_calibration/outputs/` was preserved untouched** per preservation policy (avoiding overwriting historical pre-`CAL-D01` evidence).
2. **Lockfile Encoding & Portability Documentation (`requirements.lock.txt`):**
   - Stripped the UTF-8 BOM (`\xef\xbb\xbf`) and wrote clean UTF-8 no-BOM LF (`1,555` bytes, `77` pinned packages unchanged, zero upgrades).
   - Added a 4-line header explicitly noting it is a **Windows Python `3.11.3` snapshot (`pip freeze`), NOT a universal cross-platform lockfile**, and directing Linux/Docker/Render builds to use `requirements.txt` (which carries `gunicorn>=22.0.0; sys_platform != "win32"`).

---

## 2. SVG Validation Results (`VERIFIED`)

Validated via `xml.etree.ElementTree.parse()` on all 5 figures in `experiments/stage2_calibration/outputs_post_cal_d01/`:

| File | XML Valid | Unchanged | Pure XML Escape Only |
| :--- | :---: | :---: | :---: |
| `fig1_m1_dose_response_saturation.svg` | **VERIFIED** | `True` | `True` |
| `fig2_m2_rare_omission_power.svg` | **VERIFIED** | `True` | `True` |
| `fig3_m3_pearson_if_calibration.svg` | **VERIFIED** | `False` (`&` → `&amp;`) | `True` |
| `fig4_m4_subgroup_flip_detection.svg` | **VERIFIED** | `False` (`&` → `&amp;`, `>=` → `&gt;=`) | `True` |
| `fig5_m3_pipeline_post_cal_d01.svg` | **VERIFIED** | `False` (`&` → `&amp;`) | `True` |

*(Historical `outputs/` retains its original unescaped `fig3`/`fig4` untouched to preserve exact historical provenance.)*

---

## 3. Lockfile Encoding & Dependency Strategy (`VERIFIED WITH LIMITATIONS`)

- **BOM Removed:** `LOCK_CLEAN_UTF8_NO_BOM=True` (`77` pinned packages preserved identically, zero local/`-e`/`git+` references).
- **Platform Strategy:**
  - Windows local dev reproduction (`Python 3.11.3`): `requirements.lock.txt` captures the exact active `.venv` freeze.
  - Linux / Docker / Render production: continue using **`requirements.txt`**, which explicitly includes `gunicorn>=22.0.0; sys_platform != "win32"` (no conflicting duplicate declaration added).

---

## 4. Fresh Environment Verification Result (`VERIFIED WITH LIMITATIONS`)

- Isolated temp venv (`%TEMP%\avishkar_precommit_venv311`, deleted after check) created via `.\.venv\Scripts\python.exe -m venv` (`Python 3.11.3`).
- `pip install --dry-run --ignore-installed -r requirements.lock.txt` (`task-2283.log`): **`DRY_RUN_EXIT=0`** — resolved all `77` pinned packages + `setuptools>=77.0.3` cleanly from cache.
- **Limitation:** Full wheel installation, imports, and pytest execution inside a blank container were **not** performed (dry-run only).

---

## 5. Static, Init & Full Offline Test Suite Results (`VERIFIED`)

| Check | Result | Log / Exit |
| :--- | :--- | :--- |
| `git diff --check` | `DIFF_CHECK=0` (only LF→CRLF notices) | `task-2288.log` |
| `py_compile` (9 modified/new `.py` files) | `PY_COMPILE=0` | `task-2288.log` |
| `node --check static/js/{app,api,charts}.js` | `0 / 0 / 0` | `task-2288.log` |
| Flask `create_app()` init | `APP_INIT_ROUTES=33` | `task-2288.log` |
| Cross-process seed determinism (`PYTHONHASHSEED=1` vs `99999`) | `SEED_DET=True 7582 2272` | `task-2288.log` |
| **Full offline pytest suite** (`pytest -k "not huggingface_discovery" -q -rs`) | **`412 passed, 1 deselected, 17 warnings in 180.17s (0:03:00)`** | **`task-2286.log` (exit `0`)** |

*(17 warnings unchanged & benign: 9 `sklearn` `all_na` median imputer in `D15`, 7 `sdv` `save_to_json`, 1 `scipy` catastrophic cancellation.)*

---

## 6. Scientific Artifact Integrity (`VERIFIED`)

- `JSON_UNCHANGED=True` (SHA-256 of `results_stage2_post_cal_d01.json` identical before and after SVG regeneration).
- `PRE_FIX_JSON_INTACT=True` (historical `outputs/results_stage2.json` preserved intact).
- All 3 CSVs in `outputs_post_cal_d01/` unchanged; `CAL-D01` results unchanged (`null_mixed_n400`: `3/30 = 10.0%`, fresh-seed `3/40 = 7.5%`, alternatives `100%`).
- `provenance` block honestly records `git_head: 170e170...` and `src_working_tree_dirty: true`.

---

## 7. Git Status & Diff Summary

- **Branch / HEAD:** `main` @ `170e170a1800a98cf5eda12cc9c7b82625c0af10`
- **Staged changes (`git diff --cached --stat`):** Empty (`0` files).
- **Modified tracked files (`7 files changed, 259 insertions(+), 62 deletions(-)`):**
  - `docs/reproducibility_manifest.json` (`33 +-`)
  - `src/authenticity_gap/gap_quantification.py` (`4 +-`)
  - `src/authenticity_gap/local_gap.py` (`6 +-`)
  - `src/authenticity_gap/report/audit_report.py` (`10 +-`)
  - `src/authenticity_gap/web/routes.py` (`14 +-`)
  - `src/authenticity_gap/web/services.py` (`244 +-`)
  - `tests/test_web_api.py` (`10 +-`)

---

## 8. Exact Proposed Commit File List (Selective Staging — NO `git add .`)

**Group 1 — Core Scientific, Workflow & Security Fixes + Tests:**
- `src/authenticity_gap/gap_quantification.py`
- `src/authenticity_gap/local_gap.py`
- `src/authenticity_gap/report/audit_report.py`
- `src/authenticity_gap/web/routes.py`
- `src/authenticity_gap/web/services.py`
- `tests/test_web_api.py`
- `tests/test_stage1_regression_closure.py`
- `tests/test_cal_d01_m3_promotion.py`
- `tests/scientific_adversarial/` (`6` files)

**Group 2 — Reproducibility Metadata:**
- `docs/reproducibility_manifest.json`
- `requirements.lock.txt`

**Group 3 — Calibration Script & Versioned Artifacts:**
- `experiments/stage2_calibration/run_stage2_calibration.py`
- `experiments/stage2_calibration/outputs/` *(historical pre-`CAL-D01` baseline)*
- `experiments/stage2_calibration/outputs_post_cal_d01/`

**Group 4 — Curated Release Documentation:**
- `AVISHKAR_FINAL_PRE_COMMIT_VERIFICATION_REPORT.md`
- `AVISHKAR_RELEASE_CANDIDATE_INDEPENDENT_AUDIT.md`
- `AVISHKAR_FINAL_RELEASE_READINESS_REPORT.md`
- `AVISHKAR_FINAL_TECHNICAL_SUMMARY.md`
- `AVISHKAR_SCIENTIFIC_CALIBRATION_AND_STATISTICAL_VALIDATION_REPORT.md`

---

## 9. Files Excluded & Why

- **Runtime / private / generated (gitignored):** `.venv/`, `data/history/` (`1,535` dirs), `data/cache/`, `data/test_uploads/`, `scratch/`, `server_*.log`, `.env`, recovery checkpoint, external datasets.
- **Keep untracked (or separate `docs:` commit):** The `14` verbose intermediate forensic/audit markdown reports in repo root (no secrets found, excluded to keep the release commit focused and clean).

---

## 10. Final Proposed Commit Message (NOT Executed)

```text
fix: close Stage 1-3 workflow, security, cache, CAL-D01, and release-hygiene defects

- Restrict M3 'Supported' LRC promotion strictly to inferential BH-FDR p_adj < 0.05 (CAL-D01)
- Centralize cache invalidation, overwrite CSVs on mutation, sync harmonization on replace, and drop superseded mapping keys (WF-D04..06, WF-D21)
- Preserve confirmation split on M2/M3 cache misses and refuse silent fallback to full real_df (WF-D16)
- Persist FAILED audit state cleanly, clear stale outputs on retry, return HTTP 400 on ValueError, and compute true Markdown overlap % (UJ-D02, WF-D11, WF-D20)
- Enforce session_id allowlist/containment (incl. disk loader) and is_relative_to + null-byte guard on cached reference path (SEC-D01, SEC-D02)
- Escape SVG XML text nodes via html.escape(), regenerate post-CAL-D01 SVGs with unchanged JSON/CSV data, and strip UTF-8 BOM from Windows requirements.lock.txt snapshot
- Add 81 permanent adversarial/regression tests (412 passed, 1 deselected offline), deterministic sha256-seeded Stage 2 calibration outputs, and updated reproducibility manifest
```

---

## 11. Remaining Limitations

- **Unverified:** Live Chrome browser E2E (`DevToolsActivePort` absent, no Playwright/Selenium); live Render post-fix deployment (`170e170` live); full wheel install/test in blank container.
- **Open (non-blockers for local/portfolio commit):** `CAL-D02` (`18.3%` M1 critical FPR at `n=100`), `CAL-D03` (inconclusive at `R=60`: `13.3%` vs `5.0%`), `CAL-D04`, `CAL-D05`, `SD-04`/`05`/`16`, `WF-D01`–`D03` (HF Path B), `WF-D07`–`D10`, `WF-D19`, `ING-D01`/`D03`, `SEC-D03`–`D07` (blockers for public multi-tenant sensitive-data hosting).
- **Pre-existing minor note:** `10` guarded Windows paths in `tests/test_web_api.py:704–828`.

---

## 12. Explicit Recommendation

**READY TO COMMIT LOCALLY** — All release-hygiene blockers identified by the independent audit are resolved and verified (`412 passed, 1 deselected, 17 warnings`, all 5 post-`CAL-D01` SVGs valid XML with pure escaping diffs, BOM-free documented `requirements.lock.txt`, fresh Python `3.11.3` dry-run `exit 0`). Awaiting explicit user authorization before staging Groups 1–4 and creating the local commit. **Do not push or deploy to public multi-tenant production yet.**

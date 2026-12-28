# Avishkar — Independent Release Candidate Audit & Safe Commit Preparation

**Audit Date:** 2026-12-28 (`18:06–18:11+05:30` local)  
**Repository:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer`  
**Branch / HEAD:** `main` @ `170e170a1800a98cf5eda12cc9c7b82625c0af10` (up to date with `origin/main`; **zero staged changes, zero commits, zero pushes, zero tags, zero deploys**)  
**Environment:** Python `3.11.3` (`.venv`), `Windows-10-10.0.22621-SP0` (note: bare `python` resolves to **`Python 3.7.7`** — verified in `task-2253.log`)  
**Production `data/history/`:** `1,535` directories (untouched)  
**Recovery Checkpoint:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\checkpoint_before_hardening_20261227` (`LastWriteTime: 2026-10-31 20:14:03`, untouched)

---

## 1. Executive Verdict

**Audit Outcome: PASS WITH TWO NON-CRITICAL HYGIENE FINDINGS (`VERIFIED WITH LIMITATIONS`) — SAFE FOR CONTROLLED LOCAL/PORTFOLIO COMMIT AFTER OPTIONAL 2-MINUTE SVG & LOCKFILE CLEANUP.**

This independent audit caught **three real findings** not noted in prior reports:
1. **`FAILED` — Invalid XML in SVG Bar Plots (`fig3`, `fig4`, `fig5`):** Both `outputs/` and `outputs_post_cal_d01/` contain raw unescaped `&` characters in `<text>` nodes (`FPR & Power`, `0 & dF1 >= 0.08`), failing `xml.etree.ElementTree.parse()` (`task-2249.log`). `fig1` and `fig2` are valid XML. Strict SVG viewers will reject `fig3`, `fig4`, and `fig5`. *(2-line fix before commit: escape `title`/`y_label` with `html.escape()` in `run_stage2_calibration.py`.)*
2. **`VERIFIED WITH LIMITATIONS` — `requirements.lock.txt` Portability Gaps:** Created via Windows PowerShell `Out-File -Encoding utf8`, so it contains a **UTF-8 BOM (`\xef\xbb\xbf`)** and **omits `gunicorn`** (because `requirements.txt` gates `gunicorn` on `sys_platform != "win32"`). Zero local/editable/`git+` references exist. Fresh Python `3.11.3` venv `--dry-run --ignore-installed` resolved all 77 packages + `setuptools>=77.0.3` (`DRY_RUN_EXIT=0`, `task-2260.log`), **but** installing `requirements.lock.txt` alone on Linux Docker/Render would lack `gunicorn`.
3. **`VERIFIED WITH LIMITATIONS` — Pre-existing Absolute Windows Paths in `tests/test_web_api.py`:** `10` occurrences of `C:\Users\DHAIRYA\Downloads\...` at lines `704–705`, `742–743`, `777–778`, `806–807`, `827–828` (pre-existing, guarded by `if path.exists()`). Zero secrets, tokens, API keys, private keys, or files `> 1 MB` were found across all `33` scanned candidate files.

---

## 2. Exact Git State (Verified Live)

- **Working directory:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer`
- **Branch:** `main` (tracking `origin/main` = `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer.git`)
- **HEAD commit:** `170e170a1800a98cf5eda12cc9c7b82625c0af10` (`Dhairya Kumar <dhairyak072@gmail.com>`, `2026-12-28 12:49:09 +0530`, `"docs: add parallel development handoff and sync report"`)
- **Staged changes (`git diff --cached --stat`):** Empty (`0` files)
- **Whitespace check (`git diff --check`):** **`DIFF_CHECK_EXIT=0`** (only LF→CRLF warnings)
- **Tracked modified files (`7 files changed, 259 insertions(+), 62 deletions(-)`):** Exact match with prior report.
- **Directory sizes:** `.git = 4.04 MB`, `src = 1.69 MB`, `tests = 2.12 MB`, `experiments = 0.21 MB`.
- **Untracked files:** `19` `AVISHKAR_*.md` reports (including this one), `experiments/`, `requirements.lock.txt`, `tests/scientific_adversarial/` (`6` files), `tests/test_cal_d01_m3_promotion.py`, `tests/test_stage1_regression_closure.py`.

---

## 3. Change Inventory & Code Review Findings

| File | Diff | Defect / Purpose | Review Classification |
| :--- | :---: | :--- | :--- |
| `src/authenticity_gap/gap_quantification.py` | `4 +-` | `CAL-D01`: default `"Descriptive"`; `"Supported"` strictly when `ev_strength == "Strong"` (`L816–817`) | **VERIFIED** |
| `src/authenticity_gap/local_gap.py` | `6 +-` | `CAL-D01`: `tier_a2_descriptive` → `"Descriptive"`; `"Moderate"` reserved for inferential `0.05 <= p_adj < 0.10` (`L1860–1868`) | **VERIFIED** |
| `src/authenticity_gap/report/audit_report.py` | `10 +-` | `WF-D20`: computed true overlap `%`; `"overlap % unavailable"` on `None`/`0` (`L152–159`) | **VERIFIED** |
| `src/authenticity_gap/web/routes.py` | `14 +-` | `SEC-D01`/`WF-D28`: `\x00` guard + `try/except` + `is_relative_to()` (`L95–108`); `WF-D11`: `ValueError → HTTP 400` (`L429–430`) | **VERIFIED** |
| `src/authenticity_gap/web/services.py` | `244 +-` | `WF-D04`–`06`, `WF-D16` (+ M2 cache miss & silent-fallback refusal), `WF-D21`, `SEC-D02` (+ disk-loader guard), `UJ-D02` (+ stale-output clear & non-masking failure persistence) | **VERIFIED** (note: `overwrite_csvs=True` is non-atomic write; low risk) |
| `tests/test_web_api.py` | `10 +-` | Updated 2 legacy `== 500` assertions (`L197–198, L802`) to `== 400` matching `WF-D11` | **VERIFIED** (no assertion weakened) |
| `docs/reproducibility_manifest.json` | `33 +-` | Updated `schema_version` to `1.1`, `git_baseline_head` to `170e170`, 15 exact versions, `CAL-D01` gate, and post-fix ranges | **VERIFIED** (note: update `git_working_tree_note` after commit) |

**Scientific Correctness Verification:**
- Direct inspection of `local_gap.py:1860–1868` and `gap_quantification.py:816–817` confirms descriptive-tier and borderline (`0.05 <= p_adj < 0.10`) LRC cards can **no longer** be promoted to M3 `"Supported"` status (directly tested by `tests/test_cal_d01_m3_promotion.py`).
- Cross-process determinism test (`task-2249.log`): `_stable_name_offset` returned identical values (`7582 2272 == 7582 2272`) across `PYTHONHASHSEED=1` and `PYTHONHASHSEED=99999`.

---

## 4. Test Evidence & Static Validation

| Check | Command / Log | Result | Classification |
| :--- | :--- | :--- | :--- |
| Whitespace / diff check | `git diff --check` | `DIFF_CHECK_EXIT=0` | **VERIFIED** |
| Python syntax compile | `py_compile` on all 15 modified/new `.py` files | `PY_COMPILE_EXIT=0` | **VERIFIED** |
| JS syntax check | `node --check static/js/{app,api,charts}.js` | `0 / 0 / 0` | **VERIFIED** |
| Flask app initialization | `create_app()` | `APP_INIT_OK=True ROUTES=33` | **VERIFIED** |
| **Full offline pytest suite** | `pytest -k "not huggingface_discovery" -q -rs` (`task-2257.log`) | **`412 passed, 1 deselected, 17 warnings in 173.28s (0:02:53)`** | **VERIFIED** |
| Live Render `/api/health` | Prior `task-2195.log` | `HTTP 200` in `24.71s` (runs `170e170`, not local fixes) | **VERIFIED (health only)** |
| Live Chrome browser E2E | Prior subagent attempt | `DevToolsActivePort` missing; no Playwright/Selenium | **BLOCKED / NOT VERIFIED** |

*(All 17 warnings unchanged & benign: 9 `sklearn` `all_na` median imputer in `D15`, 7 `sdv` `save_to_json`, 1 `scipy` catastrophic cancellation on nearly identical samples.)*

---

## 5. Clean-Environment Reproducibility Audit

- **`requirements.lock.txt` (`77` lines):**
  - `LOCK_HAS_BOM: True` (PowerShell UTF-8 BOM `\xef\xbb\xbf` — strip BOM before commit!)
  - `HAS_GUNICORN: False` (Windows `pip freeze` omits `gunicorn>=22.0.0; sys_platform != "win32"`)
  - `HAS_LOCAL_REF: False` (no `-e`, `file://`, or `git+` entries)
  - Contains `pytest`, `streamlit`, `altair`, `boto3`, `torch==2.14.1`, `uvicorn`, `starlette` (full `.venv` snapshot)
- **Fresh Isolated Temp Venv Check (`task-2260.log`):**
  - Note: bare `python -m venv` resolved to **`Python 3.7.7`** (`task-2253.log`) — confirms manifest warning!
  - `.\.venv\Scripts\python.exe -m venv %TEMP%\avishkar_rc_audit_venv311` (`Python 3.11.3`, `pip 22.3.1`) followed by `pip install --dry-run --ignore-installed -r requirements.lock.txt` exited **`DRY_RUN_EXIT=0`** (resolved all 77 packages + `setuptools>=77.0.3` from cache). Temp venv deleted after check.
  - Full wheel installation + import + pytest execution inside a blank container was **NOT executed** (dry-run only).
- **Classification:** **VERIFIED WITH LIMITATIONS** (lockfile resolves cleanly on Windows Python 3.11.3, but has BOM + lacks Linux `gunicorn`).

---

## 6. Artifact & Provenance Audit

- **`experiments/stage2_calibration/outputs_post_cal_d01/`:**
  - `results_stage2_post_cal_d01.json`: **Valid JSON** (`schema_version: 2.0`). Provenance accurately records `git_head: 170e170...`, **`src_working_tree_dirty: true`** (does NOT falsely claim an immutable commit!), `cal_d01_status: post_cal_d01_fix`, `python_version: 3.11.3`, `os: Windows-10-10.0.22621-SP0`, and `sha256` seed derivation.
  - `m1_dose_response.csv` (`8` rows), `m2_power_grid.csv` (`15` rows), `m3_pipeline_summary.csv` (`5` rows): **Exact match** with JSON (`CSV_JSON_MATCH=True`).
  - Historical `outputs/results_stage2.json`: **Preserved untouched** (`PRE_M3_NULL: 13/30 = 0.4333`, `HAS_PROV: False`).
  - **SVG XML Check (`task-2249.log`):**
    - `fig1_m1_dose_response_saturation.svg`: **VERIFIED (valid XML)**
    - `fig2_m2_rare_omission_power.svg`: **VERIFIED (valid XML)**
    - `fig3_m3_pearson_if_calibration.svg`: **FAILED** (`&` in `"FPR & Power"`)
    - `fig4_m4_subgroup_flip_detection.svg`: **FAILED** (`&` in `"0 & dF1 >= 0.08"`)
    - `fig5_m3_pipeline_post_cal_d01.svg`: **FAILED** (`&` in `"FPR & Power"`)

---

## 7. Security, Privacy & Repository Hygiene Findings

- **`.gitignore`:** Properly excludes `.venv/`, `__pycache__/`, `*.py[cod]`, `.env`, `.vscode/`, `.DS_Store`, `Thumbs.db`, `.pytest_cache/`, `.coverage`, `htmlcov/`, `*.egg-info/`, `data/history/`, `data/cache/`, `data/test_uploads/`, `scratch/`, `server_*.log`.
- **Secret / binary scan across 33 candidate files:** **`0` secrets/tokens/keys**, **`0` files > 1 MB**.
- **Pre-existing non-secret hygiene note:** `10` hardcoded `C:\Users\DHAIRYA\Downloads\...` test fixture paths in `tests/test_web_api.py:704–828` (guarded by `if path.exists():`).
- **Files that MUST NOT be committed:** `.venv/`, `data/history/` (`1,535` dirs), `data/cache/`, `data/test_uploads/`, `scratch/`, recovery checkpoint, external dataset workspace.

---

## 8. Release-Readiness Matrix

| Release Purpose | Status | Blockers / Notes |
| :--- | :--- | :--- |
| **1. Local demonstration (clean CSV/XLSX)** | **VERIFIED** | `412/412` offline tests pass; zero critical local blockers |
| **2. Portfolio presentation** | **VERIFIED WITH LIMITATIONS** | Fix unescaped `&` in 3 SVGs before linking plots on GitHub/README; strip BOM from `requirements.lock.txt` |
| **3. Research presentation (with caveats)** | **VERIFIED WITH LIMITATIONS** | Disclose `CAL-D02` (`18.3%` at `n=100`), `CAL-D03` (inconclusive `13.3%` vs `5.0%` at `R=60`), `CAL-D04`, `SD-04`/`05`/`16`, `TOST` power |
| **4. Publication-grade scientific claims** | **NOT VERIFIED** | Needs `R >= 500` calibration, heavy-tail/imbalance/high-dim grids, real-world validation expansion |
| **5. Public multi-user deployment w/ sensitive data** | **BLOCKED** | No auth/session ownership (`SEC-D04`), `.innerHTML` XSS (`SEC-D03`), no CSRF/security headers (`SEC-D06`), raw `str(e)` (`SEC-D05`), ephemeral single-worker Render disk |

---

## 9. Proposed Staging List (Grouped — DO NOT Stage Blindly)

**Group 1 — Core Scientific, Workflow & Security Fixes + Tests (MUST COMMIT):**
- `src/authenticity_gap/gap_quantification.py`
- `src/authenticity_gap/local_gap.py`
- `src/authenticity_gap/report/audit_report.py`
- `src/authenticity_gap/web/routes.py`
- `src/authenticity_gap/web/services.py`
- `tests/test_web_api.py`
- `tests/test_stage1_regression_closure.py`
- `tests/test_cal_d01_m3_promotion.py`
- `tests/scientific_adversarial/` (`6` files)

**Group 2 — Reproducibility Metadata (COMMIT after stripping BOM from lockfile):**
- `docs/reproducibility_manifest.json`
- `requirements.lock.txt` *(recommend UTF-8 no-BOM + comment noting Windows snapshot excludes `gunicorn`)*

**Group 3 — Calibration Script & Versioned Artifacts (COMMIT after escaping `&` in SVGs):**
- `experiments/stage2_calibration/run_stage2_calibration.py`
- `experiments/stage2_calibration/outputs/` *(labeled historical pre-`CAL-D01` baseline)*
- `experiments/stage2_calibration/outputs_post_cal_d01/`

**Group 4 — Curated Release Docs (SELECTIVE):**
- *Recommended:* `AVISHKAR_FINAL_RELEASE_READINESS_REPORT.md`, `AVISHKAR_FINAL_TECHNICAL_SUMMARY.md`, `AVISHKAR_RELEASE_CANDIDATE_INDEPENDENT_AUDIT.md`, `AVISHKAR_SCIENTIFIC_CALIBRATION_AND_STATISTICAL_VALIDATION_REPORT.md`
- *Leave untracked or move to a separate `docs:` commit:* The 14 verbose intermediate forensic/audit markdown reports (no secrets, just root-directory clutter).

**Proposed Commit Message:**
```text
fix: close Stage 1-3 workflow, security, cache, and CAL-D01 calibration defects

- Restrict M3 'Supported' LRC promotion strictly to inferential BH-FDR p_adj < 0.05 (CAL-D01)
- Centralize cache invalidation, overwrite CSVs on mutation, sync harmonization on replace, and replace superseded mapping keys (WF-D04..06, WF-D21)
- Preserve confirmation split on M2/M3 cache misses and refuse silent fallback to full real_df (WF-D16)
- Persist FAILED audit state cleanly, clear stale outputs on retry, return HTTP 400 on ValueError, and compute true Markdown overlap % (UJ-D02, WF-D11, WF-D20)
- Enforce session_id allowlist/containment (incl. disk loader) and is_relative_to + null-byte guard on cached reference path (SEC-D01, SEC-D02)
- Add 81 permanent adversarial/regression tests (412 passed, 1 deselected offline), deterministic sha256-seeded Stage 2 calibration artifacts, lockfile snapshot, and updated reproducibility manifest
```

---

## 10. Explicit Unresolved Risks & Final Recommendation

- **Unresolved risks:** (1) `fig3`/`fig4`/`fig5` SVGs are malformed XML until `&` is escaped; (2) `requirements.lock.txt` has UTF-8 BOM and omits Linux `gunicorn`; (3) live browser E2E not executed; (4) live Render runs `170e170`, not local fixes; (5) `CAL-D03` inconclusive at `R=60`; (6) `SEC-D03`–`D07` & Path B (`WF-D01`–`D03`) remain open.
- **Final Recommendation:** **Authorize commit after two quick 2-minute hygiene tweaks** (escape `&` in SVG bar plots + strip UTF-8 BOM from `requirements.lock.txt`), using the selective staging list above — **do NOT deploy to public multi-tenant hosting** without addressing `SEC-D03`–`D07` and Path B.

*Strict Safety Confirmation: Zero commits, pushes, tags, deploys, resets, cleans, or edits to source/tests/existing files/`data/history/` (`1,535`)/recovery checkpoint (`2026-10-31 20:14:03`) occurred during this audit.*

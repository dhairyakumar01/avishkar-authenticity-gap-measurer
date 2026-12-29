# Avishkar — Phase 2.1 Targeted Remediation & Verification Report

**Project:** Avishkar — The Oblivion's Synthetic-Data Authenticity Gap Measurer  
**Repository:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer`  
**Branch:** `fix/phase2-live-remediation`  
**Base / Untouched `main`:** `9ac20d84d374cd6a793e22fc8ad86ac93872e931`  
**Prior Reports Referenced:**
- [`AVISHKAR_PHASE2_IMPLEMENTATION_AND_VERIFICATION_REPORT.md`](AVISHKAR_PHASE2_IMPLEMENTATION_AND_VERIFICATION_REPORT.md)
- [`AVISHKAR_PHASE2_INDEPENDENT_PRECOMMIT_REVIEW.md`](AVISHKAR_PHASE2_INDEPENDENT_PRECOMMIT_REVIEW.md)

**Verdict:** **`READY FOR INDEPENDENT REVIEW`** *(Do NOT interpret as ready for production merge or Render deployment until independent review approves merging and Render ephemeral-disk limitations are explicitly acknowledged.)*

---

## 1. Executive Summary

Phase 2.1 resolved all 9 review findings (`REV-01` through `REV-09`) identified in the independent pre-commit review, **plus** caught and fixed two additional real defects during live browser verification:

1. **Indentation error in `services.py:get_session()`** inside the `_SESSION_LOCK` block, caught during direct line inspection and verified via `py_compile` + full pytest.
2. **Real remaining Step 3 XSS sink (`#valOverlapDetails` `scopeCols.join(", ")`)** plus 15 additional unescaped `innerHTML` sinks across `static/js/app.js`, caught by the live Chrome 159 CDP hostile XSS test (which initially fired `GET /x 404` and `xssTriggered: true`) and re-verified clean (`xssTriggered: false`, `injectedImgCount: 0`, `injectedScriptCount: 0`).
3. **Stale red `"Action required"` banner after header-row promotion**, caught visually on `p21_banner_after_promote.png`: `updateCompatibilityBanner()` counted only `norm_status === "match"` (missing `"numeric_compatible"`), and the in-place resolution handlers did not sync `State.uploadWorkspace.ingestResult` before re-rendering.

Final offline pytest suite: **`441 passed, 0 failed, 1 deselected, 18 warnings`** (`424` Phase 2 baseline + `17` new Phase 2.1 regression tests). Zero commits, pushes, tags, merges, or deployments were performed.

---

## 2. Preservation & Git Baseline Verification

| Check | Result |
| :--- | :--- |
| Active branch | `fix/phase2-live-remediation` |
| `HEAD` commit | `9ac20d84d374cd6a793e22fc8ad86ac93872e931` |
| `main` commit (untouched) | `9ac20d84d374cd6a793e22fc8ad86ac93872e931` |
| Staged changes (`git diff --cached --name-only`) | Empty (nothing staged) |
| Production `data/history/` directory count | `1,535` (unchanged) |
| Recovery checkpoint (`checkpoint_before_hardening_20261227`) `LastWriteTime` | `2026-10-31 20:14:03` (untouched) |
| External datasets (`AVISHKAR_DATASETS_FINAL`) file count | `23` (untouched) |
| Scientific/calibration files diff (`docs/`, `experiments/`, `global_fidelity.py`, `local_gap.py`, `module4/`, `report/`) | Empty (zero changes) |
| Whitespace check (`git diff --check -- ':!*.md'`) | Exit code `0` (clean) |
| Secret scan across code diff | `SECRET_HITS=0` |

---

## 3. Finding-by-Finding Remediation Matrix (`REV-01`–`REV-09`)

| ID | Issue | Fix Applied | Files Changed | Verification Evidence | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **`REV-01`** | Stale `schema_comparison`, stale transforms, and incomplete UI refresh after `resolve_header_row` / `resolve_sentinels` | Extracted `_build_schema_comparison()`, `_format_profile_dict()`, and `_prune_stale_transforms()`. Rebuilt `schema_comparison` and cleared stale `column_mapping` / `excluded_columns` / `type_conversions` on header promotion. Returned `_resolved_profiles_payload` + `schema_comparison` from both routes. Updated `.btn-resolve-sentinels` and `.btn-resolve-header-row` in `app.js` to merge into `State.uploadWorkspace.ingestResult` and call `renderInspectionResults()`. | `services.py`, `routes.py`, `static/js/app.js` | `test_rev01_*` (2 passed) + Chrome 159 E2E (`sentinel_refresh`, `banner_refresh`, screenshots) | **RESOLVED** |
| **`REV-02`** | Missing thread safety around `_AUDIT_SESSIONS` LRU eviction under Gunicorn `--threads 4` | Added module-level `_SESSION_LOCK = threading.RLock()`, `_SESSION_PINS`, and exception-safe `pin_session(session_id)` context manager. Updated `_evict_lru_session_dataframes()` to skip pinned, active, `RUNNING`, `benchmark`, and unpersisted sessions, running `gc.collect()` outside the lock. Wrapped `get_session()`, `create_and_ingest_custom_audit()`, `run_audit`, `evaluate_downstream_utility`, `resolve_sentinels_route`, `resolve_header_row_route`, `data_preparation_schema`, `download_pdf_report`, and `download_report`. Fixed indentation inside `get_session()` reload block. | `services.py`, `routes.py` | `test_rev02_pin_session_exception_safe_and_protects_under_concurrency` (4 churner threads + 1 pinned holder thread, 0 errors, pin released on exception, lazy reload intact) | **RESOLVED** |
| **`REV-03`** | `replace_session_dataset()` bypassed total-payload and estimated-RAM admission guards | Validated `role`, enforced `get_max_upload_bytes()`, combined `get_max_total_upload_bytes()` against companion disk file size, and `get_max_estimated_ram_bytes()` before mutating `session`. Added per-file `413` guard and `MemoryError -> 413` JSON handler in `routes.py:replace_dataset`. | `services.py`, `routes.py` | `test_rev03_replace_session_dataset_guards_preserve_existing_session` (all rejections leave `dataset_version=1` & original data intact; valid replacement increments to `v2`) | **RESOLVED** |
| **`REV-04`** | Remaining unescaped `innerHTML` sinks outside Audit History / GFI top bar | Escaped preview `<th>`/`<td>`, `trainPreviewHead`/`trainPreviewBody`, HF `repoId`/`f.path`/`f.extension`, error banners, AND additional sinks discovered during Phase 2.1 browser XSS audit: `renderFindingItem` (`col`, `f.id`), checklist `plain_title`/`case_title`, `#valOverlapDetails` `scopeCols.join(", ")`, M1 `nm.column`, `#gfiFeatureSelect`, `renderGfiValidations`, `showGfiValidationDetailModal`, `renderGfiFindings`, and `showGfiDetailedStatsModal`. | `static/js/app.js` | Chrome 159 CDP hostile XSS test: `xssTriggered: false`, `injectedImgCount: 0`, `injectedScriptCount: 0`, `schemaTextHasImg: true`, `historyHasScriptText: true` | **RESOLVED** |
| **`REV-05`** | Unhandled `int()` cast in `POST /api/validation/resolve/header-row` returned HTTP `500` | Validated `isinstance(payload, dict)` and strictly parsed `header_row` (rejecting `bool`, `None`, `"abc"`, non-integer `float`, `0`, `-1`, `2`, malformed JSON) with `HTTP 400`. | `routes.py` | `test_rev05_header_row_rejects_invalid_values_with_400` (8 parametrized cases) + `test_rev05_header_row_malformed_json_returns_400` | **RESOLVED** |
| **`REV-06`** | `_check_csv_duplicate_headers()` false-positived on trailing empty delimiters (`a;b;;`) | Stripped BOM (`lstrip("\ufeff")`), skipped empty/blank header tokens (`if not col: continue`), and skipped single-field splits (`len(header) <= 1`) so delimiter fallback works cleanly while still rejecting real, BOM-prefixed, and quoted duplicates. | `services.py` | `test_rev06_duplicate_header_edge_cases` (all pass: real/BOM/quoted dups rejected; trailing/leading/multiple empty delimiters & comma/semicolon accepted) | **RESOLVED** |
| **`REV-07`** | Module 3 truncated 2D group card labels via `name.split("&")[0]` | Changed `feat_label = name.split("&")[0].strip() if "&" in name else name` to `feat_label = name` so 2D conjunctions display in full. | `gap_quantification.py` | `test_rev07_module3_preserves_full_2d_conjunction_label` (preserves full `"pay 4: <= -1.0 & bill amt3: <= 2650.8"`) | **RESOLVED** |
| **`REV-08`** | Double `detect_sentinel_missing_values()` scan during upload/replace/resolve | Added optional `real_profile` / `synth_profile` kwargs to `evaluate_dataset_validation()` so Case 14 reuses `profile.suspected_sentinel_missing_counts` (falling back to scanning when omitted). | `validation_service.py`, `services.py` | `test_rev08_upload_scans_sentinels_once_per_dataset` + real `adult.csv` probe (`sentinel_calls: 2`, `3.31s`, NOT `4`) | **RESOLVED** |
| **`REV-09`** | LF/CRLF Git warnings and reporting precision | Verified zero Python CSV LF/CRLF parsing issues; Git warnings originate purely from Windows `core.autocrlf=true` with no `.gitattributes` (intentionally not added to avoid mass line-ending churn). | None (documented; test added) | `test_rev09_line_endings_parse_identically` (LF, CRLF, mixed CSVs yield identical DataFrames via `assert_frame_equal`) | **RESOLVED** |

### Additional Defects Discovered & Fixed During Phase 2.1 Verification

| ID | Defect | Root Cause | Fix | Verification |
| :--- | :--- | :--- | :--- | :--- |
| **`P21-EXTRA-1`** | `IndentationError` in `services.py:get_session()` | Reload `try:` block unindented outside `with _SESSION_LOCK:` | Re-indented entire lazy-reload and auto-harmonization block cleanly inside `with _SESSION_LOCK:` | `py_compile` exit `0` + 441 pytest passed |
| **`P21-EXTRA-2`** | Live XSS triggered in Step 3 (`window.__xss = 1`, `GET /x 404`) | Unescaped `${scopeCols.join(", ")}` in `#valOverlapDetails` (plus 15 other unescaped sinks) | Wrapped in `escapeHtml()` across `static/js/app.js` | Chrome 159 re-run: `xssTriggered: false`, `http_errors: []` |
| **`P21-EXTRA-3`** | Red `"Action required"` banner persisted after header-row promotion even when all 5 columns matched | `updateCompatibilityBanner()` excluded `"numeric_compatible"` from `matchCols`, and in-place handlers did not update `State.uploadWorkspace.ingestResult` | Counted `"numeric_compatible"` in `matchCols` and synced `State.uploadWorkspace.ingestResult` before `renderInspectionResults()` | Visual screenshot `p21_banner_after_promote.png` confirmed amber **`Needs attention` / `Please review`**, **`0 Action required`** |

---

## 4. Modified & Untracked File Summary

Tracked files modified (against `9ac20d84d374cd6a793e22fc8ad86ac93872e931`, including Phase 2 + Phase 2.1):

- `render.yaml`
- `src/authenticity_gap/data_preparation.py`
- `src/authenticity_gap/gap_quantification.py`
- `src/authenticity_gap/web/app.py`
- `src/authenticity_gap/web/routes.py`
- `src/authenticity_gap/web/services.py`
- `src/authenticity_gap/web/validation_service.py`
- `static/js/app.js`
- `static/js/charts.js`
- `templates/index.html`
- `tests/test_web_api.py`

New Phase 2 / 2.1 test files (untracked):

- `tests/test_phase2_1_remediation.py` *(17 tests, new in Phase 2.1)*
- `tests/test_phase2_memory_and_lifecycle.py`
- `tests/test_phase2_sentinels_and_ingestion.py`
- `tests/test_phase2_m4_and_ui_contracts.py`

Pre-existing forensic/audit Markdown reports remain untracked and untouched (`AVISHKAR_*.md`).

---

## 5. Automated Test & Syntax Verification Results

| Command / Suite | Result |
| :--- | :--- |
| `node --check static/js/app.js`, `charts.js`, `api.js` | Exit code `0` (clean) |
| `py_compile` on all 6 modified Python source files | Exit code `0` (clean) |
| `pytest tests/test_phase2_1_remediation.py -v` | **`17 passed`** in `16.31s` (`task-2822`) |
| `pytest tests/test_phase2_*.py -v` (all 4 Phase 2/2.1 files) | **`29 passed`** (`17 + 12`) |
| **Full offline pytest suite** (`pytest -k "not huggingface_discovery" -q -rs`) | **`441 passed, 0 failed, 1 deselected, 18 warnings`** in `211.45s` (`task-2831`) |

*Test count reconciliation:* `424` (Phase 2 verified baseline) + `17` (`test_phase2_1_remediation.py`) = **`441 passed`**.

---

## 6. Chrome 159 CDP End-to-End, XSS & Visual Verification

Executed via `verify_phase2_1_e2e.py` against an isolated ephemeral Flask server (`TESTING: False`, temp `HISTORY_DIR`; production `data/history/` untouched).

| Scenario | Key Assertions | Result |
| :--- | :--- | :---: |
| **Hostile XSS (Step 3)** | Column `<img src=x onerror="window.__xss=1">col`, cell `<img src=x onerror="window.__xss=2">val & "q"'s`, audit name `<script>window.__xss=3</script>XSS_Check & "Test"` | **`xssTriggered: false`**, `schemaTextHasImg: true`, `injectedImgCount: 0` |
| **Hostile XSS (Audit History)** | Navigated to `#navItemHistory` with hostile audit name | **`xssTriggered: false`**, `historyHasScriptText: true`, `injectedScriptCount: 0` |
| **In-Place Sentinel Refresh (`adult.csv` slice)** | Before: `hasBtn: true`, `badge: "⚠️ Possible Hidden Missing Values (99 cells)"`, `15` rows. Clicked `.btn-resolve-sentinels`. After: `hasBtn: false`, `badge: "⚠️ Missing Values Detected"`, `15` rows, Case 14 gone, `0` reload. | **PASS** (`p21_adult_before_sentinel.png`, `p21_adult_after_sentinel.png`) |
| **In-Place Banner Header Promotion** | Before: `hasBtn: true`, `10` rows (`Unnamed: 0, X1..X3, Y, ID, LIMIT_BAL, PAY_0, PAY_AMT1, default_flag`). Clicked `.btn-resolve-header-row`. After: `hasBtn: false`, `5` aligned rows (`ID, LIMIT_BAL, PAY_0, PAY_AMT1, default_flag`), `proceedDisabled: false`, amber **`Needs attention` / `Please review`** banner (`0 Action required`). | **PASS** (`p21_banner_after_promote.png`) |
| **Browser Hygiene** | `console_errors`, `js_exceptions`, `http_errors` | `[]`, `[]`, `[]` (zero errors) |

Evidence directory: `C:\Users\DHAIRYA\.gemini\antigravity\brain\2cb5e502-0a61-4b4f-b947-6861bca1530b\scratch\live_campaign\phase2_1_e2e\`

---

## 7. Real-Dataset Probes & Single-Pass Sentinel Verification

Executed via `task-2866` against `C:\Users\DHAIRYA\Downloads\AVISHKAR_DATASETS_FINAL` (read-only):

| Dataset | Size (MB) | Default 15 MB Guard | Shape | High-Confidence Sentinels |
| :--- | :---: | :---: | :---: | :--- |
| `adult.csv` | `3.39` | PASS | `32,561 × 15` | `4,262` (`workclass: 1836`, `occupation: 1843`, `native-country: 583`) |
| `diabetic_data.csv` | `18.27` | **BLOCKED** (`> 15 MB`) | `101,766 × 50` | `192,849` (`race`, `weight`, `payer_code`, `medical_specialty`, `diag_1–3`) |
| `bank-additional-full.csv` | `5.56` | PASS | `41,188 × 21` | `0` (no false positives) |
| `student-por.csv` | `0.09` | PASS | `649 × 33` | `0` (no false positives) |
| `default_of_credit_card_clients.csv` | `2.76` | PASS | `30,000 × 25` | `0` (no false positives) |

- **XLS Banner Row Probe (`default_of_credit_card_clients.xls` vs synthetic CSV):** `case3_count: 0` (zero bogus `PAY_0 -> Y` suggestions), `case15_count: 1` (`role: "real"`, `suggested_header_row: 1`, `row0_overlap_count: 25 / 25`).
- **Single-Pass Sentinel Verification (`adult.csv` + `adult_synthetic.csv` via `POST /api/audit/upload`):** **`sentinel_calls: 2`** (1× real + 1× synthetic, NOT 4), elapsed `3.31s`, `real_sentinel_cells: 4262`, `synth_sentinel_cells: 4269`.

---

## 8. Memory LRU Benchmark (`5 × 30,000`-row Real Credit Default Sessions)

Executed via `bench_memory_lru.py` (`task-2824`, isolated temp `HISTORY_DIR`):

| Upload Iter | Unbounded (`max_loaded=999`) `custom_df_ram_mb` | Phase 2.1 LRU (`max_loaded=1`) `custom_df_ram_mb` | Loaded Custom Sessions (LRU=1) |
| :---: | :---: | :---: | :---: |
| 1 | `11.44` MB | `11.44` MB | `1` |
| 2 | `22.89` MB | `11.44` MB | `1` |
| 3 | `34.33` MB | `11.44` MB | `1` |
| 4 | `45.78` MB | `11.44` MB | `1` |
| 5 | **`57.22` MB** | **`11.44` MB** | **`1`** |

- Lazy reload of evicted `session[0]` restored all **`30,000` rows** cleanly in both modes.
- *Disclosure:* `ctypes.windll.psapi.GetProcessMemoryInfo` returned `0.0` for `rss_mb` in this Python 3.11 Windows environment, so `custom_df_ram_mb` (computed from `_estimate_df_ram_bytes`) is reported as the verified metric.

---

## 9. Security, Input Validation & Concurrency Hardening Summary

- **XSS:** Verified harmless literal rendering of hostile HTML/JS payloads in column headers, cell values, audit names, `#valOverlapDetails`, checklist items, M1 tables/modals, and Audit History (`xssTriggered: false`, zero injected elements).
- **Admission Guards:** `replace_session_dataset()` now enforces `role`, per-file cap (`413`), combined cap, and estimated-RAM cap before touching session state; `MemoryError` maps cleanly to `413`.
- **Input Parsing:** `/api/validation/resolve/header-row` rejects malformed JSON and non-`1` / non-integer / boolean / null values with `HTTP 400`.
- **Concurrency:** `threading.RLock()` + exception-safe `pin_session()` protect in-flight DataFrame reads and reloads from concurrent eviction under Gunicorn `--workers 1 --threads 4`.

---

## 10. Known Limitations & Remaining Operational Notes

1. **Render Free Tier Ephemeral Disk:** LRU eviction bounds **in-process RAM** only. Session persistence across container restarts or redeploys is **NOT** solved until persistent storage / external object storage is configured.
2. **XLSX Zip-Bomb Expansion:** Per-file upload caps limit compressed bytes, but a crafted `.xlsx` archive can expand in RAM inside `pd.read_excel()` before `_estimate_df_ram_bytes()` runs.
3. **HF File Browser Size Label:** `static/js/app.js` line ~2066 still displays a literal `25 * 1024 * 1024` / `"Exceeds 25 MB limit"` label for Hugging Face downloads (server-side guard remains authoritative).
4. **Windows Line-Ending Warnings:** `core.autocrlf=true` prints cosmetic LF→CRLF warnings during `git diff`; intentionally did not introduce `.gitattributes` to avoid unrelated churn.
5. **Module 4 Scope:** Binary classification only (regression and multiclass remain out of scope / deferred as decided in Phase 2).
6. **18 Pytest Warnings:** Pre-existing `sklearn` all-NA imputation, `sdv` metadata, and `scipy` `ks_2samp` / moment-precision warnings (none caused by Phase 2.1).
7. **Unverified Live Render Behavior:** Phase 2.1 has been tested locally against Flask + Chrome 159 CDP; live Render deployment remains untested until after review, commit, merge, and push are explicitly authorized.

---

## 11. Recommended Next Steps (Requires Explicit Authorization)

1. Conduct a brief independent review of the Phase 2.1 diff (`git diff -- ':!*.md'`, focusing on `services.py`, `routes.py`, `validation_service.py`, `gap_quantification.py`, and `static/js/app.js`).
2. Stage and commit **only** the approved code, config, and test files on `fix/phase2-live-remediation` (keeping untracked forensic/audit `.md` reports excluded unless requested).
3. After approval, merge to `main`, push to GitHub, and run a controlled smoke test on Render with small-to-medium CSVs + banner `.xls`.
4. Separately plan persistent storage if cross-restart session durability is required.

---

## 12. Strict Stop-Gate Declaration

- Branch remains **`fix/phase2-live-remediation`**; `main` remains untouched at **`9ac20d84d374cd6a793e22fc8ad86ac93872e931`**.
- **NO** commits, pushes, tags, merges, resets, cleans, or Render deployments were performed.
- **NO** modifications were made to `data/history/`, `checkpoint_before_hardening_20261227`, `AVISHKAR_DATASETS_FINAL`, historical calibration outputs, or prior forensic reports.
- **Phase 2.1 Verdict:** **`READY FOR INDEPENDENT REVIEW`** (NOT declared ready for production/deployment).

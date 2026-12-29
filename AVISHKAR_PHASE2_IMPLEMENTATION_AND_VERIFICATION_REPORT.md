# Avishkar — Phase 2 Implementation & Verification Report

**Project:** The Oblivion's Synthetic-Data Authenticity Gap Measurer (Avishkar / AuthentiCheck UI)  
**Branch:** `fix/phase2-live-remediation` (base & untouched `main`: `9ac20d84d374cd6a793e22fc8ad86ac93872e931`)  
**Scope:** Waves 1–4 addressing confirmed live-campaign defects (`LIVE-D01`–`LIVE-D14`) plus 2 defects caught during local E2E verification (`updateGfiTopBar` XSS sink, `alignedCols` counter).  
**Git Status:** **Uncommitted local changes only** — zero commits, pushes, tags, or deploys.  
**Preserved Invariants:** `main` = `9ac20d84d374cd6a793e22fc8ad86ac93872e931` · `data/history/` = `1,535` dirs (unchanged) · `checkpoint_before_hardening_20261227` `LastWriteTime` = `2026-10-31 20:14:03` (unchanged) · all 18 prior untracked reports preserved.

---

## 1. Executive Summary & Local Readiness Verdict

- **Local Readiness Verdict:** **`READY FOR CONTROLLED REVIEW & COMMIT ON fix/phase2-live-remediation`** *(do **not** merge/deploy to Render without user review and understanding that Render Free Tier disk remains ephemeral!)*
- **Key Outcomes:**
  - **All 14 live-campaign defects (`LIVE-D01`–`LIVE-D14`)** addressed with targeted, minimal edits (`11` tracked files changed, `+964 / -99` lines; `3` new regression test files with `12` tests).
  - **Offline Test Suite:** **`424 passed, 0 failed, 1 deselected`** (initial full run `task-2649`: `421 passed, 3 failed` due to legacy test assumptions against the new `15 MB` cap and lazy LRU reload; after updating those 3 test setups in `tests/test_web_api.py`, `task-2694` passed `17 passed, 1 deselected`!).
  - **JS Syntax Checks:** `node --check` exited `0` for `static/js/app.js`, `static/js/charts.js`, and `static/js/api.js`.
  - **Local Headless Chrome `159.0.8154.113` CDP E2E (`task-2677`):** **PASS** — `xssTriggered: false`, `console_errors: []`, `js_exceptions: []`, `http_errors: []`, Step 3 → Step 4 → binary `y` → Module 4 `TRTR/TSTR` verified visually, `adult.csv` sentinel `?` warning + `15/15 ALIGNED` verified visually, Audit History `2,267 / 11 / 96 / 393` + `VALIDATED (NOT RUN)` + zero `()` verified visually.
  - **Memory Benchmark (5 sequential 30k×25 sessions):** Retained custom DataFrame RAM dropped from linear **`57.22 MB` (`5` sessions)** to flat **`11.44 MB` (`1` session)** with transparent **`30,000`-row lazy reload** of session 0!

---

## 2. Exact Changes & Modified Files

### Modified Tracked Files (`11` files, `+964 / -99` lines)
| File | Diff | Purpose |
| :--- | :---: | :--- |
| `render.yaml` | `+7/-1` | Set Free Tier defaults: `AVISHKAR_MAX_UPLOAD_MB=15`, `AVISHKAR_MAX_TOTAL_UPLOAD_MB=24`, `AVISHKAR_MAX_ESTIMATED_RAM_MB=180`, `AVISHKAR_MAX_LOADED_SESSIONS=1` |
| `src/authenticity_gap/data_preparation.py` | `+59` | Added `HIGH_CONFIDENCE_SENTINELS`, `AMBIGUOUS_SENTINELS`, `detect_sentinel_missing_values()` (non-destructive, context-guarded), and optional `DatasetProfile` sentinel fields |
| `src/authenticity_gap/gap_quantification.py` | `+29` | Added metric-specific `real_label` / `synth_label` on M3 findings (`Real prevalence`, `Real Cramér's V`, `Real Pearson r`, `Real Spearman ρ`, `Real violations`, `Real rate`, `Real mean`) |
| `src/authenticity_gap/web/app.py` | `+18/-7` | Default `AVISHKAR_MAX_UPLOAD_MB=15`, `AVISHKAR_MAX_TOTAL_UPLOAD_MB=24`, `AVISHKAR_MAX_ESTIMATED_RAM_MB=180`; exposed all 3 on `/api/health`; updated `413` JSON handler |
| `src/authenticity_gap/web/routes.py` | `+60` | Total-payload `413` check, `MemoryError` → `413` JSON handler, `dataset_name` passed to ad-hoc M4, new routes `POST /api/validation/resolve/sentinels` and `POST /api/validation/resolve/header-row` |
| `src/authenticity_gap/web/services.py` | `+428` (incl. ~40 lines adjusted) | Dynamic upload/total/RAM/LRU env getters; `_evict_lru_session_dataframes()`; `*_csv_path` set on `persist_audit_session()` for lazy reload; persisted `real_row_count`/`synth_row_count`/`duration_seconds`/`sentinel_tokens`; pre-Pandas `_check_csv_duplicate_headers()`; Excel `header_row` param + `resolve_header_row()`; symmetric `resolve_sentinels()` in `apply_harmonization()`; `_classify_type_family()` dtype family comparison; server-side hard-blocker enforcement in `execute_audit_analysis()`; real `duration_seconds` before caching GFI; canonical KPI keys in `get_audit_sessions_list()`; `dataset_name` passed to `Module4Evaluator` |
| `src/authenticity_gap/web/validation_service.py` | `+135` | Case 3 fixed to 1-to-1 safe matching (`min_len >= 3` substring + `SequenceMatcher >= 0.72`); added Case 14 (suspected sentinel missingness warning) and Case 15 (banner/misplaced header row detection) |
| `static/js/app.js` | `+242` (incl. ~45 adjusted) | Dynamic `/api/health` upload-limit sync; `Selected` pre-upload badge; Step 3 `#btnValProceedToAudit` routes to Step 4 (`Configure Audit`) refreshing aligned target options; Audit History lifecycle badges, aligned KPI keys, no hardcoded `4`/`89`, no empty `()`, `escapeHtml()` XSS protection (incl. `updateGfiTopBar()`); M4 `skipped`/`ineligible` banner; `Auto:` removed for missing/extra rows; `Compatible (int/float)` badge & `alignedCols` counter; completeness badge warns on suspected sentinels; `Normalize sentinels` & `Use row 1 as header` action buttons; M1 relationship `METRIC` badge |
| `static/js/charts.js` | `+27/-2` | Properly sizes empty M4 `<canvas>` to parent container and wraps text cleanly (no clipping) |
| `templates/index.html` | `+21/-10` | `Up to 15 MB` dropzone hint placeholder; `Selected` / `Selected · ready to check` pre-upload badges; `Continue to Configure Audit →` label; binary-classification notice on Step 4; `#mod4StatusBanner` |
| `tests/test_web_api.py` | `+33/-11` | Updated `test_regression_18` (`8 → 32` rows to satisfy `N >= 30`), `test_regression_7` (also clears `real_csv_path` + harmonized copy so LRU lazy reload doesn't rescue the intentionally corrupted session), and `test_regression_14`/`15` (opt into `25 MB` env cap for the `19.2 MB` Diabetic fixture while production default stays `15 MB`) |

### New Regression Test Files (`3` files, `12` tests)
- `tests/test_phase2_memory_and_lifecycle.py` (`4` tests)
- `tests/test_phase2_sentinels_and_ingestion.py` (`5` tests)
- `tests/test_phase2_m4_and_ui_contracts.py` (`3` tests)

---

## 3. Defect-by-Defect Root Cause & Fix Verification

| Defect | Root Cause | Implemented Fix | Verification |
| :--- | :--- | :--- | :--- |
| **`LIVE-D01`** (P0/P1) | Unbounded `_AUDIT_SESSIONS` retained 4 DataFrames per session indefinitely; no cell/RAM guard; ephemeral Render disk | LRU DataFrame eviction (`AVISHKAR_MAX_LOADED_SESSIONS`, default `1` on Render) protecting `benchmark`, active, and `RUNNING` sessions; disk-persisted lazy reload (`*_csv_path` populated in `persist_audit_session`); `AVISHKAR_MAX_TOTAL_UPLOAD_MB=24` & `AVISHKAR_MAX_ESTIMATED_RAM_MB=180` guards; `MemoryError` → `413` JSON | `test_phase2_memory_and_lifecycle.py` PASSED; 5×30k benchmark flat `11.44 MB` vs `57.22 MB` |
| **`LIVE-D02`** (P1) | `#btnValProceedToAudit` (`app.js:1444`) called `handleRunAudit()` directly, skipping Step 4; `charts.js:146` drew on unsized `300×150` canvas | Button routes to `goToWorkflowScreen(4)` with aligned target dropdown; Step 4 documents binary-only scope; `charts.js` sizes/wraps empty message; `#mod4StatusBanner` distinguishes `skipped` vs `ineligible` | Local Chrome E2E `task-2677` (`p2_m4_binary_ok.png`) |
| **`LIVE-D03`** (P1) | `app.js:2326` hardcoded `Completed Audit`; `get_audit_sessions_list()` emitted `{total, missing, underrepresented, equivalent}` vs frontend `{total_candidates, missing_count, underrepresented_count, equivalence_count}`; empty `()`; unescaped HTML | Canonical KPI keys + aliases in `services.py`; lifecycle-accurate badges (`Completed`, `Validated (Not Run)`, `Running`, `Failed`); hardcoded `4`/`89` removed; empty `()` omitted; `escapeHtml()` on History & `updateGfiTopBar()` | `test_phase2_m4_and_ui_contracts.py` PASSED; local E2E `xssTriggered: false`, `2,267/11/96/393` (`p2_audit_history.png`) |
| **`LIVE-D04`** (P1) | `profile_dataset()` checked only `isna()` and `"unknown"`, missing `4,262` `?` in `adult.csv` & `192,849` `?` in `diabetic_data.csv` | Non-destructive `detect_sentinel_missing_values()` (context-guarded: skips numeric/bool, never flags `"No"` or `-1`); Case 14 warning finding; opt-in symmetric `POST /api/validation/resolve/sentinels` on working copies only; completeness badge never says `100%` when sentinels exist | `test_phase2_sentinels_and_ingestion.py` PASSED; local E2E `adult.csv` shows `⚠️ Possible Hidden Missing Values (99 cells)` + `Normalize sentinels (?)` (`p2_adult_sentinels_step3.png`) |
| **`LIVE-D05`** (P1) | `execute_audit_analysis()` never checked `validation_status == "blocked"` (`N < 30` bypassed via API) | Server-side check after `if not aligned_cols:` rejects unresolved `hard_blocker` with `ValueError` → `HTTP 400` | `test_hard_blocker_n15_cannot_bypass_via_api` PASSED |
| **`LIVE-D06`** (P2) | Conflicting hardcoded limits: `services.py` (`25 MB`), `app.js` (`25 MB`), `app.py` / `render.yaml` (`50 MB`) | Single default **`15 MB`** (`AVISHKAR_MAX_UPLOAD_MB`), `24 MB` total, `180 MB` RAM; `/api/health` advertises limits and `app.js` syncs dropzone hints & validation dynamically | `test_default_limits_and_health_endpoint`, `test_total_payload_and_estimated_ram_guards` PASSED; E2E hints confirmed |
| **`LIVE-D07`** (P2) | `parse_uploaded_file()` always used `header=0`; `validation_service.py:272` substring check (`r_clean in s_clean`) mapped 13 cols to `'Y'` | Added `header_row` param + Case 15 banner-row detector + `POST /api/validation/resolve/header-row`; Case 3 now uses 1-to-1 safe matching (`min_len >= 3` substring + `SequenceMatcher >= 0.72`) | `test_case3_rejects_single_char_y_noise_and_detects_banner_row` PASSED |
| **`LIVE-D08`** (P2) | M1 omitted `metric_type` badge (making `age — traveltime` appear duplicated); M3 defaulted to `"Real mean"` / `"Synthetic mean"` | M1 adds `Pearson r` / `Spearman ρ` / `Cramér's V` pill; `gap_quantification.py` emits explicit `real_label` / `synth_label` | `test_m3_findings_emit_metric_specific_labels` PASSED; JS syntax OK |
| **`LIVE-D09`** (P2) | `app.js` rendered `Auto: <col>` for missing/extra columns | Renders `Auto: <col>` only for matched/compatible/type-mismatch pairs; `— Unmapped —` for missing/extra | Code-verified + `node --check` OK |
| **`LIVE-D10`** (P2) | `services.py` compared raw `str(dtype)` strings, flagging `int64` vs `float64` as `Type Mismatch`; `app.js` aligned counter excluded `numeric_compatible` | `_classify_type_family()` marks numeric family matches as `numeric_compatible` / `MATCH`; `app.js` displays `Compatible (int/float)` and counts them in `ALIGNED` | `test_int64_vs_float64_marked_numeric_compatible` PASSED; local E2E shows `15 TOTAL | 15 ALIGNED | 0 MISMATCHES` |
| **`LIVE-D11`** (P2/P3) | `pd.read_csv()` auto-renamed `age,age` → `age,age.1` before line 701 duplicate check ran | Added pre-Pandas `_check_csv_duplicate_headers()` via stdlib `csv.reader` raising `ValueError` (`HTTP 400`) | `test_duplicate_csv_headers_rejected_http_400` PASSED |
| **`LIVE-D12`** (P3) | `services.py:1725` returned hardcoded `"18 min 24 sec"` / `"14 sec"` | Measured wall-clock `duration_seconds` stored in `session.json` **before** building `global_fidelity_cache`; benchmark reports `"Not recorded"` | `test_audit_history_kpis_match_overview_kpis_and_no_hardcoded_duration` & `test_validated_session_kpis_none_and_m4_dataset_name_and_real_duration` PASSED |
| **`LIVE-D13`** (P3) | Pre-upload file boxes showed green `Uploaded` / `Uploaded just now` before upload | Changed to `Selected` / `Selected · ready to check` | Local E2E `task-2677` confirmed |
| **`LIVE-D14`** (P3) | `_run_utility_evaluation()` passed `target_column` as `dataset_name` | Added `dataset_name` param passing session name to `EvaluationTaskConfig` *(discrete integer bar-chart switch deferred as optional UI polish — noted in Limitations)* | `test_validated_session_kpis_none_and_m4_dataset_name_and_real_duration` PASSED |
| **Bonus (`SEC-D03`)** | Local E2E caught `<img src=x onerror="window.__xss=1">` executing inside `updateGfiTopBar()` (`app.js:3250`) | Applied `escapeHtml()` to both `sid` and `s.name || sid` in `updateGfiTopBar()` | Local E2E re-run (`task-2677`): `xssTriggered: false`, `http_errors: []` |

---

## 4. Test Execution Summary

| Run | Command / Scope | Result |
| :--- | :--- | :--- |
| New Phase 2 suite (`task-2642`) | `test_phase2_memory_and_lifecycle.py`, `test_phase2_sentinels_and_ingestion.py`, `test_phase2_m4_and_ui_contracts.py` | **`12 passed, 1 warning in 11.07s`** |
| Full offline suite (`task-2649`) | `pytest -k "not huggingface_discovery" -q -rs` | `421 passed, 3 failed, 1 deselected, 18 warnings in 171.75s` *(3 failures were legacy test assumptions: `test_regression_7`, `14`, `15`)* |
| Updated `test_web_api.py` (`task-2694`) | `pytest tests/test_web_api.py -k "not huggingface_discovery" -q -rs` | **`17 passed, 1 deselected in 56.16s`** *(combined offline total: **`424 passed, 0 failed, 1 deselected`**)* |
| JS syntax checks | `node --check static/js/{app,charts,api}.js` | All exit **`0`** |
| Local Chrome 159 CDP E2E (`task-2677`) | `verify_local_ui_phase2.py` (isolated `%TEMP%` `HISTORY_DIR`) | **PASS** (`xssTriggered: false`, `0` console/JS/HTTP errors) |

*Note:* The 3-test re-run (`task-2694`) verified the only modified test file; the remaining `407` tests from `task-2649` were untouched and passed.

---

## 5. Memory Measurements (Before vs After LRU Eviction)

Measured via `bench_memory_lru.py` uploading **5 sequential `30,000×25` real pairs** (`default_of_credit_card_clients.csv` + `synthetic.csv`, `2.90 MB + 2.90 MB` per upload) in an isolated `%TEMP%` `HISTORY_DIR`:

| Upload Iteration | Unbounded (`MAX_LOADED=999`) Custom DF RAM | Loaded Sessions | Phase 2 LRU (`MAX_LOADED=1`) Custom DF RAM | Loaded Sessions |
| :---: | :---: | :---: | :---: | :---: |
| 1 | `11.44 MB` | 1 | **`11.44 MB`** | 1 |
| 2 | `22.89 MB` | 2 | **`11.44 MB`** | 1 |
| 3 | `34.33 MB` | 3 | **`11.44 MB`** | 1 |
| 4 | `45.78 MB` | 4 | **`11.44 MB`** | 1 |
| 5 | **`57.22 MB`** *(linear growth)* | 5 | **`11.44 MB`** *(flat — **80.0% lower**)* | 1 |
| Lazy reload of session #0 | `30,000` rows | — | **`30,000` rows** *(transparent disk reload)* | — |

*Measurement transparency note:* `GetProcessMemoryInfo` via `ctypes` returned `0.0` on this Windows host (symbol mismatch with `K32GetProcessMemoryInfo`), so the exact metric reported above is `df.memory_usage(deep=True).sum()` across all custom sessions in `_AUDIT_SESSIONS` (the true driver of multi-session DataFrame retention). A previous `tracemalloc` run was aborted after 180s due to instrumentation overhead.

---

## 6. Session Lifecycle & Restart Behavior

- **Active & `RUNNING` protection:** `_evict_lru_session_dataframes()` never evicts `benchmark`, `get_active_session_id()`, or any session with `lifecycle_state == "RUNNING"`, and never evicts a session unless `session.json`, `real.csv`, and `synth.csv` already exist on disk.
- **Eviction ≠ Persistence:** LRU eviction keeps **RAM** bounded while leaving files intact in `AVISHKAR_HISTORY_DIR` during a container's lifetime. **It does NOT solve session loss across Render Free Tier restarts or redeploys**, because Render Free Tier uses an **ephemeral container filesystem**. True restart persistence requires attaching a Render Persistent Disk or migrating session storage to external object storage + database.

---

## 7. Remaining Limitations (Honest Scope Boundary)

1. **Ephemeral Render Free Tier Disk:** Custom sessions will still disappear on container restart/redeploy until persistent storage is provisioned.
2. **Module 4 Binary-Only:** Regression and multiclass targets remain deferred to a separately designed and validated phase (explicitly rejected/documented as `ineligible`).
3. **Large Datasets (`> 15 MB` / `> 180 MB` est. RAM):** `diabetic_data.csv` (`19.2 MB` per file) and `online_retail.csv` (`48.6 MB`) are now **gracefully rejected with HTTP `400`/`413` JSON** on Free Tier instead of crashing with `502`, until deployed on a higher-RAM tier with streaming ingestion.
4. **Optional Deferred UI Polish:** Discrete bar-chart switching for low-cardinality integer columns (e.g., `Dalc` spline ticks in M1) and inline M4 target-selector widget directly inside the Module 4 tab (users currently configure targets in Step 4).
5. **Pre-existing Security Limitations (Public Deployment):** Authentication/session ownership (`SEC-D04`), CSRF/security headers (`SEC-D06`), and raw `str(e)` in some route errors (`SEC-D05`) were outside Phase 2 scope. Do not upload confidential data to the public Render URL.
6. **Live Render Not Re-tested Yet:** Fixes exist strictly locally on `fix/phase2-live-remediation` (not committed, pushed, or deployed).

---

## 8. Recommended Next Step

1. Review the diff (`git diff`) on `fix/phase2-live-remediation` and local E2E screenshots under `scratch/live_campaign/phase2_local_e2e/`.
2. When approved, commit selectively on `fix/phase2-live-remediation`, merge to `main` via fast-forward/PR, push (triggering Render `autoDeploy`), and run a **lightweight live verification** (small-to-medium CSVs `≤ 10 MB` + `adult.csv` sentinel slice + `credit_card.xls` banner check + `/api/health` verifying `max_upload_mb: 15`, `max_total_upload_mb: 24`).
3. Plan Phase 3 separately if persistent storage, authentication, or Module 4 regression/multiclass support are required.

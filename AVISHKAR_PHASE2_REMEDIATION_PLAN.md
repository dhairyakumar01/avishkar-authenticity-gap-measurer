# Avishkar — Phase 2 Controlled Remediation Plan

**Project:** The Oblivion's Synthetic-Data Authenticity Gap Measurer (Avishkar / AuthentiCheck UI)  
**Verified Release Baseline (`main`, untouched):** `9ac20d84d374cd6a793e22fc8ad86ac93872e931`  
**Dedicated Remediation Branch:** `fix/phase2-live-remediation` (branched directly from `9ac20d8`, tracked tree clean, 17 untracked reports preserved)  
**Source Evidence Report:** [`AVISHKAR_LIVE_RENDER_END_TO_END_DATASET_VALIDATION_REPORT.md`](AVISHKAR_LIVE_RENDER_END_TO_END_DATASET_VALIDATION_REPORT.md)  
**Status:** **`PLANNING ONLY — NO PRODUCTION CODE MODIFIED, NO COMMITS/PUSHES/DEPLOYS`**

---

## 1. Executive Summary & Planning Constraints

This plan addresses all 14 live-confirmed defects (`LIVE-D01`–`LIVE-D14`) discovered during the real Chrome 159 CDP campaign on Render (`9ac20d8`). Every root cause below was verified directly against the current source files on `fix/phase2-live-remediation`.

**Non-negotiable design principles:**
1. **Minimal, surgical changes** — no architectural rewrites, no speculative refactoring, no changes to validated scientific methods (FDR, TOST, Newcombe, Wilson, `CAL-D01`, `Module4Evaluator`).
2. **Scientific honesty over cosmetic silence** — do not silently coerce categorical values to `NaN`, do not claim persistence is solved by LRU eviction, and do not silently discard an active user session to free RAM.
3. **One authoritative contract** — unify KPI schemas, upload limits, dtype family comparisons, and lifecycle badges across backend and frontend.

---

## 2. Defect-by-Defect Root Cause Analysis & Smallest Correct Fixes

### `LIVE-D01` (P0/P1) — Unbounded `_AUDIT_SESSIONS` Memory Retention, Render `512 MB` OOM / `502`, & Ephemeral Session Loss
- **Exact Root Cause:**
  - `src/authenticity_gap/web/services.py:140, 410, 783` — module-global `_AUDIT_SESSIONS` grows without bound; there is **no LRU cap, no eviction, and no release of DataFrames** after `execute_audit_analysis()` finishes.
  - `services.py:331–360, 428–432, 783–821` — each custom session keeps **4 full DataFrames in RAM** (`real_df`, `synth_df`, `harmonized_real_df`, `harmonized_synth_df`) **plus** `primary_report` (`7–8 MB` dict), `global_fidelity_cache`, `local_reality_coverage_cache`, `gap_quantification_cache`, and `_cached_flattened_local_gaps`.
  - `services.py:564–600` (`get_session`) — reloads all 4 CSVs eagerly into RAM whenever touched and never releases them; `get_audit_sessions_list()` (`services.py:497–498`) reads `len(s["real_df"])`, returning `0` after disk reload when `real_df is None`.
  - `services.py:625–720` (`parse_uploaded_file`) — holds `file_bytes` + `io.BytesIO(file_bytes)` + `xlrd` `rows` list + `df` simultaneously; for `DS-09` (`2×19.2 MB`, 101k×50 string-heavy CSVs), peak allocation exceeds Render Free Tier's `512 MB` RAM even on a fresh container.
  - `render.yaml` (`plan: free`) — **ephemeral container filesystem** wipes `/app/data/history/` on every container restart (confirmed live: all 7 custom sessions vanished after the `502` restart).
- **Consequential?** **Yes — architectural & operational.**
- **Expected Behavior & Smallest Correct Fix:** See dedicated **Section 4 (Memory & Persistence Strategy)**.
- **Dependencies & Risks:** Must coordinate with `get_audit_sessions_list()` (persist `real_row_count` / `synth_row_count` in `session.json` so row counts work when DataFrames are unloaded) and `resolve_*` / `execute_audit_analysis()` (lazy-load DataFrames cleanly when needed).

---

### `LIVE-D02` (P1) — Step 4 Configure Audit Bypass & Module 4 Empty-State Clipping
- **Exact Root Cause:**
  - `static/js/app.js:2107` — `#btnValProceedToAudit` (`"Run Check Analysis →"`) directly invokes `executeAuditPipeline()` (jumping straight to Step 5 execution), **completely skipping Step 4 (`Configure Audit`)** where `#cfgTargetColumn`, `#cfgMaxDimension`, `#cfgMinSupport`, and `#cfgDelta` live. Consequently, `document.getElementById("cfgTargetColumn")?.value || null` (`app.js:2097`) is always `null`, so **4/4 live UI audits skipped Module 4**.
  - `static/js/charts.js:146` — `c2d.fillText("Utility metrics unavailable — run an evaluation to display chart.", ctx.width / 2, ctx.height / 2)` draws onto an unsized default `300×150` HTML `<canvas>` without sizing to `clientWidth` or wrapping lines, visibly clipping to `"netrics unavailable — run an evaluation to display"`.
  - Module 4 view (`templates/index.html:1050–1105`, `static/js/app.js:5000–5130`) has **no button or inline control** to select a target column and trigger `POST /api/downstream-utility/evaluate` when Module 4 was skipped.
- **Consequential?** **Yes — scientific completeness (omits downstream utility pillar on default user journey).**
- **Expected Behavior:**
  1. Step 3 `#btnValProceedToAudit` transitions cleanly to **Step 4 (`Configure Audit`)** (`goToWorkflowScreen(3)` / step indicator 4), labeled `"Continue to Configure Audit →"`.
  2. Step 4 populates `#cfgTargetColumn` strictly from **aligned columns** (`harmonized` / common columns present in both real and synthetic datasets, not `realProf.inferred_types` which may include unmapped/excluded columns!). Note: show binary/class-count hint per column if available, and allow explicit `"None / Skip Downstream Utility (unsupervised)"` selection.
  3. Step 4 `#btnRunAudit` executes `/api/audit/run` with the user-selected `target_column`.
  4. Module 4 empty state renders clean, wrapped HTML/responsive canvas text (never clipped) and clearly distinguishes `"Skipped (unsupervised audit — no target column selected)"` vs `"Ineligible (e.g., multiclass/constant target)"` vs `"Failed"` vs `"Not evaluated"`, plus a button navigating to Step 4 / inline target selector to run `POST /api/downstream-utility/evaluate`.
- **Regression Tests:**
  - JS/Playwright-or-CDP test: clicking Step 3 proceed button opens Step 4 (`#cfgTargetColumn` visible), does **not** fire `/api/audit/run` yet; selecting a binary target and clicking `#btnRunAudit` sends `target_column` in JSON payload and populates Module 4.
  - Multiclass target (`G3`, 17 classes): returns `status: "ineligible"` with explicit explanation; UI displays ineligibility banner (never fabricated zeros or clipped text).
  - Unsupervised (`""`): returns `status: "skipped"`; UI shows explicit `"Skipped"` banner and action to run evaluation.
- **Dependencies & Risks:** Low risk; check existing tests or scripts referencing `#btnValProceedToAudit` label/behavior.

---

### `LIVE-D03` (P1) — Audit History False `COMPLETED AUDIT` Badge, KPI Key Mismatch, Empty `()`, & XSS Surface
- **Exact Root Cause:**
  - `static/js/app.js:2326` — unconditionally outputs `<span class="session-badge-custom">Completed Audit</span>` for every non-benchmark session regardless of `lifecycle_state` (`VALIDATED`, `RUNNING`, `FAILED`, `COMPLETED`).
  - **KPI schema split inside `services.py`:**
    - `get_audit_sessions_list()` (`services.py:508–517`) returns `{total, missing, underrepresented, equivalent}`.
    - `get_overview_kpis()` (`services.py:1815–1845`) returns `{total_candidates, missing_count, underrepresented_count, equivalence_count}`.
    - Frontend Audit History (`app.js:2341–2344`) reads `total_candidates`, `missing_count`, `underrepresented_count`, `equivalence_count` from `get_audit_sessions_list()` → **all 4 are `undefined`**, triggering hardcoded fallbacks (`2,267`, `11`, **`4` instead of `96`**, **`89` instead of `393`**) for benchmark and **`—`** for every custom completed audit!
    - Frontend Screen 5 (`app.js:2164–2167`) reads those same keys from `auditRes.kpis` (which *does* call `get_overview_kpis()`) — keep `get_overview_kpis()` intact and unify `get_audit_sessions_list()` to return canonical keys (preserving old keys temporarily only if an external test relies on them, or updating both cleanly).
  - `app.js:2333` — `Source: ${audit.source_info.source} (${audit.source_info.repo_id || ""})` prints literal empty `()` whenever `repo_id` is absent.
  - `app.js:2349` — interpolates `audit.name` and `sourceText` into `innerHTML` without `escapeHtml()` (`SEC-D03` XSS vector).
- **Consequential?** **Yes — scientific reporting accuracy & security.**
- **Smallest Correct Fix:**
  1. In `services.py:get_audit_sessions_list()`, include canonical `total_candidates`, `missing_count`, `underrepresented_count`, `equivalence_count` (matching `get_overview_kpis()`; keep existing `total`, `missing`, `underrepresented`, `equivalent` aliases for backward API compatibility per `PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md`).
  2. In `app.js:2324–2355`, map badge strictly from `audit.lifecycle_state` (`COMPLETED` → `Completed`, `VALIDATED` → `Validated (Not Run)`, `RUNNING` → `Running`, `FAILED` → `Failed`), remove **all** hardcoded fallback numbers (`2,267`, `11`, `4`, `89`), omit `(${repo_id})` when empty, and escape `audit.name`, `audit.domain`, `sourceText`, and `audit.id` with `escapeHtml()`.
- **Regression Tests:**
  - Backend pytest: verify `get_audit_sessions_list()` benchmark KPIs equal `get_overview_kpis("benchmark")` (`equivalent == 393`, `underrepresented == 96`, `missing == 11`, `total == 2267`).
  - Verify `VALIDATED` custom session reports `kpis: null` and UI badge `"Validated (Not Run)"` (never `"Completed Audit"`).
  - Verify `audit.name = "<img src=x onerror=alert(1)>"` is HTML-escaped in rendered Audit History markup.

---

### `LIVE-D04` (P1) — Sentinel Missing Values (`?`) Invisible to Profiler
- **Exact Root Cause:**
  - `src/authenticity_gap/data_preparation.py:186–188` — `explicit_missing_value_counts` counts only `df[col].isna().sum()`.
  - `data_preparation.py:211–227` — `literal_unknown_counts` checks only a single `unknown_token="unknown"` string.
  - `services.py:678` — `pd.read_csv()` uses Pandas default `na_values`, which omits `"?"`, `"-"`, `"N/A"` (with whitespace), etc.
  - Verified impact: **`adult.csv`** has **`4,262` literal `?`** cells (`workclass`: 1,836, `occupation`: 1,843, `native-country`: 583), displayed as **`0.0% MISSING CELLS` / `High Data Completeness (100%)`**. **`diabetic_data.csv`** has **`192,849` literal `?`** cells (`weight`: 98,569 [96.9%], `medical_specialty`: 49,949, `payer_code`: 40,256, `race`: 2,273, `diag_1/2/3`: 1,802) in addition to `181,168` `NaN` cells.
- **Consequential?** **Yes — major scientific & data-quality impact.**
- **Expected Behavior & Scientific Design:** See dedicated **Section 5.1 (Sentinel Missingness Scientific Design)**.
- **Smallest Correct Fix:** Add non-destructive **suspected sentinel detection** (`?`, `??`, `N/A`, `NA`, `null`, `none`, `missing`, `unknown`, `-`, empty/whitespace-only) in `profile_dataset()` as a separate field `suspected_sentinel_missing_counts: Dict[str, Dict[str, int]]` (with **strict context guards** so valid values like `"No"`, `"-"`, or numeric `-1` are never blindly coerced!). Keep raw DataFrames untouched until the user explicitly confirms sentinel normalization (symmetric across **both** real and synthetic harmonized copies!).

---

### `LIVE-D05` (P1) — Backend `/api/audit/run` Bypasses Validation `hard_blocker` (`WF-D07`)
- **Exact Root Cause:**
  - `src/authenticity_gap/web/services.py:894–935` (`execute_audit_analysis`) checks `if not aligned_cols` and `validate_dataset_compatibility()`, **never checking `validation_report["validation_status"] == "blocked"`**.
  - Verified live: `tiny_n15` (`student-por.head(15)`) produced `validation_status="blocked"`, `hard_blocker=1` (`N < 30`), yet `POST /api/audit/run` returned **`HTTP 200 completed`**.
- **Consequential?** **Yes — scientific validity (permits subgroup mining on `N=15`).**
- **Smallest Correct Fix:** At the start of `execute_audit_analysis()` (after applying optional `column_mapping` and re-evaluating validation if `column_mapping` changed), reject with `ValueError("Audit blocked by unresolved validation hard blocker(s): ...")` (mapped to `HTTP 400` in `routes.py:429`) when `validation_status == "blocked"` or `finding_counts.hard_blocker > 0`.
  - **Risk check:** Ensure existing tests that call `execute_audit_analysis()` on valid small synthetic fixtures (`>= 30` rows) continue to pass; inspect any test using `< 30` rows before implementing!
- **Regression Test:** `tiny_n15` uploaded → `validation_status == "blocked"` → `POST /api/audit/run` returns **`HTTP 400`**, session remains `VALIDATED` (never `COMPLETED`), no `primary_report` created.

---

### `LIVE-D06` (P2) — Upload Size Limit Mismatch (`25 MB` UI vs `50 MB` Backend)
- **Exact Root Cause:**
  - `static/js/app.js:712–713` hardcodes `const maxBytes = 25 * 1024 * 1024;` (`"One or more files exceed the 25 MB size limit."`).
  - `templates/index.html:1568, 1655` hardcode `"Supports CSV, XLSX, XLS · Up to 25 MB"`.
  - `src/authenticity_gap/web/app.py:33–36` & `render.yaml:12` default `AVISHKAR_MAX_UPLOAD_MB` to **`50`** (`/api/health` advertises `"max_upload_mb": 50`).
- **Smallest Correct Fix:** Fetch `max_upload_mb` from `/api/health` on app bootstrap (`State.maxUploadMb`), update both dropzone hints and `handleInspectDatasets()` dynamically from that single source of truth. **Recommended production config for Render Free Tier (`512 MB` RAM):** set `AVISHKAR_MAX_UPLOAD_MB` in `render.yaml` to a realistic safe limit (e.g., **`15`** or **`20` MB** total / per file) until streaming ingestion and higher RAM tier are enabled!

---

### `LIVE-D07` (P2) — Excel Banner-Row Ingestion & Case 3 Substring Bug (`PAY_0 → Y`)
- **Exact Root Cause:**
  1. `services.py:642–654` (`parse_uploaded_file` `.xls` fast path) and `pd.read_excel(buffer)` (`.xlsx`) always treat row 0 as headers (`raw_header = sheet.row_values(0)`). On `default_of_credit_card_clients.xls`, row 0 is `['Unnamed: 0', 'X1', …, 'X23', 'Y']` and **row 1** (`df.iloc[0]`) is **`['ID', 'LIMIT_BAL', …, 'default payment next month']` — an exact 25/25 verbatim match with `default_of_credit_card_clients_synthetic.csv`**.
  2. `src/authenticity_gap/web/validation_service.py:272`:
     ```python
     if r_clean == s_clean or r_clean in s_clean or s_clean in r_clean:
     ```
     Because `'y'` is 1 character long, `'y' in s_clean` matches **13 synthetic columns** (`PAY_0`, `PAY_2..6`, `PAY_AMT1..6`, `defaultpaymentnextmonth`), all proposed as mappings to `'Y'`.
- **Consequential?** **Yes — UX & data ingestion reliability.**
- **Smallest Correct Fix:**
  1. **Banner-row detection (advisory, never silent destructive auto-rewrite without disclosure!):** In `parse_uploaded_file()` / `create_and_ingest_custom_audit()`, detect when row 0 of an uploaded Excel file has mostly string tokens matching `Unnamed:`/generic `X1..Xn` headers OR matches `>= 70%` of the companion dataset's headers (`header_row_candidate = 1`). Expose an explicit `header_row` option on upload/replace (`POST /api/audit/upload` + `POST /api/validation/resolve/header-row`) and a clear one-click UI action in Step 3: `"Row 1 matches 25/25 synthetic column names — use Row 1 as header?"` (re-parses cleanly on the harmonized copy/re-ingested version, bumps `dataset_version`, logs transformation in `transformation_audit_log`).
  2. **Case 3 matcher (`validation_service.py:270–274`):** Require minimum token length `>= 3` for substring matching (`min(len(r_clean), len(s_clean)) >= 3`), or exact equality for `< 3` chars, and rank with `difflib.SequenceMatcher` (`ratio >= 0.72`), keeping **1-to-1 best-match candidates** (never mapping 13 columns to `'Y'`).
- **Regression Tests:**
  - `default_of_credit_card_clients.xls` vs `default_of_credit_card_clients_synthetic.csv`: Case 3 produces **0 bogus `→ Y` suggestions**; banner-row candidate `header_row=1` is detected with `25/25` overlap; applying `header_row=1` yields `30,000` numeric rows, `25/25` aligned columns, `0` hard blockers!
  - `test_real.csv` vs `remappable_synth.csv`: existing mapping behavior preserved.

---

### `LIVE-D08` (P2) — Duplicate M1 Relationship Rows & M3 Metric/Title Mislabeling
- **Exact Root Cause:**
  - M1 (`services.py:1602–1610`): backend emits both `pearson_correlation` (`Pearson (r)`) and `spearman_correlation` (`Spearman (ρ)`) for each numeric pair, so the M1 `Column Relationships` table renders `age — traveltime` twice (`0.03/-0.07` and `0.07/-0.05`) without showing the metric type!
  - M3 (`static/js/app.js:4852–4853`): `realLabelEl.textContent = finding.real_label || "Real mean"` — backend `gap_quantification.py` omits `real_label` / `synth_label`, so **Cramér's V (`0.71` vs `0.05`)** and **subgroup prevalences (`22.3%` vs `8.5%`)** are both falsely labeled **`Real mean` / `Synthetic mean`**.
  - M3 (`DS-03_m3.png`): card header truncates a 2D conjunction (`pay 4: ≤ -1.0 & bill amt3: ≤ 2650.8`) to **`Pay 4: ≤ -1.0`**.
- **Smallest Correct Fix:**
  - Add a `METRIC` badge/column (`Pearson r` / `Spearman ρ` / `Cramér's V`) in M1 `Column Relationships` table (or default view to one primary metric with toggle).
  - Emit explicit `real_label` / `synth_label` per finding category in `gap_quantification.py` (`Real prevalence` / `Synthetic prevalence`, `Real Cramér's V` / `Synthetic Cramér's V`, `Real Pearson r` / `Synthetic Pearson r`, `Real mean` / `Synthetic mean`) and display the full condition label in M3 card heading.

---

### `LIVE-D09` (P2) — Misleading `Auto: <col>` Dropdowns for Missing/Extra Columns
- **Exact Root Cause:** `static/js/app.js:1140` unconditionally emits `<option value="${colName}">Auto: ${colName}</option>` regardless of `normStatus` (`missing_in_synth` or `extra_in_synth`).
- **Smallest Correct Fix:** Render `Auto: ${colName}` **only** when `normStatus` is `"match"` or `"type_mismatch"`. For `"missing_in_synth"` and `"extra_in_synth"`, default the `<select>` to `<option value="">— Unmapped —</option>` (plus valid candidate mapping options and `Exclude`).

---

### `LIVE-D10` (P2) — Over-Strict `int64` vs `float64` Flagged as `Type Mismatch` in Schema Table
- **Exact Root Cause:** `validation_service.py:307–309` correctly checks `r_is_num != s_is_num` (so `int64` vs `float64` is NOT a validation finding!). However, `services.py:754–756` uses string equality (`status = "MATCH" if r_type == s_type else "MISMATCH"`), causing the Schema Alignment table to flag `age`, `capital-gain`, `capital-loss`, `fnlwgt` on `adult.csv` as **`▲ Type Mismatch`**.
- **Smallest Correct Fix:** Compare dtype **families** (`_classify_type_family()` already exists in `data_preparation.py:244`!) in `services.py:754–756` (and check `replace_session_dataset()`): `int64` vs `float64` → `norm_status: "numeric_compatible"` (`Match (int/float)` informational badge), NOT `"type_mismatch"`.

---

### `LIVE-D11` (P2/P3) — Duplicate CSV Headers Silently Renamed (`age.1`)
- **Exact Root Cause:** `services.py:678` calls `pd.read_csv()` (which silently mangles duplicate headers `age,age` → `age,age.1` **before** line 701 runs!). Thus the duplicate-header check at `services.py:701–704` (`col_counts[col_counts > 1]`) is **dead code for CSV files**!
- **Smallest Correct Fix:** Inspect the raw parsed CSV header line (via stdlib `csv.reader` on the first row) *before* Pandas mangling, and either raise explicit `ValueError("Dataset contains duplicate column names: ...")` (consistent with the existing intent at line 704!) or emit a clear Case-level validation warning if auto-disambiguation is preferred. **Recommended:** Raise `ValueError` for exact duplicate headers on upload (fail-fast, prevents silent misalignment across real/synth).

---

### `LIVE-D12` (P3) — Hardcoded Audit Durations (`"18 min 24 sec"` / `"14 sec"`)
- **Exact Root Cause:** `services.py:1725` returns `"duration": "18 min 24 sec" if (session and session.get("type") == "benchmark") else "14 sec"`. `execute_audit_analysis()` never measures elapsed wall-clock time.
- **Smallest Correct Fix:** Capture `t0 = time.monotonic()` in `execute_audit_analysis()`, store `session["duration_seconds"] = round(time.monotonic() - t0, 2)` (and persist in `session.json`), return real formatted duration in `_format_global_fidelity_dict()` and M3 header (showing `"Not recorded"` for precomputed benchmark rather than fabricated `"18 min 24 sec"`).

---

### `LIVE-D13` (P3) — Misleading Pre-Upload Green `✓ Uploaded` Badge
- **Exact Root Cause:** `static/js/app.js:678` sets `"Uploaded just now"` and `templates/index.html` renders green `Uploaded` badge inside `showFileBox()` on local `<input type="file">` change — *before* `Check my datasets` actually sends bytes to `/api/audit/upload`.
- **Smallest Correct Fix:** Change label to `"Selected · ready to check"` (`"Selected"` neutral badge) on file selection; switch to green `"Uploaded"` only after `/api/audit/upload` returns `201`.

---

### `LIVE-D14` (P3) — Discrete Integer Spline Overshoot & `Module4Evaluator.dataset_name`
- **Exact Root Cause:**
  - `services.py:1379` passes `dataset_name=str(target_column)` instead of `session.get("name")` (note: `_run_utility_evaluation` signature lacks `dataset_name` parameter).
  - M1 `Column Comparison` chart renders smoothed continuous KDE/spline with fractional ticks (`1.1..4.9`) for low-cardinality discrete integers (`Dalc`: `{1,2,3,4,5}`).
- **Smallest Correct Fix:** Pass `dataset_name=session.get("name")` into `_run_utility_evaluation()` → `EvaluationTaskConfig`. In M1 chart renderer (`charts.js`), switch to grouped bar chart when integer unique count `<= 12`.

---

## 3. Memory Architecture & Persistence Strategy (`LIVE-D01`)

### Current Memory Footprint Audit
Per active custom session in `_AUDIT_SESSIONS`:
- Raw `real_df` + `synth_df` (`2×` dataset size; string/object columns in Pandas take **3–6× raw CSV bytes**!).
- `harmonized_real_df` + `harmonized_synth_df` (**another `2×`** copy because `apply_harmonization` copies even when zero mappings/exclusions exist!).
- `primary_report` dict (`~7–8 MB` in memory, serialized verbatim into `session.json`!).
- `local_reality_coverage_cache`, `gap_quantification_cache`, `global_fidelity_cache`, `_cached_flattened_local_gaps`.
- **No eviction**, **no max count**, **no `del` of DataFrames after audit completion**.

### Evaluation of Options
| Mechanism | Solves Multi-Session OOM? | Solves Single Large Dataset OOM (`DS-09`)? | Solves Restart Persistence? | Notes |
| :--- | :---: | :---: | :---: | :--- |
| **A. LRU Eviction of DataFrames Only** (`max_loaded=1`, keep `session.json` metadata & report summaries on disk) | **Yes** (bounds retained RAM to `benchmark` + 1 active session) | **Partial** (still needs `del` of temp copies & single-copy harmonization) | **No** (Render Free Tier disk is ephemeral) | **Recommended immediate code fix** — never deletes sessions from disk or history! |
| **B. Zero-Copy Harmonization + Temporary Object Cleanup** | Helps (cuts peak per session by ~40–50%) | **Yes** for medium datasets (30–50k); **partial** for 101k×50 string-heavy on `512 MB` | **No** | Skip `.copy()` when no mapping/exclusion/type-conversion exists; `del real_bytes, synth_bytes, rows` immediately; read CSVs with `dtype=str`/categorical optimization only if safe; call `gc.collect()` after audit. |
| **C. Persistent Disk Volume / External Storage** (Render Persistent Disk, S3/R2 + SQLite/Postgres metadata) | No | No | **Yes** | **Only real fix for persistence across restarts/deploys.** Requires paid Render plan (`$7/mo` Starter + disk) or external object store. |
| **D. Explicit Admission Guard on Free Tier** | Yes | Yes (clean HTTP `413`/`422` JSON instead of `502` OOM crash!) | No | Cap file size (`AVISHKAR_MAX_UPLOAD_MB=15`) and/or row×col cell budget (e.g., `AVISHKAR_MAX_CELLS=1_500_000`) with honest JSON error message explaining the limit. |

### Recommended Safe Eviction & Active-Session Protection Policy
1. **Never delete session metadata or persisted disk files** on eviction — evict **only in-memory DataFrames** (`real_df`, `synth_df`, `harmonized_real_df`, `harmonized_synth_df`) and heavy `_cached_flattened_local_gaps`!
2. **Never evict:**
   - The `benchmark` session (small canonical holdout, read-only).
   - The **currently active** session (`get_active_session_id()`).
   - Any session with `lifecycle_state == "RUNNING"` (or currently pinned via a thread-safe reference counter / lock while a request holds it).
3. **LRU tracking:** Update `session["_last_accessed"] = time.monotonic()` on `get_session()`. When a new session is ingested or loaded, evict DataFrames (setting them to `None` + `gc.collect()`) from the least-recently-used **non-active, non-running, already-persisted** custom session so at most **`AVISHKAR_MAX_LOADED_SESSIONS` (default `1` on production, configurable)** non-benchmark sessions hold DataFrames in RAM simultaneously.
4. **Persist `real_row_count` / `synth_row_count` & `duration_seconds`** in `session.json` so `get_audit_sessions_list()` works with **zero DataFrame reloads**.
5. **Do not claim restart persistence on Free Tier:** Explicitly document in `render.yaml` / UI footer / README that custom sessions on Render Free Tier are **ephemeral across restarts/redeploys** until a persistent volume or external store is attached.

---

## 4. Scientific Correctness Criteria

### 4.1 Missing-Value Sentinel Detection (`LIVE-D04`)
- **Problem:** Datasets like UCI Adult (`?` = 4,262) and UCI Diabetic (`?` = 192,849) encode missingness with string tokens that Pandas does not parse as `NaN` by default.
- **Rules to guarantee scientific rigor (NO silent corruption!):**
  1. **Candidate sentinel token set (case-insensitive, stripped):**
     - High-confidence structural tokens: `"?"`, `"??"`, `"n/a"`, `"na"`, `"null"`, `"none"`, `"#n/a"`, `"nan"`, `"."`
     - Ambiguous tokens (flagged as *informational/contextual only*, never auto-converted!): `"-"`, `"--"`, `"unknown"`, `"missing"`, `""` (empty/whitespace-only in object cols).
  2. **Context guards — never blindly coerce valid categories:**
     - Never treat `"No"`, `"N"`, `"F"`, `"M"`, `"0"`, or numeric `-1` as generic missing sentinels (e.g., `pdays=-1` in Bank Marketing is a domain-specific *sentinel*, handled separately by `sentinel_rules`).
     - Restrict sentinel detection to `object`, `string`, and `Categorical` dtypes (skip true numeric/boolean dtypes).
  3. **Two-stage transparent reporting (non-destructive by default):**
     - **Stage 1 (Detection in `profile_dataset()`):** Report `explicit_missing_value_counts` (`NaN`) **separately** from `suspected_sentinel_missing_counts` (e.g., `{"workclass": {"?": 1836}}`) and `total_suspected_sentinel_cells`. In Step 3 UI, **never** show `"High Data Completeness (100%)"` when suspected sentinels exist — show amber **`"Possible hidden missing values detected (4,262 cells using '?')"`** with per-column breakdown.
     - **Stage 2 (Explicit User-Confirmed Normalization — Symmetric!):** Expose an opt-in Step 3 action (`POST /api/validation/resolve/sentinels` with `tokens: ["?"]`). When confirmed, apply the replacement **identically to BOTH `harmonized_real_df` AND `harmonized_synth_df`** (raw `real_df`/`synth_df` remain untouched!), re-run numeric inference if a column becomes numeric after removing `?` (e.g., numeric strings mixed with `?`), log the action in `transformation_audit_log`, invalidate stale caches via `_invalidate_session_outputs()`, persist CSVs (`overwrite_csvs=True`), and recompute validation/missingness metrics!
  4. **Dtype & Harmonization Safety:** Replacing `"?"` with `pd.NA`/`np.nan` in a categorical column must keep its `object`/`category` dtype intact (never coerce unrelated categories); missing-rate differences (`real_missing_rate` vs `synth_missing_rate`) in M1/M2/M3 must reflect the harmonized datasets consistently.
- **Required Tests:**
  - `adult.csv` sample: detects `workclass`, `occupation`, `native-country` `?` counts accurately; completeness badge is NOT `100%`; after opt-in normalization of `["?"]`, both `real` and `synth` convert `? → NaN` identically while raw DataFrames keep `?`.
  - `diabetic_data.csv` sample: detects `weight` (`96.9%` `?`), `medical_specialty`, `payer_code`, `race`, `diag_1/2/3`.
  - Negative test: column with valid category `"No"`, `"Not Applicable"`, or numeric `-1` is **NOT** flagged or altered.
  - Asymmetric sentinel test: `?` present in real only → detected and surfaced as a real-vs-synth missingness shift after normalization.

### 4.2 Module 4 (`Predictive Performance`) Criteria (`LIVE-D02`)
- **Verified current engine capability:** `Module4Evaluator` (`src/authenticity_gap/module4/evaluator.py`, `trainer.py`) supports **binary classification only** (`RandomForest`, `LogisticRegression`). **Regression and multiclass classification are NOT currently implemented.**
  - **Scope decision:** Keep `Module4Evaluator` strictly binary in Phase 2 (do **not** invent unvalidated regression metrics hastily). Explicitly surface supported-task guidance on Step 4 (`"Binary classification targets only; multiclass/regression targets are skipped with an explicit notice."`). If regression is later requested, plan it as a dedicated scientific Phase 3 module with RMSE/MAE/R² + paired bootstrap CIs.
- **Required Behavior:**
  - Step 3 always routes to **Step 4 (`Configure Audit`)** so users can pick a target column (or explicitly choose unsupervised/skip).
  - Step 4 passes `target_column` accurately into `POST /api/audit/run`.
  - Binary target (e.g., `default payment next month`, `income`, `y`, `promoted`) executes `Module4Evaluator` cleanly and displays metrics + subgroup ΔF1.
  - Multiclass target (e.g., `G3` with 17 classes, `readmitted` with 3 classes) returns `status: "ineligible"` with exact reason and class count; UI displays clear notice.
  - Skipped audit (`target_column: null`) returns `status: "skipped"`; UI displays clear notice with button to configure/run M4 (never clipped canvas text).

---

## 5. Prioritized Implementation Sequence (4 Controlled Waves)

| Wave | Scope | Files Touched | Risk | Gate to Advance |
| :--- | :--- | :--- | :---: | :--- |
| **Wave 1 — Workflow, History & Guardrails (P1, Fast High-Impact)** | `LIVE-D02` (Step 4 route + M4 empty state + run CTA), `LIVE-D03` (KPI key alignment, badges, `()`, XSS escaping), `LIVE-D05` (`WF-D07` backend blocker enforcement), `LIVE-D12` (real `duration_seconds`), `LIVE-D13` (`Selected` badge) | `static/js/app.js`, `static/js/charts.js`, `templates/index.html`, `src/authenticity_gap/web/services.py` | Low | Targeted pytest + JS syntax + offline suite green + local Chrome CDP verification of Step 3→4→M4 & History |
| **Wave 2 — Scientific Data Quality & Ingestion (P1/P2)** | `LIVE-D04` (sentinel `?` detection + opt-in symmetric normalization), `LIVE-D07` (Excel banner detection/override + Case 3 fix), `LIVE-D09` (`Auto:` dropdown fix), `LIVE-D10` (dtype family match), `LIVE-D11` (pre-Pandas duplicate CSV header check) | `src/authenticity_gap/data_preparation.py`, `src/authenticity_gap/web/validation_service.py`, `src/authenticity_gap/web/services.py`, `src/authenticity_gap/web/routes.py`, `static/js/app.js` | Medium | New unit/regression tests on `adult`, `diabetic`, `credit_card.xls`, dup CSV, negative sentinel tests + full offline pytest |
| **Wave 3 — Memory Bounding & Honest Limits (P0/P1)** | `LIVE-D01` (LRU DataFrame eviction, zero-copy harmonization when no transforms, persisted row counts, temp object cleanup, cell-budget admission guard), `LIVE-D06` (sync UI limit from `/api/health` + safe `render.yaml` Free Tier cap) | `src/authenticity_gap/web/services.py`, `src/authenticity_gap/web/app.py`, `render.yaml`, `static/js/app.js`, `templates/index.html` | Medium | Memory profiling test across 5 sequential 30k-row sessions verifying bounded RSS & intact lazy disk reload + clean `413`/`422` above cell budget |
| **Wave 4 — Reporting & Visual Polish (P2/P3)** | `LIVE-D08` (M1 relationship metric label, M3 `real_label`/`synth_label` & full 2D heading), `LIVE-D14` (M4 `dataset_name`, discrete integer bar chart) | `src/authenticity_gap/gap_quantification.py`, `src/authenticity_gap/web/services.py`, `static/js/app.js`, `static/js/charts.js` | Low | Screenshot review of M1, M3, M4 + full offline pytest + fresh `requirements.txt` check |

---

## 6. Regression Test Plan

New targeted test files (no production `data/history/` pollution — always use `tmp_path` fixture!):
1. `tests/test_phase2_memory_and_lifecycle.py`:
   - LRU eviction releases DataFrames on non-active, non-running sessions while keeping `session.json` intact.
   - Active and `RUNNING` sessions are **never** evicted.
   - Reloading an evicted session transparently re-hydrates DataFrames from disk without losing results.
   - `get_audit_sessions_list()` returns accurate `real_rows`, `synth_rows`, and canonical KPIs **even when `real_df is None`**.
   - Cell-budget guard rejects oversized payloads cleanly (`HTTP 422`/`413` JSON, never OOM).
   - `execute_audit_analysis()` returns `HTTP 400` (`ValueError`) on `validation_status == "blocked"` (`N=15`).
2. `tests/test_phase2_sentinels_and_ingestion.py`:
   - `profile_dataset()` reports literal `?` counts accurately on Adult-like & Diabetic-like fixtures without mutating input DataFrames.
   - Negative test: `"No"`, `"Not Applicable"`, numeric `-1` are untouched.
   - Opt-in sentinel normalization transforms both `harmonized_real_df` and `harmonized_synth_df` symmetrically while keeping raw DataFrames immutable; invalidates stale caches.
   - `default_of_credit_card_clients.xls`-style banner row detection identifies `header_row=1` matching companion headers; explicit `header_row=1` produces aligned numeric DataFrames.
   - Case 3 matcher rejects 1-char substring noise (`'Y'` vs `'PAY_0..6'`).
   - Duplicate CSV header line (`age,age,y`) is caught before Pandas renames it to `age.1`.
   - `int64` vs `float64` maps to compatible numeric family in schema comparison.
3. `tests/test_phase2_m4_and_ui_contracts.py`:
   - `get_audit_sessions_list()` benchmark KPIs equal `get_overview_kpis("benchmark")` (`equivalent == 393`, `underrepresented == 96`).
   - `VALIDATED` session has `kpis: None` and `lifecycle_state == "VALIDATED"`.
   - `Module4Evaluator` sets `dataset_name` to session name, not target column.
   - Local Chrome CDP smoke script verifies: Step 3 → Step 4 (not skipped!), binary target runs M4, multiclass target shows `ineligible`, skipped shows clean non-clipped message + CTA, Audit History shows accurate badges/KPIs/escaped XSS names, `Auto:` absent on missing/extra rows, `Selected` shown pre-upload.

---

## 7. Deployment Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
| :--- | :---: | :---: | :--- |
| Changing `#btnValProceedToAudit` breaks user muscle memory | Low | Low | Clear label `"Continue to Configure Audit →"` and prominent `"Run Audit"` button on Step 4. |
| Evicting DataFrames breaks a route reading `session["real_df"]` directly | Medium | High | Audit all direct `_AUDIT_SESSIONS[...]` accesses; route exclusively through `get_session()` with lazy reload; cover with LRU eviction tests. |
| Render `autoDeploy: true` deploys before full local verification | Medium | High | Keep all work on `fix/phase2-live-remediation`; **do not merge/push to `main`** until all 4 waves pass offline pytest, memory test, and local Chrome CDP smoke! |
| Setting `AVISHKAR_MAX_UPLOAD_MB` lower rejects previously accepted files | Low | Medium | Return honest HTTP `413`/`422` JSON explaining Free Tier limit; keep configurable via env var so higher-RAM plans raise it immediately without code changes. |
| Ephemeral disk remains a limitation after code fixes | Certain (on Free Tier) | Medium | Document explicitly; evaluate paid Render Starter + Persistent Disk or external object store separately. |

---

## 8. Definition of Done

1. All 14 defects (`LIVE-D01`–`LIVE-D14`) resolved on `fix/phase2-live-remediation` with minimal, reviewed diffs.
2. Full offline pytest suite passes (`0` failures), including all new Phase 2 regression tests (`test_phase2_*.py`) with `data/history/` untouched (`1,535` dirs).
3. Local memory profiling proves 5 sequential 30k-row sessions stay bounded with lazy disk reload intact, and oversized cell budgets fail gracefully with JSON `413`/`422`.
4. Local headless Chrome CDP E2E verifies: Step 3 → Step 4 → binary M4 execution, multiclass `ineligible` notice, sentinel `?` detection & opt-in symmetric normalization (`adult.csv` sample), banner-row `.xls` recovery (`credit_card.xls`), accurate Audit History badges/KPIs/escaping, non-clipped M4 empty state, real duration display, and M1/M3 metric labels.
5. `node --check` passes on all modified JS files; zero console errors or JS exceptions during E2E.
6. Explicit documentation note confirming Render Free Tier ephemeral persistence status.
7. Separate user approval obtained before merging to `main`, pushing, or triggering a Render deploy.

# Avishkar — Phase 2.1 Independent Final Review

**Project:** Avishkar — The Oblivion's Synthetic-Data Authenticity Gap Measurer  
**Repository:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer`  
**Branch Reviewed:** `fix/phase2-live-remediation` (uncommitted working tree diff vs `9ac20d84d374cd6a793e22fc8ad86ac93872e931`)  
**Untouched `main`:** `9ac20d84d374cd6a793e22fc8ad86ac93872e931`  
**Review Mode:** **STRICT READ-ONLY** — zero source/test/config edits, zero commits, zero pushes, zero merges, zero tags, zero Render deployments.  
**Reports Audited:**
- [`AVISHKAR_PHASE2_IMPLEMENTATION_AND_VERIFICATION_REPORT.md`](AVISHKAR_PHASE2_IMPLEMENTATION_AND_VERIFICATION_REPORT.md)
- [`AVISHKAR_PHASE2_INDEPENDENT_PRECOMMIT_REVIEW.md`](AVISHKAR_PHASE2_INDEPENDENT_PRECOMMIT_REVIEW.md)
- [`AVISHKAR_PHASE2_1_REMEDIATION_AND_VERIFICATION_REPORT.md`](AVISHKAR_PHASE2_1_REMEDIATION_AND_VERIFICATION_REPORT.md)

---

## 1. Final Verdict

**`CONDITIONAL PASS`**

The Phase 2 and Phase 2.1 implementation is **substantially sound, scientifically clean, and passes all 441 offline tests** — and there are **zero** unintended changes to scientific/calibration modules, datasets, recovery checkpoints, or `main`.

However, independent line-by-line inspection found **three P2 partial fixes / remaining defects** where the Phase 2.1 report overstated completion as `"RESOLVED"`:

1. **`FIN-01` (P2):** `pin_session()` is placed **after** mutation in `resolve_sentinels_route()` and `resolve_header_row_route()`, and omitted on `replace_dataset()` and 5 other mutating routes — leaving an active LRU-eviction race window under Gunicorn `--threads 4`.
2. **`FIN-02` (P2):** **25+ unescaped `innerHTML` sinks remain** in `static/js/app.js` across Hugging Face discovery cards (external API strings) and Modules 1/2/3 rendering (dataset column names, category labels, subgroup conditions, rule names). The Chrome 159 XSS test covered Step 3 and Audit History only.
3. **`FIN-03` (P2):** Post-sentinel-normalization consistency gap — `execute_audit_analysis()`, `revalidate_session()`, `resolve_column_mapping()`, `resolve_exclude_column()`, and `resolve_type_conversion()` re-evaluate `validation_report` on **raw** `real_df`/`synth_df`, silently re-introducing Case 14 after the user normalized sentinels.

**Guidance:** The branch is acceptable **only** if held on `fix/phase2-live-remediation` (not merged to `main` and not deployed to Render) until `FIN-01`, `FIN-02`, and `FIN-03` are addressed.

---

## 2. Workspace Recovery & Baseline Verification

| Check | Independent Verification |
| :--- | :--- |
| Workspace path | `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer` (confirmed) |
| Active branch | `fix/phase2-live-remediation` |
| `HEAD` | `9ac20d84d374cd6a793e22fc8ad86ac93872e931` |
| `main` (untouched) | `9ac20d84d374cd6a793e22fc8ad86ac93872e931` |
| Staged files (`git diff --cached --name-only`) | Empty (nothing staged) |
| Modified tracked files (11) | `render.yaml`, `src/authenticity_gap/data_preparation.py`, `src/authenticity_gap/gap_quantification.py`, `src/authenticity_gap/web/app.py`, `src/authenticity_gap/web/routes.py`, `src/authenticity_gap/web/services.py`, `src/authenticity_gap/web/validation_service.py`, `static/js/app.js`, `static/js/charts.js`, `templates/index.html`, `tests/test_web_api.py` (`+1,512 / -427`) |
| New untracked test files (4) | `tests/test_phase2_1_remediation.py`, `tests/test_phase2_m4_and_ui_contracts.py`, `tests/test_phase2_memory_and_lifecycle.py`, `tests/test_phase2_sentinels_and_ingestion.py` |
| Untracked reports (21 prior) | All 18 historical forensic/audit reports + 3 Phase 2/2.1 reports preserved intact |
| Scientific / calibration / dependency diff | **Empty** across `docs/`, `experiments/`, `src/authenticity_gap/global_fidelity.py`, `local_gap.py`, `module4/`, `report/`, `data/`, `requirements.txt`, `requirements-lock.txt`, `Dockerfile` |
| `git diff --check -- ':!*.md'` | Exit `0` (clean whitespace; Windows `core.autocrlf=true` LF→CRLF notices only) |
| Secret scan on code diff | `SECRET_HITS=0` |
| `data/history/` directory count | `1,535` (unchanged) |
| Recovery checkpoint `LastWriteTime` | `2026-10-31 20:14:03` (untouched) |
| `AVISHKAR_DATASETS_FINAL` file count | `23` (untouched) |

---

## 3. Verification of Reported Test & Evidence Logs

All claims in the Phase 2.1 report were checked directly against saved task logs and screenshots:

| Evidence Item | Log / Artifact Inspected | Independent Result |
| :--- | :--- | :--- |
| Full offline pytest (`441 passed, 0 failed, 1 deselected, 18 warnings`) | `task-2831.log` | **CONFIRMED** (`441 passed, 1 deselected, 18 warnings in 211.45s`) |
| Phase 2.1 suite (`17 passed`) | `task-2822.log` | **CONFIRMED** (`17 passed in 16.31s`) |
| Memory LRU benchmark (`11.44 MB` vs `57.22 MB`, reload `30,000` rows) | `task-2824.log` | **CONFIRMED** (note: `rss_mb: 0.0` due to `ctypes` `GetProcessMemoryInfo` mismatch on Windows; `custom_df_ram_mb` is accurate) |
| Real-dataset probes & single-pass sentinel scan (`adult.csv` `sentinel_calls: 2`, `3.31s`) | `task-2866.log` | **CONFIRMED** (`adult: 4,262`, `diabetic: 18.27 MB BLOCKED`, `bank/student_por/credit_csv: 0`, `.xls` `case3_count: 0`, `case15_count: 1`, `25/25` overlap) |
| Chrome 159 CDP E2E & XSS test | `task-2894.log`, `p21_adult_after_sentinel.png`, `p21_banner_after_promote.png` | **CONFIRMED for tested flows only** (`xssTriggered: false`, `injectedImgCount: 0`, `injectedScriptCount: 0`, `console_errors: []`, `js_exceptions: []`, `http_errors: []`; screenshots visually confirm `0.9%/0.8%` missing cells after sentinel normalization and amber `Needs attention` / `Please review`, `0 Action required` after header promotion). **Gap:** M1/M2/M3 and HF discovery were NOT tested in Chrome. |
| Assertion integrity in `tests/test_web_api.py` | `git diff -- tests/test_web_api.py` | **CONFIRMED non-weakening** (`test_regression_7` clears disk/harmonized paths so corruption actually throws; `test_regression_14/15` opt into local `25/30/512` env caps for the `19.2 MB` diabetic fixture while default stays `15 MB`; `test_regression_18` scales 8→32 rows for `N >= 30`) |

---

## 4. Independent Audit of `REV-01` through `REV-09`

| ID | Phase 2.1 Claim | Independent Verdict | Details & Line References |
| :--- | :---: | :---: | :--- |
| **`REV-01`** | RESOLVED | **PARTIAL (`FIN-03`)** | `_build_schema_comparison()`, `_format_profile_dict()`, and `_prune_stale_transforms()` (`services.py:230-303`) work properly and header promotion + sentinel resolution refresh the Step 3 UI in place (`app.js:1730-1770`). **However:** `execute_audit_analysis()` (`services.py:1208`), `revalidate_session()` (`services.py:3033`), `resolve_column_mapping()` (`services.py:2722`), `resolve_exclude_column()`, and `resolve_type_conversion()` re-evaluate `validation_report` on raw `real_df`/`synth_df` (reverting Case 14 after sentinel normalization); `schema_comparison` is reset to `[]` on disk reload (`services.py:664`); and `_resolved_profiles_payload` is stored as a mutable scratch key on the shared session dict (`services.py:2889, 2975`). |
| **`REV-02`** | RESOLVED | **PARTIAL (`FIN-01`, `FIN-06`)** | `_SESSION_LOCK = threading.RLock()` and exception-safe `pin_session()` (`services.py:206-227`) are well written, and `_evict_lru_session_dataframes()` (`services.py:137-198`) runs `gc.collect()` outside the lock. **However:** `routes.py:268-270` (`resolve_sentinels_route`) and `routes.py:315-317` (`resolve_header_row_route`) call the mutation **outside** `with services.pin_session(session_id):` and only pin the post-mutation read! `replace_dataset()` (`routes.py:414`), `resolve_column_mapping()` (`routes.py:195`), `resolve_exclude_column()` (`routes.py:219`), `resolve_column_type()` (`routes.py:244`), `update_reference_metadata()`, and `revalidate_datasets()` are unpinned. Additionally, `get_session()` (`services.py:811-858`) holds the global `_SESSION_LOCK` across `pd.read_csv()` and `apply_harmonization()`, creating lock contention under `--threads 4` (`FIN-06`). |
| **`REV-03`** | RESOLVED | **FIXED (with minor note)** | `replace_session_dataset()` (`services.py:3056-3161`) validates `role`, per-file cap, combined cap (via companion disk file size), and estimated RAM **before** mutating `session`, and `routes.py:408-420` adds per-file `413` + `MemoryError -> 413`. *Minor note:* companion size uses persisted `;`-delimited CSV bytes, and `.xlsx` zip-bomb expansion can still spike RAM inside `pd.read_excel()` before `_estimate_df_ram_bytes()`. |
| **`REV-04`** | RESOLVED | **PARTIAL (`FIN-02`)** | Step 3 preview tables, `#valOverlapDetails`, Audit History, `updateGfiTopBar()`, checklist items, and M1 dropdown/relationship labels are properly escaped. **However, 25+ unescaped `innerHTML` sinks remain** in `static/js/app.js` (detailed in Section 5). |
| **`REV-05`** | RESOLVED | **FIXED** | `routes.py:287-312` validates `isinstance(payload, dict)` and strictly parses `header_row` (rejecting `bool`, `None`, `"abc"`, non-integer `float`, `0`, `-1`, `2`, malformed JSON) with `HTTP 400`. Verified by 9 parametrized tests. *Note:* 9 other routes still omit `isinstance(payload, dict)` (`FIN-04`). |
| **`REV-06`** | RESOLVED | **FIXED** | `_check_csv_duplicate_headers()` (`services.py:865-895`) strips `\ufeff`, skips empty tokens, ignores `len(header) <= 1`, and rejects real/BOM/quoted duplicates. *Minor edge case:* only inspects first 65,536 bytes of file (extremely wide headers > 64 KB could truncate). |
| **`REV-07`** | RESOLVED | **FIXED** | `gap_quantification.py:810` preserves `feat_label = name` and line `1429` aliases `f["feature_or_group"] = f.get("feature", "")`. Verified by `test_rev07_module3_preserves_full_2d_conjunction_label`. |
| **`REV-08`** | RESOLVED | **FIXED** | `validation_service.py:610-620` reuses `real_profile` / `synth_profile` sentinel counts when provided. Verified `sentinel_calls: 2` on real `adult.csv` (`task-2866.log`). |
| **`REV-09`** | RESOLVED | **FIXED** | `test_rev09_line_endings_parse_identically` confirms LF/CRLF/mixed CSVs parse identically via `assert_frame_equal`. Windows `core.autocrlf=true` warnings are purely cosmetic. |

---

## 5. Confirmed Defects, Potential Risks & False Positives

### A. Confirmed Defects

| ID | Severity | Location | Finding | Minimum Necessary Remediation |
| :--- | :---: | :--- | :--- | :--- |
| **`FIN-01`** | **P2** | `routes.py:195, 219, 244, 268-270, 315-317, 414`; `services.py:1066-1112` | `pin_session()` is placed **after** mutation in `resolve_sentinels_route()` and `resolve_header_row_route()`, and omitted on `replace_dataset()`, `resolve_column_mapping()`, `resolve_exclude_column()`, `resolve_column_type()`, `update_reference_metadata()`, and `revalidate_datasets()`. Also `create_and_ingest_custom_audit()` omits `_last_accessed` inside `with _SESSION_LOCK:` (defaulting to `0.0` until line 1111, after `persist_audit_session()`). | Wrap the full body of every mutating session route in `with services.pin_session(session_id):`, and initialize `"_last_accessed": time.monotonic()` inside the `_AUDIT_SESSIONS[session_id]` dict literal before releasing `_SESSION_LOCK`. Add a concurrent HTTP mutation + eviction test. |
| **`FIN-02`** | **P2** | `static/js/app.js` (lines listed below) | Unescaped `innerHTML` sinks remain in two high-value surfaces:<br>• **HF Discovery (external Hub metadata):** `1980` (`query \|\| domain`), `1992` (`item.license`), `1998`/`2014` (`item.id`), `2002` (`item.id`), `2003` (`item.author`), `2006` (`descSnippet`).<br>• **Modules 1/2/3 (uploaded column/category/rule names):** `3850-3851` & `4180-4181` (`r.rule`, `r.dataset`), `3888` & `3916` (`v.status`), `3921/3927/3933/3938` (`v.purpose`, `v.evidence`, `v.what_it_establishes`, `v.limitations`), `4126` (`rel.feature_pair`), `4224` (`finding.target_feature`), `4243/4246` (`finding.text`, `finding.detail`), `4488-4489` (`card.name`, `conditionText`), `4900-4902` (`f.feature_or_group`, `f.gap_category`, `f.real_vs_synthetic_difference`), `4949-4950` (`item.title`, `item.subtitle`), `4970` (`t.text`), `5056-5057`/`5067-5068` (`callouts[0/1]`). | Wrap each interpolated string in `escapeHtml()` and extend the Chrome 159 hostile-XSS test to open M1, M2, and M3 tabs after uploading a hostile CSV pair. |
| **`FIN-03`** | **P2** | `services.py:664, 1208, 2722, 2889, 2975, 3033` | (a) `execute_audit_analysis()`, `revalidate_session()`, `resolve_column_mapping()`, `resolve_exclude_column()`, and `resolve_type_conversion()` re-run `evaluate_dataset_validation()` on raw `real_df`/`synth_df`, ignoring `sentinel_tokens` and silently restoring Case 14 after sentinel normalization.<br>(b) `_load_single_session_from_disk()` sets `"schema_comparison": []` (never persisted/rebuilt on reload).<br>(c) `resolve_sentinels()` and `resolve_header_row()` pass refreshed payloads via mutable `session["_resolved_profiles_payload"]` rather than returning them directly. | When `session.get("sentinel_tokens")` is non-empty, evaluate `validation_report` against harmonized copies (or pass `sentinel_tokens` awareness) consistently across those 5 functions. Return `(validation_report, profiles_payload)` or a local helper dict instead of storing `_resolved_profiles_payload` on `session`. Rebuild `schema_comparison` on disk reload when DataFrames load. |
| **`FIN-04`** | **P3** | `routes.py:185, 211, 235, 260, 358, 381, 471, 505, 635` | Nine routes use `payload = request.get_json(silent=True) or {}` without `isinstance(payload, dict)`. Sending valid non-object JSON (e.g., `[1, 2]`) triggers `AttributeError` (`HTTP 500`) instead of `HTTP 400`. | Extract a 3-line helper `_json_dict_body()` returning `400` when parsed JSON is non-dict. |
| **`FIN-05`** | **P3** | `static/js/app.js:2071, 2075` | Hardcoded `25 * 1024 * 1024` and `"Exceeds 25 MB limit"` remain in the Hugging Face file inspector UI (server-side guard remains authoritative). | Use `Number(State.maxUploadMb || 15)` consistently. |

### B. Potential Risks (Not Confirmed Bugs)

- **`FIN-06` (Lock Contention):** `get_session()` (`services.py:811-858`) holds the global `_SESSION_LOCK` during disk `pd.read_csv()` and `apply_harmonization(sess)`. No deadlock (re-entrant `RLock`), but reloading a 15 MB session stalls all other threads until complete.
- **`.xlsx` Zip-Bomb Expansion:** Per-file upload caps limit compressed bytes, not uncompressed XML expansion inside `pd.read_excel()`.
- **Wide CSV Header > 64 KB:** `_check_csv_duplicate_headers()` inspects only the first `65,536` bytes.
- **Render Free Tier Ephemeral Disk:** LRU eviction bounds RAM only; container restarts/redeploys still wipe custom sessions until persistent storage is attached.
- **Pre-existing Public Security Gaps:** No authentication/session ownership (`SEC-D04`), CSRF/security headers (`SEC-D06`), and raw `str(e)` in several route error responses (`SEC-D05`).
- **Pre-existing Type Re-Inference on CSV Reload:** `pd.read_csv(..., sep=";")` on lazy reload may drop leading zeros on string IDs/ZIP codes.

### C. False Positives Cleared

- **`openGfiModal(title, ...)` (`app.js:3807, 3943, 4106`):** `titleEl.textContent = title` is used at `app.js:3993`, so those modal titles are **NOT** XSS sinks (only `bodyEl.innerHTML = htmlContent` at `3994` is a sink).
- **`routes.py:307` `lstrip("+-").isdigit()` on `"++1"` or `"²"`:** Both raise `ValueError` inside `int(...)` and return `HTTP 400` safely.
- **`float("nan")` / `float("inf")` on `header_row`:** Both return `.is_integer() == False` and are rejected with `HTTP 400`.
- **Windows `LF will be replaced by CRLF` warnings:** Cosmetic `core.autocrlf=true` notices; Python CSV parsing handles LF, CRLF, and mixed identically.

### D. Unverified Claims / Scope Limits

- **Live Render behavior** of Phase 2 / 2.1 fixes is **unverified** (local testing only).
- **Concurrent HTTP mutation routes** (`resolve_sentinels`, `resolve_header_row`, `replace_dataset`) have **not** been stress-tested under multi-threaded Flask requests (only direct `services.pin_session` + `get_session` + `_evict_lru_session_dataframes` calls were tested).
- **Actual OS RSS** in the memory benchmark (`task-2824.log`) is unverified (`rss_mb: 0.0`); only DataFrame memory (`custom_df_ram_mb`: `57.22 MB → 11.44 MB`) is verified.
- **Browser UI of M1, M2, M3, and HF discovery** was not exercised in the Phase 2.1 Chrome 159 E2E run.

---

## 6. Already-Fixed Issues Confirmed Working

- Server-side `N < 30` hard-blocker enforcement in `execute_audit_analysis()` (`services.py:1207-1231`).
- Consistent `15 MB / 24 MB / 180 MB` defaults across `render.yaml`, `app.py`, `services.py`, `routes.py`, `templates/index.html`, and Step 2 UI dropzones.
- Symmetric opt-in sentinel normalization preserving raw `real_df`/`synth_df`, zero false positives on `bank-additional-full.csv`, `student-por.csv`, and `default_of_credit_card_clients.csv`.
- Case 3 safe 1-to-1 matching (`min_len >= 3`, `SequenceMatcher >= 0.72`) and Case 15 `.xls` banner detection (`25/25` overlap, `0` bogus `PAY_0 -> Y`).
- `int64` vs `float64` numeric-family compatibility in both `schema_comparison` and `updateCompatibilityBanner()`.
- Strict `header_row` validation (`HTTP 400`, never `500`).
- Pre-Pandas CSV duplicate header rejection ignoring empty delimiters.
- Module 3 full 2D conjunction label preservation and metric-specific `real_label`/`synth_label`.
- Single-pass sentinel scan during upload (`sentinel_calls: 2`).
- Measured `duration_seconds` and aligned Audit History KPI keys (`total_candidates`, `missing_count`, `underrepresented_count`, `equivalence_count`).

---

## 7. Safety & Preservation Confirmation

- **Branch / HEAD:** `fix/phase2-live-remediation` at `9ac20d84d374cd6a793e22fc8ad86ac93872e931`
- **`main`:** Untouched at `9ac20d84d374cd6a793e22fc8ad86ac93872e931`
- **Staged changes:** None
- **Commits / pushes / merges / tags / deployments:** **NONE**
- **Files modified by this review:** **NONE** (only this new review report `AVISHKAR_PHASE2_1_INDEPENDENT_FINAL_REVIEW.md` was created)
- **Preserved invariants:** `data/history/` = `1,535` dirs · checkpoint `LastWriteTime` = `2026-10-31 20:14:03` · `AVISHKAR_DATASETS_FINAL` = `23` files · scientific/calibration files untouched.

---

*Awaiting explicit user authorization before applying `FIN-01`–`FIN-05` fixes, committing, merging, or deploying.*

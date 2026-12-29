# Avishkar — Phase 2 Independent Pre-Commit Review

**Branch Reviewed:** `fix/phase2-live-remediation` (working tree diff against `9ac20d84d374cd6a793e22fc8ad86ac93872e931`)  
**Untouched `main`:** `9ac20d84d374cd6a793e22fc8ad86ac93872e931`  
**Implementation Report Audited:** [`AVISHKAR_PHASE2_IMPLEMENTATION_AND_VERIFICATION_REPORT.md`](AVISHKAR_PHASE2_IMPLEMENTATION_AND_VERIFICATION_REPORT.md)  
**Review Mode:** **Strict read-only** — zero files edited, zero commits/pushes/deploys.

---

## 1. Overall Verdict

**`CONDITIONAL PASS — ACCEPTABLE FOR A LOCAL CHECKPOINT COMMIT ON fix/phase2-live-remediation; RESOLVE REV-01, REV-02, REV-04, AND REV-05 BEFORE MERGING TO main / DEPLOYING TO RENDER`**

The core Phase 2 fixes are genuine, well-scoped, scientifically sound, and corroborated by actual test logs and local Chrome E2E screenshots. However, independent line-by-line review uncovered **9 concrete gaps/risks** (`REV-01`–`REV-09`) — notably stale `schema_comparison` / UI refresh after `resolve_header_row` & `resolve_sentinels`, lack of a `threading.Lock` around LRU eviction under Gunicorn's 4 threads, missing admission-guard enforcement on `replace_session_dataset()`, remaining unescaped `innerHTML` column-header sinks, and an unhandled `int()` cast in `routes.py:287`.

---

## 2. Verification of All 12 Review Criteria

| # | Criterion | Verdict | Independent Evidence |
| :---: | :--- | :---: | :--- |
| 1 | Full implementation report read | **PASS** | Read all 122 lines of `AVISHKAR_PHASE2_IMPLEMENTATION_AND_VERIFICATION_REPORT.md` |
| 2 | Complete diff of 11 tracked + 3 new test files | **PASS** | Inspected diffs across all 11 files (`+964 / -99` lines) + `git status --short -- tests/` confirming 3 untracked `test_phase2_*.py` files |
| 3 | Test logs confirm `424 passed, 0 failed, 1 deselected` | **PASS (with note)** | `task-2642.log`: `12 passed`; `task-2649.log`: `421 passed, 3 failed, 1 deselected`; `task-2694.log`: `17 passed, 1 deselected` (`tests/test_web_api.py`). Arithmetic reconciles exactly (`421 + 3 = 424`). *Note:* `app.js` received 2 JS-only edits after `task-2649` started (verified via `node --check` and `task-2677` Chrome E2E; pytest does not run JS). |
| 4 | LRU eviction & lazy reload safety / concurrency | **CONDITIONAL** | Single-threaded safety & lazy reload are solid (never evicts `benchmark`, active, `RUNNING`, or unpersisted sessions; populates `*_csv_path`). **Missing `threading.Lock` under `--threads 4`** (`REV-02`). |
| 5 | `15 MB / 24 MB / 180 MB` guard consistency | **CONDITIONAL** | Consistent across `render.yaml`, `app.py`, `services.py`, `routes.py`, `templates/index.html`, and `static/js/app.js` (`MAX_CONTENT_LENGTH = 25 MB` = `24 MB + 1 MB` multipart slack). **Gap:** `replace_session_dataset()` bypasses RAM/total guards (`REV-03`). |
| 6 | Sentinel detection & symmetric normalization | **PASS (minor note)** | Zero false positives on `bank-additional-full.csv` (`unknown` kept in `ambiguous`), `student-por.csv`, and `default_of_credit_card_clients.csv`. Accurately flags `4,262` `?` in `adult.csv` and `192,849` `?` in `diabetic_data.csv`. Symmetric on `harmonized_real_df` / `harmonized_synth_df`; raw DataFrames untouched; forbids `"no"`, `"yes"`, `"-1"`, etc. *Note:* `resolve_sentinels()` UI refresh gap (`REV-01`) + double scan (`REV-08`). |
| 7 | Module 4 config, binary validation & empty states | **PASS** | Step 3 routes to Step 4 (`cfgTargetColumn` from aligned features); binary `y` ran `Module4Evaluator` (`task-2677`); multiclass `G3` returns `ineligible`; `skipped`/`ineligible` render clearly with wrapped non-clipped canvas; `dataset_name` uses session name. |
| 8 | Duplicate-header & Excel banner-row handling | **CONDITIONAL** | `quoted_dup` rejected cleanly; `semi_ok` & `bank-additional-full.csv` & `default_of_credit_card_clients.csv` pass; banner row detected (`Case 15`) with 0 bogus Case 3 `→ Y` noise. **Gaps:** trailing empty delimiter false positive `''` (`REV-06`), unhandled `int()` cast (`REV-05`), stale `schema_comparison` / mappings (`REV-01`). |
| 9 | XSS fixes & remaining HTML rendering surfaces | **CONDITIONAL** | Audit History (`app.js:2434`) & `updateGfiTopBar()` (`app.js:3250`) are escaped (`xssTriggered: false` in `task-2677`). **Remaining unescaped `innerHTML` sinks found** (`REV-04`: preview `<th>${c}</th>`, HF `filePath`, error messages). |
| 10 | No accidental changes to scientific/calibration files | **PASS** | `git diff --stat -- docs/ experiments/ src/authenticity_gap/global_fidelity.py src/authenticity_gap/local_gap.py src/authenticity_gap/module4/ src/authenticity_gap/report/` is **empty**. |
| 11 | `main` at `9ac20d8`, invariants, no secrets/unrelated files | **PASS** | `main` = `HEAD` = `9ac20d84d374cd6a793e22fc8ad86ac93872e931`; `STAGED_STAT` empty; `DIFF_CHECK_CODE=0`; `HISTORY_COUNT=1535`; `CKPT_LASTWRITE=2026-10-31 20:14:03`; `DIFF_SECRET_HITS=0`. |
| 12 | Remaining blockers & risks identified | **PASS** | Documented in Section 3 below. |

---

## 3. Detailed Review Findings (`REV-01`–`REV-09`)

### `REV-01` (P2 — Stale `schema_comparison`, Old Mapping Keys, & Incomplete UI Refresh After `resolve_header_row` / `resolve_sentinels`)
- **Locations:** `src/authenticity_gap/web/services.py` (`resolve_header_row`, `resolve_sentinels`), `src/authenticity_gap/web/routes.py:257–301`, `static/js/app.js` (`.btn-resolve-sentinels` / `.btn-resolve-header-row` handlers).
- **Evidence:**
  1. `resolve_header_row()` updates `session[key]`, `real_profile`, `synth_profile`, `compatibility`, and `validation_report`, **but never rebuilds `session["schema_comparison"]`** (so old `Unnamed: 0, X1..X23, Y` rows stay stale) and **never clears stale `column_mapping` / `excluded_columns` / `type_conversions`** referencing pre-promotion column names.
  2. Both routes return only `validation_report` (not updated `real_profile`, `synth_profile`, or `schema_comparison`), and `app.js` calls only `renderValidationReport(...)` — so the Step 3 Schema Alignment table and completeness badge do **not** refresh in place until reload.
- **Recommended Fix:** Extract a small `_rebuild_schema_comparison(real_df, synth_df)` helper, clear superseded mappings/exclusions/conversions in `resolve_header_row()`, return refreshed summaries from both routes, and call `renderInspectionResults()` on the frontend after resolution.

### `REV-02` (P2 — Missing Thread Safety Around `_AUDIT_SESSIONS` LRU Eviction Under Gunicorn `--threads 4`)
- **Locations:** `src/authenticity_gap/web/services.py:135–186, 700–702, 1024, 1357`; `Dockerfile` (`--workers 1 --threads 4`).
- **Evidence:** `Select-String` confirmed **zero `threading.Lock` / `RLock`** in `services.py`. Under concurrent requests, thread B calling `get_session()` or `create_and_ingest_custom_audit()` runs `_evict_lru_session_dataframes()`, which iterates `_AUDIT_SESSIONS` and clears `real_df`/`synth_df`/`harmonized_*_df = None` on any non-active, non-`RUNNING` session — even if thread A is actively inside `resolve_*`, `evaluate_downstream_utility()`, or `get_data_profiles()`.
- **Recommended Fix:** Guard `_AUDIT_SESSIONS` mutations/eviction with a module-level `threading.RLock` and an in-flight pin counter (`_session_pins[sid]`) incremented/decremented via a small context manager around dataset-reading routes.

### `REV-03` (P2 — `replace_session_dataset()` Bypasses Total-Payload & Estimated-RAM Admission Guards)
- **Locations:** `src/authenticity_gap/web/services.py:2946` (`replace_session_dataset`), `routes.py:300+` (`/api/validation/replace-dataset`).
- **Evidence:** The `AVISHKAR_MAX_TOTAL_UPLOAD_MB=24` and `AVISHKAR_MAX_ESTIMATED_RAM_MB=180` checks were added only in `create_and_ingest_custom_audit()` / `upload_datasets()`, not in `replace_session_dataset()`. Also note `.xlsx` zip-bomb expansion can still spike RAM inside `pd.read_excel()` *before* `_estimate_df_ram_bytes()` executes.
- **Recommended Fix:** Reuse the total-payload and estimated-RAM checks inside `replace_session_dataset()`.

### `REV-04` (P2 — Remaining Unescaped `innerHTML` Sinks Outside Audit History / GFI Dropdown)
- **Locations in `static/js/app.js`:**
  - `app.js:1894` & `app.js:3065`: `<th>${c}</th>` (uploaded CSV/Excel column header names in preview tables!)
  - `app.js:2102`: `Safely downloading ${filePath} from Hugging Face Hub...`
  - `app.js:2520, 2740, 2804, 3239, 5486`: unescaped `${err.message}` in error banners.
- **Impact:** An uploaded CSV containing a malicious column name could trigger HTML injection in the Step 3 data-preview table even though Audit History and `updateGfiTopBar()` are now properly escaped.
- **Recommended Fix:** Wrap column names, `filePath`, and `err.message` in `escapeHtml()` (separate small hardening commit or pre-merge fix).

### `REV-05` (P2/P3 — Unhandled `int()` Cast in `POST /api/validation/resolve/header-row`)
- **Location:** `src/authenticity_gap/web/routes.py:287`: `header_row = int(payload.get("header_row", 1))` executes **outside** the `try/except ValueError:` block.
- **Impact:** Sending `{"header_row": "abc"}` or `{"header_row": null}` returns an unhandled **`HTTP 500`** instead of `HTTP 400`.
- **Recommended Fix:** Move parsing inside `try`, rejecting non-int/bool values with `HTTP 400`.

### `REV-06` (P3 — `_check_csv_duplicate_headers()` False Positive on Trailing Empty Delimiters)
- **Location:** `src/authenticity_gap/web/services.py:753–776, 851–860`.
- **Empirical Evidence:** Running `services.parse_uploaded_file(b"a;b;;\n1;2;;\n", "trailing_empty_delims.csv")` raised **`ValueError: Dataset contains duplicate column names: ['']`**. Also `except ValueError: raise` aborts delimiter fallback if the first guessed delimiter happened to split a quoted header oddly.
- **Recommended Fix:** Skip blank tokens (`if not col: continue`) in duplicate detection, and apply `_check_csv_duplicate_headers()` only when `len(header) > 1` (or after delimiter selection).

### `REV-07` (P3 — Minor Unmentioned Deferral in `LIVE-D08`: M3 1D Card Title vs 2D Description)
- **Evidence:** The implementation report resolved the `"Real mean"` / `"Synthetic mean"` mislabeling via `real_label`/`synth_label` in `gap_quantification.py`, but did **not** change or list as deferred the truncated 1D card title above 2D descriptions observed on `DS-03_m3.png` (`Pay 4: ≤ -1.0` vs `pay 4: ≤ -1.0 & bill amt3: ≤ 2650.8`).

### `REV-08` (P3 — Double Sentinel Scan on Upload)
- **Evidence:** `detect_sentinel_missing_values()` executes inside `profile_dataset()` (once per dataset) and again inside `validation_service.evaluate_dataset_validation()`. Functionally harmless and accurate, though adds minor CPU overhead on large files (`~10–15 MB`). Passing precomputed profiles or caching would remove the duplicate pass.

### `REV-09` (P3 — Reporting Precision & Line-Ending Warnings)
- `task-2699.log` reported `rss_mb: 0.0` (already disclosed honestly in the implementation report; `custom_df_ram_mb` `57.22 MB → 11.44 MB` is accurately reported).
- `git diff --check -- ':!*.md'` exited `0` (clean whitespace); Git printed LF→CRLF warnings on 7 files (cosmetic on Windows).
- Untracked reports/plans should remain excluded from any code commit.

---

## 4. Recommended Path Forward

1. **Before merging to `main` / auto-deploying to Render:** Fix `REV-01` (rebuild `schema_comparison` + clear stale mappings + refresh UI after `resolve_header_row`/`resolve_sentinels`), `REV-02` (`RLock` + pin counter around LRU eviction), `REV-04` (escape preview `<th>${c}</th>`, `filePath`, `err.message`), `REV-05` (`int()` inside `try`), and `REV-06` (ignore empty `''` header duplicates).
2. **Optional / deferrable:** `REV-03` (`replace_session_dataset()` guard — worth adding with `REV-01`), `REV-07` (M3 2D card heading), `REV-08` (dedup sentinel scan).
3. **Commit discipline:** Stage only reviewed code, config, and test files (keep all forensic/audit `.md` reports untracked unless explicitly requested). Keep reminding stakeholders that Render Free Tier disk remains **ephemeral** until persistent storage is attached.

*Strict Read-Only Confirmation: Zero files modified, zero commits, zero pushes, zero deploys performed during this review.*

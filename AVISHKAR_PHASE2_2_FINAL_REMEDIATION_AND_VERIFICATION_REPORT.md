# Avishkar — Phase 2.2 Final Remediation & Independent Verification Report

**Project:** Avishkar — The Oblivion's Synthetic-Data Authenticity Gap Measurer  
**Repository:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer`  
**Branch:** `fix/phase2-live-remediation`  
**Base / Untouched `main`:** `9ac20d84d374cd6a793e22fc8ad86ac93872e931`  
**Prior Review Remediated:** [`AVISHKAR_PHASE2_1_INDEPENDENT_FINAL_REVIEW.md`](AVISHKAR_PHASE2_1_INDEPENDENT_FINAL_REVIEW.md)  
**Companion Matrix:** [`AVISHKAR_PHASE2_2_FINDINGS_MATRIX.md`](AVISHKAR_PHASE2_2_FINDINGS_MATRIX.md)

**Verdict:** **`PASS FOR LOCAL CHECKPOINT COMMIT`** *(Do **not** deploy to Render without explicit authorization, code commit/merge, and awareness that Render Free Tier disk remains ephemeral.)*

---

## 1. Executive Summary

Phase 2.2 resolved all confirmed findings (`FIN-01` through `FIN-05`) and empirically investigated/resolved lock contention (`FIN-06`) from the Phase 2.1 independent final review — **plus** caught and fixed **three additional real defects** discovered during expanded Chrome 159 CDP adversarial XSS testing:

1. **Critical live XSS in `static/js/components.js`** (`getStatusBadge`, `renderLocalGapsTable`, `openDrawer`) — never audited in Phases 2 or 2.1 — which executed `<img src=x onerror="window.__xss=1">` in Module 2 (`GET /x 404`, `xssTriggered: true`).
2. **Live HTML/SVG injection in `static/js/app.js`** `techDetailsPanel` (`largest_shift_cat`, `novel_categories`, `dropped_categories`) inside Module 1 categorical feature inspection (`<svg onload="window.__xss=3">Alpha</svg>`).
3. **Frontend/backend contract mismatch in HF file inspector** (`static/js/app.js:2055` read `insp.candidate_files` while `huggingface_service.py` returned `tabular_files`), causing inspected Hugging Face repos to appear empty instead of listing tabular files and enforcing the synchronized `15 MB` limit.

Final verification results:
- **Full offline pytest suite:** **`509 passed, 0 failed, 1 deselected, 19 warnings`** in `245.64s` (`441` Phase 2.1 baseline + `68` new Phase 2.2 regression tests).
- **Expanded Chrome 159 CDP E2E + adversarial XSS:** **`xssTriggered: false`**, **`domInjectedNodes: []`**, **`has15MbLabel: true`**, **`has25MbLabel: false`**, zero console/JS/HTTP errors across **all 6 surfaces** (`hf_discovery`, `step3`, `module1` + 4 modals, `module2`, `module3`, `audit_history`).
- **Concurrency & lock contention benchmark:** Evicted `30,000 × 25` reload completed in **`594.93 ms`** while concurrent reads of unrelated session B achieved **`p50 = 0.014 ms`** (`max = 0.097 ms`, `50` calls).
- **Memory LRU benchmark (`5 × 30k`):** Retained custom DataFrame RAM stayed flat at **`11.44 MB`** (`max_loaded=1`) vs **`57.22 MB`** (`max_loaded=999`); lazy reload restored `30,000` rows.

Zero commits, pushes, merges, tags, or deployments were performed.

---

## 2. Initial Git State

| Check | Initial Value (Start of Phase 2.2) |
| :--- | :--- |
| Repository path | `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer` |
| Active branch | `fix/phase2-live-remediation` |
| `HEAD` | `9ac20d84d374cd6a793e22fc8ad86ac93872e931` |
| `main` | `9ac20d84d374cd6a793e22fc8ad86ac93872e931` |
| Staged changes | Empty |
| `data/history/` directory count | `1,535` |
| Recovery checkpoint `LastWriteTime` | `2026-10-31 20:14:03` |
| `AVISHKAR_DATASETS_FINAL` file count | `23` |

---

## 3. Finding-by-Finding Status (`FIN-01`–`FIN-06`)

| ID | Severity | Status | Summary |
| :--- | :---: | :---: | :--- |
| **`FIN-01`** | P2 | **RESOLVED** | All mutating and validation-reading session routes now hold `with services.pin_session(session_id):` around their **entire** lifecycle; `create_and_ingest_custom_audit()` initializes `_last_accessed` inside `_SESSION_LOCK` and pins itself during harmonization + persistence. |
| **`FIN-02`** | P2 | **RESOLVED** | Audited all `static/js/*.js` files (`app.js`, `components.js`, `charts.js`, `api.js`, `state.js`). Escaped every dynamic untrusted HTML sink across HF discovery, Module 1 (incl. `techDetailsPanel` + 4 modals), Module 2 (`components.js` table/drawer + LRC cards), and Module 3 (findings table/evidence/takeaways/callouts/diagnostics). Also fixed `insp.tabular_files` fallback in HF inspector. |
| **`FIN-03`** | P2 | **RESOLVED** | Added `_apply_sentinel_tokens_only()` and `_evaluate_session_validation()` so Case 14 never reappears across `revalidate_session()`, `resolve_column_mapping()`, `resolve_exclude_column()`, `resolve_type_conversion()`, `update_reference_metadata()`, `replace_session_dataset()`, `execute_audit_analysis()`, or disk reload, while preserving raw DataFrames and avoiding double-applying mappings/exclusions. Removed `_resolved_profiles_payload` scratch key. Persisted and rebuilt `schema_comparison` on reload. |
| **`FIN-04`** | P3 | **RESOLVED** | Added `_parse_json_dict_body()` helper in `routes.py` enforcing `isinstance(payload, dict)` across all 10 parameter-bearing JSON POST routes (`HTTP 400` for arrays, strings, numbers, booleans, null, and malformed JSON; `allow_empty=True` only on `audit/run`, `validation/revalidate`, `downstream-utility/evaluate`). |
| **`FIN-05`** | P3 | **RESOLVED** | Synchronized `huggingface_service.get_max_download_bytes()` with `AVISHKAR_MAX_UPLOAD_MB` (default `15 MB`) and replaced hardcoded `25 MB` literals in `static/js/app.js` HF file inspector with `Number(State.maxUploadMb || 15)`. |
| **`FIN-06`** | P3 | **RESOLVED** | Replaced global-lock disk I/O inside `get_session()` with a lock-order-safe per-session `_RELOAD_LOCKS[sid]` + lightweight pin during reload; disk `pd.read_csv()` and `apply_harmonization()` now run outside `_SESSION_LOCK` and install only into still-`None` slots. Verified `p50 = 0.014 ms` for unrelated session B during a `594.93 ms` 30k reload of session A. |

---

## 4. Exact Source Files & Functions Changed in Phase 2.2

| File | Functions / Areas Modified | Purpose |
| :--- | :--- | :--- |
| `src/authenticity_gap/web/routes.py` | `_parse_json_dict_body()` (new); `validation_report`, `resolve_column_mapping`, `resolve_exclude_column`, `resolve_column_type`, `resolve_sentinels_route`, `resolve_header_row_route`, `get_reference_reality`, `update_reference_metadata`, `revalidate_datasets`, `replace_dataset`, `retrieve_public_dataset`, `run_audit`, `evaluate_downstream_utility` | `FIN-01` (full-route `pin_session`), `FIN-03` (use `*_with_details` without scratch key), `FIN-04` (strict JSON object validation) |
| `src/authenticity_gap/web/services.py` | `_acquire_pin`, `_release_pin`, `_get_reload_lock`, `_RELOAD_LOCKS`, `_apply_sentinel_tokens_only`, `_evaluate_session_validation`, `_build_resolved_details`, `_read_csv_flexible`, `pin_session`, `persist_audit_session`, `_load_single_session_from_disk`, `get_session`, `create_and_ingest_custom_audit`, `execute_audit_analysis`, `resolve_column_mapping`, `resolve_exclude_column`, `resolve_type_conversion`, `resolve_sentinels_with_details`, `resolve_sentinels`, `resolve_header_row_with_details`, `resolve_header_row`, `update_reference_metadata`, `revalidate_session`, `replace_session_dataset` | `FIN-01`, `FIN-03`, `FIN-06` |
| `src/authenticity_gap/web/huggingface_service.py` | `get_max_download_bytes()` (new), `inspect_repository_files`, `retrieve_reference_dataset_file` | `FIN-05` |
| `static/js/app.js` | `triggerHfSearch`, `inspectHfRepo` (`insp.candidate_files \|\| insp.tabular_files \|\| []` + dynamic limit), `loadGlobalFidelity` (`association_metrics`), `updateSelectedFeatureDistribution` (`techDetailsPanel`), `openGfiRelationshipDetailModal`, `updateGfiDataIntegrity`, `updateGfiValidationList`, `showGfiValidationDetailModal`, `showGfiAllRelationshipsModal`, `showGfiAllRulesModal`, `showGfiSingleFindingModal`, `loadLocalRealityCoverage`, `loadAuthenticityGapQuantification` (`agqCategoriesLegend`, `agqFindingsTableBody`, `agqEvidenceQualityList`, `agqTakeawaysList`, `agqModalCallout1/2`, `agqModalDiagnosticsContent`) | `FIN-02`, `FIN-05`, HF `tabular_files` contract fix |
| `static/js/components.js` | `escapeHtml()` (new local helper), `getStatusBadge`, `renderLocalGapsTable`, `openDrawer` | `FIN-02` (closed live M2 XSS sink) |
| `tests/test_phase2_2_remediation.py` | New file (`68` collected tests) | Regression coverage for `FIN-01`–`FIN-06` |

---

## 5. Root Cause of Each Defect

- **`FIN-01`:** In Phase 2.1, `pin_session()` was added inside `routes.py` around post-mutation reads rather than enclosing the service mutation calls; 5 other mutating endpoints had no pinning; `create_and_ingest_custom_audit()` did not populate `_last_accessed` until after `persist_audit_session()`.
- **`FIN-02`:** Phase 2.1 escaping audits targeted `app.js` Step 3 / Audit History sinks only and missed (a) HF discovery, M1/M2/M3 sections, and `techDetailsPanel` inside `app.js`, and (b) `static/js/components.js` entirely.
- **`FIN-03`:** `resolve_sentinels()` passed sentinel-normalized copies to `evaluate_dataset_validation()`, while 5 sibling functions (`execute_audit_analysis`, `revalidate_session`, `resolve_column_mapping`, `resolve_exclude_column`, `resolve_type_conversion`) still passed raw `real_df`/`synth_df`. `schema_comparison` was dropped on disk reload (`[]`). `_resolved_profiles_payload` was stored transiently on the shared `session` dict.
- **`FIN-04`:** Nine POST handlers used `request.get_json(silent=True) or {}`, which turns `[]`, `"str"`, `123`, or `true` into truthy non-dicts causing `AttributeError` (`HTTP 500`).
- **`FIN-05`:** `huggingface_service.py` retained a legacy constant `MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024` and `app.js` mirrored `25 MB` instead of reading `AVISHKAR_MAX_UPLOAD_MB` / `State.maxUploadMb`.
- **`FIN-06`:** `get_session()` performed `pd.read_csv()` and `apply_harmonization()` while holding the global `_SESSION_LOCK`, stalling unrelated sessions during slow disk reloads.

---

## 6. HTML-String Rendering Sink Inventory & Disposition

| File & Function / Area | Source of Interpolated Data | Disposition |
| :--- | :--- | :--- |
| `static/js/app.js` — `triggerHfSearch` (`1980–2014`) | HF API `id`, `author`, `license`, `formats`, `description`, user `query` | **Escaped** (`escapeHtml`) |
| `static/js/app.js` — `inspectHfRepo` (`2071–2095`) | HF API `repoId`, `f.path`, `f.extension`, dynamic `maxPerFileMb` | **Escaped** + `tabular_files` fallback + dynamic limit |
| `static/js/app.js` — `loadGlobalFidelity` (`2985, 3012–3013`) | Column names, `metric_type` | **Escaped** (`escapeHtml`) |
| `static/js/app.js` — `techDetailsPanel` (`3597, 3601`) | `d.largest_shift_cat`, `d.novel_categories`, `d.dropped_categories` | **Escaped** (`escapeHtml`) — closed live `<svg onload>` sink |
| `static/js/app.js` — `openGfiRelationshipDetailModal` (`3772`) | `col1`, `col2` | **Escaped** (`escapeHtml`) |
| `static/js/app.js` — `updateGfiDataIntegrity` / `showGfiAllRulesModal` | `r.rule`, `r.dataset` | **Escaped** (`escapeHtml`) |
| `static/js/app.js` — `updateGfiValidationList` / `showGfiValidationDetailModal` | `v.name`, `v.description`, `v.status`, `v.purpose`, `v.evidence`, `v.what_it_establishes`, `v.limitations` | **Escaped** (`escapeHtml`) |
| `static/js/app.js` — `showGfiAllRelationshipsModal` | `rel.feature_pair` | **Escaped** (`escapeHtml`) |
| `static/js/app.js` — `showGfiSingleFindingModal` | `finding.target_feature`, `finding.text`, `finding.detail` | **Escaped** (`escapeHtml`) |
| `static/js/app.js` — `loadLocalRealityCoverage` | `card.name`, `conditionText`, `err.message` | **Escaped** (`escapeHtml`) |
| `static/js/app.js` — `loadAuthenticityGapQuantification` | `cat.color`, `cat.name`, `f.rank`, `f.feature_or_group`, `f.gap_category`, `f.real_vs_synthetic_difference`, `f.evidence_status`, `f.priority`, `item.title`, `item.subtitle`, `item.badge`, `t.text`, `callouts[0/1]`, `finding.metric_name`, `finding.difference_and_units` | **Escaped** (`escapeHtml`) |
| `static/js/components.js` — `getStatusBadge`, `renderLocalGapsTable`, `openDrawer` | `status`, `item.id`, `item.description`, `item.interpretation` | **Escaped** (`escapeHtml`) — closed live `<img onerror>` sink |
| `static/js/app.js` — `openGfiModal(title, ...)` | Modal titles (`titleEl.textContent`) | **Safe** (uses `textContent`) |
| `static/js/state.js`, `api.js`, `charts.js` | N/A | **Verified** zero `innerHTML`/`outerHTML`/`insertAdjacentHTML` calls |
| Static `innerHTML` spinners / empty states | Trusted literal markup only | **Left unchanged** (no untrusted data) |

---

## 7. Regression Tests Added (`tests/test_phase2_2_remediation.py`)

68 collected pytest cases (all passing):
- `test_fin01_all_mutating_routes_pin_session_before_service_call`
- `test_fin01_concurrent_ingestion_and_eviction_no_errors_or_deadlocks` (4-thread `Barrier`)
- `test_fin02_static_js_escapes_hf_and_module_sinks`
- `test_fin03_sentinel_resolution_persists_across_revalidate_map_audit_and_reload`
- `test_fin03_sentinel_validation_does_not_double_apply_mapping_or_exclusion`
- `test_fin04_json_routes_reject_non_dict_and_malformed_with_400` (10 endpoints × 6 invalid bodies = 60 cases)
- `test_fin05_hf_download_limit_matches_backend_and_frontend`
- `test_fin06_slow_reload_does_not_block_other_session_and_serializes_same_session` (`Event` synchronization)
- `test_fin06_reload_exception_releases_pin_and_lock`

---

## 8. Full Pytest & Syntax Results

| Check | Result |
| :--- | :--- |
| `py_compile` (`huggingface_service.py`, `routes.py`, `services.py`) | Exit `0` |
| `node --check` (`app.js`, `components.js`, `charts.js`, `api.js`, `state.js`) | Exit `0` |
| `tests/test_phase2_2_remediation.py` (`task-3030` + `task-3042`) | **68 passed** *(after fixing `Path(p).name == "real.csv"` test filter that matched both `real.csv` and `harmonized_real.csv`)* |
| **Full offline pytest suite** (`pytest -k "not huggingface_discovery" -q -rs`, `task-3073`) | **`509 passed, 0 failed, 1 deselected, 19 warnings in 245.64s`** |

*Count reconciliation:* `441` (Phase 2.1 baseline) + `68` (`test_phase2_2_remediation.py`) = **`509 passed`**. Zero existing assertions weakened or skipped.

---

## 9. Browser E2E Results & Tested Flows

Executed via `verify_phase2_2_e2e.py` against ephemeral Flask (`TESTING: False`, temp `HISTORY_DIR`) and headless Chrome 159 CDP (`task-3072`):

- **Flows tested:** Hugging Face discovery search + repo file inspection (mocked Hub API, no external network), Direct Upload of hostile CSV pair, Step 3 Validate & Harmonize, Step 4 binary target selection (`target_bin`), Full Audit execution, Module 1 (Global Fidelity + `rel_modal`, `val_modal`, `all_assoc_modal`, `all_rules_modal`), Module 2 (Local Reality Coverage: 8 flagged cards + subgroup table), Module 3 (Authenticity Gaps: 6 findings + detail modal), Audit History.
- **Result:** `console_errors: []`, `js_exceptions: []`, `http_errors: []`.
- **Evidence:** `scratch/live_campaign/phase2_2_e2e/` (`p22_hf_xss_and_15mb.png`, `p22_module1_xss.png`, `p22_module2_xss.png`, `p22_module3_xss.png`).

---

## 10. Adversarial XSS Testing Results

Payloads injected simultaneously across HF metadata, column names, category values, and audit name:
- `<img src=x onerror="window.__xss=1">`
- `<script>window.__xss=2</script>`
- `"><svg onload="window.__xss=3">`

| Surface | `xssTriggered` | Injected DOM Nodes |
| :--- | :---: | :---: |
| HF Discovery Cards | `false` | `0` |
| HF File Inspector | `false` | `0` |
| Step 3 Schema / Preview | `false` | `0` |
| Module 1 + 4 Modals | `false` | `[]` / `0` |
| Module 2 Cards + Gaps Table | `false` | `[]` (8 cards) |
| Module 3 Table + Modal | `false` | `[]` (6 rows) |
| Audit History | `false` | `0` |

*Note:* Initial Phase 2.2 Chrome run (`task-3058`) caught two live sinks (`techDetailsPanel` `<svg onload>` and `components.js` `<img onerror>`), both immediately fixed and re-verified clean in `task-3072`.

---

## 11. Concurrency & Lock Contention Results (Measured)

- **Lock-contention benchmark (`task-3035`, `30,000 × 25` real credit default CSV pair):**
  - Initial 30k pair ingest: **`4.586 s`**
  - Evicted 30k session A reload: **`594.93 ms`**
  - Concurrent session B `get_session()` while session A reloaded from disk (`50` calls): **`p50 = 0.014 ms`**, **`max = 0.097 ms`**
- **Deterministic reload deduplication (`test_fin06_slow_reload_does_not_block_other_session_and_serializes_same_session`):** Two concurrent reloads read `real.csv` **1×** and `harmonized_real.csv` **1×**; unrelated session B never blocked; simulated disk `OSError` released both pin and reload lock cleanly.
- **Deterministic 4-thread concurrent ingestion (`test_fin01_concurrent_ingestion_and_eviction_no_errors_or_deadlocks`):** Zero errors, zero deadlocks, `_last_accessed > 0` initialized under lock, `_SESSION_PINS` empty on exit.

---

## 12. Upload Limit Consistency Verification

- Default (`AVISHKAR_MAX_UPLOAD_MB` unset): `app.py` (`15 MB`), `services.py` (`15 MB`), `huggingface_service.py` (`15 MB`), `render.yaml` (`15`), `static/js/app.js` dropzones & HF inspector (`15 MB`).
- Custom (`AVISHKAR_MAX_UPLOAD_MB=7`): `huggingface_service.get_max_download_bytes() == services.get_max_upload_bytes() == 7 MB`; boundary `7 MB` accepted (`is_size_ok: True`), `7 MB + 1 byte` rejected (`is_size_ok: False`, `DatasetTooLargeError`).
- Chrome 159 HF inspector visually & programmatically confirmed **`has15MbLabel: true`**, **`has25MbLabel: false`** for a `16.00 MB` mocked file.

---

## 13. Memory & Performance Measurements

Measured via `bench_memory_lru.py` (`task-3034`, `5 × 30,000`-row real credit default sessions):

| Iter | `max_loaded=999` `custom_df_ram_mb` | `max_loaded=1` `custom_df_ram_mb` | Loaded Custom Sessions (LRU=1) |
| :---: | :---: | :---: | :---: |
| 1 | `11.44` MB | `11.44` MB | `1` |
| 2 | `22.89` MB | `11.44` MB | `1` |
| 3 | `34.33` MB | `11.44` MB | `1` |
| 4 | `45.78` MB | `11.44` MB | `1` |
| 5 | **`57.22` MB** | **`11.44` MB** | **`1`** |

- Evicted `session[0]` reloaded all `30,000` rows cleanly.
- *Disclosure:* `ctypes.windll.psapi.GetProcessMemoryInfo` reports `rss_mb: 0.0` on this Windows Python 3.11 host; `custom_df_ram_mb` (`df.memory_usage(deep=True)`) is the measured metric.

---

## 14. Scientific Integrity Verification

- `git diff --stat -- docs/ experiments/ src/authenticity_gap/global_fidelity.py src/authenticity_gap/local_gap.py src/authenticity_gap/module4/ src/authenticity_gap/report/ data/ requirements.txt requirements-lock.txt Dockerfile`: **empty** (zero changes).
- `git diff --check -- ':!*.md'`: Exit `0` (clean).
- Secret scan across diff: `SECRET_HITS=0`.
- `data/history/`: **`1,535`** directories (unchanged).
- Recovery checkpoint (`checkpoint_before_hardening_20261227`) `LastWriteTime`: **`2026-10-31 20:14:03`** (unchanged).
- `AVISHKAR_DATASETS_FINAL`: **`23`** files (unchanged).

---

## 15. Remaining Risks & Limitations

1. **Render Free Tier Ephemeral Disk:** LRU eviction bounds RAM only; container restarts/redeploys still wipe custom sessions until persistent storage is attached.
2. **Live Render Unverified:** All Phase 2 / 2.1 / 2.2 changes have been verified locally only — not yet pushed or re-tested on Render.
3. **`.xlsx` Zip-Bomb Expansion:** Upload caps limit compressed bytes, not uncompressed XML expansion inside `pd.read_excel()`.
4. **Wide CSV Header > 64 KB:** `_check_csv_duplicate_headers()` inspects the first `65,536` bytes.
5. **Pre-existing Public Security Gaps:** Authentication/session ownership (`SEC-D04`), CSRF/security headers (`SEC-D06`), and raw `str(e)` in some route error responses (`SEC-D05`) remain outside Phase 2.2 scope.
6. **Pre-existing Lazy-Reload Type Inference:** `pd.read_csv(..., sep=";")` on disk reload may re-infer string IDs with leading zeros as integers.
7. **Windows `core.autocrlf=true`:** Cosmetic LF→CRLF diff notices; no `.gitattributes` added to avoid mass churn.
8. **19 Pytest Warnings:** Same pre-existing `sklearn`, `sdv`, and `scipy` warnings (+1 `scipy` `ks_2samp` warning from the new `fin03` test dataset).

---

## 16. Final Git Status

- **Branch:** `fix/phase2-live-remediation`
- **HEAD:** `9ac20d84d374cd6a793e22fc8ad86ac93872e931`
- **Staged changes:** None
- **Modified tracked files (13):** `render.yaml`, `src/authenticity_gap/data_preparation.py`, `src/authenticity_gap/gap_quantification.py`, `src/authenticity_gap/web/app.py`, `src/authenticity_gap/web/huggingface_service.py`, `src/authenticity_gap/web/routes.py`, `src/authenticity_gap/web/services.py`, `src/authenticity_gap/web/validation_service.py`, `static/js/app.js`, `static/js/charts.js`, `static/js/components.js`, `templates/index.html`, `tests/test_web_api.py` (`+1,859 / -610`)
- **Untracked test files (5):** `tests/test_phase2_1_remediation.py`, `tests/test_phase2_2_remediation.py`, `tests/test_phase2_m4_and_ui_contracts.py`, `tests/test_phase2_memory_and_lifecycle.py`, `tests/test_phase2_sentinels_and_ingestion.py`
- **Untracked reports:** All prior `AVISHKAR_*.md` reports preserved + `AVISHKAR_PHASE2_2_FINAL_REMEDIATION_AND_VERIFICATION_REPORT.md` + `AVISHKAR_PHASE2_2_FINDINGS_MATRIX.md`

---

## 17. Explicit Safety Confirmation

- **No commit** was performed.
- **No push** was performed.
- **No merge** was performed.
- **No tag** was created.
- **No deployment** to Render was performed.
- **`main`** remains untouched at `9ac20d84d374cd6a793e22fc8ad86ac93872e931`.
- **Datasets, `data/history/` (`1,535`), recovery checkpoint (`2026-10-31 20:14:03`), and historical scientific artifacts** remain completely preserved.

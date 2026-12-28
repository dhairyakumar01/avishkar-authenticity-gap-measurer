# Avishkar — Render HTTP 502 Root Cause and Fix Report

**Project:** Avishkar — Synthetic-Data Authenticity Gap Measurer  
**Production URL:** `https://avishkar-authenticity-gap-measurer.onrender.com`  
**GitHub Repository:** `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer`  
**Fix Commits:** `1a47917` & `6fbb0c0` on `main` (auto-deployed & verified live on Render)  
**Date:** 2026-12-28

---

## 1. Exact Root Causes (Two Distinct 512 MB OOM Spikes)

The Render Free Tier container enforces a hard **512 MB RAM cgroup limit**. Live probes returned `HTTP 502` with `Content-Length: 0` in `10.79–14.69 s` (far below any HTTP timeout), followed immediately by Render's `223 KB` HTML 502 restart page on `GET /api/health` — proving Gunicorn was **OOM-killed (`SIGKILL`)**, not timing out or missing a parser.

### Root Cause A — Upload 502 (`POST /api/audit/upload`)
1. **Eager `SDV` / `PyTorch` import at web startup (+194.2 MB RSS):** `src/authenticity_gap/__init__.py` eagerly imported `synthetic_generation` (pulling in `sdv` and `torch`), pushing the idle Gunicorn worker to **`388.6 MB` RSS** (`76%` of the 512 MB ceiling) before a single request arrived.
2. **Unoptimized `.xls` parsing & duplicate DataFrames:** Uploading `default_of_credit_card_clients.xls` (`5.3 MB`, `30,001 × 25`) + `synthetic_credit_card_default_syncora.csv` (`12.7 MB`, `49,999 × 24`) spiked peak RSS to **`537.7 MB`**, triggering `SIGKILL` during `POST /api/audit/upload`.
3. **Python string-tuple exact-match overlap:** `validation_service.py` materialized full `set`/`list` of string tuples across all shared columns (`~2M` Python objects on `30k × 25` tables).

### Root Cause B — Module 3 502 (`GET /api/authenticity-gap/summary`)
Found during live post-fix verification of `1a47917`: `_studentized_boot_corr_diff_p()` in `gap_quantification.py` allocated full `(599, 9043)` `float64` matrices in a single shot on the Bank Marketing benchmark (`n = 9,043`), spiking peak RSS from **`166.2 MB` → `643.6 MB` (+477 MB!)** and OOM-killing Render's worker.

---

## 2. Measured Before / After Peak RAM

| Operation | Before (OOM > 512 MB) | After (`1a47917` + `6fbb0c0`) | Change |
|---|---:|---:|---:|
| Idle Flask/Gunicorn app import | `388.6 MB` | **`165.6 MB`** | **`−223.0 MB (−57.4%)`** |
| Full `default_of_credit_card_clients.xls` + `syncora.csv` upload | `537.7 MB` peak (**502**) | **`284.0 MB` peak (`239.1 MB` steady)** | **`−253.7 MB`** |
| Benchmark M3 (`/api/authenticity-gap/summary`) | `643.6 MB` peak (**502**) | **`186.4 MB` peak (`167.1 MB` steady)** | **`−457.2 MB (−71.0%)`** |
| Full M1 + M2 + M3 + M4 + PDF lifecycle | `643.6 MB` peak | **`206.9 MB` peak** | **`305 MB` headroom below 512 MB** |
| `sdv` / `torch` loaded at web startup | `True` / `True` | **`False` / `False`** | Eliminated |

---

## 3. Files Changed & Why

| File | Change |
|---|---|
| `src/authenticity_gap/__init__.py` | Converted package exports to **PEP 562 lazy `__getattr__`** loading so web startup never imports `sdv`/`torch`. 100% backwards-compatible. |
| `src/authenticity_gap/web/validation_service.py` | Replaced full Python tuple `set`/`list` overlap with **vectorized 64-bit SipHash (`pd.util.hash_pandas_object`) pre-filtering + exact tuple confirmation** only on hash-matched candidates (`30,001/30,001` verified exact). |
| `src/authenticity_gap/web/services.py` | Direct `xlrd.open_workbook(file_contents=..., formatting_info=False)` fast path for `.xls` (with `pd.read_excel` fallback), explicit buffer release + `gc.collect()`, and zero-copy `apply_harmonization()` when no mapping/type/exclusion edits exist. |
| `src/authenticity_gap/web/routes.py` | Freed raw upload byte buffers promptly and logged unexpected exceptions server-side without leaking stack traces. |
| `src/authenticity_gap/web/app.py` | Added global `/api/*` JSON error handlers for `HTTPException` and unexpected `Exception` (never HTML, no leaked internals). |
| `src/authenticity_gap/gap_quantification.py` | Chunked `_studentized_boot_corr_diff_p()` (`chunk = max(1, min(64, 200_000 // n))`) so peak working memory stays `< ~12 MB` even for `n >= 10,000` with identical math. |
| `tests/test_render_502_fix.py` | Added 5 regression tests guarding lazy web import (`sdv`/`torch` absent), backwards-compatible lazy exports, overlap hash exactness, structured JSON `500` errors, and invalid/empty upload `400` JSON errors. |

---

## 4. Verification Results

### Local Test Suite
- Full offline pytest (after `1a47917`): **`331 passed, 1 deselected, 8 warnings`** (`data/history/` `1535 → 1535`, `ADDED=0`, `REMOVED=0`).
- Targeted suite (after `6fbb0c0`): **`12 passed in 22.61s`** (`test_phase13_scientific_repairs.py`, `test_gap_quantification.py`, `test_render_502_fix.py`).
- JS syntax: `node --check static/js/api.js` (`RC=0`), `node --check static/js/app.js` (`RC=0`).

### Live Production Verification (`https://avishkar-authenticity-gap-measurer.onrender.com`, Deploy `6fbb0c0`, `state: success` at `2026-12-28T07:15:15Z`)

| Step | Endpoint | Status | Time | Content-Type / Bytes | Key Verification |
|---|---|---:|---:|---|---|
| 1 | `GET /api/health` | **200** | 2.16s | `application/json` (82 B) | Healthy |
| 2 | `GET /` | **200** | 1.45s | `text/html` (186,587 B) | Frontend loaded |
| 3 | **`POST /api/audit/upload`** *(exact `.xls` + `.csv`)* | **201** | 38.74s | `application/json` (36,748 B) | `REAL=30001`, `SYNTH=49999`, `COMPAT=False`* |
| 4 | `GET /api/health` *(after upload)* | **200** | 1.28s | `application/json` (82 B) | Zero OOM / crash |
| 5 | `POST /api/audit/upload` *(0-byte invalid)* | **400** | 3.58s | `application/json` (61 B) | Structured JSON error |
| 6 | `POST /api/audit/switch/benchmark` | **200** | 2.19s | `application/json` (102 B) | Session switched |
| 7 | `GET /api/global-fidelity/summary` *(M1)* | **200** | 3.35s | `application/json` (152,805 B) | `GFI=86.2` |
| 8 | `GET /api/local-reality-coverage/summary` *(M2)* | **200** | 1.86s | `application/json` (37,003 B) | OK |
| 9 | `GET /api/authenticity-gap/summary` *(M3)* | **200** | 19.83s | `application/json` (92,615 B) | `M3_SUP=16` |
| 10 | `POST /api/downstream-utility/evaluate` *(M4 LR)* | **200** | 18.40s | `application/json` (33,493 B) | `status=completed` |
| 11 | `GET /api/reports/pdf` *(M5 PDF)* | **200** | 3.49s | `application/pdf` (17,919 B) | Valid `%PDF-` magic |
| 12 | `GET /api/health` *(final)* | **200** | 1.94s | `application/json` (82 B) | Still healthy |

*\*Note on uploaded file headers:* `default_of_credit_card_clients.xls` contains a banner row on row 0 (`['', 'X1', 'X2', ...]`) with real column names on row 1 (`['ID', 'LIMIT_BAL', ...]`). Reporting `COMPAT=False` against `synthetic_credit_card_default_syncora.csv` (`LIMIT_BAL, SEX, ...`) is **accurate**. Using `default_of_credit_card_clients.csv` (clean single header row) or mapping columns via the Validation Center proceeds directly into analysis.

---

## 5. Remaining Hosting Limitations & Readiness
- **Render Free Tier constraints:** `512 MB` RAM, throttled shared CPU (`.xls` parsing takes `~39s` live vs `~11s` locally), ephemeral filesystem on restarts, and cold-start spin-down after inactivity.
- **Not verified in this run:** Interactive browser click-through of the live Render URL (verified live via HTTP API requests + Phase 12 headless Chrome E2E locally).
- **Readiness verdict:** **`READY FOR REAL TABULAR DATASET AUDITING (DEMO / CONTROLLED USE)`** within Render Free Tier size/memory limits (~`50` MB upload cap; recommended `< 25` MB per file and CSV over legacy `.xls` for faster parsing). For heavy concurrent traffic or confidential datasets, upgrade RAM (`≥ 1 GB`), mount persistent disk, and add authentication.

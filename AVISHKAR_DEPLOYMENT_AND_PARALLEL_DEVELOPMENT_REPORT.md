# Avishkar — Deployment and Parallel Development Report

**Project:** The Oblivion's Synthetic-Data Authenticity Gap Measurer (Avishkar)  
**Repository:** `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer` (PUBLIC)  
**Local Path:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\authenticity-gap-measurer`  
**Recovery Checkpoint:** `C:\Users\DHAIRYA\Desktop\AVISHKAR\checkpoint_before_hardening_20261227` (`2026-10-31 20:14:03`, untouched)  
**Report Date:** 2026-12-28

---

## Section 1 — Project Baseline

- **Architecture:** Existing Flask REST API (`src/authenticity_gap/web/`) + HTML5/CSS/Vanilla JS + vendored Chart.js (`templates/index.html`, `static/`) driving Modules 1–5 (`global_fidelity.py`, `local_gap.py`, `gap_quantification.py`, `module4/`, `report/pdf_generator.py`). Legacy Streamlit entrypoint (`app.py`) remains untouched.
- **Starting Git State:** `main` @ `21b6cd0801b0ae837cceacac531ca92ac8f84e24` (matching `origin/main`) with `66` uncommitted entries containing Phase 1–15 scientific hardening, UI polish, reproducibility manifest, and regression tests.
- **Data Safety Audit:**
  - Verified `.gitignore` excludes `.venv/`, `__pycache__/`, `.env`, `data/history/`, `data/cache/`, `data/test_uploads/`, `scratch/`, and `server_*.log`.
  - Secret scan across `src/`, `static/js/`, `templates/`, and `run_server.py`: **0 secrets found**.
  - Localhost hardcode scan across `static/js/` and `templates/`: **0 hardcoded URLs found**.
  - Hardcoded Windows path scan across `src/authenticity_gap/web/`: **0 found**.
  - External dataset workspace `AVISHKAR_DATASETS_FINAL` remains outside the repository and untouched.

---

## Section 2 — Deployment

### Platform Evaluation & Selection
- **Selected Target:** **Docker + Gunicorn** with one-click **Render Blueprint (`render.yaml`)** and **`Procfile`** compatibility (also directly deployable on Railway, Fly.io, Google Cloud Run, or Hugging Face Spaces Docker).
- **Why:** Flask + NumPy/Pandas/SciPy/scikit-learn/SDV/ReportLab require a Python 3.11 WSGI runtime with file-upload handling and report streaming — static hosts cannot execute the backend.
- **Environment Limitation (Honest Status):** No cloud hosting CLI (`render`, `railway`, `fly`, `docker`, `gcloud`, `vercel`, `heroku`, `cloudflared`) and no hosting API credentials/tokens are present in this environment. Therefore, **a live public cloud URL could NOT be provisioned autonomously from this terminal**. All deployment infrastructure is complete, committed, pushed, and ready for 1-click authorization.

### Production Hardening Applied
- **`wsgi.py`:** Production WSGI entrypoint (`app = create_app()`).
- **`Dockerfile` & `.dockerignore`:** `python:3.11-slim` running `gunicorn wsgi:app --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 180`.
- **`render.yaml`:** Render Blueprint (`healthCheckPath: /api/health`, `AVISHKAR_ENV=production`, `AVISHKAR_MAX_UPLOAD_MB=50`).
- **`Procfile`:** `web: gunicorn wsgi:app --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 180`.
- **`requirements.txt`:** Added `gunicorn>=22.0.0; sys_platform != "win32"` (Linux production only; preserves Windows local installs).
- **`src/authenticity_gap/web/app.py`:** Added `GET /api/health`, configurable `MAX_CONTENT_LENGTH` (default `50` MB via `AVISHKAR_MAX_UPLOAD_MB`) with JSON `413` error handler, `AVISHKAR_ENV=production` caching mode, and `FLASK_DEBUG` default `False`.
- **`static/js/api.js`:** Fixed pre-existing bug `API.evaluateDownstreamUtility` calling nonexistent `this.post(...)` instead of `this.postJson(...)`.

### Persistence & Security Considerations
- **Persistence:** Custom uploaded audit sessions are stored on the container filesystem under `data/history/`. On free/ephemeral container tiers, custom sessions reset on restart unless a persistent disk volume is mounted; precomputed benchmark data (`data/processed/`, `data/controlled/`) is bundled in the repository and persists across restarts.
- **Security:** Public demo deployments allow CSV/XLSX uploads capped at `50` MB (`413` JSON rejection above limit). **Do not upload confidential, regulated, or personal data** to a public demo instance without adding authentication and private storage.

---

## Section 3 — Verification

| Check | Scope | Result |
|---|---|---|
| Full offline pytest *(Phase 15 `task-1383`)* | Modules 1–5, isolation, calibration | **`326 passed, 1 deselected, 8 warnings`** (`PYTEST_RC=0`, `data/history/` `1535 → 1535`, `ADDED=0`, `REMOVED=0`) |
| Production `wsgi.py` smoke test *(this phase)* | `AVISHKAR_ENV=production`, `AVISHKAR_MAX_UPLOAD_MB=1` | **`HEALTH: 200`**, **`INDEX: 200`**, **`SESSIONS: 200`**, **`TOO_LARGE: 413` JSON** (`WSGI_SMOKE_RC=0`) |
| JS syntax check *(this phase)* | `node --check static/js/api.js` & `app.js` | **`API_JS_RC=0`**, **`APP_JS_RC=0`** |
| Targeted regression suite *(this phase)* | `test_web_api.py`, `test_phase5_test_isolation.py`, `test_stage10_12_repairs.py` | **`28 passed in 74.06s`** |
| Clean Python 3.11.3 venv install *(Phase 12.1)* | Fresh `%TEMP%` venv, full `pip install -r requirements.txt` | **`INSTALL_RC=0`**, **`PIP_CHECK_RC=0`**, **`SMOKE_RC=0`** |
| Headless Chrome `159.0.8154.113` E2E *(Phase 12.2)* | Landing, 7 tabs, upload `201`, invalid upload/path `400`, PDF `200` (`17,919` B, 4 pp), tablet viewport | **Passed** *(note: Phase 13 favicon/amber-badge polish & this phase's `api.js` fix have not been re-captured in Chrome)* |
| Live cloud URL post-deploy verification | Remote hosted URL | **NOT COMPLETED** — requires repository owner to connect Render/Railway account |

---

## Section 4 — GitHub Synchronization

- **Repository:** `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer` (`PUBLIC`)
- **Commits created & reviewed (explicit paths staged; never `git add .`):**
  - `5ac8146` — `feat: harden scientific auditing pipeline, UI, and regression tests (Modules 1-5)`
  - `112f562` — `chore: add production WSGI/Docker/Render deployment and parallel AG workflow`
  - Final report commit containing `AVISHKAR_DEPLOYMENT_AND_PARALLEL_DEVELOPMENT_REPORT.md`
- **Excluded files (protected by `.gitignore`):** `.venv/`, `__pycache__/`, `.env`, `data/history/`, `data/cache/`, `data/test_uploads/`, `scratch/`, `server_*.log`.
- **Clone command for either developer:**
  ```bash
  git clone https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer.git
  ```

---

## Section 5 — Parallel AG Development

Three synchronized Git branches created on `origin`:
- **`main`** — stable integration & deployment branch (`render.yaml` / `Dockerfile` source). Merge via reviewed Pull Requests only.
- **`scientific-validation`** — Workspace 1 (Owner): `src/authenticity_gap/`, `tests/`, `docs/`, research reports, benchmarking.
- **`ui-redesign`** — Workspace 2 (Friend): `templates/index.html`, `static/css/`, `static/js/`, layout, UX, accessibility, responsive polish.

Supporting documentation committed directly in the repo:
- [`docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md`](docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md) — complete REST API contract, high-conflict file matrix, non-negotiable scientific display rules, and integration workflow.
- [`FRIEND_UI_UX_HANDOFF.md`](FRIEND_UI_UX_HANDOFF.md) — 5-minute quickstart for your friend's AG workspace (clone, checkout `ui-redesign`, install, run, safe zones, UI polish ideas, commit/PR steps).

---

## Section 6 — Remaining Work

- **Completed & Verified:** Clean reviewed Git commits, production WSGI/Docker/Render/Procfile configs, `/api/health`, upload-size `413` protection, `api.js` `postJson` bug fix, `wsgi.py` smoke test, targeted 28-test suite, API contract, and Friend UI/UX handoff.
- **Requires Manual Action (Owner):**
  1. Go to [dashboard.render.com](https://dashboard.render.com/) → **New +** → **Blueprint** → select `dhairyakumar01/avishkar-authenticity-gap-measurer` (`main`) → **Apply** (automatically reads `render.yaml`, builds `Dockerfile`, checks `/api/health`, and provisions a live HTTPS URL — free tier spins down after inactivity).
  2. Test the live Render HTTPS URL once deployed (landing page, benchmark switch, Module 1–4, custom CSV upload, PDF download).
  3. Optionally protect/enable branch rules on `main` in GitHub Settings → Branches so PRs are required from `ui-redesign` and `scientific-validation`.
  4. Share `FRIEND_UI_UX_HANDOFF.md` and the repo URL with your friend.
- **Requires Further Testing:** Re-run a headless Chrome screenshot check on the live deployed URL (and verify Phase 13 favicon + amber `"Review Recommended"` badge + tablet nav wrap).
- **Requires Future Research (from Phase 13–15):** Multi-seed/nested subgroup CI resampling, studentized/general nonlinear correlation tests (`dCor`/HSIC), privacy attack suite (`MIA`/`DCR`), and multiclass/regression support in Module 4.

---

## Section 7 — Final Status (Separate Assessments)

| Dimension | Status |
|---|---|
| **Deployment Configuration** | **`READY`** (`Dockerfile`, `render.yaml`, `Procfile`, `wsgi.py`, `/api/health`, `413` cap verified locally) |
| **Live Public Deployment URL** | **`PENDING MANUAL AUTHORIZATION`** (no cloud hosting CLI/credentials available in this environment) |
| **Website Functionality (Local / WSGI)** | **`VERIFIED`** (`wsgi.py` smoke, 28 targeted tests, 326 offline tests, Phase 12 Chrome E2E) |
| **GitHub Synchronization** | **`COMPLETE`** (verified on `origin` after push below) |
| **Friend's AG Workspace Readiness** | **`READY`** (`ui-redesign` branch + `FRIEND_UI_UX_HANDOFF.md` + API contract) |
| **My AG Workspace Readiness** | **`READY`** (`scientific-validation` branch, clean history, zero lost work) |
| **Parallel Development Safety** | **`READY`** (isolated branches, ownership matrix, PR integration rules) |
| **Production Release Readiness** | **`CONDITIONAL`** (pending live Render URL verification, persistent storage decision if needed, and auth if handling sensitive uploads) |

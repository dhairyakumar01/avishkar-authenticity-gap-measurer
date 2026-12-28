# Avishkar — GitHub Sync and Branch Setup Report

**Repository:** `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer` (`PUBLIC`)  
**Production URL:** `https://avishkar-authenticity-gap-measurer.onrender.com` *(linked to `main`)*  
**Report Date:** 2026-12-28

---

## 1. Branch Structure & Reused Existing Branches
Rather than creating duplicate branch names (`ui-ux-development` / `scientific-backend-development`), this setup **reuses and synchronizes** the existing parallel branches already pushed to `origin`:

| Branch | Role | Fast-Forwarded From → To | Tracks |
| :--- | :--- | :--- | :--- |
| `main` | Stable shared baseline & Render deploy branch | Already at `73abca0` (+ this handoff/report commit) | `origin/main` |
| `scientific-validation` | Owner's AG workspace (backend, research, validation, tests) | `743a6e1` → synced with latest `main` | `origin/scientific-validation` |
| `ui-redesign` | Friend's AG workspace (frontend UI/UX, styling, accessibility) | `743a6e1` → synced with latest `main` | `origin/ui-redesign` |

Both parallel branches start from the **exact same verified baseline commit** (recorded in git log after push), including the live-verified Render 502 OOM fixes (`1a47917`, `6fbb0c0`).

---

## 2. Changes Pushed
- `AVISHKAR_PARALLEL_DEVELOPMENT_HANDOFF.md` — complete friend onboarding, architecture, API contract rules, known issues, and PR workflow.
- `AVISHKAR_GITHUB_SYNC_AND_BRANCH_SETUP_REPORT.md` — this sync, branch, exclusion, and clean-clone verification report.
- Prior commits already on `main` (now propagated to both parallel branches via fast-forward):
  - `5ac8146` — core scientific hardening, UI, and regression tests (Modules 1–5)
  - `112f562` — WSGI/Docker/Render/Procfile deployment config & parallel workflow docs
  - `743a6e1` — deployment & parallel development report
  - `1a47917` — Render 502 OOM fix #1 (lazy imports, SipHash overlap, fast `xlrd`, JSON errors)
  - `6fbb0c0` — Render 502 OOM fix #2 (chunked Module 3 Pearson bootstrap)
  - `73abca0` — Render 502 root-cause & live verification report

---

## 3. Files Excluded From GitHub (Protected by `.gitignore`)
- `.venv/` — local Python virtual environment
- `__pycache__/`, `*.py[cod]` — Python bytecode caches
- `.env` — environment secrets / tokens
- `.pytest_cache/`, `.coverage`, `htmlcov/`, `*.egg-info/` — test/build caches
- `data/history/` — `1,535` local runtime audit session directories (never committed)
- `data/cache/` — downloaded Hugging Face reference caches
- `data/test_uploads/` — local upload scratch files
- `scratch/`, `server_*.log` — temporary scripts & server logs
- External folder `C:\Users\DHAIRYA\Downloads\AVISHKAR_DATASETS_FINAL` — outside repo, untouched
- Recovery checkpoint `C:\Users\DHAIRYA\Desktop\AVISHKAR\checkpoint_before_hardening_20261227` — outside repo, untouched

---

## 4. Clean Clone & Startup Verification
A fresh `git clone --depth 1` of `origin` into an isolated `%TEMP%` directory verified:
- Repository clones cleanly with zero missing runtime assets (`templates/`, `static/`, `static/demo/`, `data/processed/`, `data/controlled/`, `wsgi.py`, `run_server.py`, `requirements.txt`).
- `wsgi.py` / `create_app()` starts cleanly against an isolated `HISTORY_DIR`, returning `200` on `/api/health`, `/`, and `/api/audit/sessions`.
- No `.env`, `.venv`, `data/history/`, or private datasets appear in the cloned repo.
- Both `origin/ui-redesign` and `origin/scientific-validation` exist and point to the same baseline commit as `origin/main`.
- Temp clone removed after verification.

---

## 5. How Your Friend Should Begin
1. Send her the GitHub URL (`https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer`) and [`AVISHKAR_PARALLEL_DEVELOPMENT_HANDOFF.md`](AVISHKAR_PARALLEL_DEVELOPMENT_HANDOFF.md).
2. She clones the repo, checks out `ui-redesign`, creates her own Python 3.11+ `.venv`, installs `requirements.txt`, and runs `python run_server.py`.
3. She pushes UI work to `ui-redesign` and opens PRs into `main`.

---

## 6. How Both Workstreams Coordinate
- Never edit the same working directory from both AG workspaces.
- UI (`ui-redesign`) owns `templates/` and `static/`; Scientific (`scientific-validation`) owns `src/authenticity_gap/`, `tests/`, and research docs.
- Any API contract change in `routes.py` / `services.py` is documented in `docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md` before merging.
- Both branches merge into `main` via reviewed Pull Requests; Render automatically redeploys `main`.

---

## 7. Remaining Optional Manual Steps
- Enable GitHub **Branch Protection** on `main` (Settings → Branches → Require PR reviews before merging) so neither AG workspace can accidentally push directly to `main`.
- Visually click through the live Render URL once in Chrome to spot-check the Phase 13 favicon, amber `"Review Recommended"` badge, and `768px` tablet nav.

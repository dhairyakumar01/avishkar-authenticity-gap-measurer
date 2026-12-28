# Parallel Development Guide & API Interface Contract

This document defines the branching workflow, file ownership rules, and REST API contract enabling **two independent Antigravity (AG) workspaces** to develop Avishkar simultaneously without overwriting each other's work.

---

## 1. Branching Strategy & Ownership

| Branch | Owner / Workspace | Primary Focus | Push Rule |
| :--- | :--- | :--- | :--- |
| `main` | Integration / Release | Stable deployable code (`render.yaml` / `Dockerfile` source) | Merge only after tests pass & review completes |
| `scientific-validation` | Workspace 1 (Scientific / Backend) | `src/authenticity_gap/`, `tests/`, `docs/`, research reports | Commit & push freely to this branch |
| `ui-redesign` | Workspace 2 (Friend — UI/UX) | `templates/`, `static/`, visual layout, UX, responsiveness | Commit & push freely to this branch |

> **Rule:** Never run two AG agents inside the same local folder. Always use separate `git clone` directories on their own branches.

---

## 2. File Ownership & High-Conflict Matrix

| Path / Module | Owner | Risk if Both Edit | Rule |
| :--- | :--- | :--- | :--- |
| `src/authenticity_gap/*.py` | Scientific | High | UI workspace must **not** edit metrics, thresholds, p-values, or algorithms |
| `src/authenticity_gap/module4/` | Scientific | High | UI workspace consumes JSON responses only |
| `src/authenticity_gap/report/` | Scientific | Medium | PDF scientific values must match upstream modules |
| `src/authenticity_gap/web/services.py` | Scientific | High | Coordinate before altering response keys |
| `src/authenticity_gap/web/routes.py` | Shared (coord.) | High | Additive optional params only; preserve existing route paths |
| `templates/index.html` | UI/UX | **High** | Primary UI workspace ownership; keep element IDs used by `app.js` or update both |
| `static/css/*.css` | UI/UX | Low | Safe for independent UI editing |
| `static/js/*.js` | UI/UX | **High** | Keep API client contracts aligned with Section 3; do not invent fallback metrics |
| `tests/` | Scientific (primary) | Low | Add UI regression tests as needed without removing scientific tests |
| `Dockerfile`, `render.yaml`, `wsgi.py`, `Procfile`, `requirements.txt` | Shared (coord.) | Medium | Announce changes before merging |

---

## 3. Stable REST API Contract (`/api/*`)

All responses use strict RFC 8259 JSON (`NaN`/`Infinity` serialized as `null`). Errors return `{"error": true, "message": "<plain text>"}` with appropriate 4xx/5xx HTTP status codes.

### System & Sessions
| Method & Path | Purpose | Key Response Fields |
| :--- | :--- | :--- |
| `GET /api/health` | Deployment health check | `status` (`"ok"`), `service`, `max_upload_mb` |
| `GET /api/audit/sessions` | List benchmark + custom sessions | `active_session_id`, `sessions[]` |
| `POST /api/audit/switch/<session_id>` | Switch active session (`benchmark`, custom ID, or `none`) | `status`, `active_session_id`, `session` |
| `POST /api/audit/reset` | Clear active session | `status`, `active_session_id: null` |

### Dataset Upload, Validation & Schema Mapping
| Method & Path | Purpose | Key Notes |
| :--- | :--- | :--- |
| `POST /api/audit/upload` | Upload `real_file` (or `cached_reference_path`) + `synth_file` (`multipart/form-data`) | Enforces `AVISHKAR_MAX_UPLOAD_MB` (default `50` MB → HTTP `413` JSON). Returns `201` with `session_id`, `compatibility`, previews. |
| `GET /api/validation/report` | Schema compatibility report | Optional `?session_id=` |
| `POST /api/validation/resolve/mapping` | Rename/map mismatched columns | JSON `{session_id, mapping}` |
| `POST /api/validation/resolve/exclude` | Exclude incompatible column | JSON `{session_id, column}` |
| `POST /api/validation/resolve/type` | Override column type | JSON `{session_id, column, target_type}` |
| `POST /api/validation/revalidate` | Re-run compatibility checks | JSON `{session_id}` |
| `POST /api/validation/replace-dataset` | Replace `real` or `synth` file | `multipart/form-data` |
| `GET /api/reference/reality` / `POST /api/reference/metadata` | Inspect/update reference provenance metadata | Optional `?session_id=` |

### Public Dataset Discovery (External Hugging Face Hub)
| Method & Path | Purpose | Notes |
| :--- | :--- | :--- |
| `GET /api/public-datasets/search?domain=&query=` | Search HF Hub | Uses retry/backoff (`429/5xx`); returns error cleanly if offline |
| `GET /api/public-datasets/inspect?repo_id=` | Inspect dataset files | External dependency |
| `POST /api/public-datasets/retrieve` | Download reference CSV into cache | JSON `{repo_id, file_path}` |

### Audit Execution & Analytical Modules (1–5)
| Method & Path | Purpose | Critical UI Display Rules |
| :--- | :--- | :--- |
| `POST /api/audit/run` | Execute full custom audit pipeline | Discloses `evaluation_mode` (`split_discovery_confirmation` vs `exploratory_in_sample`) |
| `GET /api/audit/status` | Poll current session audit state | Check `lifecycle_state` |
| `GET /api/dataset/provenance` | Provenance metadata | Render missing provenance as unavailable, **never** verified |
| `GET /api/overview/kpis` | Dashboard KPI summary | Display `null` as `Not computed` / `—`, never `0` |
| `GET /api/global-fidelity/summary` | Module 1 Global Fidelity | **GFI `[0,100]` is NOT `% authenticity`.** When `global_fidelity_index.critical_defects.has_critical_defects === true`, show amber `"Review Recommended"`! |
| `GET /api/local-reality-coverage/summary` | Module 2 Local Reality Coverage | Keep descriptive counts distinct from formal inferential statuses |
| `GET /api/local-gaps` & `GET /api/local-gaps/<subgroup_id>` | Paginated/detail subgroup gaps | Sort/paginate cleanly; disclose truncations |
| `GET /api/authenticity-gap/summary` | Module 3 Authenticity Gap Quantification | Distinguish `Supported` vs `Exploratory` vs `Needs review` |
| `GET /api/controlled-experiments/knockouts` | Precomputed Bank 1D/2D knockout artifact | Read values dynamically; do not hardcode deltas |
| `GET /api/controlled-experiments/utility` | Precomputed Bank `HistGradientBoosting` utility artifact | Label clearly as precomputed asymmetric benchmark |
| `POST /api/downstream-utility/evaluate` | Module 4 `Module4Evaluator` (`RandomForest` / `LogisticRegression`) | **Delta signs:** overall = `TSTR − TRTR` (negative = synth lower); subgroup = `Real − Synth` (positive = synth lower). Show failure banner when `status === "FAILED"`. |
| `GET /api/data-preparation/schema` | Column profiles & 5-row previews | Optional `?session_id=` |
| `GET /api/reports/pdf` | Stream generated PDF audit report (`application/pdf`) | Returns `404` if no session selected |
| `GET /api/reports/download/<artifact_name>` | Download JSON or PDF report artifact | Streams dynamic JSON for custom sessions |

---

## 4. Non-Negotiable Scientific Display Rules for UI Work
1. Never replace `null`, `undefined`, or `NaN` with `0` — display `Not computed` or `—`.
2. Never hardcode fallback metrics, p-values, or benchmark deltas.
3. Never label GFI as `"% authenticity"` or hide `critical_defects` behind a green `"Completed"` badge.
4. Keep `EXPLORATORY — IN-SAMPLE ONLY` badges visible when `evaluation_mode === "exploratory_in_sample"`.
5. Keep delta-sign conventions visibly labeled (`TSTR − TRTR` overall vs `Real − Synth` subgroup).
6. Do not remove or hide provenance failures or `FAILED` evaluation banners.

---

## 5. Safe Integration Workflow
1. Work on your own branch (`scientific-validation` or `ui-redesign`).
2. Run checks before pushing:
   - UI branch: `node --check static/js/api.js` and `node --check static/js/app.js` + visual browser smoke check.
   - Scientific branch: `python -m pytest -k "not huggingface_discovery" -q -rs`.
3. Open a Pull Request into `main` (never force-push `main`).
4. Review diff for high-conflict files (`templates/index.html`, `static/js/app.js`, `routes.py`, `services.py`).
5. After merging into `main`, run offline pytest + JS syntax check + live app smoke check.
6. Production deployment on Render updates from verified `main` commits only.

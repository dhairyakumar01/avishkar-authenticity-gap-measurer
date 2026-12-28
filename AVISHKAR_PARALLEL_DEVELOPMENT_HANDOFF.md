# Avishkar — Parallel Development Handoff

**Project:** Avishkar — The Oblivion’s Synthetic-Data Authenticity Gap Measurer  
**GitHub Repository:** `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer` (`PUBLIC`)  
**Live Production URL:** `https://avishkar-authenticity-gap-measurer.onrender.com` *(auto-deployed from `main`)*  
**Your Branch (Friend / UI-UX AG):** **`ui-redesign`**  
**Owner Branch (Scientific / Backend AG):** **`scientific-validation`**  
**Stable Baseline & Deploy Branch:** **`main`**  
**Related Docs:** [`FRIEND_UI_UX_HANDOFF.md`](FRIEND_UI_UX_HANDOFF.md) · [`docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md`](docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md) · [`AVISHKAR_RENDER_502_ROOT_CAUSE_AND_FIX_REPORT.md`](AVISHKAR_RENDER_502_ROOT_CAUSE_AND_FIX_REPORT.md)

---

## 1. Project Overview & Objectives
Avishkar is a tabular synthetic-data **auditing and evaluation platform** (not a generator demo). It detects localized multi-attribute subgroup gaps, distributional shifts, relationship changes, domain-rule violations, missingness shifts, and downstream predictive utility drops that single aggregate scores can hide.

---

## 2. Current Architecture & Technology Stack
- **Backend:** Python 3.11+ · Flask 3.x REST API (`src/authenticity_gap/web/`) · Gunicorn WSGI (`wsgi.py`, `Dockerfile`, `render.yaml`)
- **Frontend:** HTML5 (`templates/index.html`) · CSS design system (`static/css/`) · Vanilla ES6 JS (`static/js/`) · vendored Chart.js (`static/vendor/chart.umd.min.js`)
- **Analytics:** NumPy, Pandas, SciPy, scikit-learn, `xlrd`/`openpyxl`, ReportLab/pypdf (SDV/PyTorch are lazily loaded only when synthetic generation is explicitly called, keeping web RAM ~166 MB idle)
- **Legacy Entrypoint:** `app.py` (Streamlit) exists at root for historical compatibility — active web UI is **Flask**.

---

## 3. Existing Website Pages & Five Analysis Modules
| Navigation Tab | Backend Endpoint(s) | Purpose |
| :--- | :--- | :--- |
| **Dashboard / New Audit** | `POST /api/audit/upload`, `/api/validation/*`, `/api/audit/run` | Upload real & synthetic CSV/XLS/XLSX datasets, inspect schema, resolve mismatches, launch audit |
| **Module 1 — Statistical Similarity** | `GET /api/global-fidelity/summary` | Marginal numerical/categorical distances, pairwise associations, domain checks, GFI `[0,100]` + non-masking `critical_defects` warnings |
| **Module 2 — Missing Patterns** | `GET /api/local-reality-coverage/summary`, `/api/local-gaps` | Disjoint discovery/confirmation subgroup gap detection (Wilson, Newcombe Method 10, TOST, BH/BY FDR) |
| **Module 3 — Authenticity Gaps** | `GET /api/authenticity-gap/summary` | Categorized findings (Groups, Patterns, Relationships, Rules) with BH/BY FDR & studentized Pearson bootstrap |
| **Module 4 — Predictive Performance** | `POST /api/downstream-utility/evaluate` | Size-matched TRTR vs TSTR (`RandomForest` / `LogisticRegression`) + subgroup `ΔF1` paired bootstrap 95% CIs |
| **Module 5 — Audit Report & Export** | `GET /api/reports/pdf`, `/api/reports/download/<name>` | Evidence-grounded ReportLab PDF & JSON exports |
| **Audit History** | `GET /api/audit/sessions`, `POST /api/audit/switch/<id>` | Browse/switch between `benchmark` and custom sessions |

---

## 4. Clone, Install, Run & Test Locally (Zero Local Files Required)

```powershell
# 1. Clone into your own fresh folder
git clone https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer.git
cd avishkar-authenticity-gap-measurer

# 2. Switch to your independent UI branch
git checkout ui-redesign

# 3. Create & activate Python 3.11+ venv and install deps
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 4. Run the local Flask app
python run_server.py
```

- Open `http://127.0.0.1:5000/` (health check: `http://127.0.0.1:5000/api/health`).
- Precomputed Bank Marketing benchmark data (`data/processed/`, `data/controlled/`) and demo upload CSVs (`static/demo/`) are already bundled in Git — no external datasets needed!

### Verification Commands
```powershell
# Frontend JS syntax check (fast)
node --check static/js/api.js
node --check static/js/app.js

# Offline Python test suite (1 live Hugging Face Hub test deselected)
.\.venv\Scripts\python.exe -m pytest -k "not huggingface_discovery" -q -rs
```

---

## 5. Current Status & Known Issues
- **Previously known production HTTP 502 (RESOLVED):** Fixed in commits `1a47917` (lazy `sdv`/`torch` imports, vectorized SipHash overlap, fast `xlrd`, JSON error handlers) and `6fbb0c0` (chunked Module 3 bootstrap). Peak RAM dropped `537.7–643.6 MB` → `186–284 MB`, and all **12/12 live Render endpoints** returned expected `200`/`201`/`400` responses. See `AVISHKAR_RENDER_502_ROOT_CAUSE_AND_FIX_REPORT.md`.
- **Remaining minor UI/hosting notes:**
  - At `768px` tablet width, the top horizontal nav bar clips the rightmost item (`Predictive Performance`).
  - Phase 13 favicon / amber `"Review Recommended"` badge and `api.js` fix have not yet been visually re-captured in a browser screenshot.
  - Render Free Tier has `512 MB` RAM, throttled CPU (~39s to parse a 5.3 MB `.xls`), cold starts, and ephemeral `data/history/` disk.
  - `default_of_credit_card_clients.xls` contains a banner row (`X1..X23`) on row 0; accurate `COMPAT=False` is reported until mapped or CSV is used.
  - Module 4 supports **binary** targets only (multiclass/regression are cleanly rejected as `FAILED`).
  - Zero exact overlap does **not** prove differential privacy or absence of non-exact memorization.

---

## 6. Frontend Files & Work Boundaries

### Safe for Friend's AG (`ui-redesign`) to Modify Independently
- `templates/index.html` — layout, navigation, cards, modals, accessibility
- `static/css/tokens.css`, `layout.css`, `components.css`, `utilities.css`, `redesign.css`
- `static/js/app.js`, `charts.js`, `components.js`, `state.js`, `api.js` (frontend bug fixes welcome!)

### Owner's AG (`scientific-backend` → `scientific-validation`) Primary Ownership
- `src/authenticity_gap/*.py`, `src/authenticity_gap/module4/`, `src/authenticity_gap/report/`
- `src/authenticity_gap/web/services.py`
- `tests/`, `docs/reproducibility_manifest.json`, research & benchmarking reports

### High-Conflict / Coordination-Required Files
- `templates/index.html` & `static/js/app.js` (if backend adds/renames API fields)
- `src/authenticity_gap/web/routes.py` & `app.py` (REST API contract)
- `Dockerfile`, `render.yaml`, `Procfile`, `wsgi.py`, `requirements.txt`

---

## 7. Non-Negotiable API & Scientific Display Contracts
1. Keep existing `/api/*` paths and response keys intact (full list in `docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md`).
2. Never replace `null`, `undefined`, or `NaN` with `0` — display `—` or `Not computed`.
3. Never hardcode fallback metrics, p-values, or benchmark deltas.
4. Never call GFI `"% authenticity"`, and keep amber **`Review Recommended`** visible when `has_critical_defects === true`.
5. Keep `EXPLORATORY — IN-SAMPLE ONLY` and `FAILED` banners clearly visible.
6. Preserve explicit delta-sign labels: overall = `TSTR − TRTR` (negative = synth lower); subgroup = `Real − Synth` (positive = synth lower).

---

## 8. Branch, Commit, Push & PR Workflow
```powershell
git checkout ui-redesign
git pull origin ui-redesign

# Make UI improvements, then verify:
node --check static/js/api.js
node --check static/js/app.js

# Stage ONLY reviewed files (never blind `git add .`):
git status
git add templates/index.html static/css/ static/js/
git commit -m "ui: <concise description of change>"
git push origin ui-redesign
```
Open a **Pull Request** `ui-redesign` → `main` on GitHub. Never push directly or force-push to `main` or `scientific-validation`.

# Friend's UI/UX Handoff Guide — Avishkar Web Application

Welcome! This guide gets your Antigravity (AG) workspace running in minutes so you can freely redesign and polish the **Avishkar** web UI **in parallel** with ongoing scientific/backend development — with zero risk of breaking statistical calculations or overwriting work.

---

## 1. Quick Info
- **Project:** Avishkar — Synthetic-Data Authenticity Gap Measurer (Flask + HTML/CSS/Vanilla JS + Chart.js)
- **GitHub Repository:** `https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer`
- **Your Branch:** **`ui-redesign`** *(always work here — never push directly to `main` or `scientific-validation`!)*
- **Live Deployed URL:** *Pending one-click Render Blueprint authorization by repository owner (see `render.yaml` / `AVISHKAR_DEPLOYMENT_AND_PARALLEL_DEVELOPMENT_REPORT.md`)* — runs locally at `http://127.0.0.1:5000/`.
- **API & Display Contract:** Read [`docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md`](docs/PARALLEL_DEVELOPMENT_AND_API_CONTRACT.md) before changing JavaScript API calls or status badges.

---

## 2. Clone & Run Locally (5 Minutes)

> Requires **Python 3.11+** (do not use Python 3.7).

```powershell
# 1. Clone the repository into a fresh folder
git clone https://github.com/dhairyakumar01/avishkar-authenticity-gap-measurer.git
cd avishkar-authenticity-gap-measurer

# 2. Switch to your dedicated UI branch
git checkout ui-redesign

# 3. Create & activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 4. Install dependencies
pip install -r requirements.txt

# 5. Start the web app
python run_server.py
```

Open **`http://127.0.0.1:5000/`** in Chrome/Edge!  
Health check: **`http://127.0.0.1:5000/api/health`** → `{"status": "ok", ...}`

---

## 3. Where Everything Lives

### Safe to Edit Freely (Your Zone)
- `templates/index.html` — page structure, navigation, tabs, cards, modals
- `static/css/tokens.css`, `layout.css`, `components.css`, `utilities.css`, `redesign.css` — styling, spacing, colors, responsive breakpoints
- `static/js/app.js`, `charts.js`, `components.js`, `state.js`, `api.js` — interactions, layout rendering, chart styling, error/loading states

### Do NOT Edit Without Coordinating First
- `src/authenticity_gap/*.py` — statistical metrics, GFI, FDR, TOST, correlation tests
- `src/authenticity_gap/module4/` — ML predictive utility evaluator
- `src/authenticity_gap/report/` — PDF report generator
- `src/authenticity_gap/web/services.py` — backend response schemas
- `docs/reproducibility_manifest.json` — scientific calibration manifest
- `Dockerfile`, `render.yaml`, `Procfile`, `wsgi.py`, `requirements.txt`

---

## 4. Five Scientific Rules to Keep While Redesigning
1. **Never show `0` when a value is missing (`null`/`undefined`/`NaN`)** — show `—` or `Not computed`.
2. **Never hardcode demo numbers, p-values, or deltas** — always render what `/api/*` returns.
3. **Never call GFI `"% authenticity"`** — and keep an amber warning/review state visible whenever `has_critical_defects === true`.
4. **Keep `EXPLORATORY — IN-SAMPLE ONLY` and `FAILED` banners clearly visible** when returned by the backend.
5. **Keep delta-sign labels explicit:** overall utility = `TSTR − TRTR` (negative = synthetic lower); subgroup gap = `Real − Synth` (positive = synthetic lower).

---

## 5. High-Impact UI Polish Ideas (Ready to Tackle!)
1. **Tablet / Mobile Nav (`768px`):** Currently the top horizontal nav bar clips the rightmost item (`Predictive Performance`). Make it wrap or scroll with a clean menu toggle.
2. **Dashboard / Upload Wizard:** Streamline drag-and-drop CSV upload, schema mismatch prompts, and loading progress states.
3. **Chart Readability & Accessibility:** Improve color contrast, axis labels, keyboard focus rings, ARIA attributes, and empty-state guidance.
4. **Audit History & Report Download UX:** Add clean search/filter on past sessions and one-click JSON/PDF export feedback.

---

## 6. How to Save, Test & Submit Your Work

```powershell
# Quick JS syntax check before committing
node --check static/js/api.js
node --check static/js/app.js

# Optional: verify Python backend tests still pass offline
.\.venv\Scripts\python.exe -m pytest -k "not huggingface_discovery" -q -rs

# Commit ONLY your reviewed files (avoid blind `git add .`)
git status
git add templates/index.html static/css/ static/js/
git commit -m "ui: describe your visual or UX improvement"
git push origin ui-redesign
```

Then open a **Pull Request** from `ui-redesign` → `main` on GitHub so both workstreams can be reviewed and merged safely!

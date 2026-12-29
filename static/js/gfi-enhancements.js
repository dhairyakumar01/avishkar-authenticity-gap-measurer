/**
 * Avishkar — Module 1: Global Statistical Fidelity (Dataset-Level Executive Overview)
 * Strictly derives every count, chart, and finding from /api/global-fidelity/summary.
 * - No exhaustive column-by-column or pair-by-pair tables on the default page.
 * - No W_norm / TVD jargon as primary labels.
 * - No chessboard heatmaps.
 * - No fabricated scores, percentages, or findings.
 * - Fits cleanly as a concise dataset-level summary (~15–30 second scan).
 */

import { API } from "./api.js";
import { State } from "./state.js";

let _currentReport = null;
let _currentSessionId = "benchmark";
let _distDonut = null;
let _inlineVarChart = null;
let _relDonut = null;
let _modalChart = null;
let _lastScrollY = 0;

function esc(val) {
  if (val === null || val === undefined) return "";
  return String(val)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function numFmt(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  return Number(v).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function firstSentence(text) {
  if (!text) return "";
  const s = String(text).trim();
  const m = s.match(/^(.+?[.!?])(\s|$)/);
  return m ? m[1] : s;
}

function stripTech(text) {
  if (!text) return "";
  return String(text)
    .replace(/\s*\((?:TVD|W_norm|W₁|W1|Spearman|Cramér's V|signed shift)[^)]*\)/gi, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

function getAllVariables(report) {
  const rows = [];
  (report.numerical_metrics || []).forEach((m) => {
    const wn = typeof m.normalized_wasserstein_distance === "number" ? m.normalized_wasserstein_distance : null;
    rows.push({
      name: m.column,
      kind: "numerical",
      kindLabel: "Numeric",
      dist: wn,
      severity: String(m.severity || "Low").toLowerCase(),
      note: stripTech(m.interpretation || "Average or spread differs."),
      techLabel: wn !== null ? `Normalized Wasserstein = ${wn.toFixed(4)}` : "—",
    });
  });
  (report.categorical_metrics || []).forEach((m) => {
    const tvd = typeof m.tvd === "number" ? m.tvd : null;
    rows.push({
      name: m.column,
      kind: "categorical",
      kindLabel: "Category",
      dist: tvd,
      severity: String(m.severity || "Low").toLowerCase(),
      note: stripTech(m.interpretation || "Category mix differs."),
      techLabel: tvd !== null ? `Total Variation Distance = ${tvd.toFixed(4)}` : "—",
    });
  });
  rows.sort((a, b) => (b.dist ?? -1) - (a.dist ?? -1));
  return rows;
}

function uniqueTopRelationships(rels) {
  // Deduplicate pairs computed with multiple correlation metrics (e.g. Pearson + Spearman),
  // keeping the largest shift per unique variable pair for clear dataset-level summary.
  const map = new Map();
  (rels || []).forEach((r) => {
    const key = [r.column1, r.column2].sort().join("__");
    const prev = map.get(key);
    if (!prev || (Number(r.absolute_difference) || 0) > (Number(prev.absolute_difference) || 0)) {
      map.set(key, r);
    }
  });
  return Array.from(map.values()).sort((a, b) => (Number(b.absolute_difference) || 0) - (Number(a.absolute_difference) || 0));
}

function sevBucket(sev) {
  if (sev === "large" || sev === "high" || sev === "severe" || sev === "critical") return "large";
  if (sev === "moderate" || sev === "medium" || sev === "warning") return "moderate";
  return "low";
}

function relBucket(status) {
  const s = String(status || "").toLowerCase();
  if (s === "shifted") return "shifted";
  if (s === "slight shift") return "slight";
  return "preserved";
}

function drawDonut(canvasId, prevChart, values, colors, labels) {
  if (prevChart) prevChart.destroy();
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof window.Chart === "undefined") return null;
  const total = values.reduce((a, b) => a + b, 0);
  return new window.Chart(canvas.getContext("2d"), {
    type: "doughnut",
    data: {
      labels,
      datasets: [{
        data: total > 0 ? values : [1],
        backgroundColor: total > 0 ? colors : ["#e5e1d7"],
        borderWidth: 2,
        borderColor: "#fdfcfa",
        hoverOffset: 3,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "71%",
      animation: { duration: 220 },
      plugins: {
        legend: { display: false },
        tooltip: {
          enabled: total > 0,
          callbacks: {
            label(ctx) {
              const v = ctx.parsed;
              const pct = total > 0 ? Math.round((v / total) * 100) : 0;
              return `${ctx.label}: ${v} (${pct}%)`;
            },
          },
        },
      },
    },
  });
}

function renderOverallCard(report, vars, rels) {
  const gfi = report.global_fidelity_index || {};
  const crit = gfi.critical_defects || report.critical_defects || {};
  const score = typeof gfi.score === "number" && Number.isFinite(gfi.score) ? gfi.score : null;
  const hasCritical = Boolean(crit.has_critical_defects);

  const scoreEl = document.getElementById("gfiRdScore");
  const ringEl = document.getElementById("gfiRdRingFill");
  const badgeEl = document.getElementById("gfiRdOverallBadge");
  const varsEl = document.getElementById("gfiRdStatVars");
  const distEl = document.getElementById("gfiRdStatDist");
  const relEl = document.getElementById("gfiRdStatRel");

  const circumference = 2 * Math.PI * 47;
  if (ringEl) {
    ringEl.setAttribute("stroke-dasharray", String(circumference));
    const offset = score !== null ? circumference * (1 - Math.max(0, Math.min(100, score)) / 100) : circumference;
    ringEl.setAttribute("stroke-dashoffset", String(offset));
    ringEl.classList.toggle("warn", hasCritical);
  }
  if (scoreEl) scoreEl.textContent = score !== null ? score.toFixed(1) : "—";

  if (badgeEl) {
    if (score === null) {
      badgeEl.className = "gfi-rd-overall-badge warn";
      badgeEl.textContent = "Not computed";
    } else if (hasCritical) {
      badgeEl.className = "gfi-rd-overall-badge warn";
      badgeEl.textContent = "Review Recommended";
    } else if (score >= 85) {
      badgeEl.className = "gfi-rd-overall-badge";
      badgeEl.textContent = "Strong Similarity";
    } else if (score >= 70) {
      badgeEl.className = "gfi-rd-overall-badge";
      badgeEl.textContent = "Good Similarity";
    } else {
      badgeEl.className = "gfi-rd-overall-badge warn";
      badgeEl.textContent = "Needs Attention";
    }
  }

  const flaggedVars = vars.filter((v) => sevBucket(v.severity) === "large").length;
  const shiftedRels = rels.filter((r) => relBucket(r.status) === "shifted").length;
  if (varsEl) varsEl.textContent = vars.length > 0 ? String(vars.length) : "—";
  if (distEl) distEl.textContent = vars.length > 0 ? (flaggedVars > 0 ? `${flaggedVars} flagged` : "Close match") : "—";
  if (relEl) relEl.textContent = rels.length > 0 ? (shiftedRels > 0 ? `${shiftedRels} changed` : "Preserved") : "—";
}

function renderDistributionOverview(report, vars) {
  const close = vars.filter((v) => sevBucket(v.severity) === "low").length;
  const minor = vars.filter((v) => sevBucket(v.severity) === "moderate").length;
  const large = vars.filter((v) => sevBucket(v.severity) === "large").length;

  const totalEl = document.getElementById("gfiDistDonutTotal");
  if (totalEl) totalEl.textContent = String(vars.length);

  const subEl = document.getElementById("gfiExecDistSub");
  if (subEl) {
    subEl.textContent = large > 0
      ? `${close} of ${vars.length} closely matched · ${large} need attention`
      : `${close} of ${vars.length} closely matched across the dataset`;
  }

  _distDonut = drawDonut(
    "gfiDistDonutCanvas",
    _distDonut,
    [close, minor, large],
    ["#146a3f", "#d4912a", "#b42318"],
    ["Close Match", "Minor Difference", "Needs Attention"]
  );

  const legend = document.getElementById("gfiDistLegend");
  if (legend) {
    legend.innerHTML = [
      { label: "Close Match", count: close, color: "#146a3f" },
      { label: "Minor Difference", count: minor, color: "#d4912a" },
      { label: "Needs Attention", count: large, color: "#b42318" },
    ].map((x) => `
      <div class="gfi-dl-row">
        <span class="gfi-dl-left"><span class="gfi-dl-dot" style="background:${x.color};"></span>${esc(x.label)}</span>
        <span class="gfi-dl-val">${x.count}</span>
      </div>
    `).join("");
  }

  // Show ONLY top 3 largest shifts (not an exhaustive column table)
  const barsHost = document.getElementById("gfiTopVarsBars");
  const head = document.getElementById("gfiTopVarsHead");
  if (barsHost) {
    const notable = vars.filter((v) => sevBucket(v.severity) !== "low").slice(0, 3);
    const items = notable.length > 0 ? notable : vars.slice(0, 3);
    if (head) head.textContent = notable.length > 0 ? "Largest column differences" : "Top assessed columns";
    if (items.length === 0) {
      barsHost.innerHTML = `<div style="font-size:0.8rem; color:#6b7c73;">No variable metrics available.</div>`;
    } else {
      const maxD = Math.max(0.25, ...items.map((x) => x.dist ?? 0));
      barsHost.innerHTML = items.map((v) => {
        const b = sevBucket(v.severity);
        const cls = b === "large" ? "high" : (b === "moderate" ? "warn" : "ok");
        const w = Math.max(8, Math.round(((v.dist ?? 0) / maxD) * 100));
        const tag = b === "large" ? "High shift" : (b === "moderate" ? "Moderate" : "Close");
        return `
          <div class="gfi-mini-row">
            <span class="gfi-mini-name">${esc(v.name)}</span>
            <div class="gfi-mini-track"><div class="gfi-mini-fill ${cls}" style="width:${w}%;"></div></div>
            <span class="gfi-mini-note">${esc(tag)}</span>
          </div>
        `;
      }).join("");
    }
  }
  renderDistributionInlineGraph(report, vars);
}

function renderDistributionInlineGraph(report, vars) {
  const fdMap = report.feature_distributions || {};
  const selectEl = document.getElementById("gfiInlineVarPick");
  const noteEl = document.getElementById("gfiInlineVarNote");
  const wrap = document.getElementById("gfiInlineDistWrap");
  if (!wrap || !selectEl) return;

  const names = vars.map((v) => v.name).filter((n) => fdMap[n]);
  if (names.length === 0) {
    wrap.style.display = "none";
    return;
  }
  wrap.style.display = "";

  const prev = selectEl.value;
  selectEl.innerHTML = names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
  const chosen = names.includes(prev) ? prev : names[0];
  selectEl.value = chosen;

  const drawChosen = (vn) => {
    const f = fdMap[vn];
    if (!f) return;
    if (_inlineVarChart) _inlineVarChart.destroy();
    _inlineVarChart = drawVarHistogram(document.getElementById("gfiInlineVarCanvas"), f);
    if (noteEl) noteEl.textContent = stripTech(f.interpretation || "");
  };

  drawChosen(chosen);
  if (!selectEl.dataset.boundInlineVar) {
    selectEl.dataset.boundInlineVar = "1";
    selectEl.addEventListener("change", (e) => drawChosen(e.target.value));
  }
}

function renderRelationshipOverview(rels) {
  const preserved = rels.filter((r) => relBucket(r.status) === "preserved").length;
  const slight = rels.filter((r) => relBucket(r.status) === "slight").length;
  const shifted = rels.filter((r) => relBucket(r.status) === "shifted").length;

  const totalEl = document.getElementById("gfiRelDonutTotal");
  if (totalEl) totalEl.textContent = String(rels.length);

  const subEl = document.getElementById("gfiExecRelSub");
  if (subEl) {
    subEl.textContent = shifted > 0
      ? `${preserved} preserved · ${shifted} significantly changed`
      : `${preserved} of ${rels.length} relationships preserved`;
  }

  _relDonut = drawDonut(
    "gfiRelDonutCanvas",
    _relDonut,
    [preserved, slight, shifted],
    ["#146a3f", "#d4912a", "#b42318"],
    ["Preserved", "Minor Difference", "Significant Difference"]
  );

  const legend = document.getElementById("gfiRelLegend");
  if (legend) {
    legend.innerHTML = [
      { label: "Preserved", count: preserved, color: "#146a3f" },
      { label: "Minor Difference", count: slight, color: "#d4912a" },
      { label: "Significant Difference", count: shifted, color: "#b42318" },
    ].map((x) => `
      <div class="gfi-dl-row">
        <span class="gfi-dl-left"><span class="gfi-dl-dot" style="background:${x.color};"></span>${esc(x.label)}</span>
        <span class="gfi-dl-val">${x.count}</span>
      </div>
    `).join("");
  }

  // Show ONLY top 3 unique differing pairs (no 87-row table!)
  const barsHost = document.getElementById("gfiTopRelsBars");
  const head = document.getElementById("gfiTopRelsHead");
  if (barsHost) {
    const topUnique = uniqueTopRelationships(rels).slice(0, 3);
    if (head) head.textContent = shifted > 0 ? "Largest relationship shifts" : "Most changed variable pairs";
    if (topUnique.length === 0) {
      barsHost.innerHTML = `<div style="font-size:0.8rem; color:#6b7c73;">No relationship data available.</div>`;
    } else {
      barsHost.innerHTML = topUnique.map((r) => {
        const b = relBucket(r.status);
        const cls = b === "shifted" ? "high" : (b === "slight" ? "warn" : "ok");
        const absD = Number(r.absolute_difference) || 0;
        const w = Math.max(8, Math.min(100, Math.round((absD / 0.5) * 100)));
        const magDelta = Math.abs(Number(r.synthetic_value) || 0) - Math.abs(Number(r.real_value) || 0);
        const dir = magDelta < -0.005 ? "Weaker" : (magDelta > 0.005 ? "Stronger" : "Shifted");
        const note = b === "preserved" ? "Matched" : `${dir} (${absD.toFixed(2)})`;
        return `
          <div class="gfi-mini-row">
            <span class="gfi-mini-name">${esc(r.feature_pair || `${r.column1} ↔ ${r.column2}`)}</span>
            <div class="gfi-mini-track"><div class="gfi-mini-fill ${cls}" style="width:${w}%;"></div></div>
            <span class="gfi-mini-note">${esc(note)}</span>
          </div>
        `;
      }).join("");
    }
  }
}

function renderFocusFindings(report, vars, rels) {
  const host = document.getElementById("gfiExecFindingsList");
  if (!host) return;
  const items = [];

  const largeVars = vars.filter((v) => sevBucket(v.severity) === "large");
  if (largeVars.length > 0) {
    items.push({
      cls: "high",
      title: `${largeVars.length} column${largeVars.length === 1 ? "" : "s"} differ noticeably from real data`,
      desc: `Start with: ${largeVars.slice(0, 4).map((v) => v.name).join(", ")}.`,
    });
  } else {
    items.push({
      cls: "",
      title: "Individual column distributions match closely",
      desc: `No major single-column shifts detected across ${vars.length} variables.`,
    });
  }

  const allShiftedRels = rels.filter((r) => relBucket(r.status) === "shifted");
  const topDiffRels = uniqueTopRelationships(rels).filter((r) => relBucket(r.status) === "shifted");
  if (allShiftedRels.length > 0) {
    const weaker = allShiftedRels.filter((r) => (Math.abs(Number(r.synthetic_value) || 0) - Math.abs(Number(r.real_value) || 0)) < 0).length;
    const stronger = allShiftedRels.length - weaker;
    const dirSummary = weaker > 0 && stronger > 0
      ? `${weaker} weaker, ${stronger} stronger in synthetic data`
      : (weaker > 0 ? "weaker in synthetic data" : "stronger in synthetic data");
    items.push({
      cls: "warn",
      title: `${allShiftedRels.length} variable links changed significantly (${dirSummary})`,
      desc: `Largest shifts: ${topDiffRels.slice(0, 3).map((r) => r.feature_pair || `${r.column1} ↔ ${r.column2}`).join(", ")}.`,
    });
  } else if (rels.length > 0) {
    items.push({
      cls: "",
      title: "Variable relationships are largely preserved",
      desc: `No major pairwise association shifts across ${rels.length} comparisons.`,
    });
  }

  const maxMiss = report.max_missing_rate_diff;
  if (typeof maxMiss === "number" && maxMiss >= 0.05) {
    items.push({
      cls: "warn",
      title: "Missing-value rates shifted",
      desc: `Up to ${(maxMiss * 100).toFixed(1)}% difference in missing data (excluded from headline score).`,
    });
  }

  const integ = report.data_integrity || {};
  const viol = Number(integ.with_violations || 0);
  const totalRules = Number(integ.total_rules || 0);
  if (totalRules > 0 && viol > 0) {
    items.push({
      cls: "high",
      title: `${viol} data validity rule${viol === 1 ? "" : "s"} need review`,
      desc: "See the Data Checks panel for the exact affected rule and record counts.",
    });
  } else if (totalRules > 0) {
    items.push({
      cls: "",
      title: `All ${totalRules} domain validity rules passed`,
      desc: "No out-of-range or invalid synthetic records flagged.",
    });
  }

  host.innerHTML = items.map((it) => `
    <div class="gfi-focus-item ${it.cls}">
      <div>
        <div class="gfi-focus-title">${esc(it.title)}</div>
        <div class="gfi-focus-desc">${esc(it.desc)}</div>
      </div>
    </div>
  `).join("");
}

function renderPassedRuleChips(report) {
  const chipHost = document.getElementById("gfiPassedRulesChips");
  if (!chipHost) return;
  const rules = Array.isArray(report.data_integrity?.rules) ? report.data_integrity.rules : [];
  const passed = rules.filter((r) => r.status === "Passed");
  if (passed.length === 0) {
    chipHost.innerHTML = "";
    return;
  }
  chipHost.innerHTML = passed.map((r) => `<span class="gfi-rule-chip">&#10003; ${esc(r.rule || "Passed check")}</span>`).join("");
}

// =============================================================================
// Minimal, Helpful Modals (Overall, Distribution Summary, Relationship Summary)
// =============================================================================
function showModalShell(title, sub) {
  const backdrop = document.getElementById("gfiDetailModal");
  const titleEl = document.getElementById("gfiDetailModalTitle");
  const subEl = document.getElementById("gfiDetailModalSub");
  const bodyEl = document.getElementById("gfiDetailModalBody");
  if (!backdrop || !titleEl || !subEl || !bodyEl) return null;
  _lastScrollY = window.scrollY;
  if (_modalChart) { _modalChart.destroy(); _modalChart = null; }
  titleEl.textContent = title;
  subEl.textContent = sub;
  backdrop.classList.remove("hidden");
  document.body.style.overflow = "hidden";
  return bodyEl;
}

function closeGfiDetailModal() {
  const backdrop = document.getElementById("gfiDetailModal");
  if (!backdrop) return;
  backdrop.classList.add("hidden");
  document.body.style.overflow = "";
  if (_modalChart) { _modalChart.destroy(); _modalChart = null; }
  window.scrollTo({ top: _lastScrollY });
}

function drawVarHistogram(canvasEl, featData) {
  if (!canvasEl || !featData || !featData.chart_data || typeof window.Chart === "undefined") return null;
  const cd = featData.chart_data;
  const isNum = featData.type === "numerical";
  const labels = isNum
    ? (cd.bin_centers || []).map((v) => Number(v).toFixed(Math.abs(v) < 10 ? 1 : 0))
    : (cd.categories || []).map((c) => String(c));
  const realVals = isNum ? (cd.real_density || []) : (cd.real_proportions || []);
  const synthVals = isNum ? (cd.synthetic_density || []) : (cd.synthetic_proportions || []);

  return new window.Chart(canvasEl.getContext("2d"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        { label: "Real Dataset", data: realVals, backgroundColor: "rgba(20, 106, 63, 0.56)", borderColor: "#0e4a30", borderWidth: 1, borderRadius: 3 },
        { label: "Synthetic Dataset", data: synthVals, backgroundColor: "rgba(217, 130, 43, 0.52)", borderColor: "#a45e13", borderWidth: 1, borderRadius: 3 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 0 },
      plugins: { legend: { position: "top", labels: { usePointStyle: true, font: { size: 12 } } } },
      scales: {
        x: { grid: { display: false }, ticks: { autoSkip: true, maxTicksLimit: 12 } },
        y: { beginAtZero: true, ticks: { callback: (v) => `${Math.round(v * 100)}%` } },
      },
    },
  });
}

function openGfiDetailModal(kind) {
  if (!_currentReport) return;
  const r = _currentReport;
  const vars = getAllVariables(r);
  const rels = Array.isArray(r.feature_relationships) ? r.feature_relationships : [];

  if (kind === "overall") {
    const gfi = r.global_fidelity_index || {};
    const scoreTxt = typeof gfi.score === "number" ? `${gfi.score.toFixed(1)} / 100` : "Not computed";
    const bodyEl = showModalShell(
      "Overall Statistical Fidelity",
      "What is compared and where deductions from 100 come from"
    );
    if (!bodyEl) return;
    bodyEl.innerHTML = `
      <div class="gfi-pin-grid">
        <div class="gfi-pin-box"><div class="gfi-pin-label">Headline Score</div><div class="gfi-pin-value" style="font-size:1.25rem;">${esc(scoreTxt)}</div></div>
        <div class="gfi-pin-box"><div class="gfi-pin-label">What It Means</div><div class="gfi-pin-value" style="font-weight:500;">Average similarity across distributions &amp; links — <strong>not</strong> % authenticity.</div></div>
      </div>
      <div class="gfi-modal-chart-wrap" style="height:220px;"><canvas id="gfiModalCanvas"></canvas></div>
    `;
    const cv = document.getElementById("gfiModalCanvas");
    if (cv && typeof window.Chart !== "undefined") {
      _modalChart = new window.Chart(cv.getContext("2d"), {
        type: "bar",
        data: {
          labels: ["Numeric Columns", "Category Columns", "Variable Links"],
          datasets: [{
            label: "Points deducted from 100",
            data: [gfi.w_norm_penalty ?? 0, gfi.tvd_penalty ?? 0, gfi.corr_err_penalty ?? 0],
            backgroundColor: ["#146a3f", "#0f766e", "#c57e1f"],
            borderRadius: 6,
          }],
        },
        options: {
          responsive: true, maintainAspectRatio: false, animation: { duration: 0 },
          plugins: { legend: { display: false }, title: { display: true, text: "Deductions from 100 (smaller = closer to real data)" } },
          scales: { y: { beginAtZero: true } },
        },
      });
    }
    return;
  }

  if (kind === "distribution") {
    const fdMap = r.feature_distributions || {};
    const close = vars.filter((v) => sevBucket(v.severity) === "low").length;
    const minor = vars.filter((v) => sevBucket(v.severity) === "moderate").length;
    const large = vars.filter((v) => sevBucket(v.severity) === "large").length;
    const notable = vars.filter((v) => sevBucket(v.severity) !== "low");
    const tableVars = notable.length > 0 ? notable : vars.slice(0, 6);

    const bodyEl = showModalShell(
      "Distribution Preservation — Focused Comparison",
      "Complementary real vs. synthetic summary across variables that differ most"
    );
    if (!bodyEl) return;

    const takeaway = large > 0
      ? `${close} of ${vars.length} variables match closely. Differences concentrate in ${large} flagged column${large === 1 ? "" : "s"} (${vars.filter((v) => sevBucket(v.severity) === "large").map((v) => v.name).join(", ")}) and ${minor} minor-difference column${minor === 1 ? "" : "s"}.`
      : `${close} of ${vars.length} variables match closely with no severe single-column shifts detected.`;

    const rowsHtml = tableVars.map((v) => {
      const f = fdMap[v.name] || {};
      const ds = f.detailed_stats || {};
      let realSummary = "—";
      let synSummary = "—";
      if (f.type === "numerical") {
        realSummary = `Avg ${numFmt(f.real_mean, 1)} (spread ${numFmt(ds.real_std, 1)})`;
        synSummary = `Avg ${numFmt(f.synthetic_mean, 1)} (spread ${numFmt(ds.synthetic_std, 1)})`;
      } else if (f.chart_data?.categories) {
        const cats = f.chart_data.categories;
        const rp = f.chart_data.real_proportions || [];
        const sp = f.chart_data.synthetic_proportions || [];
        const ri = rp.length ? rp.indexOf(Math.max(...rp)) : -1;
        const si = sp.length ? sp.indexOf(Math.max(...sp)) : -1;
        realSummary = ri >= 0 ? `Top: ${cats[ri]} (${(rp[ri] * 100).toFixed(0)}%)` : "—";
        synSummary = si >= 0 ? `Top: ${cats[si]} (${(sp[si] * 100).toFixed(0)}%)` : "—";
      }
      const b = sevBucket(v.severity);
      const pillCls = b === "large" ? "gfi-sev-large" : (b === "moderate" ? "gfi-sev-moderate" : "gfi-sev-low");
      const statusTxt = b === "large" ? "Needs Attention" : (b === "moderate" ? "Minor Difference" : "Close Match");
      return `
        <tr>
          <td><strong>${esc(v.name)}</strong><div style="font-size:0.72rem; color:#62746b;">${esc(v.kindLabel)}</div></td>
          <td style="font-size:0.8rem;">${esc(realSummary)}</td>
          <td style="font-size:0.8rem;">${esc(synSummary)}</td>
          <td><span class="gfi-sev-pill ${pillCls}">${esc(statusTxt)}</span></td>
        </tr>
      `;
    }).join("");

    bodyEl.innerHTML = `
      <div class="gfi-pin-box">
        <div class="gfi-pin-label">Key Takeaway</div>
        <div class="gfi-pin-value" style="font-weight:500;">${esc(takeaway)}</div>
      </div>
      <div class="gfi-modal-table-wrap">
        <table class="gfi-rd-stats-table">
          <thead>
            <tr>
              <th>Variable</th>
              <th>Real Dataset</th>
              <th>Synthetic Dataset</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
      <div class="gfi-pin-box" style="background:#f8f6f1;">
        <div class="gfi-pin-label">What This Means</div>
        <div class="gfi-pin-value" style="font-weight:500;">Use the distribution graph on the main page to inspect any individual variable's shape directly; focus tuning on columns marked <strong>Needs Attention</strong> first.</div>
      </div>
    `;
    return;
  }

  if (kind === "relationships") {
    const uniqueRels = uniqueTopRelationships(rels);
    const shifted = rels.filter((x) => relBucket(x.status) === "shifted");
    const weaker = shifted.filter((x) => (Math.abs(Number(x.synthetic_value) || 0) - Math.abs(Number(x.real_value) || 0)) < 0).length;
    const stronger = shifted.length - weaker;
    const bodyEl = showModalShell(
      "Relationship Preservation Details",
      "Strongest real vs. synthetic association changes"
    );
    if (!bodyEl) return;
    bodyEl.innerHTML = `
      <div class="gfi-pin-box">
        <div class="gfi-pin-label">Dataset Finding</div>
        <div class="gfi-pin-value" style="font-weight:500;">${shifted.length > 0
          ? `${shifted.length} of ${rels.length} links changed significantly (${weaker} weaker, ${stronger} stronger in synthetic data).`
          : `All ${rels.length} measured relationships are broadly preserved.`}</div>
      </div>
      <div class="gfi-modal-table-wrap">
        <table class="gfi-rd-stats-table">
          <thead><tr><th>Top Changed Pairs</th><th style="text-align:right;">Real</th><th style="text-align:right;">Synthetic</th><th style="text-align:right;">Direction</th></tr></thead>
          <tbody>
            ${uniqueRels.slice(0, 8).map((x) => {
              const absD = Number(x.absolute_difference) || 0;
              const magDelta = Math.abs(Number(x.synthetic_value) || 0) - Math.abs(Number(x.real_value) || 0);
              const dir = relBucket(x.status) === "preserved" ? "Matched" : (magDelta < -0.005 ? `Weaker (−${absD.toFixed(2)})` : (magDelta > 0.005 ? `Stronger (+${absD.toFixed(2)})` : `Shifted (${absD.toFixed(2)})`));
              return `<tr><td><strong>${esc(x.feature_pair || `${x.column1} ↔ ${x.column2}`)}</strong></td><td style="text-align:right;">${numFmt(x.real_value, 2)}</td><td style="text-align:right;">${numFmt(x.synthetic_value, 2)}</td><td style="text-align:right;">${esc(dir)}</td></tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    `;
  }
}

export async function refreshGfiRedesign(sessionId = "benchmark") {
  _currentSessionId = sessionId || State.activeSessionId || "benchmark";
  try {
    const report = await API.getGlobalFidelitySummary(_currentSessionId);
    if (!report || typeof report !== "object") return;
    _currentReport = report;

    const dsSel = document.getElementById("gfiRdDatasetSelect");
    if (dsSel && Array.isArray(State.sessions) && State.sessions.length > 0) {
      dsSel.innerHTML = State.sessions.map((s) => {
        const sid = s.id || s.session_id;
        return `<option value="${esc(sid)}" ${sid === _currentSessionId ? "selected" : ""}>${esc(s.name || sid)}</option>`;
      }).join("");
    }

    const vars = getAllVariables(report);
    const rels = Array.isArray(report.feature_relationships) ? report.feature_relationships : [];
    renderOverallCard(report, vars, rels);
    renderDistributionOverview(report, vars);
    renderRelationshipOverview(rels);
    renderFocusFindings(report, vars, rels);
    renderPassedRuleChips(report);
  } catch (err) {
    console.warn("Could not refresh Global Fidelity overview:", err);
  }
}

export function initGfiRedesign() {
  document.getElementById("gfiRdBackOverview")?.addEventListener("click", () => {
    if (typeof window.goBackToResultsOverview === "function") {
      window.goBackToResultsOverview();
    } else {
      window.switchTab("new-audit");
      window.goToWorkflowScreen(5);
      window.refreshResultsOverview?.(State.activeSessionId || _currentSessionId || "benchmark");
    }
  });

  document.querySelectorAll("[data-gfi-open-modal]").forEach((btn) => {
    btn.addEventListener("click", () => openGfiDetailModal(btn.getAttribute("data-gfi-open-modal")));
  });

  document.getElementById("btnCloseGfiDetailModal")?.addEventListener("click", closeGfiDetailModal);
  document.getElementById("gfiDetailModal")?.addEventListener("click", (e) => {
    if (e.target.id === "gfiDetailModal") closeGfiDetailModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !document.getElementById("gfiDetailModal")?.classList.contains("hidden")) {
      closeGfiDetailModal();
    }
  });

  const dsSelect = document.getElementById("gfiRdDatasetSelect");
  dsSelect?.addEventListener("change", (e) => {
    window.switchActiveAuditSession?.(e.target.value);
    refreshGfiRedesign(e.target.value);
  });

  window.refreshGfiRedesign = refreshGfiRedesign;
  window.openGfiDetailModal = openGfiDetailModal;
}

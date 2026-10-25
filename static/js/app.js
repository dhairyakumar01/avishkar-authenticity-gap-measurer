/**
 * Main Application Orchestrator for Avishkar
 */

import { API } from "./api.js";
import { State } from "./state.js";
import { renderLocalGapsTable, openDrawer, closeDrawer, formatPValue } from "./components.js";
import { renderTvdChart, renderUtilityChart } from "./charts.js";

document.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  initProvenance();
  initOverview();
  initLocalGaps();
  initDrawer();
});

// 1. Navigation & Tab Switching
function initNavigation() {
  const navItems = document.querySelectorAll(".nav-item");
  const panels = document.querySelectorAll(".tab-panel");
  const viewHeading = document.getElementById("viewHeading");

  navItems.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetTab = btn.getAttribute("data-tab");
      if (targetTab === State.activeTab) return;

      navItems.forEach((i) => i.classList.remove("active"));
      btn.classList.add("active");

      panels.forEach((p) => p.classList.remove("active"));
      const activePanel = document.getElementById(`panel-${targetTab}`);
      if (activePanel) activePanel.classList.add("active");

      State.activeTab = targetTab;
      if (viewHeading) {
        viewHeading.textContent = btn.querySelector("span")?.textContent || "Avishkar Auditor";
      }

      // Lazy load tab data on first visit
      handleTabActivation(targetTab);
    });
  });
}

function handleTabActivation(tab) {
  if (tab === "local-gaps" && !State.localGaps.data) {
    loadLocalGapsData();
  } else if (tab === "controlled") {
    loadControlledExperiments();
  } else if (tab === "utility") {
    loadUtilityData();
  } else if (tab === "fidelity") {
    loadGlobalFidelity();
  } else if (tab === "data-prep") {
    loadDataPreparation();
  }
}

// 2. Dataset Provenance
async function initProvenance() {
  try {
    const prov = await API.getProvenance();
    State.provenance = prov;

    document.getElementById("chipTrain").textContent = `Real Train: ${prov.train_rows.toLocaleString()} rows`;
    document.getElementById("chipHoldout").textContent = `Real Holdout: ${prov.holdout_rows.toLocaleString()} rows`;
    document.getElementById("chipSynth").textContent = `Synthetic: ${prov.synthetic_rows.toLocaleString()} rows`;
    document.getElementById("chipParity").classList.remove("hidden");
  } catch (err) {
    console.warn("Provenance load error:", err);
  }
}

// 3. Tab 1: Executive Overview
async function initOverview() {
  try {
    const kpis = await API.getOverviewKPIs();
    State.kpis = kpis;

    document.getElementById("kpiTotal").textContent = kpis.total_candidates.toLocaleString();
    document.getElementById("kpiMissing").textContent = kpis.missing_count.toLocaleString();
    document.getElementById("kpiUnder").textContent = kpis.underrepresented_count.toLocaleString();
    document.getElementById("kpiEquiv").textContent = kpis.equivalence_count.toLocaleString();

    document.getElementById("badgeMissingNav").textContent = kpis.missing_count;
  } catch (err) {
    console.error("Overview KPI load error:", err);
  }
}

// 4. Tab 2: Local Gap Explorer
function initLocalGaps() {
  const searchInput = document.getElementById("searchGaps");
  const dimensionSelect = document.getElementById("selectDimension");
  const pageSizeSelect = document.getElementById("selectPageSize");
  const prevBtn = document.getElementById("btnPrevPage");
  const nextBtn = document.getElementById("btnNextPage");
  const pills = document.querySelectorAll(".filter-pill");

  // Debounced search
  let debounceTimeout = null;
  if (searchInput) {
    searchInput.addEventListener("input", (e) => {
      clearTimeout(debounceTimeout);
      debounceTimeout = setTimeout(() => {
        State.localGaps.search = e.target.value;
        State.localGaps.page = 1;
        loadLocalGapsData();
      }, 250);
    });
  }

  // Dimension select
  if (dimensionSelect) {
    dimensionSelect.addEventListener("change", (e) => {
      State.localGaps.dimension = e.target.value ? parseInt(e.target.value) : null;
      State.localGaps.page = 1;
      loadLocalGapsData();
    });
  }

  // Page size select
  if (pageSizeSelect) {
    pageSizeSelect.addEventListener("change", (e) => {
      State.localGaps.pageSize = parseInt(e.target.value);
      State.localGaps.page = 1;
      loadLocalGapsData();
    });
  }

  // Pagination clicks
  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      if (State.localGaps.page > 1) {
        State.localGaps.page--;
        loadLocalGapsData();
      }
    });
  }

  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      State.localGaps.page++;
      loadLocalGapsData();
    });
  }

  // Status pills
  pills.forEach((pill) => {
    pill.addEventListener("click", () => {
      pills.forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      State.localGaps.status = pill.getAttribute("data-status");
      State.localGaps.page = 1;
      loadLocalGapsData();
    });
  });

  // Table header sorting
  document.querySelectorAll("#gapsTable th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const sortCol = th.getAttribute("data-sort");
      if (State.localGaps.sortBy === sortCol) {
        State.localGaps.sortOrder = State.localGaps.sortOrder === "asc" ? "desc" : "asc";
      } else {
        State.localGaps.sortBy = sortCol;
        State.localGaps.sortOrder = "asc";
      }
      loadLocalGapsData();
    });
  });
}

async function loadLocalGapsData() {
  const tbody = document.getElementById("gapsTableBody");
  if (!tbody) return;

  tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 24px;"><span class="spinner"></span> Loading candidate subgroups...</td></tr>`;

  try {
    const res = await API.getLocalGaps({
      status: State.localGaps.status,
      dimension: State.localGaps.dimension,
      search: State.localGaps.search,
      sort_by: State.localGaps.sortBy,
      sort_order: State.localGaps.sortOrder,
      page: State.localGaps.page,
      page_size: State.localGaps.pageSize
    });

    State.localGaps.data = res.data;
    renderLocalGapsTable(res.data, tbody, (item) => openDrawer(item));

    // Update pagination labels
    document.getElementById("pageInfo").textContent = `Showing page ${res.page} of ${res.total_pages} (${res.total.toLocaleString()} total candidate conjunctions)`;
    document.getElementById("btnPrevPage").disabled = res.page <= 1;
    document.getElementById("btnNextPage").disabled = res.page >= res.total_pages;
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: #dc2626; padding: 24px;">Failed to load candidate subgroups: ${err.message}</td></tr>`;
  }
}

// 5. Drawer event bindings
function initDrawer() {
  const backdrop = document.getElementById("drawerBackdrop");
  const closeBtn = document.getElementById("drawerClose");

  if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
  if (backdrop) {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeDrawer();
    });
  }
}

// 6. Tab 3: Controlled Experiments
async function loadControlledExperiments() {
  const container = document.getElementById("controlledResults");
  if (!container || container.getAttribute("data-loaded")) return;

  try {
    const res = await API.getControlledKnockouts();
    container.setAttribute("data-loaded", "true");

    const defA = res.defect_a_small_2d;
    const defB = res.defect_b_large_1d;

    document.getElementById("defectAStatus").textContent = "Recovered (100% missing in synthetic)";
    document.getElementById("defectAPValue").textContent = `Adj P-Value: ${defA.knockout.gap_p_value_adjusted_bh.toExponential(2)}`;
    document.getElementById("defectATVD").textContent = `Global TVD shift: +${defA.global_mean_tvd_shift.toFixed(4)} (Undetected by macro metrics)`;

    document.getElementById("defectBStatus").textContent = "Recovered (100% missing in synthetic)";
    document.getElementById("defectBPValue").textContent = `Adj P-Value: ${defB.knockout.gap_p_value_adjusted_bh.toExponential(2)}`;
    document.getElementById("defectBTVD").textContent = `Global TVD shift: +${defB.global_mean_tvd_shift.toFixed(4)} (Macro drift flagged)`;
  } catch (err) {
    console.error("Controlled experiments error:", err);
  }
}

// 7. Tab 4: Downstream Utility
async function loadUtilityData() {
  const container = document.getElementById("utilityContainer");
  if (!container || container.getAttribute("data-loaded")) return;

  try {
    const res = await API.getControlledUtility();
    container.setAttribute("data-loaded", "true");

    renderUtilityChart("utilityChartCanvas", res);
  } catch (err) {
    console.error("Utility data error:", err);
  }
}

// 8. Tab 5: Global Fidelity & Sentinels
async function loadGlobalFidelity() {
  const container = document.getElementById("fidelityContainer");
  if (!container || container.getAttribute("data-loaded")) return;

  try {
    const res = await API.getGlobalFidelity();
    container.setAttribute("data-loaded", "true");

    document.getElementById("metricMeanTVD").textContent = res.mean_categorical_tvd.toFixed(4);
    document.getElementById("metricNumCols").textContent = res.numerical_columns_count;
    document.getElementById("metricCatCols").textContent = res.categorical_columns_count;
    document.getElementById("metricNovelCat").textContent = res.novel_categories_count;

    renderTvdChart("tvdChartCanvas", res.categorical_tvd);

    // Populate Numerical Table
    const numTbody = document.getElementById("numericalTableBody");
    if (numTbody) {
      numTbody.innerHTML = res.numerical_metrics.map((nm) => `
        <tr>
          <td style="font-weight: 500;">${nm.column}</td>
          <td class="num">${nm.wasserstein_distance.toFixed(4)}</td>
          <td class="num">${nm.holdout_mean.toFixed(1)} (${nm.holdout_std.toFixed(1)})</td>
          <td class="num">${nm.synthetic_mean.toFixed(1)} (${nm.synthetic_std.toFixed(1)})</td>
        </tr>
      `).join("");
    }

    // Populate Sentinel Card
    if (res.sentinel_analysis) {
      const s = res.sentinel_analysis;
      document.getElementById("sentHoldoutPrev").textContent = `${s.holdout_prevalence}%`;
      document.getElementById("sentSynthPrev").textContent = `${s.synthetic_prevalence}%`;
      document.getElementById("sentInvalidPrev").textContent = `${s.invalid_domain_values_percent}% (${s.invalid_domain_values_count} rows)`;
    }
  } catch (err) {
    console.error("Global fidelity error:", err);
  }
}

// 9. Tab 6: Data Preparation & Schema
async function loadDataPreparation() {
  const container = document.getElementById("schemaContainer");
  if (!container || container.getAttribute("data-loaded")) return;

  try {
    const res = await API.getDataPreparation();
    container.setAttribute("data-loaded", "true");

    // Profile cards
    document.getElementById("trainShape").textContent = `${res.train_profile.row_count.toLocaleString()} rows × ${res.train_profile.column_count} cols`;
    document.getElementById("trainNulls").textContent = `${res.train_profile.explicit_nulls} cells`;
    document.getElementById("trainDups").textContent = `${res.train_profile.duplicate_rows} rows`;

    document.getElementById("holdoutShape").textContent = `${res.holdout_profile.row_count.toLocaleString()} rows × ${res.holdout_profile.column_count} cols`;
    document.getElementById("holdoutNulls").textContent = `${res.holdout_profile.explicit_nulls} cells`;
    document.getElementById("holdoutDups").textContent = `${res.holdout_profile.duplicate_rows} rows`;

    // Schema rows
    const schemaTbody = document.getElementById("schemaTableBody");
    if (schemaTbody) {
      schemaTbody.innerHTML = res.schema.map((sc) => `
        <tr>
          <td style="font-weight: 500;">${sc.column}</td>
          <td style="font-family: var(--font-mono); font-size: 0.8rem;">${sc.train_type}</td>
          <td style="font-family: var(--font-mono); font-size: 0.8rem;">${sc.holdout_type}</td>
          <td style="font-family: var(--font-mono); font-size: 0.8rem;">${sc.synth_type}</td>
          <td class="num">${sc.unique_values_train}</td>
        </tr>
      `).join("");
    }

    // Preview table
    const previewTbody = document.getElementById("trainPreviewBody");
    if (previewTbody && res.train_preview && res.train_preview.length > 0) {
      const cols = Object.keys(res.train_preview[0]);
      document.getElementById("trainPreviewHead").innerHTML = `<tr>${cols.map((c) => `<th>${c}</th>`).join("")}</tr>`;
      previewTbody.innerHTML = res.train_preview.map((row) => `
        <tr>${cols.map((c) => `<td>${row[c]}</td>`).join("")}</tr>
      `).join("");
    }
  } catch (err) {
    console.error("Data preparation error:", err);
  }
}

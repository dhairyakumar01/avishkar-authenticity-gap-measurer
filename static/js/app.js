/**
 * Main Application Orchestrator for Avishkar
 * Clean, sober 2-section architecture: New Audit Workspace & History
 * Features dynamic Hugging Face dataset discovery, robust session persistence,
 * and comprehensive scientific audit exploration.
 */

import { API } from "./api.js?v=20261229f";
import { State } from "./state.js";
import { renderLocalGapsTable, openDrawer, closeDrawer, formatPValue } from "./components.js";
import { initGfiRedesign, refreshGfiRedesign } from "./gfi-enhancements.js";
import {
  renderTvdChart,
  renderUtilityChart,
  renderGlobalFidelityDistChart,
  renderLrcGapByGroupChart,
  renderLrcShareDonutChart,
  renderLrcRealVsSynthBarChart,
  renderLrcCategoryDonutChart,
  renderLrcModalGroupCompareChart,
  renderLrcModalRankingChart,
  renderAgqCategoryBarChart,
  renderAgqTypesDonutChart,
  renderAgqDetailedViewChart,
  renderAgqModalDistributionChart,
} from "./charts.js";

export function formatNum(val, fallback = "0") {
  if (val === null || val === undefined || Number.isNaN(Number(val))) {
    return fallback;
  }
  return Number(val).toLocaleString();
}

export function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

document.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  // Sync upload limits dynamically from /api/health (single source of truth)
  fetch("/api/health")
    .then((r) => (r.ok ? r.json() : null))
    .then((cfg) => {
      if (!cfg) return;
      if (Number(cfg.max_upload_mb) > 0) State.maxUploadMb = Number(cfg.max_upload_mb);
      if (Number(cfg.max_total_upload_mb) > 0) State.maxTotalUploadMb = Number(cfg.max_total_upload_mb);
      syncUploadLimitHints();
    })
    .catch(() => {});
  initProvenance();
  initNewAuditWorkspace();
  initHistoryModule();
  initLocalGaps();
  initDrawer();
  initGlobalFidelity();
  initGfiRedesign();
  initLocalRealityCoverage();
  initAuthenticityGapQuantification();
  // Align default tab with panel-global-fidelity marked active in HTML when opening / without a hash
  if (!window.location.hash) {
    State.activeTab = "global-fidelity";
  }
  document.body.classList.toggle("gfi-active", State.activeTab === "global-fidelity");
  document.body.classList.toggle("agq-active", State.activeTab === "authenticity-gap");
  if (State.activeTab === "global-fidelity") {
    const initialSid = State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
    loadGlobalFidelityDashboard(initialSid);
    refreshGfiRedesign(initialSid);
  }
});

// =============================================================================
// 1. Primary Navigation (Exactly Two Sections: New Audit & History)
// =============================================================================
function initNavigation() {
  const navItems = document.querySelectorAll(".sidebar-nav .nav-item");

  navItems.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetTab = btn.getAttribute("data-tab");
      const action = btn.getAttribute("data-action");
      const modalKey = btn.getAttribute("data-modal");

      if (targetTab) {
        switchTab(targetTab);
      } else if (action === "view-results") {
        switchTab("new-audit");
        goToWorkflowScreen(5);
        refreshResultsOverview(State.activeSessionId || "benchmark");
      } else if (modalKey) {
        openInfoModal(modalKey);
      }
    });
  });

  // Wire shared Profile / Documentation / About modal close (button, backdrop, and Escape)
  const infoModal = document.getElementById("avInfoModal");
  document.getElementById("btnCloseAvInfoModal")?.addEventListener("click", () => infoModal?.classList.add("hidden"));
  infoModal?.addEventListener("click", (e) => {
    if (e.target === infoModal) infoModal.classList.add("hidden");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && infoModal && !infoModal.classList.contains("hidden")) {
      infoModal.classList.add("hidden");
    }
  });

  // Action buttons directing to New Audit
  const newAuditTriggers = ["btnBannerStartAudit", "btnEmptyStartAudit", "btnCustomAuditNew"];
  newAuditTriggers.forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", () => switchTab("new-audit"));
  });

  // Additional sidebar navigation targets (handled by data-tab attributes)

  // URL Hash Navigation Support
  function handleHash() {
    const hash = window.location.hash.replace("#", "").trim();
    if (hash) {
      const tabMap = {
        "global-fidelity": "global-fidelity",
        "fidelity": "global-fidelity",
        "local-coverage": "local-coverage",
        "coverage": "local-coverage",
        "authenticity-gap": "authenticity-gap",
        "auth-gap": "authenticity-gap",
        "gap": "authenticity-gap",
        "downstream-utility": "downstream-utility",
        "utility": "downstream-utility",
        "robustness": "robustness",
        "report": "robustness",
        "history": "history",
        "new-audit": "new-audit",
      };
      if (tabMap[hash]) {
        switchTab(tabMap[hash]);
      }
    }
  }

  window.addEventListener("hashchange", handleHash);
  if (window.location.hash) {
    handleHash();
  }
  syncSidebarModulesVisibility();
  document.documentElement.classList.remove("prepaint-workflow-steps-1-4");

  window.switchTab = switchTab;
  window.syncSidebarModulesVisibility = syncSidebarModulesVisibility;
  window.State = State;
  window.goToWorkflowScreen = goToWorkflowScreen;
  window.goBackToResultsOverview = () => {
    const sid = State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
    State.activeSessionId = sid;
    switchTab("new-audit");
    goToWorkflowScreen(5);
    refreshResultsOverview(sid);
  };

  window.switchActiveAuditSession = switchActiveAuditSession;
  window.API = API;
  window.renderInspectionResults = renderInspectionResults;
  window.renderValidationReport = renderValidationReport;
  window.refreshResultsOverview = refreshResultsOverview;
  window.loadDownstreamUtilityTab = loadDownstreamUtilityTab;
  window.loadRobustnessTab = loadRobustnessTab;
  window.downloadSessionPdf = downloadSessionPdf;
  window.syncDomainChips = syncDomainChips;
  window.applySelectedDomain = applySelectedDomain;
}

function openInfoModal(key) {
  const modal = document.getElementById("avInfoModal");
  const titleEl = document.getElementById("avInfoModalTitle");
  const subEl = document.getElementById("avInfoModalSubtitle");
  const bodyEl = document.getElementById("avInfoModalBody");
  if (!modal || !titleEl || !subEl || !bodyEl) return;

  if (key === "profile") {
    titleEl.textContent = "Workspace Profile";
    subEl.textContent = "Local session details (no user account authentication configured)";
    const activeDom = (State.workflow.domain === "Other / Custom" && State.workflow.customDomain)
      ? State.workflow.customDomain
      : (State.workflow.domain || "Not selected");
    const sessLabel = State.activeSessionId || "None (ready for new audit)";
    bodyEl.innerHTML = `
      <div class="s4-panel-box" style="display:flex; flex-direction:column; gap:10px; font-size:0.88rem;">
        <div><strong>Active Session:</strong> <code>${escapeHtml(sessLabel)}</code></div>
        <div><strong>Selected Domain:</strong> ${escapeHtml(activeDom)}</div>
        <div><strong>Workflow Step:</strong> Step ${Number(State.workflow.currentScreen || 1)} of 5</div>
        <div style="font-size:0.8rem; color:var(--av-ink-muted);">All dataset uploads and audit artifacts remain scoped to your active session inside this application instance.</div>
      </div>
    `;
  } else if (key === "documentation") {
    titleEl.textContent = "Documentation";
    subEl.textContent = "How Avishkar evaluates synthetic tabular datasets";
    bodyEl.innerHTML = `
      <div style="display:flex; flex-direction:column; gap:12px; font-size:0.87rem; line-height:1.5; color:var(--av-ink-soft);">
        <div class="s4-panel-box"><strong>1. Domain Selection</strong> — Classify the dataset context to anchor validation and public reference search.</div>
        <div class="s4-panel-box"><strong>2. Upload Datasets</strong> — Provide a real-world reference baseline (local upload or Hugging Face Hub) and your synthetic dataset (CSV, XLSX, XLS up to ${getMaxUploadMb()} MB per file, ${getMaxTotalUploadMb()} MB total).</div>
        <div class="s4-panel-box"><strong>3. Validate &amp; Harmonize</strong> — Confirm readability, schema alignment, missingness, duplicates, and any required column mappings or type conversions.</div>
        <div class="s4-panel-box"><strong>4. Run Analysis</strong> — Execute one comprehensive audit across Statistical Similarity, Missing Patterns, optional Predictive Performance, and Authenticity Gaps.</div>
        <div class="s4-panel-box"><strong>5. View Results</strong> — Explore module dashboards, interactive detail modals, and download structured JSON or PDF reports from the Audit Report module.</div>
      </div>
    `;
  } else if (key === "about") {
    titleEl.textContent = "About Avishkar";
    subEl.textContent = "Research-Grade • Evidence-Based Synthetic Data Auditing";
    bodyEl.innerHTML = `
      <div style="display:flex; flex-direction:column; gap:12px; font-size:0.88rem; line-height:1.55; color:var(--av-ink-soft);">
        <p style="margin:0;">Avishkar evaluates whether synthetic tabular datasets preserve the statistical structure, localized subgroup coverage, relationships, and practical predictive utility of real-world reference datasets.</p>
        <div class="s4-panel-box">
          <strong>Scientific Integrity Principles</strong>
          <ul style="margin:6px 0 0 18px; padding:0; display:flex; flex-direction:column; gap:4px;">
            <li>No fabricated compatibility scores or fallback metrics when values are unavailable.</li>
            <li>The Global Fidelity Index (GFI) is a similarity index on [0, 100], not a percentage of authenticity.</li>
            <li>Critical defects are surfaced separately and never hidden behind a composite score.</li>
            <li>Discovery/confirmation splits are applied whenever sample size permits.</li>
          </ul>
        </div>
      </div>
    `;
  }
  modal.classList.remove("hidden");
}

export function syncSidebarModulesVisibility() {
  const isWorkflowTab = State.activeTab === "new-audit";
  const currentStep = Number(State.workflow.currentScreen || 1);
  const onResults = (isWorkflowTab && currentStep >= 5 && (State.lastAuditOutcome === "completed" || State.lastAuditOutcome === "partial")) || !isWorkflowTab;

  const navNewAudit = document.getElementById("navItemNewAudit");
  const navViewResults = document.getElementById("navItemViewResults");
  if (navNewAudit && navViewResults) {
    if (isWorkflowTab && currentStep < 5) {
      navNewAudit.classList.add("active");
      navViewResults.classList.remove("active");
    } else if ((isWorkflowTab && currentStep >= 5) || (onResults && State.activeTab !== "history")) {
      navNewAudit.classList.remove("active");
      navViewResults.classList.add("active");
    }
  }
  document.body.classList.toggle("sidebar-modules-visible", onResults);
  document.body.classList.toggle("sidebar-modules-hidden", !onResults);
}

export function switchTab(targetTab) {
  const navItems = document.querySelectorAll(".sidebar-nav .nav-item");
  const panels = document.querySelectorAll(".tab-panel");
  const viewHeading = document.getElementById("viewHeading");

  navItems.forEach((i) => {
    if (i.getAttribute("data-tab") === targetTab) {
      i.classList.add("active");
    } else {
      i.classList.remove("active");
    }
  });

  panels.forEach((p) => p.classList.remove("active"));
  const activePanel = document.getElementById(`panel-${targetTab}`);
  if (activePanel) activePanel.classList.add("active");

  State.activeTab = targetTab;
  document.documentElement.classList.remove("prepaint-workflow-steps-1-4");
  document.body.classList.toggle("workflow-active", targetTab === "new-audit");
  document.body.classList.toggle("gfi-active", targetTab === "global-fidelity");
  document.body.classList.toggle("agq-active", targetTab === "authenticity-gap");
  syncSidebarModulesVisibility();
  if (targetTab !== "new-audit") {
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  // Keep URL hash aligned so page refresh preserves workflow vs module view
  if (targetTab && window.history && typeof window.history.replaceState === "function") {
    const expectedHash = `#${targetTab}`;
    if (window.location.hash !== expectedHash) {
      window.history.replaceState(null, "", expectedHash);
    }
  }

  if (viewHeading) {
    if (targetTab === "new-audit") {
      viewHeading.textContent = "New Audit";
    } else if (targetTab === "global-fidelity") {
      viewHeading.textContent = "Statistical Similarity";
      loadGlobalFidelityDashboard(State.activeSessionId || "benchmark");
      refreshGfiRedesign(State.activeSessionId || "benchmark");
    } else if (targetTab === "local-coverage") {
      viewHeading.textContent = "Missing Patterns";
      loadLocalRealityCoverageDashboard(State.activeSessionId || "benchmark");
    } else if (targetTab === "authenticity-gap") {
      viewHeading.textContent = "Authenticity Gaps";
      loadAuthenticityGapDashboard(State.activeSessionId || "benchmark");
    } else if (targetTab === "downstream-utility") {
      viewHeading.textContent = "Predictive Performance";
      loadDownstreamUtilityTab(State.activeSessionId || "benchmark");
    } else if (targetTab === "robustness") {
      viewHeading.textContent = "Audit Report & Export";
      loadRobustnessTab(State.activeSessionId || "benchmark");
    } else if (targetTab === "history") {
      viewHeading.textContent = "Audit History";
      loadHistoryDirectory();
    }
  }
}

// =============================================================================
// 2. Active Session & Provenance Display
// =============================================================================

export async function switchActiveAuditSession(sessionId) {
  if (!sessionId) return;
  State.activeSessionId = sessionId;
  try {
    localStorage.setItem("activeSessionId", sessionId);
  } catch (e) {}

  try {
    await API.switchSession(sessionId);
  } catch (err) {
    console.warn("Could not switch backend active session:", err);
  }

  updateActiveSessionChip(sessionId);
  await refreshProvenance();

  // Synchronize all dataset dropdowns across all modules (M1-M5)
  const gfiSelect = document.getElementById("gfiDatasetSelect");
  const gfiRdSelect = document.getElementById("gfiRdDatasetSelect");
  const lrcSelect = document.getElementById("lrcDatasetSelect");
  const agqSelect = document.getElementById("agqDatasetSelect");
  const mod4Select = document.getElementById("mod4DatasetSelect");
  const mod5Select = document.getElementById("mod5DatasetSelect");
  if (gfiSelect && gfiSelect.value !== sessionId) gfiSelect.value = sessionId;
  if (gfiRdSelect && gfiRdSelect.value !== sessionId) gfiRdSelect.value = sessionId;
  if (lrcSelect && lrcSelect.value !== sessionId) lrcSelect.value = sessionId;
  if (agqSelect && agqSelect.value !== sessionId) agqSelect.value = sessionId;
  if (mod4Select && mod4Select.value !== sessionId) mod4Select.value = sessionId;
  if (mod5Select && mod5Select.value !== sessionId) mod5Select.value = sessionId;

  // Re-render the active module tab or View Results overview
  if (State.activeTab === "global-fidelity") {
    loadGlobalFidelityDashboard(sessionId);
    refreshGfiRedesign(sessionId);
  } else if (State.activeTab === "local-coverage") {
    loadLocalRealityCoverageDashboard(sessionId);
  } else if (State.activeTab === "authenticity-gap") {
    loadAuthenticityGapDashboard(sessionId);
  } else if (State.activeTab === "downstream-utility") {
    loadDownstreamUtilityTab(sessionId);
  } else if (State.activeTab === "robustness") {
    loadRobustnessTab(sessionId);
  }
  const screen5 = document.getElementById("screen5Results");
  if (State.activeTab === "new-audit" && screen5 && !screen5.classList.contains("hidden")) {
    refreshResultsOverview(sessionId);
  }
}

async function initProvenance() {
  try {
    const sessionsData = await API.getSessions();
    State.sessions = sessionsData.sessions || [];

    // Restore persisted session from localStorage if valid
    const savedSessionId = localStorage.getItem("activeSessionId");
    let activeId = sessionsData.active_session_id || null;
    if (savedSessionId && (savedSessionId === "benchmark" || State.sessions.some(s => (s.id === savedSessionId || s.session_id === savedSessionId)))) {
      activeId = savedSessionId;
      try { await API.switchSession(savedSessionId); } catch (_) {}
    }
    State.activeSessionId = activeId;

    if (State.activeSessionId) {
      updateActiveSessionChip(State.activeSessionId);
      await refreshProvenance();
      // Reload active module with the resolved session ID so direct loads and / never stay blank or stale
      if (State.activeTab === "global-fidelity") {
        loadGlobalFidelityDashboard(State.activeSessionId);
        refreshGfiRedesign(State.activeSessionId);
      } else if (State.activeTab === "local-coverage" && _lrcLoadedSessionId !== State.activeSessionId) {
        loadLocalRealityCoverageDashboard(State.activeSessionId);
      } else if (State.activeTab === "authenticity-gap" && _agqLoadedSessionId !== State.activeSessionId) {
        loadAuthenticityGapDashboard(State.activeSessionId);
      } else if (State.activeTab === "downstream-utility") {
        loadDownstreamUtilityTab(State.activeSessionId);
      } else if (State.activeTab === "robustness") {
        loadRobustnessTab(State.activeSessionId);
      }
    } else {
      updateHeaderProvenance({
        name: "New Audit Workspace",
        real_file: "None",
        real_rows: 0,
        synth_file: "None"
      });
      if (State.activeTab === "global-fidelity") {
        loadGlobalFidelityDashboard("benchmark");
        refreshGfiRedesign("benchmark");
      }
    }
  } catch (err) {
    console.warn("Could not initialize sessions/provenance:", err);
  }
}

export function updateHeaderProvenance(data) {
  // Application header provenance update
  const versionEl = document.getElementById("headerDatasetVersion");
  if (versionEl && data.version) {
    versionEl.textContent = `Dataset: v${data.version}`;
  }
}

function updateActiveSessionChip(sessionId) {
  // Session tracking handled by State.activeSessionId
}

async function refreshProvenance() {
  if (!State.activeSessionId) return;

  try {
    const data = await API.getProvenance(State.activeSessionId);
    State.provenance = data;

    updateHeaderProvenance({
      name: State.activeSessionId === "benchmark" ? "Bank Marketing Benchmark" : State.activeSessionId,
      real_file: data.train_file || data.real_file || "None",
      real_rows: data.holdout_rows || data.train_rows || data.real_rows || 0,
      synth_file: data.synth_file || "None"
    });
  } catch (err) {
    console.warn("Provenance load error:", err);
  }
}

// =============================================================================
// 3. Section 1: 5-Screen Step-Based Audit Workspace
// =============================================================================
let _newAuditWorkspaceInitialized = false;

function initNewAuditWorkspace() {
  if (_newAuditWorkspaceInitialized) return;
  _newAuditWorkspaceInitialized = true;

  initDomainSelection();
  initWorkflowPathSelection();
  initDropzonesAndValidation();
  initHuggingFaceDiscovery();
  initAuditExecution();

  const btnReset = document.getElementById("btnResetUploadWorkspace");
  if (btnReset) {
    btnReset.addEventListener("click", resetNewAuditWorkspace);
  }

  // Allow clicking on stepper steps if already unlocked
  document.querySelectorAll(".lifecycle-step").forEach((stepEl) => {
    stepEl.addEventListener("click", () => {
      const targetScreen = parseInt(stepEl.getAttribute("data-screen"));
      if (targetScreen && targetScreen <= (State.workflow.maxUnlockedScreen || 1)) {
        goToWorkflowScreen(targetScreen);
      }
    });
  });
}

export function goToWorkflowScreen(screenNumber, subPath = null) {
  State.workflow.currentScreen = screenNumber;
  if (!State.workflow.maxUnlockedScreen || screenNumber > State.workflow.maxUnlockedScreen) {
    State.workflow.maxUnlockedScreen = screenNumber;
  }

  const steps = [
    { num: 1, stepId: "stepIndicatorDomain" },
    { num: 2, stepId: "stepIndicatorUpload" },
    { num: 3, stepId: "stepIndicatorValidation" },
    { num: 4, stepId: "stepIndicatorProgress" },
    { num: 5, stepId: "stepIndicatorResults" }
  ];

  const screenMap = {
    1: "screen1Domain",
    2: "screen2Upload",
    3: "screen3Validation",
    4: "screen4RunAnalysis",
    5: "screen5Results"
  };

  const activeScreenId = screenMap[screenNumber] || "screen1Domain";
  const panelNewAudit = document.getElementById("panel-new-audit");
  if (panelNewAudit) {
    panelNewAudit.setAttribute("data-active-screen", String(screenNumber));
  }
  ["screen1Domain", "screen2Upload", "screen3Validation", "screen4RunAnalysis", "screen5Results"].forEach((sid) => {
    const el = document.getElementById(sid);
    if (el) {
      if (sid === activeScreenId) {
        el.classList.remove("hidden");
      } else {
        el.classList.add("hidden");
      }
    }
  });

  steps.forEach((st) => {
    const stepEl = document.getElementById(st.stepId);
    if (!stepEl) return;
    const numEl = stepEl.querySelector(".l-step-num");
    const connector = document.getElementById(`connectorStep${st.num}`);

    if (st.num < screenNumber) {
      stepEl.className = "lifecycle-step completed";
      if (numEl) numEl.textContent = "✓";
      if (connector) connector.classList.add("completed");
    } else if (st.num === screenNumber) {
      stepEl.className = "lifecycle-step active";
      if (numEl) numEl.textContent = String(st.num);
      if (connector) connector.classList.remove("completed");
    } else {
      stepEl.className = "lifecycle-step";
      if (numEl) numEl.textContent = String(st.num);
      if (connector) connector.classList.remove("completed");
    }
  });

  if (screenNumber === 2) {
    if (subPath === "path_b") {
      openHfDiscoveryModal();
    }
    updateStep2Readiness();
  } else if (screenNumber === 4) {
    syncRunAnalysisContext();
    if (!State.isAuditRunning && !State.uploadWorkspace.ingestResult && State.activeSessionId && State.activeSessionId !== "benchmark") {
      hydrateStep4FromSession(State.activeSessionId);
    }
  } else if (screenNumber === 5) {
    refreshResultsOverview();
  }

  syncSidebarModulesVisibility();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

export function setUploadPath(pathKey) {
  State.workflow.path = pathKey;
  if (pathKey === "path_b") {
    openHfDiscoveryModal();
  } else {
    closeHfDiscoveryModal();
  }
}

function openHfDiscoveryModal() {
  const modal = document.getElementById("hfDiscoveryModal");
  if (!modal) return;
  modal.classList.remove("hidden");
  const hfInput = document.getElementById("txtHfSearch");
  const domainVal = (State.workflow.domain === "Other / Custom" && State.workflow.customDomain)
    ? State.workflow.customDomain
    : (State.workflow.domain || "");
  if (hfInput && !hfInput.value.trim()) {
    hfInput.value = domainVal;
    triggerHfSearch();
  }
  setTimeout(() => hfInput?.focus(), 60);
}

function closeHfDiscoveryModal() {
  document.getElementById("hfDiscoveryModal")?.classList.add("hidden");
}

// -----------------------------------------------------------------------------
// Step 1: 9 Approved Domains Selection
// -----------------------------------------------------------------------------
export function syncDomainChips(displayTitle, icon = "📌") {
  // Update Screen 2 active domain badge chip text and icon
  const chipActiveDomain = document.getElementById("chipActiveDomain");
  if (chipActiveDomain) {
    chipActiveDomain.textContent = `Domain: ${displayTitle}`;
  }

  const domainBadge = document.getElementById("domainIndicatorBadge");
  if (domainBadge) {
    const iconEl = domainBadge.querySelector(".domain-pill-icon");
    if (iconEl && icon) {
      iconEl.textContent = icon;
    }
  }

  // Update any other domain chips or labels across all screens
  document.querySelectorAll("[data-domain-chip]").forEach((el) => {
    el.textContent = `Domain: ${displayTitle}`;
  });

  document.querySelectorAll(".chip-domain-display").forEach((el) => {
    el.textContent = displayTitle;
  });
}

export function applySelectedDomain(domainName, customText = "", icon = "📌") {
  State.workflow.domain = domainName;
  State.workflow.customDomain = customText;

  const DOMAIN_DISPLAY_MAP = {
    "Banking": "Banking & Term Deposits",
    "Healthcare": "Healthcare & Clinical",
    "Employment": "Employment & Workforce",
    "Finance": "Finance & Lending",
    "Government and Public Services": "Public & Civic Services",
    "General": "General Tabular / Custom"
  };

  const displayTitle = (domainName === "Other / Custom" || domainName === "Custom") && customText
    ? customText
    : (DOMAIN_DISPLAY_MAP[domainName] || domainName);

  const selectedLabel = document.getElementById("domainSelectedLabel");
  const selectedIcon = document.getElementById("domainSelectedIcon");
  const btnProceed = document.getElementById("btnProceedToWorkflow");
  const otherBar = document.getElementById("otherDomainBar");

  if (selectedLabel) selectedLabel.textContent = displayTitle;
  if (selectedIcon) selectedIcon.textContent = icon;

  if (otherBar) {
    otherBar.classList.toggle("active", (domainName === "Other / Custom" || domainName === "Custom") && Boolean(customText));
  }

  if (btnProceed) {
    btnProceed.classList.remove("hidden");
    btnProceed.disabled = false;
  }

  syncDomainChips(displayTitle, icon);
}

let _domainSelectionInitialized = false;

function initDomainSelection() {
  if (_domainSelectionInitialized) {
    applySelectedDomain(State.workflow.domain || "Banking", State.workflow.customDomain || "", "bank");
    return;
  }
  _domainSelectionInitialized = true;

  const searchInput = document.getElementById("domainSearchInput");
  const otherSubmitBtn = document.getElementById("btnOtherDomainSubmit");
  const domainCards = document.querySelectorAll(".domain-card");
  const btnProceed = document.getElementById("btnProceedToWorkflow");

  function selectCard(card) {
    domainCards.forEach((c) => {
      c.classList.remove("active");
      c.setAttribute("aria-checked", "false");
    });
    card.classList.add("active");
    card.setAttribute("aria-checked", "true");
    const domainVal = card.getAttribute("data-domain") || "Banking";
    const iconVal = card.getAttribute("data-icon") || "bank";
    if (searchInput) searchInput.value = "";
    applySelectedDomain(domainVal, "", iconVal);
  }

  // Preset Visual Cards Click & Keyboard
  domainCards.forEach((card) => {
    card.addEventListener("click", () => selectCard(card));
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        selectCard(card);
      }
    });
  });

  // Compact Other Domain Input
  if (searchInput) {
    searchInput.addEventListener("input", (e) => {
      const q = e.target.value.trim();
      if (q) {
        domainCards.forEach((c) => {
          c.classList.remove("active");
          c.setAttribute("aria-checked", "false");
        });
        applySelectedDomain("Other / Custom", q, "custom");
      } else {
        const firstCard = domainCards[0];
        if (firstCard) selectCard(firstCard);
      }
    });

    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const q = searchInput.value.trim();
        if (q) {
          applySelectedDomain("Other / Custom", q, "custom");
          goToWorkflowScreen(2);
        }
      }
    });
  }

  if (otherSubmitBtn) {
    otherSubmitBtn.addEventListener("click", () => {
      const q = searchInput?.value.trim() || "";
      if (q) {
        applySelectedDomain("Other / Custom", q, "custom");
        goToWorkflowScreen(2);
      } else {
        searchInput?.focus();
      }
    });
  }

  // Proceed Button
  if (btnProceed) {
    btnProceed.addEventListener("click", () => {
      if (!State.workflow.domain) {
        State.workflow.domain = "Banking";
      }
      goToWorkflowScreen(2);
    });
  }

  // Initial selection
  applySelectedDomain("Banking", "", "bank");
}

// -----------------------------------------------------------------------------
// Screen 2: Choose Dataset Source & Upload
// -----------------------------------------------------------------------------
function initWorkflowPathSelection() {
  const btnBackToStep1 = document.getElementById("btnBackToStep1");
  const btnStep2Back = document.getElementById("btnStep2Back");
  const btnOpenHfModal = document.getElementById("btnOpenHfModal");
  const btnCloseHfModal = document.getElementById("btnCloseHfModal");
  const hfModal = document.getElementById("hfDiscoveryModal");
  const btnHfCardChange = document.getElementById("btnHfCardChange");
  const btnHfCardRemove = document.getElementById("btnHfCardRemove");

  if (btnBackToStep1) {
    btnBackToStep1.addEventListener("click", () => goToWorkflowScreen(1));
  }
  if (btnStep2Back) {
    btnStep2Back.addEventListener("click", () => goToWorkflowScreen(1));
  }
  if (btnOpenHfModal) {
    btnOpenHfModal.addEventListener("click", openHfDiscoveryModal);
  }
  if (btnHfCardChange) {
    btnHfCardChange.addEventListener("click", openHfDiscoveryModal);
  }
  if (btnHfCardRemove) {
    btnHfCardRemove.addEventListener("click", () => {
      State.uploadWorkspace.cachedReferencePath = null;
      State.uploadWorkspace.cachedReferenceFilename = null;
      State.uploadWorkspace.hfRepoId = null;
      State.uploadWorkspace.hfFilePath = null;
      document.getElementById("hfCardLoadedBox")?.classList.add("hidden");
      document.getElementById("hfSelectedBanner")?.classList.add("hidden");
      document.getElementById("hfCandidatesContainer")?.classList.remove("hidden");
      document.getElementById("dropzoneReal")?.classList.remove("hidden");
      updateStep2Readiness();
    });
  }
  if (btnCloseHfModal) {
    btnCloseHfModal.addEventListener("click", closeHfDiscoveryModal);
  }
  if (hfModal) {
    hfModal.addEventListener("click", (e) => {
      if (e.target === hfModal) closeHfDiscoveryModal();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && hfModal && !hfModal.classList.contains("hidden")) {
      closeHfDiscoveryModal();
    }
  });
}

// -----------------------------------------------------------------------------
// Step 2: Dropzones, File Validation, & Inspection
// -----------------------------------------------------------------------------
const ALLOWED_UPLOAD_EXTS = [".csv", ".xlsx", ".xls"];
const DEFAULT_MAX_UPLOAD_MB = 25;
const DEFAULT_MAX_TOTAL_UPLOAD_MB = 50;

function getMaxUploadMb() {
  return Number(State.maxUploadMb) > 0 ? Number(State.maxUploadMb) : DEFAULT_MAX_UPLOAD_MB;
}

function getMaxTotalUploadMb() {
  return Number(State.maxTotalUploadMb) > 0 ? Number(State.maxTotalUploadMb) : DEFAULT_MAX_TOTAL_UPLOAD_MB;
}

function syncUploadLimitHints() {
  const perFileMb = getMaxUploadMb();
  const totalMb = getMaxTotalUploadMb();
  const text = `Supports CSV, XLSX, XLS · Up to ${perFileMb} MB per file (${totalMb} MB total)`;
  document.querySelectorAll(".s2-dropzone-hint, .dropzone-formats-hint").forEach((el) => {
    el.textContent = text;
  });
}

function setInlineUploadError(elId, message) {
  const el = document.getElementById(elId);
  if (!el) return;
  if (message) {
    el.textContent = message;
    el.classList.remove("hidden");
  } else {
    el.textContent = "";
    el.classList.add("hidden");
  }
}

function validateSelectedFile(file) {
  if (!file) return "No file selected.";
  const lower = (file.name || "").toLowerCase();
  const hasAllowedExt = ALLOWED_UPLOAD_EXTS.some((ext) => lower.endsWith(ext));
  if (!hasAllowedExt) {
    return `Unsupported file format. Please upload CSV, XLSX, or XLS (selected: ${file.name}).`;
  }
  if (file.size === 0) {
    return `The selected file "${file.name}" is empty.`;
  }
  const maxMb = getMaxUploadMb();
  if (file.size > maxMb * 1024 * 1024) {
    const mb = (file.size / (1024 * 1024)).toFixed(1);
    return `File "${file.name}" (${mb} MB) exceeds the ${maxMb} MB limit.`;
  }
  return null;
}

function updateStep2Readiness(overrideState = null, overrideText = null) {
  const pill = document.getElementById("step2ReadinessPill");
  const icon = document.getElementById("step2ReadinessIcon");
  const text = document.getElementById("step2ReadinessText");
  if (!pill || !text || !icon) return;

  if (overrideState) {
    pill.className = `s2-status-pill ${overrideState}`;
    icon.textContent = overrideState === "error" ? "!" : (overrideState === "loading" ? "…" : "✓");
    text.textContent = overrideText || "";
    return;
  }

  const hasReal = Boolean(State.uploadWorkspace.realFile || State.uploadWorkspace.cachedReferencePath);
  const hasSynth = Boolean(State.uploadWorkspace.synthFile);
  const realErr = !document.getElementById("realUploadError")?.classList.contains("hidden");
  const synthErr = !document.getElementById("synthUploadError")?.classList.contains("hidden");

  if (realErr || synthErr) {
    pill.className = "s2-status-pill error";
    icon.textContent = "!";
    text.textContent = "Resolve file error above to continue";
  } else if (hasReal && hasSynth) {
    pill.className = "s2-status-pill ready";
    icon.textContent = "✓";
    text.textContent = "Both datasets are ready for validation";
  } else if (hasReal) {
    pill.className = "s2-status-pill";
    icon.textContent = "•";
    text.textContent = "1 of 2 ready — upload your synthetic dataset";
  } else if (hasSynth) {
    pill.className = "s2-status-pill";
    icon.textContent = "•";
    text.textContent = "1 of 2 ready — add a real-world reference dataset";
  } else {
    pill.className = "s2-status-pill";
    icon.textContent = "•";
    text.textContent = "Upload both datasets to continue";
  }
}

function initDropzonesAndValidation() {
  const dropReal = document.getElementById("dropzoneReal");
  const dropSynth = document.getElementById("dropzoneSynth");
  const fileReal = document.getElementById("fileReal");
  const fileSynth = document.getElementById("fileSynth");
  const btnInspectA = document.getElementById("btnInspectDatasets");

  setupDropzone(dropReal, fileReal, (file) => {
    const errMsg = validateSelectedFile(file);
    if (errMsg) {
      fileReal.value = "";
      State.uploadWorkspace.realFile = null;
      document.getElementById("fileRealBox")?.classList.add("hidden");
      setInlineUploadError("realUploadError", errMsg);
      updateStep2Readiness();
      return;
    }
    setInlineUploadError("realUploadError", "");
    setInlineUploadError("inspectError", "");
    // Clear any HF reference selection if user uploads a local real file
    State.uploadWorkspace.cachedReferencePath = null;
    State.uploadWorkspace.cachedReferenceFilename = null;
    State.uploadWorkspace.hfRepoId = null;
    State.uploadWorkspace.hfFilePath = null;
    document.getElementById("hfCardLoadedBox")?.classList.add("hidden");
    State.uploadWorkspace.realFile = file;
    showFileBox("fileRealBox", "fileRealName", file, "fileRealSize");
    dropReal?.classList.add("hidden");
    updateStep2Readiness();
  });

  setupDropzone(dropSynth, fileSynth, (file) => {
    const errMsg = validateSelectedFile(file);
    if (errMsg) {
      fileSynth.value = "";
      State.uploadWorkspace.synthFile = null;
      document.getElementById("fileSynthBox")?.classList.add("hidden");
      setInlineUploadError("synthUploadError", errMsg);
      updateStep2Readiness();
      return;
    }
    setInlineUploadError("synthUploadError", "");
    setInlineUploadError("inspectError", "");
    State.uploadWorkspace.synthFile = file;
    showFileBox("fileSynthBox", "fileSynthName", file, "fileSynthSize");
    dropSynth?.classList.add("hidden");
    updateStep2Readiness();
  });

  // Wire Kebab Menus, Replace and Remove actions for Real dataset
  const kebabTriggerReal = document.getElementById("kebabTriggerReal");
  const kebabMenuReal = document.getElementById("kebabMenuReal");
  if (kebabTriggerReal && kebabMenuReal) {
    kebabTriggerReal.addEventListener("click", (e) => {
      e.stopPropagation();
      kebabMenuReal.classList.toggle("hidden");
      document.getElementById("kebabMenuSynth")?.classList.add("hidden");
    });
  }

  const btnReplaceReal = document.getElementById("btnReplaceReal");
  if (btnReplaceReal && fileReal) {
    btnReplaceReal.addEventListener("click", (e) => {
      e.stopPropagation();
      kebabMenuReal?.classList.add("hidden");
      fileReal.click();
    });
  }
  const btnRemoveReal = document.getElementById("btnRemoveReal");
  if (btnRemoveReal && fileReal) {
    btnRemoveReal.addEventListener("click", (e) => {
      e.stopPropagation();
      kebabMenuReal?.classList.add("hidden");
      fileReal.value = "";
      State.uploadWorkspace.realFile = null;
      setInlineUploadError("realUploadError", "");
      document.getElementById("fileRealBox")?.classList.add("hidden");
      dropReal?.classList.remove("hidden");
      updateStep2Readiness();
    });
  }

  // Wire Kebab Menus, Replace and Remove actions for Synthetic dataset
  const kebabTriggerSynth = document.getElementById("kebabTriggerSynth");
  const kebabMenuSynth = document.getElementById("kebabMenuSynth");
  if (kebabTriggerSynth && kebabMenuSynth) {
    kebabTriggerSynth.addEventListener("click", (e) => {
      e.stopPropagation();
      kebabMenuSynth.classList.toggle("hidden");
      document.getElementById("kebabMenuReal")?.classList.add("hidden");
    });
  }

  const btnReplaceSynth = document.getElementById("btnReplaceSynth");
  if (btnReplaceSynth && fileSynth) {
    btnReplaceSynth.addEventListener("click", (e) => {
      e.stopPropagation();
      kebabMenuSynth?.classList.add("hidden");
      fileSynth.click();
    });
  }
  const btnRemoveSynth = document.getElementById("btnRemoveSynth");
  if (btnRemoveSynth && fileSynth) {
    btnRemoveSynth.addEventListener("click", (e) => {
      e.stopPropagation();
      kebabMenuSynth?.classList.add("hidden");
      fileSynth.value = "";
      State.uploadWorkspace.synthFile = null;
      setInlineUploadError("synthUploadError", "");
      document.getElementById("fileSynthBox")?.classList.add("hidden");
      dropSynth?.classList.remove("hidden");
      updateStep2Readiness();
    });
  }

  // Close any open kebab menus on click outside
  document.addEventListener("click", () => {
    document.getElementById("kebabMenuReal")?.classList.add("hidden");
    document.getElementById("kebabMenuSynth")?.classList.add("hidden");
  });

  if (btnInspectA) {
    btnInspectA.addEventListener("click", () => {
      const hasHfRef = Boolean(State.uploadWorkspace.cachedReferencePath && !State.uploadWorkspace.realFile);
      handleInspectDatasets(hasHfRef);
    });
  }

  updateStep2Readiness();
}

function setupDropzone(dropzoneEl, fileInputEl, onSelectFile) {
  if (!dropzoneEl || !fileInputEl) return;

  ["dragenter", "dragover"].forEach((eventName) => {
    dropzoneEl.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzoneEl.classList.add("dragover");
    });
  });

  ["dragleave", "drop"].forEach((eventName) => {
    dropzoneEl.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzoneEl.classList.remove("dragover");
    });
  });

  dropzoneEl.addEventListener("drop", (e) => {
    const files = e.dataTransfer.files;
    if (files && files.length > 0) {
      fileInputEl.files = files;
      onSelectFile(files[0]);
    }
  });

  fileInputEl.addEventListener("change", (e) => {
    if (e.target.files && e.target.files.length > 0) {
      onSelectFile(e.target.files[0]);
    }
  });
}

function showFileBox(boxId, nameId, file, sizeId = null) {
  const box = document.getElementById(boxId);
  const nameEl = document.getElementById(nameId);
  if (!box || !nameEl) return;

  const sizeText = file.size >= 1024 * 1024
    ? `${(file.size / (1024 * 1024)).toFixed(1)} MB`
    : (file.size >= 1024 ? `${(file.size / 1024).toFixed(1)} KB` : `${file.size} B`);

  nameEl.textContent = file.name;
  if (sizeId) {
    const sizeEl = document.getElementById(sizeId);
    if (sizeEl) sizeEl.textContent = sizeText;
  }

  // Populate file format and upload timestamp if present
  const isReal = boxId.includes("Real");
  const formatEl = document.getElementById(isReal ? "fileRealFormat" : "fileSynthFormat");
  if (formatEl) {
    const ext = file.name.split(".").pop().toUpperCase();
    formatEl.textContent = ext || "CSV";
  }
  const timeEl = document.getElementById(isReal ? "fileRealTime" : "fileSynthTime");
  if (timeEl) {
    timeEl.textContent = "Uploaded just now";
  }

  box.classList.remove("hidden");
}
window.showFileBox = showFileBox;

async function handleInspectDatasets(isPathB = false) {
  const errorEl = document.getElementById("inspectError");
  const spinner = document.getElementById("inspectSpinner");
  const btnInspect = document.getElementById("btnInspectDatasets");
  const btnLabel = document.getElementById("btnInspectDatasetsLabel");

  setInlineUploadError("inspectError", "");

  const synthFile = State.uploadWorkspace.synthFile;
  const realFile = State.uploadWorkspace.realFile;
  const cachedRefPath = State.uploadWorkspace.cachedReferencePath;

  if (!realFile && !cachedRefPath) {
    setInlineUploadError("inspectError", "Please upload a real-world reference dataset or retrieve one from Hugging Face Hub.");
    updateStep2Readiness("error", "Add a real-world reference dataset");
    return;
  }

  if (!synthFile) {
    setInlineUploadError("inspectError", "Please upload your synthetic dataset file.");
    updateStep2Readiness("error", "Add a synthetic dataset");
    return;
  }

  const maxPerFileMb = getMaxUploadMb();
  const maxTotalMb = getMaxTotalUploadMb();
  const maxBytes = maxPerFileMb * 1024 * 1024;
  if (synthFile.size > maxBytes || (realFile && realFile.size > maxBytes)) {
    setInlineUploadError("inspectError", `One or more files exceed the ${maxPerFileMb} MB size limit.`);
    updateStep2Readiness("error", `File size exceeds ${maxPerFileMb} MB limit`);
    return;
  }
  const combinedBytes = synthFile.size + (realFile ? realFile.size : 0);
  if (combinedBytes > maxTotalMb * 1024 * 1024) {
    setInlineUploadError("inspectError", `Combined upload size (${(combinedBytes / (1024 * 1024)).toFixed(1)} MB) exceeds the ${maxTotalMb} MB total limit.`);
    updateStep2Readiness("error", `Combined size exceeds ${maxTotalMb} MB limit`);
    return;
  }

  const formData = new FormData();
  formData.append("synth_file", synthFile);

  if (realFile) {
    formData.append("real_file", realFile);
  } else if (cachedRefPath) {
    formData.append("cached_reference_path", cachedRefPath);
    formData.append("cached_reference_filename", State.uploadWorkspace.cachedReferenceFilename || "reference.csv");
  }

  const auditName = document.getElementById("txtAuditName")?.value.trim() || "";
  if (auditName) formData.append("audit_name", auditName);

  const domain = State.workflow.domain === "Other / Custom" && State.workflow.customDomain
    ? State.workflow.customDomain
    : (State.workflow.domain || "General");
  formData.append("domain", domain);

  if ((isPathB || cachedRefPath) && State.uploadWorkspace.hfRepoId) {
    formData.append("source_info", JSON.stringify({
      source: "Hugging Face Hub",
      repo_id: State.uploadWorkspace.hfRepoId,
      file_path: State.uploadWorkspace.hfFilePath
    }));
  }

  spinner?.classList.remove("hidden");
  if (btnLabel) btnLabel.textContent = "Uploading…";
  if (btnInspect) btnInspect.disabled = true;
  updateStep2Readiness("loading", "1/2 Uploading datasets to server…");

  try {
    const ingestRes = await API.uploadDatasets(formData, (phase, pct) => {
      if (phase === "uploading") {
        if (btnLabel) btnLabel.textContent = `Uploading ${pct}%`;
        updateStep2Readiness("loading", `1/2 Uploading datasets (${pct}%)…`);
      } else if (phase === "validating") {
        if (btnLabel) btnLabel.textContent = "Validating…";
        updateStep2Readiness("loading", "2/2 Parsing, profiling & validating schema compatibility…");
      }
    });
    if (!ingestRes || typeof ingestRes !== "object") {
      throw new Error("Server returned an empty or invalid inspection response.");
    }

    State.uploadWorkspace.ingestResult = ingestRes;
    if (ingestRes.session_id) {
      State.activeSessionId = ingestRes.session_id;
    }

    const realProf = extractProfile(ingestRes, "real");
    const synthProf = extractProfile(ingestRes, "synthetic");

    const realFileName = ingestRes.real_meta?.filename || State.uploadWorkspace.realFile?.name || State.uploadWorkspace.cachedReferenceFilename || "Reference Dataset";
    const synthFileName = ingestRes.synth_meta?.filename || State.uploadWorkspace.synthFile?.name || "Synthetic Dataset";

    updateHeaderProvenance({
      name: ingestRes.name || "Custom Audit",
      real_file: realFileName,
      real_rows: realProf.row_count,
      synth_file: synthFileName,
      synthetic_rows: synthProf.row_count,
    });

    renderInspectionResults(ingestRes, realProf, synthProf);
    updateStep2Readiness();
    goToWorkflowScreen(3);
  } catch (err) {
    console.error("Dataset inspection failure:", err);
    setInlineUploadError("inspectError", `Validation failed: ${err.message}`);
    updateStep2Readiness("error", "Validation failed — review message below");
  } finally {
    spinner?.classList.add("hidden");
    if (btnLabel) btnLabel.textContent = "Validate Datasets";
    if (btnInspect) btnInspect.disabled = false;
  }
}

/**
 * Safely and independently extracts dataset profile information from any valid
 * inspection response structure, validation report, or profile summary.
 */
function extractProfile(res, role) {
  if (!res || typeof res !== "object") {
    throw new Error("Invalid or empty inspection response.");
  }

  const isReal = role === "real";
  const raw = isReal
    ? (res.real_profile || res.validation_report?.real_profile_summary || res.real_profile_summary || res.real_meta || res.train_profile)
    : (res.synth_profile || res.validation_report?.synth_profile_summary || res.synth_profile_summary || res.synth_meta || res.holdout_profile);

  if (!raw || typeof raw !== "object") {
    throw new Error(`Server response is missing profiling data for ${isReal ? "reference" : "synthetic"} dataset.`);
  }

  const rowCount = raw.row_count !== undefined && raw.row_count !== null
    ? Number(raw.row_count)
    : (raw.rows !== undefined && raw.rows !== null
        ? Number(raw.rows)
        : (raw.row_count_total !== undefined ? Number(raw.row_count_total) : null));

  if (rowCount === null || Number.isNaN(rowCount)) {
    throw new Error(`Profile for ${isReal ? "reference" : "synthetic"} dataset contains invalid row count.`);
  }

  const columnCount = raw.column_count !== undefined && raw.column_count !== null
    ? Number(raw.column_count)
    : (raw.columns !== undefined && raw.columns !== null
        ? (Array.isArray(raw.columns) ? raw.columns.length : Number(raw.columns))
        : (raw.columns_count !== undefined ? Number(raw.columns_count) : 0));

  const totalMissing = raw.total_missing_cells !== undefined && raw.total_missing_cells !== null
    ? Number(raw.total_missing_cells)
    : (raw.explicit_nulls !== undefined ? Number(raw.explicit_nulls) : 0);

  const duplicateCount = raw.duplicate_row_count !== undefined && raw.duplicate_row_count !== null
    ? Number(raw.duplicate_row_count)
    : (raw.duplicate_rows !== undefined
        ? Number(raw.duplicate_rows)
        : (raw.duplicates !== undefined ? Number(raw.duplicates) : 0));

  let inferredTypes = raw.inferred_types || raw.inferred_data_types || {};
  if (Array.isArray(raw.columns) && Object.keys(inferredTypes).length === 0) {
    inferredTypes = Object.fromEntries(raw.columns.map((c) => [c, "unknown"]));
  }

  return {
    row_count: rowCount,
    column_count: columnCount,
    total_missing_cells: totalMissing,
    duplicate_row_count: duplicateCount,
    inferred_types: inferredTypes,
    columns_with_missing: raw.columns_with_missing || [],
  };
}

// Case mapping to user-friendly plain-language titles (no internal case codes or raw JSON)
const CASE_TITLES = {
  1: "Missing Reference Columns in Synthetic Data",
  2: "Additional Columns in Synthetic Data",
  3: "Possible Matching Columns With Slightly Different Names",
  4: "Columns Have Incompatible Data Types",
  5: "Missing Values Detected in Features",
  6: "Duplicate Records Detected Within Datasets",
  7: "Infinite or Out-of-Bounds Numerical Values Detected",
  8: "One or Both Files Could Not Be Read or Are Empty",
  9: "Datasets Have Different Numbers of Rows",
  10: "Dataset Has Too Few Records for Reliable Analysis (N < 30)",
  11: "Some Values Are Distributed Differently",
  12: "Real–Synthetic Exact Record Overlap Diagnostic",
  13: "Scientific Comparability: Population & Context Alignment",
  14: "The Outcome Categories Differ (Target Cardinality Mismatch)"
};

function updateCompatibilityBanner(schemaStatus, validationReport, schemaComparison = []) {
  const compatBanner = document.getElementById("compatSummaryBanner");
  const schemaStat = document.getElementById("statSchemaMatch");
  const schemaSub = document.getElementById("statSchemaSubtext");
  const summaryHeadline = document.getElementById("valSummaryHeadline");
  const compatIcon = document.getElementById("compatStatusIcon");
  const blockersPill = document.getElementById("summaryBlockersPill");
  const warningsPill = document.getElementById("summaryWarningsPill");
  const infoPill = document.getElementById("summaryInfoPill");
  if (!compatBanner || !schemaStat || !schemaSub) return;

  const comparison = (schemaComparison && schemaComparison.length > 0)
    ? schemaComparison
    : (State.uploadWorkspace.ingestResult?.schema_comparison || []);

  const totalCols = comparison.length;
  const _isAligned = (c) => {
    const st = (c.norm_status || c.status || "").toLowerCase();
    return st === "match" || st === "numeric_compatible";
  };
  const matchCols = comparison.filter(_isAligned).length;
  const typeMismatches = comparison.filter(c => (c.norm_status || c.status || "").toLowerCase() === "type_mismatch").length;
  const missingInSynth = comparison.filter(c => (c.norm_status || c.status || "").toLowerCase() === "missing_in_synth").length;
  const extraInSynth = comparison.filter(c => (c.norm_status || c.status || "").toLowerCase() === "extra_in_synth").length;

  const blockersCount = (validationReport?.finding_counts?.hard_blocker) || 0;
  const warningsCount = (validationReport?.finding_counts?.warning) || 0;
  const infoCount = (validationReport?.finding_counts?.informational) || 0;

  if (blockersPill) blockersPill.innerHTML = `<strong>${blockersCount}</strong> Blocking`;
  if (warningsPill) warningsPill.innerHTML = `<strong>${warningsCount}</strong> Warning`;
  if (infoPill) infoPill.innerHTML = `<strong>${infoCount}</strong> Passed`;

  const isBlocked = blockersCount > 0 || (totalCols > 0 && matchCols === 0);

  if (validationReport?.overall_summary?.headline && summaryHeadline) {
    summaryHeadline.textContent = validationReport.overall_summary.headline;
    schemaSub.textContent = validationReport.overall_summary.detail;
  }

  const valStatusBanner = document.getElementById("valStatusBanner");
  const valStatusIcon = document.getElementById("valStatusIcon");
  const valStatusTitle = document.getElementById("valStatusTitle");
  if (valStatusBanner) {
    valStatusBanner.className = "val-readiness-pill step2-readiness-pill " + (isBlocked ? "blocked" : (warningsCount > 0 ? "warning" : "ready"));
    if (valStatusIcon) valStatusIcon.textContent = "●";
    if (valStatusTitle) valStatusTitle.textContent = isBlocked ? "Action required" : (warningsCount > 0 ? "Needs attention" : "Ready for audit");
  }

  if (isBlocked) {
    compatBanner.className = "s3-status-strip compat-banner-danger";
    schemaStat.textContent = "Action required";
    if (compatIcon) compatIcon.textContent = "✕";

    if (!validationReport?.overall_summary?.headline) {
      if (totalCols > 0 && matchCols === 0) {
        if (summaryHeadline) summaryHeadline.textContent = "No Matching Columns Found";
        schemaSub.textContent = "Re-map columns below or upload matching datasets before proceeding.";
      } else if (missingInSynth > 0) {
        if (summaryHeadline) summaryHeadline.textContent = "Schema Alignment Required";
        schemaSub.textContent = `${missingInSynth} reference column(s) are missing in synthetic data.`;
      } else if (typeMismatches > 0) {
        if (summaryHeadline) summaryHeadline.textContent = "Data Type Mismatches Detected";
        schemaSub.textContent = `${typeMismatches} column(s) have incompatible data types that block analysis.`;
      } else {
        if (summaryHeadline) summaryHeadline.textContent = "Action Required Before Analysis";
        schemaSub.textContent = `${blockersCount} blocking issue(s) must be resolved before proceeding.`;
      }
    }
  } else if (warningsCount > 0 || extraInSynth > 0) {
    compatBanner.className = "s3-status-strip compat-banner-warning";
    schemaStat.textContent = "Please review";
    if (compatIcon) compatIcon.textContent = "!";

    if (!validationReport?.overall_summary?.headline) {
      if (summaryHeadline) summaryHeadline.textContent = "Ready with Items to Review";
      if (extraInSynth > 0) {
        schemaSub.textContent = `${matchCols} common columns aligned. ${extraInSynth} extra synthetic column(s) noted.`;
      } else {
        schemaSub.textContent = `${matchCols} common columns aligned. Review ${warningsCount} advisory note(s).`;
      }
    }
  } else {
    compatBanner.className = "s3-status-strip";
    schemaStat.textContent = "Compatible";
    if (compatIcon) compatIcon.textContent = "✓";
    if (!validationReport?.overall_summary?.headline) {
      if (summaryHeadline) summaryHeadline.textContent = "Datasets Ready for Analysis";
      schemaSub.textContent = "Both datasets are valid and structurally aligned.";
    }
  }

  // Update 4 honest inline strip metrics (NO fabricated compatibility score!)
  const refProf = State.uploadWorkspace.ingestResult?.real_profile || validationReport?.real_profile_summary;
  const synthProf = State.uploadWorkspace.ingestResult?.synth_profile || validationReport?.synth_profile_summary;

  const stripSchema = document.getElementById("valStripSchema");
  if (stripSchema) {
    const refColTotal = refProf?.column_count || totalCols || 0;
    const denom = refColTotal > 0 ? refColTotal : totalCols;
    if (isBlocked && matchCols === 0) {
      stripSchema.textContent = `Mismatch (${matchCols} / ${denom})`;
    } else if (missingInSynth > 0 || typeMismatches > 0) {
      stripSchema.textContent = `Partial (${matchCols} / ${denom})`;
    } else {
      stripSchema.textContent = `Aligned (${matchCols} / ${denom})`;
    }
  }

  const stripMissing = document.getElementById("valStripMissing");
  if (stripMissing) {
    const rRows = refProf?.row_count || 0;
    const rCols = refProf?.column_count || 0;
    const sRows = synthProf?.row_count || 0;
    const sCols = synthProf?.column_count || 0;
    const rMiss = refProf?.total_missing_cells ?? 0;
    const sMiss = synthProf?.total_missing_cells ?? 0;
    const totalMiss = rMiss + sMiss;
    const totalCells = Math.max(1, (rRows * rCols) + (sRows * sCols));
    if (totalMiss === 0) {
      stripMissing.textContent = "0%";
    } else {
      const pct = (totalMiss / totalCells) * 100;
      stripMissing.textContent = pct < 1 ? "< 1%" : `${pct.toFixed(1)}%`;
    }
  }

  const stripDups = document.getElementById("valStripDuplicates");
  if (stripDups) {
    const rDup = refProf?.duplicate_row_count ?? refProf?.duplicate_rows ?? 0;
    const sDup = synthProf?.duplicate_row_count ?? synthProf?.duplicate_rows ?? 0;
    const totalDup = Number(rDup) + Number(sDup);
    stripDups.textContent = totalDup === 0 ? "None" : `${formatNum(totalDup)} rows`;
  }

  const stripIssues = document.getElementById("valStripIssues");
  if (stripIssues) {
    stripIssues.textContent = `Found: ${blockersCount + warningsCount}`;
  }

  // Compact right-side alignment card (NO fabricated percentage!)
  const alignHead = document.getElementById("valAlignHeadline");
  const alignSub = document.getElementById("valAlignSub");
  if (alignHead && alignSub) {
    if (isBlocked) {
      alignHead.textContent = "Alignment Needed";
      alignSub.textContent = missingInSynth > 0 || typeMismatches > 0
        ? "Map or convert flagged columns."
        : "Resolve blocking checks to continue.";
    } else if (extraInSynth > 0 || warningsCount > 0) {
      alignHead.textContent = "Aligned with Notes";
      alignSub.textContent = extraInSynth > 0
        ? `${extraInSynth} extra synthetic column(s).`
        : `${warningsCount} warning(s) to review.`;
    } else {
      alignHead.textContent = "Perfect Alignment";
      alignSub.textContent = `${matchCols} of ${totalCols} columns matched.`;
    }
  }
}

function renderInspectionResults(res, providedRealProf = null, providedSynthProf = null) {
  if (!res || typeof res !== "object") {
    throw new Error("Cannot render inspection results from empty response.");
  }

  const realProf = providedRealProf || extractProfile(res, "real");
  const synthProf = providedSynthProf || extractProfile(res, "synthetic");

  // Filenames on Dataset Summary Cards
  const realFileEl = document.getElementById("valRealFilename");
  const synthFileEl = document.getElementById("valSynthFilename");
  if (realFileEl) {
    realFileEl.textContent = res.real_meta?.filename || res.real_filename || State.uploadWorkspace.realFile?.name || "reference_dataset.csv";
  }
  if (synthFileEl) {
    synthFileEl.textContent = res.synth_meta?.filename || res.synth_filename || State.uploadWorkspace.synthFile?.name || "synthetic_dataset.csv";
  }

  // Reference Dataset Metrics
  const statRealRows = document.getElementById("statRealRows");
  const statRealCols = document.getElementById("statRealCols");
  const statRealMissing = document.getElementById("statRealMissing");
  const statRealDuplicates = document.getElementById("statRealDuplicates");

  const realRows = realProf.row_count || 0;
  const realCols = realProf.column_count || 0;
  const realMissing = realProf.total_missing_cells || 0;
  const realTotalCells = Math.max(1, realRows * realCols);
  let realMissingPct = ((realMissing / realTotalCells) * 100).toFixed(1);
  if (realMissing > 0 && realMissingPct === "0.0") {
    realMissingPct = "<0.1";
  }

  const realDups = realProf.duplicate_row_count || 0;
  let realDupDisplay = formatNum(realDups);
  if (realDups > 0 && realRows > 0) {
    const dPct = (realDups / realRows) * 100;
    const dPctStr = dPct < 0.1 ? "<0.1%" : `${dPct.toFixed(1)}%`;
    realDupDisplay = `${formatNum(realDups)} (${dPctStr})`;
  }

  if (statRealRows) statRealRows.textContent = formatNum(realRows);
  if (statRealCols) statRealCols.textContent = formatNum(realCols);
  if (statRealMissing) statRealMissing.textContent = `${realMissingPct}%`;
  if (statRealDuplicates) statRealDuplicates.textContent = realDupDisplay;

  // Synthetic Dataset Metrics
  const statSynthRows = document.getElementById("statSynthRows");
  const statSynthCols = document.getElementById("statSynthCols");
  const statSynthMissing = document.getElementById("statSynthMissing");
  const statSynthDuplicates = document.getElementById("statSynthDuplicates");

  const synthRows = synthProf.row_count || 0;
  const synthCols = synthProf.column_count || 0;
  const synthMissing = synthProf.total_missing_cells || 0;
  const synthTotalCells = Math.max(1, synthRows * synthCols);
  let synthMissingPct = ((synthMissing / synthTotalCells) * 100).toFixed(1);
  if (synthMissing > 0 && synthMissingPct === "0.0") {
    synthMissingPct = "<0.1";
  }

  const synthDups = synthProf.duplicate_row_count || 0;
  let synthDupDisplay = formatNum(synthDups);
  if (synthDups > 0 && synthRows > 0) {
    const dPct = (synthDups / synthRows) * 100;
    const dPctStr = dPct < 0.1 ? "<0.1%" : `${dPct.toFixed(1)}%`;
    synthDupDisplay = `${formatNum(synthDups)} (${dPctStr})`;
  }

  if (statSynthRows) statSynthRows.textContent = formatNum(synthRows);
  if (statSynthCols) statSynthCols.textContent = formatNum(synthCols);
  if (statSynthMissing) statSynthMissing.textContent = `${synthMissingPct}%`;
  if (statSynthDuplicates) statSynthDuplicates.textContent = synthDupDisplay;

  // Comparative Delta Bar
  const valDeltaText = document.getElementById("valDeltaText");
  if (valDeltaText) {
    let deltaMsg = "";
    if (realRows !== synthRows && realRows > 0 && synthRows > 0) {
      const ratio = (realRows / synthRows).toFixed(1);
      deltaMsg = `Sample dimensions: Reference has ${formatNum(realRows)} rows vs ${formatNum(synthRows)} synthetic rows (${ratio}× asymmetry ratio) • Wilson-score and Newcombe intervals adjust analytically.`;
    } else {
      deltaMsg = `Sample dimensions: Both datasets have ${formatNum(realRows)} rows • ${realCols} shared features evaluated.`;
    }
    valDeltaText.textContent = deltaMsg;
  }

  // Missingness Diagnostics Widget
  const diagRefMissing = document.getElementById("diagRefMissingOverall");
  const diagSynthMissing = document.getElementById("diagSynthMissingOverall");
  const diagRefCols = document.getElementById("diagRefColsMissing");
  const diagSynthCols = document.getElementById("diagSynthColsMissing");
  const diagOverlap = document.getElementById("diagOverlapSummary");
  const qualityBadge = document.getElementById("valQualityOverallBadge");

  if (diagRefMissing) diagRefMissing.textContent = `${realMissingPct}% (${formatNum(realMissing)} cells)`;
  if (diagSynthMissing) diagSynthMissing.textContent = `${synthMissingPct}% (${formatNum(synthMissing)} cells)`;

  const realMissingCols = (realProf.columns_with_missing || []).length;
  const synthMissingCols = (synthProf.columns_with_missing || []).length;
  if (diagRefCols) diagRefCols.textContent = `${realMissingCols} of ${realCols} columns affected`;
  if (diagSynthCols) diagSynthCols.textContent = `${synthMissingCols} of ${synthCols} columns affected`;

  if (qualityBadge) {
    if (realMissing === 0 && synthMissing === 0) {
      qualityBadge.textContent = "✓ High Data Completeness (100%)";
      qualityBadge.className = "val-quality-badge";
    } else {
      qualityBadge.textContent = "⚠️ Missing Values Detected";
      qualityBadge.className = "val-quality-badge pill-action-review";
    }
  }

  if (diagOverlap) {
    const ov = res.validation_report?.record_overlap;
    if (ov) {
      const mCount = ov.match_count ?? ov.exact_matches_count ?? 0;
      diagOverlap.textContent = `${formatNum(mCount)} exact record matches`;
    } else {
      diagOverlap.textContent = "Evaluated on shared feature set";
    }
  }

  // Schema Compatibility Summary Banner
  updateCompatibilityBanner(res.schema_status, res.validation_report, res.schema_comparison);

  // Schema Alignment Workspace KPI Counters
  const comparison = (res.schema_comparison && res.schema_comparison.length > 0)
    ? res.schema_comparison
    : (State.uploadWorkspace.ingestResult?.schema_comparison || []);

  const totalCols = comparison.length;
  const alignedCols = comparison.filter((c) => {
    const st = (c.norm_status || c.status || "").toLowerCase();
    return st === "match" || st === "numeric_compatible";
  }).length;
  const mismatchCols = comparison.filter(c => (c.norm_status || c.status || "").toLowerCase() === "type_mismatch").length;
  const unresolvedCols = comparison.filter(c => {
    const st = (c.norm_status || c.status || "").toLowerCase();
    return st === "missing_in_synth" || st === "extra_in_synth" || st === "unresolved";
  }).length;

  const mapTotalEl = document.getElementById("mapCountTotal");
  const mapAlignedEl = document.getElementById("mapCountAligned");
  const mapUnresolvedEl = document.getElementById("mapCountUnresolved");
  const mapIncompEl = document.getElementById("mapCountIncompatible");
  const fAll = document.getElementById("filterAllCount");
  const fAligned = document.getElementById("filterAlignedCount");
  const fUnresolved = document.getElementById("filterUnresolvedCount");
  const fMismatch = document.getElementById("filterMismatchCount");

  if (mapTotalEl) mapTotalEl.textContent = totalCols;
  if (mapAlignedEl) mapAlignedEl.textContent = alignedCols;
  if (mapUnresolvedEl) mapUnresolvedEl.textContent = unresolvedCols;
  if (mapIncompEl) mapIncompEl.textContent = mismatchCols;
  if (fAll) fAll.textContent = totalCols;
  if (fAligned) fAligned.textContent = alignedCols;
  if (fUnresolved) fUnresolved.textContent = unresolvedCols;
  if (fMismatch) fMismatch.textContent = mismatchCols;

  // Populate Schema Table & Mapping defensively (no undefined columns)
  const tbody = document.getElementById("uploadSchemaTableBody");
  if (tbody) {
    tbody.innerHTML = "";
    const synthCols = Object.keys(synthProf.inferred_types || {});

    (res.schema_comparison || []).forEach((item) => {
      const colName = item.column || item.real_column || item.name || "Unknown";
      const realType = item.real_type || item.real_dtype || "—";
      const synthType = item.synth_type || item.synthetic_type || item.synth_dtype || "—";
      const normStatus = (item.norm_status || item.status || "").toLowerCase();

      let statusBadge = "";
      let rowStatusCategory = "aligned";
      let synthCell = "";
      if (normStatus === "match" || normStatus === "numeric_compatible") {
        rowStatusCategory = "aligned";
        const compatTitle = normStatus === "numeric_compatible" ? ' title="Compatible numeric types (aligned automatically)"' : "";
        statusBadge = `<span class="s3-status-matched"${compatTitle}><span class="s3-status-matched-dot">&#10003;</span> Matched</span>`;
        const compatHint = normStatus === "numeric_compatible" ? " · compatible" : "";
        synthCell = `<span class="s3-map-col-name">${escapeHtml(colName)}</span><span class="s3-map-type-hint">${escapeHtml(synthType)}${compatHint}</span>`;
      } else {
        if (normStatus === "type_mismatch") {
          rowStatusCategory = "mismatch";
          statusBadge = `<span class="s3-status-warn">Type mismatch</span>`;
        } else if (normStatus === "extra_in_synth") {
          rowStatusCategory = "unresolved";
          statusBadge = `<span class="s3-status-warn">Extra col</span>`;
        } else {
          rowStatusCategory = "unresolved";
          statusBadge = `<span class="s3-status-err">Missing</span>`;
        }

        let mappingSelect = `<select class="s3-map-select schema-map-select" data-real-col="${escapeHtml(colName)}" aria-label="Map synthetic column to ${escapeHtml(colName)}">
          <option value="${escapeHtml(colName)}">${normStatus === "type_mismatch" ? escapeHtml(colName) : "Select synthetic column..."}</option>`;
        synthCols.forEach((sc) => {
          if (sc !== colName) {
            mappingSelect += `<option value="${escapeHtml(sc)}">${escapeHtml(sc)}</option>`;
          }
        });
        mappingSelect += `</select>`;

        synthCell = `<div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">${mappingSelect}`;
        if (normStatus === "type_mismatch" && realType !== "—" && synthType !== "—") {
          synthCell += `<button type="button" class="wf-btn-ghost btn-convert-type" data-col="${escapeHtml(colName)}" data-target-type="${escapeHtml(realType)}" data-session="${escapeHtml(res.session_id || State.activeSessionId || "")}" style="padding:3px 9px; font-size:0.74rem;" title="Convert synthetic column type to match reference">Convert &rarr; ${escapeHtml(realType)}</button>`;
        }
        synthCell += `</div>`;
      }

      const tr = document.createElement("tr");
      tr.dataset.column = colName.toLowerCase();
      tr.dataset.status = rowStatusCategory;
      tr.innerHTML = `
        <td><span class="s3-map-col-name">${escapeHtml(colName)}</span><span class="s3-map-type-hint">${escapeHtml(realType)}</span></td>
        <td>${synthCell}</td>
        <td>${statusBadge}</td>
        <td style="text-align:right;"><button type="button" class="s3-row-detail-btn btn-col-view-detail">View Details</button></td>
      `;
      const detailBtn = tr.querySelector(".btn-col-view-detail");
      if (detailBtn) {
        detailBtn.addEventListener("click", () => {
          openVhColumnModal(
            { column: colName, realType, synthType, normStatus },
            res.session_id || State.activeSessionId || ""
          );
        });
      }
      tbody.appendChild(tr);
    });

    // Wire Search & Filter Tabs for Schema Table
    const searchInput = document.getElementById("mapSearchInput");
    const filterTabs = document.querySelectorAll("#mapFilterGroup .filter-tab");

    function applySchemaFilters() {
      const q = (searchInput?.value || "").toLowerCase().trim();
      const activeTab = document.querySelector("#mapFilterGroup .filter-tab.active")?.getAttribute("data-filter") || "all";

      tbody.querySelectorAll("tr").forEach((row) => {
        const colName = row.dataset.column || "";
        const rowStatus = row.dataset.status || "aligned";

        const matchesSearch = !q || colName.includes(q);
        const matchesFilter = activeTab === "all" || rowStatus === activeTab;

        if (matchesSearch && matchesFilter) {
          row.style.display = "";
        } else {
          row.style.display = "none";
        }
      });
    }

    if (searchInput && !searchInput.dataset.hasListener) {
      searchInput.dataset.hasListener = "true";
      searchInput.addEventListener("input", applySchemaFilters);
    }

    filterTabs.forEach((tab) => {
      if (!tab.dataset.hasListener) {
        tab.dataset.hasListener = "true";
        tab.addEventListener("click", () => {
          filterTabs.forEach((t) => t.classList.remove("active"));
          tab.classList.add("active");
          applySchemaFilters();
        });
      }
    });

    // Wire live column mapping change event listeners
    tbody.querySelectorAll(".schema-map-select").forEach((sel) => {
      sel.addEventListener("change", async () => {
        const realCol = sel.getAttribute("data-real-col");
        const chosenSynthCol = sel.value;
        const sessId = State.activeSessionId || res.session_id;
        if (!sessId) return;

        sel.disabled = true;
        try {
          const mapping = {};
          mapping[chosenSynthCol] = realCol;
          const mapRes = await API.resolveColumnMapping(sessId, mapping);
          if (mapRes && mapRes.validation_report) {
            renderValidationReport(mapRes.validation_report, sessId);
            updateCompatibilityBanner(mapRes.validation_report.schema_status || res.schema_status, mapRes.validation_report, res.schema_comparison);

            // Visually update the row status immediately
            const tr = sel.closest("tr");
            if (tr) {
              tr.dataset.status = "aligned";
              const statusTd = tr.querySelector("td:nth-child(3)");
              if (statusTd) {
                statusTd.innerHTML = `<span class="s3-status-matched"><span class="s3-status-matched-dot">&#10003;</span> Mapped</span>`;
              }
            }

            // Recalculate dynamic workspace KPI counts
            const total = tbody.querySelectorAll("tr").length;
            const aligned = tbody.querySelectorAll("tr[data-status='aligned']").length;
            const mismatch = tbody.querySelectorAll("tr[data-status='mismatch']").length;
            const unresolved = total - aligned - mismatch;

            if (mapAlignedEl) mapAlignedEl.textContent = aligned;
            if (mapUnresolvedEl) mapUnresolvedEl.textContent = Math.max(0, unresolved);
            if (fAligned) fAligned.textContent = aligned;
            if (fUnresolved) fUnresolved.textContent = Math.max(0, unresolved);
          }
        } catch (err) {
          console.warn("Column mapping update error:", err);
          alert(`Column mapping error: ${err.message}`);
        } finally {
          sel.disabled = false;
        }
      });
    });

    // Wire safe type conversion event listeners
    tbody.querySelectorAll(".btn-convert-type").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const col = btn.getAttribute("data-col");
        const targetType = btn.getAttribute("data-target-type");
        const sessId = btn.getAttribute("data-session") || State.activeSessionId;
        if (!sessId || !col || !targetType) return;

        const confirmMsg = `Convert synthetic feature '${col}' to type '${targetType}'?\n\n• Expected effect: Casts values in working dataset to match reference schema.\n• Data Safety: Original uploaded data is preserved. Conversion validates all values; if non-numeric or invalid entries are found, the operation will be aborted with an error and no records will be modified.`;
        if (!confirm(confirmMsg)) return;

        btn.disabled = true;
        btn.textContent = "Converting...";
        try {
          const resType = await API.resolveColumnType(sessId, col, targetType);
          if (resType && resType.validation_report) {
            renderValidationReport(resType.validation_report, sessId);
            updateCompatibilityBanner(resType.validation_report.schema_status || res.schema_status, resType.validation_report, res.schema_comparison);
            btn.textContent = "✓ Converted";
            btn.className = "btn btn-outline btn-xs";
          }
        } catch (err) {
          alert(`Type conversion failed: ${err.message}\n\nOriginal uploaded data remains unchanged.`);
          btn.disabled = false;
          btn.textContent = `Convert to ${targetType}`;
        }
      });
    });
  }

  // 5-Row Data Previews
  renderDataPreviewTable("previewRealHead", "previewRealBody", res.real_preview);
  renderDataPreviewTable("previewSynthHead", "previewSynthBody", res.synth_preview);

  // Populate Downstream Target Column Selector for Screen 4 (XSS-safe + reset stale positive class)
  const targetSelect = document.getElementById("cfgTargetColumn");
  const cfgPosWrap = document.getElementById("cfgPositiveLabelWrap");
  const cfgPosSel = document.getElementById("cfgPositiveLabel");
  const cfgPosHint = document.getElementById("cfgPositiveLabelHint");
  if (cfgPosWrap) {
    cfgPosWrap.style.display = "none";
    cfgPosWrap.dataset.needsExplicit = "false";
    cfgPosWrap.dataset.reqKey = "";
  }
  if (cfgPosSel) cfgPosSel.innerHTML = `<option value="">-- Select positive class --</option>`;
  if (cfgPosHint) cfgPosHint.textContent = "";
  if (targetSelect) {
    targetSelect.innerHTML = "";
    const noneOpt = document.createElement("option");
    noneOpt.value = "";
    noneOpt.textContent = "— None (skip predictive performance comparison) —";
    targetSelect.appendChild(noneOpt);
    const allCols = Object.keys(realProf.inferred_types || {});
    const binarySet = new Set(Array.isArray(res.binary_target_candidates) ? res.binary_target_candidates : []);
    const binaryCols = allCols.filter((c) => binarySet.has(c));
    const otherCols = allCols.filter((c) => !binarySet.has(c));
    if (binaryCols.length > 0) {
      const grpBin = document.createElement("optgroup");
      grpBin.label = "Eligible Binary Targets (2 classes in both datasets)";
      binaryCols.forEach((col) => {
        const opt = document.createElement("option");
        opt.value = col;
        opt.textContent = `${col} (binary)`;
        grpBin.appendChild(opt);
      });
      targetSelect.appendChild(grpBin);
      if (otherCols.length > 0) {
        const grpOther = document.createElement("optgroup");
        grpOther.label = "Other Columns (not binary)";
        otherCols.forEach((col) => {
          const opt = document.createElement("option");
          opt.value = col;
          opt.textContent = col;
          grpOther.appendChild(opt);
        });
        targetSelect.appendChild(grpOther);
      }
    } else {
      allCols.forEach((col) => {
        const opt = document.createElement("option");
        opt.value = col;
        opt.textContent = col;
        targetSelect.appendChild(opt);
      });
    }
    if (!targetSelect.dataset.posListener) {
      targetSelect.dataset.posListener = "true";
      targetSelect.addEventListener("change", () => {
        const activeSid = State.uploadWorkspace?.ingestResult?.session_id || State.activeSessionId;
        populatePositiveLabelSelect(activeSid, targetSelect.value, cfgPosWrap, cfgPosSel, null, cfgPosHint);
      });
    }
  }

  // Render Step 2 Validation Report
  if (res.validation_report) {
    renderValidationReport(res.validation_report, res.session_id);
  } else if (res.session_id) {
    API.getValidationReport(res.session_id)
      .then((rep) => {
        if (rep && rep.validation_report) {
          renderValidationReport(rep.validation_report, res.session_id);
        }
      })
      .catch((err) => console.warn("Could not fetch validation report:", err));
  }
}

// Pinpointed Validate & Harmonize Detail Modal (zero essays)
let _vhModalBound = false;
let _vhLastTrigger = null;

function initVhModal() {
  if (_vhModalBound) return;
  const modal = document.getElementById("vhDetailModal");
  if (!modal) return;
  _vhModalBound = true;
  document.getElementById("btnCloseVhModal")?.addEventListener("click", closeVhDetailModal);
  document.getElementById("btnDismissVhModal")?.addEventListener("click", closeVhDetailModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeVhDetailModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !modal.classList.contains("hidden")) {
      closeVhDetailModal();
    }
  });
}

function closeVhDetailModal() {
  const modal = document.getElementById("vhDetailModal");
  if (!modal) return;
  modal.classList.add("hidden");
  document.body.style.overflow = "";
  if (_vhLastTrigger && typeof _vhLastTrigger.focus === "function") {
    _vhLastTrigger.focus();
    _vhLastTrigger = null;
  }
}

function cleanFindingTitle(raw) {
  if (!raw) return "Validation check";
  return String(raw)
    .replace(/^Checking whether the columns match:\s*/i, "")
    .replace(/^Checking\s+[^:]+:\s*/i, "")
    .trim();
}

function firstSentence(text) {
  if (!text) return "";
  const s = String(text).trim();
  const m = s.match(/^(.+?[.!?])(\s|$)/);
  return m ? m[1] : s;
}

function openVhFindingModal(f, sessionId, triggerEl = null) {
  initVhModal();
  const modal = document.getElementById("vhDetailModal");
  const titleEl = document.getElementById("vhDetailModalTitle");
  const badgeEl = document.getElementById("vhDetailModalBadge");
  const bodyEl = document.getElementById("vhDetailModalBody");
  const actionsEl = document.getElementById("vhDetailModalActions");
  if (!modal || !titleEl || !badgeEl || !bodyEl || !actionsEl) return;

  _vhLastTrigger = triggerEl || document.activeElement;

  const sev = String(f.severity || "").toLowerCase();
  const isBlocker = f.action_state === "Action required" || sev === "hard_blocker";
  const isWarning = !isBlocker && (f.action_state === "Please review" || sev === "warning");
  const sevClass = isBlocker ? "blocker" : (isWarning ? "warning" : "passed");
  const badgeText = isBlocker ? "Blocking · Action required" : (isWarning ? "Warning · Review" : "Passed · Info");

  const title = cleanFindingTitle(f.plain_title || CASE_TITLES[f.case_number] || f.case_title || "Validation finding");
  titleEl.textContent = title;
  badgeEl.className = `vh-modal-status-pill ${sevClass}`;
  badgeEl.textContent = badgeText;

  // Build ONLY pinpointed, evidence-backed fields
  const issueText = firstSentence(f.what_observed || f.explanation || "");
  const cols = Array.isArray(f.affected_columns) ? f.affected_columns.filter(Boolean) : [];
  const dsRaw = String(f.affected_dataset || "").toLowerCase();
  const dsLabel = dsRaw === "real" ? "Reference dataset" : (dsRaw === "synthetic" ? "Synthetic dataset" : (dsRaw === "both" ? "Both datasets" : ""));
  const statusLabel = isBlocker
    ? "Error — blocks analysis until resolved"
    : (isWarning ? "Warning — review recommended" : "Passed — no action required");
  const actionText = firstSentence(f.recommended_action || f.action_reason || (isBlocker ? "" : "None required."));

  let fieldsHtml = `<div class="vh-field-grid">`;
  if (issueText) {
    fieldsHtml += `<div class="vh-field"><span class="vh-field-label">Issue</span><span class="vh-field-value">${escapeHtml(issueText)}</span></div>`;
  }
  if (cols.length > 0 || dsLabel) {
    const chips = [];
    if (dsLabel) chips.push(`<span class="s3-affected-chip" style="font-family:inherit;font-weight:600;">${escapeHtml(dsLabel)}</span>`);
    cols.slice(0, 8).forEach((c) => chips.push(`<span class="s3-affected-chip">${escapeHtml(c)}</span>`));
    if (cols.length > 8) chips.push(`<span class="s3-affected-chip">+${cols.length - 8} more</span>`);
    fieldsHtml += `<div class="vh-field"><span class="vh-field-label">Affected</span><div class="vh-chip-list">${chips.join("")}</div></div>`;
  }
  fieldsHtml += `<div class="vh-field"><span class="vh-field-label">Status</span><span class="vh-field-value">${escapeHtml(statusLabel)}</span></div>`;
  if (actionText) {
    fieldsHtml += `<div class="vh-field"><span class="vh-field-label">Action</span><span class="vh-field-value">${escapeHtml(actionText)}</span></div>`;
  }
  fieldsHtml += `</div>`;

  if (f.evidence && typeof f.evidence === "object" && Object.keys(f.evidence).length > 0) {
    fieldsHtml += `
      <details class="vh-evidence-details">
        <summary>Technical evidence</summary>
        <pre class="vh-evidence-pre">${escapeHtml(JSON.stringify(f.evidence, null, 2))}</pre>
      </details>
    `;
  }

  bodyEl.innerHTML = fieldsHtml;

  // Wire ONLY real backend-supported actions
  actionsEl.innerHTML = "";
  const acts = Array.isArray(f.available_actions) ? f.available_actions : [];
  acts.forEach((act) => {
    if (act === "exclude_column" && cols.length > 0 && sessionId) {
      cols.slice(0, 3).forEach((col) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "wf-btn-ghost";
        b.style.cssText = "padding:6px 12px;font-size:0.8rem;";
        b.textContent = `Exclude ${col}`;
        b.addEventListener("click", async () => {
          b.disabled = true;
          b.textContent = "Excluding...";
          try {
            const res = await API.resolveExcludeColumn(sessionId, col);
            closeVhDetailModal();
            if (res && res.validation_report) renderValidationReport(res.validation_report, sessionId);
          } catch (err) {
            alert(`Failed to exclude column: ${err.message}`);
            b.disabled = false;
            b.textContent = `Exclude ${col}`;
          }
        });
        actionsEl.appendChild(b);
      });
    } else if ((act === "map_column" || act === "confirm_semantic_mapping" || act === "review_mapping" || act === "convert_type")) {
      const label = act === "convert_type" ? "Fix in Schema Mapping" : "Open Schema Mapping";
      const b = document.createElement("button");
      b.type = "button";
      b.className = "wf-btn-primary";
      b.style.cssText = "padding:6px 14px;font-size:0.8rem;";
      b.textContent = label;
      b.addEventListener("click", () => {
        closeVhDetailModal();
        document.getElementById("sectionQ4Harmonization")?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      actionsEl.appendChild(b);
    } else if (act === "replace_dataset") {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "wf-btn-primary";
      b.style.cssText = "padding:6px 14px;font-size:0.8rem;";
      b.textContent = "Replace Dataset";
      b.addEventListener("click", () => {
        closeVhDetailModal();
        goToWorkflowScreen(2);
      });
      actionsEl.appendChild(b);
    }
  });

  modal.classList.remove("hidden");
  document.body.style.overflow = "hidden";
  document.getElementById("btnCloseVhModal")?.focus();
}

function openVhColumnModal(item, sessionId) {
  initVhModal();
  const modal = document.getElementById("vhDetailModal");
  const titleEl = document.getElementById("vhDetailModalTitle");
  const badgeEl = document.getElementById("vhDetailModalBadge");
  const bodyEl = document.getElementById("vhDetailModalBody");
  const actionsEl = document.getElementById("vhDetailModalActions");
  if (!modal || !titleEl || !badgeEl || !bodyEl || !actionsEl) return;

  _vhLastTrigger = document.activeElement;

  const col = item.column || "Column";
  const rType = item.realType || "—";
  const sType = item.synthType || "—";
  const st = String(item.normStatus || "").toLowerCase();

  let badgeClass = "passed";
  let badgeText = "Matched";
  let issue = "Column names and data types match.";
  let statusText = "Aligned — no action needed";
  let actionText = "None required.";
  if (st === "type_mismatch") {
    badgeClass = "warning";
    badgeText = "Type mismatch";
    issue = `Reference is ${rType}, synthetic is ${sType}.`;
    statusText = "Warning — incompatible types";
    actionText = `Convert synthetic '${col}' to ${rType} or exclude it.`;
  } else if (st === "extra_in_synth") {
    badgeClass = "warning";
    badgeText = "Extra in synthetic";
    issue = `Present in synthetic dataset only; no matching reference column.`;
    statusText = "Warning — ignored unless mapped";
    actionText = "Map to a reference column or leave excluded.";
  } else if (st !== "match") {
    badgeClass = "blocker";
    badgeText = "Missing in synthetic";
    issue = `Reference column '${col}' is missing from the synthetic dataset.`;
    statusText = "Unresolved — cannot compare directly";
    actionText = "Map a matching synthetic column or exclude it.";
  }

  titleEl.textContent = col;
  badgeEl.className = `vh-modal-status-pill ${badgeClass}`;
  badgeEl.textContent = badgeText;

  bodyEl.innerHTML = `
    <div class="vh-compare-strip">
      <div class="vh-compare-side">
        <span class="vh-compare-role">Reference</span>
        <span class="vh-compare-col">${escapeHtml(st === "extra_in_synth" ? "—" : col)}</span>
        <span class="vh-compare-type">${escapeHtml(st === "extra_in_synth" ? "Not present" : rType)}</span>
      </div>
      <span style="color:#4b6357;font-weight:700;" aria-hidden="true">&harr;</span>
      <div class="vh-compare-side">
        <span class="vh-compare-role">Synthetic</span>
        <span class="vh-compare-col">${escapeHtml(st === "missing_in_synth" ? "—" : col)}</span>
        <span class="vh-compare-type">${escapeHtml(st === "missing_in_synth" ? "Not present" : sType)}</span>
      </div>
    </div>
    <div class="vh-field-grid">
      <div class="vh-field"><span class="vh-field-label">Issue</span><span class="vh-field-value">${escapeHtml(issue)}</span></div>
      <div class="vh-field"><span class="vh-field-label">Affected</span><div class="vh-chip-list"><span class="s3-affected-chip">${escapeHtml(col)}</span></div></div>
      <div class="vh-field"><span class="vh-field-label">Status</span><span class="vh-field-value">${escapeHtml(statusText)}</span></div>
      <div class="vh-field"><span class="vh-field-label">Action</span><span class="vh-field-value">${escapeHtml(actionText)}</span></div>
    </div>
  `;

  actionsEl.innerHTML = "";
  if (st === "type_mismatch" && rType !== "—" && sessionId) {
    const btnConv = document.createElement("button");
    btnConv.type = "button";
    btnConv.className = "wf-btn-primary";
    btnConv.style.cssText = "padding:6px 14px;font-size:0.8rem;";
    btnConv.textContent = `Convert to ${rType}`;
    btnConv.addEventListener("click", async () => {
      btnConv.disabled = true;
      btnConv.textContent = "Converting...";
      try {
        const resType = await API.resolveColumnType(sessionId, col, rType);
        closeVhDetailModal();
        if (resType && resType.validation_report) {
          renderValidationReport(resType.validation_report, sessionId);
        }
      } catch (err) {
        alert(`Type conversion failed: ${err.message}`);
        btnConv.disabled = false;
        btnConv.textContent = `Convert to ${rType}`;
      }
    });
    actionsEl.appendChild(btnConv);
  }
  if (st !== "match" && sessionId) {
    const btnEx = document.createElement("button");
    btnEx.type = "button";
    btnEx.className = "wf-btn-ghost";
    btnEx.style.cssText = "padding:6px 12px;font-size:0.8rem;";
    btnEx.textContent = `Exclude ${col}`;
    btnEx.addEventListener("click", async () => {
      btnEx.disabled = true;
      btnEx.textContent = "Excluding...";
      try {
        const resEx = await API.resolveExcludeColumn(sessionId, col);
        closeVhDetailModal();
        if (resEx && resEx.validation_report) {
          renderValidationReport(resEx.validation_report, sessionId);
        }
      } catch (err) {
        alert(`Failed to exclude column: ${err.message}`);
        btnEx.disabled = false;
        btnEx.textContent = `Exclude ${col}`;
      }
    });
    actionsEl.appendChild(btnEx);
  }

  modal.classList.remove("hidden");
  document.body.style.overflow = "hidden";
  document.getElementById("btnCloseVhModal")?.focus();
}

function renderValidationReport(report, sessionId) {
  if (!report) return;
  State.uploadWorkspace.currentValidationReport = report;
  initVhModal();

  // 1. Version & Dataset Status Badges
  const workbenchVersionEl = document.getElementById("valWorkbenchVersion");
  if (workbenchVersionEl) workbenchVersionEl.textContent = `v${report.dataset_version || 1}`;
  const headerVersionEl = document.getElementById("headerDatasetVersion");
  if (headerVersionEl) headerVersionEl.textContent = `Dataset: v${report.dataset_version || 1}`;
  const harmBadge = document.getElementById("harmWorkingVersionBadge");
  if (harmBadge) harmBadge.textContent = `v${report.dataset_version || 1}`;

  const blockersCount = (report.finding_counts && report.finding_counts.hard_blocker) || 0;
  const warningsCount = (report.finding_counts && report.finding_counts.warning) || 0;
  const isBlocked = report.validation_status === "blocked" || blockersCount > 0;

  const valRealBadge = document.getElementById("valRealStatusBadge");
  const valSynthBadge = document.getElementById("valSynthStatusBadge");
  if (valRealBadge) {
    valRealBadge.innerHTML = isBlocked ? "&#9888; Review" : "&#10003; Valid";
    valRealBadge.className = `s3-ds-pill ${isBlocked ? "error" : "valid"}`;
  }
  if (valSynthBadge) {
    valSynthBadge.innerHTML = isBlocked ? "&#10005; Action Req." : (warningsCount > 0 ? "&#9888; Review" : "&#10003; Valid");
    valSynthBadge.className = `s3-ds-pill ${isBlocked ? "error" : (warningsCount > 0 ? "warning" : "valid")}`;
  }

  // 2. Readiness Banner & Proceed Gate
  updateCompatibilityBanner(
    report.schema_status || (State.uploadWorkspace.ingestResult?.schema_status),
    report,
    State.uploadWorkspace.ingestResult?.schema_comparison
  );

  const btnProceed = document.getElementById("btnValProceedToAudit");
  const blockerHint = document.getElementById("valBlockerHint");
  if (btnProceed) {
    if (!btnProceed.dataset.hasProceedConfigListener) {
      btnProceed.dataset.hasProceedConfigListener = "true";
      btnProceed.addEventListener("click", () => {
        if (btnProceed.disabled) return;
        const curr = State.uploadWorkspace.currentValidationReport;
        if (curr && (curr.validation_status === "blocked" || ((curr.finding_counts?.hard_blocker) || 0) > 0)) {
          return;
        }
        goToWorkflowScreen(4);
      });
    }
    btnProceed.disabled = isBlocked;
    btnProceed.title = isBlocked ? "Resolve blocking validation issues first" : "Continue to Step 4: Run Analysis";
  }
  if (blockerHint) {
    blockerHint.textContent = isBlocked ? `${blockersCount} blocker(s) must be resolved` : "";
  }

  // 3. Compact Validation Findings List (1 line per finding, zero essays)
  const issuesCenter = document.getElementById("valIssuesCenter");
  const countLabel = document.getElementById("valIssuesCountLabel");
  const findings = Array.isArray(report.findings) ? report.findings : [];
  if (countLabel) {
    countLabel.textContent = `${findings.length} check${findings.length === 1 ? "" : "s"}`;
  }

  const blocking = findings.filter((f) => f.action_state === "Action required" || f.severity === "hard_blocker");
  const warnings = findings.filter((f) => !blocking.includes(f) && (f.action_state === "Please review" || f.severity === "warning"));
  const passed = findings.filter((f) => !blocking.includes(f) && !warnings.includes(f));

  const activeFilter = document.querySelector("#valFindingsFilterBar .s3-fpill.active")?.getAttribute("data-fsev") || "all";

  function buildFindingRow(f, kind) {
    const label = kind === "blocker" ? "Blocking" : (kind === "warning" ? "Warning" : "Passed");
    const title = cleanFindingTitle(f.plain_title || CASE_TITLES[f.case_number] || f.case_title || "Validation check");
    const cols = Array.isArray(f.affected_columns) ? f.affected_columns.filter(Boolean) : [];
    const ds = f.affected_dataset === "real" ? "Reference" : (f.affected_dataset === "synthetic" ? "Synthetic" : (f.affected_dataset === "both" ? "Both" : ""));
    const chips = [];
    if (cols.length > 0) {
      chips.push(`<span class="s3-affected-chip">${escapeHtml(cols[0])}</span>`);
      if (cols.length > 1) chips.push(`<span class="s3-affected-chip">+${cols.length - 1}</span>`);
    } else if (ds) {
      chips.push(`<span class="s3-affected-chip" style="font-family:inherit;">${escapeHtml(ds)}</span>`);
    }
    return `
      <div class="s3-finding-row sev-${kind}" data-finding-id="${escapeHtml(f.id || "")}">
        <span class="s3-finding-badge ${kind}">${label}</span>
        <span class="s3-finding-title" title="${escapeHtml(title)}">${escapeHtml(title)}</span>
        <div class="s3-finding-affected">${chips.join("")}</div>
        <button type="button" class="s3-row-detail-btn btn-finding-detail">View Details</button>
      </div>
    `;
  }

  function renderFilteredFindings(filterKey) {
    if (!issuesCenter) return;
    let html = "";
    const showBlockers = filterKey === "all" || filterKey === "blocker";
    const showWarnings = filterKey === "all" || filterKey === "warning";
    const showPassed = filterKey === "all" || filterKey === "passed";

    const rowMap = new Map();
    if (showBlockers) {
      blocking.forEach((f, idx) => {
        const key = f.id || `b-${idx}`;
        rowMap.set(key, f);
        html += buildFindingRow(Object.assign({}, f, { id: key }), "blocker");
      });
    }
    if (showWarnings) {
      warnings.forEach((f, idx) => {
        const key = f.id || `w-${idx}`;
        rowMap.set(key, f);
        html += buildFindingRow(Object.assign({}, f, { id: key }), "warning");
      });
    }
    if (showPassed) {
      if (filterKey === "passed") {
        passed.forEach((f, idx) => {
          const key = f.id || `p-${idx}`;
          rowMap.set(key, f);
          html += buildFindingRow(Object.assign({}, f, { id: key }), "passed");
        });
      } else if (passed.length > 0) {
        const passedRows = passed.map((f, idx) => {
          const key = f.id || `p-${idx}`;
          rowMap.set(key, f);
          return buildFindingRow(Object.assign({}, f, { id: key }), "passed");
        }).join("");
        html += `
          <details class="s3-passed-fold">
            <summary>
              <span>&#10003; ${passed.length} check${passed.length === 1 ? "" : "s"} passed</span>
              <span style="font-size:0.75rem;color:#3f6351;font-weight:500;">Show</span>
            </summary>
            <div class="s3-passed-fold-list">${passedRows}</div>
          </details>
        `;
      }
    }

    if (!html) {
      html = `<div style="padding:12px 14px; font-size:0.84rem; color:#5d6e66; background:#f7f5ef; border-radius:10px;">No checks in this category.</div>`;
    }
    issuesCenter.innerHTML = html;

    issuesCenter.querySelectorAll(".btn-finding-detail").forEach((btn) => {
      btn.addEventListener("click", () => {
        const row = btn.closest(".s3-finding-row");
        const fid = row?.getAttribute("data-finding-id");
        const finding = fid ? rowMap.get(fid) : null;
        if (finding) openVhFindingModal(finding, sessionId, btn);
      });
    });
  }

  renderFilteredFindings(activeFilter);

  // Wire filter pills once
  document.querySelectorAll("#valFindingsFilterBar .s3-fpill").forEach((pill) => {
    if (pill.dataset.hasFilterListener) return;
    pill.dataset.hasFilterListener = "true";
    pill.addEventListener("click", () => {
      document.querySelectorAll("#valFindingsFilterBar .s3-fpill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      const currReport = State.uploadWorkspace.currentValidationReport;
      if (currReport) renderValidationReport(currReport, State.activeSessionId || sessionId);
    });
  });

  // 4. Compact Overlap Diagnostic inside collapsed Diagnostics drawer
  const overlap = report.record_overlap;
  const lblOverlap = document.getElementById("lblOverlapMatches");
  const diagOverlap = document.getElementById("diagOverlapSummary");
  if (overlap) {
    const matchCount = overlap.match_count ?? overlap.exact_matches_count ?? 0;
    const realPct = overlap.real_pct ?? overlap.real_percentage ?? 0;
    if (diagOverlap) diagOverlap.textContent = `${formatNum(matchCount)} matches`;
    if (lblOverlap) lblOverlap.textContent = `${realPct}% of reference`;
  }

  // 5. Navigation & Recheck Actions
  const btnBackToUpload = document.getElementById("btnValBackToUpload");
  if (btnBackToUpload) btnBackToUpload.onclick = () => goToWorkflowScreen(2);

  const btnAuditBack = document.getElementById("btnAuditBackToValidation");
  if (btnAuditBack) btnAuditBack.onclick = () => goToWorkflowScreen(3);

  const btnReval = document.getElementById("btnRevalidate");
  if (btnReval) {
    btnReval.onclick = async () => {
      const origHtml = btnReval.innerHTML;
      btnReval.disabled = true;
      btnReval.textContent = "Checking...";
      try {
        const res = await API.revalidateDatasets(sessionId);
        if (res.validation_report) renderValidationReport(res.validation_report, sessionId);
      } catch (err) {
        alert(`Revalidation failed: ${err.message}`);
      } finally {
        btnReval.disabled = false;
        btnReval.innerHTML = origHtml;
      }
    };
  }
}

function renderDataPreviewTable(theadId, tbodyId, rows) {
  const thead = document.getElementById(theadId);
  const tbody = document.getElementById(tbodyId);
  if (!thead || !tbody || !rows || rows.length === 0) return;

  const cols = Object.keys(rows[0]);
  thead.innerHTML = `<tr>${cols.map((c) => `<th>${c}</th>`).join("")}</tr>`;
  tbody.innerHTML = rows.map((r) => `
    <tr>${cols.map((c) => `<td>${r[c] !== null && r[c] !== undefined ? r[c] : "<em>null</em>"}</td>`).join("")}</tr>
  `).join("");
}

// -----------------------------------------------------------------------------
// Step 3 (Path B): Dynamic Hugging Face Hub Dataset Discovery
// -----------------------------------------------------------------------------
function initHuggingFaceDiscovery() {
  const btnSearch = document.getElementById("btnHfSearch");
  const searchInput = document.getElementById("txtHfSearch");
  const btnCloseInspect = document.getElementById("btnCloseInspect");
  const btnChangeRef = document.getElementById("btnHfChangeReference");

  if (btnSearch) {
    btnSearch.addEventListener("click", triggerHfSearch);
  }
  if (searchInput) {
    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        triggerHfSearch();
      }
    });
  }

  if (btnCloseInspect) {
    btnCloseInspect.addEventListener("click", () => {
      document.getElementById("hfInspectContainer")?.classList.add("hidden");
    });
  }

  if (btnChangeRef) {
    btnChangeRef.addEventListener("click", () => {
      State.uploadWorkspace.cachedReferencePath = null;
      State.uploadWorkspace.cachedReferenceFilename = null;
      State.uploadWorkspace.hfRepoId = null;
      State.uploadWorkspace.hfFilePath = null;
      document.getElementById("hfSelectedBanner")?.classList.add("hidden");
      document.getElementById("hfCandidatesContainer")?.classList.remove("hidden");
    });
  }
}

async function triggerHfSearch() {
  const searchInput = document.getElementById("txtHfSearch");
  const spinner = document.getElementById("hfSearchSpinner");
  const errorEl = document.getElementById("hfSearchError");
  const grid = document.getElementById("hfCandidatesGrid");

  if (!grid) return;

  const query = searchInput ? searchInput.value.trim() : "";
  const domain = State.workflow.domain === "Other / Custom" && State.workflow.customDomain
    ? State.workflow.customDomain
    : (State.workflow.domain || "General");

  spinner?.classList.remove("hidden");
  if (errorEl) {
    errorEl.textContent = "";
    errorEl.classList.add("hidden");
  }
  grid.innerHTML = "";

  try {
    const res = await API.searchPublicDatasets(domain, query);
    const candidates = res.candidates || [];

    if (candidates.length === 0) {
      grid.innerHTML = `
        <div style="grid-column: 1 / -1; padding: 24px; text-align: center; color: var(--text-muted); background: var(--surface-subtle); border-radius: var(--radius-md);">
          No verified tabular datasets found on Hugging Face Hub for "${escapeHtml(query || domain)}". Try searching for specific domain keywords like "credit", "bank", or "patient".
        </div>
      `;
      return;
    }

    grid.innerHTML = candidates.map((item) => {
      const repoId = item.repo_id || item.id || item.name || "Unknown repository";
      const formatsBadge = item.formats && item.formats.length > 0
        ? `<span class="hf-badge hf-badge-format">${escapeHtml(item.formats.join(", ").toUpperCase())}</span>`
        : `<span class="hf-badge">Tabular</span>`;

      const licenseBadge = item.license && item.license !== "unspecified"
        ? `<span class="hf-badge hf-badge-license">${escapeHtml(item.license)}</span>`
        : `<span class="hf-badge">License: Unspecified</span>`;

      const descSnippet = escapeHtml(item.description || "Verified public repository from Hugging Face Hub dataset index.");

      return `
        <div class="hf-candidate-card" data-repo-id="${escapeHtml(repoId)}">
          <div>
            <div class="hf-candidate-header">
              <div>
                <div class="hf-candidate-title">${escapeHtml(repoId)}</div>
                <div class="hf-candidate-author">Author / Org: ${escapeHtml(item.author || "Community")}</div>
              </div>
            </div>
            <p class="hf-candidate-desc">${descSnippet}</p>
            <div class="hf-candidate-badges">
              ${licenseBadge}
              ${formatsBadge}
              <span class="hf-badge">${item.downloads ? Number(item.downloads).toLocaleString() : 0} downloads</span>
              <span class="hf-badge">${item.likes || 0} likes</span>
            </div>
          </div>
          <button class="wf-btn-ghost btn-inspect-hf" data-repo-id="${escapeHtml(repoId)}" type="button" style="width: 100%; justify-content: center; margin-top: 12px; padding: 7px 14px; font-size: 0.8rem; color: #0c3523; border-color: #c6dccb; background: #f4f9f5;">
            <span>Inspect Repository Files</span>
          </button>
        </div>
      `;
    }).join("");

    // Wire candidate inspect buttons
    grid.querySelectorAll(".btn-inspect-hf").forEach((btn) => {
      btn.addEventListener("click", () => {
        const repoId = btn.getAttribute("data-repo-id");
        inspectHfRepo(repoId);
      });
    });
  } catch (err) {
    if (errorEl) {
      errorEl.textContent = `Hugging Face search failed: ${err.message}`;
      errorEl.classList.remove("hidden");
    }
  } finally {
    spinner?.classList.add("hidden");
  }
}

async function inspectHfRepo(repoId) {
  const inspectBox = document.getElementById("hfInspectContainer");
  const lblRepoId = document.getElementById("lblInspectRepoId");
  const statusEl = document.getElementById("hfInspectStatus");
  const filesList = document.getElementById("hfInspectFilesList");

  if (!inspectBox) return;
  if (!repoId || repoId === "undefined" || repoId === "null") {
    if (statusEl) statusEl.textContent = "Please select a repository candidate first.";
    return;
  }

  inspectBox.classList.remove("hidden");
  if (lblRepoId) lblRepoId.textContent = repoId;
  if (statusEl) statusEl.textContent = "Inspecting repository structure and file sizes...";
  if (filesList) filesList.innerHTML = `<span class="spinner"></span>`;

  try {
    const res = await API.inspectPublicDataset(repoId);
    const insp = res.inspection || {};
    const files = insp.candidate_files || [];

    if (files.length === 0) {
      if (statusEl) statusEl.textContent = "No tabular data files found in this repository.";
      if (filesList) filesList.innerHTML = `<div style="font-size: 0.8rem; color: var(--text-muted);">This repository does not have direct CSV or Excel files in its root or data tree.</div>`;
      return;
    }

    if (statusEl) {
      statusEl.textContent = `Found ${files.length} candidate file(s). Select one to download and use as your reference dataset:`;
    }

    if (filesList) {
      filesList.innerHTML = files.map((f) => {
        const sizeMb = f.size_bytes ? (f.size_bytes / (1024 * 1024)).toFixed(2) : "Unknown";
        const isSupported = [".csv", ".xlsx", ".xls"].some((ext) => f.path.toLowerCase().endsWith(ext));
        const maxPerFileMb = getMaxUploadMb();
        const isOverLimit = f.size_bytes && f.size_bytes > maxPerFileMb * 1024 * 1024;

        let actionButton = "";
        if (isOverLimit) {
          actionButton = `<span style="font-size: 0.75rem; color: #dc2626; font-weight: 600;">Exceeds ${maxPerFileMb} MB limit</span>`;
        } else if (isSupported) {
          actionButton = `
            <button class="btn btn-primary btn-sm btn-retrieve-hf" data-repo-id="${escapeHtml(repoId)}" data-file-path="${escapeHtml(f.path)}" style="font-size: 0.78rem; padding: 4px 12px;">
              Select & Retrieve
            </button>
          `;
        } else {
          actionButton = `<span style="font-size: 0.75rem; color: var(--text-subtle);">Unsupported format</span>`;
        }

        return `
          <div style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #ffffff; border: 1px solid var(--border-light); border-radius: var(--radius-sm);">
            <div>
              <div style="font-weight: 600; font-size: 0.84rem; color: var(--text-main); font-family: var(--font-mono);">${escapeHtml(f.path)}</div>
              <div style="font-size: 0.75rem; color: var(--text-subtle);">Size: ${escapeHtml(sizeMb)} MB | Extension: ${escapeHtml(f.extension)}</div>
            </div>
            <div>${actionButton}</div>
          </div>
        `;
      }).join("");

      // Wire retrieval buttons
      filesList.querySelectorAll(".btn-retrieve-hf").forEach((btn) => {
        btn.addEventListener("click", () => {
          const rId = btn.getAttribute("data-repo-id");
          const fPath = btn.getAttribute("data-file-path");
          retrieveHfDataset(rId, fPath);
        });
      });
    }
  } catch (err) {
    if (statusEl) statusEl.textContent = `Inspection error: ${err.message}`;
    if (filesList) filesList.innerHTML = "";
  }
}

async function retrieveHfDataset(repoId, filePath) {
  const statusEl = document.getElementById("hfInspectStatus");
  const banner = document.getElementById("hfSelectedBanner");
  const titleEl = document.getElementById("hfSelectedTitle");
  const subtextEl = document.getElementById("hfSelectedSubtext");
  const inspectBox = document.getElementById("hfInspectContainer");

  if (statusEl) statusEl.innerHTML = `<span class="spinner"></span> Safely downloading ${escapeHtml(filePath)} from Hugging Face Hub (streaming with ${getMaxUploadMb()} MB guard)...`;

  try {
    const res = await API.retrievePublicDataset(repoId, filePath);
    const meta = res.metadata || {};

    State.uploadWorkspace.cachedReferencePath = meta.cached_path;
    State.uploadWorkspace.cachedReferenceFilename = res.filename;
    State.uploadWorkspace.hfRepoId = repoId;
    State.uploadWorkspace.hfFilePath = filePath;
    State.uploadWorkspace.realFile = null;

    const sizeKb = res.size_bytes ? `${(res.size_bytes / 1024).toFixed(1)} KB` : "Size unknown";
    if (banner) {
      if (titleEl) titleEl.textContent = `Reference Dataset: ${res.filename} (${sizeKb})`;
      if (subtextEl) subtextEl.textContent = `Retrieved from Hugging Face repository: ${repoId}/${filePath}`;
      banner.classList.remove("hidden");
    }

    // Reflect retrieved public reference directly in the Step 2 Real-world Reference card
    const hfCardBox = document.getElementById("hfCardLoadedBox");
    const hfCardName = document.getElementById("hfCardLoadedName");
    const hfCardMeta = document.getElementById("hfCardLoadedMeta");
    if (hfCardBox) {
      if (hfCardName) hfCardName.textContent = res.filename || filePath;
      if (hfCardMeta) hfCardMeta.textContent = `${repoId} • ${sizeKb}`;
      hfCardBox.classList.remove("hidden");
    }
    document.getElementById("fileRealBox")?.classList.add("hidden");
    document.getElementById("dropzoneReal")?.classList.add("hidden");
    setInlineUploadError("realUploadError", "");
    setInlineUploadError("inspectError", "");
    updateStep2Readiness();

    inspectBox?.classList.add("hidden");
    document.getElementById("hfCandidatesContainer")?.classList.add("hidden");
    closeHfDiscoveryModal();
  } catch (err) {
    if (statusEl) statusEl.textContent = `Download failed: ${err.message}`;
  }
}

// -----------------------------------------------------------------------------
// Step 4 & Step 5: Integrated Run Analysis, Live Visualization & Results
// -----------------------------------------------------------------------------
function syncRunAnalysisContext() {
  const ingestRes = State.uploadWorkspace.ingestResult;
  const realName = ingestRes?.real_meta?.filename || State.uploadWorkspace.realFile?.name || State.uploadWorkspace.cachedReferenceFilename || "Reference dataset";
  const synthName = ingestRes?.synth_meta?.filename || State.uploadWorkspace.synthFile?.name || "Synthetic dataset";
  const realRows = ingestRes?.real_profile?.row_count ?? ingestRes?.validation_report?.real_profile_summary?.row_count ?? null;
  const realCols = ingestRes?.real_profile?.column_count ?? ingestRes?.validation_report?.real_profile_summary?.column_count ?? null;
  const synthRows = ingestRes?.synth_profile?.row_count ?? ingestRes?.validation_report?.synth_profile_summary?.row_count ?? null;
  const synthCols = ingestRes?.synth_profile?.column_count ?? ingestRes?.validation_report?.synth_profile_summary?.column_count ?? null;

  const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  setTxt("s4PreRealName", realName);
  setTxt("s4PreSynthName", synthName);
  setTxt("s4PreRealMeta", realRows !== null ? `${formatNum(realRows)} rows • ${formatNum(realCols || 0)} columns` : "—");
  setTxt("s4PreSynthMeta", synthRows !== null ? `${formatNum(synthRows)} rows • ${formatNum(synthCols || 0)} columns` : "—");
  setTxt("s4LiveRealCounts", realRows !== null ? `${formatNum(realRows)} rows • ${formatNum(realCols || 0)} cols` : "—");
  setTxt("s4LiveSynthCounts", synthRows !== null ? `${formatNum(synthRows)} rows • ${formatNum(synthCols || 0)} cols` : "—");

  const activeDom = (State.workflow.domain === "Other / Custom" && State.workflow.customDomain)
    ? State.workflow.customDomain
    : (State.workflow.domain || "General");
  setTxt("s4MetaDomain", `Domain: ${activeDom}`);

  const comp = ingestRes?.schema_comparison || [];
  const alignedCount = comp.filter((c) => {
    const st = (c.norm_status || c.status || "").toLowerCase();
    return st === "match" || st === "numeric_compatible";
  }).length;
  setTxt("s4MetaAligned", comp.length > 0 ? `Aligned cols: ${alignedCount}` : "Aligned cols: —");

  const minSupp = parseInt(document.getElementById("cfgMinSupport")?.value || "10", 10);
  const minSplit = Math.max(100, 2 * Math.max(minSupp, 20));
  if (realRows !== null) {
    setTxt("s4MetaSplit", realRows >= minSplit ? "Eval mode: 50/50 split" : "Eval mode: In-sample (exploratory)");
  }

  // If not currently running or showing completed/failed state, ensure pre-run config is visible
  if (!State.isAuditRunning && !State.lastAuditOutcome) {
    resetStep4ToReady();
  }
}

function resetStep4ToReady() {
  const preView = document.getElementById("s4PreRunView");
  const liveStage = document.getElementById("auditProgressBox");
  const pill = document.getElementById("s4StatePill");
  const pillTxt = document.getElementById("s4StatePillText");
  const sub = document.getElementById("s4PageSubtitle");
  const runErr = document.getElementById("runError");

  preView?.classList.remove("hidden");
  liveStage?.classList.add("hidden");
  liveStage?.classList.remove("is-running", "is-completed", "is-partial", "is-failed");
  const sBanner = document.getElementById("s4SuccessBanner");
  if (sBanner) {
    sBanner.classList.add("hidden");
    sBanner.classList.remove("partial");
    sBanner.classList.add("success");
  }
  document.getElementById("s4FailureBanner")?.classList.add("hidden");

  if (pill) pill.className = "s4-state-pill";
  if (pillTxt) pillTxt.textContent = "Ready to run";
  if (sub) sub.textContent = "Avishkar executes one comprehensive authenticity audit across all applicable modules.";
  if (runErr) runErr.textContent = "";
}

function setMetricTile(tileId, valueId, valueText, subId = null, subText = null) {
  const tile = document.getElementById(tileId);
  const valEl = document.getElementById(valueId);
  if (valEl) valEl.textContent = valueText;
  if (tile) tile.classList.toggle("has-value", valueText !== "—" && valueText !== "");
  if (subId && subText !== null) {
    const sEl = document.getElementById(subId);
    if (sEl) sEl.textContent = subText;
  }
}

function renderLiveAuditProgress(progress, fallbackElapsedSec = null, lifecycle = "RUNNING") {
  if (!progress || typeof progress !== "object") return;

  const liveStage = document.getElementById("auditProgressBox");
  const fill = document.getElementById("auditProgressFill");
  const pctBadge = document.getElementById("s4PctBadge");
  const stageEl = document.getElementById("auditStepStatus");
  const elapsedEl = document.getElementById("auditElapsedCounter");
  const pill = document.getElementById("s4StatePill");
  const pillTxt = document.getElementById("s4StatePillText");

  const modStates = progress.modules || {};
  const hasFailedModule = Object.values(modStates).some((s) => String(s).toLowerCase() === "failed");
  const rawLc = String(progress.overall_status || lifecycle || "RUNNING").toUpperCase();
  const isPartial = rawLc === "PARTIALLY COMPLETED" || rawLc === "PARTIAL" || (rawLc === "COMPLETED" && hasFailedModule);
  const normLifecycle = isPartial ? "PARTIALLY COMPLETED" : rawLc;

  if (liveStage) {
    liveStage.classList.remove("hidden", "is-running", "is-completed", "is-partial", "is-failed");
    if (normLifecycle === "PARTIALLY COMPLETED") liveStage.classList.add("is-partial");
    else if (normLifecycle === "COMPLETED") liveStage.classList.add("is-completed");
    else if (normLifecycle === "FAILED") liveStage.classList.add("is-failed");
    else liveStage.classList.add("is-running");
  }

  if (pill && pillTxt) {
    if (normLifecycle === "PARTIALLY COMPLETED") {
      pill.className = "s4-state-pill partial";
      pillTxt.textContent = "Partially Completed";
    } else if (normLifecycle === "COMPLETED") {
      pill.className = "s4-state-pill completed";
      pillTxt.textContent = "Completed";
    } else if (normLifecycle === "FAILED") {
      pill.className = "s4-state-pill failed";
      pillTxt.textContent = "Failed";
    } else {
      pill.className = "s4-state-pill running";
      pillTxt.textContent = "Analyzing";
    }
  }

  const pct = typeof progress.pct === "number" && Number.isFinite(progress.pct)
    ? Math.max(0, Math.min(100, Math.round(progress.pct)))
    : null;
  if (fill && pct !== null) fill.style.width = `${pct}%`;
  if (pctBadge) {
    if (normLifecycle === "FAILED") {
      pctBadge.textContent = "Stopped";
      pctBadge.style.background = "#fdf0ee";
      pctBadge.style.color = "#92201b";
      pctBadge.style.borderColor = "#efc1bb";
    } else if (normLifecycle === "PARTIALLY COMPLETED") {
      pctBadge.textContent = pct !== null ? `${pct}%` : "Partial";
      pctBadge.style.background = "#fef6e4";
      pctBadge.style.color = "#8a5600";
      pctBadge.style.borderColor = "#f0ca7d";
    } else {
      pctBadge.textContent = pct !== null ? `${pct}%` : "—";
      pctBadge.style.background = "";
      pctBadge.style.color = "";
      pctBadge.style.borderColor = "";
    }
  }
  if (stageEl && progress.stage) stageEl.textContent = progress.stage;

  const elapsedVal = typeof progress.elapsed_seconds === "number"
    ? progress.elapsed_seconds
    : fallbackElapsedSec;
  if (elapsedEl) {
    elapsedEl.textContent = (typeof elapsedVal === "number" && Number.isFinite(elapsedVal))
      ? `${elapsedVal.toFixed(1)}s elapsed`
      : "—";
  }

  // Strictly real backend metrics (display "—" until backend reports them; reset stale counts)
  const m = progress.metrics || {};
  const rEl = document.getElementById("s4LiveRealCounts");
  if (rEl) {
    if (m.real_rows !== null && m.real_rows !== undefined) {
      rEl.textContent = `${formatNum(m.real_rows)} rows • ${formatNum(m.aligned_columns ?? 0)} aligned cols`;
    } else {
      rEl.textContent = "—";
    }
  }
  const sEl = document.getElementById("s4LiveSynthCounts");
  if (sEl) {
    if (m.synth_rows !== null && m.synth_rows !== undefined) {
      sEl.textContent = `${formatNum(m.synth_rows)} rows • ${formatNum(m.aligned_columns ?? 0)} aligned cols`;
    } else {
      sEl.textContent = "—";
    }
  }

  const realRole = document.getElementById("s4LiveRealRole");
  const synthRole = document.getElementById("s4LiveSynthRole");
  if (realRole) {
    if (normLifecycle === "FAILED") {
      realRole.textContent = "Stopped on error";
    } else if (m.evaluation_mode === "split_discovery_confirmation") {
      realRole.textContent = `Split: ${formatNum(m.discovery_rows)} discovery / ${formatNum(m.confirmation_rows)} confirm`;
    } else if (m.evaluation_mode === "exploratory_in_sample") {
      realRole.textContent = "In-sample exploratory reference";
    } else if (normLifecycle === "RUNNING") {
      realRole.textContent = "Examining reference dataset";
    } else if (normLifecycle === "PARTIALLY COMPLETED") {
      realRole.textContent = "Completed with partial failure";
    } else if (normLifecycle === "COMPLETED") {
      realRole.textContent = "Evaluation complete";
    } else {
      realRole.textContent = "Waiting to start";
    }
  }
  if (synthRole) {
    if (normLifecycle === "PARTIALLY COMPLETED") synthRole.textContent = "Completed with partial failure";
    else if (normLifecycle === "COMPLETED") synthRole.textContent = "Evaluation complete";
    else if (normLifecycle === "FAILED") synthRole.textContent = "Stopped on error";
    else if (m.aligned_columns !== null && m.aligned_columns !== undefined) synthRole.textContent = `Comparing ${formatNum(m.aligned_columns)} shared features`;
    else synthRole.textContent = "Preparing comparison";
  }

  setMetricTile(
    "s4TileAligned",
    "s4MetricAligned",
    m.aligned_columns !== null && m.aligned_columns !== undefined ? formatNum(m.aligned_columns) : "—"
  );
  setMetricTile(
    "s4TileNumeric",
    "s4MetricNumeric",
    m.numerical_columns !== null && m.numerical_columns !== undefined ? formatNum(m.numerical_columns) : "—"
  );
  const candSub = m.candidates_budget_applied
    ? "Evaluated (budget capped)"
    : (m.candidates_mined !== null && m.candidates_mined !== undefined ? "1D / 2D candidates evaluated" : "1D / 2D candidates");
  setMetricTile(
    "s4TileCandidates",
    "s4MetricCandidates",
    m.candidates_mined !== null && m.candidates_mined !== undefined ? formatNum(m.candidates_mined) : "—",
    "s4MetricCandidatesSub",
    candSub
  );

  if (m.evaluation_mode === "split_discovery_confirmation") {
    setMetricTile("s4TileSplit", "s4MetricSplit", "50 / 50", "s4MetricSplitSub", `${formatNum(m.discovery_rows)} / ${formatNum(m.confirmation_rows)} rows`);
  } else if (m.evaluation_mode === "exploratory_in_sample") {
    setMetricTile("s4TileSplit", "s4MetricSplit", "In-sample", "s4MetricSplitSub", "Exploratory (< split min)");
  } else {
    setMetricTile("s4TileSplit", "s4MetricSplit", "—", "s4MetricSplitSub", "Pending split check");
  }

  // Update 4-Module Execution Timeline strictly from backend progress.modules
  const STATUS_LABEL_MAP = {
    waiting: "Waiting",
    running: "Running",
    completed: "Completed",
    skipped: "Skipped",
    ineligible: "Ineligible",
    failed: "Failed"
  };
  const orderNums = {
    statistical_similarity: "1",
    missing_patterns: "2",
    predictive_performance: "3",
    authenticity_gaps: "4"
  };
  document.querySelectorAll("#s4ModuleTimeline .s4-mod-row").forEach((row) => {
    const key = row.getAttribute("data-mod");
    const st = String(modStates[key] || "waiting").toLowerCase();
    row.className = `s4-mod-row ${st}`;
    const ind = row.querySelector(".s4-mod-indicator");
    if (ind) {
      if (st === "completed") ind.textContent = "✓";
      else if (st === "failed") ind.textContent = "!";
      else if (st === "skipped" || st === "ineligible") ind.textContent = "–";
      else ind.textContent = orderNums[key] || "•";
    }
    const statusPill = row.querySelector(".s4-mod-status-pill");
    if (statusPill) {
      let label = STATUS_LABEL_MAP[st] || st;
      if (key === "predictive_performance" && st === "skipped") label = "Skipped (no target)";
      statusPill.textContent = label;
    }
  });

  // Update Activity Feed strictly from backend progress.events (clear stale entries when empty)
  const events = Array.isArray(progress.events) ? progress.events : [];
  const feedList = document.getElementById("s4ActivityFeed");
  const feedCount = document.getElementById("s4FeedCount");
  if (feedCount) feedCount.textContent = `${events.length} event${events.length === 1 ? "" : "s"}`;
  if (feedList) {
    if (events.length > 0) {
      feedList.innerHTML = events.map((ev) => {
        const tone = ev.tone === "ok" ? "ok" : (ev.tone === "warn" ? "warn" : (ev.tone === "error" ? "error" : ""));
        const tStr = typeof ev.t === "number" ? `${ev.t.toFixed(1)}s` : "—";
        return `<li class="s4-feed-item ${tone}"><span class="s4-feed-time">${escapeHtml(tStr)}</span><span class="s4-feed-dot"></span><span>${escapeHtml(ev.label || "")}</span></li>`;
      }).join("");
      feedList.scrollTop = feedList.scrollHeight;
    } else if (progress.telemetry_source === "reconstructed_summary") {
      feedList.innerHTML = `<li class="s4-feed-item warn"><span class="s4-feed-time">—</span><span class="s4-feed-dot"></span><span>Detailed live event log was not recorded for this older audit session.</span></li>`;
    } else {
      feedList.innerHTML = `<li class="s4-feed-item"><span class="s4-feed-time">0.0s</span><span class="s4-feed-dot"></span><span>Waiting for execution events&hellip;</span></li>`;
    }
  }
}

function _applyOutcomeBanner(finalProgress, totalElapsed, lifecycleLabel) {
  const successBanner = document.getElementById("s4SuccessBanner");
  const successTitle = document.getElementById("s4SuccessTitle");
  const successSub = document.getElementById("s4SuccessSub");
  const subEl = document.getElementById("s4PageSubtitle");
  const modStates = finalProgress?.modules || {};
  const doneMods = Object.values(modStates).filter((s) => s === "completed").length;
  const skipMods = Object.values(modStates).filter((s) => s === "skipped" || s === "ineligible").length;
  const failedModEntries = Object.entries(modStates).filter(([, s]) => s === "failed");
  const isPartial = failedModEntries.length > 0 || String(lifecycleLabel || "").toUpperCase() === "PARTIALLY COMPLETED";
  const modNameMap = {
    statistical_similarity: "Statistical Similarity (M1)",
    missing_patterns: "Missing Patterns (M2)",
    authenticity_gaps: "Authenticity Gaps (M3)",
    predictive_performance: "Predictive Performance (M4)",
  };
  if (successBanner) {
    successBanner.classList.remove("hidden", "success", "partial");
    successBanner.classList.add(isPartial ? "partial" : "success");
  }
  if (successTitle) {
    successTitle.textContent = isPartial ? "Audit partially completed" : "Audit completed successfully";
  }
  if (successSub) {
    const timeNote = (typeof totalElapsed === "number" && Number.isFinite(totalElapsed)) ? ` in ${totalElapsed.toFixed(1)}s` : "";
    const skipNote = skipMods > 0 ? `, ${skipMods} skipped/ineligible` : "";
    if (isPartial) {
      const failNames = failedModEntries.map(([k]) => modNameMap[k] || k).join(", ") || "one or more modules";
      successSub.textContent = `${doneMods} module${doneMods === 1 ? "" : "s"} completed, ${failedModEntries.length || 1} failed (${failNames})${skipNote}${timeNote}. Open the failed tab to review the error.`;
    } else {
      successSub.textContent = `${doneMods} module${doneMods === 1 ? "" : "s"} completed${skipNote}${timeNote}. Results are saved and ready to review.`;
    }
  }
  if (subEl) {
    subEl.textContent = isPartial
      ? "Completed with partial module failure(s). Review module statuses before interpreting results."
      : "All applicable audit modules finished. Review your findings in Step 5.";
  }
  return isPartial;
}

async function hydrateStep4FromSession(sessionId) {
  if (!sessionId || State.isAuditRunning) return;
  try {
    const st = await API.getAuditStatus(sessionId);
    if (State.isAuditRunning || State.activeSessionId !== sessionId) return;
    const lc = String(st?.overall_status || st?.lifecycle_state || "").toUpperCase();
    if (!st || !st.progress || (lc !== "COMPLETED" && lc !== "PARTIALLY COMPLETED" && lc !== "FAILED" && lc !== "RUNNING")) return;
    const preView = document.getElementById("s4PreRunView");
    const progressBox = document.getElementById("auditProgressBox");
    const failureBanner = document.getElementById("s4FailureBanner");
    preView?.classList.add("hidden");
    progressBox?.classList.remove("hidden");
    renderLiveAuditProgress(st.progress, st.duration_seconds ?? null, lc);
    if (lc === "FAILED") {
      document.getElementById("s4SuccessBanner")?.classList.add("hidden");
      const failTitle = document.getElementById("s4FailureTitle");
      const failSub = document.getElementById("s4FailureSub");
      const failStage = st.progress?.failed_stage ? ` during ${st.progress.failed_stage.replace(/_/g, " ")}` : "";
      if (failTitle) failTitle.textContent = `Analysis failed${failStage}`;
      if (failSub) failSub.textContent = st.error_message || st.progress?.stage || "Audit execution stopped on error.";
      failureBanner?.classList.remove("hidden");
      State.lastAuditOutcome = "failed";
    } else if (lc === "COMPLETED" || lc === "PARTIALLY COMPLETED") {
      failureBanner?.classList.add("hidden");
      const displayElapsed = (typeof st.progress?.elapsed_seconds === "number" && Number.isFinite(st.progress.elapsed_seconds))
        ? st.progress.elapsed_seconds
        : (st.duration_seconds ?? null);
      const isPartial = _applyOutcomeBanner(st.progress, displayElapsed, lc);
      State.lastAuditOutcome = isPartial ? "partial" : "completed";
    }
  } catch (_) {}
}

function initAuditExecution() {
  const btnRun = document.getElementById("btnRunAudit");
  const btnViewResults = document.getElementById("btnViewAuditResults");
  const btnS4Mod1 = document.getElementById("btnS4OpenModule1");
  const btnS4Retry = document.getElementById("btnS4RetryAudit");
  const btnS4BackFail = document.getElementById("btnS4BackFromFailure");
  const btnS4BackValFail = document.getElementById("btnS4BackToValFromFailure");
  const btnGoMod1 = document.getElementById("btnGoModule1");
  const btnGoMod2 = document.getElementById("btnGoModule2");
  const btnGoMod3 = document.getElementById("btnGoModule3");
  const btnGoMod4 = document.getElementById("btnGoModule4");
  const btnGoMod5 = document.getElementById("btnGoModule5");
  const btnJumpHistory = document.getElementById("btnJumpHistory");
  const btnStartAnother = document.getElementById("btnStartAnotherAudit");

  if (btnRun) btnRun.addEventListener("click", handleRunAudit);
  if (btnS4Retry) btnS4Retry.addEventListener("click", handleRunAudit);

  if (btnS4BackFail) {
    btnS4BackFail.addEventListener("click", () => {
      State.lastAuditOutcome = null;
      resetStep4ToReady();
    });
  }
  if (btnS4BackValFail) {
    btnS4BackValFail.addEventListener("click", () => {
      State.lastAuditOutcome = null;
      resetStep4ToReady();
      goToWorkflowScreen(3);
    });
  }

  if (btnViewResults) {
    btnViewResults.addEventListener("click", () => goToWorkflowScreen(5));
  }
  if (btnS4Mod1) {
    btnS4Mod1.addEventListener("click", () => switchTab("global-fidelity"));
  }

  if (btnGoMod1) btnGoMod1.addEventListener("click", () => switchTab("global-fidelity"));
  if (btnGoMod2) btnGoMod2.addEventListener("click", () => switchTab("local-coverage"));
  if (btnGoMod3) btnGoMod3.addEventListener("click", () => switchTab("authenticity-gap"));
  if (btnGoMod4) btnGoMod4.addEventListener("click", () => switchTab("downstream-utility"));
  if (btnGoMod5) btnGoMod5.addEventListener("click", () => switchTab("robustness"));

  if (btnJumpHistory) {
    btnJumpHistory.addEventListener("click", () => {
      switchTab("history");
      if (State.activeSessionId) {
        openHistoricalAudit(State.activeSessionId);
      }
    });
  }

  if (btnStartAnother) {
    btnStartAnother.addEventListener("click", () => {
      resetNewAuditWorkspace();
      goToWorkflowScreen(1);
    });
  }

  window.syncRunAnalysisContext = syncRunAnalysisContext;
  window.renderLiveAuditProgress = renderLiveAuditProgress;
}

async function handleRunAudit() {
  if (State.isAuditRunning) return;
  State.isAuditRunning = true;
  State.lastAuditOutcome = null;

  const runError = document.getElementById("runError");
  const preView = document.getElementById("s4PreRunView");
  const progressBox = document.getElementById("auditProgressBox");
  const successBanner = document.getElementById("s4SuccessBanner");
  const failureBanner = document.getElementById("s4FailureBanner");
  const subEl = document.getElementById("s4PageSubtitle");
  const btnRun = document.getElementById("btnRunAudit");
  const btnValProceed = document.getElementById("btnValProceedToAudit");

  if (runError) runError.textContent = "";

  const ingestRes = State.uploadWorkspace.ingestResult;
  if (!ingestRes) {
    if (runError) runError.textContent = "Please upload and validate datasets first.";
    State.isAuditRunning = false;
    return;
  }

  if (State.uploadWorkspace.currentValidationReport && State.uploadWorkspace.currentValidationReport.validation_status === "blocked") {
    if (runError) {
      runError.textContent = "Audit blocked: Resolve mandatory validation issues on Step 3 before running analysis.";
    }
    State.isAuditRunning = false;
    return;
  }

  const colMapping = {};
  document.querySelectorAll(".schema-map-select").forEach((sel) => {
    const realCol = sel.getAttribute("data-real-col");
    const chosenSynthCol = sel.value;
    if (chosenSynthCol && chosenSynthCol !== realCol) {
      colMapping[chosenSynthCol] = realCol;
    }
  });

  const maxDim = parseInt(document.getElementById("cfgMaxDimension")?.value || "2", 10);
  const minSupp = parseInt(document.getElementById("cfgMinSupport")?.value || "10", 10);
  const delta = parseFloat(document.getElementById("cfgDelta")?.value || "0.015");
  const targetCol = document.getElementById("cfgTargetColumn")?.value || null;
  const posLabelWrap = document.getElementById("cfgPositiveLabelWrap");
  const posLabelVal = document.getElementById("cfgPositiveLabel")?.value || "";
  const positiveLabel = (targetCol && posLabelVal !== "") ? posLabelVal : null;
  if (targetCol && posLabelWrap && posLabelWrap.dataset.needsExplicit === "true" && !positiveLabel) {
    if (runError) {
      runError.textContent = `Please select the positive class for binary target '${targetCol}' before running the audit.`;
    }
    State.isAuditRunning = false;
    return;
  }

  if (btnRun) btnRun.disabled = true;
  if (btnValProceed) btnValProceed.disabled = true;

  goToWorkflowScreen(4);
  syncRunAnalysisContext();
  preView?.classList.add("hidden");
  successBanner?.classList.add("hidden");
  failureBanner?.classList.add("hidden");
  progressBox?.classList.remove("hidden");
  if (subEl) subEl.textContent = "Evaluating your datasets across all applicable audit modules.";

  const auditStartTime = Date.now();
  renderLiveAuditProgress({
    stage: "Initiating comprehensive audit...",
    pct: 0,
    modules: {
      statistical_similarity: "waiting",
      missing_patterns: "waiting",
      predictive_performance: targetCol ? "waiting" : "skipped",
      authenticity_gaps: "waiting"
    },
    metrics: {},
    events: []
  }, 0, "RUNNING");

  let elapsedTimer = setInterval(() => {
    if (!State.isAuditRunning) return;
    const elapsedSec = (Date.now() - auditStartTime) / 1000;
    const elapsedEl = document.getElementById("auditElapsedCounter");
    if (elapsedEl) elapsedEl.textContent = `${elapsedSec.toFixed(1)}s elapsed`;
  }, 300);

  try {
    let auditRes = await API.runAudit({
      session_id: ingestRes.session_id,
      column_mapping: Object.keys(colMapping).length > 0 ? colMapping : null,
      max_dimension: maxDim,
      min_support: minSupp,
      equivalence_delta: delta,
      target_column: targetCol,
      positive_label: positiveLabel,
      async_mode: true
    });

    // Lightweight async polling avoids Render/edge proxy 502 timeouts on slow Free Tier audits
    if (auditRes && (auditRes.lifecycle_state === "RUNNING" || auditRes.status === "running")) {
      if (auditRes.progress) {
        renderLiveAuditProgress(auditRes.progress, (Date.now() - auditStartTime) / 1000, "RUNNING");
      }
      let consecutiveErrors = 0;
      const maxPollErrors = 5;
      while (true) {
        await new Promise((resolve) => setTimeout(resolve, 1200));
        let statusRes = null;
        try {
          statusRes = await API.getAuditStatus(ingestRes.session_id);
          consecutiveErrors = 0;
        } catch (pollErr) {
          consecutiveErrors += 1;
          if (consecutiveErrors >= maxPollErrors) {
            throw new Error(`Lost connection while monitoring audit progress: ${pollErr.message}`);
          }
          continue;
        }
        const elapsedSec = (Date.now() - auditStartTime) / 1000;
        const lc = String(statusRes?.lifecycle_state || "").toUpperCase();
        if (statusRes && statusRes.progress) {
          renderLiveAuditProgress(statusRes.progress, elapsedSec, lc || "RUNNING");
        }
        if (lc === "COMPLETED" || statusRes?.status === "completed") {
          auditRes = statusRes;
          break;
        }
        if (lc === "FAILED" || statusRes?.status === "failed") {
          throw new Error(statusRes?.error_message || statusRes?.progress?.stage || "Audit execution failed.");
        }
        if (statusRes?.status === "not_found") {
          throw new Error("Audit session was not found on the server (the server may have restarted). Please re-upload and retry.");
        }
      }
    }

    clearInterval(elapsedTimer);
    const totalElapsed = (Date.now() - auditStartTime) / 1000;

    // Render complete real final backend telemetry (even when audit finished faster than one poll)
    let finalProgress = auditRes.progress || null;
    if (!finalProgress) {
      try {
        const statusFinal = await API.getAuditStatus(ingestRes.session_id);
        finalProgress = statusFinal?.progress || null;
      } catch (_) {}
    }
    const finalOverall = String(auditRes?.overall_status || finalProgress?.overall_status || "COMPLETED").toUpperCase();
    if (finalProgress) {
      renderLiveAuditProgress(finalProgress, totalElapsed, finalOverall);
    }

    const isPartialOutcome = _applyOutcomeBanner(finalProgress, totalElapsed, finalOverall);
    State.lastAuditOutcome = isPartialOutcome ? "partial" : "completed";
    State.activeSessionId = ingestRes.session_id;
    updateActiveSessionChip(ingestRes.session_id);
    await refreshProvenance();

    // Populate Step 5 Results KPIs strictly from real backend response
    const kpis = auditRes.kpis || {};
    const setKpi = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v !== null && v !== undefined ? Number(v).toLocaleString() : "—"; };
    setKpi("kpiDoneTotal", kpis.total_candidates);
    setKpi("kpiDoneMissing", kpis.missing_count);
    setKpi("kpiDoneUnder", kpis.underrepresented_count);
    setKpi("kpiDoneEquiv", kpis.equivalence_count);

    const resFid = document.getElementById("resModuleFidelity");
    const resCov = document.getElementById("resModuleCoverage");
    const resGaps = document.getElementById("resModuleGaps");

    if (resFid) resFid.innerHTML = "Evaluated across aligned numerical &amp; categorical features (Wasserstein, TVD, correlations).";
    if (resCov) resCov.innerHTML = `Mined <strong>${kpis.total_candidates !== undefined ? Number(kpis.total_candidates).toLocaleString() : "—"}</strong> candidate subgroup slices (minimum support ${minSupp}).`;
    if (resGaps) resGaps.innerHTML = `Found <strong>${kpis.missing_count ?? 0}</strong> missing, <strong>${kpis.underrepresented_count ?? 0}</strong> underrepresented, and <strong>${kpis.equivalence_count ?? 0}</strong> equivalent subgroups (FDR q=0.05).`;

    const dlBtn = document.getElementById("btnDownloadAuditReport");
    if (dlBtn) {
      dlBtn.href = `/api/reports/download/local_gap_primary_report.json?session_id=${encodeURIComponent(ingestRes.session_id)}`;
      dlBtn.setAttribute("download", `${ingestRes.session_id}_report.json`);
    }

    const sessionsData = await API.getSessions();
    State.sessions = sessionsData.sessions || [];
    await switchActiveAuditSession(ingestRes.session_id);

    // Unlock Step 5 in stepper without auto-leaving completion state
    State.workflow.maxUnlockedScreen = Math.max(State.workflow.maxUnlockedScreen || 4, 5);
  } catch (err) {
    clearInterval(elapsedTimer);
    State.lastAuditOutcome = "failed";

    let failProgress = null;
    try {
      const statusFail = await API.getAuditStatus(ingestRes.session_id);
      failProgress = statusFail?.progress || null;
    } catch (_) {}

    const elapsedSec = (Date.now() - auditStartTime) / 1000;
    if (failProgress) {
      renderLiveAuditProgress(failProgress, elapsedSec, "FAILED");
    } else {
      renderLiveAuditProgress({
        stage: `Audit failed: ${err.message}`,
        pct: 100,
        modules: {
          statistical_similarity: "failed",
          missing_patterns: "waiting",
          predictive_performance: targetCol ? "waiting" : "skipped",
          authenticity_gaps: "waiting"
        },
        metrics: {},
        events: [{ t: elapsedSec, label: err.message, tone: "error" }]
      }, elapsedSec, "FAILED");
    }

    const failStage = failProgress?.failed_stage ? ` during ${failProgress.failed_stage.replace(/_/g, " ")}` : "";
    const failTitle = document.getElementById("s4FailureTitle");
    const failSub = document.getElementById("s4FailureSub");
    if (failTitle) failTitle.textContent = `Analysis failed${failStage}`;
    if (failSub) failSub.textContent = `${err.message} Your datasets and settings have been preserved so you can retry.`;
    if (subEl) subEl.textContent = "Execution stopped before completion. Review the error below or retry.";
    failureBanner?.classList.remove("hidden");
  } finally {
    clearInterval(elapsedTimer);
    State.isAuditRunning = false;
    if (btnRun) btnRun.disabled = false;
    if (btnValProceed) btnValProceed.disabled = false;
  }
}

function resetNewAuditWorkspace() {
  State.uploadWorkspace.realFile = null;
  State.uploadWorkspace.synthFile = null;
  State.uploadWorkspace.cachedReferencePath = null;
  State.uploadWorkspace.cachedReferenceFilename = null;
  State.uploadWorkspace.hfRepoId = null;
  State.uploadWorkspace.hfFilePath = null;
  State.uploadWorkspace.ingestResult = null;
  State.uploadWorkspace.columnMapping = {};
  State.globalFidelityReport = null;
  State.localRealityCoverageData = null;
  State.authenticityGapData = null;
  State.lastAuditOutcome = null;

  // Clear Step 4 target and positive-class selectors so previous dataset config never leaks
  const _rstTarget = document.getElementById("cfgTargetColumn");
  if (_rstTarget) _rstTarget.innerHTML = `<option value="">— None (skip predictive performance comparison) —</option>`;
  const _rstPosWrap = document.getElementById("cfgPositiveLabelWrap");
  if (_rstPosWrap) { _rstPosWrap.style.display = "none"; _rstPosWrap.dataset.needsExplicit = "false"; _rstPosWrap.dataset.reqKey = ""; }
  const _rstPosSel = document.getElementById("cfgPositiveLabel");
  if (_rstPosSel) _rstPosSel.innerHTML = `<option value="">-- Select positive class --</option>`;
  const _rstPosHint = document.getElementById("cfgPositiveLabelHint");
  if (_rstPosHint) _rstPosHint.textContent = "";

  State.workflow.currentScreen = 1;
  State.workflow.maxUnlockedScreen = 1;
  State.workflow.domain = null;
  State.workflow.customDomain = "";
  State.workflow.path = null;

  // Reset active domain card to Banking
  const domainCards = document.querySelectorAll(".domain-card");
  domainCards.forEach((c) => {
    const isBank = c.getAttribute("data-domain") === "Banking";
    c.classList.toggle("active", isBank);
    c.setAttribute("aria-checked", String(isBank));
  });
  applySelectedDomain("Banking", "", "bank");

  ["fileReal", "fileSynth"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = "";
  });

  ["fileRealBox", "fileSynthBox", "hfCardLoadedBox", "hfSelectedBanner", "auditProgressBox", "vhDetailModal", "s4SuccessBanner", "s4FailureBanner"].forEach((id) => {
    document.getElementById(id)?.classList.add("hidden");
  });
  ["dropzoneReal", "dropzoneSynth"].forEach((id) => {
    document.getElementById(id)?.classList.remove("hidden");
  });
  resetStep4ToReady();
  setInlineUploadError("realUploadError", "");
  setInlineUploadError("synthUploadError", "");
  setInlineUploadError("inspectError", "");
  document.getElementById("otherDomainBar")?.classList.remove("active");
  const auditNameInput = document.getElementById("txtAuditName");
  if (auditNameInput) auditNameInput.value = "";
  updateStep2Readiness();

  const searchInput = document.getElementById("domainSearchInput");
  if (searchInput) searchInput.value = "";

  // Reset reference and synthetic summary cards to clean initial state
  const realFileEl = document.getElementById("valRealFilename");
  const synthFileEl = document.getElementById("valSynthFilename");
  if (realFileEl) realFileEl.textContent = "reference_dataset.csv";
  if (synthFileEl) synthFileEl.textContent = "synthetic_dataset.csv";

  ["statRealRows", "statRealCols", "statRealMissing", "statSynthRows", "statSynthCols", "statSynthMissing"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.textContent = "-";
  });
  ["statRealDuplicates", "statSynthDuplicates"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.textContent = "0";
  });

  const issuesCenter = document.getElementById("valIssuesCenter");
  if (issuesCenter) issuesCenter.innerHTML = "";

  updateHeaderProvenance({
    name: "New Audit Workspace",
    real_file: "None",
    real_rows: 0,
    synth_file: "None"
  });

  goToWorkflowScreen(1);
}

// =============================================================================
// 4. Section 2: Audit History & Saved Results
// =============================================================================
function initHistoryModule() {
  const btnBackToList = document.getElementById("btnHistoryBackToList");
  if (btnBackToList) {
    btnBackToList.addEventListener("click", () => {
      document.getElementById("historyDetailView")?.classList.add("hidden");
      document.getElementById("historyDirectoryView")?.classList.remove("hidden");
      loadHistoryDirectory();
    });
  }

  // Subnavigation rail inside historical audit detail
  const subnavBtns = document.querySelectorAll(".history-subnav-btn");
  subnavBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetSubtab = btn.getAttribute("data-subtab");
      switchHistorySubtab(targetSubtab);
    });
  });
}

async function loadHistoryDirectory() {
  const listEl = document.getElementById("historyAuditsList");
  if (!listEl) return;

  listEl.innerHTML = `<div style="text-align: center; padding: 32px;"><span class="spinner"></span> Loading historical audits...</div>`;

  try {
    const data = await API.getSessions();
    State.sessions = data.sessions || [];

    if (State.sessions.length === 0) {
      listEl.innerHTML = `
        <div class="empty-state-card">
          <div class="empty-state-icon">📁</div>
          <h3 class="empty-state-title">No Audit History Available</h3>
          <p class="empty-state-desc">You have not executed or saved any audits yet. Start a new audit to generate and persist scientific findings.</p>
          <button class="btn btn-primary" onclick="window.switchTab('new-audit')">+ Start New Audit</button>
        </div>
      `;
      return;
    }

    listEl.innerHTML = State.sessions.map((audit) => {
      const isBenchmark = audit.type === "benchmark";
      const statusBadge = isBenchmark
        ? `<span class="session-badge-ref">Precomputed Benchmark</span>`
        : `<span class="session-badge-custom">Completed Audit</span>`;

      const domainBadge = `<span class="chip" style="background: var(--surface-subtle); color: var(--text-main);">Domain: ${escapeHtml(audit.domain || "General")}</span>`;
      const dateText = audit.created_at ? new Date(audit.created_at).toLocaleString() : "Reference Benchmark";

      let sourceText = "";
      if (audit.source_info && audit.source_info.source) {
        sourceText = `Source: ${audit.source_info.source} (${audit.source_info.repo_id || ""})`;
      } else if (audit.real_filename || audit.synth_filename) {
        sourceText = `Files: ${audit.real_filename || "ref"} vs ${audit.synth_filename || "synth"}`;
      } else {
        sourceText = "Bank Marketing Real vs SDV Gaussian Copula Synthetic";
      }

      const kpis = audit.kpis || {};
      const totalCandidates = kpis.total_candidates ? kpis.total_candidates.toLocaleString() : (isBenchmark ? "2,267" : "—");
      const missingCount = kpis.missing_count !== undefined ? kpis.missing_count : (isBenchmark ? "11" : "—");
      const underCount = kpis.underrepresented_count !== undefined ? kpis.underrepresented_count : (isBenchmark ? "4" : "—");
      const equivCount = kpis.equivalence_count !== undefined ? kpis.equivalence_count : (isBenchmark ? "89" : "—");

      return `
        <div class="history-item">
          <div class="history-item-header">
            <div>
              <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
                <span class="history-item-title">${escapeHtml(audit.name)}</span>
                ${statusBadge}
                ${domainBadge}
              </div>
              <div class="history-item-details" style="margin-top: 6px;">
                <span>🕒 ${escapeHtml(dateText)}</span>
                <span>📊 ${escapeHtml(sourceText)}</span>
              </div>
            </div>
            <div class="history-item-actions">
              <a href="/api/reports/download/local_gap_primary_report.json?session_id=${encodeURIComponent(audit.id)}" class="btn btn-outline btn-sm" download>
                <span>📥</span> <span>Report (JSON)</span>
              </a>
              <button class="btn btn-primary btn-sm btn-open-audit" data-id="${escapeHtml(audit.id)}">
                <span>🔬</span> <span>View Results</span>
              </button>
            </div>
          </div>

          <div class="history-kpis-bar">
            <div class="history-kpi-pill">Subgroups Evaluated: <strong>${totalCandidates}</strong></div>
            <div class="history-kpi-pill" style="color: var(--status-missing-text);">Missing: <strong>${missingCount}</strong></div>
            <div class="history-kpi-pill" style="color: var(--status-under-text);">Severe Depletion: <strong>${underCount}</strong></div>
            <div class="history-kpi-pill" style="color: var(--status-equivalence-text);">Proven Equivalent: <strong>${equivCount}</strong></div>
          </div>
        </div>
      `;
    }).join("");

    // Wire "View Results" buttons
    listEl.querySelectorAll(".btn-open-audit").forEach((btn) => {
      btn.addEventListener("click", () => {
        const auditId = btn.getAttribute("data-id");
        openHistoricalAudit(auditId);
      });
    });
  } catch (err) {
    listEl.innerHTML = `<div style="color: #dc2626; padding: 24px;">Failed to load audit history: ${err.message}</div>`;
  }
}

async function openHistoricalAudit(sessionId) {
  const dirView = document.getElementById("historyDirectoryView");
  const detailView = document.getElementById("historyDetailView");

  if (!detailView) return;

  dirView?.classList.add("hidden");
  detailView.classList.remove("hidden");

  try {
    await API.switchSession(sessionId);
    State.activeSessionId = sessionId;
    updateActiveSessionChip(sessionId);
    await refreshProvenance();

    // Populate header details
    const sessionObj = State.sessions.find((s) => s.id === sessionId);
    document.getElementById("historyDetailTitle").textContent = sessionObj ? sessionObj.name : `Audit Session (${sessionId})`;
    document.getElementById("historyDetailDomain").textContent = `Domain: ${sessionObj?.domain || "General"}`;
    document.getElementById("historyDetailDate").textContent = sessionObj?.created_at ? new Date(sessionObj.created_at).toLocaleString() : "Benchmark Demo";

    const datasetsLabel = sessionObj?.real_filename && sessionObj?.synth_filename
      ? `${sessionObj.real_filename} vs ${sessionObj.synth_filename}`
      : "Benchmark Datasets";
    document.getElementById("historyDetailDatasets").textContent = datasetsLabel;

    // Report download button in detail view
    const dlBtn = document.getElementById("btnHistoryDownloadReport");
    if (dlBtn) {
      dlBtn.href = `/api/reports/download/local_gap_primary_report.json?session_id=${encodeURIComponent(sessionId)}`;
      dlBtn.setAttribute("download", `${sessionId}_primary_report.json`);
    }

    // Load High-Level KPIs
    const kpis = await API.getOverviewKPIs(sessionId);
    document.getElementById("histKpiTotal").textContent = formatNum(kpis.total_evaluated ?? kpis.total_candidates);
    document.getElementById("histKpiMissing").textContent = formatNum(kpis.statistically_supported_missing ?? kpis.missing_count);
    document.getElementById("histKpiUnder").textContent = formatNum(kpis.statistically_supported_underrepresented ?? kpis.underrepresented_count);
    document.getElementById("histKpiEquiv").textContent = formatNum(kpis.statistically_supported_equivalence ?? kpis.equivalence_count);

    // Reset data caches for detail views
    document.getElementById("subpanel-local-gaps")?.removeAttribute("data-loaded");
    document.getElementById("subpanel-controlled")?.removeAttribute("data-loaded");
    document.getElementById("utilityContainer")?.removeAttribute("data-loaded");
    document.getElementById("subpanel-fidelity")?.removeAttribute("data-loaded");
    document.getElementById("schemaContainer")?.removeAttribute("data-loaded");

    // Open first subtab (Local Gap Explorer)
    switchHistorySubtab("local-gaps");
  } catch (err) {
    alert(`Could not load audit session: ${err.message}`);
  }
}

function switchHistorySubtab(subtabKey) {
  const subnavBtns = document.querySelectorAll(".history-subnav-btn");
  const subpanels = document.querySelectorAll(".history-subpanel");

  subnavBtns.forEach((btn) => {
    if (btn.getAttribute("data-subtab") === subtabKey) {
      btn.classList.add("active");
    } else {
      btn.classList.remove("active");
    }
  });

  subpanels.forEach((p) => {
    if (p.id === `subpanel-${subtabKey}`) {
      p.classList.remove("hidden");
    } else {
      p.classList.add("hidden");
    }
  });

  if (subtabKey === "local-gaps") {
    loadLocalGapsData();
  } else if (subtabKey === "controlled") {
    loadControlledExperiments();
  } else if (subtabKey === "utility") {
    loadUtilityData();
  } else if (subtabKey === "fidelity") {
    loadGlobalFidelity();
  } else if (subtabKey === "data-prep") {
    loadDataPreparation();
  }
}

// =============================================================================
// 5. Scientific Modules: Local Gap Explorer & Detail Drawer
// =============================================================================
function initLocalGaps() {
  const searchInput = document.getElementById("searchGaps");
  const dimensionSelect = document.getElementById("selectDimension");
  const pageSizeSelect = document.getElementById("selectPageSize");
  const prevBtn = document.getElementById("btnPrevPage");
  const nextBtn = document.getElementById("btnNextPage");
  const pills = document.querySelectorAll("#gapsPillsContainer .filter-pill");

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

  if (dimensionSelect) {
    dimensionSelect.addEventListener("change", (e) => {
      State.localGaps.dimension = e.target.value ? parseInt(e.target.value) : null;
      State.localGaps.page = 1;
      loadLocalGapsData();
    });
  }

  if (pageSizeSelect) {
    pageSizeSelect.addEventListener("change", (e) => {
      State.localGaps.pageSize = parseInt(e.target.value);
      State.localGaps.page = 1;
      loadLocalGapsData();
    });
  }

  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      if (State.localGaps.page > 1) {
        State.localGaps.page -= 1;
        loadLocalGapsData();
      }
    });
  }

  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      State.localGaps.page += 1;
      loadLocalGapsData();
    });
  }

  pills.forEach((p) => {
    p.addEventListener("click", () => {
      pills.forEach((btn) => btn.classList.remove("active"));
      p.classList.add("active");
      State.localGaps.status = p.getAttribute("data-status");
      State.localGaps.page = 1;
      loadLocalGapsData();
    });
  });

  // Table Sorting Headers
  document.querySelectorAll("#gapsTable th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const sortField = th.getAttribute("data-sort");
      if (State.localGaps.sortBy === sortField) {
        State.localGaps.sortOrder = State.localGaps.sortOrder === "asc" ? "desc" : "asc";
      } else {
        State.localGaps.sortBy = sortField;
        State.localGaps.sortOrder = (sortField === "description" || sortField === "status") ? "asc" : "desc";
      }
      loadLocalGapsData();
    });
  });
}

async function loadLocalGapsData() {
  const tbody = document.getElementById("gapsTableBody");
  const pageInfo = document.getElementById("pageInfo");
  const prevBtn = document.getElementById("btnPrevPage");
  const nextBtn = document.getElementById("btnNextPage");

  if (!tbody) return;

  tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 24px;"><span class="spinner"></span> Loading evaluated candidate conjunctions...</td></tr>`;

  try {
    const params = {
      session_id: State.activeSessionId,
      page: State.localGaps.page,
      page_size: State.localGaps.pageSize,
      sort_by: State.localGaps.sortBy,
      sort_order: State.localGaps.sortOrder
    };

    if (State.localGaps.status && State.localGaps.status !== "all") {
      params.status = State.localGaps.status;
    }
    if (State.localGaps.dimension) {
      params.dimension = State.localGaps.dimension;
    }
    if (State.localGaps.search) {
      params.search = State.localGaps.search;
    }

    const res = await API.getLocalGaps(params);
    State.localGaps.data = res;

    renderLocalGapsTable(res.items, tbody, (item) => {
      openSubgroupDrawer(item);
    });

    const total = res.total;
    const start = Math.min((res.page - 1) * res.page_size + 1, total);
    const end = Math.min(res.page * res.page_size, total);

    if (pageInfo) {
      pageInfo.textContent = total > 0
        ? `Showing ${start.toLocaleString()} to ${end.toLocaleString()} of ${total.toLocaleString()} subgroups`
        : "No matching subgroups found.";
    }

    if (prevBtn) prevBtn.disabled = res.page <= 1;
    if (nextBtn) nextBtn.disabled = res.page >= res.total_pages;
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: #dc2626; padding: 24px;">Failed to load local gaps: ${err.message}</td></tr>`;
  }
}

function initDrawer() {
  const closeBtn = document.getElementById("drawerClose");
  const backdrop = document.getElementById("drawerBackdrop");

  if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
  if (backdrop) {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeDrawer();
    });
  }
}

async function openSubgroupDrawer(item) {
  openDrawer();
  const drawerBody = document.getElementById("drawerDetails");
  if (!drawerBody) return;

  drawerBody.innerHTML = `<span class="spinner"></span> Loading subgroup evidence...`;

  try {
    const detail = await API.getLocalGapDetail(item.id, State.activeSessionId);
    drawerBody.innerHTML = `
      <div style="display: flex; flex-direction: column; gap: 16px;">
        <div>
          <div style="font-size: 0.78rem; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Conjunction:</div>
          <div style="font-size: 1.15rem; font-weight: 700; color: var(--text-main); margin-top: 4px;"><code>${detail.description}</code></div>
        </div>

        <div style="display: flex; gap: 8px; flex-wrap: wrap;">
          <span class="chip">Dimension: ${detail.dimension}D</span>
          <span class="chip">Status: ${detail.status}</span>
        </div>

        <div class="kpi-grid" style="grid-template-columns: 1fr 1fr; margin-top: 8px;">
          <div class="kpi-card" style="padding: 12px;">
            <span class="kpi-label">Reference Occurrences</span>
            <span class="kpi-value" style="font-size: 1.3rem;">${detail.reference_count.toLocaleString()}</span>
            <span class="kpi-subtext">Prevalence: ${(detail.reference_prevalence * 100).toFixed(2)}%</span>
          </div>
          <div class="kpi-card" style="padding: 12px;">
            <span class="kpi-label">Synthetic Occurrences</span>
            <span class="kpi-value" style="font-size: 1.3rem;">${detail.synthetic_count.toLocaleString()}</span>
            <span class="kpi-subtext">Prevalence: ${(detail.synthetic_prevalence * 100).toFixed(2)}%</span>
          </div>
        </div>

        <div class="table-card" style="padding: 16px;">
          <div style="font-weight: 700; font-size: 0.92rem; margin-bottom: 8px;">Statistical Inference & Confidence Intervals</div>
          <div style="display: flex; flex-direction: column; gap: 8px; font-size: 0.85rem;">
            <div><strong>Representation Ratio (RR):</strong> ${detail.relative_representation_ratio !== null ? detail.relative_representation_ratio.toFixed(4) : "0.0000 (Completely Missing)"}</div>
            <div><strong>Prevalence Difference ($p_{synth} - p_{ref}$):</strong> ${detail.prevalence_difference !== null ? (detail.prevalence_difference * 100).toFixed(3) + "%" : "—"}</div>
            <div><strong>95% Newcombe Hybrid Score CI:</strong> [${detail.newcombe_difference_ci_lower !== null ? (detail.newcombe_difference_ci_lower * 100).toFixed(2) + "%" : "—"}, ${detail.newcombe_difference_ci_upper !== null ? (detail.newcombe_difference_ci_upper * 100).toFixed(2) + "%" : "—"}]</div>
            <div><strong>Two One-Sided Tests (TOST) Result:</strong> ${detail.tost_equivalent ? "Proven Statistically Equivalent within ±1.5%" : "Equivalence Not Supported"}</div>
            <div><strong>Raw P-Value:</strong> ${formatPValue(detail.gap_p_value_raw)}</div>
            <div><strong>FDR P-Value (Benjamini-Hochberg):</strong> ${formatPValue(detail.gap_p_value_adjusted_bh)}</div>
          </div>
        </div>
      </div>
    `;
  } catch (err) {
    drawerBody.innerHTML = `<div style="color: #dc2626;">Failed to load subgroup details: ${err.message}</div>`;
  }
}

// -----------------------------------------------------------------------------
// Scientific Loaders: Controlled, Utility, Fidelity, Data Prep
// -----------------------------------------------------------------------------
async function loadControlledExperiments() {
  const container = document.getElementById("subpanel-controlled");
  if (!container || container.getAttribute("data-loaded")) return;

  try {
    const res = await API.getControlledKnockouts(State.activeSessionId);
    container.setAttribute("data-loaded", "true");

    if (res.defect_a) {
      document.getElementById("defectAStatus").textContent = res.defect_a.recovered ? "Recovered (100% missing in synthetic)" : "Not Recovered";
      document.getElementById("defectAPValue").textContent = `Adj P-Value: ${formatPValue(res.defect_a.fdr_p_value)}`;
      document.getElementById("defectATVD").textContent = `Global TVD shift: +${res.defect_a.global_tvd_shift} (Undetected by macro metrics)`;
    }
    if (res.defect_b) {
      document.getElementById("defectBStatus").textContent = res.defect_b.recovered ? "Recovered (100% missing in synthetic)" : "Not Recovered";
      document.getElementById("defectBPValue").textContent = `Adj P-Value: ${formatPValue(res.defect_b.fdr_p_value)}`;
      document.getElementById("defectBTVD").textContent = `Global TVD shift: +${res.defect_b.global_tvd_shift} (Macro drift flagged)`;
    }
  } catch (err) {
    console.warn("Controlled experiments load error:", err);
  }
}

function _fmtMetric(val, signed = false) {
  if (typeof val !== "number" || !Number.isFinite(val)) return "Not computed";
  const formatted = val.toFixed(4);
  if (signed && val > 0) return `+${formatted}`;
  return formatted;
}

function _computeDeltaStr(a, b) {
  if (typeof a !== "number" || !Number.isFinite(a) || typeof b !== "number" || !Number.isFinite(b)) {
    return "Not computed";
  }
  return _fmtMetric(a - b, true);
}

function _metricDeltaColor(val) {
  if (typeof val !== "number" || !Number.isFinite(val)) return "#64748b";
  return val < 0 ? "#dc2626" : "#059669";
}

async function loadUtilityData() {
  const container = document.getElementById("utilityContainer");
  if (!container || container.getAttribute("data-loaded")) return;

  try {
    const res = await API.getControlledUtility(State.activeSessionId);
    container.setAttribute("data-loaded", "true");
    renderUtilityChart("utilityChartCanvas", res);

    const utilityTbody = document.getElementById("utilityTableBody");
    if (utilityTbody && res) {
      if (res.status === "failed") {
        const msg = String(res.message || "Downstream utility evaluation failed (e.g., provenance/isolation failure).").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        utilityTbody.innerHTML = `
          <tr style="background: #fef2f2;">
            <td colspan="5" style="color: #991b1b; font-weight: 600; padding: 14px;">
              EVALUATION FAILED — ${msg}
            </td>
          </tr>
        `;
      } else if (res.trtr_baseline && res.tstr_synthetic) {
        const trtr = res.trtr_baseline;
        const tstr = res.tstr_synthetic;
        const diff = res.utility_difference || {};
        utilityTbody.innerHTML = `
          <tr style="background: #ecfdf5;">
            <td style="font-weight: 600;">1. Real Training Data (TRTR Baseline)</td>
            <td class="num">${_fmtMetric(trtr.balanced_accuracy)}</td>
            <td class="num">${_fmtMetric(trtr.macro_f1)}</td>
            <td class="num" style="font-weight: 700;">${_fmtMetric(trtr.roc_auc)}</td>
            <td class="num">${_fmtMetric(trtr.pr_auc)}</td>
          </tr>
          <tr>
            <td style="font-weight: 500;">2. Synthetic Training Data (TSTR Synthetic)</td>
            <td class="num">${_fmtMetric(tstr.balanced_accuracy)}</td>
            <td class="num">${_fmtMetric(tstr.macro_f1)}</td>
            <td class="num">${_fmtMetric(tstr.roc_auc)}</td>
            <td class="num">${_fmtMetric(tstr.pr_auc)}</td>
          </tr>
          <tr style="background: var(--surface-subtle);">
            <td style="font-weight: 600; color: var(--text-secondary);">3. Overall Utility Delta (TSTR &minus; TRTR)</td>
            <td class="num" style="font-weight: 600; color: ${_metricDeltaColor(diff.balanced_accuracy_gap)};">${_fmtMetric(diff.balanced_accuracy_gap, true)}</td>
            <td class="num" style="font-weight: 600; color: ${_metricDeltaColor(diff.macro_f1_gap)};">${_fmtMetric(diff.macro_f1_gap, true)}</td>
            <td class="num" style="font-weight: 700; color: ${_metricDeltaColor(diff.roc_auc_gap)};">${_fmtMetric(diff.roc_auc_gap, true)}</td>
            <td class="num" style="font-weight: 600; color: ${_metricDeltaColor(diff.pr_auc_gap)};">${_fmtMetric(diff.pr_auc_gap, true)}</td>
          </tr>
        `;
      } else if (res.real_benchmark_trtr && res.synthetic_baseline_tstr) {
        const bTRTR = res.real_benchmark_trtr;
        const bControl = res.synthetic_baseline_tstr;
        const b2D = res.synthetic_knockout_2d;
        const b1D = res.synthetic_knockout_1d;
        const rows = [
          `<tr style="background: #ecfdf5;">
            <td style="font-weight: 600;">1. Real Training Data (TRTR Benchmark)</td>
            <td class="num">${_fmtMetric(bTRTR.balanced_accuracy_mean)} &plusmn; ${_fmtMetric(bTRTR.balanced_accuracy_std)}</td>
            <td class="num">${_fmtMetric(bTRTR.macro_f1_mean)} &plusmn; ${_fmtMetric(bTRTR.macro_f1_std)}</td>
            <td class="num" style="font-weight: 700;">${_fmtMetric(bTRTR.roc_auc_mean)} &plusmn; ${_fmtMetric(bTRTR.roc_auc_std)}</td>
            <td class="num">${_fmtMetric(bTRTR.pr_auc_mean)} &plusmn; ${_fmtMetric(bTRTR.pr_auc_std)}</td>
          </tr>`,
          `<tr>
            <td style="font-weight: 500;">2. Synthetic Control Baseline (TSTR)</td>
            <td class="num">${_fmtMetric(bControl.balanced_accuracy_mean)} &plusmn; ${_fmtMetric(bControl.balanced_accuracy_std)}</td>
            <td class="num">${_fmtMetric(bControl.macro_f1_mean)} &plusmn; ${_fmtMetric(bControl.macro_f1_std)}</td>
            <td class="num">${_fmtMetric(bControl.roc_auc_mean)} &plusmn; ${_fmtMetric(bControl.roc_auc_std)}</td>
            <td class="num">${_fmtMetric(bControl.pr_auc_mean)} &plusmn; ${_fmtMetric(bControl.pr_auc_std)}</td>
          </tr>`,
        ];
        if (b2D) {
          rows.push(`<tr>
            <td style="font-weight: 500;">3. Synthetic 2D Knockout (TSTR-2D-Gap)</td>
            <td class="num">${_fmtMetric(b2D.balanced_accuracy_mean)}</td>
            <td class="num">${_fmtMetric(b2D.macro_f1_mean)}</td>
            <td class="num" style="color: #d97706; font-weight: 600;">${_fmtMetric(b2D.roc_auc_mean)} (${_computeDeltaStr(b2D.roc_auc_mean, bControl.roc_auc_mean)})</td>
            <td class="num">${_fmtMetric(b2D.pr_auc_mean)} (${_computeDeltaStr(b2D.pr_auc_mean, bControl.pr_auc_mean)})</td>
          </tr>`);
        }
        if (b1D) {
          rows.push(`<tr>
            <td style="font-weight: 500;">4. Synthetic 1D Knockout (TSTR-1D-Gap)</td>
            <td class="num">${_fmtMetric(b1D.balanced_accuracy_mean)}</td>
            <td class="num">${_fmtMetric(b1D.macro_f1_mean)}</td>
            <td class="num" style="color: #dc2626; font-weight: 600;">${_fmtMetric(b1D.roc_auc_mean)} (${_computeDeltaStr(b1D.roc_auc_mean, bControl.roc_auc_mean)})</td>
            <td class="num">${_fmtMetric(b1D.pr_auc_mean)} (${_computeDeltaStr(b1D.pr_auc_mean, bControl.pr_auc_mean)})</td>
          </tr>`);
        }
        utilityTbody.innerHTML = rows.join("");
      } else {
        utilityTbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: #64748b; padding: 16px;">Benchmark data unavailable</td></tr>`;
      }
    }
  } catch (err) {
    console.warn("Utility data load error:", err);
  }
}

async function loadGlobalFidelity() {
  const container = document.getElementById("subpanel-fidelity");
  if (!container || container.getAttribute("data-loaded")) return;

  try {
    const res = await API.getGlobalFidelity(State.activeSessionId);
    container.setAttribute("data-loaded", "true");

    renderTvdChart("tvdChartCanvas", res.categorical_tvd || {});

    const wassTbody = document.getElementById("wassersteinTableBody");
    if (wassTbody && res.numerical_metrics) {
      wassTbody.innerHTML = res.numerical_metrics.map((nm) => {
        const normW = nm.holdout_std ? (nm.wasserstein_distance / nm.holdout_std) : 0;
        let badgeHtml = '<span class="badge-match">Preserved</span>';
        if (normW >= 0.3) {
          badgeHtml = '<span class="badge-high">High Divergence</span>';
        } else if (normW >= 0.1) {
          badgeHtml = '<span class="badge-warn" style="background: rgba(245,158,11,0.15); color: #f59e0b; padding: 2px 8px; border-radius: 4px; font-size: 0.75rem;">Moderate Shift</span>';
        }
        return `
        <tr>
          <td style="font-weight: 500;">${nm.column}</td>
          <td class="num">${nm.wasserstein_distance.toFixed(4)}</td>
          <td class="num">${normW.toFixed(3)}</td>
          <td>${badgeHtml}</td>
        </tr>
      `;}).join("");
    }

    // Pairwise Association Shifts Table
    const assocTbody = document.getElementById("associationTableBody");
    if (assocTbody) {
      if (res.association_metrics && res.association_metrics.length > 0) {
        assocTbody.innerHTML = res.association_metrics.map((am) => {
          const shift = am.absolute_difference != null ? am.absolute_difference.toFixed(4) : "—";
          const realVal = am.real_value != null ? am.real_value.toFixed(4) : "—";
          const synthVal = am.synthetic_value != null ? am.synthetic_value.toFixed(4) : "—";
          let badge = '<span class="badge-match">Aligned</span>';
          if (am.absolute_difference != null && am.absolute_difference > 0.15) {
            badge = '<span class="badge-high">Large Shift</span>';
          } else if (am.absolute_difference != null && am.absolute_difference > 0.05) {
            badge = '<span class="badge-warn" style="background: rgba(245,158,11,0.15); color: #f59e0b; padding: 2px 8px; border-radius: 4px; font-size: 0.75rem;">Shift</span>';
          }
          return `
            <tr>
              <td style="font-weight: 500;">${am.column1} &times; ${am.column2}</td>
              <td style="font-size: 0.8rem; color: var(--text-secondary);">${am.metric_type}</td>
              <td class="num">${realVal}</td>
              <td class="num">${synthVal}</td>
              <td class="num font-bold">${shift}</td>
              <td>${badge}</td>
            </tr>
          `;
        }).join("");
      } else {
        assocTbody.innerHTML = '<tr><td colspan="6" style="text-align: center; color: var(--text-muted); padding: 16px;">No pairwise association shifts computed for this dataset.</td></tr>';
      }
    }

    // Sentinel Analysis
    const sentinelCard = document.getElementById("sentinelAnalysisCard");
    if (sentinelCard) {
      if (res.sentinel_analysis && Object.keys(res.sentinel_analysis).length > 0 && res.sentinel_analysis.column) {
        sentinelCard.style.display = "";
        const s = res.sentinel_analysis;
        const sentHoldout = document.getElementById("sentHoldoutPrev");
        if (sentHoldout) sentHoldout.textContent = `${s.holdout_prevalence}%`;
        const sentSynth = document.getElementById("sentSynthPrev");
        if (sentSynth) sentSynth.textContent = `${s.synthetic_prevalence}% (${s.prevalence_drop_percent > 0 ? '-' : ''}${s.prevalence_drop_percent}% collapse)`;
        const sentInv = document.getElementById("sentInvalidPrev");
        if (sentInv) sentInv.textContent = `${s.invalid_domain_values_percent}% (${s.invalid_domain_values_count} rows)`;
      } else {
        sentinelCard.style.display = "none";
      }
    }
  } catch (err) {
    console.warn("Global fidelity load error:", err);
  }
}

async function loadDataPreparation() {
  const container = document.getElementById("schemaContainer");
  if (!container || container.getAttribute("data-loaded")) return;

  try {
    const res = await API.getDataPreparation(State.activeSessionId);
    container.setAttribute("data-loaded", "true");

    const trainProf = res.train_profile;
    const holdoutProf = res.holdout_profile;

    document.getElementById("trainShape").textContent = `${trainProf.row_count.toLocaleString()} rows × ${trainProf.column_count} cols`;
    document.getElementById("trainNulls").textContent = `${trainProf.explicit_nulls} cells`;
    document.getElementById("trainDups").textContent = `${trainProf.duplicate_rows} rows`;

    document.getElementById("holdoutShape").textContent = `${holdoutProf.row_count.toLocaleString()} rows × ${holdoutProf.column_count} cols`;
    document.getElementById("holdoutNulls").textContent = `${holdoutProf.explicit_nulls} cells`;
    document.getElementById("holdoutDups").textContent = `${holdoutProf.duplicate_rows} rows`;

    const schemaTbody = document.getElementById("schemaTableBody");
    if (schemaTbody && res.schema) {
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

    const previewTbody = document.getElementById("trainPreviewBody");
    if (previewTbody && res.train_preview && res.train_preview.length > 0) {
      const cols = Object.keys(res.train_preview[0]);
      document.getElementById("trainPreviewHead").innerHTML = `<tr>${cols.map((c) => `<th>${c}</th>`).join("")}</tr>`;
      previewTbody.innerHTML = res.train_preview.map((row) => `
        <tr>${cols.map((c) => `<td>${row[c] !== null && row[c] !== undefined ? row[c] : "<em>null</em>"}</td>`).join("")}</tr>
      `).join("");
    }
  } catch (err) {
    console.warn("Data preparation load error:", err);
  }
}

// =============================================================================
// MODULE 1: GLOBAL FIDELITY CONTROLLER & INTERACTIONS
// =============================================================================

let gfiCurrentFeatureIndex = 0;
let gfiFeatureList = [];

export function initGlobalFidelity() {
  // Navigation / Breadcrumbs
  const breadcrumbHome = document.getElementById("gfiBreadcrumbHome");
  if (breadcrumbHome) {
    breadcrumbHome.addEventListener("click", (e) => {
      e.preventDefault();
      switchTab("new-audit");
    });
  }

  // Feature Select Dropdown & Next/Prev Controls
  const featSelect = document.getElementById("gfiFeatureSelect");
  if (featSelect) {
    featSelect.addEventListener("change", (e) => {
      const featName = e.target.value;
      gfiCurrentFeatureIndex = gfiFeatureList.indexOf(featName);
      updateSelectedFeatureDistribution(featName);
    });
  }

  const btnPrev = document.getElementById("btnGfiPrevFeature");
  if (btnPrev) {
    btnPrev.addEventListener("click", () => {
      if (gfiFeatureList.length === 0) return;
      gfiCurrentFeatureIndex = (gfiCurrentFeatureIndex - 1 + gfiFeatureList.length) % gfiFeatureList.length;
      const featName = gfiFeatureList[gfiCurrentFeatureIndex];
      if (featSelect) featSelect.value = featName;
      updateSelectedFeatureDistribution(featName);
    });
  }

  const btnNext = document.getElementById("btnGfiNextFeature");
  if (btnNext) {
    btnNext.addEventListener("click", () => {
      if (gfiFeatureList.length === 0) return;
      gfiCurrentFeatureIndex = (gfiCurrentFeatureIndex + 1) % gfiFeatureList.length;
      const featName = gfiFeatureList[gfiCurrentFeatureIndex];
      if (featSelect) featSelect.value = featName;
      updateSelectedFeatureDistribution(featName);
    });
  }

  // Modals & Action Buttons
  const btnDetailedStats = document.getElementById("btnGfiDetailedStats");
  if (btnDetailedStats) {
    btnDetailedStats.addEventListener("click", () => {
      const featName = gfiFeatureList[gfiCurrentFeatureIndex];
      showGfiDetailedStatsModal(featName);
    });
  }

  const btnToggleTech = document.getElementById("btnGfiToggleTechDetails");
  if (btnToggleTech) {
    btnToggleTech.addEventListener("click", () => {
      const panel = document.getElementById("gfiTechDetailsPanel");
      const chevron = document.getElementById("gfiTechDetailsChevron");
      if (panel) {
        const isHidden = panel.style.display === "none";
        panel.style.display = isHidden ? "flex" : "none";
        if (chevron) chevron.textContent = isHidden ? "▾" : "▸";
      }
    });
  }

  const btnViewAllAssoc = document.getElementById("btnGfiViewAllAssoc");
  if (btnViewAllAssoc) {
    btnViewAllAssoc.addEventListener("click", () => {
      showGfiAllRelationshipsModal();
    });
  }

  const btnViewAllRules = document.getElementById("btnGfiViewAllRules");
  if (btnViewAllRules) {
    btnViewAllRules.addEventListener("click", () => {
      showGfiAllRulesModal();
    });
  }

  const btnViewAllFindings = document.getElementById("btnGfiViewAllFindings");
  if (btnViewAllFindings) {
    btnViewAllFindings.addEventListener("click", () => {
      showGfiFindingsModal();
    });
  }

  // Modal Backdrop and Close
  const modalClose = document.getElementById("gfiModalClose");
  const modalBackdrop = document.getElementById("gfiModalBackdrop");
  if (modalClose) {
    modalClose.addEventListener("click", closeGfiModal);
  }
  if (modalBackdrop) {
    modalBackdrop.addEventListener("click", (e) => {
      if (e.target === modalBackdrop) closeGfiModal();
    });
  }

  // Export Report Button
  const btnExport = document.getElementById("btnGfiExportReport");
  if (btnExport) {
    btnExport.addEventListener("click", exportGlobalFidelityReport);
  }

  // Dataset Select Dropdown
  const datasetSelect = document.getElementById("gfiDatasetSelect");
  if (datasetSelect) {
    datasetSelect.addEventListener("change", (e) => {
      switchActiveAuditSession(e.target.value);
    });
  }

  // Initial load if panel is active
  if (document.getElementById("panel-global-fidelity")?.classList.contains("active")) {
    loadGlobalFidelityDashboard(State.activeSessionId || "benchmark");
  }
}

let _gfiLoadSeq = 0;

export async function loadGlobalFidelityDashboard(sessionId = "benchmark") {
  const panel = document.getElementById("panel-global-fidelity");
  if (!panel) return;
  const loadSeq = ++_gfiLoadSeq;

  try {
    const report = await API.getGlobalFidelitySummary(sessionId);
    if (loadSeq !== _gfiLoadSeq) return;
    if (!report || report.error) {
      throw new Error(report?.message || report?.error || "Failed to load Global Fidelity analytical metrics.");
    }
    State.globalFidelityReport = report;

    // 1. Top Bar & Dataset Dropdown
    updateGfiTopBar(report, sessionId);

    // 2. Executive Statistical Audit Summary Banner
    updateGfiScoreBanner(report);

    // 3. Section 1: Audit Summary Cards
    updateGfiAuditSummary(report.audit_summary);

    // 4. Section 2: Feature Distribution
    updateGfiFeatureList(report.feature_distributions);

    // 5. Section 3: Feature Relationships Table
    updateGfiRelationshipsTable(report.feature_relationships);

    // 6. Section 4: Data Integrity Strip & Table
    updateGfiDataIntegrity(report.data_integrity);

    // 7. Section 5: Validation & Reliability List
    updateGfiValidationList(report.validation_reliability);

    // 8. Section 6: Key Findings
    updateGfiFindingsList(report.key_findings);

  } catch (err) {
    console.error("Failed to load Global Fidelity dashboard:", err);

    const limitationAlert = document.getElementById("gfiLimitationAlert");
    if (limitationAlert && loadSeq === _gfiLoadSeq) {
      limitationAlert.innerHTML = `<strong>Error loading Global Fidelity:</strong> ${escapeHtml(err.message || "Failed to load analytical metrics.")}`;
    }
  }
}

function updateGfiTopBar(report, sessionId) {
  const summary = report.audit_summary || {};
  const datasetSelect = document.getElementById("gfiDatasetSelect");
  if (datasetSelect) {
    const sessions = State.sessions || [];
    let optionsHtml = `<option value="benchmark" ${sessionId === "benchmark" ? "selected" : ""}>Bank Marketing (bank-full)</option>`;
    sessions.forEach((s) => {
      const sid = s.id || s.session_id;
      if (sid !== "benchmark") {
        optionsHtml += `<option value="${sid}" ${sid === sessionId ? "selected" : ""}>${s.name || sid}</option>`;
      }
    });
    datasetSelect.innerHTML = optionsHtml;
  }

  const runDateEl = document.getElementById("gfiRunDate");
  if (runDateEl && summary.run_date) {
    runDateEl.textContent = summary.run_date;
  }

  const statusPill = document.getElementById("gfiStatusPill");
  if (statusPill && summary.status) {
    statusPill.textContent = summary.status;
  }

  const durationPill = document.getElementById("gfiDurationPill");
  if (durationPill && summary.duration) {
    durationPill.textContent = `⏱ ${summary.duration}`;
  }
}

function updateGfiScoreBanner(report) {
  if (!report) return;

  const exec = report.executive_summary || {};
  const gfi = report.global_fidelity_index || {};
  const summary = report.audit_summary || {};

  const execTitle = document.getElementById("gfiExecTitle");
  if (execTitle) {
    execTitle.textContent = "Overall Similarity";
  }

  const execDist = document.getElementById("gfiExecDistSummary");
  if (execDist) {
    const dists = Object.values(report.feature_distributions || {});
    const needsReview = dists.filter((f) => {
      if (f.type === "numerical") return f.normalized_wasserstein_distance !== null && f.normalized_wasserstein_distance !== undefined && Number(f.normalized_wasserstein_distance) >= 0.15;
      return f.tvd !== null && f.tvd !== undefined && Number(f.tvd) >= 0.10;
    }).length;
    if (dists.length > 0) {
      execDist.textContent = needsReview === 0
        ? `All ${dists.length} columns closely match the real dataset.`
        : `${needsReview} of ${dists.length} columns show noticeable differences.`;
    } else {
      execDist.textContent = exec.distributions_summary || "No column comparisons available.";
    }
  }

  const execRel = document.getElementById("gfiExecRelSummary");
  if (execRel) {
    const rels = report.feature_relationships || [];
    if (rels.length > 0) {
      let shifted = 0;
      let slight = 0;
      let preserved = 0;
      let hasStatus = false;
      rels.forEach((r) => {
        const st = String(r.status || "").trim().toLowerCase();
        if (st) hasStatus = true;
        if (st === "shifted") shifted += 1;
        else if (st === "slight shift") slight += 1;
        else if (st === "preserved") preserved += 1;
      });
      if (hasStatus) {
        if (shifted === 0 && slight === 0) {
          execRel.textContent = `All ${rels.length} column relationships are closely preserved.`;
        } else {
          execRel.textContent = `${shifted} of ${rels.length} relationships shifted (${slight} slight shift, ${preserved} preserved).`;
        }
      } else {
        const diffCount = rels.filter((r) => r.absolute_difference !== null && r.absolute_difference !== undefined && Number(r.absolute_difference) >= 0.10).length;
        execRel.textContent = diffCount === 0
          ? `All ${rels.length} column relationships are closely preserved.`
          : `${diffCount} of ${rels.length} column relationships differ.`;
      }
    } else {
      execRel.textContent = exec.relationships_summary || "No relationship comparisons available.";
    }
  }

  const execInteg = document.getElementById("gfiExecIntegSummary");
  if (execInteg) {
    const integ = report.data_integrity || {};
    const total = Number(integ.total_rules || 0);
    const passed = Number(integ.passed || 0);
    const issues = Number(integ.with_violations || 0);
    if (total > 0) {
      execInteg.textContent = issues === 0
        ? `All ${total} data checks passed.`
        : `${passed} of ${total} passed · ${issues} ${issues === 1 ? "issue" : "issues"} found.`;
    } else {
      execInteg.textContent = "No custom data checks configured for this dataset.";
    }
  }

  const execStatus = document.getElementById("gfiExecAuditStatus");
  const topStatusPill = document.getElementById("gfiStatusPill");
  const critForBadge = report.critical_defects || (gfi && gfi.critical_defects) || null;
  const hasCritForBadge = Boolean(critForBadge && critForBadge.has_critical_defects);
  if (execStatus) {
    execStatus.textContent = hasCritForBadge ? "Review Recommended" : (summary.status || "Completed");
    if (hasCritForBadge) {
      execStatus.style.background = "#fef3c7";
      execStatus.style.color = "#92400e";
      execStatus.style.borderColor = "#fcd34d";
    } else {
      execStatus.style.background = "";
      execStatus.style.color = "";
      execStatus.style.borderColor = "";
    }
  }
  if (topStatusPill) {
    topStatusPill.textContent = hasCritForBadge ? "Review Recommended" : "Completed";
    if (hasCritForBadge) {
      topStatusPill.style.background = "#fef3c7";
      topStatusPill.style.color = "#92400e";
      topStatusPill.style.borderColor = "#fcd34d";
    } else {
      topStatusPill.style.background = "";
      topStatusPill.style.color = "";
      topStatusPill.style.borderColor = "";
    }
  }

  const limitationAlert = document.getElementById("gfiLimitationAlert");
  if (limitationAlert) {
    const score = typeof gfi === "number" ? gfi : (gfi && typeof gfi.score === "number" ? gfi.score : null);
    const crit = report.critical_defects || (gfi && gfi.critical_defects) || null;
    const hasCrit = Boolean(crit && crit.has_critical_defects);
    const maxMiss = report.max_missing_rate_diff ?? (gfi && gfi.max_missing_rate_diff);
    const missNote = (typeof maxMiss === "number" && Number.isFinite(maxMiss) && maxMiss >= 0.05)
      ? ` Missing-value rate shift up to ${(maxMiss * 100).toFixed(1)}% (not included in score).`
      : "";
    if (score !== null && Number.isFinite(score)) {
      limitationAlert.textContent = hasCrit
        ? `Similarity score: ${score.toFixed(1)} / 100 (average only, not % authenticity) — severe column, relationship, missingness, or check issues were detected separately.${missNote}`
        : `Similarity score: ${score.toFixed(1)} / 100 — average across columns (not % authenticity; missing values, local groups, and data checks are audited separately).${missNote}`;
    } else {
      limitationAlert.textContent = "Summary of differences found between your real and synthetic datasets.";
    }
  }


}

function updateGfiAuditSummary(summary) {
  if (!summary) return;

  const realRec = document.getElementById("gfiRealRecords");
  if (realRec) realRec.textContent = formatNum(summary.real_records);
  const realSub = document.getElementById("gfiRealRecordsSub");
  if (realSub) realSub.textContent = "Real data";

  const synthRec = document.getElementById("gfiSynthRecords");
  if (synthRec) synthRec.textContent = formatNum(summary.synthetic_records);
  const synthSub = document.getElementById("gfiSynthRecordsSub");
  if (synthSub) synthSub.textContent = "Synthetic data";

  const featsAnalyzed = document.getElementById("gfiFeaturesAnalyzed");
  if (featsAnalyzed) featsAnalyzed.textContent = formatNum(summary.features_analyzed);
  const featsSub = document.getElementById("gfiFeaturesSub");
  if (featsSub) {
    const numC = summary.numerical_features_count || 0;
    const catC = summary.categorical_features_count || 0;
    featsSub.textContent = `${numC} numeric · ${catC} category`;
  }

  const integRules = document.getElementById("gfiIntegrityRules");
  const integTotal = summary.integrity_rules_count || 0;
  const integPassed = summary.integrity_rules_passed || 0;
  if (integRules) integRules.textContent = integTotal > 0 ? `${integPassed} / ${integTotal}` : "0";
  const integSub = document.getElementById("gfiIntegritySub");
  if (integSub) {
    const v = summary.integrity_rules_violations || 0;
    integSub.textContent = integTotal > 0 ? (v === 0 ? "All checks passed" : `${v} ${v === 1 ? "issue" : "issues"} found`) : "No checks configured";
  }
}

function updateGfiFeatureList(distMap) {
  if (!distMap) return;

  gfiFeatureList = Object.keys(distMap);
  const select = document.getElementById("gfiFeatureSelect");
  if (select) {
    select.innerHTML = gfiFeatureList.map((name) => {
      const feat = distMap[name];
      const typeTag = feat.type === "numerical" ? "num" : "cat";
      return `<option value="${name}">${name} (${typeTag})</option>`;
    }).join("");

    if (gfiFeatureList.length > 0) {
      gfiCurrentFeatureIndex = 0;
      select.value = gfiFeatureList[0];
      updateSelectedFeatureDistribution(gfiFeatureList[0]);
    }
  }
}

export function updateSelectedFeatureDistribution(featName) {
  const distMap = State.globalFidelityReport?.feature_distributions;
  if (!distMap || !distMap[featName]) return;

  const feat = distMap[featName];
  const isNumerical = feat.type === "numerical";

  const featNameEl = document.getElementById("gfiFeatName");
  if (featNameEl) featNameEl.textContent = feat.name;

  const chartFeatName = document.getElementById("gfiChartFeatName");
  if (chartFeatName) chartFeatName.textContent = feat.name;

  const featTypeEl = document.getElementById("gfiFeatType");
  if (featTypeEl) {
    featTypeEl.textContent = isNumerical ? "(Numerical)" : "(Categorical)";
    featTypeEl.className = `gfi-feat-type ${isNumerical ? "" : "categorical"}`;
  }

  const compContext = document.getElementById("gfiComparisonContext");
  if (compContext) {
    compContext.textContent = feat.comparison_context || (isNumerical 
      ? `Comparing empirical central tendency, spread, and histogram distribution of '${feat.name}' between Real Reference baseline and Synthetic dataset.`
      : `Comparing category proportions and Total Variation Distance of '${feat.name}' between Real Reference baseline and Synthetic dataset.`);
  }

  const stat1Label = document.getElementById("gfiStat1Label");
  const stat1Val = document.getElementById("gfiStat1Val");
  const stat2Label = document.getElementById("gfiStat2Label");
  const stat2Val = document.getElementById("gfiStat2Val");
  const stat3Label = document.getElementById("gfiStat3Label");
  const stat3Val = document.getElementById("gfiStat3Val");
  const stat4Label = document.getElementById("gfiStat4Label");
  const stat4Val = document.getElementById("gfiStat4Val");

  const diffLabel = document.getElementById("gfiDiffLabel");
  const diffVal = document.getElementById("gfiDiffVal");
  const diffBadge = document.getElementById("gfiDiffBadge");
  const diffCard = document.getElementById("gfiDiffCard");
  const diffExpl = document.getElementById("gfiDiffExplanation");
  const whatTellsYouText = document.getElementById("gfiWhatTellsYouText");
  const techDetailsPanel = document.getElementById("gfiTechDetailsPanel");

  const d = feat.detailed_stats || {};
  const unit = feat.difference_unit || "";

  if (isNumerical) {
    if (stat1Label) stat1Label.textContent = `Average ${feat.name}`;
    if (stat1Val) stat1Val.textContent = feat.real_mean !== null ? Number(feat.real_mean).toFixed(2) + unit : "—";
    if (stat2Val) stat2Val.textContent = feat.synthetic_mean !== null ? Number(feat.synthetic_mean).toFixed(2) + unit : "—";
    if (stat3Label) stat3Label.textContent = `Middle ${feat.name}`;
    if (stat3Val) stat3Val.textContent = d.real_median !== undefined && d.real_median !== null ? Number(d.real_median).toFixed(2) + unit : "—";
    if (stat4Val) stat4Val.textContent = d.synthetic_median !== undefined && d.synthetic_median !== null ? Number(d.synthetic_median).toFixed(2) + unit : "—";

    const wDist = feat.wasserstein_distance !== null ? Number(feat.wasserstein_distance).toFixed(2) : null;
    const normW = feat.normalized_wasserstein_distance !== null && feat.normalized_wasserstein_distance !== undefined ? Number(feat.normalized_wasserstein_distance) : null;
    const meanDiff = feat.mean_difference !== null ? Number(feat.mean_difference).toFixed(2) : null;
    const needsReview = normW !== null ? normW >= 0.15 : false;

    if (diffBadge) {
      diffBadge.textContent = normW === null ? "Measured" : (needsReview ? "Needs Review" : "Close Match");
      diffBadge.className = "gfi-diff-badge";
      diffBadge.style.background = normW === null ? "#eef4f3" : (needsReview ? "#fdf6e7" : "#ecf6f1");
      diffBadge.style.color = normW === null ? "#14524c" : (needsReview ? "#8a510c" : "#0a5136");
      diffBadge.style.border = `1px solid ${normW === null ? "#bfd8d5" : (needsReview ? "#eed3a1" : "#b6d8c7")}`;
    }

    if (whatTellsYouText) {
      if (normW === null) {
        whatTellsYouText.textContent = `Compare the real and synthetic values for '${feat.name}' in the chart and table below.`;
      } else if (needsReview) {
        whatTellsYouText.textContent = `The synthetic dataset shows a noticeably different distribution for '${feat.name}'.`;
      } else {
        whatTellsYouText.textContent = `The synthetic dataset closely matches the real distribution for '${feat.name}'.`;
      }
    }

    // Technical details preserved strictly inside collapsed panel
    if (techDetailsPanel) {
      techDetailsPanel.innerHTML = `
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Mean Difference</div>
          <div class="gfi-tech-def">Real: <strong>${feat.real_mean ?? '—'}${unit}</strong> | Synthetic: <strong>${feat.synthetic_mean ?? '—'}${unit}</strong>${meanDiff !== null ? ` (Shift: ${Number(meanDiff) > 0 ? '+' : ''}${meanDiff}${unit})` : ''}</div>
        </div>
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Median &amp; IQR</div>
          <div class="gfi-tech-def">Real median: <strong>${d.real_median ?? '—'}${unit}</strong> (IQR: ${d.real_iqr ?? '—'}) | Synthetic median: <strong>${d.synthetic_median ?? '—'}${unit}</strong> (IQR: ${d.synthetic_iqr ?? '—'})</div>
        </div>
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Std Dev &amp; Range</div>
          <div class="gfi-tech-def">Real SD: <strong>${d.real_std ?? '—'}</strong> [${d.real_min ?? '—'}, ${d.real_max ?? '—'}] | Synthetic SD: <strong>${d.synthetic_std ?? '—'}</strong> [${d.synthetic_min ?? '—'}, ${d.synthetic_max ?? '—'}]</div>
        </div>
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Wasserstein-1 Distance</div>
          <div class="gfi-tech-def"><strong>${wDist ?? '—'}${unit}</strong> (Normalized: <strong>${normW !== null ? normW.toFixed(4) : '—'}</strong>)</div>
        </div>
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Missing Values</div>
          <div class="gfi-tech-def">Real: <strong>${d.real_missing ?? 0}</strong> | Synthetic: <strong>${d.synthetic_missing ?? 0}</strong></div>
        </div>
      `;
    }

  } else {
    // Categorical feature
    const catCount = (feat.chart_data && feat.chart_data.categories && feat.chart_data.categories.length) || 0;
    const tvdNum = feat.tvd !== null && feat.tvd !== undefined ? Number(feat.tvd) : null;
    const tvdVal = tvdNum !== null ? tvdNum.toFixed(3) : null;
    const needsReview = tvdNum !== null ? tvdNum >= 0.10 : false;

    if (stat1Label) stat1Label.textContent = "Categories";
    if (stat1Val) stat1Val.textContent = catCount;
    if (stat2Val) stat2Val.textContent = Math.max(0, catCount - ((d.dropped_categories && d.dropped_categories.length) || 0) + ((d.novel_categories && d.novel_categories.length) || 0));
    if (stat3Label) stat3Label.textContent = "Missing Values";
    if (stat3Val) stat3Val.textContent = d.real_missing ?? 0;
    if (stat4Val) stat4Val.textContent = d.synthetic_missing ?? 0;

    if (diffBadge) {
      diffBadge.textContent = tvdNum === null ? "Measured" : (needsReview ? "Needs Review" : "Close Match");
      diffBadge.className = "gfi-diff-badge";
      diffBadge.style.background = tvdNum === null ? "#eef4f3" : (needsReview ? "#fdf6e7" : "#ecf6f1");
      diffBadge.style.color = tvdNum === null ? "#14524c" : (needsReview ? "#8a510c" : "#0a5136");
      diffBadge.style.border = `1px solid ${tvdNum === null ? "#bfd8d5" : (needsReview ? "#eed3a1" : "#b6d8c7")}`;
    }

    if (whatTellsYouText) {
      if (tvdNum === null) {
        whatTellsYouText.textContent = `Compare the real and synthetic categories for '${feat.name}'.`;
      } else if (d.largest_shift_cat && needsReview) {
        whatTellsYouText.textContent = `Synthetic proportions differ noticeably for '${feat.name}' (largest difference in '${d.largest_shift_cat}').`;
      } else if (needsReview) {
        whatTellsYouText.textContent = `Synthetic proportions differ noticeably from real data for '${feat.name}'.`;
      } else {
        whatTellsYouText.textContent = `Synthetic categories closely match the real dataset for '${feat.name}'.`;
      }
    }

    // Technical details preserved strictly inside collapsed panel
    if (techDetailsPanel) {
      techDetailsPanel.innerHTML = `
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Total Variation Distance (TVD)</div>
          <div class="gfi-tech-def"><strong>${tvdVal ?? '—'}</strong> (bounded in [0, 1])</div>
        </div>
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Largest Category Shift</div>
          <div class="gfi-tech-def"><strong>${d.largest_shift_cat || 'None'}</strong> (${((d.largest_shift_diff || 0) * 100).toFixed(2)}%)</div>
        </div>
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Extra / Dropped Categories</div>
          <div class="gfi-tech-def">Extra: ${d.novel_categories?.length ? d.novel_categories.join(", ") : "None"} | Dropped: ${d.dropped_categories?.length ? d.dropped_categories.join(", ") : "None"}</div>
        </div>
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Missing Values</div>
          <div class="gfi-tech-def">Real: <strong>${d.real_missing ?? 0}</strong> | Synthetic: <strong>${d.synthetic_missing ?? 0}</strong></div>
        </div>
      `;
    }
  }

  // Keep chart guide clean (no dense 3-line academic text below chart)
  const guideEl = document.getElementById("gfiChartGuide");
  if (guideEl) {
    guideEl.innerHTML = "";
  }

  // Render Overlaid Distribution Chart or Empty State
  const emptyStateEl = document.getElementById("gfiChartEmptyState");
  const canvasEl = document.getElementById("gfiDistChartCanvas");
  const hasChartData = feat.chart_data && ((isNumerical && feat.chart_data.bin_centers?.length > 0) || (!isNumerical && feat.chart_data.categories?.length > 0));

  if (hasChartData) {
    if (emptyStateEl) emptyStateEl.style.display = "none";
    if (canvasEl) canvasEl.style.display = "block";
    renderGlobalFidelityDistChart("gfiDistChartCanvas", feat);
  } else {
    if (emptyStateEl) emptyStateEl.style.display = "flex";
    if (canvasEl) canvasEl.style.display = "none";
  }
}

function updateGfiRelationshipsTable(relationships) {
  const tbody = document.getElementById("gfiAssocTableBody");
  if (!tbody) return;

  if (!relationships || relationships.length === 0) {
    tbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: #5d6e66; padding: 16px;">No column relationships computed.</td></tr>`;
    return;
  }

  // Display top 5 in compact plain-language table
  const topList = relationships.slice(0, 5);
  tbody.innerHTML = topList.map((rel, idx) => {
    const absDiff = rel.absolute_difference !== null && rel.absolute_difference !== undefined ? Math.abs(Number(rel.absolute_difference)) : 0;
    let badgeClass = "gfi-badge-preserved";
    let badgeLabel = "Similar";
    if (absDiff >= 0.15) {
      badgeClass = "gfi-badge-shifted";
      badgeLabel = "Different";
    } else if (absDiff >= 0.05) {
      badgeClass = "gfi-badge-slight";
      badgeLabel = "Slight Diff";
    }

    return `
      <tr data-rel-idx="${rel.index || idx + 1}" title="Click for details">
        <td style="font-weight: 600; color: #14241d;">${escapeHtml(rel.feature_pair)}</td>
        <td style="text-align: right; font-family: var(--font-mono); font-size: 0.78rem;">${rel.real_value !== null ? Number(rel.real_value).toFixed(2) : "—"}</td>
        <td style="text-align: right; font-family: var(--font-mono); font-size: 0.78rem;">${rel.synthetic_value !== null ? Number(rel.synthetic_value).toFixed(2) : "—"}</td>
        <td style="text-align: center;"><span class="gfi-badge-status ${badgeClass}">${badgeLabel}</span></td>
      </tr>
    `;
  }).join("");

  // Attach click listener to each relationship row
  tbody.querySelectorAll("tr").forEach((row) => {
    row.addEventListener("click", () => {
      const idx = parseInt(row.getAttribute("data-rel-idx"), 10);
      const rel = relationships.find((r) => (r.index || 0) === idx) || relationships[idx - 1];
      if (rel) openGfiRelationshipDetailModal(rel);
    });
  });
}

function openGfiRelationshipDetailModal(rel) {
  if (!rel) return;

  const col1 = rel.column1 || "";
  const col2 = rel.column2 || "";
  const mType = rel.metric_type || "spearman_correlation";
  const mLabel = rel.metric_label || "Correlation";
  const mFull = rel.metric_full_name || mLabel;
  const isCramer = mType === "cramers_v";
  const isPearson = mType === "pearson_correlation";
  const isSpearman = mType === "spearman_correlation";

  // Dynamic feature data types
  const distMap = State.globalFidelityReport?.feature_distributions || {};
  const f1Type = distMap[col1]?.type === "numerical" ? "Numerical" : (distMap[col1]?.type === "categorical" ? "Categorical" : "Feature");
  const f2Type = distMap[col2]?.type === "numerical" ? "Numerical" : (distMap[col2]?.type === "categorical" ? "Categorical" : "Feature");

  const realVal = rel.real_value !== null && rel.real_value !== undefined ? Number(rel.real_value).toFixed(2) : "—";
  const synthVal = rel.synthetic_value !== null && rel.synthetic_value !== undefined ? Number(rel.synthetic_value).toFixed(2) : "—";
  const numSigned = rel.signed_difference !== null && rel.signed_difference !== undefined 
    ? Number(rel.signed_difference) 
    : (Number(rel.synthetic_value || 0) - Number(rel.real_value || 0));
  const signedDiff = numSigned > 0 ? `+${numSigned.toFixed(2)}` : numSigned.toFixed(2);
  const absDiff = Math.abs(numSigned).toFixed(2);

  // Plain-language definition & meaning
  let meaningText = "";
  let metricRange = "[-1.0, +1.0]";
  let formulaDesc = "";
  let limitations = "";

  if (isPearson) {
    meaningText = `Pearson linear correlation measures the direction and strength of a linear relationship between two continuous numerical variables (${escapeHtml(col1)} and ${escapeHtml(col2)}). A positive value means higher values of ${escapeHtml(col1)} tend to correspond to higher values of ${escapeHtml(col2)}; a negative value indicates an inverse relationship.`;
    metricRange = "[-1.0, +1.0] (where +1.0 indicates perfect positive linear correlation, -1.0 indicates perfect negative linear correlation, and 0.0 indicates no linear correlation)";
    formulaDesc = "r = Σ (x_i - x̄)(y_i - ȳ) / [ √(Σ (x_i - x̄)²) √(Σ (y_i - ȳ)²) ]";
    limitations = "Pearson correlation measures only linear relationships and is sensitive to extreme outliers. It does not establish non-linear relationships or causal effects.";
  } else if (isSpearman) {
    meaningText = `Spearman rank correlation measures the direction and strength of a monotonic relationship between ${escapeHtml(col1)} and ${escapeHtml(col2)} using rank-transformed observations. It assesses whether values consistently increase together, even if the rate of increase is not strictly linear.`;
    metricRange = "[-1.0, +1.0] (where +1.0 indicates perfect monotonic relationship, and 0.0 indicates no rank relationship)";
    formulaDesc = "ρ = 1 - [ (6 Σ d_i²) / (n (n² - 1)) ], where d_i are rank differences between observations.";
    limitations = "Monotonic rank correlation does not distinguish linear from non-linear monotonic patterns and does not establish causation.";
  } else {
    meaningText = `Cramér's V measures the strength of association between two categorical variables (${escapeHtml(col1)} and ${escapeHtml(col2)}) based on contingency table chi-square cross-tabulation. It quantifies how much knowing the category level of ${escapeHtml(col1)} informs the category of ${escapeHtml(col2)}.`;
    metricRange = "[0.0, 1.0] (where 0.0 indicates complete statistical independence, and 1.0 indicates complete categorical association)";
    formulaDesc = "V = √[ χ² / (n · min(r - 1, c - 1)) ], where r and c are row and column counts of the cross-tabulation contingency table.";
    limitations = "Cramér's V is non-directional (strictly non-negative in [0, 1]) and does not indicate whether categories co-occur positively or negatively. It treats all categorical classes as equidistant.";
  }

  // Direction of change & contextual interpretation
  let directionSummary = "";
  let qualityClarification = "";

  if (isCramer) {
    if (numSigned < -0.05) {
      directionSummary = `Association <strong>decreased</strong> by ${absDiff} in synthetic data (from ${realVal} in reference data to ${synthVal} in synthetic data).`;
      qualityClarification = `<strong>Contextual Note on Non-Negative Measures:</strong> Because Cramér's V is bounded in [0.0, 1.0], a negative difference (Δ = ${signedDiff}) indicates a <em>weaker measured dependency</em> in synthetic data. A lower association is <strong>not automatically worse data quality</strong>; it indicates the synthetic generator attenuated the empirical relationship between '${escapeHtml(col1)}' and '${escapeHtml(col2)}'.`;
    } else if (numSigned > 0.05) {
      directionSummary = `Association <strong>increased</strong> by +${absDiff} in synthetic data (from ${realVal} in reference data to ${synthVal} in synthetic data).`;
      qualityClarification = `The synthetic data exhibits a stronger association between '${escapeHtml(col1)}' and '${escapeHtml(col2)}' than was observed in the real baseline.`;
    } else {
      directionSummary = `Association is <strong>closely preserved</strong> between real and synthetic data (shift of only ${signedDiff}).`;
      qualityClarification = `The synthetic generator faithfully captured this categorical relationship.`;
    }
  } else {
    if (numSigned < -0.05) {
      directionSummary = `Correlation <strong>decreased</strong> by ${absDiff} in synthetic data (from ${realVal} in reference data to ${synthVal} in synthetic data).`;
      qualityClarification = `The synthetic dataset exhibits a weaker correlation than reference data. Downstream predictive models that depend on joint interaction between '${escapeHtml(col1)}' and '${escapeHtml(col2)}' may perform differently.`;
    } else if (numSigned > 0.05) {
      directionSummary = `Correlation <strong>increased</strong> by +${absDiff} in synthetic data (from ${realVal} in reference data to ${synthVal} in synthetic data).`;
      qualityClarification = `The synthetic data amplifies the correlation between these features compared to the reference baseline.`;
    } else {
      directionSummary = `Correlation is <strong>closely preserved</strong> between real and synthetic data (shift of only ${signedDiff}).`;
      qualityClarification = `The synthetic generator faithfully captured the pairwise dependency structure.`;
    }
  }

  // Visual comparison: Comparative bars with accessible distinct colors
  const rNum = Number(rel.real_value || 0);
  const sNum = Number(rel.synthetic_value || 0);
  const rPct = isCramer ? Math.max(0, Math.min(100, rNum * 100)) : Math.max(0, Math.min(100, ((rNum + 1.0) / 2.0) * 100));
  const sPct = isCramer ? Math.max(0, Math.min(100, sNum * 100)) : Math.max(0, Math.min(100, ((sNum + 1.0) / 2.0) * 100));

  const plainTakeaway = numSigned < -0.05
    ? `These two columns are less closely related in synthetic data than in real data.`
    : numSigned > 0.05
      ? `These two columns are more closely related in synthetic data than in real data.`
      : `The relationship between these two columns closely matches the real dataset.`;

  const bodyHtml = `
    <div style="display:flex; flex-direction:column; gap:14px;">
      <div style="background:#f2efe8; border:1px solid #e2ddd3; border-radius:8px; padding:12px 14px;">
        <div style="font-size:1.05rem; font-weight:700; color:#14241d;">${escapeHtml(col1)} and ${escapeHtml(col2)}</div>
        <div style="font-size:0.86rem; color:#3c4e46; margin-top:4px; line-height:1.45;">${plainTakeaway}</div>
      </div>

      <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
        <div style="background:#ffffff; border:1px solid #e2ddd3; border-top:3px solid #0e3e2d; border-radius:8px; padding:12px 14px;">
          <div style="font-size:0.74rem; color:#5d6e66; font-weight:600;">Real Data</div>
          <div style="font-size:1.3rem; font-weight:700; color:#14241d; font-family:var(--font-mono); margin-top:2px;">${realVal}</div>
          <div style="background:#e8e3d8; border-radius:4px; height:8px; overflow:hidden; margin-top:8px;">
            <div style="background:#0e3e2d; height:100%; width:${rPct}%;"></div>
          </div>
        </div>
        <div style="background:#ffffff; border:1px solid #e2ddd3; border-top:3px solid #0f766e; border-radius:8px; padding:12px 14px;">
          <div style="font-size:0.74rem; color:#5d6e66; font-weight:600;">Synthetic Data</div>
          <div style="font-size:1.3rem; font-weight:700; color:#14241d; font-family:var(--font-mono); margin-top:2px;">${synthVal}</div>
          <div style="background:#e8e3d8; border-radius:4px; height:8px; overflow:hidden; margin-top:8px;">
            <div style="background:#0f766e; height:100%; width:${sPct}%;"></div>
          </div>
        </div>
      </div>

      <details class="method-disclosure">
        <summary>View Technical Details</summary>
        <div class="method-disclosure-body" style="display:flex; flex-direction:column; gap:6px;">
          <div><strong>Metric:</strong> ${mFull} (${signedDiff} change)</div>
          <div><strong>Formula:</strong> <code>${formulaDesc}</code></div>
          <div><strong>Range:</strong> ${metricRange}</div>
          <div><strong>Note:</strong> ${limitations}</div>
        </div>
      </details>
    </div>
  `;

  openGfiModal(`${col1} & ${col2}`, bodyHtml);
}

function updateGfiDataIntegrity(integrity) {
  if (!integrity) return;

  const totalEl = document.getElementById("gfiIntegTotal");
  if (totalEl) totalEl.textContent = integrity.total_rules || 0;

  const passedEl = document.getElementById("gfiIntegPassed");
  if (passedEl) passedEl.textContent = integrity.passed || 0;

  const violEl = document.getElementById("gfiIntegViolations");
  if (violEl) violEl.textContent = integrity.with_violations || 0;

  const affEl = document.getElementById("gfiIntegAffected");
  if (affEl) affEl.textContent = integrity.affected_records || 0;

  const rules = Array.isArray(integrity.rules) ? integrity.rules : [];
  // Sort flagged / Needs Review rules first so issues are never hidden off the top
  const sortedRules = [...rules].sort((a, b) => {
    const ap = a.status === "Passed" ? 1 : 0;
    const bp = b.status === "Passed" ? 1 : 0;
    if (ap !== bp) return ap - bp;
    return (Number(b.violations) || 0) - (Number(a.violations) || 0);
  });

  const flaggedRules = sortedRules.filter((r) => r.status !== "Passed");

  const descEl = document.getElementById("gfiIntegDesc");
  if (descEl) {
    if (rules.length === 0) {
      descEl.textContent = "No data checks configured for this dataset.";
    } else if (flaggedRules.length > 0) {
      descEl.textContent = `${flaggedRules.length} check(s) require review across ${integrity.total_rules || rules.length} evaluated checks.`;
    } else {
      descEl.textContent = `All ${integrity.total_rules || rules.length} evaluated validity checks passed with no detected issues.`;
    }
  }

  const btnRulesText = document.getElementById("btnGfiViewAllRulesText");
  if (btnRulesText) {
    btnRulesText.textContent = `View All ${integrity.total_rules || rules.length} Data Checks`;
  }

  // Render clear, factual explanation cards for every flagged / Needs Review check
  const flaggedHost = document.getElementById("gfiFlaggedChecksContainer");
  if (flaggedHost) {
    if (flaggedRules.length === 0) {
      flaggedHost.innerHTML = "";
    } else {
      flaggedHost.innerHTML = flaggedRules.map((r) => {
        const colNote = r.column ? ` (${escapeHtml(r.column)})` : "";
        const checkedNum = r.eligible_records ? formatNum(r.eligible_records) : "—";
        const violNum = r.violations !== undefined && r.violations !== null ? formatNum(r.violations) : "unknown";
        const rateTxt = r.rate ? ` (${escapeHtml(r.rate)})` : "";

        const synthV = Number(r.synthetic_violations) || 0;
        const realV = Number(r.real_violations) || 0;
        let attentionBadge = "Review recommended";
        let attentionDetail = "Inspect the flagged check before relying on synthetic records for this column.";
        if (synthV > 0 && realV > 0) {
          attentionBadge = "Action recommended (Both datasets)";
          attentionDetail = `${formatNum(synthV)} issue(s) in synthetic data and ${formatNum(realV)} issue(s) in real reference data.`;
        } else if (synthV > 0) {
          attentionBadge = "Action recommended (Synthetic)";
          attentionDetail = `${formatNum(synthV)} issue(s) detected in the synthetic dataset (none in real reference).`;
        } else if (realV > 0) {
          attentionBadge = "Informational (Reference data)";
          attentionDetail = `${formatNum(realV)} issue(s) detected in the real reference dataset (synthetic data had 0).`;
        }

        const whatFound = r.description || r.condition_checked
          ? `${formatNum(r.violations ?? 0)} of ${checkedNum} records${rateTxt} violate ${r.condition_checked || r.description}.`
          : `${violNum} issue(s) across ${checkedNum} checked records${rateTxt}.`;

        const whyText = r.why_it_matters
          ? firstSentence(r.why_it_matters)
          : "Rule significance not provided by the backend.";

        const actionLine = synthV > 0
          ? "Review or filter affected synthetic records before relying on this column."
          : (realV > 0 ? "Detected in reference data only — no synthetic fix needed." : "Review flagged rule.");

        return `
          <div style="background:#fffaf0; border:1px solid #edd09a; border-left:4px solid #b76e14; border-radius:10px; padding:12px 15px; display:flex; flex-direction:column; gap:4px;">
            <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
              <div style="font-size:0.9rem; font-weight:700; color:#11241c;">
                Needs Review: ${escapeHtml(r.rule || "Data Check")}${colNote}
              </div>
              <span style="font-size:0.72rem; font-weight:700; padding:2px 9px; border-radius:999px; background:#fdf0d5; color:#8a4e0c; border:1px solid #edd09a;">${escapeHtml(attentionBadge)}</span>
            </div>
            <div style="font-size:0.82rem; color:#2b3f36; line-height:1.4;"><strong>Detected:</strong> ${escapeHtml(whatFound)}</div>
            <div style="font-size:0.81rem; color:#4b5f55; line-height:1.4;"><strong>Why it matters:</strong> ${escapeHtml(whyText)}</div>
            <div style="font-size:0.8rem; color:#6d4c1d; line-height:1.4;"><strong>Action:</strong> ${escapeHtml(actionLine)}</div>
          </div>
        `;
      }).join("");
    }
  }

  const tbody = document.getElementById("gfiIntegTableBody");
  if (tbody) {
    if (sortedRules.length === 0) {
      tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:#5d6e66; padding:16px;">No data checks configured for this dataset.</td></tr>`;
      return;
    }
    tbody.innerHTML = sortedRules.map((r) => {
      const isPass = r.status === "Passed";
      const subText = r.description || r.condition_checked || "";
      const rowBg = isPass ? "" : "background:#fffcf4;";
      return `
        <tr style="${rowBg}">
          <td>
            <div style="font-weight: 600; color: #14241d;">${escapeHtml(r.rule || "Check")}</div>
            ${subText ? `<div style="font-size: 0.74rem; color: #5d6e66; margin-top: 1px;">${escapeHtml(subText)}</div>` : ""}
          </td>
          <td style="color: #5d6e66; font-size: 0.78rem;">${escapeHtml(r.dataset || "—")}</td>
          <td style="text-align: right; font-family: var(--font-mono); font-size: 0.78rem;">${r.eligible_records ? formatNum(r.eligible_records) : "—"}</td>
          <td style="text-align: right; font-family: var(--font-mono); font-weight: 600; color: ${isPass ? "#0a5136" : "#92201b"};">${r.violations !== undefined && r.violations !== null ? formatNum(r.violations) : "—"}</td>
          <td style="text-align: center;">
            <span class="gfi-badge-status ${isPass ? "gfi-badge-preserved" : "gfi-badge-large"}">${isPass ? "Passed" : "Needs Review"}</span>
          </td>
        </tr>
      `;
    }).join("");
  }
}

function updateGfiValidationList(validations) {
  const container = document.getElementById("gfiValidationList");
  if (!container) return;

  if (!validations || validations.length === 0) {
    container.innerHTML = `<div style="color: #64748b; font-size: 0.8rem; padding: 12px;">No validation checks recorded.</div>`;
    return;
  }

  container.innerHTML = validations.map((v, idx) => {
    const isPass = v.status === "Passed";
    const isNA = v.status === "Not Available";
    const iconClass = isPass ? "pass" : isNA ? "na" : "partial";
    const iconChar = isPass ? "✓" : isNA ? "—" : "⏳";
    const badgeClass = isPass ? "passed" : isNA ? "not-available" : "partial";

    return `
      <div class="gfi-val-item" data-val-idx="${idx}" style="cursor:pointer;" title="Click to inspect validation purpose, evidence, and limitations">
        <div class="gfi-val-item-left">
          <span class="gfi-val-item-icon ${iconClass}">${iconChar}</span>
          <div>
            <div class="gfi-val-name">${v.name}</div>
            <div class="gfi-val-desc">${v.description}</div>
          </div>
        </div>
        <span class="gfi-val-badge ${badgeClass}">${v.status}</span>
      </div>
    `;
  }).join("");

  // Attach click listener
  container.querySelectorAll(".gfi-val-item").forEach((el) => {
    el.addEventListener("click", () => {
      const idx = parseInt(el.getAttribute("data-val-idx"), 10);
      const val = validations[idx];
      if (val) showGfiValidationDetailModal(val);
    });
  });
}

function showGfiValidationDetailModal(v) {
  if (!v) return;

  const isPass = v.status === "Passed";
  const isNA = v.status === "Not Available";

  const bodyHtml = `
    <div style="display:flex; flex-direction:column; gap:16px;">
      <div style="display:flex; justify-content:space-between; align-items:center; background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:12px 14px;">
        <div>
          <div style="font-size:1.05rem; font-weight:700; color:#0f172a;">${v.name}</div>
          <div style="font-size:0.78rem; color:#64748b; margin-top:2px;">${v.description}</div>
        </div>
        <span class="gfi-val-badge ${isPass ? 'passed' : isNA ? 'not-available' : 'partial'}" style="font-size:0.8rem; padding:4px 10px;">${v.status}</span>
      </div>

      <div>
        <div style="font-size:0.74rem; font-weight:700; text-transform:uppercase; letter-spacing:0.04em; color:#334155; margin-bottom:4px;">1. Purpose in Plain Language</div>
        <div style="font-size:0.82rem; color:#475569; line-height:1.5;">${escapeHtml(v.purpose || v.description)}</div>
      </div>

      <div>
        <div style="font-size:0.74rem; font-weight:700; text-transform:uppercase; letter-spacing:0.04em; color:#334155; margin-bottom:4px;">2. Actual Execution Result & Evidence</div>
        <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; padding:10px 12px; font-size:0.8rem; font-family:var(--font-mono); color:#1e293b;">
          ${escapeHtml(v.evidence || "No specific evidence recorded.")}
        </div>
      </div>

      <div>
        <div style="font-size:0.74rem; font-weight:700; text-transform:uppercase; letter-spacing:0.04em; color:#334155; margin-bottom:4px;">3. What This Result Establishes</div>
        <div style="font-size:0.82rem; color:#065f46; line-height:1.5;">${v.what_it_establishes || "Verifies that the analytical pipeline operates as calibrated."}</div>
      </div>

      <div>
        <div style="font-size:0.74rem; font-weight:700; text-transform:uppercase; letter-spacing:0.04em; color:#334155; margin-bottom:4px;">4. Limitations & Methodological Boundaries</div>
        <div style="font-size:0.8rem; color:#64748b; line-height:1.5;">${v.limitations || "Operates strictly within the scope of global aggregate fidelity."}</div>
      </div>
    </div>
  `;

  openGfiModal(`Validation Control — ${v.name}`, bodyHtml);
}

function updateGfiFindingsList(findings) {
  const container = document.getElementById("gfiFindingsList");
  if (!container) return;

  if (!findings || findings.length === 0) {
    container.innerHTML = `<div style="color: #64748b; font-size: 0.8rem; padding: 12px;">No significant findings detected.</div>`;
    return;
  }

  container.innerHTML = findings.map((f, idx) => {
    let iconChar = "📊";
    if (f.category === "relationship") iconChar = "🔗";
    if (f.category === "integrity") iconChar = "🛡️";
    if (f.category === "uncertainty") iconChar = "🧪";

    return `
      <div class="gfi-finding-card" data-finding-idx="${idx}" style="cursor:pointer;" title="Click to view details and jump to comparison">
        <div class="gfi-finding-left">
          <span class="gfi-finding-icon">${iconChar}</span>
          <span class="gfi-finding-text">${f.text}</span>
        </div>
        <span class="gfi-finding-chevron">›</span>
      </div>
    `;
  }).join("");

  // Attach click listener
  container.querySelectorAll(".gfi-finding-card").forEach((card) => {
    card.addEventListener("click", () => {
      const idx = card.getAttribute("data-finding-idx");
      const finding = findings[idx];
      if (finding) {
        showGfiSingleFindingModal(finding);
      }
    });
  });
}

// -----------------------------------------------------------------------------
// Modals & Drawers
// -----------------------------------------------------------------------------

function openGfiModal(title, htmlContent) {
  const backdrop = document.getElementById("gfiModalBackdrop");
  const titleEl = document.getElementById("gfiModalTitle");
  const bodyEl = document.getElementById("gfiModalBody");

  if (titleEl) titleEl.textContent = title;
  if (bodyEl) bodyEl.innerHTML = htmlContent;
  if (backdrop) backdrop.classList.add("active");
}

function closeGfiModal() {
  const backdrop = document.getElementById("gfiModalBackdrop");
  if (backdrop) backdrop.classList.remove("active");
}

function showGfiDetailedStatsModal(featName) {
  const distMap = State.globalFidelityReport?.feature_distributions;
  if (!distMap || !distMap[featName]) return;

  const feat = distMap[featName];
  const isNumerical = feat.type === "numerical";
  const unit = feat.difference_unit || "";

  let bodyHtml = "";

  if (isNumerical) {
    const d = feat.detailed_stats || {};
    bodyHtml = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
        <span style="font-size:1.1rem; font-weight:700; color:#0f172a;">${feat.name} <span style="font-size:0.8rem; color:#2563eb;">(Numerical Feature)</span></span>
        <span class="gfi-diff-badge" style="background:#0e3e2d;">Diff: ${feat.wasserstein_distance !== null ? Number(feat.wasserstein_distance).toFixed(2) : "—"}${unit}</span>
      </div>

      <div style="display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-bottom:20px;">
        <div style="background:#f8fafc; border:1px solid #e2e8f0; border-left:3px solid #1e40af; border-radius:8px; padding:14px;">
          <div style="font-weight:700; color:#1e40af; margin-bottom:8px;">Real Reference Dataset</div>
          <div style="font-size:0.82rem; line-height:1.7;">
            <div>Mean: <strong>${feat.real_mean !== null ? Number(feat.real_mean).toFixed(2) : "—"}${unit}</strong></div>
            <div>Std Dev: <strong>${d.real_std !== undefined ? Number(d.real_std).toFixed(2) : "—"}</strong></div>
            <div>Median: <strong>${d.real_median !== undefined ? Number(d.real_median).toFixed(2) : "—"}${unit}</strong></div>
            <div>IQR (Q75 - Q25): <strong>${d.real_iqr !== undefined ? Number(d.real_iqr).toFixed(2) : "—"}${unit}</strong></div>
            <div>Range (Min - Max): <strong>[${d.real_min ?? '—'}, ${d.real_max ?? '—'}]</strong></div>
            <div>Missing Values: <strong>${d.real_missing || 0}</strong></div>
          </div>
        </div>

        <div style="background:#f8fafc; border:1px solid #e2e8f0; border-left:3px solid #059669; border-radius:8px; padding:14px;">
          <div style="font-weight:700; color:#059669; margin-bottom:8px;">Synthetic Target Dataset</div>
          <div style="font-size:0.82rem; line-height:1.7;">
            <div>Mean: <strong>${feat.synthetic_mean !== null ? Number(feat.synthetic_mean).toFixed(2) : "—"}${unit}</strong></div>
            <div>Std Dev: <strong>${d.synthetic_std !== undefined ? Number(d.synthetic_std).toFixed(2) : "—"}</strong></div>
            <div>Median: <strong>${d.synthetic_median !== undefined ? Number(d.synthetic_median).toFixed(2) : "—"}${unit}</strong></div>
            <div>IQR (Q75 - Q25): <strong>${d.synthetic_iqr !== undefined ? Number(d.synthetic_iqr).toFixed(2) : "—"}${unit}</strong></div>
            <div>Range (Min - Max): <strong>[${d.synthetic_min ?? '—'}, ${d.synthetic_max ?? '—'}]</strong></div>
            <div>Missing Values: <strong>${d.synthetic_missing || 0}</strong></div>
          </div>
        </div>
      </div>

      <div style="background:#ecf6f1; border:1px solid #b6d8c7; border-radius:8px; padding:14px; margin-bottom:14px;">
        <div style="font-weight:700; color:#0e3e2d; margin-bottom:6px;">Difference Summary</div>
        <div style="font-size:0.82rem; color:#0a5136; line-height:1.6;">
          <div>Overall Difference: <strong>${feat.wasserstein_distance !== null ? Number(feat.wasserstein_distance).toFixed(3) : "—"}${unit}</strong></div>
          <div>Scaled Difference: <strong>${feat.normalized_wasserstein_distance !== null ? Number(feat.normalized_wasserstein_distance).toFixed(4) : "—"}</strong></div>
          <div style="font-size:0.75rem; color:#3c4e46; margin-top:4px;">Lower values mean the synthetic column is closer to the real data.</div>
        </div>
      </div>
      <div style="font-size:0.8rem; color:#475569;">${feat.interpretation}</div>
    `;
  } else {
    const cats = (feat.chart_data && feat.chart_data.categories) || [];
    const realP = (feat.chart_data && feat.chart_data.real_proportions) || [];
    const synthP = (feat.chart_data && feat.chart_data.synthetic_proportions) || [];

    const rowsHtml = cats.map((cat, idx) => {
      const rp = realP[idx] !== undefined ? (realP[idx] * 100).toFixed(1) + "%" : "0.0%";
      const sp = synthP[idx] !== undefined ? (synthP[idx] * 100).toFixed(1) + "%" : "0.0%";
      const diff = Math.abs((realP[idx] || 0) - (synthP[idx] || 0));
      return `
        <tr>
          <td style="font-weight:600;">${cat}</td>
          <td style="text-align:right; font-family:var(--font-mono);">${rp}</td>
          <td style="text-align:right; font-family:var(--font-mono);">${sp}</td>
          <td style="text-align:right; font-family:var(--font-mono); font-weight:600; color:${diff > 0.05 ? '#b45309' : '#059669'};">${(diff * 100).toFixed(1)}%</td>
        </tr>
      `;
    }).join("");

    bodyHtml = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
        <span style="font-size:1.1rem; font-weight:700; color:#0f172a;">${feat.name} <span style="font-size:0.8rem; color:#7c3aed;">(Categorical Feature)</span></span>
        <span class="gfi-diff-badge" style="background:#2563eb;">TVD = ${feat.tvd !== null ? Number(feat.tvd).toFixed(3) : "—"}</span>
      </div>

      <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:12px; margin-bottom:16px; font-size:0.82rem;">
        Total Variation Distance (TVD): <strong>${feat.tvd !== null ? Number(feat.tvd).toFixed(4) : "—"}</strong>
        <span style="color:#64748b; font-size:0.75rem; margin-left:12px;">(Defined as 0.5 · Σ |P_real(c) - P_synth(c)|)</span>
      </div>

      <div style="max-height:260px; overflow-y:auto; border:1px solid #e2e8f0; border-radius:8px; margin-bottom:14px;">
        <table class="gfi-table">
          <thead>
            <tr>
              <th>Category</th>
              <th style="text-align:right;">Real %</th>
              <th style="text-align:right;">Synth %</th>
              <th style="text-align:right;">Difference</th>
            </tr>
          </thead>
          <tbody>
            ${rowsHtml}
          </tbody>
        </table>
      </div>
      <div style="font-size:0.8rem; color:#475569;">${feat.interpretation}</div>
    `;
  }

  openGfiModal(`Detailed Statistics — ${featName}`, bodyHtml);
}

function showGfiAllRelationshipsModal() {
  const relationships = State.globalFidelityReport?.feature_relationships || [];

  const rowsHtml = relationships.map((rel, idx) => {
    const absDiff = rel.absolute_difference !== null && rel.absolute_difference !== undefined ? Math.abs(Number(rel.absolute_difference)) : 0;
    let badgeClass = "gfi-badge-preserved";
    let badgeLabel = "Similar";
    if (absDiff >= 0.15) {
      badgeClass = "gfi-badge-shifted";
      badgeLabel = "Different";
    } else if (absDiff >= 0.05) {
      badgeClass = "gfi-badge-slight";
      badgeLabel = "Slight Diff";
    }

    return `
      <tr data-rel-modal-idx="${rel.index || idx + 1}" style="cursor:pointer;" title="Click for details">
        <td style="font-weight:600; color:#14241d;">${escapeHtml(rel.feature_pair)}</td>
        <td style="text-align:right; font-family:var(--font-mono); font-size:0.78rem;">${rel.real_value !== null ? Number(rel.real_value).toFixed(2) : "—"}</td>
        <td style="text-align:right; font-family:var(--font-mono); font-size:0.78rem;">${rel.synthetic_value !== null ? Number(rel.synthetic_value).toFixed(2) : "—"}</td>
        <td style="text-align:center;"><span class="gfi-badge-status ${badgeClass}">${badgeLabel}</span></td>
      </tr>
    `;
  }).join("");

  const bodyHtml = `
    <div style="margin-bottom:10px; font-size:0.82rem; color:#5d6e66;">
      Showing <strong>${relationships.length}</strong> column relationships. Click any row for a plain-language summary.
    </div>
    <div style="max-height:420px; overflow-y:auto; border:1px solid #e2ddd3; border-radius:8px;">
      <table class="gfi-table gfi-table-interactive">
        <thead>
          <tr>
            <th>Columns</th>
            <th style="text-align:right;">Real</th>
            <th style="text-align:right;">Synthetic</th>
            <th style="text-align:center;">Status</th>
          </tr>
        </thead>
        <tbody id="gfiAllAssocModalTableBody">
          ${rowsHtml}
        </tbody>
      </table>
    </div>
  `;

  openGfiModal("All Column Relationships", bodyHtml);

  // Wire row click in modal
  setTimeout(() => {
    const tbody = document.getElementById("gfiAllAssocModalTableBody");
    if (tbody) {
      tbody.querySelectorAll("tr").forEach((row) => {
        row.addEventListener("click", () => {
          const idx = parseInt(row.getAttribute("data-rel-modal-idx"), 10);
          const rel = relationships.find((r) => (r.index || 0) === idx) || relationships[idx - 1];
          if (rel) openGfiRelationshipDetailModal(rel);
        });
      });
    }
  }, 50);
}

function showGfiAllRulesModal() {
  const integrity = State.globalFidelityReport?.data_integrity || {};
  const rules = integrity.rules || [];

  const rowsHtml = rules.map((r) => {
    const isPass = r.status === "Passed";
    return `
      <tr>
        <td style="font-weight:600; color:#14241d;">${escapeHtml(r.rule)}</td>
        <td style="color:#5d6e66; font-size:0.78rem;">${escapeHtml(r.dataset)}</td>
        <td style="text-align:right; font-family:var(--font-mono); font-size:0.78rem;">${r.eligible_records ? formatNum(r.eligible_records) : "—"}</td>
        <td style="text-align:right; font-family:var(--font-mono); font-weight:600; color:${isPass ? '#0a5136' : '#92201b'};">${r.violations}</td>
        <td style="text-align:center;">
          <span class="gfi-badge-status ${isPass ? 'gfi-badge-preserved' : 'gfi-badge-large'}">${isPass ? 'Passed' : 'Needs Review'}</span>
        </td>
      </tr>
    `;
  }).join("");

  const bodyHtml = `
    <div style="display:flex; gap:16px; margin-bottom:12px; font-size:0.82rem; color:#3c4e46;">
      <div>Total Checks: <strong>${integrity.total_rules || 0}</strong></div>
      <div style="color:#0a5136;">Passed: <strong>${integrity.passed || 0}</strong></div>
      <div style="color:#92201b;">Issues Found: <strong>${integrity.with_violations || 0}</strong></div>
      <div>Affected Records: <strong>${integrity.affected_records || 0}</strong></div>
    </div>
    <div style="max-height:420px; overflow-y:auto; border:1px solid #e2ddd3; border-radius:8px;">
      <table class="gfi-table">
        <thead>
          <tr>
            <th>Check</th>
            <th>Dataset</th>
            <th style="text-align:right;">Checked</th>
            <th style="text-align:right;">Issues</th>
            <th style="text-align:center;">Result</th>
          </tr>
        </thead>
        <tbody>
          ${rowsHtml}
        </tbody>
      </table>
    </div>
  `;

  openGfiModal("All Data Checks", bodyHtml);
}

function showGfiSingleFindingModal(finding) {
  let actionBtnHtml = "";
  if (finding.action_target === "distribution" && finding.target_feature) {
    actionBtnHtml = `
      <button class="btn btn-sm btn-primary" id="btnGfiJumpToFeature" style="margin-top:12px;" type="button">
        Jump to Feature Comparison (${finding.target_feature}) →
      </button>
    `;
  } else if (finding.action_target === "relationship") {
    actionBtnHtml = `
      <button class="btn btn-sm btn-primary" id="btnGfiJumpToAssoc" style="margin-top:12px;" type="button">
        View All Feature Relationships →
      </button>
    `;
  } else if (finding.action_target === "integrity") {
    actionBtnHtml = `
      <button class="btn btn-sm btn-primary" id="btnGfiJumpToRules" style="margin-top:12px;" type="button">
        View Domain Integrity Rules →
      </button>
    `;
  }

  const bodyHtml = `
    <div style="padding:10px 0; display:flex; flex-direction:column; gap:14px;">
      <div style="font-size:1.05rem; font-weight:700; color:#0f172a;">${finding.text}</div>
      <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px; font-size:0.84rem; color:#334155; line-height:1.6;">
        <strong>Observed Difference & Evidence:</strong><br/>
        ${finding.detail}
      </div>
      <div style="font-size:0.8rem; color:#64748b;">
        <strong>Statistical Takeaway:</strong> Review the detailed distributions, correlations, and domain constraints before downstream model training or deployment.
      </div>
      ${actionBtnHtml}
    </div>
  `;
  openGfiModal("Audit Finding Detail", bodyHtml);

  setTimeout(() => {
    const btnJumpFeat = document.getElementById("btnGfiJumpToFeature");
    if (btnJumpFeat) {
      btnJumpFeat.addEventListener("click", () => {
        closeGfiModal();
        const featSelect = document.getElementById("gfiFeatureSelect");
        if (featSelect && finding.target_feature) {
          featSelect.value = finding.target_feature;
          gfiCurrentFeatureIndex = gfiFeatureList.indexOf(finding.target_feature);
          updateSelectedFeatureDistribution(finding.target_feature);
          document.getElementById("panel-global-fidelity")?.querySelector(".gfi-panel-card")?.scrollIntoView({ behavior: "smooth" });
        }
      });
    }

    const btnJumpAssoc = document.getElementById("btnGfiJumpToAssoc");
    if (btnJumpAssoc) {
      btnJumpAssoc.addEventListener("click", () => {
        closeGfiModal();
        showGfiAllRelationshipsModal();
      });
    }

    const btnJumpRules = document.getElementById("btnGfiJumpToRules");
    if (btnJumpRules) {
      btnJumpRules.addEventListener("click", () => {
        closeGfiModal();
        showGfiAllRulesModal();
      });
    }
  }, 50);
}

function showGfiFindingsModal() {
  const findings = State.globalFidelityReport?.key_findings || [];
  const exec = State.globalFidelityReport?.executive_summary || {};

  const itemsHtml = findings.map((f) => `
    <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:12px 14px; margin-bottom:10px;">
      <div style="font-weight:700; color:#0f172a; font-size:0.88rem; margin-bottom:4px;">${f.text}</div>
      <div style="font-size:0.8rem; color:#475569; line-height:1.5;">${f.detail}</div>
    </div>
  `).join("");

  const bodyHtml = `
    <div style="margin-bottom:16px;">
      <div style="font-size:1.15rem; font-weight:800; color:#064e3b; margin-bottom:4px;">Executive Audit Summary & Detailed Findings</div>
      <div style="font-size:0.8rem; color:#64748b; line-height:1.4;">${exec.distributions_summary || ""} ${exec.relationships_summary || ""}</div>
    </div>
    <div style="margin-bottom:12px; font-weight:700; color:#0f172a; font-size:0.9rem;">Synthesized Audit Takeaways:</div>
    <div style="max-height:360px; overflow-y:auto;">
      ${itemsHtml}
    </div>
  `;

  openGfiModal("Global Fidelity Detailed Results", bodyHtml);
}

function exportGlobalFidelityReport() {
  if (!State.globalFidelityReport) return;
  const jsonStr = "data:text/json;charset=utf-8," + encodeURIComponent(JSON.stringify(State.globalFidelityReport, null, 2));
  const dlAnchor = document.createElement("a");
  dlAnchor.setAttribute("href", jsonStr);
  dlAnchor.setAttribute("download", `global_fidelity_report_${State.activeSessionId || "benchmark"}.json`);
  document.body.appendChild(dlAnchor);
  dlAnchor.click();
  dlAnchor.remove();
}

/**
 * ============================================================================
 * MODULE 2: LOCAL REALITY COVERAGE CONTROLLER
 * ============================================================================
 */

export function initLocalRealityCoverage() {
  // Navigation & Action buttons
  const btnUploadNew = document.getElementById("btnLrcUploadNewData");
  if (btnUploadNew) {
    btnUploadNew.addEventListener("click", () => {
      switchTab("new-audit");
      if (typeof goToWorkflowScreen === "function") {
        goToWorkflowScreen(2);
      }
    });
  }

  const breadcrumbHome = document.getElementById("lrcBreadcrumbHome");
  if (breadcrumbHome) {
    breadcrumbHome.addEventListener("click", (e) => {
      e.preventDefault();
      switchTab("new-audit");
    });
  }

  const btnDetailRealSynth = document.getElementById("btnLrcDetailRealVsSynth");
  const btnDetailGap = document.getElementById("btnLrcDetailGap");
  if (btnDetailRealSynth) {
    btnDetailRealSynth.addEventListener("click", () => openLrcChartDetailModal("real_vs_synth"));
  }
  if (btnDetailGap) {
    btnDetailGap.addEventListener("click", () => openLrcChartDetailModal("gap"));
  }

  const lrcChartModal = document.getElementById("lrcChartDetailModal");
  document.getElementById("btnCloseLrcChartModal")?.addEventListener("click", closeLrcChartDetailModal);
  lrcChartModal?.addEventListener("click", (e) => {
    if (e.target.id === "lrcChartDetailModal") closeLrcChartDetailModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && lrcChartModal && !lrcChartModal.classList.contains("hidden")) {
      closeLrcChartDetailModal();
    }
  });

  // Dataset Session Select
  const selectSession = document.getElementById("lrcDatasetSelect");
  if (selectSession) {
    selectSession.addEventListener("change", (e) => {
      switchActiveAuditSession(e.target.value);
    });
  }

  // Modal Close Handlers
  const modalBackdrop = document.getElementById("lrcModalBackdrop");
  const modalClose = document.getElementById("lrcModalClose");

  if (modalClose && modalBackdrop) {
    modalClose.addEventListener("click", () => {
      modalBackdrop.classList.remove("active");
    });

    modalBackdrop.addEventListener("click", (e) => {
      if (e.target === modalBackdrop) {
        modalBackdrop.classList.remove("active");
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && modalBackdrop.classList.contains("active")) {
        modalBackdrop.classList.remove("active");
      }
    });
  }
}

const LRC_FIELD_LABELS = {
  "cons.conf.idx": "consumer confidence",
  "cons.price.idx": "price index",
  "nr.employed": "employment level",
  "emp.var.rate": "employment variation",
  "euribor3m": "Euribor 3-month rate",
  "month": "month",
  "contact": "contact channel",
  "pdays": "days since prior contact",
  "previous": "prior contacts",
  "campaign": "campaign contacts",
  "duration": "call duration",
  "job": "job category",
  "education": "education level",
  "marital": "marital status",
  "housing": "housing loan",
  "loan": "personal loan",
  "default": "credit default",
  "poutcome": "prior campaign outcome",
};

const LRC_MONTH_LABELS = {
  jan: "January", feb: "February", mar: "March", apr: "April",
  may: "May", jun: "June", jul: "July", aug: "August",
  sep: "September", oct: "October", nov: "November", dec: "December",
};

function formatLrcRegionHeading(card) {
  const rawName = String(card?.name || "").trim();
  const rawDef = String(card?.definition || card?.condition || card?.description || "").trim();
  // Preserve backend human-readable titles (e.g., "First-time campaign contacts") verbatim
  const isRawExpr = /[:&≤≥<>]/.test(rawName) || /\bto\b/i.test(rawName);
  if (!rawName || !isRawExpr) {
    return { title: rawName, subtitle: rawDef };
  }

  const clauses = rawName.split("&").map((s) => s.trim()).filter(Boolean).map((clause) => {
    const colonIdx = clause.indexOf(":");
    if (colonIdx === -1) return { col: "", label: clause.toLowerCase(), val: "", shortTitle: clause };
    const colKey = clause.slice(0, colonIdx).trim().toLowerCase();
    const rawVal = clause.slice(colonIdx + 1).trim();
    const label = LRC_FIELD_LABELS[colKey] || colKey.replace(/[._]/g, " ");

    if (colKey === "month") {
      const mName = LRC_MONTH_LABELS[rawVal.toLowerCase()] || rawVal;
      return { col: colKey, label, val: mName, shortTitle: `${mName} contacts`, detail: `Month: ${mName}` };
    }
    if (colKey === "contact") {
      const cap = rawVal.charAt(0).toUpperCase() + rawVal.slice(1);
      return { col: colKey, label, val: rawVal, shortTitle: `${cap} contacts`, detail: `Contact: ${rawVal}` };
    }

    const detail = `${label.charAt(0).toUpperCase() + label.slice(1)} (${rawVal})`;
    if (/^[≤<]/.test(rawVal)) {
      return { col: colKey, label, val: rawVal, shortTitle: `lower ${label}`, detail };
    }
    if (/^[>≥]/.test(rawVal)) {
      return { col: colKey, label, val: rawVal, shortTitle: `higher ${label}`, detail };
    }
    if (/\bto\b/i.test(rawVal)) {
      const hasNeg = /-\d/.test(rawVal);
      const compactRange = hasNeg ? rawVal : rawVal.replace(/\s+to\s+/i, "–");
      const shortTitle = hasNeg ? label : `${label} (${compactRange})`;
      return { col: colKey, label, val: rawVal, shortTitle, detail, isRange: true, plainLabel: label };
    }
    return { col: colKey, label, val: rawVal, shortTitle: `${label}: ${rawVal}`, detail };
  });

  if (clauses.length === 0) {
    return { title: rawName, subtitle: rawDef };
  }

  // Build concise, readable, factual heading (use range token only on primary clause if needed to distinguish duplicates)
  const titleParts = clauses.map((c, idx) => {
    if (idx > 0 && c.isRange && c.plainLabel) return c.plainLabel;
    return c.shortTitle;
  });
  let title = titleParts.join(" & ");
  title = title.charAt(0).toUpperCase() + title.slice(1);
  // Keep heading clean & scannable when first clause is a raw confidence range alongside another macro feature
  const subtitle = clauses.map((c) => c.detail || `${c.label}: ${c.val}`).join(" and ");
  return { title, subtitle };
}

let _lrcLoadSeq = 0;
let _lrcLoadedSessionId = null;

export async function loadLocalRealityCoverageDashboard(sessionId = "benchmark") {
  const loadSeq = ++_lrcLoadSeq;
  const selectSession = document.getElementById("lrcDatasetSelect");
  if (selectSession) {
    selectSession.innerHTML = "";
    const bOpt = document.createElement("option");
    bOpt.value = "benchmark";
    bOpt.textContent = "Bank Marketing Benchmark";
    if (sessionId === "benchmark") bOpt.selected = true;
    selectSession.appendChild(bOpt);

    const sessions = State.sessions || [];
    sessions.forEach((s) => {
      const sid = s.id || s.session_id;
      if (sid !== "benchmark") {
        const opt = document.createElement("option");
        opt.value = sid;
        opt.textContent = `${s.name || sid} (${s.domain || "Tabular"})`;
        if (sid === sessionId) opt.selected = true;
        selectSession.appendChild(opt);
      }
    });
  }

  const cardsContainer = document.getElementById("lrcCardsContainer");
  if (cardsContainer) {
    cardsContainer.innerHTML = `
      <div style="grid-column: 1 / -1; padding: 40px; text-align: center; color: var(--text-muted);">
        <div class="spinner" style="margin: 0 auto 12px auto;"></div>
        Evaluating candidate subgroups, Wilson intervals, and representation gaps...
      </div>
    `;
  }

  try {
    const data = await API.getLocalRealityCoverageSummary(sessionId);
    if (loadSeq !== _lrcLoadSeq) return;
    if (!data || data.error) {
      throw new Error(data?.message || data?.error || "Failed to load Local Reality Coverage data.");
    }
    _lrcLoadedSessionId = sessionId;
    State.localRealityCoverageData = data;

    // 1. Update Summary Banner (with concise, evidence-based main finding — NO new card)
    const banner = data.summary_banner || {};
    const bannerHeadline = document.getElementById("lrcBannerHeadline");
    const bannerSubtitle = document.getElementById("lrcBannerSubtitle");
    const totalExamined = document.getElementById("lrcTotalExamined");
    const notFlagged = document.getElementById("lrcNotFlagged");
    const flaggedCount = document.getElementById("lrcFlaggedCount");
    const flaggedCards = Array.isArray(data.flagged_cards) ? data.flagged_cards : [];

    if (bannerHeadline) bannerHeadline.textContent = banner.headline || "0 regions need attention";
    if (bannerSubtitle) {
      if (flaggedCards.length > 0) {
        const totalStr = formatNum(banner.total_regions_examined);
        const flaggedNum = Number(banner.regions_flagged ?? flaggedCards.length);
        const topCard = flaggedCards[0];
        const topTitle = formatLrcRegionHeading(topCard).title.toLowerCase();
        // Identify the most common actual backend category among flagged regions
        const catCounts = new Map();
        flaggedCards.forEach((c) => {
          const k = String(c.category || "").trim();
          if (k) catCounts.set(k, (catCounts.get(k) || 0) + 1);
        });
        const topCatEntry = [...catCounts.entries()].sort((a, b) => b[1] - a[1])[0];
        const catPhrase = (topCatEntry && topCatEntry[1] >= 2)
          ? `, with ${topCatEntry[1]} of ${flaggedCards.length} in ${topCatEntry[0].toLowerCase()}`
          : "";
        bannerSubtitle.textContent =
          `Out of ${totalStr} regions examined, ${flaggedNum} showed lower representation in the synthetic data${catPhrase}. ` +
          `The largest gap is in ${topTitle} (${topCard.real_pct}% real vs. ${topCard.synth_pct}% synthetic, ${topCard.fewer_per_100} fewer per 100).`;
      } else {
        bannerSubtitle.textContent = banner.subtitle || "Subgroup underrepresentation analysis completed.";
      }
    }
    const modeBanner = document.getElementById("lrcEvalModeBanner");
    if (modeBanner) {
      if (data.evaluation_mode === "exploratory_in_sample") {
        modeBanner.style.display = "block";
        modeBanner.style.background = "#fef2f2";
        modeBanner.style.border = "1px solid #fecaca";
        modeBanner.style.color = "#991b1b";
        modeBanner.innerHTML = `<strong>EXPLORATORY — IN-SAMPLE ONLY:</strong> Subgroup hypotheses were discovered and evaluated on the same data. Reported p-values are exploratory and must <strong>not</strong> be interpreted as independent confirmation.`;
      } else if (data.evaluation_mode === "split_discovery_confirmation") {
        const dN = typeof data.discovery_row_count === "number" ? data.discovery_row_count.toLocaleString() : "—";
        const cN = typeof data.confirmation_row_count === "number" ? data.confirmation_row_count.toLocaleString() : "—";
        modeBanner.style.display = "block";
        modeBanner.style.background = "#ecfdf5";
        modeBanner.style.border = "1px solid #a7f3d0";
        modeBanner.style.color = "#065f46";
        modeBanner.innerHTML = `<strong>Independent Discovery / Confirmation Split:</strong> Discovery n=${dN} (schema &amp; mining only) | Disjoint confirmation n=${cN} (hypothesis evaluation &amp; FDR control).`;
      } else {
        modeBanner.style.display = "none";
      }
    }
    if (totalExamined) totalExamined.textContent = formatNum(banner.total_regions_examined);
    if (notFlagged) notFlagged.textContent = formatNum(banner.regions_not_flagged);
    if (flaggedCount) flaggedCount.textContent = formatNum(banner.regions_flagged);

    // 2. Render Flagged-Group Cards
    if (!cardsContainer) return;

    if (data.status === "pending_audit" || data.has_active_audit === false) {
      cardsContainer.innerHTML = `
        <div style="grid-column: 1 / -1; padding: 36px; text-align: center; background: #eff6ff; border: 1px solid #bfdbfe; border-radius: var(--radius-md); color: #1e40af;">
          <div style="font-weight: 700; font-size: 1.05rem; margin-bottom: 6px;">Audit Execution Pending</div>
          <p style="font-size: 0.85rem; margin: 0; color: #1d4ed8;">
            Subgroup coverage analysis has not been executed yet for this dataset session. Complete the evaluation via <strong>Run Authenticity-Gap Audit</strong> in the New Audit Workspace.
          </p>
        </div>
      `;
    } else if (flaggedCards.length === 0) {
      cardsContainer.innerHTML = `
        <div style="grid-column: 1 / -1; padding: 36px; text-align: center; background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: var(--radius-md); color: #166534;">
          <div style="font-weight: 700; font-size: 1.05rem; margin-bottom: 6px;">No Underrepresented Groups Detected</div>
          <p style="font-size: 0.85rem; margin: 0; color: #15803d;">
            All examined candidate regions have synthetic support at or above real support, or differ within natural sampling bounds.
          </p>
        </div>
      `;
    } else {
      cardsContainer.innerHTML = "";
      // Format raw condition strings into readable headings while keeping backend human titles untouched
      const prepared = flaggedCards.map((card) => ({ card, heading: formatLrcRegionHeading(card) }));
      prepared.forEach((item) => {
        const card = item.card;
        const cardEl = document.createElement("div");
        cardEl.className = "lrc-card";
        const realNum = Number(card.real_pct);
        const synthNum = Number(card.synth_pct);
        const barMax = Math.max(realNum || 0, synthNum || 0, 1);
        const realBarW = Math.max(0, Math.min(100, ((realNum || 0) / barMax) * 100));
        const synthBarW = Math.max(0, Math.min(100, ((synthNum || 0) / barMax) * 100));
        const catText = String(card.category || "").trim();
        const statusKey = String(card.status || "").toLowerCase();
        const statusLabel = statusKey === "statistically_supported_underrepresented"
          ? "Strongly underrepresented"
          : (statusKey === "statistically_supported_divergence" ? "Lower than real data" : "");
        const statusCls = statusKey === "statistically_supported_underrepresented" ? "is-strong" : "is-divergent";
        const relPct = (typeof card.relative_gap_pct === "number" && Number.isFinite(card.relative_gap_pct))
          ? `${Math.round(card.relative_gap_pct)}% less common`
          : "";

        cardEl.innerHTML = `
          <div class="lrc-card-top">
            <span class="lrc-card-rank">${escapeHtml(card.rank)}</span>
            <div class="lrc-card-headings">
              <h3 class="lrc-card-name">${escapeHtml(item.heading.title)}</h3>
              <p class="lrc-card-def">${escapeHtml(item.heading.subtitle)}</p>
              ${(catText || statusLabel) ? `
                <div class="lrc-card-tags">
                  ${statusLabel ? `<span class="lrc-status-chip ${statusCls}">${escapeHtml(statusLabel)}</span>` : ""}
                  ${catText ? `<span class="lrc-cat-chip">${escapeHtml(catText)}</span>` : ""}
                </div>
              ` : ""}
            </div>
          </div>

          <div class="lrc-card-stats">
            <div class="lrc-stat-box">
              <span class="lrc-stat-val">${escapeHtml(card.real_pct)}%</span>
              <span class="lrc-stat-sub">in real data</span>
            </div>
            <div class="lrc-stat-box">
              <span class="lrc-stat-val">${escapeHtml(card.synth_pct)}%</span>
              <span class="lrc-stat-sub">in synthetic data</span>
            </div>
            <div class="lrc-fewer-badge">
              <div class="lrc-fewer-val">${escapeHtml(card.fewer_per_100)} fewer</div>
              <div class="lrc-fewer-sub">${escapeHtml(relPct || "per 100")}</div>
            </div>
          </div>

          <div class="lrc-mini-bars" aria-hidden="true">
            <div class="lrc-mini-bar-row">
              <span class="lrc-mini-bar-fill real" style="width:${realBarW.toFixed(1)}%;"></span>
            </div>
            <div class="lrc-mini-bar-row">
              <span class="lrc-mini-bar-fill synth" style="width:${synthBarW.toFixed(1)}%;"></span>
            </div>
          </div>
        `;

        cardsContainer.appendChild(cardEl);
      });
    }

    // 3. Render ONLY the 2 Focused Visualizations with humanized tooltip labels
    const viz = data.visualizations || {};
    const readableNames = flaggedCards.map((c) => formatLrcRegionHeading(c).title);
    if (viz.real_vs_synthetic) {
      const rvsData = {
        ...viz.real_vs_synthetic,
        names: readableNames.length === (viz.real_vs_synthetic.labels || []).length
          ? readableNames
          : viz.real_vs_synthetic.names,
      };
      renderLrcRealVsSynthBarChart("lrcChartRealVsSynthCanvas", rvsData);
    }
    if (viz.representation_gap) {
      const gapData = {
        ...viz.representation_gap,
        full_names: readableNames.length === (viz.representation_gap.ranks || []).length
          ? readableNames
          : viz.representation_gap.full_names,
      };
      renderLrcGapByGroupChart("lrcChartGapCanvas", gapData);
    }
    // Sync final canvas sizing on the next paint after tab activation
    requestAnimationFrame(() => {
      if (loadSeq !== _lrcLoadSeq) return;
      try { State.charts.lrcRealVsSynthChart?.resize(); } catch (_) {}
      try { State.charts.lrcGapChart?.resize(); } catch (_) {}
    });

    // 4. Update Key Takeaway with human-readable region name (no raw expressions)
    const takeawayEl = document.getElementById("lrcKeyTakeawayText");
    if (takeawayEl) {
      if (flaggedCards.length > 0) {
        const topCard = flaggedCards[0];
        const topTitle = formatLrcRegionHeading(topCard).title.toLowerCase();
        const gapVal = topCard.diff_pts ?? topCard.fewer_per_100;
        takeawayEl.textContent =
          `These ${flaggedCards.length} real-world patterns appear less often in the synthetic dataset than in the real dataset. ` +
          `The largest shortfall is in ${topTitle} (${gapVal} percentage points lower), which is the best starting point for improving representation.`;
      } else if (data.key_takeaway) {
        takeawayEl.textContent = data.key_takeaway;
      }
    }
  } catch (err) {
    if (loadSeq !== _lrcLoadSeq) return;
    console.error("Error loading Local Reality Coverage:", err);
    if (cardsContainer) {
      cardsContainer.innerHTML = `
        <div style="grid-column: 1 / -1; padding: 30px; text-align: center; color: #dc2626; background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px;">
          <strong>Error loading Local Reality Coverage:</strong> ${err.message || err}
        </div>
      `;
    }
  }
}

function closeLrcChartDetailModal() {
  const modal = document.getElementById("lrcChartDetailModal");
  if (!modal) return;
  modal.classList.add("hidden");
  document.body.style.overflow = "";
}

function getReadableRegionRef(card) {
  if (!card) return "the top flagged region";
  return formatLrcRegionHeading(card).title.toLowerCase();
}

function openLrcChartDetailModal(kind) {
  const data = State.localRealityCoverageData;
  const modal = document.getElementById("lrcChartDetailModal");
  const titleEl = document.getElementById("lrcChartModalTitle");
  const subEl = document.getElementById("lrcChartModalSub");
  const bodyEl = document.getElementById("lrcChartModalBody");
  if (!data || !modal || !titleEl || !subEl || !bodyEl) return;

  const cards = Array.isArray(data.flagged_cards) ? data.flagged_cards : [];
  const top = cards[0] || null;
  const isGap = kind === "gap";
  const topRef = getReadableRegionRef(top);

  if (!isGap) {
    titleEl.textContent = "Real vs. Synthetic Representation";
    subEl.textContent = "Quick summary of this comparison";

    const takeaway = top
      ? `The largest difference appears in ${topRef}, which occurs in ${top.real_pct}% of real records versus ${top.synth_pct}% of synthetic records.`
      : "No flagged regions showed lower representation in the synthetic dataset.";

    bodyEl.innerHTML = `
      <div class="gfi-pin-box">
        <div class="gfi-pin-label">What the graph shows</div>
        <div class="gfi-pin-value" style="font-weight:500;">It compares how frequently each flagged region appears in the real dataset versus the synthetic dataset.</div>
      </div>
      <div class="gfi-pin-box" style="border-color:#edd09a; background:#fffcf5;">
        <div class="gfi-pin-label" style="color:#8a4e0c;">Main takeaway</div>
        <div class="gfi-pin-value" style="font-weight:500;">${escapeHtml(takeaway)}</div>
      </div>
      <div class="gfi-pin-box" style="background:#f8f6f1;">
        <div class="gfi-pin-label">What this means</div>
        <div class="gfi-pin-value" style="font-weight:500;">These real-world patterns appear less often than expected in the synthetic data, which can weaken how well it reflects the original dataset.</div>
      </div>
    `;
  } else {
    titleEl.textContent = "Representation Gap by Region";
    subEl.textContent = "Quick summary of the observed gap";

    const gapVal = top ? (top.diff_pts ?? top.fewer_per_100) : null;
    const takeaway = top
      ? `The largest gap is in ${topRef}, appearing ${gapVal} percentage points lower in the synthetic data.`
      : "No meaningful representation gaps were flagged across the examined regions.";

    bodyEl.innerHTML = `
      <div class="gfi-pin-box">
        <div class="gfi-pin-label">What this graph shows</div>
        <div class="gfi-pin-value" style="font-weight:500;">It shows how much less often each flagged region appears in the synthetic dataset compared with the real dataset.</div>
      </div>
      <div class="gfi-pin-box" style="border-color:#edd09a; background:#fffcf5;">
        <div class="gfi-pin-label" style="color:#8a4e0c;">Main takeaway</div>
        <div class="gfi-pin-value" style="font-weight:500;">${escapeHtml(takeaway)}</div>
      </div>
      <div class="gfi-pin-box" style="background:#f8f6f1;">
        <div class="gfi-pin-label">What this means</div>
        <div class="gfi-pin-value" style="font-weight:500;">The synthetic dataset is not reproducing these real-world groups at their original frequency, with the biggest shortfall at the top of the chart.</div>
      </div>
    `;
  }

  modal.classList.remove("hidden");
  document.body.style.overflow = "hidden";
}

export function openLrcGroupDetailModal(card) {
  const modalBackdrop = document.getElementById("lrcModalBackdrop");
  if (!modalBackdrop || !card) return;

  const details = card.details || {};

  // Header Elements
  const rankEl = document.getElementById("lrcModalRank");
  const titleEl = document.getElementById("lrcModalTitle");
  const statusEl = document.getElementById("lrcModalStatus");
  const defEl = document.getElementById("lrcModalDefinition");

  const conditionText = card.definition || card.condition || card.description || "";
  if (rankEl) rankEl.textContent = card.rank;
  if (titleEl) titleEl.textContent = card.name;
  if (statusEl) statusEl.textContent = "Underrepresented";
  if (defEl) defEl.textContent = conditionText;

  // Card 1: What does this group include?
  const whatIncludes = document.getElementById("lrcModalWhatIncludes");
  const practicalImp = document.getElementById("lrcModalPracticalImp");
  if (whatIncludes) whatIncludes.textContent = details.what_includes || (conditionText ? `Records matching condition: ${conditionText}.` : "Subgroup slice isolated during candidate mining.");
  if (practicalImp) practicalImp.textContent = details.practical_implications || "This subgroup may represent specific operational or customer characteristics relevant for downstream modeling.";

  // Card 2: How common is this group in each dataset?
  const fewerVal = document.getElementById("lrcModalFewerVal");
  const commonSentence = document.getElementById("lrcModalCommonSentence");
  const relGapText = document.getElementById("lrcModalRelativeGapText");

  if (fewerVal) fewerVal.textContent = `${card.fewer_per_100} fewer per 100`;
  if (commonSentence) commonSentence.textContent = details.how_common_sentence || `The synthetic data has ${card.diff_pts} percentage points lower representation for this group compared to the real data.`;
  if (relGapText) relGapText.textContent = details.relative_gap_explanation || `Relative underrepresentation gap: ${card.relative_gap_pct}%`;

  // Render modal distribution chart
  renderLrcModalGroupCompareChart(
    "lrcModalDistCanvas",
    card.real_pct,
    card.synth_pct,
    card.real_count,
    card.synth_count,
    card.real_total,
    card.synth_total
  );

  // Card 3: How reliable is this finding?
  const realCountEl = document.getElementById("lrcModalRealCount");
  const realPctEl = document.getElementById("lrcModalRealPct");
  const realTotalEl = document.getElementById("lrcModalRealTotal");
  const synthCountEl = document.getElementById("lrcModalSynthCount");
  const synthPctEl = document.getElementById("lrcModalSynthPct");
  const synthTotalEl = document.getElementById("lrcModalSynthTotal");
  const evidencePill = document.getElementById("lrcModalEvidenceStrength");
  const relExp = document.getElementById("lrcModalReliabilityExp");
  const statsDetails = document.getElementById("lrcModalStatsDetails");

  if (realCountEl) realCountEl.textContent = formatNum(card.real_count);
  if (realPctEl) realPctEl.textContent = `${card.real_pct}%`;
  if (realTotalEl) realTotalEl.textContent = formatNum(card.real_total);

  if (synthCountEl) synthCountEl.textContent = formatNum(card.synth_count);
  if (synthPctEl) synthPctEl.textContent = `${card.synth_pct}%`;
  if (synthTotalEl) synthTotalEl.textContent = formatNum(card.synth_total);

  if (evidencePill) {
    evidencePill.textContent = card.evidence_strength || "Moderate";
    if (card.evidence_strength === "Strong") {
      evidencePill.style.background = "#ecfdf5";
      evidencePill.style.color = "#065f46";
      evidencePill.style.borderColor = "#a7f3d0";
    } else if (card.evidence_strength === "Descriptive") {
      evidencePill.style.background = "#fffbeb";
      evidencePill.style.color = "#92400e";
      evidencePill.style.borderColor = "#fde68a";
    } else {
      evidencePill.style.background = "#ecfdf5";
      evidencePill.style.color = "#065f46";
      evidencePill.style.borderColor = "#a7f3d0";
    }
  }

  if (relExp) relExp.textContent = details.reliability_explanation || "Observed representation difference is evaluated against real-versus-real sampling variation.";

  if (statsDetails) {
    const ciDiff = details.ci_diff_95 || [0, 0];
    const ciRef = details.ci_ref_95 || [0, 0];
    const ciSynth = details.ci_synth_95 || [0, 0];
    statsDetails.innerHTML = `
      <div style="display:flex; justify-content:space-between; padding:2px 0;"><span>Real share (estimated range):</span> <strong>[${ciRef[0]}%, ${ciRef[1]}%]</strong></div>
      <div style="display:flex; justify-content:space-between; padding:2px 0;"><span>Synthetic share (estimated range):</span> <strong>[${ciSynth[0]}%, ${ciSynth[1]}%]</strong></div>
      <div style="display:flex; justify-content:space-between; padding:2px 0;"><span>Difference (Real &minus; Synthetic):</span> <strong>[${ciDiff[0]}%, ${ciDiff[1]}%] pts</strong></div>
      <div style="display:flex; justify-content:space-between; padding:2px 0;"><span>Evidence score:</span> <strong>${details.p_value_adjusted || "N/A"}</strong></div>
    `;
  }

  // Card 4: How does this compare to other flagged groups?
  const rankTextEl = document.getElementById("lrcModalRankingText");
  if (rankTextEl) rankTextEl.textContent = details.ranking_text || `Ranked #${card.rank} among flagged groups.`;

  const flaggedCards = State.localRealityCoverageData?.flagged_cards || [];
  renderLrcModalRankingChart("lrcModalRankingCanvas", flaggedCards, card.rank);

  // Card 5: Why might this matter?
  const whyMatterEl = document.getElementById("lrcModalWhyMatter");
  if (whyMatterEl) whyMatterEl.textContent = details.why_might_matter || "Underrepresentation of this subgroup may lead to reduced fidelity or bias in downstream machine learning workflows.";

  // Show Modal
  modalBackdrop.classList.add("active");
}

// =============================================================================
// MODULE 3: AUTHENTICITY GAPS CONTROLLER (Purpose-Driven Redesign)
// =============================================================================

let _agqLoadSeq = 0;
let _agqLoadedSessionId = null;

function cleanAgqFeatureName(raw) {
  return String(raw || "Finding").replace(/\s*&\s*/g, " & ").replace(/\s+/g, " ").trim();
}

function formatAgqDiffShort(finding) {
  if (!finding) return "—";
  const diffRaw = String(finding.difference_and_units || finding.diff_display || "").trim();
  // Clean singular grammar for rule violations
  if (/^1 violations?\b/i.test(diffRaw)) {
    return diffRaw.replace(/^1 violations\b/i, "1 violation").replace(/\s*\(0\.0%\)/, "");
  }
  // If real and synth percentages exist, show clean pp difference honestly
  const rPct = String(finding.real_measurement || "").match(/^(-?\d+(?:\.\d+)?)%$/);
  const sPct = String(finding.synthetic_measurement || "").match(/^(-?\d+(?:\.\d+)?)%$/);
  if (rPct && sPct) {
    const delta = Number(sPct[1]) - Number(rPct[1]);
    const sign = delta > 0 ? "+" : "−";
    return `${sign}${Math.abs(delta).toFixed(1)} pp`;
  }
  // If backend provides "0.71 vs 0.05 (-0.66)", extract the clean delta "−0.66"
  const parenDelta = diffRaw.match(/\(([+-]?\d+(?:\.\d+)?(?:\s+[a-z]+)?)\)/i);
  if (parenDelta) {
    return parenDelta[1].replace(/^-/, "−");
  }
  return diffRaw || "—";
}

function formatAgqValue(val, isViolationSynth = false) {
  const s = String(val ?? "—").trim();
  if (!s) return "—";
  if (isViolationSynth && /^\d+$/.test(s)) {
    return `${s} violation${s === "1" ? "" : "s"}`;
  }
  return s;
}

function getAgqEvidenceBadgeMeta(status) {
  const st = String(status || "").toLowerCase();
  if (st === "supported") return { label: "Supported", cls: "good" };
  if (st.includes("exploratory") || st.includes("review")) return { label: "Needs Review", cls: "warn" };
  return { label: status || "Review", cls: "neutral" };
}

function getAgqPriorityBadgeMeta(priority) {
  const p = String(priority || "").toLowerCase();
  if (p === "high") return { label: "High priority", cls: "alert" };
  if (p === "medium") return { label: "Medium priority", cls: "warn" };
  if (p === "low") return { label: "Low priority", cls: "neutral" };
  return { label: priority || "Standard", cls: "neutral" };
}

function closeAgqFindingModal() {
  const modalBackdrop = document.getElementById("agqModalBackdrop");
  if (!modalBackdrop) return;
  modalBackdrop.style.display = "none";
  document.body.style.overflow = "";
}

export function initAuthenticityGapQuantification() {
  const datasetSelect = document.getElementById("agqDatasetSelect");
  if (datasetSelect) {
    datasetSelect.addEventListener("change", (e) => {
      switchActiveAuditSession(e.target.value);
    });
  }

  const toggleMoreBtn = document.getElementById("btnAgqToggleMore");
  const extraList = document.getElementById("agqExtraFindingsList");
  const toggleArrow = document.getElementById("agqToggleMoreArrow");
  if (toggleMoreBtn && extraList) {
    toggleMoreBtn.addEventListener("click", () => {
      const expanded = toggleMoreBtn.getAttribute("aria-expanded") === "true";
      const nextExpanded = !expanded;
      toggleMoreBtn.setAttribute("aria-expanded", String(nextExpanded));
      extraList.hidden = !nextExpanded;
      if (toggleArrow) toggleArrow.innerHTML = nextExpanded ? "&#9652;" : "&#9662;";
      const lbl = document.getElementById("agqToggleMoreLabel");
      if (lbl) {
        const count = extraList.children.length;
        lbl.textContent = nextExpanded
          ? `Hide additional findings (${count})`
          : `Show ${count} additional finding${count === 1 ? "" : "s"}`;
      }
    });
  }

  const modalBackdrop = document.getElementById("agqModalBackdrop");
  const modalClose = document.getElementById("agqModalClose");
  if (modalClose) {
    modalClose.addEventListener("click", closeAgqFindingModal);
  }
  if (modalBackdrop) {
    modalBackdrop.addEventListener("click", (e) => {
      if (e.target === modalBackdrop) closeAgqFindingModal();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && modalBackdrop && modalBackdrop.style.display === "flex") {
      closeAgqFindingModal();
    }
  });
}

const AGQ_CATEGORY_META = {
  "Changed relationships": {
    label: "Altered relationships",
    sub: "Links between variables differ",
    title: "Links between variables weakened or shifted",
    why: "When paired variables stop moving together as in the real data, models trained on synthetic records can miss key interactions.",
    unitHint: "association",
  },
  "Groups less represented": {
    label: "Underrepresented groups",
    sub: "Real populations appear less often",
    title: "Real-world groups appear less often",
    why: "Groups underrepresented in synthetic data can lead to biased conclusions or weaker accuracy for those populations.",
    unitHint: "of records",
  },
  "Data rule violations": {
    label: "Data rule violations",
    sub: "Expected constraints are broken",
    title: "Expected data rules were broken",
    why: "Invalid synthetic records violate domain expectations and can break downstream checks or pipelines.",
    unitHint: "violations",
  },
  "Different feature patterns": {
    label: "Shifted feature patterns",
    sub: "Typical field values or spread differ",
    title: "Individual feature patterns differ",
    why: "Shifts in typical values or spread change how synthetic records resemble real-world distributions.",
    unitHint: "avg",
  },
};

function formatAgqHumanValue(val, catKey, isSynth = false) {
  const s = String(val ?? "—").trim();
  if (!s) return "—";
  if (catKey === "Data rule violations") {
    if (isSynth && /^\d+$/.test(s)) return `${s} violation${s === "1" ? "" : "s"}`;
    return s;
  }
  if (catKey === "Changed relationships") {
    return `${s} link`;
  }
  if (catKey === "Groups less represented" && /%$/.test(s)) {
    return `${s} of records`;
  }
  return s;
}

function formatAgqHumanDelta(finding) {
  const catKey = String(finding?.gap_category || "");
  const diffRaw = formatAgqDiffShort(finding);
  if (catKey === "Changed relationships" && /^[−+-]?\d/.test(diffRaw)) {
    return diffRaw.startsWith("−") ? `${diffRaw} weaker` : (diffRaw.startsWith("+") ? `${diffRaw} shift` : diffRaw);
  }
  if (catKey === "Groups less represented" && /pp$/i.test(diffRaw)) {
    return `${diffRaw} lower`;
  }
  if (catKey === "Different feature patterns" && /^[−+-]\d/.test(diffRaw)) {
    return `${diffRaw} shift`;
  }
  return diffRaw;
}

export async function loadAuthenticityGapDashboard(sessionId = "benchmark") {
  const loadSeq = ++_agqLoadSeq;
  const selectSession = document.getElementById("agqDatasetSelect");
  if (selectSession) {
    selectSession.innerHTML = "";
    const bOpt = document.createElement("option");
    bOpt.value = "benchmark";
    bOpt.textContent = "Bank Marketing Benchmark";
    if (sessionId === "benchmark") bOpt.selected = true;
    selectSession.appendChild(bOpt);

    const sessions = State.sessions || [];
    sessions.forEach((s) => {
      const sid = s.id || s.session_id;
      if (sid !== "benchmark") {
        const opt = document.createElement("option");
        opt.value = sid;
        opt.textContent = `${s.name || sid} (${s.domain || "Tabular"})`;
        if (sid === sessionId) opt.selected = true;
        selectSession.appendChild(opt);
      }
    });
  }

  const topList = document.getElementById("agqTopFindingsList");
  if (topList) {
    topList.innerHTML = `<div class="agq-rd-empty">Loading authenticity gaps&hellip;</div>`;
  }

  try {
    const data = await API.getAuthenticityGapSummary(sessionId);
    if (loadSeq !== _agqLoadSeq) return;
    if (!data || data.error) {
      throw new Error(data?.message || data?.error || "Failed to load Authenticity Gaps.");
    }
    _agqLoadedSessionId = sessionId;
    State.authenticityGapData = data;

    const summary = data.audit_summary || {};
    const findings = Array.isArray(data.findings) ? data.findings : [];
    const dist = data.gap_types_distribution || {};
    const categories = Array.isArray(dist.categories) ? dist.categories : [];
    const eqItems = Array.isArray(data.evidence_quality) ? data.evidence_quality : [];

    // A. Plain-English Authenticity Verdict Summary
    const headlineEl = document.getElementById("agqVerdictHeadline");
    const verdictEl = document.getElementById("agqVerdictText");
    const suppEl = document.getElementById("agqSupportedCount");
    const revEl = document.getElementById("agqReviewCount");
    const confirmedTotal = Number(summary.supported_by_evidence ?? 0);
    const exploratoryTotal = Number(summary.need_further_review ?? 0);
    if (suppEl) suppEl.textContent = formatNum(confirmedTotal);
    if (revEl) revEl.textContent = formatNum(exploratoryTotal);

    const themeGroups = buildAgqThemeGroups(findings, categories, summary);
    const topThemes = themeGroups.filter((g) => g.isHighPriority || g.supportedCount > 0);
    if (headlineEl && verdictEl) {
      if (data.status === "pending_audit" || data.has_active_audit === false) {
        headlineEl.textContent = "Audit has not been completed yet";
        verdictEl.textContent = "Run the full audit to evaluate authenticity gaps between your real and synthetic datasets.";
      } else if (findings.length === 0) {
        headlineEl.textContent = "No major authenticity gaps detected";
        verdictEl.textContent = "Your synthetic dataset did not show statistically meaningful differences across the checks evaluated in this module.";
      } else {
        const sortedCats = [...categories].filter((c) => Number(c.count || 0) > 0).sort((a, b) => Number(b.count || 0) - Number(a.count || 0));
        const leadCatMeta = sortedCats[0] ? (AGQ_CATEGORY_META[sortedCats[0].name] || { label: sortedCats[0].name.toLowerCase() }) : null;
        headlineEl.textContent = leadCatMeta
          ? `${leadCatMeta.label} account for the largest share of differences`
          : `${formatNum(summary.gaps_identified ?? findings.length)} authenticity differences identified`;
        const focusLabels = topThemes.slice(0, 2).map((t) => t.shortLabel.toLowerCase());
        const focusClause = focusLabels.length === 2
          ? `Focus first on ${focusLabels[0]} and ${focusLabels[1]}.`
          : (focusLabels.length === 1 ? `Focus first on ${focusLabels[0]}.` : "Review the findings below to assess their impact.");
        verdictEl.textContent =
          `Across ${formatNum(summary.total_features ?? 0)} features, ${formatNum(confirmedTotal)} differences passed statistical confirmation` +
          (exploratoryTotal > 0 ? ` and ${formatNum(exploratoryTotal)} are smaller exploratory signals.` : `.`) +
          ` ${focusClause}`;
      }
    }

    // Status strip strictly for pending or exploratory evaluation mode
    const statusStrip = document.getElementById("agqStatusStrip");
    if (statusStrip) {
      if (data.status === "pending_audit" || data.has_active_audit === false) {
        statusStrip.hidden = false;
        statusStrip.className = "agq-rd-status-strip warn";
        statusStrip.textContent = "Audit execution pending for this session. Run the audit to compute authenticity gaps.";
      } else if (data.evaluation_mode === "exploratory_in_sample") {
        statusStrip.hidden = false;
        statusStrip.className = "agq-rd-status-strip warn";
        statusStrip.textContent = "Exploratory in-sample mode: findings were evaluated on the same data and should be interpreted with caution.";
      } else {
        statusStrip.hidden = true;
      }
    }

    // B1. Gap Categories — Crisp Native Vector DOM Horizontal Bar Chart with plain-language labels
    renderAgqCrispCategoryChart("agqCategoryChart", categories);

    const distCaption = document.getElementById("agqDistributionCaption");
    if (distCaption) {
      const totalGaps = Number(dist.total_gaps ?? summary.gaps_identified ?? 0);
      const topCat = [...categories].sort((a, b) => Number(b.count || 0) - Number(a.count || 0))[0];
      const topFriendly = topCat ? (AGQ_CATEGORY_META[topCat.name]?.label || topCat.name) : "";
      distCaption.innerHTML = topCat && Number(topCat.count || 0) > 0
        ? `<span>Most common issue type: <strong>${escapeHtml(topFriendly)}</strong> (${escapeHtml(topCat.count)} of ${escapeHtml(totalGaps)})</span>`
        : `<span>${escapeHtml(totalGaps)} gaps categorized</span>`;
    }

    // B2. Evidence & Reliability (Concise & plain-English)
    const eqList = document.getElementById("agqEvidenceQualityList");
    if (eqList) {
      if (eqItems.length === 0) {
        eqList.innerHTML = `<div class="agq-rd-ev-row"><div class="agq-rd-ev-meta"><div class="agq-rd-ev-title">Evidence summary unavailable</div><div class="agq-rd-ev-desc">No reliability checks were returned for this session.</div></div></div>`;
      } else {
        eqList.innerHTML = eqItems.map((item) => {
          const st = String(item.status || "").toLowerCase();
          const pillCls = st === "good" ? "good" : (st === "moderate" ? "warn" : "alert");
          return `
            <div class="agq-rd-ev-row">
              <div class="agq-rd-ev-meta">
                <div class="agq-rd-ev-title">${escapeHtml(item.title || item.name || "Check")}</div>
                <div class="agq-rd-ev-desc">${escapeHtml(item.subtitle || item.desc || "")}</div>
              </div>
              <span class="agq-rd-pill ${pillCls}">${escapeHtml(item.badge || item.status || "Info")}</span>
            </div>
          `;
        }).join("");
      }
    }

    const eqFoot = document.getElementById("agqEvidenceFootnote");
    if (eqFoot) {
      eqFoot.innerHTML = `<span><strong>Confirmed</strong> passed statistical checks; <strong>exploratory</strong> signals need caution.</span>`;
    }

    // C. Most Important Authenticity Gaps — User-Focused Issue Cards with Pinpointed View Details
    const subEl = document.getElementById("agqTopFindingsSub");
    if (subEl) {
      subEl.textContent = themeGroups.length > 0
        ? `Top issue areas behind your synthetic dataset's authenticity differences. Click View Details for key examples.`
        : "No meaningful authenticity issues were flagged in this audit.";
    }

    if (topList) {
      if (data.status === "pending_audit" || data.has_active_audit === false) {
        topList.innerHTML = `<div class="agq-rd-empty" style="grid-column:1 / -1;">Run the audit to evaluate authenticity gaps for this dataset pair.</div>`;
      } else if (themeGroups.length === 0) {
        topList.innerHTML = `<div class="agq-rd-empty" style="grid-column:1 / -1;">No meaningful authenticity gaps were flagged for this audit.</div>`;
      } else {
        topList.innerHTML = "";
        themeGroups.forEach((g) => {
          const card = document.createElement("article");
          card.className = `agq-rd-theme-card ${g.isHighPriority ? "is-priority" : ""}`;
          card.innerHTML = `
            <div class="agq-rd-theme-head">
              <h3 class="agq-rd-theme-title">${escapeHtml(g.title)}</h3>
              <span class="agq-rd-theme-count">${escapeHtml(g.countLabel)}</span>
            </div>
            <div class="agq-rd-theme-tags">
              <span class="agq-rd-pill ${g.evCls}">${escapeHtml(g.evLabel)}</span>
            </div>
            <p class="agq-rd-theme-desc">${escapeHtml(g.description)}</p>
            ${g.exampleHtml}
            <div class="agq-rd-theme-foot">
              ${g.whyText ? `<div class="agq-rd-theme-why"><strong>Why it matters:</strong> ${escapeHtml(g.whyText)}</div>` : `<span></span>`}
              <button type="button" class="agq-rd-detail-btn">View Details &rarr;</button>
            </div>
          `;
          card.querySelector(".agq-rd-detail-btn")?.addEventListener("click", () => openAgqThemeModal(g));
          topList.appendChild(card);
        });
      }
    }
  } catch (err) {
    if (loadSeq !== _agqLoadSeq) return;
    console.error("Error loading Authenticity Gaps:", err);
    if (topList) {
      topList.innerHTML = `<div class="agq-rd-empty" style="grid-column:1 / -1; background:#fef2f2; border-color:#fecaca; color:#991b1b;"><strong>Error loading Authenticity Gaps:</strong> ${escapeHtml(err.message || err)}</div>`;
    }
  }
}

function humanizeAgqItemLabel(raw) {
  const s = String(raw || "").replace(/\s*&\s*/g, " & ").replace(/\s+/g, " ").trim();
  if (!s) return "feature";
  // Raw technical condition expression -> reuse readable Module 2 formatter
  if (/[:≤≥<>]|\bto\b/i.test(s)) {
    return formatLrcRegionHeading({ name: s }).title.toLowerCase();
  }
  // Relationship pair "cons.price.idx & euribor3m" -> human labels
  if (s.includes(" & ")) {
    return s.split(" & ").map((part) => {
      const k = part.trim().toLowerCase();
      return LRC_FIELD_LABELS[k] || part.trim().replace(/[._]/g, " ");
    }).join(" & ");
  }
  // Single column name "Emp.var.rate" -> "employment variation"
  const lower = s.toLowerCase();
  if (LRC_FIELD_LABELS[lower]) return LRC_FIELD_LABELS[lower];
  return s.replace(/[._]/g, " ");
}

function renderAgqCrispCategoryChart(containerId, categories) {
  const container = document.getElementById(containerId);
  if (!container) return;

  const valid = (Array.isArray(categories) ? categories : []).filter((c) => Number(c.count || 0) > 0);
  if (valid.length === 0) {
    container.innerHTML = `<div class="agq-rd-empty" style="padding:18px;">No gaps detected across audit categories.</div>`;
    return;
  }

  const maxCount = Math.max(...valid.map((c) => Number(c.count || 0)), 1);
  // Pick clean even ceiling tick (matches previous axis readability)
  const step = maxCount <= 6 ? 1 : (maxCount <= 14 ? 2 : Math.ceil(maxCount / 5));
  const axisMax = Math.ceil(maxCount / step) * step;
  const ticks = [];
  for (let v = 0; v <= axisMax; v += step) ticks.push(v);

  const rowsHtml = valid.map((c) => {
    const rawKey = c.name || c.category || "Other";
    const meta = AGQ_CATEGORY_META[rawKey] || { label: rawKey, sub: "" };
    const count = Number(c.count || 0);
    const pctShare = c.percentage !== undefined ? `${c.percentage}%` : "";
    const widthPct = Math.max(2, (count / axisMax) * 100);
    const color = c.color || "#0e4b31";
    const tipText = `${meta.label}: ${count} gap${count === 1 ? "" : "s"}${pctShare ? ` (${pctShare})` : ""}`;
    return `
      <div class="agq-rd-hbar-row" tabindex="0" aria-label="${escapeHtml(tipText)}">
        <div class="agq-rd-hbar-label-wrap">
          <span class="agq-rd-hbar-label">${escapeHtml(meta.label)}</span>
          ${meta.sub ? `<span class="agq-rd-hbar-sub">${escapeHtml(meta.sub)}</span>` : ""}
        </div>
        <div class="agq-rd-hbar-track">
          <div class="agq-rd-hbar-fill" style="width:${widthPct.toFixed(2)}%; background-color:${escapeHtml(color)};"></div>
        </div>
        <span class="agq-rd-hbar-val">${escapeHtml(count)}</span>
        <div class="agq-rd-hbar-tip" role="tooltip">${escapeHtml(tipText)}</div>
      </div>
    `;
  }).join("");

  const ticksHtml = ticks.map((t) => `<span>${t}</span>`).join("");
  container.innerHTML = `
    <div class="agq-rd-hbar-rows">${rowsHtml}</div>
    <div class="agq-rd-hbar-axis" aria-hidden="true">
      <span></span>
      <div class="agq-rd-hbar-ticks">${ticksHtml}</div>
      <span></span>
    </div>
  `;
}

function buildAgqThemeGroups(findings, categories, summary = {}) {
  const catOrder = [
    "Data rule violations",
    "Changed relationships",
    "Groups less represented",
    "Different feature patterns",
  ];

  const byCat = new Map();
  findings.forEach((f) => {
    const k = String(f.gap_category || "").trim();
    if (!byCat.has(k)) byCat.set(k, []);
    byCat.get(k).push(f);
  });

  const groups = [];
  catOrder.forEach((key) => {
    const meta = AGQ_CATEGORY_META[key];
    const items = byCat.get(key) || [];
    const catEntry = categories.find((c) => c.name === key || c.category === key);
    const totalCount = Number(catEntry?.count ?? items.length);
    if (totalCount === 0 && items.length === 0) return;

    const supportedCount = items.filter((x) => String(x.evidence_status || "").toLowerCase() === "supported").length;
    const reviewCount = items.length - supportedCount;
    const hasHigh = items.some((x) => String(x.priority || "").toLowerCase() === "high");

    const evLabel = supportedCount === items.length
      ? "Statistically confirmed"
      : (supportedCount === 0 ? "Exploratory — review with caution" : `${supportedCount} confirmed • ${reviewCount} exploratory`);
    const evCls = supportedCount === items.length ? "good" : (supportedCount === 0 ? "warn" : "neutral");

    const cleanNames = [];
    items.forEach((it) => {
      const nm = humanizeAgqItemLabel(it.feature_or_group || it.feature);
      if (nm && !cleanNames.includes(nm) && cleanNames.length < 2) cleanNames.push(nm);
    });

    const lead = items[0] || null;
    let description = "";
    if (key === "Data rule violations") {
      const feat = cleanNames[0] || "a dataset field";
      const leadSynth = Number(lead?.synthetic_measurement);
      description = leadSynth === 1
        ? `A synthetic record breaks an expected rule for ${feat}.`
        : `Synthetic records break expected domain rules for ${feat}.`;
    } else if (key === "Changed relationships") {
      description = cleanNames.length >= 2
        ? `Paired variables move together less strongly than in the real data, led by ${cleanNames[0]} and ${cleanNames[1]}.`
        : `Relationships between paired variables differ from the real dataset.`;
    } else if (key === "Groups less represented") {
      description = cleanNames.length >= 2
        ? `Real-world groups appear less often in the synthetic data, notably ${cleanNames[0]} and ${cleanNames[1]}.`
        : `Several real-world groups appear less often than in the real dataset.`;
    } else {
      const exploratoryOnly = supportedCount === 0 && reviewCount > 0;
      const listPhrase = cleanNames.length >= 2 ? `${cleanNames[0]} and ${cleanNames[1]}` : (cleanNames[0] || "individual fields");
      description = exploratoryOnly
        ? `Small, exploratory shifts appear in fields such as ${listPhrase}; address confirmed issues first.`
        : `Individual field values differ from real-world patterns, led by ${listPhrase}.`;
    }

    let exampleHtml = "";
    if (lead) {
      const exName = humanizeAgqItemLabel(lead.feature_or_group || lead.feature);
      const realStr = formatAgqHumanValue(lead.real_measurement, key, false);
      const synthStr = formatAgqHumanValue(lead.synthetic_measurement, key, true);
      const diffStr = formatAgqHumanDelta(lead);
      exampleHtml = `
        <div class="agq-rd-theme-evidence">
          <div class="agq-rd-theme-ev-head">Strongest example &mdash; ${escapeHtml(exName)}</div>
          <div class="agq-rd-theme-ev-vals">
            <span>Real: <strong>${escapeHtml(realStr)}</strong></span>
            <span>Synthetic: <strong>${escapeHtml(synthStr)}</strong></span>
            <span class="agq-rd-theme-ev-diff">${escapeHtml(diffStr)}</span>
          </div>
        </div>
      `;
    }

    const omittedNote = (key === "Changed relationships" && summary.findings_truncated && Number(summary.relationship_findings_omitted || 0) > 0)
      ? `${summary.relationship_findings_omitted} additional lower-ranked relationship pairs are not listed in this summary.`
      : "";

    groups.push({
      key,
      shortLabel: meta.label,
      title: meta.title,
      countLabel: `${totalCount} gap${totalCount === 1 ? "" : "s"}`,
      evLabel,
      evCls,
      supportedCount,
      reviewCount,
      isHighPriority: hasHigh,
      description,
      exampleHtml,
      whyText: meta.why,
      items: items.slice(0, 3),
      omittedNote,
    });
  });

  return groups.sort((a, b) => Number(b.isHighPriority) - Number(a.isHighPriority));
}

export function renderAgqDetailedView() {
  // Inline Detailed View removed in favor of the focused View Details modal.
}

function openAgqThemeModal(group) {
  const modalBackdrop = document.getElementById("agqModalBackdrop");
  if (!modalBackdrop || !group) return;

  const titleEl = document.getElementById("agqModalTitle");
  const tagsEl = document.getElementById("agqModalTags");
  const whatEl = document.getElementById("agqModalWhatFound");
  const exWrap = document.getElementById("agqModalExamplesWrap");
  const exList = document.getElementById("agqModalExamplesList");
  const evTextEl = document.getElementById("agqModalEvidenceText");
  const caveatEl = document.getElementById("agqModalCaveatNote");

  if (titleEl) titleEl.textContent = group.title;
  if (tagsEl) {
    tagsEl.innerHTML = `
      <span class="agq-rd-pill neutral">${escapeHtml(group.countLabel)}</span>
      <span class="agq-rd-pill ${group.evCls}">${escapeHtml(group.evLabel)}</span>
    `;
  }
  if (whatEl) whatEl.textContent = `${group.description} ${group.whyText}`;

  const examples = Array.isArray(group.items) ? group.items : [];
  if (exWrap && exList) {
    if (examples.length === 0) {
      exWrap.hidden = true;
    } else {
      exWrap.hidden = false;
      exList.innerHTML = examples.map((f) => {
        const nm = humanizeAgqItemLabel(f.feature_or_group || f.feature);
        const rStr = formatAgqHumanValue(f.real_measurement, group.key, false);
        const sStr = formatAgqHumanValue(f.synthetic_measurement, group.key, true);
        const dStr = formatAgqHumanDelta(f);
        return `
          <div class="agq-rd-modal-ex-row">
            <span class="agq-rd-modal-ex-name">${escapeHtml(nm.charAt(0).toUpperCase() + nm.slice(1))}</span>
            <span class="agq-rd-modal-ex-vals">
              <span>Real: <strong>${escapeHtml(rStr)}</strong></span>
              <span>Synthetic: <strong>${escapeHtml(sStr)}</strong></span>
              <span class="agq-rd-theme-ev-diff" style="margin-left:0;">${escapeHtml(dStr)}</span>
            </span>
          </div>
        `;
      }).join("");
    }
  }

  if (evTextEl) {
    if (group.supportedCount > 0 && group.reviewCount === 0) {
      evTextEl.textContent = "All listed findings in this category passed statistical confirmation checks against the real dataset.";
    } else if (group.supportedCount === 0) {
      evTextEl.textContent = "These findings are exploratory signals only and should be interpreted with caution before changing your synthetic data.";
    } else {
      evTextEl.textContent = `${group.supportedCount} of these findings passed statistical confirmation checks, while ${group.reviewCount} remain exploratory and need caution.`;
    }
  }
  if (caveatEl) {
    caveatEl.textContent = group.omittedNote || "";
    caveatEl.hidden = !group.omittedNote;
  }

  modalBackdrop.style.display = "flex";
  document.body.style.overflow = "hidden";
}

export function openAgqFindingModal(finding) {
  if (!finding) return;
  const cat = String(finding.gap_category || "");
  const meta = AGQ_CATEGORY_META[cat] || { label: cat || "Gap", title: humanizeAgqItemLabel(finding.feature_or_group || finding.feature), why: "" };
  openAgqThemeModal({
    key: cat,
    title: meta.title,
    countLabel: "1 finding",
    evCls: String(finding.evidence_status || "").toLowerCase() === "supported" ? "good" : "warn",
    evLabel: String(finding.evidence_status || "").toLowerCase() === "supported" ? "Statistically confirmed" : "Exploratory — review with caution",
    description: String(finding.summary_text || "").trim(),
    whyText: String(finding.why_might_matter || meta.why || "").trim(),
    items: [finding],
    supportedCount: String(finding.evidence_status || "").toLowerCase() === "supported" ? 1 : 0,
    reviewCount: String(finding.evidence_status || "").toLowerCase() === "supported" ? 0 : 1,
    omittedNote: "",
  });
}





export async function refreshResultsOverview(sessionId = null) {
  const sid = sessionId || State.activeSessionId || "benchmark";

  // Refresh sessions list if needed so metadata reflects the exact selected audit
  try {
    if (!Array.isArray(State.sessions) || State.sessions.length === 0 || !State.sessions.some((s) => (s.id === sid || s.session_id === sid))) {
      const sData = await API.getSessions();
      if (sData && Array.isArray(sData.sessions)) {
        State.sessions = sData.sessions;
      }
    }
  } catch (_) {}

  const session = (State.sessions || []).find((s) => (s.id === sid || s.session_id === sid)) || null;

  // Completed On (strictly real backend timestamp)
  const completedEl = document.getElementById("s5MetaCompleted");
  if (completedEl) {
    if (session?.created_at) {
      const dt = new Date(session.created_at);
      if (!Number.isNaN(dt.getTime())) {
        const datePart = dt.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
        const timePart = dt.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false });
        completedEl.textContent = `${datePart} • ${timePart}`;
      } else {
        completedEl.textContent = "—";
      }
    } else {
      completedEl.textContent = "—";
    }
  }

  // Datasets Analyzed (honest row counts; never invent equal sizes)
  const datasetsEl = document.getElementById("s5MetaDatasets");
  if (datasetsEl) {
    const rRows = Number(session?.real_rows || 0);
    const sRows = Number(session?.synth_rows || 0);
    if (rRows > 0 && sRows > 0) {
      datasetsEl.textContent = rRows === sRows
        ? `${rRows.toLocaleString()} rows each`
        : `${rRows.toLocaleString()} real • ${sRows.toLocaleString()} synth`;
    } else if (rRows > 0) {
      datasetsEl.textContent = `${rRows.toLocaleString()} real rows`;
    } else if (session?.real_filename || session?.synth_filename) {
      datasetsEl.textContent = session.name || "Saved dataset pair";
    } else {
      datasetsEl.textContent = "—";
    }
  }

  // Check real availability of Module 4 (Downstream Predictive Utility) for this exact session
  let mod4Available = true;
  let mod4Failed = false;
  let mod4Note = "Model performance using synthetic data, where applicable.";
  try {
    const utilRes = await API.getControlledUtility(sid);
    const uStat = String(utilRes?.status || "").toLowerCase();
    if (uStat === "failed" || uStat === "error") {
      mod4Available = false;
      mod4Failed = true;
      mod4Note = utilRes?.reason || utilRes?.message || "Predictive evaluation failed. Open the module to inspect or retry.";
    } else {
      const hasUtilityData = Boolean(
        utilRes &&
        !utilRes.error &&
        uStat !== "unavailable" &&
        uStat !== "skipped" &&
        uStat !== "ineligible"
      );
      if (!hasUtilityData) {
        mod4Available = false;
        mod4Note = utilRes?.reason || "Not computed for this audit (no target column or ineligible).";
      }
    }
  } catch (err) {
    // 404 means utility results were not produced for this audit
    if (String(err?.message || "").includes("404") || String(err?.message || "").toLowerCase().includes("not found")) {
      mod4Available = false;
      mod4Note = "Not computed for this audit (no target column or ineligible).";
    }
  }

  const badge = document.getElementById("s5AuditStatusBadge");
  const badgeText = document.getElementById("s5AuditStatusText");
  const rawOverall = String(session?.overall_status || session?.lifecycle_state || session?.status || "COMPLETED").toUpperCase();
  const isPartialS5 = rawOverall === "PARTIALLY COMPLETED" || mod4Failed;
  const isCompleted = !isPartialS5 && (rawOverall === "COMPLETED" || rawOverall === "DONE" || sid === "benchmark");
  if (badge && badgeText) {
    badge.className = `s5-status-badge ${isCompleted ? "" : "status-pending"}`;
    badgeText.textContent = isPartialS5 ? "PARTIALLY COMPLETED" : (isCompleted ? "AUDIT COMPLETED" : rawOverall.replace(/_/g, " "));
  }

  const cardMod4 = document.getElementById("s5CardMod4");
  const descMod4 = document.getElementById("s5DescMod4");
  const btnMod4 = document.getElementById("btnGoModule4");
  const btnMod4Lbl = document.getElementById("btnGoModule4Label");
  if (cardMod4) cardMod4.classList.toggle("is-unavailable", !mod4Available);
  if (descMod4) descMod4.textContent = mod4Note;
  if (btnMod4) btnMod4.classList.toggle("is-secondary", !mod4Available);
  if (btnMod4Lbl) btnMod4Lbl.textContent = mod4Failed ? "View Error" : (mod4Available ? "View Results" : "Not Available");

  // Actual Analysis Modules count
  const modulesEl = document.getElementById("s5MetaModules");
  if (modulesEl) {
    const count = mod4Available ? 5 : 4;
    modulesEl.textContent = `${count} modules`;
  }
}

async function populatePositiveLabelSelect(sessionId, column, wrapEl, selectEl, preferredLabel = null, hintEl = null) {
  if (!wrapEl || !selectEl) return;
  selectEl.innerHTML = `<option value="">-- Select positive class --</option>`;
  wrapEl.dataset.needsExplicit = "false";
  if (!sessionId || !column) {
    wrapEl.style.display = "none";
    return;
  }
  const reqKey = `${sessionId}::${column}`;
  wrapEl.dataset.reqKey = reqKey;
  try {
    const resp = await fetch(`/api/downstream-utility/target-info?session_id=${encodeURIComponent(sessionId)}&column=${encodeURIComponent(column)}`);
    if (!resp.ok) {
      wrapEl.style.display = "none";
      return;
    }
    const info = await resp.json();
    if (wrapEl.dataset.reqKey !== reqKey) return;
    const classes = Array.isArray(info.classes) ? info.classes : [];
    if (!info.is_binary || classes.length < 2) {
      wrapEl.style.display = "none";
      if (hintEl && info.reason) hintEl.textContent = info.reason;
      return;
    }
    const chosen = (preferredLabel !== null && preferredLabel !== undefined && preferredLabel !== "" && classes.includes(String(preferredLabel)))
      ? String(preferredLabel)
      : (info.default_positive_label !== null && info.default_positive_label !== undefined ? String(info.default_positive_label) : "");
    classes.forEach((cls) => {
      const opt = document.createElement("option");
      opt.value = cls;
      opt.textContent = cls;
      if (chosen !== "" && cls === chosen) opt.selected = true;
      selectEl.appendChild(opt);
    });
    wrapEl.dataset.needsExplicit = (info.needs_explicit_positive_label && !chosen) ? "true" : "false";
    wrapEl.style.display = (wrapEl.id === "mod4PositiveLabelWrap") ? "inline-flex" : "block";
    if (hintEl) {
      hintEl.textContent = info.needs_explicit_positive_label
        ? `Ambiguous binary labels (${classes.join(", ")}). Please explicitly choose the positive class.`
        : `Default positive class '${info.default_positive_label}' selected (you can change it if needed).`;
    }
  } catch (_) {
    wrapEl.style.display = "none";
  }
}

let _mod4LoadSeq = 0;

export async function loadDownstreamUtilityTab(sessionId = "benchmark") {
  const loadSeq = ++_mod4LoadSeq;
  const datasetSelect = document.getElementById("mod4DatasetSelect");
  if (datasetSelect) {
    datasetSelect.innerHTML = "";
    const bOpt = document.createElement("option");
    bOpt.value = "benchmark";
    bOpt.textContent = "Bank Marketing (bank-full)";
    if (sessionId === "benchmark") bOpt.selected = true;
    datasetSelect.appendChild(bOpt);

    const sessions = State.sessions || [];
    sessions.forEach((s) => {
      const sid = s.id || s.session_id;
      if (sid !== "benchmark") {
        const opt = document.createElement("option");
        opt.value = sid;
        opt.textContent = `${s.name || sid} (${s.domain || "Tabular"})`;
        if (sid === sessionId) opt.selected = true;
        datasetSelect.appendChild(opt);
      }
    });
    if (!datasetSelect.dataset.switchListener) {
      datasetSelect.dataset.switchListener = "true";
      datasetSelect.addEventListener("change", (e) => {
        const chosenSid = e.target.value;
        if (chosenSid) switchActiveAuditSession(chosenSid);
      });
    }
  }

  // Immediately clear stale target/positive-class controls when switching sessions
  const _m4WrapReset = document.getElementById("mod4PositiveLabelWrap");
  const _m4PosReset = document.getElementById("mod4PositiveLabel");
  const _m4TgtReset = document.getElementById("mod4TargetSelect");
  const _m4FailReset = document.getElementById("mod4FailureBanner");
  if (_m4FailReset) { _m4FailReset.style.display = "none"; _m4FailReset.textContent = ""; }
  if (_m4WrapReset) { _m4WrapReset.style.display = "none"; _m4WrapReset.dataset.needsExplicit = "false"; _m4WrapReset.dataset.reqKey = ""; }
  if (_m4PosReset) _m4PosReset.innerHTML = `<option value="">-- Select positive class --</option>`;
  if (_m4TgtReset) _m4TgtReset.innerHTML = `<option value="">-- Loading columns... --</option>`;

  const tbody = document.getElementById("utilityTableBodyMod4");
  if (tbody) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; padding: 24px;"><span class="spinner"></span> Loading model comparison...</td></tr>`;
  }

  try {
    const res = await API.getControlledUtility(sessionId);
    if (loadSeq !== _mod4LoadSeq) return;
    if (typeof renderUtilityChart === "function") {
      renderUtilityChart("utilityChartCanvasMod4", res);
    }

    const failBanner = document.getElementById("mod4FailureBanner");
    const m4StatusUpper = (res && res.module4_result && res.module4_result.status)
      ? String(res.module4_result.status).toUpperCase()
      : "";
    const isFailedEval = Boolean(res && (res.status === "failed" || res.status === "error" || m4StatusUpper === "FAILED"));
    if (failBanner) {
      if (isFailedEval) {
        const m4Errs = (res.module4_result && Array.isArray(res.module4_result.validation_errors))
          ? res.module4_result.validation_errors.join("; ")
          : "";
        const errMsg = m4Errs || res.message || "Module 4 evaluation or provenance check failed.";
        failBanner.style.display = "block";
        failBanner.textContent = `FAILED — ${errMsg}`;
      } else {
        failBanner.style.display = "none";
        failBanner.textContent = "";
      }
    }

    const statusBanner = document.getElementById("mod4StatusBanner");
    const statusBannerText = document.getElementById("mod4StatusBannerText");
    const m4RawStatus = res && res.status ? String(res.status).toLowerCase() : "";
    if (statusBanner && statusBannerText) {
      if (m4RawStatus === "skipped") {
        statusBanner.style.display = "block";
        statusBanner.style.background = "#f8fafc";
        statusBanner.style.borderColor = "#cbd5e1";
        statusBanner.style.color = "#334155";
        statusBannerText.textContent = `Skipped — ${res.reason || "No binary target column was selected for downstream utility evaluation."}`;
      } else if (m4RawStatus === "ineligible") {
        statusBanner.style.display = "block";
        statusBanner.style.background = "#fef3c7";
        statusBanner.style.borderColor = "#fcd34d";
        statusBanner.style.color = "#92400e";
        statusBannerText.textContent = `Ineligible (Binary Classification Only) — ${res.reason || "Selected target column is not eligible for binary predictive evaluation."}`;
      } else {
        statusBanner.style.display = "none";
        statusBannerText.textContent = "";
      }
    }

    if (tbody && res) {
      if (m4RawStatus === "skipped" || m4RawStatus === "ineligible") {
        const label = m4RawStatus === "skipped" ? "Evaluation Skipped" : "Target Ineligible";
        const detail = escapeHtml(res.reason || "Select a binary target column to evaluate predictive utility.");
        tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: #475569; padding: 18px;"><strong>${label}:</strong> ${detail}</td></tr>`;
      } else if (isFailedEval) {
        const errDetail = String(
          res.message
          || (res.module4_result && Array.isArray(res.module4_result.validation_errors) && res.module4_result.validation_errors.join("; "))
          || "Downstream utility evaluation or provenance isolation failed."
        ).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        tbody.innerHTML = `
          <tr style="background: #fef2f2;">
            <td colspan="5" style="color: #991b1b; font-weight: 600; padding: 18px;">
              Evaluation Failed — ${errDetail}
            </td>
          </tr>
        `;
      } else if (res.trtr_baseline && res.tstr_synthetic) {
        const trtr = res.trtr_baseline;
        const tstr = res.tstr_synthetic;
        const diff = res.utility_difference || {};
        const isSizeMatched = res.comparison_basis === "size_matched";
        const rN = typeof trtr.training_samples === "number" ? trtr.training_samples.toLocaleString() : "—";
        const sN = typeof tstr.training_samples === "number" ? tstr.training_samples.toLocaleString() : "—";
        const tN = typeof trtr.test_samples === "number" ? trtr.test_samples.toLocaleString() : "—";
        const basisTag = isSizeMatched ? " [Size-Matched]" : "";
        const unadj = res.unadjusted_comparison;
        const unadjRow = (unadj && unadj.utility_difference)
          ? `<tr style="background: #f8fafc; color: #64748b; font-size: 0.8rem;">
              <td>4. Unadjusted Delta (TSTR n=${Number(unadj.tstr_synthetic?.training_samples || 0).toLocaleString()} vs TRTR n=${Number(unadj.trtr_baseline?.training_samples || 0).toLocaleString()})</td>
              <td class="num">${_fmtMetric(unadj.utility_difference.balanced_accuracy_gap, true)}</td>
              <td class="num">${_fmtMetric(unadj.utility_difference.macro_f1_gap, true)}</td>
              <td class="num">${_fmtMetric(unadj.utility_difference.roc_auc_gap, true)}</td>
              <td class="num">${_fmtMetric(unadj.utility_difference.pr_auc_gap, true)}</td>
            </tr>`
          : "";
        tbody.innerHTML = `
          <tr style="background: #ecfdf5;">
            <td style="font-weight: 600;">1. Real Training Data (TRTR${basisTag}, n=${escapeHtml(rN)})</td>
            <td class="num">${_fmtMetric(trtr.balanced_accuracy)}</td>
            <td class="num">${_fmtMetric(trtr.macro_f1)}</td>
            <td class="num" style="font-weight: 700;">${_fmtMetric(trtr.roc_auc)}</td>
            <td class="num">${_fmtMetric(trtr.pr_auc)}</td>
          </tr>
          <tr>
            <td style="font-weight: 500;">2. Synthetic Training Data (TSTR${basisTag}, n=${escapeHtml(sN)})</td>
            <td class="num">${_fmtMetric(tstr.balanced_accuracy)}</td>
            <td class="num">${_fmtMetric(tstr.macro_f1)}</td>
            <td class="num">${_fmtMetric(tstr.roc_auc)}</td>
            <td class="num">${_fmtMetric(tstr.pr_auc)}</td>
          </tr>
          <tr style="background: var(--surface-subtle);">
            <td style="font-weight: 600; color: var(--text-secondary);">3. Overall Utility Delta (TSTR &minus; TRTR${basisTag}, test n=${escapeHtml(tN)})</td>
            <td class="num" style="font-weight: 600; color: ${_metricDeltaColor(diff.balanced_accuracy_gap)};">${_fmtMetric(diff.balanced_accuracy_gap, true)}</td>
            <td class="num" style="font-weight: 600; color: ${_metricDeltaColor(diff.macro_f1_gap)};">${_fmtMetric(diff.macro_f1_gap, true)}</td>
            <td class="num" style="font-weight: 700; color: ${_metricDeltaColor(diff.roc_auc_gap)};">${_fmtMetric(diff.roc_auc_gap, true)}</td>
            <td class="num" style="font-weight: 600; color: ${_metricDeltaColor(diff.pr_auc_gap)};">${_fmtMetric(diff.pr_auc_gap, true)}</td>
          </tr>
          ${unadjRow}
          <tr style="background: #fffbeb; color: #78350f; font-size: 0.78rem;">
            <td colspan="5" style="padding: 8px 12px;">Single held-out split (no overall CI or multi-seed variance estimate); do not claim statistically significant superiority or parity from point deltas alone.</td>
          </tr>
        `;
      } else if (res.real_benchmark_trtr && res.synthetic_baseline_tstr) {
        const bTRTR = res.real_benchmark_trtr;
        const bControl = res.synthetic_baseline_tstr;
        tbody.innerHTML = `
          <tr style="background: #ecfdf5;">
            <td style="font-weight: 600;">1. Real Training Data (TRTR Benchmark)</td>
            <td class="num">${_fmtMetric(bTRTR.balanced_accuracy_mean)} &plusmn; ${_fmtMetric(bTRTR.balanced_accuracy_std)}</td>
            <td class="num">${_fmtMetric(bTRTR.macro_f1_mean)} &plusmn; ${_fmtMetric(bTRTR.macro_f1_std)}</td>
            <td class="num" style="font-weight: 700;">${_fmtMetric(bTRTR.roc_auc_mean)} &plusmn; ${_fmtMetric(bTRTR.roc_auc_std)}</td>
            <td class="num">${_fmtMetric(bTRTR.pr_auc_mean)} &plusmn; ${_fmtMetric(bTRTR.pr_auc_std)}</td>
          </tr>
          <tr>
            <td style="font-weight: 500;">2. Synthetic Control Baseline (TSTR)</td>
            <td class="num">${_fmtMetric(bControl.balanced_accuracy_mean)} &plusmn; ${_fmtMetric(bControl.balanced_accuracy_std)}</td>
            <td class="num">${_fmtMetric(bControl.macro_f1_mean)} &plusmn; ${_fmtMetric(bControl.macro_f1_std)}</td>
            <td class="num">${_fmtMetric(bControl.roc_auc_mean)} &plusmn; ${_fmtMetric(bControl.roc_auc_std)}</td>
            <td class="num">${_fmtMetric(bControl.pr_auc_mean)} &plusmn; ${_fmtMetric(bControl.pr_auc_std)}</td>
          </tr>
        `;
      } else if (sessionId === "benchmark") {
        tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: #64748b; padding: 18px;">Benchmark data unavailable</td></tr>`;
      } else {
        tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: #475569; padding: 18px;">Predictive evaluation has not been run yet for this session. Select a binary target column above and click <strong>Evaluate</strong>.</td></tr>`;
      }
    }

    // Populate and wire in-tab binary target + positive-class selectors for custom sessions
    const evalControls = document.getElementById("mod4EvalControls");
    const targetSelect = document.getElementById("mod4TargetSelect");
    const posLabelWrap = document.getElementById("mod4PositiveLabelWrap");
    const posLabelSelect = document.getElementById("mod4PositiveLabel");
    const evalBtn = document.getElementById("btnMod4Evaluate");
    if (evalControls && targetSelect && evalBtn) {
      if (sessionId === "benchmark") {
        evalControls.style.display = "none";
        if (posLabelWrap) posLabelWrap.style.display = "none";
      } else {
        evalControls.style.display = "flex";
        evalControls.dataset.sessionId = sessionId;
        const prevTarget = (res && res.target_column) || "";
        const prevPosLabel = (res && res.positive_class !== undefined && res.positive_class !== null)
          ? String(res.positive_class)
          : null;
        fetch(`/api/data-preparation/schema?session_id=${encodeURIComponent(sessionId)}`)
          .then((r) => (r.ok ? r.json() : null))
          .then((schemaRes) => {
            if (evalControls.dataset.sessionId !== sessionId) return;
            const rows = (schemaRes && Array.isArray(schemaRes.schema)) ? schemaRes.schema.filter((sc) => sc && sc.column) : [];
            const binaryRows = rows.filter((sc) => sc.is_binary_candidate === true);
            const otherRows = rows.filter((sc) => sc.is_binary_candidate !== true);
            targetSelect.innerHTML = "";
            const placeholder = document.createElement("option");
            placeholder.value = "";
            placeholder.textContent = binaryRows.length > 0 ? "-- Select binary target --" : "-- No binary target detected --";
            targetSelect.appendChild(placeholder);
            if (binaryRows.length > 0) {
              const grpBin = document.createElement("optgroup");
              grpBin.label = "Eligible Binary Targets (2 classes in both datasets)";
              binaryRows.forEach((sc) => {
                const opt = document.createElement("option");
                opt.value = sc.column;
                opt.textContent = `${sc.column} (binary)`;
                if (sc.column === prevTarget) opt.selected = true;
                grpBin.appendChild(opt);
              });
              targetSelect.appendChild(grpBin);
            }
            if (otherRows.length > 0) {
              const grpOther = document.createElement("optgroup");
              grpOther.label = "Other Columns (not binary)";
              otherRows.forEach((sc) => {
                const opt = document.createElement("option");
                opt.value = sc.column;
                const u = typeof sc.unique_values_train === "number" ? ` (${sc.unique_values_train} values)` : "";
                opt.textContent = `${sc.column}${u}`;
                if (sc.column === prevTarget) opt.selected = true;
                grpOther.appendChild(opt);
              });
              targetSelect.appendChild(grpOther);
            }
            // Never carry over a target from a different dataset; only show positive-class picker if valid
            const validPrevTarget = rows.some((sc) => sc.column === prevTarget) ? prevTarget : "";
            targetSelect.value = validPrevTarget;
            if (!validPrevTarget && binaryRows.length === 0 && statusBanner && statusBannerText && m4RawStatus === "skipped") {
              statusBannerText.textContent = "Skipped — No eligible binary target column (2 non-null classes in both datasets) was detected for this session.";
            }
            populatePositiveLabelSelect(sessionId, validPrevTarget, posLabelWrap, posLabelSelect, validPrevTarget ? prevPosLabel : null);
          })
          .catch(() => {
            if (evalControls.dataset.sessionId !== sessionId) return;
            targetSelect.innerHTML = `<option value="">-- Unavailable --</option>`;
          });

        if (!targetSelect.dataset.posListener) {
          targetSelect.dataset.posListener = "true";
          targetSelect.addEventListener("change", () => {
            const activeSid = evalControls.dataset.sessionId;
            populatePositiveLabelSelect(activeSid, targetSelect.value, posLabelWrap, posLabelSelect, null);
          });
        }

        if (!evalBtn.dataset.hasListener) {
          evalBtn.dataset.hasListener = "true";
          evalBtn.addEventListener("click", async () => {
            const activeSid = evalControls.dataset.sessionId;
            const chosenTarget = targetSelect.value;
            const chosenPosLabel = (posLabelSelect && posLabelSelect.value !== "") ? posLabelSelect.value : null;
            if (!activeSid || !chosenTarget) {
              if (failBanner) { failBanner.style.display = "block"; failBanner.textContent = "Please select a binary target column first."; }
              return;
            }
            if (posLabelWrap && posLabelWrap.dataset.needsExplicit === "true" && !chosenPosLabel) {
              if (failBanner) { failBanner.style.display = "block"; failBanner.textContent = `Please select a positive class for binary target '${chosenTarget}' first.`; }
              return;
            }
            if (failBanner) { failBanner.style.display = "none"; failBanner.textContent = ""; }
            evalBtn.disabled = true;
            const origText = evalBtn.textContent;
            evalBtn.textContent = "Evaluating...";
            try {
              const payload = { session_id: activeSid, target_column: chosenTarget, async_mode: true };
              if (chosenPosLabel !== null) payload.positive_label = chosenPosLabel;
              const resp = await fetch("/api/downstream-utility/evaluate", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
              });
              const data = await resp.json().catch(() => ({}));
              if (!resp.ok) throw new Error(data.message || `HTTP ${resp.status}`);
              if (data && (data.lifecycle_state === "RUNNING" || data.status === "running")) {
                let pollErrors = 0;
                while (true) {
                  await new Promise((resolve) => setTimeout(resolve, 1200));
                  let st = null;
                  try {
                    st = await API.getAuditStatus(activeSid);
                    pollErrors = 0;
                  } catch (pErr) {
                    pollErrors += 1;
                    if (pollErrors >= 5) throw new Error(`Lost connection while evaluating: ${pErr.message}`);
                    continue;
                  }
                  const lc = String(st?.lifecycle_state || "").toUpperCase();
                  if (lc === "COMPLETED" || st?.status === "completed") break;
                  if (lc === "FAILED" || st?.status === "failed") {
                    throw new Error(st?.error_message || st?.progress?.stage || "Module 4 evaluation failed.");
                  }
                  if (st?.status === "not_found") {
                    throw new Error("Session was not found on the server (it may have restarted).");
                  }
                }
              }
              try {
                const sData = await API.getSessions();
                if (sData && Array.isArray(sData.sessions)) State.sessions = sData.sessions;
              } catch (_) {}
              await loadDownstreamUtilityTab(activeSid);
            } catch (err) {
              if (failBanner) {
                failBanner.style.display = "block";
                failBanner.textContent = `FAILED — Predictive evaluation failed: ${err.message}`;
              }
            } finally {
              evalBtn.disabled = false;
              evalBtn.textContent = origText;
            }
          });
        }
      }
    }

    // Populate Module 4 Subgroup Degradation & Provenance Controls
    const subBody = document.getElementById("mod4SubgroupsTableBody");
    const overlapEl = document.getElementById("mod4OverlapCount");
    const provTitleEl = document.getElementById("mod4ProvenanceStatusTitle");
    const provDescEl = document.getElementById("mod4ProvenanceStatusDesc");
    const realHashEl = document.getElementById("mod4RealHash");
    const testHashEl = document.getElementById("mod4TestHash");
    const modelFamilyEl = document.getElementById("mod4ModelFamilyLabel");
    const sizeConfEl = document.getElementById("mod4SizeConfoundingFlag");
    const sizeCountEl = document.getElementById("mod4SizeMatchedCount");
    const sizeDescEl = document.getElementById("mod4SizeMatchedDesc");

    if (res && res.module4_result) {
      const m4 = res.module4_result;

      // 1. Provenance Information — consume actual ProvenanceCheckResult.to_dict() fields
      const prov = m4.provenance_check || m4.provenance;
      if (prov) {
        const hasOverlap = typeof prov.exact_record_overlap_count === "number";
        const overlapRatio = typeof prov.exact_overlap_ratio === "number"
          ? ` (${(prov.exact_overlap_ratio * 100).toFixed(2)}%)`
          : "";
        if (overlapEl) {
          overlapEl.textContent = hasOverlap
            ? `${prov.exact_record_overlap_count} records${overlapRatio}`
            : "Not recorded";
          overlapEl.style.color = hasOverlap && prov.exact_record_overlap_count > 0 ? "#dc2626" : (hasOverlap ? "#0f172a" : "#64748b");
        }
        const provStatus = (prov.status || "").toLowerCase();
        if (provTitleEl) {
          if (provStatus === "failed" || prov.leakage_risk_detected === true) {
            provTitleEl.textContent = "FAILED — Leakage / Overlap Risk";
            provTitleEl.style.color = "#dc2626";
          } else if (provStatus === "passed" && hasOverlap && prov.exact_record_overlap_count === 0) {
            provTitleEl.textContent = "Passed (Zero Exact Overlap)";
            provTitleEl.style.color = "#059669";
          } else if (provStatus === "review_required") {
            provTitleEl.textContent = "Review Required (Unverified Provenance)";
            provTitleEl.style.color = "#b45309";
          } else {
            provTitleEl.textContent = "Unverified (Status Unavailable)";
            provTitleEl.style.color = "#64748b";
          }
        }
        if (provDescEl) {
          provDescEl.textContent = prov.details || "Provenance metadata incomplete; test-set isolation cannot be certified.";
        }
        if (realHashEl) realHashEl.textContent = "Not computed";
        if (testHashEl) testHashEl.textContent = "Not computed";
      } else {
        if (overlapEl) overlapEl.textContent = "Not recorded";
        if (provTitleEl) {
          provTitleEl.textContent = "Unverified (Not Performed)";
          provTitleEl.style.color = "#64748b";
        }
        if (provDescEl) provDescEl.textContent = "No provenance check result was recorded for this evaluation.";
        if (realHashEl) realHashEl.textContent = "Not computed";
        if (testHashEl) testHashEl.textContent = "Not computed";
      }

      // 2. Model Family & Seed (strictly from actual result — never fabricated default)
      const modelFamilyEl = document.getElementById("mod4ModelFamilyLabel");
      const seedLabelEl = document.getElementById("mod4SeedLabel");
      const classifierFam = m4.classifier_family || (m4.model_performance && m4.model_performance.classifier_family) || res.classifier_family;
      const seedVal = (m4.task_config && typeof m4.task_config.random_state === "number")
        ? m4.task_config.random_state
        : (Array.isArray(res.evaluation_seeds) && res.evaluation_seeds.length ? res.evaluation_seeds.join(", ") : null);
      if (modelFamilyEl) {
        if (classifierFam) {
          modelFamilyEl.textContent = seedVal !== null ? `${classifierFam} (Seed ${seedVal})` : classifierFam;
        } else {
          modelFamilyEl.textContent = "Not recorded";
        }
      }
      if (seedLabelEl) {
        seedLabelEl.textContent = seedVal !== null ? `random_state = ${seedVal}` : "Not configured";
      }

      // 3. Size-Matched Sensitivity Analysis (actual SizeMatchedComparisonResult fields)
      const sm = m4.size_matched_comparison;
      if (sm && typeof sm.matched_training_size === "number") {
        const sizeDiffers = sm.real_train_record_count !== sm.synthetic_full_record_count;
        if (sizeConfEl) {
          sizeConfEl.textContent = sizeDiffers ? "Size Asymmetry Present" : "Matched";
          sizeConfEl.style.color = sizeDiffers ? "#b45309" : "#059669";
        }
        if (sizeCountEl) sizeCountEl.textContent = `${sm.matched_training_size.toLocaleString()} records each`;
        if (sizeDescEl) sizeDescEl.textContent = sm.disclosure || "Both models were evaluated at equal training sample size.";
      } else {
        if (sizeConfEl) {
          sizeConfEl.textContent = "Equal Training Size";
          sizeConfEl.style.color = "#059669";
        }
        if (sizeCountEl) {
          const rCount = m4.train_record_count_real;
          sizeCountEl.textContent = typeof rCount === "number" ? `${rCount.toLocaleString()} records` : "—";
        }
        if (sizeDescEl) sizeDescEl.textContent = "No subsampling required or size-matched comparison not executed.";
      }

      // 4. Subgroup Evaluations Table (actual SubgroupEvaluationResult.to_dict() fields)
      if (subBody) {
        const subgroups = m4.subgroup_results || m4.edge_case_findings || [];
        if (subgroups.length === 0) {
          subBody.innerHTML = `
            <tr>
              <td colspan="6" style="text-align: center; color: #64748b; padding: 24px;">
                No subgroup evaluation records were produced for this evaluation.
              </td>
            </tr>
          `;
        } else {
          subBody.innerHTML = subgroups.map(sg => {
            const realF1 = typeof sg.real_trained_f1 === "number" ? sg.real_trained_f1 : null;
            const synthF1 = typeof sg.synthetic_trained_f1 === "number" ? sg.synthetic_trained_f1 : null;
            const delta = typeof sg.delta_f1 === "number" ? sg.delta_f1 : null;

            const realScore = realF1 !== null ? realF1.toFixed(4) : "—";
            const synthScore = synthF1 !== null ? synthF1.toFixed(4) : "—";
            const deltaStr = delta !== null ? `${delta > 0 ? '+' : ''}${delta.toFixed(4)}` : "—";
            const deltaColor = delta !== null && delta >= 0.08 ? '#dc2626' : (delta !== null && delta > 0 ? '#b45309' : '#059669');

            const evStatus = sg.evidence_status || sg.status || "Unavailable";
            const sevBadgeStyle = evStatus === "Performance decline observed"
              ? "background: #fef2f2; color: #dc2626; border: 1px solid #fecaca;"
              : (evStatus === "Insufficient evidence"
                ? "background: #f8fafc; color: #64748b; border: 1px solid #e2e8f0;"
                : "background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0;");

            const safeName = String(sg.subgroup_name || sg.gap_id || 'Unnamed subgroup').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
            const safeDesc = String(sg.subgroup_definition || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
            const support = typeof sg.test_sample_count === "number" ? sg.test_sample_count : "—";

            return `
              <tr>
                <td>
                  <div style="font-weight: 600; color: #0f172a;">${safeName}</div>
                  <div style="font-size: 0.76rem; color: #64748b; font-family: monospace; margin-top: 2px;">${safeDesc}</div>
                </td>
                <td class="num">${support}</td>
                <td class="num">${realScore}</td>
                <td class="num">${synthScore}</td>
                <td class="num" style="font-weight: 600; color: ${deltaColor};">${deltaStr}</td>
                <td>
                  <span style="display: inline-block; padding: 2px 8px; border-radius: 9999px; font-size: 0.72rem; font-weight: 600; ${sevBadgeStyle}">
                    ${String(evStatus).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')}
                  </span>
                </td>
              </tr>
            `;
          }).join('');
        }
      }
    } else {
      // Benchmark artifact (no Module4Evaluator run / no provenance check recorded)
      if (subBody) {
        subBody.innerHTML = `
          <tr>
            <td colspan="6" style="text-align: center; color: #64748b; padding: 24px;">
              No Module 4 subgroup evaluation is recorded for this session. Run downstream utility evaluation to inspect subgroup results.
            </td>
          </tr>
        `;
      }
      if (provTitleEl) {
        provTitleEl.textContent = "Unverified (Not Performed)";
        provTitleEl.style.color = "#64748b";
      }
      if (provDescEl) provDescEl.textContent = "No provenance check result was recorded for this benchmark artifact.";
      if (realHashEl) realHashEl.textContent = "Not computed";
      if (testHashEl) testHashEl.textContent = "Not computed";
      if (overlapEl) {
        overlapEl.textContent = "Not recorded";
        overlapEl.style.color = "#64748b";
      }
      if (modelFamilyEl) {
        modelFamilyEl.textContent = (res && res.real_benchmark_trtr)
          ? "HistGradientBoosting (Benchmark Artifact)"
          : "Not recorded";
      }
      const seedLabelBenchEl = document.getElementById("mod4SeedLabel");
      if (seedLabelBenchEl) {
        seedLabelBenchEl.textContent = (res && Array.isArray(res.evaluation_seeds) && res.evaluation_seeds.length)
          ? `seeds = [${res.evaluation_seeds.join(", ")}]`
          : "Not configured";
      }
      if (res && res.real_benchmark_trtr && res.synthetic_baseline_tstr) {
        const rN = res.real_benchmark_trtr.training_samples;
        const sN = res.synthetic_baseline_tstr.training_samples;
        const asymmetric = typeof rN === "number" && typeof sN === "number" && rN !== sN;
        if (sizeConfEl) {
          sizeConfEl.textContent = asymmetric ? "Size Asymmetry Present" : "Not Recorded";
          sizeConfEl.style.color = asymmetric ? "#b45309" : "#64748b";
        }
        if (sizeCountEl) sizeCountEl.textContent = (typeof rN === "number" && typeof sN === "number") ? `${rN.toLocaleString()} real vs ${sN.toLocaleString()} synth` : "—";
        if (sizeDescEl && asymmetric) sizeDescEl.textContent = "Benchmark artifact trains TRTR and TSTR on unequal sample sizes; gaps reflect both fidelity and training size.";
      } else {
        if (sizeConfEl) sizeConfEl.textContent = "Not Evaluated";
        if (sizeCountEl) sizeCountEl.textContent = "—";
      }
    }
  } catch (err) {
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: #dc2626; padding: 24px;">Failed to load downstream utility data: ${err.message}</td></tr>`;
    }
  }
}

export async function loadRobustnessTab(sessionId = "benchmark") {
  const sid = sessionId || State.activeSessionId || "benchmark";
  const datasetSelect = document.getElementById("mod5DatasetSelect");
  if (datasetSelect) {
    datasetSelect.innerHTML = "";
    const bOpt = document.createElement("option");
    bOpt.value = "benchmark";
    bOpt.textContent = "Bank Marketing (bank-full)";
    if (sid === "benchmark") bOpt.selected = true;
    datasetSelect.appendChild(bOpt);

    const sessions = State.sessions || [];
    sessions.forEach((s) => {
      const optSid = s.id || s.session_id;
      if (optSid !== "benchmark") {
        const opt = document.createElement("option");
        opt.value = optSid;
        opt.textContent = `${s.name || optSid} (${s.domain || "Tabular"})`;
        if (optSid === sid) opt.selected = true;
        datasetSelect.appendChild(opt);
      }
    });
    if (!datasetSelect.dataset.switchListener) {
      datasetSelect.dataset.switchListener = "true";
      datasetSelect.addEventListener("change", (e) => {
        const chosenSid = e.target.value;
        if (chosenSid) switchActiveAuditSession(chosenSid);
      });
    }
  }

  const resetKnockoutField = (prefix, statusText, noticeText) => {
    const statEl = document.getElementById(`mod5Defect${prefix}Status`);
    const pvalEl = document.getElementById(`mod5Defect${prefix}PValue`);
    const tvdEl = document.getElementById(`mod5Defect${prefix}TVD`);
    if (statEl) {
      statEl.textContent = statusText;
      statEl.style.color = "#64748b";
    }
    if (pvalEl) pvalEl.textContent = noticeText;
    if (tvdEl) tvdEl.textContent = "Global TVD shift: N/A";
  };

  try {
    const res = await API.getControlledKnockouts(sid);
    const dA = res && (res.defect_a || res.defect_a_small_2d);
    const dB = res && (res.defect_b || res.defect_b_large_1d);
    if (dA) {
      const statEl = document.getElementById("mod5DefectAStatus");
      const pvalEl = document.getElementById("mod5DefectAPValue");
      const tvdEl = document.getElementById("mod5DefectATVD");
      const recoveredA = dA.recovered !== undefined ? dA.recovered : Boolean(dA.local_detected_knockout);
      const pA = Number(dA.fdr_p_value !== undefined ? dA.fdr_p_value : dA.knockout?.gap_p_value_adjusted_bh);
      const tvdA = dA.global_tvd_shift !== undefined ? dA.global_tvd_shift : dA.global_mean_tvd_shift;
      const sigA = Number.isFinite(pA) ? (pA < 0.05 ? " (p < 0.05)" : " (p ≥ 0.05)") : "";
      if (statEl) {
        statEl.textContent = recoveredA ? "Recovered (deleted in synthetic fixture)" : "Not Recovered";
        statEl.style.color = "#92201b";
      }
      if (pvalEl) pvalEl.textContent = Number.isFinite(pA) ? `Adj P-Value: ${formatPValue(pA)}${sigA}` : "Adj P-Value: Not computed";
      if (tvdEl) tvdEl.textContent = tvdA !== null && tvdA !== undefined ? `Global TVD shift: +${Number(tvdA).toFixed(4)}` : "Global TVD shift: Not computed";
    } else {
      resetKnockoutField("A", "Benchmark fixture only", res?.is_custom_audit ? "Not applicable to custom uploads" : "Adj P-Value: N/A");
    }
    if (dB) {
      const statEl = document.getElementById("mod5DefectBStatus");
      const pvalEl = document.getElementById("mod5DefectBPValue");
      const tvdEl = document.getElementById("mod5DefectBTVD");
      const recoveredB = dB.recovered !== undefined ? dB.recovered : Boolean(dB.local_detected_knockout);
      const pB = Number(dB.fdr_p_value !== undefined ? dB.fdr_p_value : dB.knockout?.gap_p_value_adjusted_bh);
      const tvdB = dB.global_tvd_shift !== undefined ? dB.global_tvd_shift : dB.global_tvd_housing_shift;
      const sigB = Number.isFinite(pB) ? (pB < 0.05 ? " (p < 0.05)" : " (p ≥ 0.05)") : "";
      if (statEl) {
        statEl.textContent = recoveredB ? "Recovered (deleted in synthetic fixture)" : "Not Recovered";
        statEl.style.color = "#92201b";
      }
      if (pvalEl) pvalEl.textContent = Number.isFinite(pB) ? `Adj P-Value: ${formatPValue(pB)}${sigB}` : "Adj P-Value: Not computed";
      if (tvdEl) tvdEl.textContent = tvdB !== null && tvdB !== undefined ? `Global TVD shift: +${Number(tvdB).toFixed(4)}` : "Global TVD shift: Not computed";
    } else {
      resetKnockoutField("B", "Benchmark fixture only", res?.is_custom_audit ? "Not applicable to custom uploads" : "Adj P-Value: N/A");
    }
  } catch (err) {
    console.warn("Failed to load robustness data:", err);
    resetKnockoutField("A", "Unavailable", "Adj P-Value: —");
    resetKnockoutField("B", "Unavailable", "Adj P-Value: —");
  }
}

let _pdfToastTimer = null;
function showPdfDownloadStatus(message, kind = "info") {
  let toast = document.getElementById("avPdfToast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "avPdfToast";
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");
    toast.style.cssText = "position:fixed;bottom:20px;right:20px;z-index:9999;pointer-events:none;padding:10px 16px;border-radius:8px;font-size:0.84rem;font-weight:600;box-shadow:0 6px 20px rgba(0,0,0,0.14);max-width:420px;transition:opacity 0.2s;";
    document.body.appendChild(toast);
  }
  if (_pdfToastTimer) clearTimeout(_pdfToastTimer);
  toast.textContent = message;
  if (kind === "success") {
    toast.style.background = "#ecfdf5";
    toast.style.border = "1px solid #a7f3d0";
    toast.style.color = "#065f46";
  } else if (kind === "error") {
    toast.style.background = "#fef2f2";
    toast.style.border = "1px solid #fecaca";
    toast.style.color = "#991b1b";
  } else {
    toast.style.background = "#f8fafc";
    toast.style.border = "1px solid #cbd5e1";
    toast.style.color = "#334155";
  }
  toast.style.display = "block";
  toast.style.opacity = "1";
  if (kind !== "info") {
    _pdfToastTimer = setTimeout(() => {
      toast.style.opacity = "0";
      setTimeout(() => {
        if (toast.style.opacity === "0") toast.style.display = "none";
      }, 220);
    }, 4500);
  }
}

export async function downloadSessionPdf(sessionId) {
  const sid = sessionId || State.activeSessionId || "benchmark";
  const btn = document.getElementById("btnMod5DownloadPdf");
  const btnText = document.getElementById("mod5PdfBtnText");
  const screen6Btn = document.getElementById("btnDownloadPdfReport");

  const originalText = btnText ? btnText.textContent : "Download PDF Report";
  if (btnText) btnText.textContent = "Generating PDF...";
  if (btn) btn.disabled = true;
  if (screen6Btn) screen6Btn.disabled = true;
  showPdfDownloadStatus("Generating PDF audit report...", "info");

  try {
    const url = `/api/reports/pdf?session_id=${encodeURIComponent(sid)}`;
    const response = await fetch(url);
    if (!response.ok) {
      const errJson = await response.json().catch(() => ({}));
      throw new Error(errJson.message || `Server returned HTTP ${response.status}`);
    }
    const blob = await response.blob();
    const downloadUrl = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.style.display = "none";
    a.href = downloadUrl;
    a.download = `authenticheck_${sid}_audit_report.pdf`;
    document.body.appendChild(a);
    a.click();
    window.URL.revokeObjectURL(downloadUrl);
    document.body.removeChild(a);

    showPdfDownloadStatus(`PDF report downloaded successfully (authenticheck_${sid}_audit_report.pdf).`, "success");
  } catch (err) {
    console.error("PDF download failed:", err);
    showPdfDownloadStatus(`Failed to generate PDF: ${err.message}`, "error");
  } finally {
    if (btnText) btnText.textContent = originalText;
    if (btn) btn.disabled = false;
    if (screen6Btn) screen6Btn.disabled = false;
  }
}

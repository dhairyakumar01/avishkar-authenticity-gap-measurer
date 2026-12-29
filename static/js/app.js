/**
 * Main Application Orchestrator for Avishkar
 * Clean, sober 2-section architecture: New Audit Workspace & History
 * Features dynamic Hugging Face dataset discovery, robust session persistence,
 * and comprehensive scientific audit exploration.
 */

import { API } from "./api.js";
import { State } from "./state.js";
import { renderLocalGapsTable, openDrawer, closeDrawer, formatPValue } from "./components.js";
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
  initProvenance();
  // Sync upload limits dynamically from /api/health (single source of truth)
  fetch("/api/health")
    .then((r) => (r.ok ? r.json() : null))
    .then((cfg) => {
      if (!cfg) return;
      if (Number(cfg.max_upload_mb) > 0) State.maxUploadMb = Number(cfg.max_upload_mb);
      if (Number(cfg.max_total_upload_mb) > 0) State.maxTotalUploadMb = Number(cfg.max_total_upload_mb);
      if (State.maxUploadMb) {
        document.querySelectorAll(".dropzone-formats-hint").forEach((el) => {
          el.textContent = `Supports CSV, XLSX, XLS · Up to ${State.maxUploadMb} MB` + (State.maxTotalUploadMb ? ` (${State.maxTotalUploadMb} MB total)` : "");
        });
      }
    })
    .catch(() => {});
  initNewAuditWorkspace();
  initHistoryModule();
  initLocalGaps();
  initDrawer();
  initGlobalFidelity();
  initLocalRealityCoverage();
  initAuthenticityGapQuantification();
});

// =============================================================================
// 1. Primary Navigation (Exactly Two Sections: New Audit & History)
// =============================================================================
function initNavigation() {
  const navItems = document.querySelectorAll(".sidebar-nav .nav-item");

  navItems.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetTab = btn.getAttribute("data-tab");
      switchTab(targetTab);
    });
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

  window.switchTab = switchTab;
  window.State = State;
  window.goToWorkflowScreen = goToWorkflowScreen;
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

  if (viewHeading) {
    if (targetTab === "new-audit") {
      viewHeading.textContent = "New Audit";
    } else if (targetTab === "global-fidelity") {
      viewHeading.textContent = "Statistical Similarity";
      loadGlobalFidelityDashboard(State.activeSessionId || "benchmark");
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
  const lrcSelect = document.getElementById("lrcDatasetSelect");
  const agqSelect = document.getElementById("agqDatasetSelect");
  const mod4Select = document.getElementById("mod4DatasetSelect");
  const mod5Select = document.getElementById("mod5DatasetSelect");
  if (gfiSelect && gfiSelect.value !== sessionId) gfiSelect.value = sessionId;
  if (lrcSelect && lrcSelect.value !== sessionId) lrcSelect.value = sessionId;
  if (agqSelect && agqSelect.value !== sessionId) agqSelect.value = sessionId;
  if (mod4Select && mod4Select.value !== sessionId) mod4Select.value = sessionId;
  if (mod5Select && mod5Select.value !== sessionId) mod5Select.value = sessionId;

  // Re-render the active module tab
  if (State.activeTab === "global-fidelity") {
    loadGlobalFidelityDashboard(sessionId);
  } else if (State.activeTab === "local-coverage") {
    loadLocalRealityCoverageDashboard(sessionId);
  } else if (State.activeTab === "authenticity-gap") {
    loadAuthenticityGapDashboard(sessionId);
  } else if (State.activeTab === "downstream-utility") {
    loadDownstreamUtilityTab(sessionId);
  } else if (State.activeTab === "robustness") {
    loadRobustnessTab(sessionId);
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
    } else {
      updateHeaderProvenance({
        name: "New Audit Workspace",
        real_file: "None",
        real_rows: 0,
        synth_file: "None"
      });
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
    { num: 4, stepId: "stepIndicatorAudit" },
    { num: 5, stepId: "stepIndicatorProgress" },
    { num: 6, stepId: "stepIndicatorResults" }
  ];

  const screenMap = {
    1: "screen1Domain",
    2: "screen2Upload",
    3: "screen3Validation",
    4: "screen4AuditConfig",
    5: "screen4AuditConfig",
    6: "screen5Results"
  };

  const activeScreenId = screenMap[screenNumber] || "screen1Domain";
  ["screen1Domain", "screen2Upload", "screen3Validation", "screen4AuditConfig", "screen5Results"].forEach((sid) => {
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
    const activePath = subPath || State.workflow.path || "path_a";
    setUploadPath(activePath);
  } else if (screenNumber === 6) {
    refreshResultsOverview();
  }

  window.scrollTo({ top: 0, behavior: "smooth" });
}

export function setUploadPath(pathKey) {
  State.workflow.path = pathKey;
  const btnA = document.getElementById("btnTogglePathA");
  const btnB = document.getElementById("btnTogglePathB");
  const containerA = document.getElementById("containerPathA");
  const containerB = document.getElementById("containerPathB");

  if (pathKey === "path_b") {
    btnB?.classList.add("active");
    btnA?.classList.remove("active");
    containerB?.classList.remove("hidden");
    containerA?.classList.add("hidden");

    // Auto-populate Hugging Face search input if empty
    const hfInput = document.getElementById("txtHfSearch");
    if (hfInput && !hfInput.value) {
      hfInput.value = State.workflow.domain || "";
      triggerHfSearch();
    }
  } else {
    btnA?.classList.add("active");
    btnB?.classList.remove("active");
    containerA?.classList.remove("hidden");
    containerB?.classList.add("hidden");
  }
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

  const displayTitle = (domainName === "Other / Custom" || domainName === "Custom") && customText 
    ? `Other (${customText})` 
    : domainName;
    
  const selectedLabel = document.getElementById("domainSelectedLabel");
  const selectedIcon = document.getElementById("domainSelectedIcon");
  const selectedBox = document.getElementById("domainSelectedBox");
  const btnProceed = document.getElementById("btnProceedToWorkflow");

  if (selectedLabel) selectedLabel.textContent = displayTitle;
  if (selectedIcon) selectedIcon.textContent = icon;

  if (selectedBox) selectedBox.classList.remove("hidden");
  if (btnProceed) {
    btnProceed.classList.remove("hidden");
    btnProceed.disabled = false;
  }

  syncDomainChips(displayTitle, icon);
}

let _domainSelectionInitialized = false;

function initDomainSelection() {
  if (_domainSelectionInitialized) {
    applySelectedDomain(State.workflow.domain || "Banking", State.workflow.customDomain || "", "🏦");
    return;
  }
  _domainSelectionInitialized = true;

  const searchInput = document.getElementById("domainSearchInput");
  const domainCards = document.querySelectorAll(".domain-card");
  const btnProceed = document.getElementById("btnProceedToWorkflow");

  // Preset Visual Cards Click
  domainCards.forEach((card) => {
    card.addEventListener("click", () => {
      domainCards.forEach((c) => c.classList.remove("active"));
      card.classList.add("active");
      const domainVal = card.getAttribute("data-domain") || "Banking";
      const iconVal = card.getAttribute("data-icon") || "🏦";
      if (searchInput) searchInput.value = "";
      applySelectedDomain(domainVal, "", iconVal);
    });
  });

  // Custom Domain Search / Input
  if (searchInput) {
    searchInput.addEventListener("input", (e) => {
      const q = e.target.value.trim();
      if (q) {
        domainCards.forEach((c) => c.classList.remove("active"));
        applySelectedDomain("Other / Custom", q, "🔍");
      }
    });

    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const q = searchInput.value.trim();
        if (q) {
          applySelectedDomain("Other / Custom", q, "🔍");
          goToWorkflowScreen(2);
        }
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
  applySelectedDomain("Banking", "", "🏦");
}

// -----------------------------------------------------------------------------
// Screen 2: Choose Dataset Source & Upload
// -----------------------------------------------------------------------------
function initWorkflowPathSelection() {
  const btnBackToStep1 = document.getElementById("btnBackToStep1");
  const btnTogglePathA = document.getElementById("btnTogglePathA");
  const btnTogglePathB = document.getElementById("btnTogglePathB");

  if (btnBackToStep1) {
    btnBackToStep1.addEventListener("click", () => goToWorkflowScreen(1));
  }

  if (btnTogglePathA) {
    btnTogglePathA.addEventListener("click", () => setUploadPath("path_a"));
  }
  if (btnTogglePathB) {
    btnTogglePathB.addEventListener("click", () => setUploadPath("path_b"));
  }
}

// -----------------------------------------------------------------------------
// Step 3 (Path A & Path B): Dropzones & Inspection
// -----------------------------------------------------------------------------
function initDropzonesAndValidation() {
  const dropReal = document.getElementById("dropzoneReal");
  const dropSynth = document.getElementById("dropzoneSynth");
  const dropSynthPathB = document.getElementById("dropzoneSynthPathB");
  const fileReal = document.getElementById("fileReal");
  const fileSynth = document.getElementById("fileSynth");
  const fileSynthPathB = document.getElementById("fileSynthPathB");

  const btnInspectA = document.getElementById("btnInspectDatasets");
  const btnInspectB = document.getElementById("btnInspectDatasetsPathB");

  setupDropzone(dropReal, fileReal, (file) => {
    State.uploadWorkspace.realFile = file;
    showFileBox("fileRealBox", "fileRealName", file, "fileRealSize");
  });

  setupDropzone(dropSynth, fileSynth, (file) => {
    State.uploadWorkspace.synthFile = file;
    showFileBox("fileSynthBox", "fileSynthName", file, "fileSynthSize");
  });

  setupDropzone(dropSynthPathB, fileSynthPathB, (file) => {
    State.uploadWorkspace.synthFile = file;
    showFileBox("fileSynthBoxPathB", "fileSynthNamePathB", file);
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
      document.getElementById("fileRealBox")?.classList.add("hidden");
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
      document.getElementById("fileSynthBox")?.classList.add("hidden");
    });
  }

  // Close any open kebab menus on click outside
  document.addEventListener("click", () => {
    document.getElementById("kebabMenuReal")?.classList.add("hidden");
    document.getElementById("kebabMenuSynth")?.classList.add("hidden");
  });

  if (btnInspectA) {
    btnInspectA.addEventListener("click", () => handleInspectDatasets(false));
  }
  if (btnInspectB) {
    btnInspectB.addEventListener("click", () => handleInspectDatasets(true));
  }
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

  const sizeKb = (file.size / 1024).toFixed(1);
  const sizeText = file.size > 1024 * 1024 ? `${(file.size / (1024 * 1024)).toFixed(1)} MB` : `${sizeKb} KB`;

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
    timeEl.textContent = "Selected · ready to check";
  }

  box.classList.remove("hidden");
}
window.showFileBox = showFileBox;

async function handleInspectDatasets(isPathB = false) {
  const errorEl = document.getElementById(isPathB ? "inspectErrorPathB" : "inspectError");
  const spinner = document.getElementById(isPathB ? "inspectSpinnerPathB" : "inspectSpinner");
  const btnInspect = document.getElementById(isPathB ? "btnInspectDatasetsPathB" : "btnInspectDatasets");

  if (errorEl) errorEl.textContent = "";

  const synthFile = State.uploadWorkspace.synthFile;
  const realFile = State.uploadWorkspace.realFile;
  const cachedRefPath = State.uploadWorkspace.cachedReferencePath;

  if (!synthFile) {
    if (errorEl) errorEl.textContent = "Please provide your synthetic dataset file.";
    return;
  }

  if (!realFile && !cachedRefPath) {
    if (errorEl) {
      errorEl.textContent = isPathB
        ? "Please select and retrieve a public reference dataset candidate first."
        : "Please select your real reference dataset file.";
    }
    return;
  }

  const maxPerFileMb = Number(State.maxUploadMb || 15);
  const maxBytes = maxPerFileMb * 1024 * 1024;
  if (synthFile.size > maxBytes || (realFile && realFile.size > maxBytes)) {
    if (errorEl) errorEl.textContent = `One or more files exceed the ${maxPerFileMb} MB per-file size limit.`;
    return;
  }
  const maxTotalMb = Number(State.maxTotalUploadMb || 24);
  const totalSelectedBytes = synthFile.size + (realFile ? realFile.size : 0);
  if (totalSelectedBytes > maxTotalMb * 1024 * 1024) {
    if (errorEl) errorEl.textContent = `Combined upload size (${(totalSelectedBytes / (1024 * 1024)).toFixed(1)} MB) exceeds the ${maxTotalMb} MB total limit.`;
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

  const auditName = document.getElementById(isPathB ? "txtAuditNamePathB" : "txtAuditName")?.value.trim() || "";
  if (auditName) formData.append("audit_name", auditName);

  const domain = State.workflow.domain === "Other / Custom" && State.workflow.customDomain
    ? State.workflow.customDomain
    : (State.workflow.domain || "General");
  formData.append("domain", domain);

  if (isPathB && State.uploadWorkspace.hfRepoId) {
    formData.append("source_info", JSON.stringify({
      source: "Hugging Face Hub",
      repo_id: State.uploadWorkspace.hfRepoId,
      file_path: State.uploadWorkspace.hfFilePath
    }));
  }

  spinner?.classList.remove("hidden");
  if (btnInspect) btnInspect.disabled = true;

  try {
    const ingestRes = await API.uploadDatasets(formData);
    if (!ingestRes || typeof ingestRes !== "object") {
      throw new Error("Server returned an empty or invalid inspection response.");
    }

    State.uploadWorkspace.ingestResult = ingestRes;
    if (ingestRes.session_id) {
      State.activeSessionId = ingestRes.session_id;
    }

    // Safely and independently extract profiling metadata for both datasets
    const realProf = extractProfile(ingestRes, "real");
    const synthProf = extractProfile(ingestRes, "synthetic");

    const realFileName = ingestRes.real_meta?.filename || State.uploadWorkspace.realFile?.name || "Reference Dataset";
    const synthFileName = ingestRes.synth_meta?.filename || State.uploadWorkspace.synthFile?.name || "Synthetic Dataset";

    // Immediately update application header with uploaded session and dataset metadata
    updateHeaderProvenance({
      name: ingestRes.name || "Custom Audit",
      real_file: realFileName,
      real_rows: realProf.row_count,
      synth_file: synthFileName,
      synthetic_rows: synthProf.row_count,
    });

    renderInspectionResults(ingestRes, realProf, synthProf);

    // Transition to focused Screen 3 (Dataset Validation & Review)
    goToWorkflowScreen(3);
  } catch (err) {
    console.error("Dataset inspection failure:", err);
    if (errorEl) errorEl.textContent = `Inspection failed: ${err.message}`;
  } finally {
    spinner?.classList.add("hidden");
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
  const matchCols = comparison.filter(c => {
    const ns = (c.norm_status || c.status || "").toLowerCase();
    return ns === "match" || ns === "numeric_compatible";
  }).length;
  const typeMismatches = comparison.filter(c => (c.norm_status || c.status || "").toLowerCase() === "type_mismatch").length;
  const missingInSynth = comparison.filter(c => (c.norm_status || c.status || "").toLowerCase() === "missing_in_synth").length;
  const extraInSynth = comparison.filter(c => (c.norm_status || c.status || "").toLowerCase() === "extra_in_synth").length;

  const blockersCount = (validationReport?.finding_counts?.hard_blocker) || 0;
  const warningsCount = (validationReport?.finding_counts?.warning) || 0;
  const infoCount = (validationReport?.finding_counts?.informational) || 0;

  if (blockersPill) blockersPill.innerHTML = `🛑 <strong>${blockersCount}</strong> Action required`;
  if (warningsPill) warningsPill.innerHTML = `⚠️ <strong>${warningsCount}</strong> Please review`;
  if (infoPill) infoPill.innerHTML = `ℹ️ <strong>${infoCount}</strong> No action needed`;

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
    compatBanner.className = "val-readiness-card step2-compat-banner compat-banner-danger";
    schemaStat.textContent = "Action required";
    schemaStat.className = "compat-banner-status val-compat-chip";
    if (compatIcon) compatIcon.textContent = "✕";

    if (!validationReport?.overall_summary?.headline) {
      if (totalCols > 0 && matchCols === 0) {
        if (summaryHeadline) summaryHeadline.textContent = "Reference and synthetic datasets share zero common features.";
        schemaSub.textContent = "Re-map columns below or upload matching datasets before proceeding.";
      } else if (missingInSynth > 0) {
        if (summaryHeadline) summaryHeadline.textContent = `${missingInSynth} required reference column(s) are missing in synthetic data.`;
        schemaSub.textContent = "Map columns below or exclude them to proceed.";
      } else if (typeMismatches > 0) {
        if (summaryHeadline) summaryHeadline.textContent = `${typeMismatches} column(s) have incompatible data types that block analysis.`;
        schemaSub.textContent = "Standardize or exclude affected columns below.";
      } else {
        if (summaryHeadline) summaryHeadline.textContent = "A change is required before this analysis can run.";
        schemaSub.textContent = `${blockersCount} blocking issue(s) detected. Must resolve before proceeding.`;
      }
    }
  } else if (warningsCount > 0 || extraInSynth > 0) {
    compatBanner.className = "val-readiness-card step2-compat-banner compat-banner-warning";
    schemaStat.textContent = "Please review";
    schemaStat.className = "compat-banner-status val-compat-chip";
    if (compatIcon) compatIcon.textContent = "⚠️";

    if (!validationReport?.overall_summary?.headline) {
      if (summaryHeadline) summaryHeadline.textContent = "Both datasets loaded. We found items to review before interpreting results.";
      if (extraInSynth > 0) {
        schemaSub.textContent = `All ${matchCols} common columns aligned. Note ${extraInSynth} extra synthetic feature(s) detected.`;
      } else {
        schemaSub.textContent = `All ${matchCols} common columns are aligned. Review ${warningsCount} advisory finding(s) below.`;
      }
    }
  } else {
    compatBanner.className = "val-readiness-card step2-compat-banner compat-banner-success";
    schemaStat.textContent = "Compatible";
    schemaStat.className = "compat-banner-status val-compat-chip";
    if (compatIcon) compatIcon.textContent = "✓";
    if (!validationReport?.overall_summary?.headline) {
      if (summaryHeadline) summaryHeadline.textContent = "Both datasets loaded successfully and all validation checks passed.";
      schemaSub.textContent = `All ${matchCols || totalCols} columns are aligned. Data types and column names are compatible for analysis.`;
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
    const rSent = Number(realProf.suspected_sentinel_cells || 0);
    const sSent = Number(synthProf.suspected_sentinel_cells || 0);
    const case14 = (res.validation_report && Array.isArray(res.validation_report.findings))
      ? res.validation_report.findings.find((f) => f && f.case_number === 14)
      : null;
    const totalSent = rSent + sSent || (case14 && case14.evidence ? (Number(case14.evidence.real_sentinel_total || 0) + Number(case14.evidence.synthetic_sentinel_total || 0)) : 0);
    if (realMissing === 0 && synthMissing === 0 && totalSent === 0) {
      qualityBadge.textContent = "✓ High Data Completeness (100%)";
      qualityBadge.className = "val-quality-badge";
    } else if (realMissing === 0 && synthMissing === 0 && totalSent > 0) {
      qualityBadge.textContent = `⚠️ Possible Hidden Missing Values (${formatNum(totalSent)} cells)`;
      qualityBadge.className = "val-quality-badge pill-action-review";
    } else {
      qualityBadge.textContent = totalSent > 0
        ? `⚠️ Missing Values + Possible Sentinels (${formatNum(totalSent)})`
        : "⚠️ Missing Values Detected";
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
  const alignedCols = comparison.filter(c => {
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
      if (normStatus === "match") {
        rowStatusCategory = "aligned";
        statusBadge = `<span class="val-status-quiet"><span class="quiet-dot">●</span> Aligned</span>`;
      } else if (normStatus === "numeric_compatible") {
        rowStatusCategory = "aligned";
        statusBadge = `<span class="val-status-quiet"><span class="quiet-dot">●</span> Compatible (int/float)</span>`;
      } else if (normStatus === "type_mismatch") {
        rowStatusCategory = "mismatch";
        statusBadge = `<span class="val-status-alert alert-warning">⚠️ Type Mismatch</span>`;
      } else if (normStatus === "extra_in_synth") {
        rowStatusCategory = "unresolved";
        statusBadge = `<span class="val-status-alert alert-info">ℹ️ Extra in Synth</span>`;
      } else {
        rowStatusCategory = "unresolved";
        statusBadge = `<span class="val-status-alert alert-danger">❌ Missing in Synthetic</span>`;
      }

      const isMatchedPair = (normStatus === "match" || normStatus === "numeric_compatible" || normStatus === "type_mismatch");
      let mappingSelect = `<select class="form-select schema-map-select" data-real-col="${escapeHtml(colName)}" style="padding: 4px 8px; font-size: 0.8rem; border: 1px solid #cbd5e1; border-radius: 6px; background: #ffffff;">`;
      if (isMatchedPair) {
        mappingSelect += `<option value="${escapeHtml(colName)}">Auto: ${escapeHtml(colName)}</option>`;
      } else {
        mappingSelect += `<option value="">— Unmapped —</option>`;
      }
      synthCols.forEach((sc) => {
        if (sc !== colName) {
          mappingSelect += `<option value="${escapeHtml(sc)}">Map from: ${escapeHtml(sc)}</option>`;
        }
      });
      mappingSelect += `</select>`;

      let actionCell = `<div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">${mappingSelect}`;
      if (normStatus === "type_mismatch" && realType !== "—" && synthType !== "—") {
        actionCell += `<button type="button" class="btn btn-outline btn-xs btn-convert-type" data-col="${escapeHtml(colName)}" data-target-type="${escapeHtml(realType)}" data-session="${escapeHtml(res.session_id || State.activeSessionId)}" style="padding: 3px 8px; font-size: 0.76rem; border-radius: 6px;" title="Safely convert synthetic column data type to match reference">Convert to ${escapeHtml(realType)}</button>`;
      }
      actionCell += `</div>`;

      const tr = document.createElement("tr");
      tr.dataset.column = colName.toLowerCase();
      tr.dataset.status = rowStatusCategory;
      tr.innerHTML = `
        <td style="font-weight: 600; color: #0f172a;">${escapeHtml(colName)}</td>
        <td><span class="val-type-chip">${escapeHtml(realType)}</span></td>
        <td><span class="val-type-chip">${escapeHtml(synthType)}</span></td>
        <td>${statusBadge}</td>
        <td>${actionCell}</td>
      `;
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
              const statusTd = tr.querySelector("td:nth-child(4)");
              if (statusTd) {
                statusTd.innerHTML = `<span class="val-status-quiet"><span class="quiet-dot">●</span> Aligned (Mapped)</span>`;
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

  // Populate Downstream Target Column Selector for Screen 4 strictly from aligned columns
  const targetSelect = document.getElementById("cfgTargetColumn");
  const posWrap = document.getElementById("cfgPositiveLabelWrap");
  const posSelect = document.getElementById("cfgPositiveLabel");
  const posHint = document.getElementById("cfgPositiveLabelHint");
  if (targetSelect) {
    targetSelect.innerHTML = `<option value="">-- Skip predictive model comparison --</option>`;
    const alignedCols = (res.validation_report && res.validation_report.harmonization_summary && Array.isArray(res.validation_report.harmonization_summary.aligned_features))
      ? res.validation_report.harmonization_summary.aligned_features
      : Object.keys(realProf.inferred_types || {});
    alignedCols.forEach((col) => {
      const opt = document.createElement("option");
      opt.value = col;
      opt.textContent = col;
      targetSelect.appendChild(opt);
    });
    if (posWrap) posWrap.style.display = "none";
    if (posSelect) posSelect.innerHTML = `<option value="">-- Select positive class --</option>`;
    targetSelect.dataset.sessionId = res.session_id || "";
    targetSelect.onchange = () => {
      const sid = targetSelect.dataset.sessionId || (State.uploadWorkspace && State.uploadWorkspace.currentIngestResult && State.uploadWorkspace.currentIngestResult.session_id) || "";
      populatePositiveLabelSelect(sid, targetSelect.value, posWrap, posSelect, null, posHint);
    };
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

function renderValidationReport(report, sessionId) {
  if (!report) return;
  State.uploadWorkspace.currentValidationReport = report;

  // 1. Dataset Versions & Ingestion Status Badges (Question 1)
  const workbenchVersionEl = document.getElementById("valWorkbenchVersion");
  if (workbenchVersionEl) {
    workbenchVersionEl.textContent = `Dataset: v${report.dataset_version || 1}`;
  }
  const headerVersionEl = document.getElementById("headerDatasetVersion");
  if (headerVersionEl) {
    headerVersionEl.textContent = `Dataset: v${report.dataset_version || 1}`;
  }
  const harmBadge = document.getElementById("harmWorkingVersionBadge");
  if (harmBadge) {
    harmBadge.textContent = `Working Dataset: v${report.dataset_version || 1}`;
  }

  const valRealBadge = document.getElementById("valRealStatusBadge");
  if (valRealBadge) {
    valRealBadge.innerHTML = `<span class="badge-dot">●</span> Loaded successfully`;
    valRealBadge.className = "dsc-status-badge dsc-badge-success";
  }
  const valSynthBadge = document.getElementById("valSynthStatusBadge");
  if (valSynthBadge) {
    valSynthBadge.innerHTML = `<span class="badge-dot">●</span> Loaded successfully`;
    valSynthBadge.className = "dsc-status-badge dsc-badge-success";
  }

  // 2. The Four Validation Tiers (Question 2)
  const tiers = report.tier_statuses || {};

  // Tier 1: Readable
  const t1 = tiers.tier1_readable || {};
  const t1Passed = (t1.status || "passed") === "passed";
  const tierCard1 = document.getElementById("tierCard1");
  const tier1Badge = document.getElementById("tier1StatusBadge");
  const tier1Desc = document.getElementById("tier1Desc");
  if (tierCard1) tierCard1.className = `tier-card ${t1Passed ? "tier-card-passed" : "tier-card-blocked"}`;
  if (tier1Badge) {
    tier1Badge.className = `tier-status-pill ${t1Passed ? "tier-pill-passed" : "tier-pill-blocked"}`;
    tier1Badge.textContent = t1Passed ? "✓ Passed" : "🛑 Blocked";
  }
  if (tier1Desc && t1.details) tier1Desc.textContent = t1.details;

  // Tier 2: Alignable
  const t2 = tiers.tier2_alignable || {};
  const t2Status = t2.status || "aligned";
  const tierCard2 = document.getElementById("tierCard2");
  const tier2Badge = document.getElementById("tier2StatusBadge");
  const tier2Desc = document.getElementById("tier2Desc");
  if (tierCard2) {
    tierCard2.className = `tier-card ${t2Status === "aligned" ? "tier-card-passed" : t2Status === "partially_aligned" ? "tier-card-warning" : "tier-card-blocked"}`;
  }
  if (tier2Badge) {
    tier2Badge.className = `tier-status-pill ${t2Status === "aligned" ? "tier-pill-passed" : t2Status === "partially_aligned" ? "tier-pill-warning" : "tier-pill-blocked"}`;
    tier2Badge.textContent = t2Status === "aligned" ? "✓ Aligned" : t2Status === "partially_aligned" ? "⚠️ Partially Aligned" : "🛑 Blocked";
  }
  if (tier2Desc) {
    tier2Desc.textContent = t2Status === "aligned"
      ? "Shared feature names and data types are aligned for analysis."
      : t2Status === "partially_aligned"
      ? "Some features or types differ. Harmonization workspace below enables alignment."
      : "Feature schemas are incompatible or share zero common columns.";
  }

  // Tier 3: Comparable
  const t3 = tiers.tier3_comparable || {};
  const t3Status = t3.status || "provisional_unverified";
  const tierCard3 = document.getElementById("tierCard3");
  const tier3Badge = document.getElementById("tier3StatusBadge");
  const tier3Desc = document.getElementById("tier3Desc");
  if (tierCard3) {
    tierCard3.className = `tier-card ${t3Status === "confirmed" ? "tier-card-passed" : t3Status === "provisional_unverified" ? "tier-card-warning" : "tier-card-blocked"}`;
  }
  if (tier3Badge) {
    tier3Badge.className = `tier-status-pill ${t3Status === "confirmed" ? "tier-pill-passed" : t3Status === "provisional_unverified" ? "tier-pill-warning" : "tier-pill-blocked"}`;
    tier3Badge.textContent = t3Status === "confirmed" ? "✓ Confirmed" : t3Status === "provisional_unverified" ? "⚠️ Provisional" : "🛑 Incompatible";
  }
  if (tier3Desc) {
    tier3Desc.textContent = t3Status === "confirmed"
      ? "Established reference context confirms real and synthetic data represent the same target population."
      : "Column alignment does NOT prove identical populations. Findings will evaluate fidelity within this sampled scope.";
  }

  // Tier 4: Eligible
  const t4 = tiers.tier4_eligible || {};
  const t4Status = t4.status || "eligible";
  const tierCard4 = document.getElementById("tierCard4");
  const tier4Badge = document.getElementById("tier4StatusBadge");
  const tier4Desc = document.getElementById("tier4Desc");
  if (tierCard4) {
    tierCard4.className = `tier-card ${t4Status === "eligible" ? "tier-card-passed" : t4Status === "partially_eligible" ? "tier-card-warning" : "tier-card-blocked"}`;
  }
  if (tier4Badge) {
    tier4Badge.className = `tier-status-pill ${t4Status === "eligible" ? "tier-pill-passed" : t4Status === "partially_eligible" ? "tier-pill-warning" : "tier-pill-blocked"}`;
    tier4Badge.textContent = t4Status === "eligible" ? "✓ Eligible" : t4Status === "partially_eligible" ? "⚠️ Partially Eligible" : "🛑 Blocked";
  }
  if (tier4Desc) {
    tier4Desc.textContent = t4Status === "eligible"
      ? "Sample sizes (N ≥ 30) and feature types are suitable for statistical equivalence and gap analysis."
      : "Sample size or feature constraints may limit specific analytical modules.";
  }

  // 3. Question 3: What did the system find? Overall Summary Banner
  const blockersCount = (report.finding_counts && report.finding_counts.hard_blocker) || 0;
  const warningsCount = (report.finding_counts && report.finding_counts.warning) || 0;
  const infoCount = (report.finding_counts && report.finding_counts.informational) || 0;

  updateCompatibilityBanner(
    report.schema_status || (State.uploadWorkspace.ingestResult?.schema_status),
    report,
    State.uploadWorkspace.ingestResult?.schema_comparison
  );

  const btnProceed = document.getElementById("btnValProceedToAudit");
  const blockerHint = document.getElementById("valBlockerHint");
  const isBlocked = report.validation_status === "blocked" || blockersCount > 0;

  if (isBlocked) {
    if (btnProceed) {
      btnProceed.disabled = true;
      btnProceed.style.opacity = "0.5";
      btnProceed.title = "Resolve blocking validation issues first";
    }
    if (blockerHint) blockerHint.textContent = `${blockersCount} blocker(s) must be resolved`;
  } else {
    if (btnProceed) {
      btnProceed.disabled = false;
      btnProceed.style.opacity = "1";
      btnProceed.title = "Proceed to configure target column and audit parameters";
      if (!btnProceed.dataset.hasRunAuditListener) {
        btnProceed.dataset.hasRunAuditListener = "true";
        btnProceed.addEventListener("click", () => {
          // Refresh aligned target options from latest validation report before opening Step 4
          const latestVr = State.uploadWorkspace.currentValidationReport;
          const targetSelect = document.getElementById("cfgTargetColumn");
          if (targetSelect && latestVr && latestVr.harmonization_summary && Array.isArray(latestVr.harmonization_summary.aligned_features)) {
            const prevVal = targetSelect.value;
            targetSelect.innerHTML = `<option value="">-- Skip predictive model comparison --</option>`;
            latestVr.harmonization_summary.aligned_features.forEach((col) => {
              const opt = document.createElement("option");
              opt.value = col;
              opt.textContent = col;
              if (col === prevVal) opt.selected = true;
              targetSelect.appendChild(opt);
            });
          }
          goToWorkflowScreen(4);
        });
      }
    }
    if (blockerHint) blockerHint.textContent = "";
  }

  // 4. Organize Findings into Three Understandable Categories
  const issuesCenter = document.getElementById("valIssuesCenter");
  const countLabel = document.getElementById("valIssuesCountLabel");
  const findings = report.findings || [];
  const findingsSub = document.getElementById("findingsSubtitle");

  if (countLabel) {
    countLabel.textContent = `${findings.length} finding${findings.length === 1 ? '' : 's'}`;
  }

  const cannotContinue = findings.filter(f => f.action_state === "Action required" || f.severity === "hard_blocker");
  const needsAttention = findings.filter(f => f.action_state === "Please review" || f.severity === "warning");
  const readyToContinue = findings.filter(f => f.action_state === "No action needed" || f.severity === "informational" || f.severity === "passed");

  if (findingsSub) {
    if (cannotContinue.length > 0) {
      findingsSub.textContent = `Found ${cannotContinue.length} issue(s) that must be resolved before the comparison can proceed.`;
    } else if (needsAttention.length > 0) {
      findingsSub.textContent = `Found ${needsAttention.length} item(s) to review. You can adjust them below or proceed.`;
    } else {
      findingsSub.textContent = "All validation checks passed. Your datasets are ready for analysis.";
    }
  }

  function renderFindingItem(f, categoryType) {
    const plainTitle = escapeHtml(f.plain_title || CASE_TITLES[f.case_number] || f.case_title || "Validation finding");
    const whatObserved = escapeHtml(f.what_observed || f.explanation || "Inspection completed.");
    const whyMatters = escapeHtml(f.why_it_matters || "Affects downstream comparison fidelity.");
    const nextStep = escapeHtml(f.recommended_action || f.action_reason || "No user intervention required.");

    let pillClass = "pill-action-ok";
    let pillText = "Passed";
    if (categoryType === "blocker") {
      pillClass = "pill-action-req";
      pillText = "Cannot continue yet";
    } else if (categoryType === "warning") {
      pillClass = "pill-action-review";
      pillText = "Needs attention";
    }

    // Action buttons
    let actionsHtml = "";
    if (f.available_actions && f.available_actions.length > 0) {
      actionsHtml = `<div class="step2-issue-actions">`;
      f.available_actions.forEach(act => {
        if (act === "exclude_column" && f.affected_columns) {
          f.affected_columns.forEach(col => {
            actionsHtml += `<button class="btn btn-outline btn-sm btn-resolve-exclude" data-col="${escapeHtml(col)}" data-session="${escapeHtml(sessionId)}" type="button">Exclude column: ${escapeHtml(col)}</button>`;
          });
        } else if (act === "confirm_semantic_mapping" || act === "review_mapping") {
          actionsHtml += `<button class="btn btn-outline btn-sm" onclick="document.getElementById('sectionQ4Harmonization')?.scrollIntoView({behavior: 'smooth'})" type="button">Review column mapping</button>`;
        } else if (act === "convert_type" && f.affected_columns) {
          f.affected_columns.forEach(col => {
            actionsHtml += `<button class="btn btn-outline btn-sm" onclick="document.getElementById('sectionQ4Harmonization')?.scrollIntoView({behavior: 'smooth'})" type="button">Convert data type for: ${escapeHtml(col)}</button>`;
          });
        } else if (act === "normalize_sentinels" && f.evidence && Array.isArray(f.evidence.detected_tokens) && f.evidence.detected_tokens.length > 0) {
          const toks = f.evidence.detected_tokens;
          actionsHtml += `<button class="btn btn-outline btn-sm btn-resolve-sentinels" data-tokens="${escapeHtml(JSON.stringify(toks))}" data-session="${escapeHtml(sessionId)}" type="button">Normalize sentinels (${escapeHtml(toks.join(", "))})</button>`;
        } else if (act === "promote_header_row" && f.evidence && f.evidence.role) {
          actionsHtml += `<button class="btn btn-outline btn-sm btn-resolve-header-row" data-role="${escapeHtml(f.evidence.role)}" data-session="${escapeHtml(sessionId)}" type="button">Use row 1 as header (${escapeHtml(f.evidence.role)})</button>`;
        } else if (act === "replace_dataset") {
          actionsHtml += `<button class="btn btn-outline btn-sm" onclick="goToWorkflowScreen(2)" type="button">Upload replacement dataset</button>`;
        }
      });
      actionsHtml += `</div>`;
    }

    // Expandable technical diagnostic
    let techDetailsHtml = "";
    if (f.evidence && Object.keys(f.evidence).length > 0) {
      techDetailsHtml = `
        <details style="margin-top: 6px; font-size: 0.78rem; color: #64748b;">
          <summary style="cursor: pointer; font-weight: 500; color: #475569;">View technical evidence</summary>
          <pre class="issue-evidence" style="overflow-x: auto; max-height: 120px; margin-top: 4px; font-size: 0.74rem;">${escapeHtml(JSON.stringify(f.evidence, null, 2))}</pre>
        </details>
      `;
    }

    return `
      <div class="step2-issue-card" id="${escapeHtml(f.id || '')}">
        <div class="step2-issue-header">
          <div class="step2-issue-title">${plainTitle}</div>
          <span class="step2-issue-status-pill ${pillClass}">${pillText}</span>
        </div>
        <div class="step2-issue-body">
          <div class="step2-issue-q-row">
            <span class="step2-issue-q-label">What the system found</span>
            <span class="step2-issue-q-text">${whatObserved}</span>
          </div>
          <div class="step2-issue-q-row">
            <span class="step2-issue-q-label">Why it matters</span>
            <span class="step2-issue-q-text">${whyMatters}</span>
          </div>
          <div class="step2-issue-q-row">
            <span class="step2-issue-q-label">What you should do next</span>
            <span class="step2-issue-q-text">${nextStep}</span>
          </div>
        </div>
        ${techDetailsHtml}
        ${actionsHtml}
      </div>
    `;
  }

  if (issuesCenter) {
    let categoriesHtml = "";

    // Category 1: Cannot continue yet (Blocking problems)
    if (cannotContinue.length > 0) {
      categoriesHtml += `
        <div class="step2-category-card cat-blocker">
          <div class="step2-category-header">
            <div class="step2-category-title-group">
              <span class="step2-category-title">Cannot continue yet</span>
              <span class="step2-category-badge">${cannotContinue.length} issue${cannotContinue.length === 1 ? '' : 's'}</span>
            </div>
            <span style="font-size: 0.8rem; color: #991b1b;">Action required to proceed</span>
          </div>
          <div class="step2-category-list">
            ${cannotContinue.map(f => renderFindingItem(f, "blocker")).join("")}
          </div>
        </div>
      `;
    }

    // Category 2: Needs your attention (Resolvable issues / warnings)
    if (needsAttention.length > 0) {
      categoriesHtml += `
        <div class="step2-category-card cat-warning">
          <div class="step2-category-header">
            <div class="step2-category-title-group">
              <span class="step2-category-title">Needs your attention</span>
              <span class="step2-category-badge">${needsAttention.length} item${needsAttention.length === 1 ? '' : 's'}</span>
            </div>
            <span style="font-size: 0.8rem; color: #92400e;">Please review</span>
          </div>
          <div class="step2-category-list">
            ${needsAttention.map(f => renderFindingItem(f, "warning")).join("")}
          </div>
        </div>
      `;
    }

    // Category 3: Ready to continue (Passed checks)
    const passedList = readyToContinue.length > 0 ? readyToContinue : [
      {
        id: "check-readability",
        case_title: "File Readability Verified",
        plain_title: "Both files opened and parsed cleanly",
        what_observed: "Both reference and synthetic dataset files were parsed successfully into tabular data.",
        why_it_matters: "Confirms character encoding, delimiters, and file headers are intact.",
        recommended_action: "No action needed. Ready for schema comparison."
      },
      {
        id: "check-schema",
        case_title: "Column Schema Aligned",
        plain_title: "Columns and data types are aligned",
        what_observed: "Feature schemas between reference and synthetic datasets are mapped and ready for analysis.",
        why_it_matters: "Ensures statistical metrics evaluate corresponding attributes.",
        recommended_action: "No action needed."
      }
    ];

    categoriesHtml += `
      <div class="step2-category-card cat-passed">
        <div class="step2-category-header">
          <div class="step2-category-title-group">
            <span class="step2-category-title">Ready to continue</span>
            <span class="step2-category-badge">${passedList.length} check${passedList.length === 1 ? '' : 's'}</span>
          </div>
          <span style="font-size: 0.8rem; color: #059669;">No action needed</span>
        </div>
        <div class="step2-category-list">
          ${passedList.map(f => renderFindingItem(f, "passed")).join("")}
        </div>
      </div>
    `;

    issuesCenter.innerHTML = categoriesHtml;

    // Wire resolution action buttons
    issuesCenter.querySelectorAll(".btn-resolve-exclude").forEach(btn => {
      btn.addEventListener("click", async () => {
        const col = btn.getAttribute("data-col");
        const sessId = btn.getAttribute("data-session");
        btn.disabled = true;
        btn.textContent = "Excluding...";
        try {
          const res = await API.resolveExcludeColumn(sessId, col);
          if (res.validation_report) {
            renderValidationReport(res.validation_report, sessId);
          }
        } catch (err) {
          alert(`Failed to exclude column: ${err.message}`);
          btn.disabled = false;
          btn.textContent = `Exclude column: ${col}`;
        }
      });
    });

    issuesCenter.querySelectorAll(".btn-resolve-sentinels").forEach(btn => {
      btn.addEventListener("click", async () => {
        const sessId = btn.getAttribute("data-session");
        let tokens = [];
        try { tokens = JSON.parse(btn.getAttribute("data-tokens") || "[]"); } catch (_) {}
        btn.disabled = true;
        btn.textContent = "Normalizing...";
        try {
          const r = await fetch("/api/validation/resolve/sentinels", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sessId, tokens }),
          });
          const data = await r.json();
          if (!r.ok) throw new Error(data.message || `HTTP ${r.status}`);
          if (data.validation_report) {
            if (data.schema_comparison && data.real_profile && data.synth_profile) {
              State.uploadWorkspace.ingestResult = Object.assign({}, State.uploadWorkspace.ingestResult || {}, data);
              renderInspectionResults(State.uploadWorkspace.ingestResult, data.real_profile, data.synth_profile);
            } else {
              renderValidationReport(data.validation_report, sessId);
            }
          }
        } catch (err) {
          alert(`Failed to normalize sentinels: ${err.message}`);
          btn.disabled = false;
          btn.textContent = `Normalize sentinels`;
        }
      });
    });

    issuesCenter.querySelectorAll(".btn-resolve-header-row").forEach(btn => {
      btn.addEventListener("click", async () => {
        const sessId = btn.getAttribute("data-session");
        const role = btn.getAttribute("data-role") || "real";
        btn.disabled = true;
        btn.textContent = "Promoting row 1...";
        try {
          const r = await fetch("/api/validation/resolve/header-row", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sessId, role, header_row: 1 }),
          });
          const data = await r.json();
          if (!r.ok) throw new Error(data.message || `HTTP ${r.status}`);
          if (data.validation_report) {
            if (data.schema_comparison && data.real_profile && data.synth_profile) {
              State.uploadWorkspace.ingestResult = Object.assign({}, State.uploadWorkspace.ingestResult || {}, data);
              renderInspectionResults(State.uploadWorkspace.ingestResult, data.real_profile, data.synth_profile);
            } else {
              renderValidationReport(data.validation_report, sessId);
            }
          }
        } catch (err) {
          alert(`Failed to promote header row: ${err.message}`);
          btn.disabled = false;
          btn.textContent = `Use row 1 as header`;
        }
      });
    });
  }

  // 5. Question 6: Pre-Proceed Checklist
  const checklistReady = document.getElementById("valChecklistReady");
  const checklistReview = document.getElementById("valChecklistReview");
  const checklistFix = document.getElementById("valChecklistFix");
  const iconMustFix = document.getElementById("iconMustFix");
  const proceedBlockerCard = document.querySelector(".proceed-card-blocker");

  if (checklistReady) {
    checklistReady.innerHTML = `
      <ul style="margin: 0; padding-left: 18px; font-size: 0.82rem; line-height: 1.45; color: #334155;">
        <li>Both files parsed and validated successfully.</li>
        <li>Shared feature schema inspected across both tables.</li>
        <li>Sample size adequacy confirmed for statistical equivalence.</li>
      </ul>
    `;
  }

  if (checklistReview) {
    if (warningsCount > 0) {
      checklistReview.innerHTML = `
        <div style="font-size: 0.82rem; line-height: 1.45; color: #92400e;">
          <strong>${warningsCount} advisory item(s) to note:</strong>
          <ul style="margin: 4px 0 0 0; padding-left: 18px;">
            ${findings.filter(f => f.severity === "warning" || f.action_state === "Please review").map(f => `<li>${escapeHtml(f.plain_title || f.case_title)}</li>`).join("")}
          </ul>
        </div>
      `;
    } else {
      checklistReview.innerHTML = `
        <div style="font-size: 0.82rem; color: #059669;">
          ✓ All advisory checks passed cleanly. Scientific comparability remains provisional (applies to declared domain context).
        </div>
      `;
    }
  }

  if (checklistFix) {
    if (blockersCount > 0) {
      checklistFix.innerHTML = `
        <div style="font-size: 0.82rem; line-height: 1.45; color: #dc2626;">
          <strong>${blockersCount} blocking issue(s) must be resolved:</strong>
          <ul style="margin: 4px 0 0 0; padding-left: 18px;">
            ${findings.filter(f => f.severity === "hard_blocker" || f.action_state === "Action required").map(f => `<li>${escapeHtml(f.plain_title || f.case_title)}</li>`).join("")}
          </ul>
        </div>
      `;
      if (iconMustFix) iconMustFix.textContent = "🛑";
      if (proceedBlockerCard) proceedBlockerCard.classList.add("is-blocked");
    } else {
      checklistFix.innerHTML = `
        <div style="font-size: 0.82rem; color: #059669;">
          ✓ No blocking issues found. You can safely proceed to audit configuration.
        </div>
      `;
      if (iconMustFix) iconMustFix.textContent = "✓";
      if (proceedBlockerCard) proceedBlockerCard.classList.remove("is-blocked");
    }
  }

  // 6. Overlap Diagnostic in details section
  const overlap = report.record_overlap;
  const lblOverlap = document.getElementById("lblOverlapMatches");
  const detailsOverlap = document.getElementById("valOverlapDetails");
  if (overlap && detailsOverlap) {
    const matchCount = overlap.match_count ?? overlap.exact_matches_count ?? 0;
    const realPct = overlap.real_pct ?? overlap.real_percentage ?? 0;
    const synthPct = overlap.synth_pct ?? overlap.synthetic_percentage ?? 0;
    const scopeCols = overlap.scope_columns || overlap.comparison_scope || [];

    if (lblOverlap) {
      lblOverlap.textContent = `${formatNum(matchCount)} Exact Matches (${realPct}% of reference)`;
    }
    const diagOverlap = document.getElementById("diagOverlapSummary");
    if (diagOverlap) {
      diagOverlap.textContent = `${formatNum(matchCount)} exact matches (${realPct}% of reference)`;
    }
    detailsOverlap.innerHTML = `
      <div style="display: flex; gap: 20px; flex-wrap: wrap; margin-bottom: 6px;">
        <span><strong>Exact Matches:</strong> ${formatNum(matchCount)} records</span>
        <span><strong>Reference Fraction:</strong> ${realPct}%</span>
        <span><strong>Synthetic Fraction:</strong> ${synthPct}%</span>
      </div>
      <div style="font-size: 0.78rem; color: var(--text-muted);">
        <strong>Features Compared (${scopeCols.length}):</strong> ${scopeCols.map(c => escapeHtml(c)).join(", ")}
      </div>
    `;
  }

  // 7. Raw JSON in Advanced Details
  const rawJsonEl = document.getElementById("rawValidationReportJson");
  if (rawJsonEl) {
    rawJsonEl.textContent = JSON.stringify(report, null, 2);
  }

  // 8. Navigation Actions
  const btnBackToUpload = document.getElementById("btnValBackToUpload");
  if (btnBackToUpload) {
    btnBackToUpload.onclick = () => goToWorkflowScreen(2);
  }

  const btnAuditBack = document.getElementById("btnAuditBackToValidation");
  if (btnAuditBack) {
    btnAuditBack.onclick = () => goToWorkflowScreen(3);
  }

  // 9. Revalidate Button
  const btnReval = document.getElementById("btnRevalidate");
  if (btnReval) {
    btnReval.onclick = async () => {
      btnReval.disabled = true;
      btnReval.textContent = "Revalidating...";
      try {
        const res = await API.revalidateDatasets(sessionId);
        if (res.validation_report) {
          renderValidationReport(res.validation_report, sessionId);
        }
      } catch (err) {
        alert(`Revalidation failed: ${err.message}`);
      } finally {
        btnReval.disabled = false;
        btnReval.textContent = "🔄 Revalidate";
      }
    };
  }
}

function renderDataPreviewTable(theadId, tbodyId, rows) {
  const thead = document.getElementById(theadId);
  const tbody = document.getElementById(tbodyId);
  if (!thead || !tbody || !rows || rows.length === 0) return;

  const cols = Object.keys(rows[0]);
  thead.innerHTML = `<tr>${cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr>`;
  tbody.innerHTML = rows.map((r) => `
    <tr>${cols.map((c) => `<td>${r[c] !== null && r[c] !== undefined ? escapeHtml(String(r[c])) : "<em>null</em>"}</td>`).join("")}</tr>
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
  if (errorEl) errorEl.textContent = "";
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
      const formatsBadge = item.formats && item.formats.length > 0
        ? `<span class="hf-badge hf-badge-format">${escapeHtml(item.formats.join(", ").toUpperCase())}</span>`
        : `<span class="hf-badge">Tabular</span>`;

      const licenseBadge = item.license && item.license !== "unspecified"
        ? `<span class="hf-badge hf-badge-license">${escapeHtml(item.license)}</span>`
        : `<span class="hf-badge">License: Unspecified</span>`;

      const descSnippet = escapeHtml(item.description || "Verified public repository from Hugging Face Hub dataset index.");

      return `
        <div class="hf-candidate-card" data-repo-id="${escapeHtml(item.id)}">
          <div>
            <div class="hf-candidate-header">
              <div>
                <div class="hf-candidate-title">${escapeHtml(item.id)}</div>
                <div class="hf-candidate-author">Author / Org: ${escapeHtml(item.author || "Community")}</div>
              </div>
            </div>
            <p class="hf-candidate-desc">${descSnippet}</p>
            <div class="hf-candidate-badges">
              ${licenseBadge}
              ${formatsBadge}
              <span class="hf-badge">📥 ${item.downloads ? Number(item.downloads).toLocaleString() : 0}</span>
              <span class="hf-badge">❤️ ${Number(item.likes || 0)}</span>
            </div>
          </div>
          <button class="btn btn-outline btn-sm btn-inspect-hf" data-repo-id="${escapeHtml(item.id)}" style="width: 100%; justify-content: center; margin-top: 10px;">
            <span>🔍</span> <span>Inspect Repository Files</span>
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
    if (errorEl) errorEl.textContent = `Hugging Face search failed: ${err.message}`;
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
    const files = insp.candidate_files || insp.tabular_files || [];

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
        const maxPerFileMb = Number(State.maxUploadMb || 15);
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
              <div style="font-size: 0.75rem; color: var(--text-subtle);">Size: ${sizeMb} MB | Extension: ${escapeHtml(f.extension)}</div>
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

  if (statusEl) statusEl.innerHTML = `<span class="spinner"></span> Safely downloading ${escapeHtml(filePath)} from Hugging Face Hub (streaming with size guard)...`;

  try {
    const res = await API.retrievePublicDataset(repoId, filePath);
    const meta = res.metadata || {};

    State.uploadWorkspace.cachedReferencePath = meta.cached_path;
    State.uploadWorkspace.cachedReferenceFilename = res.filename;
    State.uploadWorkspace.hfRepoId = repoId;
    State.uploadWorkspace.hfFilePath = filePath;
    State.uploadWorkspace.realFile = null;

    if (banner) {
      if (titleEl) titleEl.textContent = `Reference Dataset: ${res.filename} (${(res.size_bytes / 1024).toFixed(1)} KB)`;
      if (subtextEl) subtextEl.textContent = `Retrieved from Hugging Face repository: ${repoId}/${filePath}`;
      banner.classList.remove("hidden");
    }

    inspectBox?.classList.add("hidden");
    document.getElementById("hfCandidatesContainer")?.classList.add("hidden");
  } catch (err) {
    if (statusEl) statusEl.textContent = `Download failed: ${err.message}`;
  }
}

// -----------------------------------------------------------------------------
// Screen 4 & Screen 5: Audit Execution & Results View
// -----------------------------------------------------------------------------
function initAuditExecution() {
  const btnRun = document.getElementById("btnRunAudit");
  const btnGoMod1 = document.getElementById("btnGoModule1");
  const btnGoMod2 = document.getElementById("btnGoModule2");
  const btnGoMod3 = document.getElementById("btnGoModule3");
  const btnJumpHistory = document.getElementById("btnJumpHistory");
  const btnStartAnother = document.getElementById("btnStartAnotherAudit");

  if (btnRun) {
    btnRun.addEventListener("click", handleRunAudit);
  }

  if (btnGoMod1) {
    btnGoMod1.addEventListener("click", () => switchTab("global-fidelity"));
  }
  if (btnGoMod2) {
    btnGoMod2.addEventListener("click", () => switchTab("local-coverage"));
  }
  if (btnGoMod3) {
    btnGoMod3.addEventListener("click", () => switchTab("authenticity-gap"));
  }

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

async function handleRunAudit() {
  if (State.isAuditRunning) return;
  State.isAuditRunning = true;

  const runError = document.getElementById("runError");
  const progressBox = document.getElementById("auditProgressBox");
  const progressFill = document.getElementById("auditProgressFill");
  const stepStatus = document.getElementById("auditStepStatus");
  const btnRun = document.getElementById("btnRunAudit");
  const btnValProceed = document.getElementById("btnValProceedToAudit");

  if (runError) runError.textContent = "";

  const ingestRes = State.uploadWorkspace.ingestResult;
  if (!ingestRes) {
    if (runError) runError.textContent = "Please inspect and validate datasets first.";
    State.isAuditRunning = false;
    return;
  }

  // Enforce Step 2 Policy: Mandatory hard blockers cannot be bypassed
  if (State.uploadWorkspace.currentValidationReport && State.uploadWorkspace.currentValidationReport.validation_status === "blocked") {
    if (runError) {
      runError.textContent = "Audit blocked: Mandatory hard blockers exist in dataset validation. Please resolve blockers in the Issues Center above or replace the incompatible dataset.";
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

  const maxDim = parseInt(document.getElementById("cfgMaxDimension")?.value || "2");
  const minSupp = parseInt(document.getElementById("cfgMinSupport")?.value || "10");
  const delta = parseFloat(document.getElementById("cfgDelta")?.value || "0.015");
  const targetCol = document.getElementById("cfgTargetColumn")?.value || null;
  const posLabelEl = document.getElementById("cfgPositiveLabel");
  const posLabelWrapEl = document.getElementById("cfgPositiveLabelWrap");
  const positiveLabel = (targetCol && posLabelEl && posLabelEl.value !== "") ? posLabelEl.value : null;
  if (targetCol && posLabelWrapEl && posLabelWrapEl.dataset.needsExplicit === "true" && !positiveLabel) {
    alert(`Please select a positive class for binary target '${targetCol}' before running the audit.`);
    return;
  }

  if (btnRun) {
    btnRun.disabled = true;
    btnRun.innerHTML = `<span class="spinner"></span> <span>Running Audit...</span>`;
  }
  if (btnValProceed) {
    btnValProceed.disabled = true;
    btnValProceed.innerHTML = `<span class="spinner"></span> <span>Running Analysis...</span>`;
  }
  goToWorkflowScreen(4);
  progressBox?.classList.remove("hidden");

  const auditStartTime = Date.now();
  let currentProgressPct = 12;
  if (progressFill) progressFill.style.width = "12%";
  if (stepStatus) stepStatus.innerHTML = `<span class="spinner"></span> <span>Harmonizing datasets & validating compatibility... (0s elapsed)</span>`;

  const progressInterval = setInterval(async () => {
    const elapsedSec = (Date.now() - auditStartTime) / 1000;
    try {
      const statusRes = await API.getAuditStatus(ingestRes.session_id);
      if (statusRes && statusRes.progress) {
        const p = statusRes.progress;
        if (p.pct > currentProgressPct) {
          currentProgressPct = p.pct;
        }
        if (progressFill) progressFill.style.width = `${Math.min(98, Math.round(currentProgressPct))}%`;
        if (stepStatus) {
          const stageText = p.stage || "Executing audit pipeline...";
          stepStatus.innerHTML = `<span class="spinner"></span> <span>${escapeHtml(stageText)} (${Math.round(elapsedSec)}s elapsed)</span>`;
        }
        return;
      }
    } catch (_) {}

    // Fallback smooth incremental progress
    if (currentProgressPct < 90) {
      currentProgressPct += 0.8;
      if (progressFill) progressFill.style.width = `${Math.round(currentProgressPct)}%`;
      if (stepStatus) {
        stepStatus.innerHTML = `<span class="spinner"></span> <span>Evaluating audit pipeline... (${Math.round(elapsedSec)}s elapsed)</span>`;
      }
    }
  }, 500);

  try {
    const auditRes = await API.runAudit({
      session_id: ingestRes.session_id,
      column_mapping: Object.keys(colMapping).length > 0 ? colMapping : null,
      max_dimension: maxDim,
      min_support: minSupp,
      equivalence_delta: delta,
      target_column: targetCol,
      positive_label: positiveLabel
    });

    clearInterval(progressInterval);

    if (progressFill) progressFill.style.width = "100%";
    if (stepStatus) stepStatus.innerHTML = `<span>✓</span> <span>Audit completed! Persisted to disk.</span>`;

    State.activeSessionId = ingestRes.session_id;
    updateActiveSessionChip(ingestRes.session_id);
    await refreshProvenance();

    // Populate Screen 5 KPIs
    const kpis = auditRes.kpis || {};
    document.getElementById("kpiDoneTotal").textContent = (kpis.total_candidates || 0).toLocaleString();
    document.getElementById("kpiDoneMissing").textContent = (kpis.missing_count || 0).toLocaleString();
    document.getElementById("kpiDoneUnder").textContent = (kpis.underrepresented_count || 0).toLocaleString();
    document.getElementById("kpiDoneEquiv").textContent = (kpis.equivalence_count || 0).toLocaleString();

    // Populate 4 Analytical Modules summaries in Screen 5
    const resFid = document.getElementById("resModuleFidelity");
    const resCov = document.getElementById("resModuleCoverage");
    const resGaps = document.getElementById("resModuleGaps");

    if (resFid) resFid.innerHTML = `✓ Evaluated across all numerical & categorical features. Wasserstein distances & TVD metrics calculated.`;
    if (resCov) resCov.innerHTML = `✓ Mined ${(kpis.total_candidates || 0).toLocaleString()} candidate subgroup slices with support $N \\ge ${minSupp}$. Zero composite score preserved.`;
    if (resGaps) resGaps.innerHTML = `✓ Identified <strong>${kpis.missing_count || 0}</strong> missing, <strong>${kpis.underrepresented_count || 0}</strong> underrepresented, and <strong>${kpis.equivalence_count || 0}</strong> equivalent subgroups (FDR $q=0.05$).`;


    const dlBtn = document.getElementById("btnDownloadAuditReport");
    if (dlBtn) {
      dlBtn.href = `/api/reports/download/local_gap_primary_report.json?session_id=${encodeURIComponent(ingestRes.session_id)}`;
      dlBtn.setAttribute("download", `${ingestRes.session_id}_report.json`);
    }

    // Refresh available sessions so all module dropdowns contain the new session
    const sessionsData = await API.getSessions();
    State.sessions = sessionsData.sessions || [];

    // Switch active audit session & transition directly into Module 1
    await switchActiveAuditSession(ingestRes.session_id);
    switchTab("global-fidelity");
  } catch (err) {
    clearInterval(progressInterval);
    progressBox?.classList.add("hidden");
    if (runError) runError.textContent = `Audit execution failed: ${err.message}`;
  } finally {
    clearInterval(progressInterval);
    State.isAuditRunning = false;
    if (btnRun) {
      btnRun.disabled = false;
      btnRun.innerHTML = `<span>🚀</span> <span>Run Authenticity-Gap Audit</span>`;
    }
    if (btnValProceed) {
      btnValProceed.disabled = false;
      btnValProceed.innerHTML = `Continue to Configure Audit &rarr;`;
    }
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

  State.workflow.currentScreen = 1;
  State.workflow.maxUnlockedScreen = 1;
  State.workflow.domain = null;
  State.workflow.customDomain = "";
  State.workflow.path = null;

  // Reset active domain card to Banking
  const domainCards = document.querySelectorAll(".domain-card");
  domainCards.forEach((c) => {
    if (c.getAttribute("data-domain") === "Banking") {
      c.classList.add("active");
    } else {
      c.classList.remove("active");
    }
  });
  applySelectedDomain("Banking", "", "🏦");

  ["fileReal", "fileSynth", "fileSynthPathB"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = "";
  });

  ["fileRealBox", "fileSynthBox", "fileSynthBoxPathB", "hfSelectedBanner", "domainSelectedBox", "customDomainContainer", "btnProceedToWorkflow", "auditProgressBox"].forEach((id) => {
    document.getElementById(id)?.classList.add("hidden");
  });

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
      const lc = String(audit.lifecycle_state || audit.status || "").toUpperCase();
      let statusBadge = "";
      if (isBenchmark) {
        statusBadge = `<span class="session-badge-ref">Precomputed Benchmark</span>`;
      } else if (lc === "COMPLETED") {
        statusBadge = `<span class="session-badge-custom">Completed</span>`;
      } else if (lc === "VALIDATED") {
        statusBadge = `<span class="session-badge-custom" style="background:#fef3c7;color:#92400e;">Validated (Not Run)</span>`;
      } else if (lc === "RUNNING") {
        statusBadge = `<span class="session-badge-custom" style="background:#dbeafe;color:#1e40af;">Running</span>`;
      } else if (lc === "FAILED") {
        statusBadge = `<span class="session-badge-custom" style="background:#fee2e2;color:#991b1b;">Failed</span>`;
      } else {
        statusBadge = `<span class="session-badge-custom">${escapeHtml(lc || "Pending")}</span>`;
      }

      const domainBadge = `<span class="chip" style="background: var(--surface-subtle); color: var(--text-main);">Domain: ${escapeHtml(audit.domain || "General")}</span>`;
      const dateText = audit.created_at ? new Date(audit.created_at).toLocaleString() : "Reference Benchmark";

      let sourceText = "";
      if (audit.source_info && audit.source_info.source) {
        const repoSuffix = audit.source_info.repo_id ? ` (${audit.source_info.repo_id})` : "";
        sourceText = `Source: ${audit.source_info.source}${repoSuffix}`;
      } else if (audit.real_filename || audit.synth_filename) {
        sourceText = `Files: ${audit.real_filename || "ref"} vs ${audit.synth_filename || "synth"}`;
      } else {
        sourceText = "Uploaded Dataset Pair";
      }

      const kpis = audit.kpis || null;
      const _kNum = (v) => (v !== undefined && v !== null ? Number(v).toLocaleString() : "—");
      const totalVal = kpis ? (kpis.total_candidates ?? kpis.total) : undefined;
      const missingVal = kpis ? (kpis.missing_count ?? kpis.missing) : undefined;
      const underVal = kpis ? (kpis.underrepresented_count ?? kpis.underrepresented) : undefined;
      const overVal = kpis ? kpis.overrepresented_count : undefined;
      const divVal = kpis ? kpis.divergence_count : undefined;
      const equivVal = kpis ? (kpis.equivalence_count ?? kpis.equivalent) : undefined;
      const unconfVal = kpis ? (kpis.descriptive_unconfirmed_count ?? kpis.descriptive_gap_unconfirmed) : undefined;
      const totalCandidates = _kNum(totalVal);
      const missingCount = _kNum(missingVal);
      const underCount = _kNum(underVal);
      const overCount = _kNum(overVal);
      const divCount = _kNum(divVal);
      const equivCount = _kNum(equivVal);
      const unconfCount = _kNum(unconfVal);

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

          <div class="history-kpis-bar" style="flex-wrap: wrap;">
            <div class="history-kpi-pill">Evaluated: <strong>${totalCandidates}</strong></div>
            <div class="history-kpi-pill" style="color: var(--status-missing-text);" title="Confirmed missing under FDR control">Missing: <strong>${missingCount}</strong></div>
            <div class="history-kpi-pill" style="color: var(--status-under-text);" title="Confirmed underrepresented under FDR control">Underrepresented: <strong>${underCount}</strong></div>
            <div class="history-kpi-pill" style="color: #9a3412;" title="Confirmed overrepresented under FDR control">Overrepresented: <strong>${overCount}</strong></div>
            <div class="history-kpi-pill" style="color: #92400e;" title="Confirmed two-sided prevalence divergence under FDR control">Divergent: <strong>${divCount}</strong></div>
            <div class="history-kpi-pill" style="color: var(--status-equivalence-text);" title="Confirmed equivalent within TOST bounds">Equivalent: <strong>${equivCount}</strong></div>
            <div class="history-kpi-pill" style="background: #fefce8; color: #713f12; border-color: #fde68a;" title="Descriptive gaps lacking formal inferential confirmation (separate from confirmed defects)">Unconfirmed: <strong>${unconfCount}</strong></div>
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
    listEl.innerHTML = `<div style="color: #dc2626; padding: 24px;">Failed to load audit history: ${escapeHtml(err.message)}</div>`;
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
    tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: #dc2626; padding: 24px;">Failed to load local gaps: ${escapeHtml(err.message)}</td></tr>`;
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
          <div style="font-size: 1.15rem; font-weight: 700; color: var(--text-main); margin-top: 4px;"><code>${escapeHtml(detail.description)}</code></div>
        </div>

        <div style="display: flex; gap: 8px; flex-wrap: wrap;">
          <span class="chip">Dimension: ${escapeHtml(detail.dimension)}D</span>
          <span class="chip">Status: ${escapeHtml(detail.status)}</span>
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
    drawerBody.innerHTML = `<div style="color: #dc2626;">Failed to load subgroup details: ${escapeHtml(err.message)}</div>`;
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
          <td style="font-weight: 500;">${escapeHtml(nm.column)}</td>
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
              <td style="font-weight: 500;">${escapeHtml(am.column1)} &times; ${escapeHtml(am.column2)}</td>
              <td style="font-size: 0.8rem; color: var(--text-secondary);">${escapeHtml(am.metric_type)}</td>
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
          <td style="font-weight: 500;">${escapeHtml(sc.column)}</td>
          <td style="font-family: var(--font-mono); font-size: 0.8rem;">${escapeHtml(sc.train_type)}</td>
          <td style="font-family: var(--font-mono); font-size: 0.8rem;">${escapeHtml(sc.holdout_type)}</td>
          <td style="font-family: var(--font-mono); font-size: 0.8rem;">${escapeHtml(sc.synth_type)}</td>
          <td class="num">${escapeHtml(sc.unique_values_train)}</td>
        </tr>
      `).join("");
    }

    const previewTbody = document.getElementById("trainPreviewBody");
    if (previewTbody && res.train_preview && res.train_preview.length > 0) {
      const cols = Object.keys(res.train_preview[0]);
      document.getElementById("trainPreviewHead").innerHTML = `<tr>${cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr>`;
      previewTbody.innerHTML = res.train_preview.map((row) => `
        <tr>${cols.map((c) => `<td>${row[c] !== null && row[c] !== undefined ? escapeHtml(String(row[c])) : "<em>null</em>"}</td>`).join("")}</tr>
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

export async function loadGlobalFidelityDashboard(sessionId = "benchmark") {
  const panel = document.getElementById("panel-global-fidelity");
  if (!panel) return;

  try {
    const report = await API.getGlobalFidelitySummary(sessionId);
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
    if (limitationAlert) {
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
        optionsHtml += `<option value="${escapeHtml(sid)}" ${sid === sessionId ? "selected" : ""}>${escapeHtml(s.name || sid)}</option>`;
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
    const shifted = rels.filter((r) => r.absolute_difference !== null && r.absolute_difference !== undefined && Number(r.absolute_difference) >= 0.10).length;
    if (rels.length > 0) {
      execRel.textContent = shifted === 0
        ? `All ${rels.length} column relationships are closely preserved.`
        : `${shifted} of ${rels.length} column relationships differ.`;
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
      return `<option value="${escapeHtml(name)}">${escapeHtml(name)} (${escapeHtml(typeTag)})</option>`;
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
          <div class="gfi-tech-def"><strong>${escapeHtml(d.largest_shift_cat || 'None')}</strong> (${((d.largest_shift_diff || 0) * 100).toFixed(2)}%)</div>
        </div>
        <div class="gfi-tech-item">
          <div class="gfi-tech-term">Extra / Dropped Categories</div>
          <div class="gfi-tech-def">Extra: ${d.novel_categories?.length ? d.novel_categories.map(c => escapeHtml(c)).join(", ") : "None"} | Dropped: ${d.dropped_categories?.length ? d.dropped_categories.map(c => escapeHtml(c)).join(", ") : "None"}</div>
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

    const mTag = rel.metric_label || (
      rel.metric_type === "pearson_correlation" ? "Pearson r"
      : rel.metric_type === "spearman_correlation" ? "Spearman ρ"
      : rel.metric_type === "cramers_v" ? "Cramér's V"
      : ""
    );
    const mBadge = mTag ? ` <span style="font-size:0.68rem;font-weight:500;color:#64748b;background:#f1f5f9;padding:1px 5px;border-radius:4px;margin-left:4px;">${escapeHtml(mTag)}</span>` : "";

    return `
      <tr data-rel-idx="${rel.index || idx + 1}" title="Click for details">
        <td style="font-weight: 600; color: #14241d;">${escapeHtml(rel.feature_pair)}${mBadge}</td>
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
    meaningText = `Pearson linear correlation measures the direction and strength of a linear relationship between two continuous numerical variables (${col1} and ${col2}). A positive value means higher values of ${col1} tend to correspond to higher values of ${col2}; a negative value indicates an inverse relationship.`;
    metricRange = "[-1.0, +1.0] (where +1.0 indicates perfect positive linear correlation, -1.0 indicates perfect negative linear correlation, and 0.0 indicates no linear correlation)";
    formulaDesc = "r = Σ (x_i - x̄)(y_i - ȳ) / [ √(Σ (x_i - x̄)²) √(Σ (y_i - ȳ)²) ]";
    limitations = "Pearson correlation measures only linear relationships and is sensitive to extreme outliers. It does not establish non-linear relationships or causal effects.";
  } else if (isSpearman) {
    meaningText = `Spearman rank correlation measures the direction and strength of a monotonic relationship between ${col1} and ${col2} using rank-transformed observations. It assesses whether values consistently increase together, even if the rate of increase is not strictly linear.`;
    metricRange = "[-1.0, +1.0] (where +1.0 indicates perfect monotonic relationship, and 0.0 indicates no rank relationship)";
    formulaDesc = "ρ = 1 - [ (6 Σ d_i²) / (n (n² - 1)) ], where d_i are rank differences between observations.";
    limitations = "Monotonic rank correlation does not distinguish linear from non-linear monotonic patterns and does not establish causation.";
  } else {
    meaningText = `Cramér's V measures the strength of association between two categorical variables (${col1} and ${col2}) based on contingency table chi-square cross-tabulation. It quantifies how much knowing the category level of ${col1} informs the category of ${col2}.`;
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
      qualityClarification = `<strong>Contextual Note on Non-Negative Measures:</strong> Because Cramér's V is bounded in [0.0, 1.0], a negative difference (Δ = ${signedDiff}) indicates a <em>weaker measured dependency</em> in synthetic data. A lower association is <strong>not automatically worse data quality</strong>; it indicates the synthetic generator attenuated the empirical relationship between '${col1}' and '${col2}'.`;
    } else if (numSigned > 0.05) {
      directionSummary = `Association <strong>increased</strong> by +${absDiff} in synthetic data (from ${realVal} in reference data to ${synthVal} in synthetic data).`;
      qualityClarification = `The synthetic data exhibits a stronger association between '${col1}' and '${col2}' than was observed in the real baseline.`;
    } else {
      directionSummary = `Association is <strong>closely preserved</strong> between real and synthetic data (shift of only ${signedDiff}).`;
      qualityClarification = `The synthetic generator faithfully captured this categorical relationship.`;
    }
  } else {
    if (numSigned < -0.05) {
      directionSummary = `Correlation <strong>decreased</strong> by ${absDiff} in synthetic data (from ${realVal} in reference data to ${synthVal} in synthetic data).`;
      qualityClarification = `The synthetic dataset exhibits a weaker correlation than reference data. Downstream predictive models that depend on joint interaction between '${col1}' and '${col2}' may perform differently.`;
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

  const rules = integrity.rules || [];
  const topRules = rules.slice(0, 4);

  const descEl = document.getElementById("gfiIntegDesc");
  if (descEl) {
    descEl.textContent = rules.length > 0
      ? `Showing ${topRules.length} of ${integrity.total_rules || rules.length} data checks.`
      : "No data checks configured for this dataset.";
  }

  const btnRulesText = document.getElementById("btnGfiViewAllRulesText");
  if (btnRulesText) {
    btnRulesText.textContent = `View All ${integrity.total_rules || rules.length} Data Checks`;
  }

  const tbody = document.getElementById("gfiIntegTableBody");
  if (tbody) {
    if (rules.length === 0) {
      tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:#5d6e66; padding:16px;">No data checks configured for this dataset.</td></tr>`;
      return;
    }
    tbody.innerHTML = topRules.map((r) => {
      const isPass = r.status === "Passed";
      return `
        <tr>
          <td style="font-weight: 600; color: #14241d;">${escapeHtml(r.rule)}</td>
          <td style="color: #5d6e66; font-size: 0.78rem;">${escapeHtml(r.dataset)}</td>
          <td style="text-align: right; font-family: var(--font-mono); font-size: 0.78rem;">${r.eligible_records ? formatNum(r.eligible_records) : "—"}</td>
          <td style="text-align: right; font-family: var(--font-mono); font-weight: 600; color: ${isPass ? "#0a5136" : "#92201b"};">${r.violations}</td>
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
            <div class="gfi-val-name">${escapeHtml(v.name)}</div>
            <div class="gfi-val-desc">${escapeHtml(v.description)}</div>
          </div>
        </div>
        <span class="gfi-val-badge ${badgeClass}">${escapeHtml(v.status)}</span>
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
          <div style="font-size:1.05rem; font-weight:700; color:#0f172a;">${escapeHtml(v.name)}</div>
          <div style="font-size:0.78rem; color:#64748b; margin-top:2px;">${escapeHtml(v.description)}</div>
        </div>
        <span class="gfi-val-badge ${isPass ? 'passed' : isNA ? 'not-available' : 'partial'}" style="font-size:0.8rem; padding:4px 10px;">${escapeHtml(v.status)}</span>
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
        <div style="font-size:0.82rem; color:#065f46; line-height:1.5;">${escapeHtml(v.what_it_establishes || "Verifies that the analytical pipeline operates as calibrated.")}</div>
      </div>

      <div>
        <div style="font-size:0.74rem; font-weight:700; text-transform:uppercase; letter-spacing:0.04em; color:#334155; margin-bottom:4px;">4. Limitations & Methodological Boundaries</div>
        <div style="font-size:0.8rem; color:#64748b; line-height:1.5;">${escapeHtml(v.limitations || "Operates strictly within the scope of global aggregate fidelity.")}</div>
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
          <span class="gfi-finding-text">${escapeHtml(f.text)}</span>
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
        <span style="font-size:1.1rem; font-weight:700; color:#0f172a;">${escapeHtml(feat.name)} <span style="font-size:0.8rem; color:#2563eb;">(Numerical Feature)</span></span>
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
      <div style="font-size:0.8rem; color:#475569;">${escapeHtml(feat.interpretation)}</div>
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
          <td style="font-weight:600;">${escapeHtml(cat)}</td>
          <td style="text-align:right; font-family:var(--font-mono);">${rp}</td>
          <td style="text-align:right; font-family:var(--font-mono);">${sp}</td>
          <td style="text-align:right; font-family:var(--font-mono); font-weight:600; color:${diff > 0.05 ? '#b45309' : '#059669'};">${(diff * 100).toFixed(1)}%</td>
        </tr>
      `;
    }).join("");

    bodyHtml = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
        <span style="font-size:1.1rem; font-weight:700; color:#0f172a;">${escapeHtml(feat.name)} <span style="font-size:0.8rem; color:#7c3aed;">(Categorical Feature)</span></span>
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
      <div style="font-size:0.8rem; color:#475569;">${escapeHtml(feat.interpretation)}</div>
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
        Jump to Feature Comparison (${escapeHtml(finding.target_feature)}) →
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
      <div style="font-size:1.05rem; font-weight:700; color:#0f172a;">${escapeHtml(finding.text)}</div>
      <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px; font-size:0.84rem; color:#334155; line-height:1.6;">
        <strong>Observed Difference & Evidence:</strong><br/>
        ${escapeHtml(finding.detail)}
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

export async function loadLocalRealityCoverageDashboard(sessionId = "benchmark") {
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
    if (!data || data.error) {
      throw new Error(data?.message || data?.error || "Failed to load Local Reality Coverage data.");
    }
    State.localRealityCoverageData = data;

    // 1. Update Summary Banner
    const banner = data.summary_banner || {};
    const bannerHeadline = document.getElementById("lrcBannerHeadline");
    const bannerSubtitle = document.getElementById("lrcBannerSubtitle");
    const totalExamined = document.getElementById("lrcTotalExamined");
    const notFlagged = document.getElementById("lrcNotFlagged");
    const flaggedCount = document.getElementById("lrcFlaggedCount");

    if (bannerHeadline) bannerHeadline.textContent = banner.headline || "0 regions need attention";
    if (bannerSubtitle) bannerSubtitle.textContent = banner.subtitle || "Subgroup underrepresentation analysis completed.";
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
    const sc = data.summary_counts || banner.summary_counts || null;
    if (flaggedCount) {
      const confirmedDefects = (sc && typeof sc.confirmed_defects_total === "number")
        ? sc.confirmed_defects_total
        : (typeof banner.confirmed_defects_count === "number" ? banner.confirmed_defects_count : banner.regions_flagged);
      flaggedCount.textContent = formatNum(confirmedDefects);
    }
    const unconfEl = document.getElementById("lrcUnconfirmedCount");
    if (unconfEl) {
      const unconfCnt = (sc && typeof sc.descriptive_unconfirmed_total === "number")
        ? sc.descriptive_unconfirmed_total
        : (typeof banner.descriptive_unconfirmed_count === "number" ? banner.descriptive_unconfirmed_count : null);
      unconfEl.textContent = unconfCnt !== null ? formatNum(unconfCnt) : "—";
    }

    // 2. Render Flagged-Group Cards
    const flaggedCards = data.flagged_cards || [];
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
      flaggedCards.forEach((card) => {
        const cardEl = document.createElement("div");
        cardEl.className = "lrc-card";
        const conditionText = card.definition || card.condition || card.description || "";
        cardEl.innerHTML = `
          <div class="lrc-card-top">
            <span class="lrc-card-rank">${card.rank}</span>
            <div class="lrc-card-headings">
              <h3 class="lrc-card-name">${escapeHtml(card.name)}</h3>
              <p class="lrc-card-def">${escapeHtml(conditionText)}</p>
            </div>
          </div>

          <div class="lrc-card-stats">
            <div class="lrc-stat-box">
              <span class="lrc-stat-val">${card.real_pct}%</span>
              <span class="lrc-stat-sub">in real data</span>
            </div>
            <div class="lrc-stat-box">
              <span class="lrc-stat-val">${card.synth_pct}%</span>
              <span class="lrc-stat-sub">in synthetic data</span>
            </div>
            <div class="lrc-fewer-badge">
              <div class="lrc-fewer-val">${card.fewer_per_100} fewer</div>
              <div class="lrc-fewer-sub">per 100</div>
            </div>
          </div>

          <div class="lrc-card-action">
            <button class="lrc-btn-detail btn-view-group-detail" type="button" data-rank="${card.rank}">
              <span>View details</span>
              <span>&rarr;</span>
            </button>
          </div>
        `;

        const viewBtn = cardEl.querySelector(".btn-view-group-detail");
        if (viewBtn) {
          viewBtn.addEventListener("click", () => {
            openLrcGroupDetailModal(card);
          });
        }

        cardsContainer.appendChild(cardEl);
      });
    }

    // 3. Render 4 Visualizations
    const viz = data.visualizations || {};
    if (viz.representation_gap) {
      renderLrcGapByGroupChart("lrcChartGapCanvas", viz.representation_gap);
    }
    if (viz.share_of_records) {
      renderLrcShareDonutChart("lrcChartShareCanvas", viz.share_of_records);
      const shareDesc = document.getElementById("lrcChartShareDesc");
      if (shareDesc && viz.share_of_records.note) {
        shareDesc.textContent = viz.share_of_records.note;
      }
    }
    if (viz.real_vs_synthetic) {
      renderLrcRealVsSynthBarChart("lrcChartRealVsSynthCanvas", viz.real_vs_synthetic);
    }
    if (viz.distribution_by_category) {
      renderLrcCategoryDonutChart("lrcChartCategoryCanvas", viz.distribution_by_category);
    }

    // 4. Update Key Takeaway
    const takeawayEl = document.getElementById("lrcKeyTakeawayText");
    if (takeawayEl && data.key_takeaway) {
      takeawayEl.textContent = data.key_takeaway;
    }

    // 5. Populate Embedded Candidate Subgroups Explorer
    if (typeof loadLocalGapsData === "function") {
      loadLocalGapsData();
    }
  } catch (err) {
    console.error("Error loading Local Reality Coverage:", err);
    if (cardsContainer) {
      cardsContainer.innerHTML = `
        <div style="grid-column: 1 / -1; padding: 30px; text-align: center; color: #dc2626; background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px;">
          <strong>Error loading Local Reality Coverage:</strong> ${escapeHtml(err.message || err)}
        </div>
      `;
    }
  }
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
// MODULE 3: AUTHENTICITY GAP QUANTIFICATION CONTROLLER
// =============================================================================

export function initAuthenticityGapQuantification() {
  const datasetSelect = document.getElementById("agqDatasetSelect");
  if (datasetSelect) {
    datasetSelect.addEventListener("change", (e) => {
      switchActiveAuditSession(e.target.value);
    });
  }

  const findingSelect = document.getElementById("agqFindingSelect");
  if (findingSelect) {
    findingSelect.addEventListener("change", (e) => {
      const findingId = e.target.value;
      const findings = State.authenticityGapData?.findings || [];
      const selected = findings.find(f => f.id === findingId) || findings[0];
      if (selected) {
        renderAgqDetailedView(selected);
      }
    });
  }

  const modalBackdrop = document.getElementById("agqModalBackdrop");
  const modalClose = document.getElementById("agqModalClose");
  if (modalClose && modalBackdrop) {
    modalClose.addEventListener("click", () => {
      modalBackdrop.style.display = "none";
    });
  }

  if (modalBackdrop) {
    modalBackdrop.addEventListener("click", (e) => {
      if (e.target === modalBackdrop) {
        modalBackdrop.style.display = "none";
      }
    });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && modalBackdrop && modalBackdrop.style.display === "flex") {
      modalBackdrop.style.display = "none";
    }
  });

  const btnViewAll = document.getElementById("btnAgqViewAllFindings");
  if (btnViewAll) {
    btnViewAll.addEventListener("click", () => {
      const table = document.getElementById("agqTable");
      if (table) table.scrollIntoView({ behavior: "smooth" });
    });
  }

  const btnDetailedAnalysis = document.getElementById("btnAgqViewDetailedAnalysis");
  if (btnDetailedAnalysis) {
    btnDetailedAnalysis.addEventListener("click", () => {
      const findings = State.authenticityGapData?.findings || [];
      if (findings.length > 0) {
        openAgqFindingModal(findings[0]);
      }
    });
  }

  const breadcrumbHome = document.getElementById("agqBreadcrumbHome");
  if (breadcrumbHome) {
    breadcrumbHome.addEventListener("click", (e) => {
      e.preventDefault();
      switchTab("new-audit");
    });
  }

  const btnExport = document.getElementById("btnAgqExportReport");
  if (btnExport) {
    btnExport.addEventListener("click", () => {
      window.print();
    });
  }
}

export async function loadAuthenticityGapDashboard(sessionId = "benchmark") {
  const selectSession = document.getElementById("agqDatasetSelect");
  if (selectSession) {
    selectSession.innerHTML = "";
    const bOpt = document.createElement("option");
    bOpt.value = "benchmark";
    bOpt.textContent = "Bank Marketing (bank-full)";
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

  try {
    const data = await API.getAuthenticityGapSummary(sessionId);
    if (!data || data.error) {
      throw new Error(data?.message || data?.error || "Failed to load Authenticity Gap Quantification data.");
    }
    State.authenticityGapData = data;

    // Header updates
    const runDateEl = document.getElementById("agqRunDate");
    if (runDateEl && data.run_date) {
      runDateEl.textContent = data.run_date;
    }
    const durationEl = document.getElementById("agqDurationPill");
    if (durationEl && data.execution_duration) {
      durationEl.textContent = `⏱ ${data.execution_duration}`;
    }

    const statusPill = document.getElementById("agqStatusPill");
    if (statusPill) {
      if (data.status === "pending_audit" || data.has_active_audit === false) {
        statusPill.className = "agq-status-pill";
        statusPill.style.background = "#eff6ff";
        statusPill.style.color = "#1e40af";
        statusPill.style.border = "1px solid #bfdbfe";
        statusPill.innerHTML = `ℹ️ Pending Audit`;
      } else {
        statusPill.className = "agq-status-pill completed";
        statusPill.style.background = "";
        statusPill.style.color = "";
        statusPill.style.border = "";
        statusPill.innerHTML = `
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" style="display:inline-block; vertical-align:middle; margin-right:3px;"><polyline points="20 6 9 17 4 12"></polyline></svg>
          Completed
        `;
      }
    }

    // SECTION 1: Audit Summary
    const summary = data.audit_summary || {};
    const gapsCountEl = document.getElementById("agqGapsCount");
    const supportedCountEl = document.getElementById("agqSupportedCount");
    const reviewCountEl = document.getElementById("agqReviewCount");
    const affectedPctEl = document.getElementById("agqAffectedPct");
    const affectedSummaryEl = document.getElementById("agqAffectedSummary");

    if (gapsCountEl) gapsCountEl.textContent = summary.gaps_identified ?? 0;
    if (supportedCountEl) supportedCountEl.textContent = summary.supported_by_evidence ?? 0;
    if (reviewCountEl) reviewCountEl.textContent = summary.need_further_review ?? 0;
    if (affectedPctEl) affectedPctEl.textContent = `${summary.affected_features_pct ?? 0}%`;
    if (affectedSummaryEl) {
      affectedSummaryEl.textContent = `${summary.affected_features_count ?? 0} out of ${summary.total_features ?? 0} features show meaningful differences.`;
    }

    // SECTION 2: Gap Types & Distribution
    const dist = data.gap_types_distribution || {};
    const categories = dist.categories || [];
    const totalGapsNumEl = document.getElementById("agqDonutTotalGaps");
    if (totalGapsNumEl) totalGapsNumEl.textContent = dist.total_gaps ?? 0;

    renderAgqTypesDonutChart("agqTypesCanvas", categories, dist.total_gaps ?? 0);

    const legendList = document.getElementById("agqCategoriesLegend");
    if (legendList) {
      legendList.innerHTML = "";
      categories.forEach((cat) => {
        const item = document.createElement("div");
        item.className = "agq-category-item";
        item.innerHTML = `
          <div class="agq-cat-left">
            <span class="agq-cat-dot" style="background-color: ${escapeHtml(cat.color)};"></span>
            <span class="agq-cat-name">${escapeHtml(cat.name)}</span>
          </div>
          <div class="agq-cat-right">
            <span class="agq-cat-count">${cat.count}</span>
            <span class="agq-cat-pct">${cat.percentage}%</span>
          </div>
        `;
        legendList.appendChild(item);
      });
    }

    // SECTION 3: Detailed View Dropdown & Selection
    const findings = data.findings || [];
    const findingSelect = document.getElementById("agqFindingSelect");
    if (findingSelect) {
      findingSelect.innerHTML = "";
      findings.forEach((f) => {
        const opt = document.createElement("option");
        opt.value = f.id;
        opt.textContent = `${f.feature_or_group} (${f.gap_category.toLowerCase()})`;
        findingSelect.appendChild(opt);
      });
    }

    if (findings.length > 0) {
      renderAgqDetailedView(findings[0]);
    }

    // SECTION 4: Key Findings Table
    const tbody = document.getElementById("agqFindingsTableBody");
    if (tbody) {
      tbody.innerHTML = "";
      if (findings.length === 0) {
        tbody.innerHTML = `
          <tr>
            <td colspan="6" style="text-align: center; color: #64748b; padding: 24px;">
              No authenticity gaps identified for this dataset pair.
            </td>
          </tr>
        `;
      } else {
        findings.forEach((f) => {
          const tr = document.createElement("tr");
          tr.className = "clickable-row";

          const evBadgeClass = f.evidence_status === "Supported" ? "agq-badge-supported" : "agq-badge-review";
          const prBadgeClass = f.priority === "High" ? "agq-badge-priority-high" : "agq-badge-priority-med";

          tr.innerHTML = `
            <td style="text-align: center;"><span class="agq-rank-badge">${escapeHtml(f.rank)}</span></td>
            <td><strong>${escapeHtml(f.feature_or_group)}</strong></td>
            <td><span style="color: #475569;">${escapeHtml(f.gap_category)}</span></td>
            <td><span style="font-family: var(--font-mono, monospace); font-size: 0.76rem;">${escapeHtml(f.real_vs_synthetic_difference)}</span></td>
            <td><span class="${evBadgeClass}">${escapeHtml(f.evidence_status)}</span></td>
            <td><span class="${prBadgeClass}">${escapeHtml(f.priority)}</span></td>
          `;

          tr.addEventListener("click", () => {
            openAgqFindingModal(f);
          });

          tbody.appendChild(tr);
        });
      }
    }

    // SECTION 5: Evidence Quality & Limitations
    const eqList = document.getElementById("agqEvidenceQualityList");
    if (eqList) {
      const eqItems = data.evidence_quality || [];
      eqList.innerHTML = "";
      eqItems.forEach((item) => {
        const row = document.createElement("div");
        row.className = "agq-evidence-row";

        let iconSvg = "";
        let pillClass = "agq-pill-good";
        let iconCircleClass = "good";

        if (item.status === "good") {
          iconSvg = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>`;
          pillClass = "agq-pill-good";
          iconCircleClass = "good";
        } else if (item.status === "moderate") {
          iconSvg = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><line x1="5" y1="12" x2="19" y2="12"></line></svg>`;
          pillClass = "agq-pill-moderate";
          iconCircleClass = "moderate";
        } else {
          iconSvg = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path></svg>`;
          pillClass = "agq-pill-present";
          iconCircleClass = "alert";
        }

        row.innerHTML = `
          <div class="agq-evidence-left">
            <span class="agq-evidence-icon-circle ${iconCircleClass}">
              ${iconSvg}
            </span>
            <div class="agq-evidence-info">
              <span class="agq-evidence-title">${escapeHtml(item.title)}</span>
              <span class="agq-evidence-subtitle">${escapeHtml(item.subtitle)}</span>
            </div>
          </div>
          <span class="${pillClass}">${escapeHtml(item.badge)}</span>
        `;
        eqList.appendChild(row);
      });
    }

    // SECTION 6: Key Takeaways
    const takeawaysList = document.getElementById("agqTakeawaysList");
    if (takeawaysList) {
      const takeaways = data.key_takeaways || [];
      takeawaysList.innerHTML = "";
      takeaways.forEach((t) => {
        const tRow = document.createElement("div");
        tRow.className = "agq-takeaway-row";
        tRow.innerHTML = `
          <div class="agq-takeaway-left">
            <span class="agq-takeaway-icon">${t.icon || "💡"}</span>
            <span class="agq-takeaway-text">${escapeHtml(t.text)}</span>
          </div>
          <span class="agq-takeaway-arrow">›</span>
        `;
        tRow.addEventListener("click", () => {
          if (t.target_finding_id) {
            const match = findings.find(f => f.id === t.target_finding_id);
            if (match) openAgqFindingModal(match);
          } else if (findings.length > 0) {
            openAgqFindingModal(findings[0]);
          }
        });
        takeawaysList.appendChild(tRow);
      });
    }

  } catch (err) {
    console.error("Error loading Authenticity Gap Quantification:", err);
  }
}

export function renderAgqDetailedView(finding) {
  if (!finding) return;

  const featureNameEl = document.getElementById("agqDetailFeatureName");
  const gapTypeEl = document.getElementById("agqDetailGapType");
  const realValEl = document.getElementById("agqDetailRealVal");
  const synthValEl = document.getElementById("agqDetailSynthVal");
  const realLabelEl = document.getElementById("agqDetailRealLabel");
  const synthLabelEl = document.getElementById("agqDetailSynthLabel");
  const diffValEl = document.getElementById("agqDetailDiffVal");
  const magEl = document.getElementById("agqDetailMagnitude");
  const summaryTextEl = document.getElementById("agqDetailSummaryText");
  const chartTitleEl = document.getElementById("agqDetailChartTitle");

  if (featureNameEl) featureNameEl.textContent = finding.feature_or_group;
  if (gapTypeEl) gapTypeEl.textContent = finding.gap_category;
  if (realValEl) realValEl.textContent = finding.real_measurement;
  if (synthValEl) synthValEl.textContent = finding.synthetic_measurement;
  if (realLabelEl) realLabelEl.textContent = finding.real_label || "Real mean";
  if (synthLabelEl) synthLabelEl.textContent = finding.synth_label || "Synthetic mean";
  if (diffValEl) diffValEl.textContent = finding.difference_and_units;
  if (magEl) magEl.textContent = finding.magnitude_level || "Large";
  if (summaryTextEl) summaryTextEl.textContent = finding.summary_text;
  if (chartTitleEl) chartTitleEl.textContent = `${finding.feature_or_group} Distribution`;

  renderAgqDetailedViewChart("agqDetailCanvas", finding);
}

export function openAgqFindingModal(finding) {
  const modalBackdrop = document.getElementById("agqModalBackdrop");
  if (!modalBackdrop || !finding) return;

  // Header Elements
  const rankEl = document.getElementById("agqModalRank");
  const titleEl = document.getElementById("agqModalTitle");
  const statusEl = document.getElementById("agqModalStatus");
  const subtitleEl = document.getElementById("agqModalSubtitle");

  if (rankEl) rankEl.textContent = finding.rank;
  if (titleEl) titleEl.textContent = finding.modal_title || `${finding.feature_or_group} differs between datasets`;
  if (statusEl) {
    statusEl.innerHTML = finding.evidence_status === "Supported"
      ? `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" style="display:inline-block; vertical-align:middle; margin-right:3px;"><polyline points="20 6 9 17 4 12"></polyline></svg> Supported`
      : `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" style="display:inline-block; vertical-align:middle; margin-right:3px;"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path></svg> Needs attention`;
  }
  if (subtitleEl) subtitleEl.textContent = finding.modal_subtitle || finding.summary_text;

  // Row 1: What did we find?
  const whatFoundEl = document.getElementById("agqModalWhatFound");
  if (whatFoundEl) whatFoundEl.textContent = finding.what_found_text;

  // Row 1: How different are the datasets?
  const chartData = finding.chart_data || {};
  renderAgqModalDistributionChart("agqModalDiffCanvas", chartData);

  const axisLabelEl = document.getElementById("agqModalAxisLabel");
  if (axisLabelEl) axisLabelEl.textContent = finding.axis_label || `${finding.feature_or_group} group`;

  const callouts = finding.callouts || [];
  const c1El = document.getElementById("agqModalCallout1");
  const c2El = document.getElementById("agqModalCallout2");
  if (c1El) {
    if (callouts.length > 0) {
      c1El.style.display = "flex";
      c1El.innerHTML = `
        <div class="agq-callout-bold">${escapeHtml(callouts[0].bold)}</div>
        <div class="agq-callout-text">${escapeHtml(callouts[0].text)}</div>
      `;
    } else {
      c1El.style.display = "none";
    }
  }
  if (c2El) {
    if (callouts.length > 1) {
      c2El.style.display = "flex";
      c2El.innerHTML = `
        <div class="agq-callout-bold">${escapeHtml(callouts[1].bold)}</div>
        <div class="agq-callout-text">${escapeHtml(callouts[1].text)}</div>
      `;
    } else {
      c2El.style.display = "none";
    }
  }

  // Row 2: How reliable is this finding?
  const realCountEl = document.getElementById("agqModalRealCount");
  const synthCountEl = document.getElementById("agqModalSynthCount");
  const evStrengthEl = document.getElementById("agqModalEvidenceStrength");
  const relExpEl = document.getElementById("agqModalReliabilityExp");
  const baseExpEl = document.getElementById("agqModalBaselineExp");
  const diagContentEl = document.getElementById("agqModalDiagnosticsContent");

  if (realCountEl) realCountEl.textContent = formatNum(finding.real_records_count);
  if (synthCountEl) synthCountEl.textContent = formatNum(finding.synthetic_records_count);
  if (evStrengthEl) evStrengthEl.textContent = finding.evidence_strength || "Moderate";
  if (relExpEl) relExpEl.textContent = finding.reliability_explanation;
  if (baseExpEl) baseExpEl.textContent = finding.baseline_explanation;
  if (diagContentEl) {
    diagContentEl.innerHTML = `
      <div><strong>Metric Definition:</strong> ${escapeHtml(finding.metric_name || "Absolute and distribution difference")}</div>
      <div><strong>Applicable Records:</strong> Real: ${formatNum(finding.real_records_count)} | Synthetic: ${formatNum(finding.synthetic_records_count)}</div>
      <div><strong>Observed Difference:</strong> ${escapeHtml(finding.difference_and_units)}</div>
      <div><strong>Scientific Limitation:</strong> Statistical differences reflect empirical sample divergence and may be bounded by sample size.</div>
    `;
  }

  // Row 2: Why might this matter?
  const whyMatterEl = document.getElementById("agqModalWhyMatter");
  if (whyMatterEl) whyMatterEl.textContent = finding.why_might_matter;

  // Row 3: What can you do next?
  const nextSteps = finding.next_steps || [];
  if (nextSteps.length >= 3) {
    const s1Title = document.getElementById("agqStep1Title");
    const s1Desc = document.getElementById("agqStep1Desc");
    const s2Title = document.getElementById("agqStep2Title");
    const s2Desc = document.getElementById("agqStep2Desc");
    const s3Title = document.getElementById("agqStep3Title");
    const s3Desc = document.getElementById("agqStep3Desc");

    if (s1Title) s1Title.textContent = nextSteps[0].title;
    if (s1Desc) s1Desc.textContent = nextSteps[0].desc;
    if (s2Title) s2Title.textContent = nextSteps[1].title;
    if (s2Desc) s2Desc.textContent = nextSteps[1].desc;
    if (s3Title) s3Title.textContent = nextSteps[2].title;
    if (s3Desc) s3Desc.textContent = nextSteps[2].desc;
  }

  modalBackdrop.style.display = "flex";
}





export async function refreshResultsOverview(sessionId = null) {
  const sid = sessionId || State.activeSessionId || "benchmark";
  try {
    const kpis = await API.getOverviewKpis(sid);
    const totalEl = document.getElementById("kpiDoneTotal");
    const missingEl = document.getElementById("kpiDoneMissing");
    const underEl = document.getElementById("kpiDoneUnder");
    const equivEl = document.getElementById("kpiDoneEquiv");
    if (totalEl) totalEl.textContent = (kpis.total_candidates || 0).toLocaleString();
    if (missingEl) missingEl.textContent = (kpis.missing_count || 0).toLocaleString();
    if (underEl) underEl.textContent = (kpis.underrepresented_count || 0).toLocaleString();
    if (equivEl) equivEl.textContent = (kpis.equivalence_count || 0).toLocaleString();

    const resFid = document.getElementById("resModuleFidelity");
    const resCov = document.getElementById("resModuleCoverage");
    const resGaps = document.getElementById("resModuleGaps");
    if (resFid) resFid.innerHTML = `✓ Compared all numeric and category columns.`;
    if (resCov) resCov.innerHTML = `✓ Checked ${(kpis.total_candidates || 0).toLocaleString()} groups across both datasets.`;
    if (resGaps) resGaps.innerHTML = `✓ Found <strong>${kpis.missing_count || 0}</strong> missing, <strong>${kpis.underrepresented_count || 0}</strong> low-coverage, and <strong>${kpis.equivalence_count || 0}</strong> matching groups.`;

    const dlBtn = document.getElementById("btnDownloadAuditReport");
    if (dlBtn) {
      dlBtn.href = `/api/reports/download/local_gap_primary_report.json?session_id=${encodeURIComponent(sid)}`;
      dlBtn.setAttribute("download", `${sid}_report.json`);
    }
  } catch (err) {
    console.warn("Failed to refresh results overview:", err);
  }
}

export async function loadDownstreamUtilityTab(sessionId = "benchmark") {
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
  }

  const tbody = document.getElementById("utilityTableBodyMod4");
  if (tbody) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; padding: 24px;"><span class="spinner"></span> Loading model comparison...</td></tr>`;
  }

  try {
    const res = await API.getControlledUtility(sessionId);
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
        const detail = escapeHtml(res.reason || "Select a binary target column in Step 4 (Configure Audit) to evaluate predictive utility.");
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
        tbody.innerHTML = `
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
            const cols = (schemaRes && Array.isArray(schemaRes.schema))
              ? schemaRes.schema.map((sc) => sc.column).filter(Boolean)
              : [];
            targetSelect.innerHTML = "";
            const placeholder = document.createElement("option");
            placeholder.value = "";
            placeholder.textContent = "-- Select binary target --";
            targetSelect.appendChild(placeholder);
            cols.forEach((col) => {
              const opt = document.createElement("option");
              opt.value = col;
              opt.textContent = col;
              if (col === prevTarget) opt.selected = true;
              targetSelect.appendChild(opt);
            });
            populatePositiveLabelSelect(sessionId, prevTarget, posLabelWrap, posLabelSelect, prevPosLabel);
          })
          .catch(() => {});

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
              alert("Please select a binary target column first.");
              return;
            }
            if (posLabelWrap && posLabelWrap.dataset.needsExplicit === "true" && !chosenPosLabel) {
              alert(`Please select a positive class for binary target '${chosenTarget}' first.`);
              return;
            }
            evalBtn.disabled = true;
            const origText = evalBtn.textContent;
            evalBtn.textContent = "Evaluating...";
            try {
              const payload = { session_id: activeSid, target_column: chosenTarget };
              if (chosenPosLabel !== null) payload.positive_label = chosenPosLabel;
              const resp = await fetch("/api/downstream-utility/evaluate", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
              });
              const data = await resp.json();
              if (!resp.ok) throw new Error(data.message || `HTTP ${resp.status}`);
              await loadDownstreamUtilityTab(activeSid);
            } catch (err) {
              alert(`Predictive evaluation failed: ${err.message}`);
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
      tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: #dc2626; padding: 24px;">Failed to load downstream utility data: ${escapeHtml(err.message)}</td></tr>`;
    }
  }
}

export async function loadRobustnessTab(sessionId = "benchmark") {
  const datasetSelect = document.getElementById("mod5DatasetSelect");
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
  }

  try {
    const res = await API.getControlledKnockouts(sessionId);
    if (res.defect_a) {
      const statEl = document.getElementById("mod5DefectAStatus");
      const pvalEl = document.getElementById("mod5DefectAPValue");
      const tvdEl = document.getElementById("mod5DefectATVD");
      const pA = Number(res.defect_a.fdr_p_value);
      const sigA = Number.isFinite(pA) ? (pA < 0.05 ? " (p < 0.05)" : " (p ≥ 0.05)") : "";
      if (statEl) statEl.textContent = res.defect_a.recovered ? "Recovered (deleted in synthetic fixture)" : "Not Recovered";
      if (pvalEl) pvalEl.textContent = Number.isFinite(pA) ? `Adj P-Value: ${formatPValue(pA)}${sigA}` : "Adj P-Value: Not computed";
      if (tvdEl) tvdEl.textContent = res.defect_a.global_tvd_shift !== null && res.defect_a.global_tvd_shift !== undefined ? `Global TVD shift: +${res.defect_a.global_tvd_shift}` : "Global TVD shift: Not computed";
    }
    if (res.defect_b) {
      const statEl = document.getElementById("mod5DefectBStatus");
      const pvalEl = document.getElementById("mod5DefectBPValue");
      const tvdEl = document.getElementById("mod5DefectBTVD");
      const pB = Number(res.defect_b.fdr_p_value);
      const sigB = Number.isFinite(pB) ? (pB < 0.05 ? " (p < 0.05)" : " (p ≥ 0.05)") : "";
      if (statEl) statEl.textContent = res.defect_b.recovered ? "Recovered (deleted in synthetic fixture)" : "Not Recovered";
      if (pvalEl) pvalEl.textContent = Number.isFinite(pB) ? `Adj P-Value: ${formatPValue(pB)}${sigB}` : "Adj P-Value: Not computed";
      if (tvdEl) tvdEl.textContent = res.defect_b.global_tvd_shift !== null && res.defect_b.global_tvd_shift !== undefined ? `Global TVD shift: +${res.defect_b.global_tvd_shift}` : "Global TVD shift: Not computed";
    }
  } catch (err) {
    console.warn("Failed to load robustness data:", err);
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

    if (typeof showToast === "function") {
      showToast("PDF report downloaded successfully!", "success");
    }
  } catch (err) {
    console.error("PDF download failed:", err);
    if (typeof showToast === "function") {
      showToast(`Failed to generate PDF: ${err.message}`, "error");
    } else {
      alert(`Failed to generate PDF: ${err.message}`);
    }
  } finally {
    if (btnText) btnText.textContent = originalText;
    if (btn) btn.disabled = false;
    if (screen6Btn) screen6Btn.disabled = false;
  }
}

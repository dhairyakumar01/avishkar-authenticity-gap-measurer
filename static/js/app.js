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
  // 1. Initialize all module bindings and DOM listeners BEFORE routing runs
  initProvenance();
  initNewAuditWorkspace();
  initHistoryModule();
  initLocalGaps();
  initDrawer();
  initGlobalFidelity();
  initGfiRedesign();
  initLocalRealityCoverage();
  initAuthenticityGapQuantification();
  initNavigation();

  // 2. Sync upload limits dynamically from /api/health (single source of truth)
  fetch("/api/health")
    .then((r) => (r.ok ? r.json() : null))
    .then((cfg) => {
      if (!cfg) return;
      if (Number(cfg.max_upload_mb) > 0) State.maxUploadMb = Number(cfg.max_upload_mb);
      if (Number(cfg.max_total_upload_mb) > 0) State.maxTotalUploadMb = Number(cfg.max_total_upload_mb);
      syncUploadLimitHints();
    })
    .catch(() => {});

  // 3. Deterministically bootstrap sessions + render the exact requested URL route
  bootstrapInitialRoute();
});

// =============================================================================
// 1. Primary Navigation & URL-Based Router (Landing Page vs. Results Workspace)
// =============================================================================
const MODULE_TAB_KEYS = [
  "global-fidelity",
  "local-coverage",
  "authenticity-gap",
  "downstream-utility",
  "robustness",
];

const _ROUTE_ALIAS_MAP = {
  "": "home",
  "home": "home",
  "new-audit": "home",
  "results": "results",
  "view-results": "results",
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
  "profile": "profile",
  "history": "history",
};

let _routeSeq = 0;

function _parseAppRoute(pathname = window.location.pathname, search = window.location.search, hash = window.location.hash) {
  const normPath = (String(pathname || "/").replace(/\/+$/, "") || "/").toLowerCase();
  const queryParams = new URLSearchParams(search || "");
  const querySid = queryParams.get("session") ? queryParams.get("session").trim() : null;

  // Prefer explicit pathname routes (/home, /results, /modules/<key>, /profile, /history)
  if (normPath === "/home") {
    return { view: "home", sessionId: null, fromLegacyHash: false };
  }
  if (normPath === "/results") {
    return { view: "results", sessionId: querySid, fromLegacyHash: false };
  }
  if (normPath === "/profile") {
    return { view: "profile", sessionId: null, fromLegacyHash: false };
  }
  if (normPath === "/history") {
    return { view: "history", sessionId: null, fromLegacyHash: false };
  }
  if (normPath.startsWith("/modules/")) {
    const key = normPath.slice("/modules/".length).split("/")[0];
    const resolved = _ROUTE_ALIAS_MAP[key];
    if (resolved && MODULE_TAB_KEYS.includes(resolved)) {
      return { view: resolved, sessionId: querySid, fromLegacyHash: false };
    }
  }

  // Legacy hash support when landing on "/" with "#..."
  const cleanedHash = String(hash || "").replace(/^#/, "").trim();
  if (cleanedHash) {
    const [routePart, hashQuery = ""] = cleanedHash.split("?", 2);
    const resolvedHash = _ROUTE_ALIAS_MAP[routePart.trim().toLowerCase()];
    if (resolvedHash) {
      const hParams = new URLSearchParams(hashQuery);
      const hSid = hParams.get("session") ? hParams.get("session").trim() : querySid;
      return { view: resolvedHash, sessionId: hSid, fromLegacyHash: true };
    }
  }

  // Default root "/" is ALWAYS the Home landing page (Step 1: Domain Selection)
  return { view: "home", sessionId: null, fromLegacyHash: false };
}

function _buildAppUrl(view, sessionId = null) {
  const sidPart = sessionId ? `?session=${encodeURIComponent(sessionId)}` : "";
  if (!view || view === "home" || view === "new-audit") return "/";
  if (view === "results" || view === "view-results") return `/results${sidPart}`;
  if (view === "profile") return "/profile";
  if (view === "history") return "/history";
  if (MODULE_TAB_KEYS.includes(view)) return `/modules/${view}${sidPart}`;
  return "/";
}

function _setAppUrl(url, push = false) {
  if (!url || !window.history) return;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (current === url) return;
  try {
    if (push && typeof window.history.pushState === "function") {
      window.history.pushState(null, "", url);
    } else if (typeof window.history.replaceState === "function") {
      window.history.replaceState(null, "", url);
    }
  } catch (_) {}
}

function _syncAllDatasetDropdowns(sessionId) {
  if (!sessionId) return;
  ["gfiDatasetSelect", "gfiRdDatasetSelect", "lrcDatasetSelect", "agqDatasetSelect", "mod4DatasetSelect", "mod5DatasetSelect"].forEach((id) => {
    const el = document.getElementById(id);
    if (el && el.value !== sessionId) el.value = sessionId;
  });
}

function _showSessionUnavailableOnProfile(requestedSid, errMsg) {
  State.activeSessionId = null;
  try {
    if (localStorage.getItem("activeSessionId") === requestedSid) {
      localStorage.removeItem("activeSessionId");
    }
  } catch (_) {}
  _clearModuleCachesForSessionSwitch();
  _setAppUrl("/profile", false);
  _applyPanelState("profile");
  loadProfilePage().then(() => {
    const alertEl = document.getElementById("profileAlertBanner");
    if (alertEl) {
      alertEl.textContent = `Could not restore audit session '${requestedSid}': ${errMsg || "Historical results are unavailable."} If this deployment uses ephemeral storage without DATABASE_URL, older sessions are cleared after server restart.`;
      alertEl.hidden = false;
    }
  });
}

function _applyPanelState(targetTab) {
  const panels = document.querySelectorAll(".tab-panel");
  panels.forEach((p) => p.classList.remove("active"));
  const activePanel = document.getElementById(`panel-${targetTab}`);
  if (activePanel) activePanel.classList.add("active");

  State.activeTab = targetTab;
  document.documentElement.classList.remove("prepaint-workflow-steps-1-4");
  document.body.classList.toggle("workflow-active", targetTab === "new-audit");
  document.body.classList.toggle("gfi-active", targetTab === "global-fidelity");
  document.body.classList.toggle("lrc-active", targetTab === "local-coverage");
  document.body.classList.toggle("agq-active", targetTab === "authenticity-gap");
  document.body.classList.toggle("mod4-active", targetTab === "downstream-utility");
  document.body.classList.toggle("mod5-active", targetTab === "robustness");
  document.body.classList.toggle("profile-active", targetTab === "profile");

  const viewHeading = document.getElementById("viewHeading");
  if (viewHeading) {
    const headingMap = {
      "new-audit": "New Audit",
      "global-fidelity": "Statistical Similarity",
      "local-coverage": "Missing Patterns",
      "authenticity-gap": "Authenticity Gaps",
      "downstream-utility": "Predictive Performance",
      "robustness": "Audit Report & Export",
      "history": "Audit History",
      "profile": "Profile",
    };
    viewHeading.textContent = headingMap[targetTab] || "Avishkar";
  }

  syncSidebarModulesVisibility();
}

async function _validateAndActivateSession(sessionId, seq) {
  if (!sessionId) return { ok: false, error: "No audit session specified." };
  try {
    const resp = await API.switchSession(sessionId);
    if (seq !== _routeSeq) return { ok: false, cancelled: true };
    if (!resp || resp.error) {
      return { ok: false, error: resp?.message || `Session '${sessionId}' not found.` };
    }
    const sessionChanged = State.activeSessionId && State.activeSessionId !== sessionId;
    if (sessionChanged) _clearModuleCachesForSessionSwitch();
    State.activeSessionId = sessionId;
    try { localStorage.setItem("activeSessionId", sessionId); } catch (_) {}
    updateActiveSessionChip(sessionId);
    _syncAllDatasetDropdowns(sessionId);
    refreshProvenance();
    return { ok: true };
  } catch (err) {
    if (seq !== _routeSeq) return { ok: false, cancelled: true };
    return { ok: false, error: err?.message || `Session '${sessionId}' not found.` };
  }
}

async function _navigateTo(view, { sessionId = null, push = false, explicitSession = false, keepWorkflowScreen = false, isInitial = false } = {}) {
  const seq = ++_routeSeq;
  const normalizedView = _ROUTE_ALIAS_MAP[String(view || "").toLowerCase()] || "home";
  const alertEl = document.getElementById("profileAlertBanner");

  // 1. HOME — always renders the actual Landing Page (#screen1Domain)
  if (normalizedView === "home") {
    if (alertEl) { alertEl.hidden = true; alertEl.textContent = ""; }
    _applyPanelState("new-audit");
    if (!keepWorkflowScreen) {
      goToWorkflowScreen(1);
    }
    _setAppUrl(_buildAppUrl("home"), push);
    syncSidebarModulesVisibility();
    if (!isInitial) window.scrollTo({ top: 0, behavior: "instant" });
    return;
  }

  // 2. PROFILE / HISTORY
  if (normalizedView === "profile" || normalizedView === "history") {
    if (alertEl) { alertEl.hidden = true; alertEl.textContent = ""; }
    _applyPanelState(normalizedView);
    _setAppUrl(_buildAppUrl(normalizedView), push);
    if (!isInitial) window.scrollTo({ top: 0, behavior: "instant" });
    if (normalizedView === "profile") {
      await loadProfilePage();
    } else {
      loadHistoryDirectory();
    }
    return;
  }

  // 3. VIEW RESULTS WORKSPACE (/results?session=<id>)
  if (normalizedView === "results") {
    const requestedSid = sessionId || (!explicitSession ? (State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark") : null);
    const check = await _validateAndActivateSession(requestedSid, seq);
    if (check.cancelled) return;
    if (!check.ok) {
      _showSessionUnavailableOnProfile(requestedSid || "unknown", check.error);
      return;
    }
    if (alertEl) { alertEl.hidden = true; alertEl.textContent = ""; }
    _applyPanelState("new-audit");
    goToWorkflowScreen(5);
    _setAppUrl(_buildAppUrl("results", requestedSid), push);
    syncSidebarModulesVisibility();
    if (!isInitial) window.scrollTo({ top: 0, behavior: "instant" });
    await refreshResultsOverview(requestedSid);
    return;
  }

  // 4. INDIVIDUAL MODULE PAGES (/modules/<key>?session=<id>)
  if (MODULE_TAB_KEYS.includes(normalizedView)) {
    const requestedSid = sessionId || (!explicitSession ? (State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark") : null);
    const check = await _validateAndActivateSession(requestedSid, seq);
    if (check.cancelled) return;
    if (!check.ok) {
      _showSessionUnavailableOnProfile(requestedSid || "unknown", check.error);
      return;
    }
    if (alertEl) { alertEl.hidden = true; alertEl.textContent = ""; }
    _applyPanelState(normalizedView);
    _setAppUrl(_buildAppUrl(normalizedView, requestedSid), push);
    if (!isInitial) window.scrollTo({ top: 0, behavior: "instant" });

    if (normalizedView === "global-fidelity") {
      loadGlobalFidelityDashboard(requestedSid);
      refreshGfiRedesign(requestedSid);
    } else if (normalizedView === "local-coverage") {
      loadLocalRealityCoverageDashboard(requestedSid);
    } else if (normalizedView === "authenticity-gap") {
      loadAuthenticityGapDashboard(requestedSid);
    } else if (normalizedView === "downstream-utility") {
      loadDownstreamUtilityTab(requestedSid);
    } else if (normalizedView === "robustness") {
      loadRobustnessTab(requestedSid);
    }
    return;
  }
}

async function _openResultsRoute(sessionId = null, { push = false, fromHash = false, explicitSession = false } = {}) {
  return _navigateTo("results", {
    sessionId,
    push,
    explicitSession: explicitSession || Boolean(fromHash && sessionId),
  });
}

async function bootstrapInitialRoute() {
  const parsed = _parseAppRoute();
  let sessionsData = null;
  try {
    sessionsData = await API.getSessions();
    State.sessions = sessionsData?.sessions || [];
  } catch (err) {
    console.warn("Could not fetch sessions on startup:", err);
  }

  const sidExists = (id) => {
    if (!id) return false;
    if (id === "benchmark") return true;
    return State.sessions.some((s) => s.id === id || s.session_id === id);
  };

  if (parsed.view === "results" || MODULE_TAB_KEYS.includes(parsed.view)) {
    let targetSid = null;
    if (parsed.sessionId) {
      // Explicit URL session ALWAYS wins — never silently fall back to another session
      targetSid = parsed.sessionId;
    } else {
      const saved = (() => { try { return localStorage.getItem("activeSessionId"); } catch (_) { return null; } })();
      if (saved && sidExists(saved)) {
        targetSid = saved;
      } else if (sessionsData?.active_session_id && sidExists(sessionsData.active_session_id)) {
        targetSid = sessionsData.active_session_id;
      } else {
        targetSid = "benchmark";
      }
    }
    await _navigateTo(parsed.view, {
      sessionId: targetSid,
      push: false,
      explicitSession: Boolean(parsed.sessionId),
      isInitial: true,
    });
    return;
  }

  // Home / Profile / History: still restore valid activeSessionId in memory for later "View Results" clicks
  const saved = (() => { try { return localStorage.getItem("activeSessionId"); } catch (_) { return null; } })();
  if (saved && sidExists(saved)) {
    State.activeSessionId = saved;
    updateActiveSessionChip(saved);
    refreshProvenance();
  } else if (sessionsData?.active_session_id) {
    State.activeSessionId = sessionsData.active_session_id;
    updateActiveSessionChip(State.activeSessionId);
  }

  await _navigateTo(parsed.view, { push: false, isInitial: true });
}

function initNavigation() {
  const navItems = document.querySelectorAll(".sidebar-nav .nav-item");

  navItems.forEach((btn) => {
    const activateNav = (e) => {
      e.preventDefault();
      const targetTab = btn.getAttribute("data-tab");
      const action = btn.getAttribute("data-action");
      const modalKey = btn.getAttribute("data-modal");

      if (targetTab === "new-audit") {
        // Home ALWAYS navigates to the actual Landing Page (#screen1Domain)
        _navigateTo("home", { push: true });
      } else if (targetTab) {
        const sid = State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
        const useSession = MODULE_TAB_KEYS.includes(targetTab);
        _navigateTo(targetTab, { sessionId: useSession ? sid : null, push: true });
      } else if (action === "view-results") {
        const sid = State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
        _navigateTo("results", { sessionId: sid, push: true });
      } else if (modalKey) {
        openInfoModal(modalKey);
      }
    };
    btn.addEventListener("click", activateNav);
    btn.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        activateNav(e);
      }
    });
  });

  // Wire shared Profile / Documentation / About modal close (button, backdrop, Escape) & Profile refresh button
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
  document.getElementById("btnProfileRefresh")?.addEventListener("click", () => loadProfilePage());

  // Action buttons directing to New Audit (Home landing page)
  ["btnBannerStartAudit", "btnEmptyStartAudit", "btnCustomAuditNew"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", () => _navigateTo("home", { push: true }));
  });

  // Browser Back / Forward navigation (single source of truth via popstate)
  window.addEventListener("popstate", () => {
    const parsed = _parseAppRoute();
    _navigateTo(parsed.view, {
      sessionId: parsed.sessionId,
      push: false,
      explicitSession: Boolean(parsed.sessionId),
    });
  });

  // Legacy manual hash changes (only when someone pastes a #route while already loaded)
  window.addEventListener("hashchange", () => {
    const parsed = _parseAppRoute();
    if (parsed.fromLegacyHash) {
      _navigateTo(parsed.view, {
        sessionId: parsed.sessionId,
        push: false,
        explicitSession: Boolean(parsed.sessionId),
      });
    }
  });

  window.switchTab = switchTab;
  window.navigateToRoute = _navigateTo;
  window.syncSidebarModulesVisibility = syncSidebarModulesVisibility;
  window.State = State;
  window.goToWorkflowScreen = goToWorkflowScreen;
  window.goBackToResultsOverview = () => {
    const sid = State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
    _navigateTo("results", { sessionId: sid, push: true });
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
  const onResults = (isWorkflowTab && currentStep >= 5) || MODULE_TAB_KEYS.includes(State.activeTab);

  const navNewAudit = document.getElementById("navItemNewAudit");
  const navViewResults = document.getElementById("navItemViewResults");
  const navProfile = document.getElementById("navItemProfile");
  if (navNewAudit) navNewAudit.classList.remove("active");
  if (navViewResults) navViewResults.classList.remove("active");
  if (navProfile) navProfile.classList.remove("active");

  if (State.activeTab === "profile" || State.activeTab === "history") {
    navProfile?.classList.add("active");
  } else if (isWorkflowTab && currentStep < 5) {
    navNewAudit?.classList.add("active");
  } else if (onResults) {
    navViewResults?.classList.add("active");
  }

  document.body.classList.toggle("sidebar-modules-visible", onResults);
  document.body.classList.toggle("sidebar-modules-hidden", !onResults);
}

export function switchTab(targetTab, opts = {}) {
  const skipUrl = Boolean(opts && (opts.skipHash || opts.skipUrl));
  const shouldPush = !skipUrl && !opts?.replace;

  if (targetTab === "new-audit") {
    _applyPanelState("new-audit");
    if (!opts?.keepWorkflowScreen) {
      goToWorkflowScreen(1);
    }
    if (!skipUrl) {
      const isResults = opts?.keepWorkflowScreen && Number(State.workflow.currentScreen) === 5;
      const sid = State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
      _setAppUrl(isResults ? _buildAppUrl("results", sid) : _buildAppUrl("home"), shouldPush);
    }
    return;
  }

  const sid = opts?.sessionId || State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
  if (MODULE_TAB_KEYS.includes(targetTab)) {
    _applyPanelState(targetTab);
    if (!skipUrl) _setAppUrl(_buildAppUrl(targetTab, sid), shouldPush);
    window.scrollTo({ top: 0, behavior: "instant" });
    if (targetTab === "global-fidelity") {
      loadGlobalFidelityDashboard(sid);
      refreshGfiRedesign(sid);
    } else if (targetTab === "local-coverage") {
      loadLocalRealityCoverageDashboard(sid);
    } else if (targetTab === "authenticity-gap") {
      loadAuthenticityGapDashboard(sid);
    } else if (targetTab === "downstream-utility") {
      loadDownstreamUtilityTab(sid);
    } else if (targetTab === "robustness") {
      loadRobustnessTab(sid);
    }
    return;
  }

  _applyPanelState(targetTab);
  if (!skipUrl) _setAppUrl(_buildAppUrl(targetTab), shouldPush);
  window.scrollTo({ top: 0, behavior: "instant" });
  if (targetTab === "history") {
    loadHistoryDirectory();
  } else if (targetTab === "profile") {
    loadProfilePage();
  }
}

// =============================================================================
// User Profile & Project Audit History (Reuses /api/audit/sessions & View Results)
// =============================================================================

let _profileLoadSeq = 0;

function _formatProfileDate(raw) {
  if (!raw) return "Date unavailable";
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return String(raw).slice(0, 16);
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function _classifyProfileStatus(s) {
  const st = String(s?.lifecycle_state || s?.status || "").toUpperCase();
  if (st === "COMPLETED" || st === "DONE" || s?.type === "benchmark") {
    const ms = s?.module_statuses;
    if (ms && typeof ms === "object") {
      const vals = Object.values(ms).map((v) => String(v || "").toLowerCase());
      const total = vals.length;
      const doneCount = vals.filter((v) => v === "completed" || v === "done").length;
      if (total > 0 && doneCount > 0 && doneCount < total) {
        return { label: `Partial (${doneCount}/${total})`, cls: "is-pending" };
      }
    }
    return { label: "Completed", cls: "is-done" };
  }
  if (st === "FAILED" || st === "ERROR") {
    return { label: "Failed", cls: "is-failed" };
  }
  if (st === "RUNNING" || st === "IN_PROGRESS" || st === "ANALYZING") {
    return { label: "In Progress", cls: "is-pending" };
  }
  if (st === "VALIDATED" || st === "UPLOADED" || st === "CREATED" || st === "PENDING") {
    return { label: "Incomplete", cls: "is-pending" };
  }
  return { label: st ? st.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase()) : "Unknown", cls: "is-neutral" };
}

function _profileSummaryText(s) {
  const k = s?.kpis;
  if (!k || typeof k !== "object") {
    const st = _classifyProfileStatus(s);
    return st.label === "Completed" ? "Saved results available" : "Audit analysis not completed yet";
  }
  const parts = [];
  if (typeof k.confirmed_defects_count === "number") {
    parts.push(`${k.confirmed_defects_count.toLocaleString()} confirmed gap${k.confirmed_defects_count === 1 ? "" : "s"}`);
  }
  if (typeof k.missing_count === "number" && k.missing_count > 0) {
    parts.push(`${k.missing_count} missing`);
  }
  if (typeof k.total === "number") {
    parts.push(`${k.total.toLocaleString()} subgroups evaluated`);
  }
  return parts.length > 0 ? parts.join(" · ") : "Saved results available";
}

function _clearModuleCachesForSessionSwitch() {
  State.authenticityGapData = null;
  _agqLoadedSessionId = null;
  _agqLastFindings = [];
  _agqLastSummary = {};
  _lrcLoadedSessionId = null;
  _mod4Subgroups = [];
  _mod4CurrentMetrics = [];
  _mod4CurrentMeta = null;
  if (typeof _revokeMod5PreviewBlob === "function") {
    try { _revokeMod5PreviewBlob(); } catch (_) {}
  }
}

async function _openProjectFromProfile(sessionId, rowEl) {
  const alertEl = document.getElementById("profileAlertBanner");
  if (alertEl) { alertEl.hidden = true; alertEl.textContent = ""; }
  const openLbl = rowEl?.querySelector(".prof-open-lbl");
  if (rowEl) rowEl.classList.add("is-loading");
  if (openLbl) openLbl.textContent = "Opening…";

  try {
    // Navigate directly to View Results for the selected session (validates, clears stale caches, pushes /results?session=<id>)
    await _navigateTo("results", { sessionId, push: true, explicitSession: true });
  } catch (err) {
    console.error("Failed to open historical project:", err);
    if (alertEl) {
      alertEl.textContent = `Could not open project '${sessionId}': ${err?.message || "Historical results are unavailable."}`;
      alertEl.hidden = false;
    }
    if (rowEl) rowEl.classList.remove("is-loading");
    if (openLbl) openLbl.textContent = "Open Results →";
  }
}

export async function loadProfilePage() {
  const seq = ++_profileLoadSeq;
  const listEl = document.getElementById("profileProjectsList");
  const countEl = document.getElementById("profileProjectCount");
  const alertEl = document.getElementById("profileAlertBanner");
  if (alertEl) { alertEl.hidden = true; alertEl.textContent = ""; }
  if (listEl) listEl.innerHTML = `<div class="prof-state-box">Loading saved audit projects&hellip;</div>`;

  try {
    const data = await API.getSessions();
    if (seq !== _profileLoadSeq) return;
    const rawSessions = Array.isArray(data?.sessions) ? data.sessions : [];
    State.sessions = rawSessions;
    const storageMetaEl = document.querySelector("#panel-profile .prof-id-meta");
    if (storageMetaEl) {
      storageMetaEl.textContent = data?.persistence_backend === "postgres"
        ? "Durable cloud database enabled — completed audits persist across restarts and redeployments."
        : "Local workspace storage — audits persist across restarts on local disk; configure DATABASE_URL on ephemeral hosts (e.g., Render Free Tier) for durability across restarts.";
    }

    // Sort strictly reverse chronological by actual timestamp (newest first)
    const sorted = [...rawSessions].sort((a, b) => {
      const ta = a?.created_at ? new Date(a.created_at).getTime() : 0;
      const tb = b?.created_at ? new Date(b.created_at).getTime() : 0;
      if (Number.isNaN(tb) && Number.isNaN(ta)) return 0;
      if (Number.isNaN(tb)) return -1;
      if (Number.isNaN(ta)) return 1;
      return tb - ta;
    });

    if (countEl) {
      countEl.textContent = `${sorted.length} saved project${sorted.length === 1 ? "" : "s"}`;
    }

    if (!listEl) return;
    if (sorted.length === 0) {
      listEl.innerHTML = `
        <div class="prof-state-box">
          <div class="prof-state-title">No saved audit projects yet</div>
          <div>Run your first synthetic-data audit to see it listed here for future review.</div>
          <button type="button" class="prof-cta-btn" id="btnProfileStartAudit">Start New Audit</button>
        </div>
      `;
      document.getElementById("btnProfileStartAudit")?.addEventListener("click", () => _navigateTo("home", { push: true }));
      return;
    }

    listEl.innerHTML = "";
    const activeId = State.activeSessionId || data?.active_session_id || null;
    sorted.forEach((s) => {
      const sid = String(s.id || s.session_id || "");
      const st = _classifyProfileStatus(s);
      const isCurrent = activeId && sid === activeId;
      const files = [s.real_filename, s.synth_filename].filter(Boolean).join(" vs ");
      const domTxt = s.domain ? ` (${s.domain})` : "";
      const row = document.createElement("div");
      row.className = `prof-row ${isCurrent ? "is-active-session" : ""}`;
      row.setAttribute("role", "button");
      row.setAttribute("tabindex", "0");
      row.setAttribute("data-session-id", sid);
      row.innerHTML = `
        <div class="prof-row-main">
          <div class="prof-row-title-line">
            <span class="prof-row-name">${escapeHtml(s.name || sid)}</span>
            ${s.type === "benchmark" ? `<span class="prof-tag">Benchmark</span>` : ""}
            ${isCurrent ? `<span class="prof-tag is-current">Active</span>` : ""}
          </div>
          <div class="prof-row-files">${escapeHtml((files || "Datasets not recorded") + domTxt)}</div>
          <div class="prof-row-summary">${escapeHtml(_profileSummaryText(s))}</div>
        </div>
        <div class="prof-row-date">${escapeHtml(_formatProfileDate(s.created_at))}</div>
        <div><span class="prof-status-pill ${st.cls}">${escapeHtml(st.label)}</span></div>
        <div class="prof-open-lbl">Open Results &rarr;</div>
      `;
      const open = () => _openProjectFromProfile(sid, row);
      row.addEventListener("click", open);
      row.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
      listEl.appendChild(row);
    });
  } catch (err) {
    if (seq !== _profileLoadSeq) return;
    console.error("Failed to load profile project history:", err);
    if (countEl) countEl.textContent = "Unavailable";
    if (listEl) {
      listEl.innerHTML = `
        <div class="prof-state-box">
          <div class="prof-state-title">Could not load audit history</div>
          <div>${escapeHtml(err?.message || "Please try refreshing the page.")}</div>
        </div>
      `;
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

  // Keep URL aligned when switching sessions from within View Results or Modules 1–5
  const screen5El = document.getElementById("screen5Results");
  const isResultsOpen = State.activeTab === "new-audit" && screen5El && !screen5El.classList.contains("hidden");
  if (isResultsOpen) {
    _setAppUrl(_buildAppUrl("results", sessionId), false);
  } else if (MODULE_TAB_KEYS.includes(State.activeTab)) {
    _setAppUrl(_buildAppUrl(State.activeTab, sessionId), false);
  }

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
  if (isResultsOpen) {
    refreshResultsOverview(sessionId);
  }
}

async function initProvenance() {
  try {
    const sessionsData = await API.getSessions();
    State.sessions = sessionsData.sessions || [];

    // Restore session: URL ?session= always wins over localStorage
    const { view: hashRoute, sessionId: urlSid } = _parseAppRoute();
    const savedSessionId = localStorage.getItem("activeSessionId");
    let activeId = sessionsData.active_session_id || null;
    const sidExists = (id) => id === "benchmark" || State.sessions.some((s) => (s.id === id || s.session_id === id));

    if (urlSid) {
      if (sidExists(urlSid)) {
        activeId = urlSid;
        try { await API.switchSession(urlSid); } catch (_) {}
      } else {
        // Explicit invalid session in URL — do NOT silently fall back to another session
        State.activeSessionId = null;
        return;
      }
    } else if (savedSessionId && sidExists(savedSessionId)) {
      activeId = savedSessionId;
      try { await API.switchSession(savedSessionId); } catch (_) {}
    }
    State.activeSessionId = activeId;

    if (State.activeSessionId) {
      updateActiveSessionChip(State.activeSessionId);
      await refreshProvenance();
      if (hashRoute === "results" || hashRoute === "view-results") {
        await refreshResultsOverview(State.activeSessionId);
      } else if (State.activeTab === "global-fidelity") {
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

  // Populate Downstream Target Column Selector for Screen 4 (Auto-detect default + Skip + explicit binary grouping)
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
    const autoOpt = document.createElement("option");
    autoOpt.value = "";
    autoOpt.textContent = "— Auto-detect automatically (Recommended) —";
    targetSelect.appendChild(autoOpt);
    const skipOpt = document.createElement("option");
    skipOpt.value = "__skip__";
    skipOpt.textContent = "— Skip predictive performance comparison —";
    targetSelect.appendChild(skipOpt);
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
    unavailable: "Unavailable",
    not_implemented: "Not implemented",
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
      else if (st === "skipped" || st === "ineligible" || st === "unavailable" || st === "not_implemented") ind.textContent = "–";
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
    btnViewResults.addEventListener("click", () => {
      const sid = State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
      _navigateTo("results", { sessionId: sid, push: true });
    });
  }
  if (btnS4Mod1) {
    btnS4Mod1.addEventListener("click", () => {
      const sid = State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark";
      _navigateTo("global-fidelity", { sessionId: sid, push: true });
    });
  }

  if (btnGoMod1) btnGoMod1.addEventListener("click", () => _navigateTo("global-fidelity", { sessionId: State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark", push: true }));
  if (btnGoMod2) btnGoMod2.addEventListener("click", () => _navigateTo("local-coverage", { sessionId: State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark", push: true }));
  if (btnGoMod3) btnGoMod3.addEventListener("click", () => _navigateTo("authenticity-gap", { sessionId: State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark", push: true }));
  if (btnGoMod4) btnGoMod4.addEventListener("click", () => _navigateTo("downstream-utility", { sessionId: State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark", push: true }));
  if (btnGoMod5) btnGoMod5.addEventListener("click", () => _navigateTo("robustness", { sessionId: State.activeSessionId || localStorage.getItem("activeSessionId") || "benchmark", push: true }));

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
  const targetColRaw = document.getElementById("cfgTargetColumn")?.value ?? "";
  const autoDiscoverTarget = targetColRaw === "";
  const targetCol = (targetColRaw && targetColRaw !== "__skip__") ? targetColRaw : null;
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
      predictive_performance: "waiting",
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
      async_mode: true,
      auto_discover_target: autoDiscoverTarget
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
    const unconfCount = kpis.descriptive_gap_unconfirmed_count ?? kpis.unconfirmed_count;
    const unconfPart = (typeof unconfCount === "number" && unconfCount > 0) ? `, and <strong>${unconfCount}</strong> descriptive/unconfirmed` : "";
    if (resGaps) resGaps.innerHTML = `Found <strong>${kpis.missing_count ?? 0}</strong> FDR-confirmed missing, <strong>${kpis.underrepresented_count ?? 0}</strong> FDR-confirmed underrepresented, <strong>${kpis.equivalence_count ?? 0}</strong> TOST-equivalent subgroups${unconfPart}.`;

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

    const modStates = finalProgress?.modules || {};
    const doneMods = Object.values(modStates).filter((s) => s === "completed").length;
    const skipMods = Object.values(modStates).filter((s) => s === "skipped" || s === "ineligible").length;
    const unavailMods = Object.values(modStates).filter((s) => s === "unavailable" || s === "not_implemented").length;
    const failMods = Object.values(modStates).filter((s) => s === "failed").length;
    const successSub = document.getElementById("s4SuccessSub");
    if (successSub) {
      const parts = [];
      if (skipMods > 0) parts.push(`${skipMods} skipped/ineligible`);
      if (unavailMods > 0) parts.push(`${unavailMods} unavailable`);
      if (failMods > 0) parts.push(`${failMods} failed`);
      const extraNote = parts.length > 0 ? `, ${parts.join(", ")}` : "";
      successSub.textContent = `${doneMods} module${doneMods === 1 ? "" : "s"} completed${extraNote} in ${totalElapsed.toFixed(1)}s. Results are saved and ready to review.`;
    }
    if (subEl) subEl.textContent = "All applicable audit modules finished. Review your findings in Step 5.";
    successBanner?.classList.remove("hidden");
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
            <div class="history-kpi-pill" style="color: var(--status-equivalence-text);">TOST Equivalent: <strong>${equivCount}</strong></div>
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
            <div><strong>Two One-Sided Tests (TOST) Result:</strong> ${detail.tost_equivalent ? "Statistically Supported Equivalence within configured margin" : "Equivalence Not Supported"}</div>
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
    const confirmedTotal = Number(banner.confirmed_defects_count ?? 0);
    const totalExamVal = Number(banner.total_regions_examined ?? 0);
    const nonConfirmedVal = Number(
      banner.non_confirmed_regions_count ?? Math.max(0, totalExamVal - confirmedTotal)
    );
    const cardsShownCount = Number(banner.descriptive_cards_shown ?? banner.regions_flagged ?? flaggedCards.length);
    if (totalExamined) totalExamined.textContent = formatNum(banner.total_regions_examined);
    if (notFlagged) notFlagged.textContent = formatNum(nonConfirmedVal);
    if (flaggedCount) flaggedCount.textContent = formatNum(confirmedTotal);
    const flaggedSub = document.getElementById("lrcFlaggedSub");
    if (flaggedSub) {
      flaggedSub.textContent =
        cardsShownCount > 0 && confirmedTotal !== cardsShownCount
          ? `FDR-controlled · Top ${cardsShownCount} cards shown`
          : cardsShownCount > 0
            ? `FDR-controlled · ${cardsShownCount} card(s) shown`
            : "FDR-controlled";
    }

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
  _agqDestroyDrawerChart();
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

let _agqActiveCategoryFilter = null;
let _agqActiveEvidenceFilter = "all";
let _agqShowAllFindings = false;
let _agqLastFindings = [];
let _agqLastCategories = [];
let _agqLastSummary = {};
let _agqDrawerChart = null;
let _agqAllModalBound = false;
let _agqScopeToggleBound = false;

const AGQ5_CATEGORIES = [
  { key: "Groups less represented", label: "Underrepresented Groups", color: "#124532" },
  { key: "Different feature patterns", label: "Shifted Feature Patterns", color: "#829d8d" },
  { key: "Changed relationships", label: "Altered Relationships", color: "#d4a243" },
  { key: "Data rule violations", label: "Data Rule Violations", color: "#a94438" },
];

function _agqCategoryMeta(key) {
  return AGQ5_CATEGORIES.find((c) => c.key === key) || {
    key: String(key || ""),
    label: String(key || "Authenticity Finding"),
    color: "#5a8a73",
  };
}

function _agqClassifyEvidence(finding) {
  const s = String(finding?.evidence_status || "").trim().toLowerCase();
  if (s === "supported" || s === "confirmed") {
    return { key: "confirmed", label: "Confirmed", longLabel: "Confirmed", cls: "is-confirmed" };
  }
  if (s === "needs review" || s === "review") {
    return { key: "review", label: "Needs Review", longLabel: "Needs Review", cls: "is-review" };
  }
  return { key: "exploratory", label: "Exploratory", longLabel: "Exploratory", cls: "is-exploratory" };
}

function _agqHumanizeExpr(raw) {
  return String(raw || "")
    .trim()
    .replace(/\s*\([^)]*\)\s*/g, " ")
    .replace(/\bAND\b/gi, " & ")
    .replace(/\s*==\s*/g, ": ")
    .replace(/\s*<=\s*/g, " ≤ ")
    .replace(/\s*>=\s*/g, " ≥ ")
    .replace(/(\d)\.0\b/g, "$1")
    .replace(/_/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function humanizeAgqItemLabel(raw) {
  return _agqHumanizeExpr(raw) || "this feature";
}

function _agqReadableTitle(f) {
  const cat = String(f?.gap_category || "");
  const rawTitle = String(f?.title || f?.modal_title || "").trim();
  const feat = _agqHumanizeExpr(f?.feature_or_group || f?.feature || "");
  if (cat === "Groups less represented" && (/[<>≤≥=:]/.test(rawTitle) || !rawTitle)) {
    return feat ? `${feat} underrepresented` : _agqHumanizeExpr(rawTitle);
  }
  if (cat === "Data rule violations") {
    return rawTitle ? _agqHumanizeExpr(rawTitle).replace(/^Domain rule violation:\s*/i, "Rule violation: ") : (feat ? `Rule violation: ${feat}` : "Rule violation");
  }
  if (rawTitle) {
    return rawTitle
      .replace(/\s+underrepresented in synthetic data$/i, "")
      .replace(/\s+distribution pattern difference$/i, " distribution shift")
      .replace(/^Relationship between\s+/i, "")
      .replace(/\s+changed$/i, " relationship")
      .replace(/\s*<=\s*/g, " ≤ ")
      .replace(/\s*>=\s*/g, " ≥ ")
      .replace(/(\d)\.0\b/g, "$1")
      .replace(/_/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }
  return feat || "Authenticity discrepancy";
}

function _agqExactCondition(f) {
  const fg = String(f?.feature_or_group || f?.feature || "").trim();
  return fg || String(f?.subtitle || f?.what_did_we_find || "Not recorded").trim();
}

function _agqParseNum(raw) {
  if (raw === null || raw === undefined) return null;
  const m = String(raw).match(/-?\d+(?:\.\d+)?/);
  return m ? Number(m[0]) : null;
}

function _agqPrioritizeFindings(findings) {
  const list = Array.isArray(findings) ? [...findings] : [];
  const evRank = { confirmed: 0, review: 1, exploratory: 2 };
  list.sort((a, b) => {
    const ea = evRank[_agqClassifyEvidence(a).key] ?? 2;
    const eb = evRank[_agqClassifyEvidence(b).key] ?? 2;
    if (ea !== eb) return ea - eb;
    return (Number(a.rank) || 9999) - (Number(b.rank) || 9999);
  });
  return list;
}

function _agqShortUnit(unit) {
  const u = String(unit || "").trim().toLowerCase();
  if (u === "years" || u === "year") return " yrs";
  if (u === "days" || u === "day") return " d";
  if (u === "months" || u === "month") return " mo";
  if (!u || u === "association units" || u === "records" || u === "%") return "";
  return ` ${unit}`;
}

function _agqFormatDiffCell(f) {
  const cat = String(f?.gap_category || "");
  const realStr = String(f?.real_measurement ?? "—").trim();
  const synthStr = String(f?.synthetic_measurement ?? "—").trim();
  const rNum = _agqParseNum(realStr);
  const sNum = _agqParseNum(synthStr);
  const unit = String(f?.difference_unit || "").trim();
  const isPctPair = realStr.includes("%") && synthStr.includes("%");

  if (cat === "Data rule violations") {
    const v = sNum !== null ? sNum : 0;
    return {
      text: `${v} invalid`,
      dir: "In synthetic data",
      cls: "is-viol",
      rNum: _agqParseNum(realStr),
      sNum: v,
    };
  }
  if (cat === "Changed relationships" && rNum !== null && sNum !== null) {
    const diff = sNum - rNum;
    const sign = diff > 0 ? "+" : (diff < 0 ? "−" : "");
    return {
      text: `${sign}${Math.abs(diff).toFixed(2)}`,
      dir: diff < -0.005 ? "Weaker link" : (diff > 0.005 ? "Stronger link" : "Similar strength"),
      cls: "",
    };
  }
  if (isPctPair && rNum !== null && sNum !== null) {
    const diff = sNum - rNum;
    const sign = diff > 0 ? "+" : (diff < 0 ? "−" : "");
    return {
      text: `${sign}${Math.abs(diff).toFixed(1)} pp`,
      dir: diff < -0.05 ? "Lower in synthetic" : (diff > 0.05 ? "Higher in synthetic" : "Similar share"),
      cls: "",
    };
  }
  if (rNum !== null && sNum !== null) {
    const rawDiff = sNum - rNum;
    // Prefer backend's exact unrounded difference_value when sign matches so delta agrees with summary text
    const bv = typeof f?.difference_value === "number" && Number.isFinite(f.difference_value) ? f.difference_value : null;
    const useAbs = bv !== null && Math.abs(Math.abs(bv) - Math.abs(rawDiff)) <= 0.15 ? Math.abs(bv) : Math.abs(rawDiff);
    const sign = rawDiff > 0 ? "+" : (rawDiff < 0 ? "−" : "");
    const digits = useAbs >= 100 ? 1 : (useAbs >= 10 ? 2 : 2);
    const uSuffix = _agqShortUnit(unit);
    return {
      text: `${sign}${useAbs.toFixed(digits)}${uSuffix}`,
      dir: rawDiff < 0 ? "Lower in synthetic" : (rawDiff > 0 ? "Higher in synthetic" : "No mean shift"),
      cls: "",
    };
  }
  const fallback = String(f?.diff_display || formatAgqDiffShort(f) || "—");
  return { text: fallback, dir: "Observed gap", cls: "" };
}

function _agqShortInterp(f) {
  const raw = String(f?.how_different_summary || f?.subtitle || "").trim();
  const cat = String(f?.gap_category || "");
  if (cat === "Data rule violations") {
    return "Synthetic records broke an expected domain rule.";
  }
  if (cat === "Changed relationships") {
    const feat = _agqHumanizeExpr(f?.feature_or_group || "").replace(/\s*&\s*/, " and ");
    const rNum = _agqParseNum(f?.real_measurement);
    const sNum = _agqParseNum(f?.synthetic_measurement);
    if (feat && rNum !== null && sNum !== null) {
      return sNum < rNum
        ? `Joint link between ${feat} is weaker in synthetic data.`
        : `Joint link between ${feat} is stronger in synthetic data.`;
    }
  }
  if (!raw) return "Measured values differ between the real and synthetic data.";
  const cleaned = _agqHumanizeExpr(raw).replace(/\s+for\s+([a-z])/g, " for $1");
  const first = cleaned.split(/(?<=[.!?])\s+/)[0] || cleaned;
  return first.length > 102 ? `${first.slice(0, 99).trimEnd()}…` : first;
}

function _agqBuildCardVisualHtml(f) {
  const cat = String(f?.gap_category || "");
  const realStr = String(f?.real_measurement ?? "—").trim();
  const synthStr = String(f?.synthetic_measurement ?? "—").trim();
  const rNum = _agqParseNum(realStr);
  const sNum = _agqParseNum(synthStr);
  const diff = _agqFormatDiffCell(f);
  const isPctPair = realStr.includes("%") && synthStr.includes("%");

  if (cat === "Data rule violations") {
    const sInv = sNum !== null ? sNum : 0;
    const rInv = rNum !== null ? rNum : 0;
    return `
      <div class="agq6-cmp is-violation">
        <div class="agq6-viol-figure">
          <span class="agq6-viol-count">${escapeHtml(String(sInv))}</span>
          <span class="agq6-viol-unit">violation${sInv === 1 ? "" : "s"}</span>
        </div>
        <div class="agq6-viol-meta">
          <span><strong>Synthetic:</strong> ${escapeHtml(String(sInv))} invalid record${sInv === 1 ? "" : "s"}</span>
          <span><strong>Real:</strong> ${escapeHtml(String(rInv))} invalid record${rInv === 1 ? "" : "s"}</span>
        </div>
      </div>
    `;
  }

  if (rNum !== null && sNum !== null) {
    let rw;
    let sw;
    if (cat === "Changed relationships") {
      rw = Math.max(2, Math.min(100, Math.abs(rNum) * 100));
      sw = Math.max(2, Math.min(100, Math.abs(sNum) * 100));
    } else if (isPctPair) {
      const cap = Math.max(rNum, sNum, 1);
      rw = Math.max(2, Math.min(100, (Math.max(0, rNum) / cap) * 100));
      sw = Math.max(2, Math.min(100, (Math.max(0, sNum) / cap) * 100));
    } else {
      const cap = Math.max(Math.abs(rNum), Math.abs(sNum), 1e-6);
      rw = Math.max(3, Math.min(100, (Math.max(0, rNum) / cap) * 100));
      sw = Math.max(3, Math.min(100, (Math.max(0, sNum) / cap) * 100));
    }
    return `
      <div class="agq6-cmp">
        <div class="agq6-pair-bars">
          <div class="agq6-bar-line">
            <span class="agq6-bar-tag">Real</span>
            <div class="agq6-bar-track"><div class="agq6-bar-fill is-real" style="width:${rw.toFixed(1)}%"></div></div>
            <span class="agq6-bar-num">${escapeHtml(realStr)}</span>
          </div>
          <div class="agq6-bar-line">
            <span class="agq6-bar-tag">Synth</span>
            <div class="agq6-bar-track"><div class="agq6-bar-fill is-synth" style="width:${sw.toFixed(1)}%"></div></div>
            <span class="agq6-bar-num">${escapeHtml(synthStr)}</span>
          </div>
        </div>
        <div class="agq6-delta-box">
          <span class="agq6-delta-val ${diff.cls}">${escapeHtml(diff.text)}</span>
          <span class="agq6-delta-dir">${escapeHtml(diff.dir)}</span>
        </div>
      </div>
    `;
  }

  return `
    <div class="agq6-cmp">
      <div class="agq6-viol-meta">
        <span><strong>Real:</strong> ${escapeHtml(realStr)}</span>
        <span><strong>Synth:</strong> ${escapeHtml(synthStr)}</span>
      </div>
      <div class="agq6-delta-box">
        <span class="agq6-delta-val ${diff.cls}">${escapeHtml(diff.text)}</span>
        <span class="agq6-delta-dir">${escapeHtml(diff.dir)}</span>
      </div>
    </div>
  `;
}

function _agqBuildDrawerCmpHtml(f) {
  const cat = String(f?.gap_category || "");
  const realStr = String(f?.real_measurement ?? "—");
  const synthStr = String(f?.synthetic_measurement ?? "—");
  const realLbl = f?.real_label || "Real data";
  const synthLbl = f?.synth_label || "Synthetic data";
  const rNum = _agqParseNum(realStr);
  const sNum = _agqParseNum(synthStr);
  const diff = _agqFormatDiffCell(f);
  const isPctPair = realStr.includes("%") && synthStr.includes("%");

  if (cat === "Data rule violations") {
    return `<div class="agq3-cmp agq3-cmp-drawer"><div class="agq3-cmp-line"><span class="agq3-viol-tag">${escapeHtml(diff.text)}</span><span class="agq3-cmp-meta">${escapeHtml(realLbl)}: ${escapeHtml(realStr)}</span></div></div>`;
  }
  if (((cat === "Groups less represented" && isPctPair) || cat === "Changed relationships") && rNum !== null && sNum !== null) {
    const absMax = cat === "Changed relationships" ? Math.max(Math.abs(rNum), Math.abs(sNum), 1.0) : Math.max(rNum, sNum, 1);
    const rw = Math.max(2, Math.min(100, (Math.abs(rNum) / absMax) * 100));
    const sw = Math.max(2, Math.min(100, (Math.abs(sNum) / absMax) * 100));
    return `
      <div class="agq3-cmp agq3-cmp-drawer">
        <div class="agq3-bar-row"><span class="agq3-bar-lbl">${escapeHtml(realLbl)}</span><div class="agq3-bar-track"><div class="agq3-bar-fill real" style="width:${rw.toFixed(1)}%"></div></div><span class="agq3-bar-val">${escapeHtml(realStr)}</span></div>
        <div class="agq3-bar-row"><span class="agq3-bar-lbl">${escapeHtml(synthLbl)}</span><div class="agq3-bar-track"><div class="agq3-bar-fill synth" style="width:${sw.toFixed(1)}%"></div></div><span class="agq3-bar-val">${escapeHtml(synthStr)}</span></div>
        <div class="agq3-cmp-foot"><span class="agq3-cmp-meta">Difference (${escapeHtml(diff.dir)})</span><span class="agq3-delta">${escapeHtml(diff.text)}</span></div>
      </div>
    `;
  }
  return `
    <div class="agq3-cmp agq3-cmp-drawer">
      <div class="agq3-cmp-line">
        <span class="agq3-num-pair"><span class="agq3-num-lbl">${escapeHtml(realLbl)}</span> <strong>${escapeHtml(realStr)}</strong> <span class="agq3-arrow">&rarr;</span> <span class="agq3-num-lbl">${escapeHtml(synthLbl)}</span> <strong>${escapeHtml(synthStr)}</strong></span>
        <span class="agq3-delta">${escapeHtml(diff.text)}</span>
      </div>
    </div>
  `;
}

function _agqBannerIconSvg(tone) {
  if (tone === "tone-alert" || tone === "tone-discrepancy") {
    return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="7" x2="12" y2="13"/><circle cx="12" cy="17.5" r="0.9" fill="currentColor"/></svg>`;
  }
  if (tone === "tone-caution") {
    return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="12"/><circle cx="12" cy="16" r="0.8" fill="currentColor"/></svg>`;
  }
  if (tone === "tone-neutral") {
    return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="16"/><circle cx="12" cy="8" r="0.8" fill="currentColor"/></svg>`;
  }
  return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
}

function _agqBindAllModal() {
  if (!_agqAllModalBound) {
    _agqAllModalBound = true;
    const bd = document.getElementById("agqAllFindingsBackdrop");
    const closeBtn = document.getElementById("agqAllFindingsClose");
    const close = () => { if (bd) { bd.style.display = "none"; document.body.style.overflow = ""; } };
    if (closeBtn) closeBtn.addEventListener("click", close);
    if (bd) bd.addEventListener("click", (e) => { if (e.target === bd) close(); });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && bd && bd.style.display === "flex") close();
    });
  }
  if (!_agqScopeToggleBound) {
    _agqScopeToggleBound = true;
    const btn = document.getElementById("btnAgqScopeToggle");
    const body = document.getElementById("agqScopeBody");
    if (btn && body) {
      btn.addEventListener("click", () => {
        const next = btn.getAttribute("aria-expanded") !== "true";
        btn.setAttribute("aria-expanded", String(next));
        body.hidden = !next;
      });
    }
  }
}

function _agqOpenAllFindingsModal(focusCatKey = null) {
  const bd = document.getElementById("agqAllFindingsBackdrop");
  const wrap = document.getElementById("agqAllFindingsTableWrap");
  if (!bd || !wrap) return;

  const prioritized = _agqPrioritizeFindings(_agqLastFindings);
  const groups = AGQ5_CATEGORIES
    .map((m) => ({ meta: m, items: prioritized.filter((f) => f.gap_category === m.key) }))
    .filter((g) => g.items.length > 0);

  wrap.innerHTML = "";

  if (groups.length > 1) {
    const jumps = document.createElement("div");
    jumps.className = "agq6-group-jumps";
    groups.forEach((g) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "agq6-jump-chip";
      chip.innerHTML = `<span class="agq6-cat-dot" style="background:${g.meta.color};"></span><span>${escapeHtml(g.meta.label)}</span><strong>${g.items.length}</strong>`;
      chip.addEventListener("click", () => {
        const el = wrap.querySelector(`[data-cat-section="${CSS.escape(g.meta.key)}"]`);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      jumps.appendChild(chip);
    });
    wrap.appendChild(jumps);
  }

  groups.forEach((g) => {
    const sec = document.createElement("div");
    sec.className = "agq6-modal-group";
    sec.setAttribute("data-cat-section", g.meta.key);
    sec.innerHTML = `
      <div class="agq6-modal-group-head">
        <span class="agq6-modal-group-title"><span class="agq6-cat-dot" style="background:${g.meta.color};"></span>${escapeHtml(g.meta.label)}</span>
        <span class="agq6-modal-group-cnt">${g.items.length} finding${g.items.length === 1 ? "" : "s"}</span>
      </div>
    `;
    const list = document.createElement("div");
    list.className = "agq6-modal-list";
    g.items.forEach((f) => {
      const ev = _agqClassifyEvidence(f);
      const diff = _agqFormatDiffCell(f);
      const realStr = String(f.real_measurement ?? "—");
      const synthStr = String(f.synthetic_measurement ?? "—");
      const row = document.createElement("div");
      row.className = "agq6-modal-row";
      row.setAttribute("role", "button");
      row.setAttribute("tabindex", "0");
      const cmpLabel = g.meta.key === "Data rule violations"
        ? `Real ${realStr} → Synth ${synthStr}`
        : `${realStr} → ${synthStr}`;
      row.innerHTML = `
        <div class="agq6-modal-row-title">${escapeHtml(_agqReadableTitle(f))}</div>
        <div class="agq6-modal-row-cmp">${escapeHtml(cmpLabel)}</div>
        <div class="agq6-modal-row-diff ${diff.cls}">${escapeHtml(diff.text)}</div>
        <div><span class="agq3-ev-tag ${ev.cls}">${escapeHtml(ev.label)}</span></div>
      `;
      const open = () => {
        bd.style.display = "none";
        openAgqFindingModal(f);
      };
      row.addEventListener("click", open);
      row.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
      list.appendChild(row);
    });
    sec.appendChild(list);
    wrap.appendChild(sec);
  });

  bd.style.display = "flex";
  document.body.style.overflow = "hidden";
  if (focusCatKey) {
    requestAnimationFrame(() => {
      const target = wrap.querySelector(`[data-cat-section="${CSS.escape(focusCatKey)}"]`);
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
}

function _agqBuildKeyTakeaway(findings, summary, isPending) {
  if (isPending) {
    return "Run an audit to compare synthetic records against the real reference dataset across all four discrepancy categories.";
  }
  if (!findings || findings.length === 0) {
    return "No discrepancy crossed reporting thresholds in the evaluated categories. This does not guarantee authenticity for untested slices.";
  }
  const ordered = _agqPrioritizeFindings(findings);
  const top = ordered[0];
  const topCat = String(top.gap_category || "");
  const rStr = String(top.real_measurement ?? "—").trim();
  const sStr = String(top.synthetic_measurement ?? "—").trim();
  const diff = _agqFormatDiffCell(top);
  const feat = _agqHumanizeExpr(top.feature_or_group || top.feature || "").replace(/\s*&\s*/, " and ");
  const counts = AGQ5_CATEGORIES
    .map((m) => ({ label: m.label.toLowerCase(), count: findings.filter((f) => f.gap_category === m.key).length }))
    .filter((c) => c.count > 0)
    .sort((a, b) => b.count - a.count);

  let s1;
  if (topCat === "Data rule violations") {
    s1 = `Synthetic data contains ${diff.text} record(s) breaking an expected constraint (${_agqReadableTitle(top)}).`;
  } else if (topCat === "Changed relationships") {
    s1 = `The largest shift is in the relationship between ${feat || "paired features"} (Cramér's V ${rStr} real vs. ${sStr} synthetic, ${diff.text}).`;
  } else if (topCat === "Groups less represented") {
    s1 = top.difference_unit === "years"
      ? `Average ${feat || "feature"} shifts from ${rStr} to ${sStr} years (${diff.text}).`
      : `The largest gap is underrepresentation of ${feat || "a subgroup"} (${rStr} real vs. ${sStr} synthetic, ${diff.text}).`;
  } else {
    s1 = `The leading pattern shift is in ${feat || "a feature"} (${rStr} real vs. ${sStr} synthetic, ${diff.text}).`;
  }

  let s2 = "";
  if (findings.length === 1) {
    s2 = "No other discrepancy categories flagged findings in this audit.";
  } else if (counts.length > 0 && counts[0].count >= Math.ceil(findings.length * 0.5)) {
    s2 = `${counts[0].count} of ${findings.length} flagged items involve ${counts[0].label}.`;
  } else if (counts.length >= 2) {
    s2 = `Findings span ${counts.length} categories, mostly ${counts[0].label} and ${counts[1].label}.`;
  }
  return [s1, s2].filter(Boolean).join(" ");
}

let _agqSummaryJumpBound = false;
let _agqGraphDetails = {};

function _agqShortLabel(raw, maxLen = 10) {
  const s = String(raw || "").trim().replace(/_/g, " ");
  return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s;
}

function _agqCloseGraphDetail() {
  const bd = document.getElementById("agqGraphDetailBackdrop");
  if (!bd) return;
  bd.style.display = "none";
  document.body.style.overflow = "";
}

function _agqOpenGraphDetail(key) {
  const d = _agqGraphDetails[key];
  const bd = document.getElementById("agqGraphDetailBackdrop");
  const titleEl = document.getElementById("agqGraphDetailTitle");
  const eyeEl = document.getElementById("agqGraphDetailEyebrow");
  const bodyEl = document.getElementById("agqGraphDetailBody");
  if (!bd || !bodyEl || !d) return;

  if (eyeEl) eyeEl.textContent = d.eyebrow || "Module 3 · Graph Details";
  if (titleEl) titleEl.textContent = d.title || "Graph Details";

  let tableHtml = "";
  if (Array.isArray(d.rows) && d.rows.length > 0 && Array.isArray(d.cols)) {
    tableHtml = `
      <div class="agq7-gd-block">
        <div class="agq7-gd-k">${escapeHtml(d.tableLabel || "Data Values")}</div>
        <div class="agq7-gd-rows">
          <div class="agq7-gd-row is-head">
            <span>${escapeHtml(d.cols[0])}</span>
            <span class="agq7-gd-r">${escapeHtml(d.cols[1])}</span>
            <span class="agq7-gd-r">${escapeHtml(d.cols[2])}</span>
            <span class="agq7-gd-r">${escapeHtml(d.cols[3])}</span>
          </div>
          ${d.rows.map((r) => `
            <div class="agq7-gd-row">
              <span>${escapeHtml(r[0])}</span>
              <span class="agq7-gd-r">${escapeHtml(r[1])}</span>
              <span class="agq7-gd-r">${escapeHtml(r[2])}</span>
              <span class="agq7-gd-r"><strong>${escapeHtml(r[3])}</strong></span>
            </div>
          `).join("")}
        </div>
      </div>
    `;
  }

  bodyEl.innerHTML = `
    <div class="agq7-gd-block"><div class="agq7-gd-k">What This Graph Measures</div><p class="agq7-gd-v">${escapeHtml(d.measures || "")}</p></div>
    <div class="agq7-gd-block"><div class="agq7-gd-k">Axes</div><p class="agq7-gd-v"><strong>Horizontal (X):</strong> ${escapeHtml(d.xAxis || "—")}<br><strong>Vertical (Y):</strong> ${escapeHtml(d.yAxis || "—")}</p></div>
    ${tableHtml}
    <div class="agq7-gd-block"><div class="agq7-gd-k">Key Observation</div><p class="agq7-gd-v">${escapeHtml(d.observation || "")}</p></div>
    <div class="agq7-gd-block"><div class="agq7-gd-k">Interpretation Limitation</div><p class="agq7-gd-v">${escapeHtml(d.limitation || "")}</p></div>
  `;
  bd.style.display = "flex";
  document.body.style.overflow = "hidden";
}

function _agqBindSummaryJumpCards() {
  if (_agqSummaryJumpBound) return;
  _agqSummaryJumpBound = true;
  document.querySelectorAll("[data-graph-detail]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      _agqOpenGraphDetail(btn.getAttribute("data-graph-detail"));
    });
  });
  const bd = document.getElementById("agqGraphDetailBackdrop");
  document.getElementById("agqGraphDetailClose")?.addEventListener("click", _agqCloseGraphDetail);
  bd?.addEventListener("click", (e) => { if (e.target === bd) _agqCloseGraphDetail(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && bd && bd.style.display === "flex") _agqCloseGraphDetail();
  });
}

function _agqCatIconSvg(catKey) {
  if (catKey === "Groups less represented") {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm7 0a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 19a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1H3v-1zm13.5-4.5c2.5 0 4.5 2 4.5 4.5v1h-4.5v-1c0-1.6-.6-3.1-1.6-4.2.5-.2 1-.3 1.6-.3z"/></svg>`;
  }
  if (catKey === "Different feature patterns") {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><rect x="4" y="10" width="3.6" height="10" rx="1"/><rect x="10.2" y="4" width="3.6" height="16" rx="1"/><rect x="16.4" y="13" width="3.6" height="7" rx="1"/></svg>`;
  }
  if (catKey === "Data rule violations") {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><line x1="12" y1="8" x2="12" y2="12"/><circle cx="12" cy="16" r="0.6" fill="currentColor"/></svg>`;
  }
  return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>`;
}

function _agqRenderDonutSvg(total, segments) {
  const size = 174;
  const cx = 87;
  const cy = 87;
  const r = 70;
  const sw = 24;
  const circ = 2 * Math.PI * r;
  let paths = "";
  if (total <= 0) {
    paths = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#d1d6d2" stroke-width="${sw}"/>`;
  } else {
    let offset = 0;
    const gap = segments.filter((s) => s.count > 0).length > 1 ? 1.8 : 0;
    segments.forEach((s) => {
      if (s.count <= 0) return;
      const len = (s.count / total) * circ;
      const drawLen = Math.max(2, len - gap);
      paths += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}" stroke-width="${sw}" stroke-dasharray="${drawLen.toFixed(2)} ${(circ - drawLen).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})"><title>${escapeHtml(s.label)}: ${s.count}</title></circle>`;
      offset += len;
    });
  }
  return `
    <svg viewBox="0 0 ${size} ${size}" aria-hidden="true">${paths}</svg>
    <div class="agq7-donut-center">
      <div class="agq7-donut-total">${total}</div>
      <div class="agq7-donut-lbl">Total<br>Findings</div>
    </div>
  `;
}

function _agqPillIcon(kind) {
  if (kind === "good") return `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1.1 14.2-3.6-3.6 1.4-1.4 2.2 2.2 4.9-4.9 1.4 1.4-6.3 6.3z"/></svg>`;
  if (kind === "warn" || kind === "alert") return `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>`;
  return "";
}

function _agqSvgDualLine(seriesA, seriesB, xLabels = [], xTitle = "", yTitle = "") {
  const w = 480; const h = 174; const padL = 52; const padR = 16; const padT = 14; const padB = 42;
  const plotW = w - padL - padR; const plotH = h - padT - padB;
  const all = [...seriesA, ...seriesB].filter((v) => typeof v === "number" && Number.isFinite(v));
  if (all.length < 2) return `<span class="agq7-mini-na">No feature similarity scores available</span>`;
  const rawMin = Math.min(...all);
  const rawMax = Math.max(...all, 1.0);
  const min = Math.max(0, Math.floor((rawMin - 0.05) * 10) / 10);
  const max = Math.min(1, Math.ceil(rawMax * 10) / 10);
  const span = Math.max(max - min, 0.1);
  const xAt = (i, n) => padL + (i / Math.max(n - 1, 1)) * plotW;
  const yAt = (v) => padT + (1 - (v - min) / span) * plotH;
  const toPath = (arr) => arr.map((v, i) => `${i === 0 ? "M" : "L"}${xAt(i, arr.length).toFixed(1)},${yAt(v).toFixed(1)}`).join(" ");
  const yTicks = [min, (min + max) / 2, max];
  let g = yTicks.map((t) => `<line x1="${padL}" y1="${yAt(t).toFixed(1)}" x2="${w - padR}" y2="${yAt(t).toFixed(1)}" stroke="#ece7dc" stroke-width="1"/><text x="${padL - 7}" y="${(yAt(t) + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="#5e6f66">${t.toFixed(2)}</text>`).join("");
  g += `<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#cfd6d1"/><line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="#cfd6d1"/>`;
  g += `<path d="${toPath(seriesB)}" fill="none" stroke="#829d8d" stroke-width="1.8" stroke-dasharray="4 3"/>`;
  g += `<path d="${toPath(seriesA)}" fill="none" stroke="#124532" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>`;
  seriesA.forEach((v, i) => { g += `<circle cx="${xAt(i, seriesA.length).toFixed(1)}" cy="${yAt(v).toFixed(1)}" r="2.8" fill="#124532"/>`; });
  xLabels.forEach((lbl, i) => {
    if (xLabels.length <= 7 || i % 2 === 0 || i === xLabels.length - 1) {
      g += `<text x="${xAt(i, xLabels.length).toFixed(1)}" y="${padT + plotH + 14}" text-anchor="middle" font-size="9.5" fill="#52645a">${escapeHtml(_agqShortLabel(lbl, 9))}</text>`;
    }
  });
  if (xTitle) g += `<text x="${(padL + plotW / 2).toFixed(1)}" y="${h - 6}" text-anchor="middle" font-size="10" font-weight="600" fill="#3a4f44">${escapeHtml(xTitle)}</text>`;
  if (yTitle) g += `<text transform="translate(13 ${(padT + plotH / 2).toFixed(1)}) rotate(-90)" text-anchor="middle" font-size="10" font-weight="600" fill="#3a4f44">${escapeHtml(yTitle)}</text>`;
  return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${escapeHtml(yTitle)} by ${escapeHtml(xTitle)}">${g}</svg>`;
}

function _agqSvgGroupedBars(pairs, xLabels = [], xTitle = "", yTitle = "", fmtTick = (v) => `${v}`) {
  const w = 480; const h = 174; const padL = 52; const padR = 16; const padT = 14; const padB = 42;
  const plotW = w - padL - padR; const plotH = h - padT - padB;
  if (!pairs || pairs.length === 0) return `<span class="agq7-mini-na">No data available for this comparison</span>`;
  const maxV = Math.max(...pairs.flatMap((p) => [p.r, p.s]), 1);
  const slot = plotW / pairs.length;
  const bw = Math.min(22, Math.max(8, slot * 0.28));
  const yTicks = [0, maxV / 2, maxV];
  let g = yTicks.map((t) => {
    const y = padT + (1 - t / maxV) * plotH;
    return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="#ece7dc" stroke-width="1"/><text x="${padL - 7}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="#5e6f66">${escapeHtml(fmtTick(t))}</text>`;
  }).join("");
  g += `<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#cfd6d1"/><line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="#cfd6d1"/>`;
  pairs.forEach((p, i) => {
    const cx = padL + i * slot + slot / 2;
    const rh = Math.max(p.r > 0 ? 3 : 0, (p.r / maxV) * plotH);
    const sh = Math.max(p.s > 0 ? 3 : 0, (p.s / maxV) * plotH);
    g += `<rect x="${(cx - bw - 2).toFixed(1)}" y="${(padT + plotH - rh).toFixed(1)}" width="${bw}" height="${rh.toFixed(1)}" rx="2" fill="#124532"/>`;
    g += `<rect x="${(cx + 2).toFixed(1)}" y="${(padT + plotH - sh).toFixed(1)}" width="${bw}" height="${sh.toFixed(1)}" rx="2" fill="#8faea0"/>`;
    g += `<text x="${cx.toFixed(1)}" y="${padT + plotH + 14}" text-anchor="middle" font-size="9.5" fill="#52645a">${escapeHtml(_agqShortLabel(xLabels[i] || `G${i + 1}`, 12))}</text>`;
  });
  if (xTitle) g += `<text x="${(padL + plotW / 2).toFixed(1)}" y="${h - 6}" text-anchor="middle" font-size="10" font-weight="600" fill="#3a4f44">${escapeHtml(xTitle)}</text>`;
  if (yTitle) g += `<text transform="translate(13 ${(padT + plotH / 2).toFixed(1)}) rotate(-90)" text-anchor="middle" font-size="10" font-weight="600" fill="#3a4f44">${escapeHtml(yTitle)}</text>`;
  return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${escapeHtml(yTitle)} by ${escapeHtml(xTitle)}">${g}</svg>`;
}

function _agqSvgDensityCurves(arrR, arrS, xLabels = [], xTitle = "", yTitle = "") {
  const w = 480; const h = 174; const padL = 52; const padR = 16; const padT = 14; const padB = 42;
  const plotW = w - padL - padR; const plotH = h - padT - padB;
  if (!arrR || !arrS || arrR.length < 2 || arrS.length < 2) return `<span class="agq7-mini-na">No distribution data available</span>`;
  const maxV = Math.max(...arrR, ...arrS, 1);
  const yTicks = [0, maxV / 2, maxV];
  let g = yTicks.map((t) => {
    const y = padT + (1 - t / maxV) * plotH;
    return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="#ece7dc" stroke-width="1"/><text x="${padL - 7}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="#5e6f66">${t.toFixed(t >= 10 ? 0 : 1)}</text>`;
  }).join("");
  g += `<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#cfd6d1"/><line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="#cfd6d1"/>`;
  const buildSmooth = (arr) => {
    const pts = arr.map((v, i) => [padL + (i / Math.max(arr.length - 1, 1)) * plotW, padT + plotH - (Math.max(0, v) / maxV) * plotH]);
    let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
    for (let i = 1; i < pts.length; i++) {
      const mx = ((pts[i - 1][0] + pts[i][0]) / 2).toFixed(1);
      d += ` Q${pts[i - 1][0].toFixed(1)},${pts[i - 1][1].toFixed(1)} ${mx},${((pts[i - 1][1] + pts[i][1]) / 2).toFixed(1)}`;
    }
    const last = pts[pts.length - 1];
    d += ` L${last[0].toFixed(1)},${last[1].toFixed(1)}`;
    return { line: d, area: `${d} L${last[0].toFixed(1)},${(padT + plotH).toFixed(1)} L${pts[0][0].toFixed(1)},${(padT + plotH).toFixed(1)} Z` };
  };
  const r = buildSmooth(arrR); const s = buildSmooth(arrS);
  g += `<path d="${s.area}" fill="rgba(130, 157, 141, 0.24)"/><path d="${s.line}" fill="none" stroke="#829d8d" stroke-width="2"/>`;
  g += `<path d="${r.area}" fill="rgba(18, 69, 50, 0.14)"/><path d="${r.line}" fill="none" stroke="#124532" stroke-width="2.1"/>`;
  const step = Math.max(1, Math.ceil(xLabels.length / 6));
  xLabels.forEach((lbl, i) => {
    if (i % step === 0 || i === xLabels.length - 1) {
      const x = padL + (i / Math.max(xLabels.length - 1, 1)) * plotW;
      g += `<text x="${x.toFixed(1)}" y="${padT + plotH + 14}" text-anchor="middle" font-size="9.5" fill="#52645a">${escapeHtml(_agqShortLabel(lbl, 9))}</text>`;
    }
  });
  if (xTitle) g += `<text x="${(padL + plotW / 2).toFixed(1)}" y="${h - 6}" text-anchor="middle" font-size="10" font-weight="600" fill="#3a4f44">${escapeHtml(xTitle)}</text>`;
  if (yTitle) g += `<text transform="translate(13 ${(padT + plotH / 2).toFixed(1)}) rotate(-90)" text-anchor="middle" font-size="10" font-weight="600" fill="#3a4f44">${escapeHtml(yTitle)}</text>`;
  return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${escapeHtml(yTitle)} by ${escapeHtml(xTitle)}">${g}</svg>`;
}

function _agqSvgDotSeries(realVals, synthVals, xLabels = [], xTitle = "", yTitle = "") {
  const w = 480; const h = 174; const padL = 52; const padR = 20; const padT = 14; const padB = 42;
  const plotW = w - padL - padR; const plotH = h - padT - padB;
  const rArr = realVals.filter((v) => typeof v === "number" && Number.isFinite(v));
  const sArr = synthVals.filter((v) => typeof v === "number" && Number.isFinite(v));
  if (rArr.length < 2 || sArr.length < 2) return `<span class="agq7-mini-na">Predictive evaluation unavailable</span>`;
  const maxV = Math.max(...rArr, ...sArr, 1.0);
  const minV = Math.min(...rArr, ...sArr, 0);
  const span = Math.max(maxV - minV, 0.1);
  const xAt = (i, n) => padL + (i / Math.max(n - 1, 1)) * plotW;
  const yAt = (v) => padT + (1 - (v - minV) / span) * plotH;
  const yTicks = [minV, (minV + maxV) / 2, maxV];
  let g = yTicks.map((t) => `<line x1="${padL}" y1="${yAt(t).toFixed(1)}" x2="${w - padR}" y2="${yAt(t).toFixed(1)}" stroke="#ece7dc" stroke-width="1"/><text x="${padL - 7}" y="${(yAt(t) + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="#5e6f66">${t.toFixed(2)}</text>`).join("");
  g += `<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#cfd6d1"/><line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="#cfd6d1"/>`;
  const rp = rArr.map((v, i) => [xAt(i, rArr.length), yAt(v)]);
  const sp = sArr.map((v, i) => [xAt(i, sArr.length), yAt(v)]);
  const lp = (pts) => pts.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  g += `<path d="${lp(sp)}" fill="none" stroke="#829d8d" stroke-width="2" stroke-dasharray="4 3"/><path d="${lp(rp)}" fill="none" stroke="#124532" stroke-width="2.2"/>`;
  sp.forEach((p) => { g += `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3.6" fill="#829d8d"/>`; });
  rp.forEach((p) => { g += `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3.8" fill="#124532"/>`; });
  xLabels.forEach((lbl, i) => { g += `<text x="${xAt(i, xLabels.length).toFixed(1)}" y="${padT + plotH + 14}" text-anchor="middle" font-size="10" fill="#52645a">${escapeHtml(lbl)}</text>`; });
  if (xTitle) g += `<text x="${(padL + plotW / 2).toFixed(1)}" y="${h - 6}" text-anchor="middle" font-size="10" font-weight="600" fill="#3a4f44">${escapeHtml(xTitle)}</text>`;
  if (yTitle) g += `<text transform="translate(13 ${(padT + plotH / 2).toFixed(1)}) rotate(-90)" text-anchor="middle" font-size="10" font-weight="600" fill="#3a4f44">${escapeHtml(yTitle)}</text>`;
  return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${escapeHtml(yTitle)} by ${escapeHtml(xTitle)}">${g}</svg>`;
}

function _sanitizeUserReason(raw, fallback) {
  if (!raw) return fallback;
  const txt = String(raw).trim();
  if (!txt) return fallback;
  const low = txt.toLowerCase();
  if (/traceback|keyerror|valueerror|typeerror|attributeerror|indexerror|runtimeerror|file "|http error \d{3}/.test(low)) {
    return fallback;
  }
  return txt.length > 220 ? `${txt.slice(0, 217).trimEnd()}...` : txt;
}

function _buildUnavailableMeta(moduleLabel, payload, err = null, isPendingAudit = false) {
  const src = (payload && typeof payload === "object") ? payload : (err?.data && typeof err.data === "object" ? err.data : {});
  const st = String(src.status || "").toLowerCase();
  const code = String(src.reason_code || "").toLowerCase();

  if (code === "audit_not_executed" || isPendingAudit || st === "pending_audit" || st === "not_executed") {
    return {
      tone: "neutral",
      pill: "Not Run",
      statusLabel: src.status_label || "Evaluation Not Performed",
      reason: _sanitizeUserReason(src.reason || src.message, `The audit has not been executed yet, so ${moduleLabel.toLowerCase()} results are not available.`),
      requiredAction: src.required_action || "Run the audit from the workflow to generate these results.",
    };
  }
  if (st === "failed" || st === "error" || code === "evaluation_failed" || code === "prerequisite_failed") {
    return {
      tone: "failed",
      pill: "Failed",
      statusLabel: src.status_label || "Evaluation Failed",
      reason: _sanitizeUserReason(src.reason || src.message, `${moduleLabel} could not be completed due to a processing error.`),
      requiredAction: src.required_action || "Review the dataset and validation report, then re-run the audit.",
    };
  }
  if (st === "skipped" || code === "evaluation_skipped") {
    return {
      tone: "neutral",
      pill: "Skipped",
      statusLabel: src.status_label || "Evaluation Skipped",
      reason: _sanitizeUserReason(src.reason || src.message, `${moduleLabel} was skipped for this audit configuration.`),
      requiredAction: src.required_action || null,
    };
  }
  if (st === "ineligible" || code === "target_ineligible") {
    return {
      tone: "neutral",
      pill: "Ineligible",
      statusLabel: src.status_label || "Target Ineligible",
      reason: _sanitizeUserReason(src.reason || src.message, `The selected outcome variable did not meet the requirements for ${moduleLabel.toLowerCase()}.`),
      requiredAction: src.required_action || "Select a binary outcome column with exactly two distinct non-null classes in real data (Module 4 currently supports binary classification only).",
    };
  }
  if (code === "no_eligible_target") {
    return {
      tone: "neutral",
      pill: "Unavailable",
      statusLabel: src.status_label || "Unavailable — No Eligible Target",
      reason: _sanitizeUserReason(src.reason || src.message, "Predictive evaluation could not be performed because no eligible target variable was identified in this dataset."),
      requiredAction: src.required_action || "Include a meaningful outcome column with usable predictive features if predictive evaluation is needed.",
    };
  }
  if (code === "missing_datasets") {
    return {
      tone: "neutral",
      pill: "Missing Data",
      statusLabel: src.status_label || "Missing Required Dataset",
      reason: _sanitizeUserReason(src.reason || src.message, "The reference or synthetic dataset required for this analysis is missing from this session."),
      requiredAction: src.required_action || "Upload both datasets before running the audit.",
    };
  }
  if (code === "no_findings") {
    return {
      tone: "clear",
      pill: "No Flags",
      statusLabel: src.status_label || "Completed — No Reportable Findings",
      reason: _sanitizeUserReason(src.reason || src.message, `${moduleLabel} completed without detecting discrepancies exceeding reporting thresholds.`),
      requiredAction: null,
    };
  }
  return {
    tone: "neutral",
    pill: "Unavailable",
    statusLabel: src.status_label || "Results Unavailable",
    reason: _sanitizeUserReason(src.reason || src.message || err?.message, `${moduleLabel} results were not generated or are not currently available for this session.`),
    requiredAction: src.required_action || null,
  };
}

function _renderMiniUnavailableBox(meta) {
  const toneCls = meta.tone === "failed" ? "is-failed" : (meta.tone === "clear" ? "is-clear" : "");
  const actionHtml = meta.requiredAction
    ? `<p class="agq7-mini-unavail-action"><strong>Required Action:</strong> ${escapeHtml(meta.requiredAction)}</p>`
    : "";
  return `
    <div class="agq7-mini-unavail ${toneCls}">
      <div class="agq7-mini-unavail-status">${escapeHtml(meta.statusLabel)}</div>
      <p class="agq7-mini-unavail-reason">${escapeHtml(meta.reason)}</p>
      ${actionHtml}
    </div>
  `;
}

async function _agqLoadDetailedSummaryStrip(sessionId, loadSeq, m3Findings, nConf, isPending, summary = {}) {
  _agqGraphDetails = {};
  const setLegend = (id, items) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.innerHTML = items.map((it) => `<span class="agq7-ml-item"><i class="agq7-ml-swatch ${it.cls || ""}" style="background:${it.color};"></i>${escapeHtml(it.label)}</span>`).join("");
  };
  const setHint = (id, text) => {
    const el = document.getElementById(id);
    if (el) el.textContent = text || "";
  };

  // Card 3: Authenticity Gaps (already-loaded live M3 data)
  const m3ChartEl = document.getElementById("agqMiniM3Chart");
  const m3PillEl = document.getElementById("agqMiniM3Pill");
  const m3DescEl = document.getElementById("agqMiniM3Desc");
  if (m3ChartEl && m3PillEl) {
    const withChart = (m3Findings || []).find((f) => {
      const cd = f?.chart_data;
      const rr = Array.isArray(cd?.real_percentages) ? cd.real_percentages : cd?.real_data;
      const ss = Array.isArray(cd?.synthetic_percentages) ? cd.synthetic_percentages : cd?.synthetic_data;
      return Array.isArray(rr) && Array.isArray(ss) && rr.length >= 3 && ss.length >= 3;
    });
    if (withChart) {
      const cd = withChart.chart_data;
      const hasPct = Array.isArray(cd.real_percentages) && Array.isArray(cd.synthetic_percentages);
      const labels = (Array.isArray(cd.labels) ? cd.labels : []).slice(0, 12);
      const rr = (hasPct ? cd.real_percentages : cd.real_data).slice(0, 12);
      const ss = (hasPct ? cd.synthetic_percentages : cd.synthetic_data).slice(0, 12);
      const unitTxt = hasPct ? "Share (%)" : (cd.unit || "Value");
      const rawFeat = _agqHumanizeExpr(withChart.feature_or_group || withChart.feature || "");
      const featLbl = rawFeat || _agqReadableTitle(withChart);
      if (m3DescEl) m3DescEl.textContent = `Real vs. synthetic distribution for ${featLbl}.`;
      setLegend("agqMiniM3Legend", [
        { label: "Real dataset", color: "#124532" },
        { label: "Synthetic dataset", color: "#829d8d" },
      ]);
      m3ChartEl.innerHTML = _agqSvgDensityCurves(rr, ss, labels, `${featLbl} bins / categories`, unitTxt);
      setHint("agqMiniM3Hint", `Leading finding: ${_agqReadableTitle(withChart)}`);
      const rows = labels.slice(0, 8).map((l, i) => [String(l), `${Number(rr[i] ?? 0).toFixed(1)}${hasPct ? "%" : ""}`, `${Number(ss[i] ?? 0).toFixed(1)}${hasPct ? "%" : ""}`, `${(Number(ss[i] ?? 0) - Number(rr[i] ?? 0) > 0 ? "+" : "")}${(Number(ss[i] ?? 0) - Number(rr[i] ?? 0)).toFixed(1)}`]);
      _agqGraphDetails.m3 = {
        eyebrow: "Module 3 · Authenticity Gaps",
        title: "Authenticity Gaps — Distribution Comparison",
        measures: `Compares real and synthetic values for the highest-priority finding with binned distribution data (${_agqReadableTitle(withChart)}).`,
        xAxis: `Bins or categories of ${featLbl}.`,
        yAxis: hasPct ? "Share of records in each bin (%)." : `Measurement value (${unitTxt}).`,
        tableLabel: "Plotted Distribution Values",
        cols: ["Bin / Category", "Real", "Synthetic", "Diff"],
        rows,
        observation: String(withChart.how_different_summary || withChart.what_did_we_find || `${featLbl} shows an observed real-versus-synthetic gap.`),
        limitation: "Shows one leading finding as a visual summary; use View All Findings to inspect every discrepancy.",
      };
    } else if ((m3Findings || []).length > 0) {
      const catPairs = AGQ5_CATEGORIES.map((m) => ({
        label: m.label.split(" ")[0],
        full: m.label,
        r: m3Findings.filter((f) => f.gap_category === m.key).length,
        s: m3Findings.filter((f) => f.gap_category === m.key && _agqClassifyEvidence(f).key === "confirmed").length,
      }));
      if (m3DescEl) m3DescEl.textContent = "Total flagged findings compared with confirmed discrepancies by category.";
      setLegend("agqMiniM3Legend", [
        { label: "Total findings", color: "#124532", cls: "is-bar" },
        { label: "Confirmed", color: "#8faea0", cls: "is-bar" },
      ]);
      m3ChartEl.innerHTML = _agqSvgGroupedBars(catPairs, catPairs.map((c) => c.label), "Discrepancy Categories", "Findings", (v) => `${Math.round(v)}`);
      setHint("agqMiniM3Hint", `${m3Findings.length} total findings · ${nConf} confirmed`);
      _agqGraphDetails.m3 = {
        eyebrow: "Module 3 · Authenticity Gaps",
        title: "Authenticity Gaps — Category Breakdown",
        measures: "Compares total flagged items against statistically confirmed discrepancies in each Module 3 category.",
        xAxis: "The four Module 3 discrepancy categories.",
        yAxis: "Number of findings.",
        tableLabel: "Counts by Category",
        cols: ["Category", "Total", "Confirmed", "Review"],
        rows: catPairs.map((c) => [c.full, String(c.r), String(c.s), String(c.r - c.s)]),
        observation: `${nConf} of ${m3Findings.length} flagged finding(s) met confirmatory evidence criteria.`,
        limitation: "Categories with 0 findings reflect no flags within evaluated rules and thresholds, not a universal guarantee.",
      };
    } else {
      const m3Meta = isPending
        ? _buildUnavailableMeta("Authenticity Gaps", { status: "not_executed", reason_code: "audit_not_executed" }, null, true)
        : _buildUnavailableMeta("Authenticity Gaps", {
            status_label: "Completed — No Reportable Findings",
            reason_code: "no_findings",
            reason: "Evaluation completed without detecting discrepancies exceeding reporting thresholds in the examined categories.",
          });
      m3ChartEl.innerHTML = _renderMiniUnavailableBox(m3Meta);
      setLegend("agqMiniM3Legend", []);
      setHint("agqMiniM3Hint", "");
      _agqGraphDetails.m3 = {
        eyebrow: "Module 3 · Authenticity Gaps",
        title: "Authenticity Gaps",
        measures: "Distribution comparison across real and synthetic discrepancies detected by Module 3.",
        xAxis: "Evaluated categories or bins.",
        yAxis: "Measured share or count.",
        observation: m3Meta.reason,
        limitation: isPending
          ? "Results will appear after running the audit."
          : "Absence of flags does not establish authenticity for unexamined columns or external constraints.",
      };
    }
    const hasViol = (m3Findings || []).some((f) => f.gap_category === "Data rule violations");
    if (isPending) {
      m3PillEl.className = "agq7-mini-pill is-neutral"; m3PillEl.textContent = "Pending";
    } else if (hasViol) {
      m3PillEl.className = "agq7-mini-pill is-alert"; m3PillEl.innerHTML = `${_agqPillIcon("alert")}<span>Rule Violations</span>`;
    } else if (nConf > 0) {
      m3PillEl.className = "agq7-mini-pill is-warn"; m3PillEl.innerHTML = `${_agqPillIcon("warn")}<span>Key Differences</span>`;
    } else if ((m3Findings || []).length > 0) {
      m3PillEl.className = "agq7-mini-pill is-warn"; m3PillEl.innerHTML = `${_agqPillIcon("warn")}<span>Review Items</span>`;
    } else {
      m3PillEl.className = "agq7-mini-pill is-good"; m3PillEl.innerHTML = `${_agqPillIcon("good")}<span>No Flags</span>`;
    }
  }

  // Parallel live fetches for Modules 1, 2, and 4
  const [m1Res, m2Res, m4Res] = await Promise.allSettled([
    API.getGlobalFidelity(sessionId),
    API.getLocalGaps({ session_id: sessionId, page_size: 6 }),
    API.getControlledUtility(sessionId),
  ]);
  if (loadSeq !== _agqLoadSeq) return;

  // Card 1: Statistical Similarity (Module 1)
  const m1ChartEl = document.getElementById("agqMiniM1Chart");
  const m1PillEl = document.getElementById("agqMiniM1Pill");
  if (m1ChartEl && m1PillEl) {
    if (m1Res.status === "fulfilled" && m1Res.value && !m1Res.value.error) {
      const m1 = m1Res.value;
      const numM = Array.isArray(m1.numerical_metrics) ? m1.numerical_metrics : [];
      const catM = Array.isArray(m1.categorical_metrics) ? m1.categorical_metrics : [];
      const entries = [
        ...catM.slice(0, 4).map((x) => ({ col: x.column, kind: "Categorical (1−TVD)", sim: typeof x.tvd === "number" ? Math.max(0, 1 - x.tvd) : null, dist: x.tvd })),
        ...numM.slice(0, 4).map((x) => ({ col: x.column, kind: "Numeric (1−Wₙₒᵣₘ)", sim: typeof x.normalized_wasserstein_distance === "number" ? Math.max(0, 1 - x.normalized_wasserstein_distance) : null, dist: x.normalized_wasserstein_distance })),
      ].filter((e) => e.sim !== null);
      const gfiScore = m1.global_fidelity_index?.score;
      if (entries.length >= 2) {
        setLegend("agqMiniM1Legend", [
          { label: "Feature similarity", color: "#124532" },
          { label: "0.90 reference line", color: "#829d8d", cls: "is-dashed" },
        ]);
        m1ChartEl.innerHTML = _agqSvgDualLine(entries.map((e) => e.sim), entries.map(() => 0.90), entries.map((e) => e.col), "Evaluated Features", "Similarity (0–1)");
        setHint("agqMiniM1Hint", typeof gfiScore === "number" ? `Global Fidelity Index: ${gfiScore.toFixed(1)} / 100` : `${entries.length} sampled features shown`);
      } else {
        setLegend("agqMiniM1Legend", []);
        m1ChartEl.innerHTML = `<span class="agq7-mini-na">No feature similarity scores available</span>`;
        setHint("agqMiniM1Hint", typeof gfiScore === "number" ? `Global Fidelity Index: ${gfiScore.toFixed(1)} / 100` : "");
      }
      const lowest = entries.length > 0 ? [...entries].sort((a, b) => a.sim - b.sim)[0] : null;
      _agqGraphDetails.m1 = {
        eyebrow: "Module 1 · Statistical Similarity",
        title: "Statistical Similarity — Per-Feature Match",
        measures: "Plots how closely individual categorical and numeric features in the synthetic dataset match the real reference dataset (higher means closer overall distribution match).",
        xAxis: "Sample of evaluated dataset features (up to 4 categorical and 4 numeric).",
        yAxis: "Similarity score from 0 to 1 (computed as 1 − TVD for categorical or 1 − normalized Wasserstein distance for numeric features).",
        tableLabel: "Plotted Feature Similarities",
        cols: ["Feature", "Type", "Distance", "Similarity"],
        rows: entries.map((e) => [e.col, e.kind.split(" ")[0], Number(e.dist).toFixed(3), Number(e.sim).toFixed(3)]),
        observation: typeof gfiScore === "number"
          ? `Global Fidelity Index is ${gfiScore.toFixed(1)} / 100.${lowest ? ` Lowest plotted feature match is "${lowest.col}" (${lowest.sim.toFixed(3)}).` : ""}`
          : (lowest ? `Lowest plotted feature match is "${lowest.col}" (${lowest.sim.toFixed(3)}).` : "Insufficient feature scores to summarize."),
        limitation: "Global similarity averages across features and can hide missing subgroups, broken correlations, or rule violations.",
      };
      if (typeof gfiScore === "number") {
        if (gfiScore >= 85) {
          m1PillEl.className = "agq7-mini-pill is-good"; m1PillEl.innerHTML = `${_agqPillIcon("good")}<span>Good Match</span>`;
        } else if (gfiScore >= 65) {
          m1PillEl.className = "agq7-mini-pill is-warn"; m1PillEl.innerHTML = `${_agqPillIcon("warn")}<span>Moderate</span>`;
        } else {
          m1PillEl.className = "agq7-mini-pill is-alert"; m1PillEl.innerHTML = `${_agqPillIcon("alert")}<span>Low Match</span>`;
        }
      } else {
        m1PillEl.className = "agq7-mini-pill is-neutral"; m1PillEl.textContent = "Computed";
      }
    } else {
      setLegend("agqMiniM1Legend", []); setHint("agqMiniM1Hint", "");
      const m1Err = m1Res.status === "rejected" ? m1Res.reason : null;
      const m1Val = m1Res.status === "fulfilled" ? m1Res.value : null;
      const m1Meta = _buildUnavailableMeta("Statistical Similarity", m1Val, m1Err, isPending);
      m1ChartEl.innerHTML = _renderMiniUnavailableBox(m1Meta);
      m1PillEl.className = "agq7-mini-pill is-neutral"; m1PillEl.textContent = m1Meta.pill;
      _agqGraphDetails.m1 = { eyebrow: "Module 1 · Statistical Similarity", title: "Statistical Similarity", measures: "Per-feature similarity between real and synthetic data.", xAxis: "Features", yAxis: "Similarity (0–1)", observation: m1Meta.reason, limitation: m1Meta.requiredAction || "Run a complete audit to inspect statistical similarity." };
    }
  }

  // Card 2: Representation (Module 2)
  const m2ChartEl = document.getElementById("agqMiniM2Chart");
  const m2PillEl = document.getElementById("agqMiniM2Pill");
  if (m2ChartEl && m2PillEl) {
    if (m2Res.status === "fulfilled" && m2Res.value && Array.isArray(m2Res.value.items) && m2Res.value.items.length > 0) {
      const items = m2Res.value.items.slice(0, 6);
      const pairs = items.map((it) => ({
        r: typeof it.reference_prevalence === "number" ? it.reference_prevalence * 100 : 0,
        s: typeof it.synthetic_prevalence === "number" ? it.synthetic_prevalence * 100 : 0,
      }));
      const xLbls = items.map((_, i) => `G${i + 1}`);
      setLegend("agqMiniM2Legend", [
        { label: "Real share (%)", color: "#124532", cls: "is-bar" },
        { label: "Synthetic share (%)", color: "#8faea0", cls: "is-bar" },
      ]);
      m2ChartEl.innerHTML = _agqSvgGroupedBars(pairs, xLbls, "Top Flagged Subgroups (G1–G" + items.length + ")", "Share (%)", (v) => `${Math.round(v)}%`);
      const _isConfirmedGapStatus = (stVal) => {
        const s = String(stVal || "").toLowerCase();
        if (!s || s.includes("equivalence") || s.includes("equivalent") || s.includes("indeterminate") || s.includes("unsupported") || s.includes("descriptive")) {
          return false;
        }
        return s.includes("divergence") || s.includes("missing") || s.includes("underrepresented") || s.includes("overrepresented") || s.includes("novel");
      };
      const nGapBars = items.filter((it) => _isConfirmedGapStatus(it.status)).length;
      const totSg = typeof m2Res.value.total === "number" ? m2Res.value.total : items.length;
      setHint("agqMiniM2Hint", `Showing top ${items.length} of ${totSg.toLocaleString()} evaluated subgroups`);
      _agqGraphDetails.m2 = {
        eyebrow: "Module 2 · Representation",
        title: "Representation — Real vs. Synthetic Subgroup Shares",
        measures: "Compares how often the largest-gap subgroups appear in the real dataset versus the synthetic dataset.",
        xAxis: `Top ${items.length} subgroups labeled G1–G${items.length}, listed in the table below.`,
        yAxis: "Share of records in each dataset (%).",
        tableLabel: "Subgroup Key (G1–G" + items.length + ")",
        cols: ["Subgroup", "Real %", "Synth %", "Diff (pp)"],
        rows: items.map((it, i) => {
          const rp = (Number(it.reference_prevalence || 0) * 100);
          const sp = (Number(it.synthetic_prevalence || 0) * 100);
          const d = sp - rp;
          return [`G${i + 1}: ${_agqHumanizeExpr(it.description || it.id || "")}`, `${rp.toFixed(1)}%`, `${sp.toFixed(1)}%`, `${d > 0 ? "+" : ""}${d.toFixed(1)}`];
        }),
        observation: `${nGapBars} of the ${items.length} displayed subgroups show statistically supported representation gaps (missing, underrepresented, overrepresented, novel, or divergent).`,
        limitation: "Displays only the top-ranked subgroups from Module 2; rare or untested intersections may also differ.",
      };
      const hasDescriptiveDiff = items.some((it) => Math.abs(Number(it.reference_prevalence || 0) - Number(it.synthetic_prevalence || 0)) >= 0.05);
      if (nGapBars === 0 && !hasDescriptiveDiff) {
        m2PillEl.className = "agq7-mini-pill is-good"; m2PillEl.innerHTML = `${_agqPillIcon("good")}<span>No Gaps</span>`;
      } else if (nGapBars === 0 && hasDescriptiveDiff) {
        m2PillEl.className = "agq7-mini-pill is-neutral"; m2PillEl.innerHTML = `${_agqPillIcon("warn")}<span>Needs Review</span>`;
      } else if (nGapBars <= 2) {
        m2PillEl.className = "agq7-mini-pill is-warn"; m2PillEl.innerHTML = `${_agqPillIcon("warn")}<span>Minor Gaps</span>`;
      } else {
        m2PillEl.className = "agq7-mini-pill is-warn"; m2PillEl.innerHTML = `${_agqPillIcon("warn")}<span>Gaps Found</span>`;
      }
    } else {
      setLegend("agqMiniM2Legend", []); setHint("agqMiniM2Hint", "");
      const m2Err = m2Res.status === "rejected" ? m2Res.reason : null;
      const m2Val = m2Res.status === "fulfilled" ? m2Res.value : null;
      const m2Meta = (!isPending && m2Res.status === "fulfilled" && m2Val && m2Val.has_active_audit !== false && Array.isArray(m2Val.items) && m2Val.items.length === 0)
        ? _buildUnavailableMeta("Representation", { status_label: "Completed — No Subgroups Reported", reason_code: "no_findings", reason: "Subgroup screening completed without reportable segments matching current filters." })
        : _buildUnavailableMeta("Representation", m2Val, m2Err, isPending);
      m2ChartEl.innerHTML = _renderMiniUnavailableBox(m2Meta);
      m2PillEl.className = "agq7-mini-pill is-neutral"; m2PillEl.textContent = m2Meta.pill;
      _agqGraphDetails.m2 = { eyebrow: "Module 2 · Representation", title: "Representation", measures: "Subgroup prevalence comparison between real and synthetic datasets.", xAxis: "Subgroups", yAxis: "Share (%)", observation: m2Meta.reason, limitation: m2Meta.requiredAction || "Requires shared columns eligible for subgroup analysis." };
    }
  }

  // Card 4: Predictive Utility (Module 4)
  const m4ChartEl = document.getElementById("agqMiniM4Chart");
  const m4PillEl = document.getElementById("agqMiniM4Pill");
  if (m4ChartEl && m4PillEl) {
    if (m4Res.status === "fulfilled" && m4Res.value) {
      const m4 = m4Res.value;
      const tr = m4.trtr_baseline || m4.real_benchmark_trtr || null;
      const ts = m4.tstr_synthetic || m4.synthetic_baseline_tstr || null;
      const st = String(m4.status || "").toLowerCase();
      if (tr && ts && st !== "unavailable" && st !== "ineligible" && st !== "skipped") {
        const names = ["Bal. Acc", "Macro F1", "ROC-AUC", "PR-AUC"];
        const rArr = m4.trtr_baseline
          ? [tr.balanced_accuracy, tr.macro_f1, tr.roc_auc, tr.pr_auc]
          : [tr.balanced_accuracy_mean, tr.macro_f1_mean, tr.roc_auc_mean, tr.pr_auc_mean];
        const sArr = m4.tstr_synthetic
          ? [ts.balanced_accuracy, ts.macro_f1, ts.roc_auc, ts.pr_auc]
          : [ts.balanced_accuracy_mean, ts.macro_f1_mean, ts.roc_auc_mean, ts.pr_auc_mean];
        const pairs = names.map((nm, i) => ({ nm, r: rArr[i], s: sArr[i] })).filter((p) => typeof p.r === "number" && typeof p.s === "number");
        if (pairs.length >= 2) {
          setLegend("agqMiniM4Legend", [
            { label: "Real-trained (TRTR)", color: "#124532" },
            { label: "Synthetic-trained (TSTR)", color: "#829d8d", cls: "is-dashed" },
          ]);
          m4ChartEl.innerHTML = _agqSvgDotSeries(pairs.map((p) => p.r), pairs.map((p) => p.s), pairs.map((p) => p.nm), "Evaluation Metrics", "Score (0–1)");
          const tgt = m4.target_column || "y";
          setHint("agqMiniM4Hint", `Target: ${tgt}${typeof tr.test_samples === "number" ? ` · ${tr.test_samples.toLocaleString()} held-out real records` : ""}`);
          const diffs = pairs.map((p) => p.s - p.r);
          const higher = diffs.filter((d) => d > 0.005).length;
          const lower = diffs.filter((d) => d < -0.005).length;
          let obsStr = "Synthetic-trained and real-trained models performed similarly across evaluated metrics.";
          if (lower === pairs.length) obsStr = "Synthetic-trained model scored lower than the real-trained baseline across all evaluated metrics.";
          else if (higher === pairs.length) obsStr = "Synthetic-trained model scored higher than the real-trained baseline across all evaluated metrics.";
          else if (higher > 0 && lower > 0) obsStr = "Results were mixed: some metrics favored the synthetic-trained model and others favored the real-trained baseline.";
          _agqGraphDetails.m4 = {
            eyebrow: `Module 4 · Target: ${tgt}`,
            title: "Predictive Utility — Real- vs. Synthetic-Trained Models",
            measures: "Compares a model trained on real data (TRTR) against a model trained on synthetic data (TSTR), both tested on the exact same held-out real records.",
            xAxis: "Predictive performance metrics evaluated for this task.",
            yAxis: "Score from 0 to 1 (higher is better for all four displayed metrics).",
            tableLabel: "Evaluated Scores",
            cols: ["Metric", "Real (TRTR)", "Synth (TSTR)", "Diff"],
            rows: pairs.map((p) => {
              const d = p.s - p.r;
              return [p.nm, p.r.toFixed(4), p.s.toFixed(4), `${d > 0 ? "+" : ""}${d.toFixed(3)}`];
            }),
            observation: obsStr,
            limitation: "Reflects a single held-out split and one target outcome; does not establish general equivalence across other tasks.",
          };
          if (lower === pairs.length) {
            m4PillEl.className = "agq7-mini-pill is-warn"; m4PillEl.innerHTML = `${_agqPillIcon("warn")}<span>Lower Utility</span>`;
          } else if (higher === pairs.length) {
            m4PillEl.className = "agq7-mini-pill is-good"; m4PillEl.innerHTML = `${_agqPillIcon("good")}<span>Synth Higher</span>`;
          } else if (higher > 0 && lower > 0) {
            m4PillEl.className = "agq7-mini-pill is-warn"; m4PillEl.innerHTML = `${_agqPillIcon("warn")}<span>Mixed</span>`;
          } else {
            m4PillEl.className = "agq7-mini-pill is-good"; m4PillEl.innerHTML = `${_agqPillIcon("good")}<span>Comparable</span>`;
          }
        } else {
          setLegend("agqMiniM4Legend", []); setHint("agqMiniM4Hint", "");
          const m4Meta = _buildUnavailableMeta("Predictive Utility", {
            status: "unavailable",
            status_label: "Insufficient Evaluation Metrics",
            reason_code: "insufficient_data",
            reason: "Predictive evaluation completed without enough valid paired metrics to render a comparison chart.",
            required_action: "Verify that the dataset has sufficient records in each outcome class and aligned features.",
          });
          m4ChartEl.innerHTML = _renderMiniUnavailableBox(m4Meta);
          m4PillEl.className = "agq7-mini-pill is-neutral"; m4PillEl.textContent = m4Meta.pill;
          _agqGraphDetails.m4 = { eyebrow: "Module 4 · Predictive Utility", title: "Predictive Utility", measures: "TRTR vs. TSTR comparison on held-out real records.", xAxis: "Evaluation metrics", yAxis: "Score (0–1)", observation: m4Meta.reason, limitation: m4Meta.requiredAction || "" };
        }
      } else {
        setLegend("agqMiniM4Legend", []); setHint("agqMiniM4Hint", "");
        const m4Meta = _buildUnavailableMeta("Predictive Utility", m4, null, isPending);
        m4ChartEl.innerHTML = _renderMiniUnavailableBox(m4Meta);
        m4PillEl.className = "agq7-mini-pill is-neutral"; m4PillEl.textContent = m4Meta.pill;
        _agqGraphDetails.m4 = { eyebrow: "Module 4 · Predictive Utility", title: "Predictive Utility", measures: "TRTR vs. TSTR comparison on held-out real records.", xAxis: "Evaluation metrics", yAxis: "Score (0–1)", observation: m4Meta.reason, limitation: m4Meta.requiredAction || "Predictive evaluation requires a valid supervised target and sufficient aligned feature columns." };
      }
    } else {
      setLegend("agqMiniM4Legend", []); setHint("agqMiniM4Hint", "");
      const m4Err = m4Res.status === "rejected" ? m4Res.reason : null;
      const m4Meta = _buildUnavailableMeta("Predictive Utility", m4Err?.data || null, m4Err, isPending);
      m4ChartEl.innerHTML = _renderMiniUnavailableBox(m4Meta);
      m4PillEl.className = "agq7-mini-pill is-neutral"; m4PillEl.textContent = m4Meta.pill;
      _agqGraphDetails.m4 = { eyebrow: "Module 4 · Predictive Utility", title: "Predictive Utility", measures: "TRTR vs. TSTR comparison.", xAxis: "Metrics", yAxis: "Score", observation: m4Meta.reason, limitation: m4Meta.requiredAction || "Run a complete audit with a valid supervised target." };
    }
  }
}

export async function loadAuthenticityGapDashboard(sessionId = "benchmark") {
  _agqBindAllModal();
  _agqBindSummaryJumpCards();
  const loadSeq = ++_agqLoadSeq;
  const selectSession = document.getElementById("agqDatasetSelect");
  if (selectSession) {
    selectSession.innerHTML = "";
    const bOpt = document.createElement("option");
    bOpt.value = "benchmark";
    bOpt.textContent = "Bank Marketing Benchmark";
    if (sessionId === "benchmark") bOpt.selected = true;
    selectSession.appendChild(bOpt);
    (State.sessions || []).forEach((s) => {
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

  closeAgqFindingModal();
  _agqCloseGraphDetail();
  const listEl = document.getElementById("agqTopFindingsList");
  const viewAllBtn = document.getElementById("btnAgqViewAll");
  const donutHost = document.getElementById("agqDonutHost");
  const legendHost = document.getElementById("agqCategoryMap");
  if (listEl) listEl.innerHTML = `<div class="agq7-empty">Loading findings&hellip;</div>`;
  if (viewAllBtn) viewAllBtn.onclick = () => _agqOpenAllFindingsModal();

  try {
    const data = await API.getAuthenticityGapSummary(sessionId);
    if (loadSeq !== _agqLoadSeq) return;
    if (!data || data.error) throw new Error(data?.message || data?.error || "Failed to load Authenticity Gaps.");
    _agqLoadedSessionId = sessionId;
    State.authenticityGapData = data;

    const summary = data.audit_summary || {};
    const findings = Array.isArray(data.findings) ? data.findings : [];
    const isPending = data.status === "pending_audit" || data.has_active_audit === false;
    _agqLastFindings = findings;
    _agqLastSummary = summary;

    const nTotal = findings.length;
    const nConf = typeof summary.supported_by_evidence === "number"
      ? summary.supported_by_evidence
      : findings.filter((f) => _agqClassifyEvidence(f).key === "confirmed").length;
    const nRev = typeof summary.need_further_review === "number"
      ? summary.need_further_review
      : findings.filter((f) => _agqClassifyEvidence(f).key !== "confirmed").length;

    // 1. Soft sage Assessment Banner
    const bandEl = document.getElementById("agqConclusionBand");
    const iconEl = document.getElementById("agqBannerIcon");
    const headlineEl = document.getElementById("agqVerdictHeadline");
    const subEl = document.getElementById("agqVerdictSub");
    const statsEl = document.getElementById("agqAssessMeta");
    const activeCats = AGQ5_CATEGORIES
      .map((m) => ({ meta: m, count: findings.filter((f) => f.gap_category === m.key).length }))
      .filter((c) => c.count > 0)
      .sort((a, b) => b.count - a.count);

    if (bandEl && headlineEl && statsEl) {
      let tone = "";
      if (isPending) {
        tone = "tone-neutral";
        headlineEl.textContent = "Run the audit to evaluate authenticity discrepancies.";
        if (subEl) subEl.textContent = "Upload and run an audit to populate live findings.";
        statsEl.innerHTML = "";
      } else if (nTotal === 0) {
        tone = "tone-clear";
        headlineEl.textContent = "No authenticity discrepancies were flagged.";
        if (subEl) subEl.textContent = "Within the evaluated scope; untested slices are not guaranteed.";
        statsEl.innerHTML = `
          <div class="agq7-stat"><span class="agq7-stat-val">0</span><span class="agq7-stat-lbl">Findings</span></div>
          <div class="agq7-stat"><span class="agq7-stat-val">0</span><span class="agq7-stat-lbl">Confirmed</span></div>
          <div class="agq7-stat"><span class="agq7-stat-val">0</span><span class="agq7-stat-lbl">Need Review</span></div>
        `;
      } else {
        const hasViol = findings.some((f) => f.gap_category === "Data rule violations");
        if (hasViol) tone = "tone-alert";
        if (nConf === 0) {
          const topRev = _agqPrioritizeFindings(findings)[0];
          const revName = topRev ? _agqReadableTitle(topRev) : "flagged items";
          headlineEl.textContent = nTotal === 1
            ? `Review item flagged: ${revName}.`
            : `Review items include ${revName} (${nTotal} total; none confirmed).`;
        } else {
          const confList = _agqPrioritizeFindings(findings).filter((f) => _agqClassifyEvidence(f).key === "confirmed");
          const n1 = _agqReadableTitle(confList[0]);
          const n2 = confList[1] ? _agqReadableTitle(confList[1]) : null;
          if (confList.length === 1) {
            headlineEl.textContent = `Confirmed gap: ${n1}.`;
          } else if (confList.length === 2) {
            headlineEl.textContent = `Confirmed gaps: ${n1} and ${n2}.`;
          } else {
            headlineEl.textContent = `Top confirmed gaps: ${n1} and ${n2}, plus ${confList.length - 2} more.`;
          }
        }
        if (subEl) {
          if (activeCats.length === 1) {
            subEl.textContent = `Primarily in ${activeCats[0].meta.label.toLowerCase()}.`;
          } else {
            subEl.textContent = `Primarily in ${activeCats[0].meta.label.toLowerCase()} and ${activeCats[1].meta.label.toLowerCase()}.`;
          }
        }
        statsEl.innerHTML = `
          <div class="agq7-stat"><span class="agq7-stat-val">${nTotal}</span><span class="agq7-stat-lbl">Finding${nTotal === 1 ? "" : "s"}</span></div>
          <div class="agq7-stat"><span class="agq7-stat-val">${nConf}</span><span class="agq7-stat-lbl">Confirmed</span></div>
          <div class="agq7-stat"><span class="agq7-stat-val">${nRev}</span><span class="agq7-stat-lbl">Need Review</span></div>
        `;
      }
      bandEl.className = `agq7-banner ${tone}`;
      if (iconEl) iconEl.innerHTML = _agqBannerIconSvg(tone === "tone-clear" ? "tone-clear" : (tone === "tone-alert" ? "tone-alert" : (tone === "tone-neutral" ? "tone-neutral" : "tone-discrepancy")));
    }

    // 2. Left Card: Donut Chart + Category Legend
    const catSegments = AGQ5_CATEGORIES.map((m) => ({
      ...m,
      count: isPending ? 0 : findings.filter((f) => f.gap_category === m.key).length,
    }));
    if (donutHost) {
      donutHost.innerHTML = _agqRenderDonutSvg(isPending ? 0 : nTotal, catSegments);
    }
    if (legendHost) {
      legendHost.innerHTML = "";
      catSegments.forEach((seg) => {
        const el = document.createElement(seg.count > 0 ? "button" : "div");
        if (el.tagName === "BUTTON") {
          el.type = "button";
          el.addEventListener("click", () => _agqOpenAllFindingsModal(seg.key));
        }
        el.className = `agq7-leg-row ${seg.count === 0 ? "is-zero" : ""}`;
        el.innerHTML = `
          <span class="agq7-leg-left">
            <span class="agq7-leg-dot" style="background:${seg.count > 0 ? seg.color : "#c8cec9"};"></span>
            <span class="agq7-leg-name">${escapeHtml(seg.label)}</span>
          </span>
          <span class="agq7-leg-cnt">${isPending ? "—" : seg.count}</span>
        `;
        legendHost.appendChild(el);
      });
    }

    // 3. Right Card: Key Findings (3 compact horizontal bar rows by category priority)
    if (listEl) {
      if (isPending) {
        listEl.innerHTML = `<div class="agq7-empty">No completed authenticity-gap evaluation yet.</div>`;
      } else {
        const prioritized = _agqPrioritizeFindings(findings);
        // Select top finding per category in priority order, filling up to 3 rows (unflagged category shows "No Concern")
        const catOrder = [
          "Groups less represented",
          "Different feature patterns",
          "Changed relationships",
          "Data rule violations",
        ];
        const withTop = catOrder
          .map((key) => {
            const top = prioritized.find((f) => f.gap_category === key) || null;
            return { key, top, evRank: top ? ({ confirmed: 0, review: 1, exploratory: 2 }[_agqClassifyEvidence(top).key] ?? 2) : 9, rank: top ? (Number(top.rank) || 9999) : 9999 };
          })
          .sort((a, b) => {
            if (Boolean(a.top) !== Boolean(b.top)) return a.top ? -1 : 1;
            if (a.evRank !== b.evRank) return a.evRank - b.evRank;
            if (a.top && b.top) return a.rank - b.rank;
            return catOrder.indexOf(a.key) - catOrder.indexOf(b.key);
          });
        const threeRows = withTop.slice(0, 3);
        listEl.innerHTML = "";
        threeRows.forEach((slot) => {
          const meta = _agqCategoryMeta(slot.key);
          const f = slot.top;
          const row = document.createElement("div");
          if (!f) {
            row.className = "agq7-kf-row is-empty-slot";
            const cleanLbl = slot.key === "Changed relationships" ? "Feature Relationships" : meta.label;
            const relFamily = Number(summary.relationship_fdr_family_size ?? -1);
            const numFamily = Number(summary.numeric_fdr_family_size ?? -1);
            let subEmpty = "No discrepancies detected in this audit.";
            let pillEmptyCls = "is-clear";
            let pillEmptyLbl = "None Detected";
            if (slot.key === "Changed relationships") {
              if (relFamily === 0) {
                subEmpty = "Not evaluated for this dataset (insufficient shared pairs).";
                pillEmptyCls = "is-review";
                pillEmptyLbl = "Not Evaluated";
              } else {
                subEmpty = relFamily > 0
                  ? `No relationship discrepancies detected (${relFamily} pairs evaluated).`
                  : "No relationship discrepancies detected in this audit.";
              }
            } else if (slot.key === "Different feature patterns" && numFamily === 0) {
              subEmpty = "Numeric pattern comparison was not evaluated.";
              pillEmptyCls = "is-review";
              pillEmptyLbl = "Not Evaluated";
            }
            row.innerHTML = `
              <div class="agq7-kf-icon">${_agqCatIconSvg(slot.key)}</div>
              <div class="agq7-kf-text">
                <div class="agq7-kf-title">${escapeHtml(cleanLbl)}</div>
                <div class="agq7-kf-sub">${escapeHtml(subEmpty)}</div>
              </div>
              <div><span class="agq7-pill ${pillEmptyCls}">${escapeHtml(pillEmptyLbl)}</span></div>
            `;
          } else {
            row.className = "agq7-kf-row is-clickable";
            row.setAttribute("role", "button");
            row.setAttribute("tabindex", "0");
            const ev = _agqClassifyEvidence(f);
            const realStr = String(f.real_measurement ?? "—").trim();
            const synthStr = String(f.synthetic_measurement ?? "—").trim();
            const rNum = _agqParseNum(realStr);
            const sNum = _agqParseNum(synthStr);
            const isViol = slot.key === "Data rule violations";
            let titleTxt = meta.label;
            let subTxt = "Measured difference observed";
            if (slot.key === "Groups less represented") {
              titleTxt = f.difference_unit === "years" ? _agqReadableTitle(f) : "Underrepresented Groups";
              subTxt = f.difference_unit === "years" ? "Average value shifted" : `${_agqHumanizeExpr(f.feature_or_group || "")}`;
            } else if (slot.key === "Different feature patterns") {
              titleTxt = `${_agqHumanizeExpr(f.feature_or_group || "")} Pattern` || "Feature Pattern";
              subTxt = "Distribution shifted";
            } else if (slot.key === "Changed relationships") {
              titleTxt = _agqReadableTitle(f);
              subTxt = "Pairwise link shifted";
            } else if (isViol) {
              titleTxt = _agqReadableTitle(f);
              subTxt = "Constraint violated";
            }

            let barsHtml = `<div class="agq7-kf-dash">&mdash;</div>`;
            let valsHtml = `<div class="agq7-kf-dash">&mdash;</div>`;
            if (isViol) {
              const sInv = sNum !== null ? sNum : 0;
              const rInv = rNum !== null ? rNum : 0;
              const cap = Math.max(sInv, rInv, 1);
              barsHtml = `<div class="agq7-kf-bars">
                <div class="agq7-kf-track"><div class="agq7-kf-fill is-real" style="width:${((rInv / cap) * 100).toFixed(1)}%"></div></div>
                <div class="agq7-kf-track"><div class="agq7-kf-fill is-viol" style="width:${Math.max(8, (sInv / cap) * 100).toFixed(1)}%"></div></div>
              </div>`;
              valsHtml = `<div class="agq7-kf-vals"><span class="agq7-kf-v1">${escapeHtml(String(rInv))}</span><span class="agq7-kf-v2">${escapeHtml(String(sInv))}</span></div>`;
            } else if (rNum !== null && sNum !== null) {
              const cap = slot.key === "Changed relationships" ? 1 : Math.max(Math.abs(rNum), Math.abs(sNum), 1e-6);
              const rw = Math.max(4, Math.min(100, (Math.abs(rNum) / cap) * 100));
              const sw = Math.max(4, Math.min(100, (Math.abs(sNum) / cap) * 100));
              barsHtml = `<div class="agq7-kf-bars">
                <div class="agq7-kf-track"><div class="agq7-kf-fill is-real" style="width:${rw.toFixed(1)}%"></div></div>
                <div class="agq7-kf-track"><div class="agq7-kf-fill is-synth" style="width:${sw.toFixed(1)}%"></div></div>
              </div>`;
              valsHtml = `<div class="agq7-kf-vals"><span class="agq7-kf-v1">${escapeHtml(realStr)}</span><span class="agq7-kf-v2">${escapeHtml(synthStr)}</span></div>`;
            }

            const pillCls = isViol ? "is-viol" : (ev.key === "confirmed" ? "is-confirmed" : "is-review");
            const pillLbl = ev.key === "confirmed"
              ? `${_agqPillIcon("good")}<span>Confirmed</span>`
              : (ev.key === "review" ? "<span>Review</span>" : "<span>Exploratory</span>");

            row.innerHTML = `
              <div class="agq7-kf-icon ${isViol ? "is-viol" : ""}">${_agqCatIconSvg(slot.key)}</div>
              <div class="agq7-kf-text">
                <div class="agq7-kf-title">${escapeHtml(titleTxt)}</div>
                <div class="agq7-kf-sub">${escapeHtml(subTxt)}</div>
              </div>
              ${barsHtml}
              ${valsHtml}
              <div><span class="agq7-pill ${pillCls}">${pillLbl}</span></div>
            `;
            const open = () => openAgqFindingModal(f);
            row.addEventListener("click", open);
            row.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
          }
          listEl.appendChild(row);
        });
      }
    }

    if (viewAllBtn) {
      viewAllBtn.hidden = isPending || nTotal === 0;
      viewAllBtn.textContent = "View All Findings →";
      viewAllBtn.onclick = () => _agqOpenAllFindingsModal();
    }

    // 4. Bottom Detailed Analysis Summary (Live Module 1, 2, 3, 4 cards)
    _agqLoadDetailedSummaryStrip(sessionId, loadSeq, findings, nConf, isPending, summary);
  } catch (err) {
    if (loadSeq !== _agqLoadSeq) return;
    console.error("Error loading Authenticity Gaps:", err);
    if (listEl) listEl.innerHTML = `<div class="agq7-empty" style="color:#991b1b;">${escapeHtml(err?.message || err)}</div>`;
  }
}

export function renderAgqDetailedView() {}

function openAgqThemeModal(group) {
  if (group && Array.isArray(group.items) && group.items[0]) openAgqFindingModal(group.items[0]);
}

function _agqDestroyDrawerChart() {
  if (_agqDrawerChart) { try { _agqDrawerChart.destroy(); } catch (_) {} _agqDrawerChart = null; }
}

export function openAgqFindingModal(finding) {
  const modalBackdrop = document.getElementById("agqModalBackdrop");
  if (!modalBackdrop || !finding) return;

  const catMeta = _agqCategoryMeta(finding.gap_category);
  const ev = _agqClassifyEvidence(finding);
  const rel = (finding.reliability && typeof finding.reliability === "object") ? finding.reliability : {};

  document.getElementById("agqModalCategory").textContent = catMeta.label;
  document.getElementById("agqModalTitle").textContent = _agqReadableTitle(finding);
  document.getElementById("agqModalTags").innerHTML = `<span class="agq3-ev-tag ${ev.cls}">${escapeHtml(ev.longLabel)}</span>`;
  document.getElementById("agqModalFindingText").textContent = String(finding.what_did_we_find || finding.summary_text || finding.subtitle || "");
  document.getElementById("agqModalMeaningText").textContent = String(finding.why_might_matter || finding.how_different_summary || "");
  document.getElementById("agqModalExactCondition").textContent = _agqExactCondition(finding);
  document.getElementById("agqModalComparison").innerHTML = _agqBuildDrawerCmpHtml(finding);

  _agqDestroyDrawerChart();
  const chartWrap = document.getElementById("agqDrawerChartWrap");
  const chartCap = document.getElementById("agqDrawerChartCaption");
  const canvas = document.getElementById("agqDrawerChartCanvas");
  const cd = finding.chart_data;
  const labels = Array.isArray(cd?.labels) ? cd.labels : [];
  const realArr = Array.isArray(cd?.real_percentages) ? cd.real_percentages : (Array.isArray(cd?.real_data) ? cd.real_data : []);
  const synthArr = Array.isArray(cd?.synthetic_percentages) ? cd.synthetic_percentages : (Array.isArray(cd?.synthetic_data) ? cd.synthetic_data : []);
  if (chartWrap && canvas && typeof window.Chart === "function" && labels.length >= 3 && realArr.length === labels.length && synthArr.length === labels.length) {
    chartWrap.hidden = false;
    if (chartCap) chartCap.textContent = `Distribution share (${cd.unit || "%"})`;
    _agqDrawerChart = new window.Chart(canvas.getContext("2d"), {
      type: "bar",
      data: {
        labels,
        datasets: [
          { label: "Real", data: realArr, backgroundColor: "#0e3e2d", borderRadius: 4, barPercentage: 0.78, categoryPercentage: 0.64 },
          { label: "Synthetic", data: synthArr, backgroundColor: "#89a896", borderRadius: 4, barPercentage: 0.78, categoryPercentage: 0.64 },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false, animation: { duration: 200 },
        plugins: { legend: { position: "top", align: "end", labels: { boxWidth: 10, boxHeight: 10, color: "#43554c", font: { size: 11 } } } },
        scales: { x: { grid: { display: false } }, y: { beginAtZero: true, grid: { color: "#ece6d9" } } },
      },
    });
  } else if (chartWrap) {
    chartWrap.hidden = true;
  }

  document.getElementById("agqModalEvidenceText").textContent = ev.key === "confirmed"
    ? "This difference exceeded expected sampling variation across the evaluated dataset."
    : (ev.key === "review"
      ? "This finding warrants review and did not meet full confirmatory criteria."
      : "This observation is exploratory and should be interpreted as a directional lead.");
  const metaBits = [];
  if (typeof rel.real_count === "number" && typeof rel.real_total === "number") metaBits.push(`Real: ${formatNum(rel.real_count)} / ${formatNum(rel.real_total)} records`);
  if (typeof rel.synthetic_count === "number" && typeof rel.synthetic_total === "number") metaBits.push(`Synthetic: ${formatNum(rel.synthetic_count)} / ${formatNum(rel.synthetic_total)} records`);
  const evMetaEl = document.getElementById("agqModalEvidenceMeta");
  evMetaEl.textContent = metaBits.join(" · ");
  evMetaEl.hidden = metaBits.length === 0;

  const diag = (rel.technical_diagnostics && typeof rel.technical_diagnostics === "object") ? rel.technical_diagnostics : {};
  const ciPair = Array.isArray(diag.mean_diff_ci_95) && diag.mean_diff_ci_95.length === 2 ? diag.mean_diff_ci_95 : null;
  document.getElementById("agqModalReliabilityText").textContent = ciPair
    ? `Estimated 95% difference interval: [${ciPair[0]}, ${ciPair[1]}].`
    : "Interpret with caution where sample sizes are limited or distributions are skewed.";
  const cavEl = document.getElementById("agqModalCaveatNote");
  cavEl.textContent = "Describes the observed real-vs-synthetic difference; does not alone establish downstream model impact.";
  cavEl.hidden = false;

  modalBackdrop.style.display = "flex";
  document.body.style.overflow = "hidden";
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
  const rawOverall = String(session?.overall_status || session?.lifecycle_state || session?.status || "COMPLETED").toUpperCase();
  const isPendingForMeta = !(rawOverall === "COMPLETED" || rawOverall === "DONE" || rawOverall === "PARTIALLY COMPLETED" || sid === "benchmark");
  let mod4Available = true;
  let mod4Failed = false;
  let mod4Note = "Model performance using synthetic data, where applicable.";
  let mod4BtnLabel = "View Results";
  try {
    const utilRes = await API.getControlledUtility(sid);
    const hasUtilityData = Boolean(
      utilRes &&
      !utilRes.error &&
      utilRes.status !== "unavailable" &&
      utilRes.status !== "skipped" &&
      utilRes.status !== "ineligible" &&
      utilRes.status !== "failed" &&
      utilRes.status !== "error"
    );
    if (!hasUtilityData) {
      mod4Available = false;
      const meta = _buildUnavailableMeta("Predictive Utility", utilRes, null, isPendingForMeta);
      mod4Note = `${meta.statusLabel}: ${meta.reason}`;
      mod4BtnLabel = "View Details";
    }
  } catch (err) {
    mod4Available = false;
    const meta = _buildUnavailableMeta("Predictive Utility", err?.data || null, err, isPendingForMeta);
    mod4Note = `${meta.statusLabel}: ${meta.reason}`;
    mod4BtnLabel = "View Details";
  }

  const badge = document.getElementById("s5AuditStatusBadge");
  const badgeText = document.getElementById("s5AuditStatusText");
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
  if (btnMod4Lbl) btnMod4Lbl.textContent = (typeof mod4Failed !== "undefined" && mod4Failed) ? "View Error" : (typeof mod4BtnLabel !== "undefined" ? mod4BtnLabel : (mod4Available ? "View Results" : "Not Available"));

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
let _mod4Subgroups = [];
let _mod4ModalsBound = false;
let _mod4CurrentMetrics = [];
let _mod4CurrentMeta = null;

const MOD4_METRIC_GLOSSARY = {
  "Balanced Accuracy": "Measures how well the model identifies both outcome groups, giving each group equal importance. Higher is better.",
  "Macro F1": "Combines precision and recall for each outcome group, then gives the groups equal weight. Higher generally indicates better balanced classification performance.",
  "ROC-AUC": "Measures how well the model distinguishes between the two outcome groups across different decision thresholds. Higher indicates stronger discrimination.",
  "PR-AUC": "Summarizes the trade-off between correctly identifying positive cases and avoiding false alarms. Particularly useful when positive cases are less common. Higher is generally better.",
  "Weighted F1": "Combines precision and recall across outcome classes, weighted by how often each class occurs in the real test data. Higher is better.",
  "Accuracy": "Share of all held-out real records predicted correctly. Higher is better, though it can mask errors on rarer classes.",
  "R² Score": "Share of variance in the real outcome explained by the model relative to predicting the average. Higher is better.",
  "RMSE": "Typical size of prediction error, penalizing larger misses more heavily. Lower is better.",
  "MAE": "Average absolute difference between predicted and actual real outcomes. Lower is better.",
  "Explained Variance": "Measures how closely predictions track the spread of real outcomes. Higher is better.",
};

function _mod4BuildTermInterpretation(m) {
  const rv = typeof m.real === "number" ? m.real : null;
  const sv = typeof m.synth === "number" ? m.synth : null;
  const d = typeof m.delta === "number" ? m.delta : null;
  if (rv === null || sv === null || d === null) {
    return "Incomplete value for this audit; no real-versus-synthetic comparison can be interpreted.";
  }
  const fav = m.lowerBetter ? -d : d;
  const rTxt = _fmtMetric(rv);
  const sTxt = _fmtMetric(sv);
  const absTxt = Math.abs(d).toFixed(3);
  if (Math.abs(fav) <= 0.005) {
    return `Current result: synthetic-trained (${sTxt}) and real-trained (${rTxt}) performed nearly identically (difference ${d > 0 ? "+" : ""}${d.toFixed(3)}).`;
  }
  if (m.lowerBetter) {
    return fav > 0
      ? `Current result: synthetic-trained had lower error (${sTxt} vs. ${rTxt}, ${absTxt} lower), which is more favorable on this evaluation.`
      : `Current result: synthetic-trained had higher error (${sTxt} vs. ${rTxt}, ${absTxt} higher) than the real-trained baseline.`;
  }
  return fav > 0
    ? `Current result: synthetic-trained scored ${absTxt} higher (${sTxt} vs. ${rTxt}) than the real-trained baseline on this held-out split.`
    : `Current result: synthetic-trained scored ${absTxt} lower (${sTxt} vs. ${rTxt}) than the real-trained baseline on this held-out split.`;
}

function _mod4OpenTermsModal() {
  const listEl = document.getElementById("mod4TermsList");
  const introEl = document.getElementById("mod4TermsIntro");
  const eyebrowEl = document.getElementById("mod4TermsEyebrow");
  if (!listEl) return;

  const meta = _mod4CurrentMeta || {};
  if (eyebrowEl) {
    eyebrowEl.textContent = meta.target
      ? `Module 4 · Target: ${meta.target}`
      : "Module 4 · Metric Guide";
  }
  if (introEl) {
    const taskLabel = meta.taskType === "regression"
      ? "regression"
      : (meta.taskType === "multiclass_classification" ? "multiclass classification" : "binary classification");
    const recBit = typeof meta.testN === "number" ? ` across ${meta.testN.toLocaleString()} held-out real records` : "";
    introEl.textContent = `Plain-language guide linked directly to this ${taskLabel} evaluation${recBit}.`;
  }

  if (!_mod4CurrentMetrics || _mod4CurrentMetrics.length === 0) {
    listEl.innerHTML = `<div class="m4c-empty">No evaluated metrics are available for the currently selected audit.</div>`;
  } else {
    listEl.innerHTML = _mod4CurrentMetrics.map((m) => {
      const def = MOD4_METRIC_GLOSSARY[m.name] || "Evaluates predictive agreement between real-trained and synthetic-trained models on the same held-out real records.";
      const rv = typeof m.real === "number" ? m.real : null;
      const sv = typeof m.synth === "number" ? m.synth : null;
      const d = typeof m.delta === "number" ? m.delta : null;
      const fav = d === null ? null : (m.lowerBetter ? -d : d);
      const dCls = fav === null ? "" : (fav > 0.005 ? "is-good" : (fav < -0.005 ? "is-bad" : ""));
      return `
        <div class="m4c-term-row">
          <div class="m4c-term-top">
            <span class="m4c-term-name-wrap">
              <span class="m4c-term-name">${escapeHtml(m.name)}</span>
              <span class="m4c-term-dir">${m.lowerBetter ? "Lower is better" : "Higher is better"}</span>
            </span>
            <span class="m4c-term-scores">
              <span>Real <strong>${escapeHtml(_fmtMetric(rv))}</strong></span>
              <span>&middot;</span>
              <span>Synth <strong>${escapeHtml(_fmtMetric(sv))}</strong></span>
              <span class="m4c-delta ${dCls}">${d !== null ? `${d > 0 ? "+" : ""}${d.toFixed(3)}` : "—"}</span>
            </span>
          </div>
          <p class="m4c-term-def">${escapeHtml(def)}</p>
          <p class="m4c-term-read">${escapeHtml(_mod4BuildTermInterpretation(m))}</p>
        </div>
      `;
    }).join("");
  }
  _mod4OpenOverlay("mod4TermsModalBackdrop");
}

function _mod4ObsIconSvg(tone) {
  if (tone === "tone-positive") {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
  }
  if (tone === "tone-caution") {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>`;
  }
  return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="16"/><circle cx="12" cy="8" r="0.8" fill="currentColor"/></svg>`;
}

function _mod4CloseOverlay(id) {
  const el = document.getElementById(id);
  if (!el) return;
  el.style.display = "none";
  document.body.style.overflow = "";
}

function _mod4OpenOverlay(id) {
  const el = document.getElementById(id);
  if (!el) return;
  el.style.display = "flex";
  document.body.style.overflow = "hidden";
}

function _mod4BindModals() {
  if (_mod4ModalsBound) return;
  _mod4ModalsBound = true;
  [
    ["mod4SubgroupDrawerBackdrop", "mod4SgDrawerClose"],
    ["mod4AllSubgroupsBackdrop", "mod4AllSgClose"],
    ["mod4MethodModalBackdrop", "mod4MethodClose"],
    ["mod4AdvancedModalBackdrop", "mod4AdvClose"],
    ["mod4TermsModalBackdrop", "mod4TermsClose"],
  ].forEach(([bdId, closeId]) => {
    const bd = document.getElementById(bdId);
    const cb = document.getElementById(closeId);
    if (cb) cb.addEventListener("click", () => _mod4CloseOverlay(bdId));
    if (bd) bd.addEventListener("click", (e) => { if (e.target === bd) _mod4CloseOverlay(bdId); });
  });
  document.getElementById("btnMod4OpenMethodology")?.addEventListener("click", () => _mod4OpenOverlay("mod4MethodModalBackdrop"));
  document.getElementById("btnMod4OpenAdvanced")?.addEventListener("click", () => _mod4OpenOverlay("mod4AdvancedModalBackdrop"));
  document.getElementById("btnMod4OpenTerms")?.addEventListener("click", _mod4OpenTermsModal);
  document.getElementById("btnMod4ViewAllGroups")?.addEventListener("click", _mod4OpenAllSubgroupsModal);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    ["mod4SubgroupDrawerBackdrop", "mod4AllSubgroupsBackdrop", "mod4MethodModalBackdrop", "mod4AdvancedModalBackdrop", "mod4TermsModalBackdrop"].forEach((id) => {
      const el = document.getElementById(id);
      if (el && el.style.display === "flex") _mod4CloseOverlay(id);
    });
  });
}

function _mod4ClassifySubgroup(sg) {
  const raw = String(sg.evidence_status || sg.status || "").toLowerCase();
  const delta = typeof sg.delta_f1 === "number" ? sg.delta_f1 : null;
  if (raw.includes("insufficient")) return { key: "insufficient", label: "Insufficient evidence", cls: "is-insuff", rank: 4 };
  if (raw.includes("exploratory") || raw.includes("concern") || raw.includes("review")) return { key: "concern", label: "Observed utility concern", cls: "is-concern", rank: 1 };
  if (raw.includes("no clear performance decline") || raw.includes("no performance decline") || raw.includes("no decline")) {
    return (delta !== null && delta < -0.02)
      ? { key: "better", label: "Synthetic higher", cls: "is-ok", rank: 2 }
      : { key: "comparable", label: "Comparable", cls: "is-ok", rank: 3 };
  }
  if (raw.includes("performance decline") || raw === "decline_observed") return { key: "decline", label: "Decline observed", cls: "is-decline", rank: 0 };
  if (delta !== null && delta < -0.02) return { key: "better", label: "Synthetic higher", cls: "is-ok", rank: 2 };
  return { key: "comparable", label: "Comparable", cls: "is-ok", rank: 3 };
}

function _mod4HumanGroupName(sg) {
  const raw = String(sg.subgroup_definition || sg.subgroup_name || sg.gap_id || "Unnamed subgroup").trim();
  const c = raw
    .replace(/\bAND\b/gi, " & ")
    .replace(/\s*==\s*/g, ": ")
    .replace(/\s*<=\s*/g, " ≤ ")
    .replace(/\s*>=\s*/g, " ≥ ")
    .replace(/(\d)\.0\b/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  return c ? c.charAt(0).toUpperCase() + c.slice(1) : "Unnamed subgroup";
}

function _mod4OpenSubgroupDrawer(sg) {
  const cls = _mod4ClassifySubgroup(sg);
  document.getElementById("mod4SgDrawerTitle").textContent = _mod4HumanGroupName(sg);
  const n = typeof sg.test_sample_count === "number" ? sg.test_sample_count : null;
  document.getElementById("mod4SgDrawerTags").innerHTML = `<span class="m4-sg-pill ${cls.cls}">${escapeHtml(cls.label)}</span>${n !== null && n < 20 ? `<span class="agq3-drawer-chip">Small sample (n=${n})</span>` : ""}`;
  document.getElementById("mod4SgDrawerDef").textContent = String(sg.subgroup_definition || sg.subgroup_name || "No definition recorded.");
  document.getElementById("mod4SgDrawerSample").textContent = n !== null ? `${n} held-out real records` : "";

  const rf1 = typeof sg.real_trained_f1 === "number" ? sg.real_trained_f1 : null;
  const sf1 = typeof sg.synthetic_trained_f1 === "number" ? sg.synthetic_trained_f1 : null;
  const dlt = typeof sg.delta_f1 === "number" ? sg.delta_f1 : null;
  const rw = rf1 !== null ? Math.max(2, Math.min(100, rf1 * 100)) : 0;
  const sw = sf1 !== null ? Math.max(2, Math.min(100, sf1 * 100)) : 0;
  document.getElementById("mod4SgDrawerCompare").innerHTML = `
    <div class="agq3-cmp agq3-cmp-drawer">
      <div class="agq3-bar-row"><span class="agq3-bar-lbl">Real-trained F1</span><div class="agq3-bar-track"><div class="agq3-bar-fill real" style="width:${rw.toFixed(1)}%"></div></div><span class="agq3-bar-val">${rf1 !== null ? rf1.toFixed(3) : "—"}</span></div>
      <div class="agq3-bar-row"><span class="agq3-bar-lbl">Synth-trained F1</span><div class="agq3-bar-track"><div class="agq3-bar-fill synth" style="width:${sw.toFixed(1)}%"></div></div><span class="agq3-bar-val">${sf1 !== null ? sf1.toFixed(3) : "—"}</span></div>
      <div class="agq3-cmp-foot"><span class="agq3-cmp-meta">Gap (Real &minus; Synth)</span><span class="agq3-delta">${dlt !== null ? `${dlt > 0 ? "+" : ""}${dlt.toFixed(3)}` : "—"}</span></div>
    </div>
  `;
  document.getElementById("mod4SgDrawerReason").textContent = String(sg.status_reason || sg.evidence_status || "");
  document.getElementById("mod4SgDrawerCi").textContent = (typeof sg.delta_f1_ci_95_low === "number" && typeof sg.delta_f1_ci_95_high === "number")
    ? `95% CI [${sg.delta_f1_ci_95_low.toFixed(3)}, ${sg.delta_f1_ci_95_high.toFixed(3)}]${typeof sg.delta_f1_bootstrap_p === "number" ? ` · p = ${formatPValue(sg.delta_f1_bootstrap_p)}` : ""}`
    : "Bootstrap confidence interval unavailable (small sample size).";
  const lims = [...new Set([...(Array.isArray(sg.limitations) ? sg.limitations : []), ...(Array.isArray(sg.warnings) ? sg.warnings : [])].filter(Boolean))];
  document.getElementById("mod4SgDrawerLimits").textContent = lims.join(" ") || "Single-split subgroup estimates carry sampling uncertainty.";
  const upEl = document.getElementById("mod4SgDrawerUpstream");
  if (sg.upstream_finding) {
    upEl.hidden = false;
    upEl.textContent = `Separate representation context (Module 2): ${sg.upstream_finding} (Describes record counts, not predictive significance.)`;
  } else {
    upEl.hidden = true;
  }
  _mod4OpenOverlay("mod4SubgroupDrawerBackdrop");
}

function _mod4OpenAllSubgroupsModal() {
  const wrap = document.getElementById("mod4AllSubgroupsTableWrap");
  if (!wrap) return;
  const sorted = [..._mod4Subgroups].sort((a, b) => {
    const ca = _mod4ClassifySubgroup(a);
    const cb = _mod4ClassifySubgroup(b);
    if (ca.rank !== cb.rank) return ca.rank - cb.rank;
    return Math.abs(b.delta_f1 || 0) - Math.abs(a.delta_f1 || 0);
  });
  wrap.innerHTML = `
    <div class="agq5-list-shell">
      <div class="agq5-list-head" style="grid-template-columns: minmax(200px,1.7fr) 70px 80px 80px 86px 140px;" aria-hidden="true">
        <span>Group</span><span class="ta-r">n</span><span class="ta-r">Real F1</span><span class="ta-r">Synth F1</span><span class="ta-r">Gap (R&minus;S)</span><span>Status</span>
      </div>
      <div id="mod4AllSgHost"></div>
    </div>
  `;
  const host = wrap.querySelector("#mod4AllSgHost");
  sorted.forEach((sg) => {
    const cls = _mod4ClassifySubgroup(sg);
    const dlt = typeof sg.delta_f1 === "number" ? `${sg.delta_f1 > 0 ? "+" : ""}${sg.delta_f1.toFixed(3)}` : "—";
    const row = document.createElement("div");
    row.className = "agq5-row";
    row.style.gridTemplateColumns = "minmax(200px,1.7fr) 70px 80px 80px 86px 140px";
    row.innerHTML = `
      <div class="agq5-row-title">${escapeHtml(_mod4HumanGroupName(sg))}</div>
      <div class="agq5-num ta-r">${typeof sg.test_sample_count === "number" ? sg.test_sample_count : "—"}</div>
      <div class="agq5-num ta-r">${typeof sg.real_trained_f1 === "number" ? sg.real_trained_f1.toFixed(3) : "—"}</div>
      <div class="agq5-num ta-r">${typeof sg.synthetic_trained_f1 === "number" ? sg.synthetic_trained_f1.toFixed(3) : "—"}</div>
      <div class="agq5-diff ta-r">${escapeHtml(dlt)}</div>
      <div><span class="m4-sg-pill ${cls.cls}">${escapeHtml(cls.label)}</span></div>
    `;
    row.addEventListener("click", () => {
      _mod4CloseOverlay("mod4AllSubgroupsBackdrop");
      _mod4OpenSubgroupDrawer(sg);
    });
    host.appendChild(row);
  });
  _mod4OpenOverlay("mod4AllSubgroupsBackdrop");
}

function _mod4MetricShortCue(name) {
  const map = {
    "Balanced Accuracy": "Equal weight on both groups",
    "Macro F1": "Precision & recall balance",
    "ROC-AUC": "Outcome separation ability",
    "PR-AUC": "Positive-case reliability",
    "Weighted F1": "Frequency-weighted F1 score",
    "Accuracy": "Overall share predicted right",
    "R² Score": "Outcome variance explained",
    "RMSE": "Typical size of larger errors",
    "MAE": "Average absolute error",
    "Explained Variance": "Spread tracked by predictions",
  };
  return map[name] || "Real vs. synthetic score";
}

function _mod4MetricIconSvg(name) {
  if (name === "Balanced Accuracy" || name === "Accuracy") {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5" fill="currentColor"/></svg>`;
  }
  if (name === "Macro F1" || name === "Weighted F1") {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2.5l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.3 6.2 20.4l1.1-6.5L2.6 9.3l6.5-.9L12 2.5z"/></svg>`;
  }
  if (name === "ROC-AUC" || name === "R² Score" || name === "Explained Variance") {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>`;
  }
  return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/></svg>`;
}

function _mod4RenderSgDonut(total, segs) {
  const r = 46; const sw = 15; const cx = 59; const cy = 59;
  const circ = 2 * Math.PI * r;
  let offset = 0;
  const activeCount = segs.filter((s) => s.count > 0).length;
  const gap = activeCount > 1 ? 1.8 : 0;
  let arcs = total <= 0
    ? `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#d0d6d2" stroke-width="${sw}"/>`
    : segs.map((s) => {
        if (s.count <= 0) return "";
        const len = (s.count / total) * circ;
        const draw = Math.max(2, len - gap);
        const arc = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}" stroke-width="${sw}" stroke-dasharray="${draw.toFixed(2)} ${(circ - draw).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})"><title>${escapeHtml(s.label)}: ${s.count}</title></circle>`;
        offset += len;
        return arc;
      }).join("");
  return `<svg viewBox="0 0 118 118" aria-hidden="true">${arcs}</svg>
    <div class="m4v-donut-center"><span class="m4v-donut-val">${total}</span><span class="m4v-donut-lbl">Groups</span></div>`;
}

function _mod4StatusIcon(kind) {
  if (kind === "check") return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
  if (kind === "alert") return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="7" x2="12" y2="13"/><circle cx="12" cy="17.5" r="0.9" fill="currentColor"/></svg>`;
  return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="16"/><circle cx="12" cy="8" r="0.8" fill="currentColor"/></svg>`;
}

export async function loadDownstreamUtilityTab(sessionId = "benchmark") {
  _mod4BindModals();
  const loadSeq = ++_mod4LoadSeq;
  _mod4Subgroups = [];
  _mod4CurrentMetrics = [];
  _mod4CurrentMeta = null;
  _mod4CloseOverlay("mod4SubgroupDrawerBackdrop");
  _mod4CloseOverlay("mod4AllSubgroupsBackdrop");
  _mod4CloseOverlay("mod4TermsModalBackdrop");

  const datasetSelect = document.getElementById("mod4DatasetSelect");
  if (datasetSelect) {
    datasetSelect.innerHTML = "";
    const bOpt = document.createElement("option");
    bOpt.value = "benchmark";
    bOpt.textContent = "Bank Marketing (bank-full)";
    if (sessionId === "benchmark") bOpt.selected = true;
    datasetSelect.appendChild(bOpt);
    (State.sessions || []).forEach((s) => {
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

  const bandEl = document.getElementById("mod4SummaryBand");
  const bannerIcon = document.getElementById("mod4BannerIcon");
  const headlineEl = document.getElementById("mod4SummaryHeadline");
  const subEl = document.getElementById("mod4SummarySub");
  const statsEl = document.getElementById("mod4BannerStats");
  const statusPill = document.getElementById("mod4StatusPill");
  const targetPill = document.getElementById("mod4TargetPill");
  const barsEl = document.getElementById("mod4MetricBars");
  const termsMiniEl = document.getElementById("mod4TermsMiniList");
  const interpEl = document.getElementById("mod4ShortInterp");
  const cmpSec = document.getElementById("mod4ComparisonSection");
  const obsBand = document.getElementById("mod4ObservationBand");
  const obsIcon = document.getElementById("mod4ObsIcon");
  const obsBadgeIcon = document.getElementById("mod4ObsBadgeIcon");
  const obsHeadline = document.getElementById("mod4ObsHeadline");
  const obsEvidence = document.getElementById("mod4ObsEvidence");
  const sgSec = document.getElementById("mod4SubgroupsSection");
  const sgDonutHost = document.getElementById("mod4SgDonutHost");
  const sgLegend = document.getElementById("mod4SgLegend");
  const sgLine = document.getElementById("mod4SubgroupSummaryLine");
  const insightIcon = document.getElementById("mod4InsightIcon");
  const failBanner = document.getElementById("mod4FailureBanner");
  const btnAdv = document.getElementById("btnMod4OpenAdvanced");

  if (btnAdv) btnAdv.hidden = sessionId === "benchmark";
  if (barsEl) barsEl.innerHTML = `<div class="m4c-empty">Loading metrics&hellip;</div>`;
  if (termsMiniEl) termsMiniEl.innerHTML = "";
  if (obsBand) obsBand.hidden = true;
  if (obsHeadline) obsHeadline.textContent = "";
  if (obsEvidence) obsEvidence.innerHTML = "";
  if (interpEl) interpEl.textContent = "";
  if (sgSec) sgSec.hidden = true;
  if (statsEl) statsEl.innerHTML = "";

  try {
    const res = await API.getControlledUtility(sessionId);
    if (loadSeq !== _mod4LoadSeq) return;

    const rawSt = String(res?.status || "").toLowerCase();
    const m4Res = res?.module4_result || null;
    const isFailed = Boolean(res && (rawSt === "failed" || rawSt === "error" || String(m4Res?.status || "").toUpperCase() === "FAILED"));
    const isUnavail = rawSt === "unavailable" || rawSt === "ineligible";
    const isSkipped = rawSt === "skipped";
    const taskType = String(res?.task_type || "binary_classification").toLowerCase();

    if (failBanner) {
      failBanner.style.display = isFailed ? "block" : "none";
      failBanner.textContent = isFailed ? `FAILED — ${res.message || "Predictive evaluation failed."}` : "";
    }

    let metrics = [];
    let hasBench = false;
    if (res?.trtr_baseline && res?.tstr_synthetic && rawSt === "completed") {
      const tr = res.trtr_baseline;
      const ts = res.tstr_synthetic;
      const df = res.utility_difference || {};
      if (taskType === "regression") {
        metrics = [
          { name: "R² Score", real: tr.r2, synth: ts.r2, delta: df.r2_gap, lowerBetter: false, unbounded: false },
          { name: "RMSE", real: tr.rmse, synth: ts.rmse, delta: df.rmse_gap, lowerBetter: true, unbounded: true },
          { name: "MAE", real: tr.mae, synth: ts.mae, delta: df.mae_gap, lowerBetter: true, unbounded: true },
          { name: "Explained Variance", real: tr.explained_variance, synth: ts.explained_variance, delta: df.explained_variance_gap, lowerBetter: false, unbounded: false },
        ];
      } else if (taskType === "multiclass_classification") {
        metrics = [
          { name: "Balanced Accuracy", real: tr.balanced_accuracy, synth: ts.balanced_accuracy, delta: df.balanced_accuracy_gap, lowerBetter: false },
          { name: "Macro F1", real: tr.macro_f1, synth: ts.macro_f1, delta: df.macro_f1_gap, lowerBetter: false },
          { name: "Weighted F1", real: tr.weighted_f1, synth: ts.weighted_f1, delta: df.weighted_f1_gap, lowerBetter: false },
          { name: "Accuracy", real: tr.accuracy, synth: ts.accuracy, delta: df.accuracy_gap, lowerBetter: false },
        ];
      } else {
        metrics = [
          { name: "Balanced Accuracy", real: tr.balanced_accuracy, synth: ts.balanced_accuracy, delta: df.balanced_accuracy_gap, lowerBetter: false },
          { name: "Macro F1", real: tr.macro_f1, synth: ts.macro_f1, delta: df.macro_f1_gap, lowerBetter: false },
          { name: "ROC-AUC", real: tr.roc_auc, synth: ts.roc_auc, delta: df.roc_auc_gap, lowerBetter: false },
          { name: "PR-AUC", real: tr.pr_auc, synth: ts.pr_auc, delta: df.pr_auc_gap, lowerBetter: false },
        ];
      }
    } else if (res?.real_benchmark_trtr && res?.synthetic_baseline_tstr) {
      hasBench = true;
      const br = res.real_benchmark_trtr;
      const bs = res.synthetic_baseline_tstr;
      metrics = [
        { name: "Balanced Accuracy", real: br.balanced_accuracy_mean, synth: bs.balanced_accuracy_mean, delta: bs.balanced_accuracy_mean - br.balanced_accuracy_mean, lowerBetter: false },
        { name: "Macro F1", real: br.macro_f1_mean, synth: bs.macro_f1_mean, delta: bs.macro_f1_mean - br.macro_f1_mean, lowerBetter: false },
        { name: "ROC-AUC", real: br.roc_auc_mean, synth: bs.roc_auc_mean, delta: bs.roc_auc_mean - br.roc_auc_mean, lowerBetter: false },
        { name: "PR-AUC", real: br.pr_auc_mean, synth: bs.pr_auc_mean, delta: bs.pr_auc_mean - br.pr_auc_mean, lowerBetter: false },
      ];
    }

    metrics = metrics.filter((m) => typeof m.real === "number" || typeof m.synth === "number");

    if (isFailed || isUnavail || isSkipped || metrics.length === 0) {
      const m4Meta = _buildUnavailableMeta("Predictive Performance", isFailed || isUnavail || isSkipped ? res : {
        status: "unavailable",
        status_label: "Insufficient Evaluation Metrics",
        reason_code: "insufficient_data",
        reason: "Predictive evaluation did not produce enough valid comparison metrics for this dataset.",
        required_action: "Verify that the dataset has sufficient records per class and aligned feature columns.",
      });
      if (bandEl) bandEl.className = `m4v-banner ${m4Meta.tone === "failed" ? "tone-err" : "tone-neutral"}`;
      if (bannerIcon) bannerIcon.innerHTML = _mod4StatusIcon(m4Meta.tone === "failed" ? "alert" : "info");
      if (statusPill) statusPill.textContent = m4Meta.statusLabel;
      if (targetPill) targetPill.textContent = "";
      if (headlineEl) headlineEl.textContent = m4Meta.reason;
      if (subEl) subEl.textContent = m4Meta.requiredAction ? `Required Action: ${m4Meta.requiredAction}` : "";
      if (failBanner) {
        failBanner.style.display = isFailed ? "block" : "none";
        failBanner.textContent = isFailed ? `${m4Meta.statusLabel}: ${m4Meta.reason}` : "";
      }
      if (statsEl) statsEl.innerHTML = "";
      if (cmpSec) cmpSec.hidden = true;
      if (obsBand) obsBand.hidden = true;
      if (obsHeadline) obsHeadline.textContent = "";
      if (obsEvidence) obsEvidence.innerHTML = "";
      if (interpEl) interpEl.textContent = "";
      _mod4CurrentMetrics = [];
      _mod4CurrentMeta = null;
    } else {
      const targetName = res.target_column || (hasBench ? "y" : "outcome");
      const testN = typeof res?.trtr_baseline?.test_samples === "number"
        ? res.trtr_baseline.test_samples
        : (typeof res?.real_benchmark_trtr?.test_samples === "number" ? res.real_benchmark_trtr.test_samples : null);

      _mod4CurrentMetrics = metrics;
      _mod4CurrentMeta = { target: targetName, taskType, testN };

      const favs = metrics.filter((m) => typeof m.delta === "number").map((m) => ({ ...m, fav: m.lowerBetter ? -m.delta : m.delta }));
      const higher = favs.filter((m) => m.fav > 0.005).length;
      const lower = favs.filter((m) => m.fav < -0.005).length;
      const tied = Math.max(0, favs.length - higher - lower);
      const largest = [...favs].sort((a, b) => Math.abs(b.fav) - Math.abs(a.fav))[0] || null;

      if (statusPill) statusPill.textContent = "Evaluated";
      const basisTag = res.comparison_basis === "size_matched" ? " [Size-Matched]" : "";
      if (targetPill) targetPill.textContent = `Target: ${targetName}${basisTag}`;
      const basisSentence = res.comparison_basis === "size_matched" ? " Headline metrics are size-matched to remove training-size confounding." : "";
      const uncertSuffix = `${basisSentence}${res.uncertainty_note ? ` ${res.uncertainty_note}` : ""}`;

      // 1. Plain-language Predictive Utility Summary Banner
      if (lower === favs.length && favs.length > 0) {
        if (bandEl) bandEl.className = "m4v-banner tone-warn";
        if (bannerIcon) bannerIcon.innerHTML = _mod4StatusIcon("alert");
        if (headlineEl) headlineEl.textContent = `Synthetic-trained model scored lower at predicting '${targetName}' on real-world records.`;
        if (subEl) subEl.textContent = `Check the metric gaps below before using synthetic data to train models for this outcome.${uncertSuffix}`;
      } else if (higher === favs.length && favs.length > 0) {
        if (bandEl) bandEl.className = "m4v-banner";
        if (bannerIcon) bannerIcon.innerHTML = _mod4StatusIcon("check");
        if (headlineEl) headlineEl.textContent = `Synthetic-trained model performed better at predicting '${targetName}' on real-world records.`;
        if (subEl) subEl.textContent = `This reflects one held-out evaluation split and does not guarantee universal equivalence on other tasks.${uncertSuffix}`;
      } else if (higher > 0 && lower > 0) {
        if (bandEl) bandEl.className = "m4v-banner tone-warn";
        if (bannerIcon) bannerIcon.innerHTML = _mod4StatusIcon("alert");
        if (headlineEl) headlineEl.textContent = `Mixed results when predicting '${targetName}' on real-world records.`;
        if (subEl) subEl.textContent = `Some metrics favored the synthetic-trained model while others favored the real-trained model.${uncertSuffix}`;
      } else {
        if (bandEl) bandEl.className = "m4v-banner";
        if (bannerIcon) bannerIcon.innerHTML = _mod4StatusIcon("check");
        if (headlineEl) headlineEl.textContent = `Comparable performance when predicting '${targetName}' on real-world records.`;
        if (subEl) subEl.textContent = `The two models achieved close results across the evaluated metrics on this held-out split.${uncertSuffix}`;
      }

      if (statsEl) {
        statsEl.innerHTML = `
          <div class="m4v-stat">
            <span class="m4v-stat-ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><rect x="4" y="12" width="4" height="8" rx="1"/><rect x="10" y="6" width="4" height="14" rx="1"/><rect x="16" y="10" width="4" height="10" rx="1"/></svg></span>
            <span class="m4v-stat-val">${favs.length} / ${metrics.length}</span>
            <span class="m4v-stat-lbl">Metrics Evaluated</span>
          </div>
          <div class="m4v-stat">
            <span class="m4v-stat-ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.66 3.58 3 8 3s8-1.34 8-3V6"/><path d="M4 12v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6"/></svg></span>
            <span class="m4v-stat-val">${testN !== null ? testN.toLocaleString() : "—"}</span>
            <span class="m4v-stat-lbl">Test Records</span>
          </div>
          <div class="m4v-stat">
            <span class="m4v-stat-ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg></span>
            <span class="m4v-stat-val">${largest && typeof largest.delta === "number" ? `${largest.delta > 0 ? "+" : ""}${largest.delta.toFixed(3)}` : "—"}</span>
            <span class="m4v-stat-lbl">${escapeHtml(largest ? `Gap (${largest.name})` : "Largest Gap")}</span>
          </div>
        `;
      }

      // 2. 2x2 Metric Comparison Cards + Right Terms Card
      if (cmpSec) cmpSec.hidden = false;
      if (barsEl) {
        barsEl.innerHTML = "";
        metrics.forEach((m) => {
          const rv = typeof m.real === "number" ? m.real : null;
          const sv = typeof m.synth === "number" ? m.synth : null;
          const d = typeof m.delta === "number" ? m.delta : null;
          const maxScale = m.unbounded ? Math.max(Math.abs(rv || 0), Math.abs(sv || 0), 1) : 1;
          const rw = rv !== null ? Math.max(3, Math.min(100, (Math.max(0, rv) / maxScale) * 100)) : 0;
          const sw = sv !== null ? Math.max(3, Math.min(100, (Math.max(0, sv) / maxScale) * 100)) : 0;
          const fav = d === null ? null : (m.lowerBetter ? -d : d);
          const dCls = fav === null ? "" : (fav > 0.005 ? "is-good" : (fav < -0.005 ? "is-bad" : ""));
          const card = document.createElement("div");
          card.className = "m4v-mcard";
          card.setAttribute("role", "button");
          card.setAttribute("tabindex", "0");
          card.innerHTML = `
            <div class="m4v-mcard-icon">${_mod4MetricIconSvg(m.name)}</div>
            <div>
              <div class="m4v-mcard-name">${escapeHtml(m.name)}</div>
              <div class="m4v-mcard-cue">${escapeHtml(_mod4MetricShortCue(m.name))}</div>
            </div>
            <div class="m4v-mcard-bars">
              <div class="m4v-mb-row">
                <div class="m4v-mb-track"><div class="m4v-mb-fill is-real" style="width:${rw.toFixed(1)}%"></div></div>
                <span class="m4v-mb-val">${escapeHtml(_fmtMetric(rv))}</span>
              </div>
              <div class="m4v-mb-row">
                <div class="m4v-mb-track"><div class="m4v-mb-fill is-synth" style="width:${sw.toFixed(1)}%"></div></div>
                <span class="m4v-mb-val is-synth">${escapeHtml(_fmtMetric(sv))}</span>
              </div>
            </div>
            <div class="m4v-mcard-diff ${dCls}">
              <span class="m4v-diff-num">${d !== null ? `${d > 0 ? "+" : ""}${d.toFixed(3)}` : "—"}</span>
              <span class="m4v-diff-lbl">Difference</span>
            </div>
          `;
          card.addEventListener("click", _mod4OpenTermsModal);
          card.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); _mod4OpenTermsModal(); } });
          barsEl.appendChild(card);
        });
      }

      if (termsMiniEl) {
        termsMiniEl.innerHTML = metrics.map((m) => `
          <div class="m4v-tm-item">
            <span class="m4v-tm-ico">${_mod4MetricIconSvg(m.name)}</span>
            <div>
              <div class="m4v-tm-name">${escapeHtml(m.name)}</div>
              <div class="m4v-tm-desc">${escapeHtml(_mod4MetricShortCue(m.name))}.</div>
            </div>
          </div>
        `).join("");
      }

      // 3. Notable Observation Band (grounded strictly in real metrics)
      if (obsBand && obsHeadline && obsEvidence && interpEl) {
        let obsTone = "tone-positive";
        let bodyTxt = "Both models achieved similar scores across the evaluated metrics on this held-out real split.";
        let takeawayTxt = "Synthetic data retained useful predictive signal for this task.";
        let tallyVal = `${tied} of ${favs.length} comparable`;

        if (favs.length === 0) {
          obsTone = "tone-caution";
          bodyTxt = "One or more comparison values are missing for this audit.";
          takeawayTxt = "Insufficient paired values to summarize.";
          tallyVal = `${metrics.length} shown`;
        } else if (higher === favs.length) {
          obsTone = "tone-positive";
          bodyTxt = `The model trained on synthetic data scored above the real-trained model across all ${favs.length} metrics${largest ? `, with the largest gain in ${largest.name}` : ""}.`;
          takeawayTxt = "Synthetic data supported predictive utility on this evaluated task.";
          tallyVal = `${higher} / ${favs.length} more favorable`;
        } else if (lower === favs.length) {
          obsTone = "tone-caution";
          bodyTxt = `The model trained on synthetic data scored below the real-trained model on all ${favs.length} metrics${largest ? `, most notably in ${largest.name}` : ""}.`;
          takeawayTxt = "Review downstream risk before relying on synthetic training data.";
          tallyVal = `${lower} / ${favs.length} lower`;
        } else if (higher > 0 && lower > 0) {
          obsTone = "tone-caution";
          bodyTxt = `Performance varied by metric${largest ? `, with the largest difference in ${largest.name}` : ""}. Prioritize the metric most relevant to your decision.`;
          takeawayTxt = "Mixed trade-offs observed across evaluation metrics.";
          tallyVal = `${higher} higher · ${lower} lower`;
        }

        obsBand.className = `m4v-obs ${obsTone}`;
        if (obsIcon) obsIcon.innerHTML = `<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor"><rect x="4" y="13" width="4" height="7" rx="1"/><rect x="10" y="9" width="4" height="11" rx="1"/><rect x="16" y="4" width="4" height="16" rx="1"/></svg>`;
        if (obsBadgeIcon) obsBadgeIcon.innerHTML = _mod4StatusIcon(obsTone === "tone-positive" ? "check" : "alert");
        interpEl.textContent = bodyTxt;
        obsHeadline.textContent = takeawayTxt;

        const evBits = [tallyVal];
        if (largest && typeof largest.delta === "number") evBits.push(`Largest gap: ${largest.name} ${largest.delta > 0 ? "+" : ""}${largest.delta.toFixed(3)}`);
        if (testN !== null) evBits.push(`${testN.toLocaleString()} held-out real records`);
        obsEvidence.innerHTML = evBits.map((b) => `<span>${escapeHtml(b)}</span>`).join(`<span style="opacity:0.45;">&middot;</span>`);
        obsBand.hidden = false;
      }
    }

    // 4. Subgroup Performance Card (Donut + Legend + Key Insight)
    _mod4Subgroups = Array.isArray(m4Res?.subgroup_results) ? m4Res.subgroup_results : [];
    if (_mod4Subgroups.length > 0 && sgSec && sgDonutHost && sgLegend && sgLine) {
      const counts = { ok: 0, concern: 0, insuff: 0 };
      _mod4Subgroups.forEach((sg) => {
        const k = _mod4ClassifySubgroup(sg).key;
        if (k === "insufficient") counts.insuff += 1;
        else if (k === "decline" || k === "concern") counts.concern += 1;
        else counts.ok += 1;
      });
      const segs = [
        { label: "Comparable", count: counts.ok, color: "#124532" },
        { label: "With Concern", count: counts.concern, color: "#c8922d" },
        { label: "Insufficient Evidence", count: counts.insuff, color: "#98a69e" },
      ];
      sgDonutHost.innerHTML = _mod4RenderSgDonut(_mod4Subgroups.length, segs);
      sgLegend.innerHTML = segs.map((s) => `
        <div class="m4v-sg-leg-row">
          <span class="m4v-sg-leg-left"><i class="m4v-sg-dot" style="background:${s.color};"></i>${escapeHtml(s.label)}</span>
          <span class="m4v-sg-cnt">${s.count}</span>
        </div>
      `).join("");

      const topConcern = [..._mod4Subgroups]
        .filter((s) => ["decline", "concern"].includes(_mod4ClassifySubgroup(s).key))
        .sort((a, b) => Math.abs(b.delta_f1 || 0) - Math.abs(a.delta_f1 || 0))[0];
      if (insightIcon) insightIcon.innerHTML = _mod4StatusIcon(topConcern ? "alert" : "check");
      if (topConcern) {
        sgLine.textContent = `Notable difference observed for ${_mod4HumanGroupName(topConcern)}${counts.insuff ? ` (${counts.insuff} group${counts.insuff === 1 ? "" : "s"} had insufficient sample size).` : "."}`;
      } else {
        sgLine.textContent = `No confirmed performance drops across ${_mod4Subgroups.length} evaluated groups${counts.insuff ? ` (${counts.insuff} had insufficient sample size).` : "."}`;
      }
      sgSec.hidden = false;
    } else if (sgSec) {
      sgSec.hidden = true;
    }

    // Secondary Methodology Modal metadata
    const overlapEl = document.getElementById("mod4OverlapCount");
    const provTitleEl = document.getElementById("mod4ProvenanceStatusTitle");
    const provDescEl = document.getElementById("mod4ProvenanceStatusDesc");
    const modelFamilyEl = document.getElementById("mod4ModelFamilyLabel");
    const seedLabelEl = document.getElementById("mod4SeedLabel");
    const sizeConfEl = document.getElementById("mod4SizeConfoundingFlag");
    const sizeCountEl = document.getElementById("mod4SizeMatchedCount");
    const sizeDescEl = document.getElementById("mod4SizeMatchedDesc");
    if (m4Res) {
      const prov = m4Res.provenance_check || m4Res.provenance || {};
      if (overlapEl) {
        const cnt = typeof prov.exact_record_overlap_count === "number" ? `${prov.exact_record_overlap_count} records` : "Not recorded";
        const ratio = typeof prov.exact_overlap_ratio === "number" ? ` (${(prov.exact_overlap_ratio * 100).toFixed(1)}%)` : "";
        overlapEl.textContent = `${cnt}${ratio}`;
      }
      if (provTitleEl) {
        const leakFlag = prov.leakage_risk_detected === true;
        provTitleEl.textContent = prov.status === "passed" && !leakFlag
          ? "Test-Set Isolation — Passed"
          : (prov.status === "failed" || leakFlag ? "Test-Set Isolation — Failed" : "Test-Set Isolation — Review Required");
      }
      if (provDescEl) provDescEl.textContent = prov.details || "";
      if (modelFamilyEl) modelFamilyEl.textContent = m4Res.classifier_family || res.classifier_family || "Not recorded";
      const sv = m4Res.task_config?.random_state;
      if (seedLabelEl) seedLabelEl.textContent = typeof sv === "number" ? `random_state = ${sv}` : "Not configured";
      const sm = m4Res.size_matched_comparison;
      if (sizeConfEl) sizeConfEl.textContent = sm ? (sm.real_train_record_count !== sm.synthetic_full_record_count ? "Size asymmetry present" : "Matched") : "Not evaluated";
      if (sizeCountEl) sizeCountEl.textContent = sm && typeof sm.matched_training_size === "number" ? `${sm.matched_training_size.toLocaleString()} records each` : "—";
      if (sizeDescEl) sizeDescEl.textContent = sm?.disclosure || "";
    }

    // Secondary Advanced Analysis controls (custom sessions only)
    const evalControls = document.getElementById("mod4EvalControls");
    const targetSelect = document.getElementById("mod4TargetSelect");
    const posLabelWrap = document.getElementById("mod4PositiveLabelWrap");
    const posLabelSelect = document.getElementById("mod4PositiveLabel");
    const evalBtn = document.getElementById("btnMod4Evaluate");
    if (evalControls && targetSelect && evalBtn) {
      if (sessionId === "benchmark") {
        evalControls.style.display = "none";
      } else {
        evalControls.style.display = "flex";
        evalControls.dataset.sessionId = sessionId;
        const prevTarget = res?.target_column || "";
        const prevPosLabel = (res?.positive_class !== undefined && res?.positive_class !== null) ? String(res.positive_class) : null;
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
          targetSelect.addEventListener("change", () => populatePositiveLabelSelect(evalControls.dataset.sessionId, targetSelect.value, posLabelWrap, posLabelSelect, null));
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
            }
          });
        }
      }
    }
  } catch (err) {
    if (loadSeq !== _mod4LoadSeq) return;
    console.error("Failed to load predictive performance:", err);
    const m4Meta = _buildUnavailableMeta("Predictive Performance", err?.data || null, err);
    if (bandEl) bandEl.className = `m4v-banner ${m4Meta.tone === "failed" ? "tone-err" : "tone-neutral"}`;
    if (bannerIcon) bannerIcon.innerHTML = _mod4StatusIcon(m4Meta.tone === "failed" ? "alert" : "info");
    if (statusPill) statusPill.textContent = m4Meta.statusLabel;
    if (headlineEl) headlineEl.textContent = m4Meta.reason;
    if (subEl) subEl.textContent = m4Meta.requiredAction ? `Required Action: ${m4Meta.requiredAction}` : "";
    if (statsEl) statsEl.innerHTML = "";
    if (cmpSec) cmpSec.hidden = true;
    if (obsBand) obsBand.hidden = true;
    if (obsHeadline) obsHeadline.textContent = "";
    if (obsEvidence) obsEvidence.innerHTML = "";
    if (interpEl) interpEl.textContent = "";
    _mod4CurrentMetrics = [];
    _mod4CurrentMeta = null;
  }
}


let _mod5PreviewSeq = 0;
let _mod5PreviewBlobUrl = null;
let _mod5PreviewSessionId = null;

function _revokeMod5PreviewBlob() {
  if (_mod5PreviewBlobUrl) {
    try { window.URL.revokeObjectURL(_mod5PreviewBlobUrl); } catch (_) {}
    _mod5PreviewBlobUrl = null;
    _mod5PreviewSessionId = null;
  }
}

export async function loadRobustnessTab(sessionId = "benchmark") {
  const sid = sessionId || State.activeSessionId || "benchmark";
  const seq = ++_mod5PreviewSeq;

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

  const inlineUrl = `/api/reports/pdf?session_id=${encodeURIComponent(sid)}&inline=1`;
  const openLink = document.getElementById("mod5PreviewOpenLink");
  if (openLink) openLink.href = inlineUrl;

  const loadingEl = document.getElementById("mod5PreviewLoading");
  const errorEl = document.getElementById("mod5PreviewError");
  const errorTextEl = document.getElementById("mod5PreviewErrorText");
  const retryBtn = document.getElementById("btnMod5PreviewRetry");
  const frameEl = document.getElementById("mod5PdfPreviewFrame");

  if (!frameEl) return;

  if (retryBtn) {
    retryBtn.onclick = () => {
      _revokeMod5PreviewBlob();
      loadRobustnessTab(sid);
    };
  }

  if (loadingEl) loadingEl.hidden = false;
  if (errorEl) errorEl.hidden = true;
  frameEl.hidden = true;

  try {
    const resp = await fetch(inlineUrl, { cache: "no-store" });
    if (seq !== _mod5PreviewSeq) return;

    if (!resp.ok) {
      const errJson = await resp.json().catch(() => ({}));
      throw new Error(errJson.message || `Server returned HTTP ${resp.status}`);
    }

    const contentType = (resp.headers.get("content-type") || "").toLowerCase();
    if (!contentType.includes("application/pdf")) {
      throw new Error("The server did not return a valid PDF document.");
    }

    const blob = await resp.blob();
    if (seq !== _mod5PreviewSeq) return;
    if (!blob || blob.size === 0) {
      throw new Error("The generated PDF report is empty.");
    }

    const openLinkUrl = `${inlineUrl}#navpanes=0`;
    if (openLink) openLink.href = openLinkUrl;

    _revokeMod5PreviewBlob();
    _mod5PreviewBlobUrl = window.URL.createObjectURL(blob);
    _mod5PreviewSessionId = sid;

    frameEl.src = `${_mod5PreviewBlobUrl}#navpanes=0&zoom=page-width`;
    frameEl.hidden = false;
    if (loadingEl) loadingEl.hidden = true;
    if (errorEl) errorEl.hidden = true;
  } catch (err) {
    if (seq !== _mod5PreviewSeq) return;
    console.warn("Failed to load PDF report preview:", err);
    _revokeMod5PreviewBlob();
    frameEl.removeAttribute("src");
    frameEl.hidden = true;
    if (loadingEl) loadingEl.hidden = true;
    if (errorEl) errorEl.hidden = false;
    if (errorTextEl) {
      errorTextEl.textContent = _sanitizeUserReason(
        err?.message,
        "The PDF audit report could not be generated because the requested session is unavailable or incomplete."
      );
    }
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

/**
 * Client-side State Manager for Avishkar
 */

export const State = {
  activeSessionId: null,
  mode: "empty",
  lifecycleState: "DOMAIN",
  sessions: [],
  activeTab: "overview",
  provenance: null,
  kpis: null,
  workflow: {
    currentStep: 1, // 1: Domain, 2: Path, 3: Ingestion, 4: Validation, 5: Review, 6: Audit
    domain: null, // "Banking", "Education", "Finance", "Healthcare", "Custom"
    customDomain: "",
    path: null // "path_a" (both) or "path_b" (synthetic only)
  },
  uploadWorkspace: {
    realFile: null,
    synthFile: null,
    ingestResult: null,
    columnMapping: {},
    isHoldout: false,
    selectedTargetCol: null,
    selectedReferenceCandidate: null,
    currentValidationReport: null
  },
  localGaps: {
    status: "all",
    dimension: null,
    search: "",
    sortBy: "gap_p_value_adjusted_bh",
    sortOrder: "asc",
    page: 1,
    pageSize: 25,
    data: null,
    selectedItem: null
  },
  charts: {
    tvdChart: null,
    utilityChart: null,
    gfiDistChart: null,
    agqTypesChart: null,
    agqDetailChart: null,
    agqModalChart: null
  }
};


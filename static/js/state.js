/**
 * Client-side State Manager for Avishkar
 */

export const State = {
  activeTab: "overview",
  provenance: null,
  kpis: null,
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
    utilityChart: null
  }
};

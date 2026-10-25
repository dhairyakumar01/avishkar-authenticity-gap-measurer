/**
 * API Client Module: Centralized HTTP communication with Flask backend
 */

export const API = {
  async get(url, params = {}) {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== "") {
        query.append(key, value);
      }
    }
    const fullUrl = query.toString() ? `${url}?${query.toString()}` : url;
    try {
      const response = await fetch(fullUrl, {
        headers: { "Accept": "application/json" }
      });
      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.message || `HTTP error ${response.status}`);
      }
      return await response.json();
    } catch (err) {
      console.error(`API Error on ${url}:`, err);
      throw err;
    }
  },

  getProvenance() {
    return this.get("/api/dataset/provenance");
  },

  getOverviewKPIs() {
    return this.get("/api/overview/kpis");
  },

  getLocalGaps(params) {
    return this.get("/api/local-gaps", params);
  },

  getLocalGapDetail(subgroupId) {
    return this.get(`/api/local-gaps/${encodeURIComponent(subgroupId)}`);
  },

  getControlledKnockouts() {
    return this.get("/api/controlled-experiments/knockouts");
  },

  getControlledUtility() {
    return this.get("/api/controlled-experiments/utility");
  },

  getGlobalFidelity() {
    return this.get("/api/global-fidelity/summary");
  },

  getDataPreparation() {
    return this.get("/api/data-preparation/schema");
  }
};

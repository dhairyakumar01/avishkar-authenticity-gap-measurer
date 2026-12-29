/**
 * API Client Module: Centralized HTTP communication with Flask backend
 */

function _nonJsonErrorMessage(status) {
  if (status === 502 || status === 503 || status === 504) {
    return `Server timed out or ran out of memory (HTTP ${status}). Try reducing group depth to "1-Column Groups Only" or excluding ID/high-cardinality columns, then retry.`;
  }
  return `HTTP error ${status}: Server returned non-JSON response.`;
}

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
        const err = new Error(errorData.message || errorData.reason || `HTTP error ${response.status}`);
        err.status = response.status;
        err.data = errorData;
        throw err;
      }
      return await response.json();
    } catch (err) {
      console.error(`API GET Error on ${url}:`, err);
      throw err;
    }
  },

  async postJson(url, data = {}) {
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json"
        },
        body: JSON.stringify(data)
      });
      let resJson;
      try {
        resJson = await response.json();
      } catch (jsonErr) {
        if (!response.ok) {
          throw new Error(_nonJsonErrorMessage(response.status));
        }
        throw new Error(`Malformed JSON response from server (${response.status}): ${jsonErr.message}`);
      }
      if (!response.ok || (resJson && resJson.error)) {
        throw new Error(resJson?.message || `HTTP error ${response.status}`);
      }
      return resJson;
    } catch (err) {
      console.error(`API POST JSON Error on ${url}:`, err);
      throw err;
    }
  },

  async postForm(url, formData) {
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: {
          "Accept": "application/json"
        },
        body: formData
      });
      let resJson;
      try {
        resJson = await response.json();
      } catch (jsonErr) {
        if (!response.ok) {
          throw new Error(_nonJsonErrorMessage(response.status));
        }
        throw new Error(`Malformed JSON response from server (${response.status}): ${jsonErr.message}`);
      }
      if (!response.ok || (resJson && resJson.error)) {
        throw new Error(resJson?.message || `HTTP error ${response.status}`);
      }
      return resJson;
    } catch (err) {
      console.error(`API POST Form Error on ${url}:`, err);
      throw err;
    }
  },

  getSessions() {
    return this.get("/api/audit/sessions");
  },

  switchSession(sessionId) {
    return this.postJson(`/api/audit/switch/${encodeURIComponent(sessionId)}`);
  },

  resetWorkspace() {
    return this.postJson("/api/audit/reset");
  },

  uploadDatasets(formData, onProgress = null) {
    if (typeof onProgress !== "function") {
      return this.postForm("/api/audit/upload", formData);
    }
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/audit/upload", true);
      xhr.upload.addEventListener("progress", (evt) => {
        if (evt.lengthComputable && evt.total > 0) {
          const pct = Math.min(100, Math.round((evt.loaded / evt.total) * 100));
          onProgress("uploading", pct);
        }
      });
      xhr.upload.addEventListener("load", () => {
        onProgress("validating", 100);
      });
      xhr.addEventListener("load", () => {
        let resJson = null;
        try {
          resJson = JSON.parse(xhr.responseText || "{}");
        } catch (jsonErr) {
          if (xhr.status < 200 || xhr.status >= 300) {
            reject(new Error(_nonJsonErrorMessage(xhr.status)));
            return;
          }
          reject(new Error(`Malformed JSON response from server (${xhr.status}): ${jsonErr.message}`));
          return;
        }
        if (xhr.status < 200 || xhr.status >= 300 || (resJson && resJson.error)) {
          reject(new Error(resJson?.message || `HTTP error ${xhr.status}`));
          return;
        }
        resolve(resJson);
      });
      xhr.addEventListener("error", () => reject(new Error("Network error while uploading datasets.")));
      xhr.addEventListener("abort", () => reject(new Error("Upload canceled.")));
      xhr.send(formData);
    });
  },

  runAudit(config) {
    return this.postJson("/api/audit/run", config);
  },

  getAuditStatus(sessionId) {
    return this.get("/api/audit/status", sessionId ? { session_id: sessionId } : {});
  },

  getProvenance(sessionId) {
    return this.get("/api/dataset/provenance", sessionId ? { session_id: sessionId } : {});
  },

  getOverviewKPIs(sessionId) {
    return this.get("/api/overview/kpis", sessionId ? { session_id: sessionId } : {});
  },

  getLocalGaps(params = {}) {
    return this.get("/api/local-gaps", params);
  },

  getLocalGapDetail(subgroupId, sessionId) {
    return this.get(`/api/local-gaps/${encodeURIComponent(subgroupId)}`, sessionId ? { session_id: sessionId } : {});
  },

  getControlledKnockouts(sessionId) {
    return this.get("/api/controlled-experiments/knockouts", sessionId ? { session_id: sessionId } : {});
  },

  getControlledUtility(sessionId) {
    return this.get("/api/controlled-experiments/utility", sessionId ? { session_id: sessionId } : {});
  },

  evaluateDownstreamUtility(payload) {
    return this.postJson("/api/downstream-utility/evaluate", payload);
  },

  getGlobalFidelity(sessionId) {
    return this.get("/api/global-fidelity/summary", sessionId ? { session_id: sessionId } : {});
  },

  getDataPreparation(sessionId) {
    return this.get("/api/data-preparation/schema", sessionId ? { session_id: sessionId } : {});
  },

  searchPublicDatasets(domain, query) {
    return this.get("/api/public-datasets/search", { domain, query });
  },

  inspectPublicDataset(repoId) {
    return this.get("/api/public-datasets/inspect", { repo_id: repoId });
  },

  retrievePublicDataset(repoId, filePath) {
    return this.postJson("/api/public-datasets/retrieve", { repo_id: repoId, file_path: filePath });
  },

  getValidationReport(sessionId) {
    return this.get("/api/validation/report", sessionId ? { session_id: sessionId } : {});
  },

  resolveColumnMapping(sessionId, mapping) {
    return this.postJson("/api/validation/resolve/mapping", { session_id: sessionId, mapping });
  },

  resolveExcludeColumn(sessionId, column) {
    return this.postJson("/api/validation/resolve/exclude", { session_id: sessionId, column });
  },

  resolveColumnType(sessionId, column, targetType) {
    return this.postJson("/api/validation/resolve/type", { session_id: sessionId, column, target_type: targetType });
  },

  getReferenceReality(sessionId) {
    return this.get("/api/reference/reality", sessionId ? { session_id: sessionId } : {});
  },

  updateReferenceMetadata(sessionId, metadata) {
    return this.postJson("/api/reference/metadata", { session_id: sessionId, metadata });
  },

  revalidateDatasets(sessionId) {
    return this.postJson("/api/validation/revalidate", { session_id: sessionId });
  },

  replaceDataset(sessionId, role, file) {
    const formData = new FormData();
    formData.append("session_id", sessionId);
    formData.append("role", role);
    formData.append("file", file);
    return this.postForm("/api/validation/replace-dataset", formData);
  },

  getGlobalFidelitySummary(sessionId) {
    return this.get("/api/global-fidelity/summary", sessionId ? { session_id: sessionId } : {});
  },

  getLocalRealityCoverageSummary(sessionId) {
    return this.get("/api/local-reality-coverage/summary", sessionId ? { session_id: sessionId } : {});
  },

  getAuthenticityGapSummary(sessionId) {
    return this.get("/api/authenticity-gap/summary", sessionId ? { session_id: sessionId } : {});
  },

  getOverviewKpis(sessionId) {
    return this.get("/api/overview/kpis", sessionId ? { session_id: sessionId } : {});
  }
};



/**
 * UI Component Helpers: Table renderers, Badges, Modals
 */

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function getStatusBadge(status) {
  const map = {
    "statistically_supported_missing": { label: "Missing in Synthetic", class: "badge-missing" },
    "statistically_supported_underrepresented": { label: "Underrepresented", class: "badge-under" },
    "statistically_supported_overrepresented": { label: "Overrepresented", class: "badge-over" },
    "statistically_supported_divergence": { label: "Divergent", class: "badge-divergence" },
    "statistically_supported_equivalence": { label: "Equivalent", class: "badge-equivalence" },
    "indeterminate_evidence": { label: "Indeterminate", class: "badge-indeterminate" },
    "descriptive_gap_unconfirmed": { label: "Descriptive Only", class: "badge-indeterminate" },
  };

  const item = map[status] || { label: status, class: "badge-indeterminate" };
  return `<span class="status-badge ${escapeHtml(item.class)}">${escapeHtml(item.label)}</span>`;
}

export function formatPValue(p) {
  if (p === null || p === undefined) return "N/A";
  if (p < 0.0001) {
    return p.toExponential(2);
  }
  return p.toFixed(4);
}

export function renderLocalGapsTable(items, tbodyEl, onRowClick) {
  if (!items || items.length === 0) {
    tbodyEl.innerHTML = `
      <tr>
        <td colspan="7" style="text-align: center; padding: 32px; color: var(--text-subtle);">
          No candidate subgroups match the selected filters.
        </td>
      </tr>
    `;
    return;
  }

  tbodyEl.innerHTML = items.map((item) => {
    const ciStr = `[${item.ci_lower_95.toFixed(3)}, ${item.ci_upper_95.toFixed(3)}]`;
    const rrStr = item.relative_representation_ratio !== null ? item.relative_representation_ratio.toFixed(2) : "0.00";
    const dimBadge = item.dimension === 1 ? "1D" : "2D";

    return `
      <tr data-id="${escapeHtml(item.id)}">
        <td><span style="font-weight: 600; font-size: 0.75rem; padding: 2px 6px; background: #e2e8f0; border-radius: 3px;">${dimBadge}</span></td>
        <td style="font-weight: 500;">${escapeHtml(item.description)}</td>
        <td>${getStatusBadge(item.status)}</td>
        <td class="num">${Number(item.reference_count || 0)} / ${Number(item.synthetic_count || 0)}</td>
        <td class="num" style="font-family: var(--font-mono);">${escapeHtml(ciStr)}</td>
        <td class="num" style="font-weight: 600;">${escapeHtml(rrStr)}</td>
        <td class="num">${escapeHtml(formatPValue(item.gap_p_value_adjusted_bh))}</td>
      </tr>
    `;
  }).join("");

  if (onRowClick) {
    tbodyEl.querySelectorAll("tr").forEach((row) => {
      row.addEventListener("click", () => {
        const id = row.getAttribute("data-id");
        const found = items.find((x) => x.id === id);
        if (found) onRowClick(found);
      });
    });
  }
}

export function openDrawer(item) {
  const backdrop = document.getElementById("drawerBackdrop");
  const content = document.getElementById("drawerDetails");
  if (!backdrop || !content || !item) return;

  const ciLo = item.ci_lower_95 !== null && item.ci_lower_95 !== undefined && Number.isFinite(Number(item.ci_lower_95)) ? Number(item.ci_lower_95).toFixed(4) : null;
  const ciHi = item.ci_upper_95 !== null && item.ci_upper_95 !== undefined && Number.isFinite(Number(item.ci_upper_95)) ? Number(item.ci_upper_95).toFixed(4) : null;
  const ciStr = ciLo !== null && ciHi !== null ? `[${ciLo}, ${ciHi}]` : "Not computed";
  const absDiff = item.absolute_difference !== null && item.absolute_difference !== undefined && Number.isFinite(Number(item.absolute_difference)) ? Number(item.absolute_difference).toFixed(4) : "Not computed";
  const rrVal = item.relative_representation_ratio !== null && item.relative_representation_ratio !== undefined && Number.isFinite(Number(item.relative_representation_ratio)) ? Number(item.relative_representation_ratio).toFixed(3) : "Not computed";
  const refTotalStr = item.reference_total !== null && item.reference_total !== undefined ? Number(item.reference_total).toLocaleString() : "—";
  const synTotalStr = item.synthetic_total !== null && item.synthetic_total !== undefined ? Number(item.synthetic_total).toLocaleString() : "—";
  const rawP = formatPValue(item.gap_p_value_raw);
  const adjP = formatPValue(item.gap_p_value_adjusted_bh);
  const tostP = formatPValue(item.tost_p_value_adjusted_bh);

  content.innerHTML = `
    <div class="detail-item">
      <div class="detail-label">Group</div>
      <div class="detail-value" style="font-size: 1.05rem; font-weight: 700;">${escapeHtml(item.description)}</div>
      <div style="font-size: 0.78rem; color: var(--text-subtle); margin-top: 2px;">${Number(item.dimension || 1)}-column group</div>
    </div>

    <div class="detail-item">
      <div class="detail-label">Status</div>
      <div>${getStatusBadge(item.status)}</div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px;">
      <div class="detail-item">
        <div class="detail-label">Real Data (of ${refTotalStr})</div>
        <div class="detail-value">${(item.reference_count || 0).toLocaleString()} (${((item.reference_prevalence || 0) * 100).toFixed(2)}%)</div>
      </div>
      <div class="detail-item">
        <div class="detail-label">Synthetic Data (of ${synTotalStr})</div>
        <div class="detail-value">${(item.synthetic_count || 0).toLocaleString()} (${((item.synthetic_prevalence || 0) * 100).toFixed(2)}%)</div>
      </div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px;">
      <div class="detail-item">
        <div class="detail-label">Share Difference (Synth &minus; Real)</div>
        <div class="detail-value">${absDiff}</div>
      </div>
      <div class="detail-item">
        <div class="detail-label">Coverage Ratio</div>
        <div class="detail-value">${rrVal}</div>
      </div>
    </div>

    <div class="detail-item">
      <div class="detail-label">Summary</div>
      <div style="font-size: 0.88rem; line-height: 1.5; color: var(--text-main); background: #f2efe8; padding: 12px; border-radius: 6px; border-left: 3px solid var(--primary);">
        ${escapeHtml(item.interpretation || 'No additional notes.')}
      </div>
    </div>

    <details class="method-disclosure">
      <summary>View Technical Details</summary>
      <div class="method-disclosure-body" style="display: flex; flex-direction: column; gap: 10px;">
        <div class="detail-item">
          <div class="detail-label">Estimated Difference Range (95%)</div>
          <div class="detail-value" style="font-size: 0.84rem;">${ciStr}</div>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
          <div class="detail-item">
            <div class="detail-label">Raw Evidence Score</div>
            <div class="detail-value" style="font-size: 0.84rem;">${rawP}</div>
          </div>
          <div class="detail-item">
            <div class="detail-label">Adjusted Evidence Score</div>
            <div class="detail-value" style="font-size: 0.84rem; font-weight: 700; color: ${item.gap_p_value_adjusted_bh < 0.05 ? '#92201b' : 'inherit'};">${adjP}</div>
          </div>
        </div>
        <div class="detail-item">
          <div class="detail-label">Similarity Check Score</div>
          <div class="detail-value" style="font-size: 0.84rem;">${tostP} (Matched: ${item.tost_hypothesis_rejected ? 'Yes' : 'No'})</div>
        </div>
      </div>
    </details>
  `;

  backdrop.classList.add("open");
}

export function closeDrawer() {
  const backdrop = document.getElementById("drawerBackdrop");
  if (backdrop) backdrop.classList.remove("open");
}

/**
 * UI Component Helpers: Table renderers, Badges, Modals
 */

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
  return `<span class="status-badge ${item.class}">${item.label}</span>`;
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
      <tr data-id="${item.id}">
        <td><span style="font-weight: 600; font-size: 0.75rem; padding: 2px 6px; background: #e2e8f0; border-radius: 3px;">${dimBadge}</span></td>
        <td style="font-weight: 500;">${item.description}</td>
        <td>${getStatusBadge(item.status)}</td>
        <td class="num">${item.reference_count} / ${item.synthetic_count}</td>
        <td class="num" style="font-family: var(--font-mono);">${ciStr}</td>
        <td class="num" style="font-weight: 600;">${rrStr}</td>
        <td class="num">${formatPValue(item.gap_p_value_adjusted_bh)}</td>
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

  const ciStr = `[${item.ci_lower_95.toFixed(4)}, ${item.ci_upper_95.toFixed(4)}]`;
  const rawP = formatPValue(item.gap_p_value_raw);
  const adjP = formatPValue(item.gap_p_value_adjusted_bh);
  const tostP = formatPValue(item.tost_p_value_adjusted_bh);

  content.innerHTML = `
    <div class="detail-item">
      <div class="detail-label">Subgroup Identifier & Conjunction</div>
      <div class="detail-value" style="font-size: 1.1rem; font-weight: 700;">${item.description}</div>
      <div style="font-size: 0.8rem; color: var(--text-subtle); margin-top: 2px;">ID: ${item.id} (Dimension: ${item.dimension}D)</div>
    </div>

    <div class="detail-item">
      <div class="detail-label">Authenticity Classification</div>
      <div>${getStatusBadge(item.status)}</div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px;">
      <div class="detail-item">
        <div class="detail-label">Real Holdout Count (N=9,043)</div>
        <div class="detail-value">${item.reference_count} (${(item.reference_prevalence * 100).toFixed(2)}%)</div>
      </div>
      <div class="detail-item">
        <div class="detail-label">Synthetic Count (N=500)</div>
        <div class="detail-value">${item.synthetic_count} (${(item.synthetic_prevalence * 100).toFixed(2)}%)</div>
      </div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px;">
      <div class="detail-item">
        <div class="detail-label">Absolute Difference (p_synth - p_ref)</div>
        <div class="detail-value">${item.absolute_difference.toFixed(4)}</div>
      </div>
      <div class="detail-item">
        <div class="detail-label">Representation Ratio (RR)</div>
        <div class="detail-value">${item.relative_representation_ratio !== null ? item.relative_representation_ratio.toFixed(3) : "0.000"}</div>
      </div>
    </div>

    <div class="detail-item">
      <div class="detail-label">95% Newcombe Hybrid Score Interval</div>
      <div class="detail-value" style="background: var(--surface-subtle); padding: 8px 12px; border-radius: 4px;">
        ${ciStr}
      </div>
      <div style="font-size: 0.78rem; color: var(--text-muted); margin-top: 4px;">
        Asymmetric score interval safely bounded within [-1, 1].
      </div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px;">
      <div class="detail-item">
        <div class="detail-label">Fisher Exact Raw P-Value</div>
        <div class="detail-value">${rawP}</div>
      </div>
      <div class="detail-item">
        <div class="detail-label">FDR Adjusted P-Value (BH q=0.05)</div>
        <div class="detail-value" style="font-weight: 700; color: ${item.gap_p_value_adjusted_bh < 0.05 ? '#dc2626' : 'inherit'};">
          ${adjP}
        </div>
      </div>
    </div>

    <div class="detail-item">
      <div class="detail-label">TOST Equivalence P-Value (margin ±1.5%)</div>
      <div class="detail-value">${tostP} (Equivalence Confirmed: ${item.tost_hypothesis_rejected ? 'Yes' : 'No'})</div>
    </div>

    <div class="detail-item">
      <div class="detail-label">Statistical Interpretation</div>
      <div style="font-size: 0.88rem; line-height: 1.5; color: var(--text-main); background: #f8fafc; padding: 12px; border-radius: 6px; border-left: 3px solid var(--primary);">
        ${item.interpretation || 'No special interpretation flag.'}
      </div>
    </div>
  `;

  backdrop.classList.add("open");
}

export function closeDrawer() {
  const backdrop = document.getElementById("drawerBackdrop");
  if (backdrop) backdrop.classList.remove("open");
}

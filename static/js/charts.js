/**
 * Chart.js Integration Module for Avishkar
 */

import { State } from "./state.js";

export function renderTvdChart(canvasId, tvdMap) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart) return;

  if (State.charts.tvdChart) {
    State.charts.tvdChart.destroy();
  }

  const labels = Object.keys(tvdMap);
  const data = Object.values(tvdMap);

  State.charts.tvdChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [{
        label: "Total Variation Distance (TVD)",
        data: data,
        backgroundColor: "rgba(14, 62, 45, 0.78)",
        borderColor: "#0e3e2d",
        borderWidth: 1,
        borderRadius: 4
      }]
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: "rgba(20, 36, 29, 0.94)",
          callbacks: {
            label: (item) => ` TVD: ${item.formattedValue}`
          }
        }
      },
      scales: {
        x: {
          beginAtZero: true,
          suggestedMax: 0.35,
          grid: { color: "#e8e3d8" },
          ticks: { font: { family: "ui-monospace, monospace", size: 11 }, color: "#5d6e66" }
        },
        y: {
          grid: { display: false },
          ticks: { font: { weight: 500, size: 11 }, color: "#3c4e46" }
        }
      }
    }
  });
}

function _chartNum(v) {
  if (v === null || v === undefined || typeof v === "boolean") return null;
  const n = Number(v);
  return Number.isFinite(n) ? Number(n.toFixed(4)) : null;
}

export function renderUtilityChart(canvasId, utilityData) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart) return;

  if (State.charts.utilityChart) {
    State.charts.utilityChart.destroy();
    State.charts.utilityChart = null;
  }

  // Extract metrics strictly from real evaluation payload (supports binary, multiclass, and regression)
  const taskType = String((utilityData && utilityData.task_type) || "binary_classification").toLowerCase();
  let labels = ["Balanced Accuracy", "Macro F1", "ROC-AUC", "PR-AUC"];
  let datasets = [];

  if (utilityData && utilityData.trtr_baseline && utilityData.tstr_synthetic) {
    if (taskType === "regression") {
      labels = ["R² Score", "Explained Variance"];
      datasets = [
        {
          label: "Real Training (TRTR Baseline)",
          data: [
            _chartNum(utilityData.trtr_baseline.r2),
            _chartNum(utilityData.trtr_baseline.explained_variance),
          ],
          backgroundColor: "#0e3e2d",
          borderRadius: 4,
        },
        {
          label: "Synthetic Training (TSTR Synthetic)",
          data: [
            _chartNum(utilityData.tstr_synthetic.r2),
            _chartNum(utilityData.tstr_synthetic.explained_variance),
          ],
          backgroundColor: "#89a896",
          borderRadius: 4,
        },
      ];
    } else if (taskType === "multiclass_classification") {
      labels = ["Balanced Accuracy", "Macro F1", "Weighted F1", "Accuracy"];
      datasets = [
        {
          label: "Real Training (TRTR Baseline)",
          data: [
            _chartNum(utilityData.trtr_baseline.balanced_accuracy),
            _chartNum(utilityData.trtr_baseline.macro_f1),
            _chartNum(utilityData.trtr_baseline.weighted_f1),
            _chartNum(utilityData.trtr_baseline.accuracy),
          ],
          backgroundColor: "#0e3e2d",
          borderRadius: 4,
        },
        {
          label: "Synthetic Training (TSTR Synthetic)",
          data: [
            _chartNum(utilityData.tstr_synthetic.balanced_accuracy),
            _chartNum(utilityData.tstr_synthetic.macro_f1),
            _chartNum(utilityData.tstr_synthetic.weighted_f1),
            _chartNum(utilityData.tstr_synthetic.accuracy),
          ],
          backgroundColor: "#89a896",
          borderRadius: 4,
        },
      ];
    } else {
      datasets = [
        {
          label: "Real Training (TRTR Baseline)",
          data: [
            _chartNum(utilityData.trtr_baseline.balanced_accuracy),
            _chartNum(utilityData.trtr_baseline.macro_f1),
            _chartNum(utilityData.trtr_baseline.roc_auc),
            _chartNum(utilityData.trtr_baseline.pr_auc),
          ],
          backgroundColor: "#0e3e2d",
          borderRadius: 4,
        },
        {
          label: "Synthetic Training (TSTR Synthetic)",
          data: [
            _chartNum(utilityData.tstr_synthetic.balanced_accuracy),
            _chartNum(utilityData.tstr_synthetic.macro_f1),
            _chartNum(utilityData.tstr_synthetic.roc_auc),
            _chartNum(utilityData.tstr_synthetic.pr_auc),
          ],
          backgroundColor: "#89a896",
          borderRadius: 4,
        },
      ];
    }
  } else if (utilityData && utilityData.real_benchmark_trtr) {
    const bTRTR = utilityData.real_benchmark_trtr;
    const bControl = utilityData.synthetic_baseline_tstr || {};
    const b2D = utilityData.synthetic_knockout_2d || {};
    const b1D = utilityData.synthetic_knockout_1d || {};

    datasets = [
      {
        label: "Real Training (TRTR Baseline)",
        data: [bTRTR.balanced_accuracy_mean, bTRTR.macro_f1_mean, bTRTR.roc_auc_mean, bTRTR.pr_auc_mean].map(_chartNum),
        backgroundColor: "#0e3e2d",
        borderRadius: 4,
      },
      {
        label: "Synthetic Control Baseline",
        data: [bControl.balanced_accuracy_mean, bControl.macro_f1_mean, bControl.roc_auc_mean, bControl.pr_auc_mean].map(_chartNum),
        backgroundColor: "#89a896",
        borderRadius: 4,
      },
      {
        label: "Synthetic 2D Knockout (Small Defect)",
        data: [b2D.balanced_accuracy_mean, b2D.macro_f1_mean, b2D.roc_auc_mean, b2D.pr_auc_mean].map(_chartNum),
        backgroundColor: "#c28e3c",
        borderRadius: 4,
      },
      {
        label: "Synthetic 1D Knockout (Large Defect)",
        data: [b1D.balanced_accuracy_mean, b1D.macro_f1_mean, b1D.roc_auc_mean, b1D.pr_auc_mean].map(_chartNum),
        backgroundColor: "#a1463a",
        borderRadius: 4,
      },
    ];
  } else {
    // No utility data available — size canvas properly and wrap text so nothing clips
    const wrapW = Math.max(260, ctx.parentElement ? ctx.parentElement.clientWidth : 600);
    const wrapH = Math.max(180, ctx.parentElement ? ctx.parentElement.clientHeight : 260);
    ctx.width = wrapW;
    ctx.height = wrapH;
    const c2d = ctx.getContext("2d");
    if (c2d) {
      c2d.clearRect(0, 0, ctx.width, ctx.height);
      c2d.save();
      c2d.font = "500 13px Inter, system-ui, sans-serif";
      c2d.fillStyle = "#5d6e66";
      c2d.textAlign = "center";
      c2d.textBaseline = "middle";
      const msg = (utilityData && utilityData.reason)
        ? String(utilityData.reason)
        : "Predictive performance evaluation is unavailable for this audit session.";
      const maxTextW = Math.max(200, ctx.width - 48);
      const words = msg.split(/\s+/);
      const lines = [];
      let line = "";
      words.forEach((w) => {
        const test = line ? `${line} ${w}` : w;
        if (c2d.measureText(test).width > maxTextW && line) {
          lines.push(line);
          line = w;
        } else {
          line = test;
        }
      });
      if (line) lines.push(line);
      const lineH = 20;
      const startY = ctx.height / 2 - ((lines.length - 1) * lineH) / 2;
      lines.forEach((ln, idx) => c2d.fillText(ln, ctx.width / 2, startY + idx * lineH));
      c2d.restore();
    }
    return;
  }

  State.charts.utilityChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "top",
          labels: { boxWidth: 12, padding: 12, color: "#3c4e46", font: { size: 11, weight: 600 } }
        },
        tooltip: {
          backgroundColor: "rgba(20, 36, 29, 0.94)",
          callbacks: {
            label: (item) => {
              const v = item.raw;
              return v === null || v === undefined ? ` ${item.dataset.label}: Not computed` : ` ${item.dataset.label}: ${Number(v).toFixed(4)}`;
            }
          }
        }
      },
      scales: {
        y: {
          beginAtZero: true,
          suggestedMax: 1.0,
          grid: { color: "#e8e3d8" },
          ticks: { color: "#5d6e66", font: { family: "ui-monospace, monospace", size: 11 } }
        },
        x: {
          grid: { display: false },
          ticks: { color: "#3c4e46", font: { size: 11, weight: 500 } }
        }
      }
    }
  });
}

/**
 * Render Overlaid Dual-Series Distribution Chart for Global Fidelity (Module 1)
 * Supports numerical continuous curve / density histograms and categorical proportion bars
 */
export function renderGlobalFidelityDistChart(canvasId, featureData) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !featureData) return;

  if (State.charts.gfiDistChart) {
    State.charts.gfiDistChart.destroy();
    State.charts.gfiDistChart = null;
  }

  // Clear any stuck Chart.js tooltips when mouse leaves canvas
  ctx.onmouseleave = () => {
    if (State.charts.gfiDistChart && State.charts.gfiDistChart.tooltip) {
      State.charts.gfiDistChart.tooltip.setActiveElements([], { x: 0, y: 0 });
      State.charts.gfiDistChart.update("none");
    }
  };

  const isNumerical = featureData.type === "numerical";
  const unit = featureData.difference_unit ? featureData.difference_unit.trim() : "";

  if (isNumerical && featureData.chart_data) {
    const binCenters = featureData.chart_data.bin_centers || [];
    const realDensity = featureData.chart_data.real_density || [];
    const synthDensity = featureData.chart_data.synthetic_density || [];

    const labels = binCenters.map((val) => {
      if (Math.abs(val) >= 1000) return (val / 1000).toFixed(1) + "k";
      return Number.isInteger(val) ? String(val) : val.toFixed(1);
    });

    State.charts.gfiDistChart = new window.Chart(ctx, {
      type: "line",
      data: {
        labels: labels,
        datasets: [
          {
            label: "Real Reference Baseline",
            data: realDensity,
            borderColor: "#0e3e2d",
            backgroundColor: "rgba(14, 62, 45, 0.08)",
            borderWidth: 2.2,
            borderDash: [],
            pointRadius: 0,
            pointHoverRadius: 5,
            pointHitRadius: 10,
            fill: true,
            tension: 0.35,
          },
          {
            label: "Synthetic Target Dataset",
            data: synthDensity,
            borderColor: "#0f766e",
            backgroundColor: "rgba(15, 118, 110, 0.10)",
            borderWidth: 2.2,
            borderDash: [5, 4],
            pointRadius: 0,
            pointHoverRadius: 5,
            pointHitRadius: 10,
            fill: true,
            tension: 0.35,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: {
          mode: "index",
          intersect: false,
        },
        plugins: {
          legend: {
            display: true,
            position: "top",
            align: "end",
            labels: {
              boxWidth: 18,
              boxHeight: 4,
              usePointStyle: false,
              font: { family: "var(--font-sans, system-ui)", size: 11, weight: "600" },
              color: "#334155",
              padding: 10,
            },
          },
          tooltip: {
            enabled: true,
            mode: "index",
            intersect: false,
            animation: { duration: 100 },
            backgroundColor: "rgba(15, 23, 42, 0.92)",
            titleFont: { size: 11, weight: "600" },
            bodyFont: { size: 11 },
            padding: 8,
            cornerRadius: 6,
            caretSize: 4,
            callbacks: {
              title: (items) => {
                if (!items.length) return "";
                const val = items[0].label;
                return `Bin Center: ${val}${unit ? " " + unit : ""}`;
              },
              label: (item) => ` ${item.dataset.label}: ${(item.raw * 100).toFixed(2)}% of records`,
            },
          },
        },
        scales: {
          x: {
            title: {
              display: true,
              text: `Value (${unit ? unit : "feature units"}, binned intervals)`,
              font: { family: "var(--font-sans, system-ui)", size: 11, weight: "600" },
              color: "#475569",
              padding: { top: 6 },
            },
            grid: { display: false },
            ticks: {
              maxTicksLimit: 9,
              font: { family: "var(--font-mono, monospace)", size: 10 },
              color: "#64748b",
            },
          },
          y: {
            beginAtZero: true,
            title: {
              display: true,
              text: "Relative Frequency / Proportion (%)",
              font: { family: "var(--font-sans, system-ui)", size: 11, weight: "600" },
              color: "#475569",
              padding: { bottom: 6 },
            },
            grid: { color: "#f1f5f9" },
            ticks: {
              font: { family: "var(--font-mono, monospace)", size: 10 },
              color: "#64748b",
              callback: (val) => (val * 100).toFixed(0) + "%",
            },
          },
        },
      },
    });
  } else if (!isNumerical && featureData.chart_data) {
    const categories = featureData.chart_data.categories || [];
    const realProps = featureData.chart_data.real_proportions || [];
    const synthProps = featureData.chart_data.synthetic_proportions || [];

    State.charts.gfiDistChart = new window.Chart(ctx, {
      type: "bar",
      data: {
        labels: categories,
        datasets: [
          {
            label: "Real Reference Baseline",
            data: realProps,
            backgroundColor: "#0e3e2d",
            borderColor: "#0a2e22",
            borderWidth: 1,
            borderRadius: 4,
            barPercentage: 0.8,
            categoryPercentage: 0.85,
          },
          {
            label: "Synthetic Target Dataset",
            data: synthProps,
            backgroundColor: "#0f766e",
            borderColor: "#0d5c56",
            borderWidth: 1,
            borderRadius: 4,
            barPercentage: 0.8,
            categoryPercentage: 0.85,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: {
          mode: "index",
          intersect: false,
        },
        plugins: {
          legend: {
            display: true,
            position: "top",
            align: "end",
            labels: {
              boxWidth: 14,
              boxHeight: 10,
              font: { family: "var(--font-sans, system-ui)", size: 11, weight: "600" },
              color: "#334155",
              padding: 10,
            },
          },
          tooltip: {
            enabled: true,
            mode: "index",
            intersect: false,
            animation: { duration: 100 },
            backgroundColor: "rgba(15, 23, 42, 0.92)",
            titleFont: { size: 11, weight: "600" },
            bodyFont: { size: 11 },
            padding: 8,
            cornerRadius: 6,
            caretSize: 4,
            callbacks: {
              label: (item) => ` ${item.dataset.label}: ${(item.raw * 100).toFixed(1)}% of records`,
            },
          },
        },
        scales: {
          x: {
            title: {
              display: true,
              text: "Category Level",
              font: { family: "var(--font-sans, system-ui)", size: 11, weight: "600" },
              color: "#475569",
              padding: { top: 6 },
            },
            grid: { display: false },
            ticks: {
              maxRotation: 45,
              minRotation: 0,
              font: { size: 10 },
              color: "#64748b",
            },
          },
          y: {
            beginAtZero: true,
            suggestedMax: 0.35,
            title: {
              display: true,
              text: "Proportion of Records (%)",
              font: { family: "var(--font-sans, system-ui)", size: 11, weight: "600" },
              color: "#475569",
              padding: { bottom: 6 },
            },
            grid: { color: "#f1f5f9" },
            ticks: {
              font: { family: "var(--font-mono, monospace)", size: 10 },
              color: "#64748b",
              callback: (val) => (val * 100).toFixed(0) + "%",
            },
          },
        },
      },
    });
  }
}

/**
 * ============================================================================
 * MODULE 2: LOCAL REALITY COVERAGE CHARTS (Overview Dashboard & Modal)
 * ============================================================================
 */

export function renderLrcGapByGroupChart(canvasId, chartData) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !chartData) return;

  if (State.charts.lrcGapChart) {
    State.charts.lrcGapChart.destroy();
  }

  const labels = chartData.ranks ? chartData.ranks.map((r) => String(r)) : [];
  const values = chartData.values || [];
  const fullNames = chartData.full_names || [];

  State.charts.lrcGapChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Absolute gap (percentage points)",
          data: values,
          backgroundColor: "#1e5343",
          borderRadius: 4,
          barPercentage: 0.65,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            title: (items) => {
              const idx = items[0].dataIndex;
              return fullNames[idx] ? `Group #${labels[idx]}: ${fullNames[idx]}` : `Group #${labels[idx]}`;
            },
            label: (item) => ` ${item.raw} percentage points lower in synthetic`,
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          title: { display: true, text: "Flagged regions (sorted by gap size)", font: { size: 10, color: "#64748b" } },
          ticks: { font: { weight: 600, size: 11 } },
        },
        y: {
          beginAtZero: true,
          grid: { color: "#f1f5f9" },
          ticks: {
            font: { family: "var(--font-mono, monospace)", size: 10 },
            callback: (val) => `${val}%`,
          },
        },
      },
    },
  });
}

export function renderLrcShareDonutChart(canvasId, chartData) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !chartData) return;

  if (State.charts.lrcShareChart) {
    State.charts.lrcShareChart.destroy();
  }

  const realShare = Number(chartData.real_share_pct || 0);
  const synthShare = Number(chartData.synth_share_pct || 0);

  State.charts.lrcShareChart = new window.Chart(ctx, {
    type: "doughnut",
    data: {
      labels: [
        `Real data (${realShare}% of records)`,
        `Synthetic data (${synthShare}% of records)`,
      ],
      datasets: [
        {
          label: "Real Data Share",
          data: [realShare, Math.max(0, 100 - realShare)],
          backgroundColor: ["#1e5343", "#f1f5f9"],
          borderWidth: 0,
          cutout: "62%",
        },
        {
          label: "Synthetic Data Share",
          data: [synthShare, Math.max(0, 100 - synthShare)],
          backgroundColor: ["#6ee7b7", "#f8fafc"],
          borderWidth: 0,
          cutout: "75%",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
          position: "bottom",
          labels: {
            boxWidth: 10,
            boxHeight: 10,
            usePointStyle: true,
            pointStyle: "circle",
            font: { size: 10 },
            padding: 8,
          },
        },
        tooltip: {
          callbacks: {
            label: (item) => {
              if (item.dataIndex === 0) {
                return ` Covered share: ${item.raw}% of dataset`;
              }
              return ` Uncovered: ${item.raw}%`;
            },
          },
        },
      },
    },
  });
}

export function renderLrcRealVsSynthBarChart(canvasId, chartData) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !chartData) return;

  if (State.charts.lrcRealVsSynthChart) {
    State.charts.lrcRealVsSynthChart.destroy();
  }

  const labels = chartData.labels || [];
  const names = chartData.names || [];
  const realPct = chartData.real_percentages || [];
  const synthPct = chartData.synthetic_percentages || [];

  State.charts.lrcRealVsSynthChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Real data",
          data: realPct,
          backgroundColor: "#1e5343",
          borderRadius: 3,
          barPercentage: 0.8,
          categoryPercentage: 0.8,
        },
        {
          label: "Synthetic data",
          data: synthPct,
          backgroundColor: "#6ee7b7",
          borderRadius: 3,
          barPercentage: 0.8,
          categoryPercentage: 0.8,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: {
          display: true,
          position: "top",
          align: "end",
          labels: {
            boxWidth: 10,
            boxHeight: 10,
            usePointStyle: true,
            pointStyle: "circle",
            font: { size: 10 },
          },
        },
        tooltip: {
          callbacks: {
            title: (items) => {
              const idx = items[0].dataIndex;
              return names[idx] ? `Group #${labels[idx]}: ${names[idx]}` : `Group #${labels[idx]}`;
            },
            label: (item) => ` ${item.dataset.label}: ${item.raw}% of records`,
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          title: { display: true, text: "Flagged regions", font: { size: 10, color: "#64748b" } },
          ticks: { font: { weight: 600, size: 11 } },
        },
        y: {
          beginAtZero: true,
          title: { display: true, text: "Percentage of records (%)", font: { size: 10, color: "#64748b" } },
          grid: { color: "#f1f5f9" },
          ticks: {
            font: { family: "var(--font-mono, monospace)", size: 10 },
            callback: (val) => `${val}%`,
          },
        },
      },
    },
  });
}

export function renderLrcCategoryDonutChart(canvasId, chartData) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !chartData) return;

  if (State.charts.lrcCategoryChart) {
    State.charts.lrcCategoryChart.destroy();
  }

  const categories = chartData.categories || [];
  const counts = chartData.counts || [];
  const percentages = chartData.percentages || [];

  const labels = categories.map((cat, i) => `${cat} (${counts[i]})`);
  const palette = ["#064e3b", "#047857", "#10b981", "#6ee7b7", "#a7f3d0"];

  State.charts.lrcCategoryChart = new window.Chart(ctx, {
    type: "doughnut",
    data: {
      labels: labels,
      datasets: [
        {
          data: counts,
          backgroundColor: palette.slice(0, categories.length),
          borderWidth: 1,
          borderColor: "#ffffff",
          cutout: "55%",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
          position: "right",
          labels: {
            boxWidth: 8,
            boxHeight: 8,
            usePointStyle: true,
            pointStyle: "circle",
            font: { size: 9 },
            padding: 6,
          },
        },
        tooltip: {
          callbacks: {
            label: (item) => {
              const idx = item.dataIndex;
              return ` ${counts[idx]} flagged groups (${percentages[idx]}%)`;
            },
          },
        },
      },
    },
  });
}

export function renderLrcModalGroupCompareChart(canvasId, realPct, synthPct, realCount, synthCount, realTotal, synthTotal) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart) return;

  if (State.charts.lrcModalDistChart) {
    State.charts.lrcModalDistChart.destroy();
  }

  const rTotalStr = realTotal ? realTotal.toLocaleString() : "-";
  const sTotalStr = synthTotal ? synthTotal.toLocaleString() : "-";
  const rCntStr = realCount ? realCount.toLocaleString() : "0";
  const sCntStr = synthCount ? synthCount.toLocaleString() : "0";

  State.charts.lrcModalDistChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: [
        [`Real data`, `(${rCntStr} of ${rTotalStr})`],
        [`Synthetic data`, `(${sCntStr} of ${sTotalStr})`],
      ],
      datasets: [
        {
          data: [realPct, synthPct],
          backgroundColor: ["#1e5343", "#6ee7b7"],
          borderRadius: 4,
          barPercentage: 0.65,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (item) => {
              const count = item.dataIndex === 0 ? rCntStr : sCntStr;
              const total = item.dataIndex === 0 ? rTotalStr : sTotalStr;
              return ` ${item.raw}% (${count} of ${total} records)`;
            },
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { font: { size: 9 } },
        },
        y: {
          beginAtZero: true,
          suggestedMax: Math.max(realPct, synthPct) * 1.25 || 10,
          grid: { color: "#f1f5f9" },
          ticks: {
            font: { family: "var(--font-mono, monospace)", size: 9 },
            callback: (val) => `${val}%`,
          },
        },
      },
    },
  });
}

export function renderLrcModalRankingChart(canvasId, rankingItems, currentRank) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !rankingItems) return;

  if (State.charts.lrcModalRankingChart) {
    State.charts.lrcModalRankingChart.destroy();
  }

  const topItems = rankingItems.slice(0, 5);
  const labels = topItems.map((item) =>
    item.name.length > 22 ? item.name.slice(0, 20) + "…" : item.name
  );
  const values = topItems.map((item) => item.diff_pts);
  const bgColors = topItems.map((item) =>
    item.rank === currentRank ? "#1e5343" : "#cbd5e1"
  );

  State.charts.lrcModalRankingChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          data: values,
          backgroundColor: bgColors,
          borderRadius: 4,
          barPercentage: 0.7,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (item) => ` Gap: ${item.raw} percentage points`,
          },
        },
      },
      scales: {
        x: {
          beginAtZero: true,
          grid: { color: "#f1f5f9" },
          ticks: {
            font: { family: "var(--font-mono, monospace)", size: 9 },
            callback: (val) => `${val}%`,
          },
        },
        y: {
          grid: { display: false },
          ticks: { font: { size: 9, weight: 500 } },
        },
      },
    },
  });
}

// =============================================================================
// MODULE 3: AUTHENTICITY GAP QUANTIFICATION CHARTS
// =============================================================================

export function renderAgqCategoryBarChart(canvasId, categories) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !Array.isArray(categories)) return;

  if (State.charts.agqTypesChart) {
    State.charts.agqTypesChart.destroy();
  }

  const valid = categories.filter((c) => Number(c.count || 0) > 0);
  const labels = valid.length > 0 ? valid.map((c) => c.name || c.category || "Other") : ["No gaps detected"];
  const counts = valid.length > 0 ? valid.map((c) => Number(c.count || 0)) : [0];
  const pcts = valid.length > 0 ? valid.map((c) => Number(c.percentage ?? 0)) : [0];
  const colors = valid.length > 0 ? valid.map((c) => c.color || "#0e4b31") : ["#d8e2dc"];

  State.charts.agqTypesChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Detected gaps",
          data: counts,
          backgroundColor: colors,
          borderRadius: 6,
          barThickness: 22,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          enabled: valid.length > 0,
          callbacks: {
            label: (item) => ` ${item.raw} gap${item.raw === 1 ? "" : "s"} (${pcts[item.dataIndex]}%)`,
          },
        },
      },
      scales: {
        x: {
          beginAtZero: true,
          suggestedMax: Math.max(...counts, 1) + 1,
          grid: { color: "#ece6da" },
          ticks: {
            precision: 0,
            color: "#5b6d64",
            font: { size: 11 },
          },
        },
        y: {
          grid: { display: false },
          ticks: {
            color: "#1a3026",
            font: { size: 12, weight: 600 },
          },
        },
      },
    },
  });
}

export function renderAgqTypesDonutChart(canvasId, categories, totalGaps) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !categories) return;

  if (State.charts.agqTypesChart) {
    State.charts.agqTypesChart.destroy();
  }

  const validCategories = categories.filter(c => c.count > 0);
  const labels = validCategories.length > 0 ? validCategories.map(c => c.name) : ["No gaps"];
  const data = validCategories.length > 0 ? validCategories.map(c => c.count) : [1];
  const bgColors = validCategories.length > 0 ? validCategories.map(c => c.color || "#065f46") : ["#e2e8f0"];

  State.charts.agqTypesChart = new window.Chart(ctx, {
    type: "doughnut",
    data: {
      labels: labels,
      datasets: [
        {
          data: data,
          backgroundColor: bgColors,
          borderWidth: 2,
          borderColor: "#ffffff",
          hoverOffset: 4,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "68%",
      plugins: {
        legend: { display: false },
        tooltip: {
          enabled: validCategories.length > 0,
          callbacks: {
            label: (item) => ` ${item.label}: ${item.raw} gaps`,
          },
        },
      },
    },
  });
}

export function renderAgqDetailedViewChart(canvasId, finding) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !finding) return;

  if (State.charts.agqDetailChart) {
    State.charts.agqDetailChart.destroy();
  }

  const chartData = finding.chart_data || {};
  const labels = chartData.labels || ["18-30", "31-40", "41-50", "51-60", "60+"];
  const realVals = chartData.real_data || [];
  const synthVals = chartData.synthetic_data || [];

  State.charts.agqDetailChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Real data",
          data: realVals,
          backgroundColor: "#065f46",
          borderRadius: 3,
          barPercentage: 0.8,
          categoryPercentage: 0.8,
        },
        {
          label: "Synthetic data",
          data: synthVals,
          backgroundColor: "#6ee7b7",
          borderRadius: 3,
          barPercentage: 0.8,
          categoryPercentage: 0.8,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (item) => ` ${item.dataset.label}: ${item.raw}%`,
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { font: { size: 9 }, maxRotation: 0 },
        },
        y: {
          beginAtZero: true,
          grid: { color: "#f1f5f9" },
          ticks: {
            font: { size: 8, family: "var(--font-mono, monospace)" },
            callback: (val) => `${val}%`,
          },
        },
      },
    },
  });
}

export function renderAgqModalDistributionChart(canvasId, chartData) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart || !chartData) return;

  if (State.charts.agqModalChart) {
    State.charts.agqModalChart.destroy();
  }

  const labels = chartData.labels || ["18–30", "31–40", "41–50", "51–60", "60+"];
  const realVals = chartData.real_data || [];
  const synthVals = chartData.synthetic_data || [];

  State.charts.agqModalChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Real data",
          data: realVals,
          backgroundColor: "#065f46",
          borderRadius: 3,
          barPercentage: 0.8,
          categoryPercentage: 0.8,
        },
        {
          label: "Synthetic data",
          data: synthVals,
          backgroundColor: "#6ee7b7",
          borderRadius: 3,
          barPercentage: 0.8,
          categoryPercentage: 0.8,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (item) => ` ${item.dataset.label}: ${item.raw}%`,
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { font: { size: 9, weight: 500 } },
        },
        y: {
          beginAtZero: true,
          grid: { color: "#f1f5f9" },
          title: {
            display: true,
            text: "Percentage of records (%)",
            font: { size: 9, weight: 500 },
            color: "#64748b",
          },
          ticks: {
            font: { size: 9, family: "var(--font-mono, monospace)" },
            callback: (val) => `${val}%`,
          },
        },
      },
    },
  });
}



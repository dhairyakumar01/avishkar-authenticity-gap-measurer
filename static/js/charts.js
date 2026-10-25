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
        backgroundColor: "rgba(37, 99, 235, 0.75)",
        borderColor: "rgb(37, 99, 235)",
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
          callbacks: {
            label: (item) => ` TVD: ${item.formattedValue}`
          }
        }
      },
      scales: {
        x: {
          beginAtZero: true,
          suggestedMax: 0.35,
          grid: { color: "#f1f5f9" },
          ticks: { font: { family: "ui-monospace, monospace" } }
        },
        y: {
          grid: { display: false },
          ticks: { font: { weight: 500 } }
        }
      }
    }
  });
}

export function renderUtilityChart(canvasId, utilityData) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || !window.Chart) return;

  if (State.charts.utilityChart) {
    State.charts.utilityChart.destroy();
  }

  // Extract metrics from regimes or defaults
  const labels = ["Balanced Accuracy", "Macro F1", "ROC-AUC", "PR-AUC"];
  
  // Canonical pre-computed benchmark numbers from utility_results.json
  const realTRTR = [0.7074, 0.7594, 0.9312, 0.6238];
  const synthControl = [0.5029, 0.4907, 0.7348, 0.2560];
  const synth2D = [0.5028, 0.4906, 0.7127, 0.2388];
  const synth1D = [0.5015, 0.4883, 0.6819, 0.2088];

  State.charts.utilityChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Real Training (TRTR Baseline)",
          data: realTRTR,
          backgroundColor: "#059669",
          borderRadius: 4
        },
        {
          label: "Synthetic Control Baseline",
          data: synthControl,
          backgroundColor: "#2563eb",
          borderRadius: 4
        },
        {
          label: "Synthetic 2D Knockout (Small Defect)",
          data: synth2D,
          backgroundColor: "#d97706",
          borderRadius: 4
        },
        {
          label: "Synthetic 1D Knockout (Large Defect)",
          data: synth1D,
          backgroundColor: "#dc2626",
          borderRadius: 4
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "top",
          labels: { boxWidth: 12, font: { weight: 500 } }
        },
        tooltip: {
          callbacks: {
            label: (item) => ` ${item.dataset.label}: ${item.formattedValue}`
          }
        }
      },
      scales: {
        y: {
          beginAtZero: true,
          suggestedMax: 1.0,
          grid: { color: "#f1f5f9" }
        },
        x: {
          grid: { display: false }
        }
      }
    }
  });
}

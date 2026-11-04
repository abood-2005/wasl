import { sellerApi } from "../api.js";
import { formatIqd, localDate, showMessage } from "./helpers.js";
import { renderChart } from "./analytics-chart.js";

const dayLabel = (iso) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "2-digit", month: "short" });

function mondayOf(date) {
  const monday = new Date(date);
  const dayOfWeek = monday.getDay() || 7; // Monday = 1 ... Sunday = 7
  monday.setDate(monday.getDate() - dayOfWeek + 1);
  return monday;
}

function currentMonthValue(date = new Date()) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

// The week currently shown by the "Week" view; moved by the prev/next buttons.
let selectedWeekMonday = mondayOf(new Date());

function weekLabel(monday) {
  const sunday = new Date(monday);
  sunday.setDate(sunday.getDate() + 6);
  const start = monday.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const end = sunday.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric"
  });
  return `${start} – ${end}`;
}

// { startIso, endIso } for the chosen mode and its input value(s).
function rangeForMode(mode, { month, fromMonth, toMonth }) {
  if (mode === "week") {
    const end = new Date(selectedWeekMonday);
    end.setDate(end.getDate() + 6);
    return { startIso: localDate(selectedWeekMonday), endIso: localDate(end) };
  }

  if (mode === "month") {
    const [year, monthNumber] = (month || currentMonthValue()).split("-").map(Number);
    const start = new Date(year, monthNumber - 1, 1);
    const end = new Date(year, monthNumber, 0);
    return { startIso: localDate(start), endIso: localDate(end) };
  }

  // "range": the 1st of fromMonth to the last day of toMonth.
  const [fromYear, fromMonthNumber] = (fromMonth || currentMonthValue()).split("-").map(Number);
  const [toYear, toMonthNumber] = (toMonth || fromMonth || currentMonthValue())
    .split("-")
    .map(Number);
  const start = new Date(fromYear, fromMonthNumber - 1, 1);
  const end = new Date(toYear, toMonthNumber, 0);
  return { startIso: localDate(start), endIso: localDate(end) };
}

export const analyticsMethods = {
  async loadAnalytics() {
    const mode = document.querySelector("#analytics-mode").value;
    const { startIso, endIso } = rangeForMode(mode, {
      month: document.querySelector("#analytics-month").value,
      fromMonth: document.querySelector("#analytics-from-month").value,
      toMonth: document.querySelector("#analytics-to-month").value
    });

    if (startIso > endIso) {
      showMessage("#analytics-message", "The end of the range is before its start.", true);
      return;
    }

    const requestId = (this.analyticsRequestId ?? 0) + 1;
    this.analyticsRequestId = requestId;
    showMessage("#analytics-message", "Loading...");

    try {
      const params = new URLSearchParams({ start: startIso, end: endIso });
      const result = await sellerApi.request(`/api/store/analytics?${params}`);
      if (!Array.isArray(result?.days)) throw new Error("Invalid analytics response.");
      if (requestId !== this.analyticsRequestId) return;
      this.analytics = result;
      showMessage("#analytics-message", "");
    } catch (error) {
      if (requestId !== this.analyticsRequestId) return;
      showMessage("#analytics-message", error.message || "Could not load analytics.", true);
      return;
    }

    this.renderAnalytics();
  },

  renderAnalytics() {
    const days = this.analytics?.days ?? [];
    const orderPoints = days.map((day) => ({ label: dayLabel(day.date), value: day.orders }));
    renderChart(document.querySelector("#analytics-orders-chart"), orderPoints, {
      formatValue: (value) => `${value} order${value === 1 ? "" : "s"}`
    });

    const totalOrders = days.reduce((sum, day) => sum + day.orders, 0);
    document.querySelector("#analytics-orders-total").textContent = days.length
      ? `${totalOrders} order${totalOrders === 1 ? "" : "s"} in this range`
      : "";

    const showSales = this.can("viewSalesAnalytics") && Boolean(this.analytics?.canViewSales);
    document.querySelector("#analytics-sales-card").hidden = !showSales;
    if (!showSales) return;

    const salesPoints = days.map((day) => ({
      label: dayLabel(day.date),
      value: day.salesIqd ?? 0
    }));
    renderChart(document.querySelector("#analytics-sales-chart"), salesPoints, {
      formatValue: formatIqd
    });
    const totalSales = days.reduce((sum, day) => sum + (day.salesIqd ?? 0), 0);
    document.querySelector("#analytics-sales-total").textContent = days.length
      ? `${formatIqd(totalSales)} in this range`
      : "";
  }
};

export function bindAnalytics(portal) {
  const modeSelect = document.querySelector("#analytics-mode");
  const weekField = document.querySelector("#analytics-week-field");
  const monthField = document.querySelector("#analytics-month-field");
  const rangeField = document.querySelector("#analytics-range-field");
  const weekLabelEl = document.querySelector("#analytics-week-label");

  document.querySelector("#analytics-month").value = currentMonthValue();
  document.querySelector("#analytics-from-month").value = currentMonthValue();
  document.querySelector("#analytics-to-month").value = currentMonthValue();

  function updateModeFields() {
    const mode = modeSelect.value;
    weekField.hidden = mode !== "week";
    monthField.hidden = mode !== "month";
    rangeField.hidden = mode !== "range";
  }
  function updateWeekLabel() {
    weekLabelEl.textContent = weekLabel(selectedWeekMonday);
  }
  updateModeFields();
  updateWeekLabel();

  modeSelect.addEventListener("change", () => {
    updateModeFields();
    portal.loadAnalytics();
  });

  document.querySelector("#analytics-week-prev").addEventListener("click", () => {
    selectedWeekMonday.setDate(selectedWeekMonday.getDate() - 7);
    updateWeekLabel();
    portal.loadAnalytics();
  });
  document.querySelector("#analytics-week-next").addEventListener("click", () => {
    selectedWeekMonday.setDate(selectedWeekMonday.getDate() + 7);
    updateWeekLabel();
    portal.loadAnalytics();
  });

  for (const id of ["#analytics-month", "#analytics-from-month", "#analytics-to-month"]) {
    document.querySelector(id).addEventListener("change", () => portal.loadAnalytics());
  }

  document.querySelector('[data-page="analytics"]').addEventListener("click", () => {
    if (!portal.analytics) portal.loadAnalytics();
  });
}

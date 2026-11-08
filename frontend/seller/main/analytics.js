import { sellerApi } from "../api.js";
import { formatIqd, localDate, showMessage } from "./helpers.js";
import { renderChart } from "./analytics-chart.js";

// Spelled out here: the browser's "en-GB" short month for September is
// "Sept", out of step with every other month's three letters.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const shortDate = (date) => `${date.getDate()} ${MONTHS[date.getMonth()]}`;

function dayLabel(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  const date = new Date(year, month - 1, day);
  return `${WEEKDAYS[date.getDay()]} ${shortDate(date)}`;
}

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
  return `${shortDate(monday)} – ${shortDate(sunday)} ${sunday.getFullYear()}`;
}

// The equivalent stretch of days immediately before [startIso, endIso], so a
// trend badge can compare "this week" with "the week before it".
function previousRange(startIso, endIso) {
  const start = new Date(`${startIso}T00:00:00`);
  const end = new Date(`${endIso}T00:00:00`);
  const dayCount = Math.round((end - start) / 86_400_000) + 1;
  const previousEnd = new Date(start);
  previousEnd.setDate(previousEnd.getDate() - 1);
  const previousStart = new Date(previousEnd);
  previousStart.setDate(previousStart.getDate() - (dayCount - 1));
  return { startIso: localDate(previousStart), endIso: localDate(previousEnd) };
}

// The days added up into one bar per calendar month, for the Multiple
// months view (three months of daily bars would be slivers).
function byMonth(days, pick) {
  const months = [];
  for (const day of days) {
    const key = day.date.slice(0, 7);
    if (months.at(-1)?.key !== key) months.push({ key, value: 0 });
    months.at(-1).value += pick(day) ?? 0;
  }
  return months.map(({ key, value }) => {
    const [year, month] = key.split("-").map(Number);
    return { iso: `${key}-01`, label: `${MONTHS[month - 1]} ${year}`, value };
  });
}

// What the trend badge compares with, for the totals line: "the week before".
function previousName(mode, days) {
  if (mode === "week") return "the week before";
  const months = new Set(days.map((day) => day.date.slice(0, 7))).size;
  return months > 1 ? `the ${months} months before` : "the month before";
}


// null when there's nothing meaningful to say (no prior data, or no change).
// One decimal below 10% ("+2.4%"), whole numbers above ("+54%").
function trend(current, previous) {
  if (previous <= 0) return current > 0 ? { text: "New", up: true } : null;
  const percent = ((current - previous) / previous) * 100;
  const shown = Math.abs(percent) < 10 ? percent.toFixed(1) : String(Math.round(percent));
  if (Number(shown) === 0) return null;
  return { text: `${percent > 0 ? "+" : ""}${shown}%`, up: percent > 0 };
}

function trendIcon(up) {
  const ns = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(ns, "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("class", "trend-icon");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", up ? "M3 17l6-6 4 4 8-8M15 7h6v6" : "M3 7l6 6 4-4 8 8M15 17h6v-6");
  icon.append(path);
  return icon;
}

function renderTrendBadge(selector, change, comparedWith) {
  const badge = document.querySelector(selector);
  badge.title = comparedWith;
  badge.hidden = !change;
  if (!change) return;
  badge.replaceChildren(trendIcon(change.up), change.text);
  badge.classList.toggle("is-up", change.up);
  badge.classList.toggle("is-down", !change.up);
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
      const previous = previousRange(startIso, endIso);
      const fetchRange = ({ startIso: start, endIso: end }) =>
        sellerApi.request(`/api/store/analytics?${new URLSearchParams({ start, end })}`);
      const [result, previousResult] = await Promise.all([
        fetchRange({ startIso, endIso }),
        fetchRange(previous)
      ]);
      if (!Array.isArray(result?.days) || !Array.isArray(previousResult?.days)) {
        throw new Error("Invalid analytics response.");
      }
      if (requestId !== this.analyticsRequestId) return;
      this.analytics = result;
      this.analyticsPrevious = previousResult;
      this.analyticsUnit = mode === "range" ? "month" : "day";
      this.analyticsMode = mode;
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
    const previousDays = this.analyticsPrevious?.days ?? [];
    const sum = (list, pick) => list.reduce((total, day) => total + (pick(day) ?? 0), 0);
    const unit = this.analyticsUnit ?? "day";
    const each = unit === "month" ? "each month" : "each day";
    const before = previousName(this.analyticsMode ?? "week", days);
    const series = (pick) =>
      unit === "month"
        ? byMonth(days, pick)
        : days.map((day) => ({ iso: day.date, label: dayLabel(day.date), value: pick(day) ?? 0 }));

    document.querySelector("#analytics-orders-description").textContent =
      `Orders received ${each}, not counting cancelled ones.`;
    renderChart(
      document.querySelector("#analytics-orders-chart"),
      series((day) => day.orders),
      { unit, formatValue: (value) => `${value} order${value === 1 ? "" : "s"}` }
    );

    const totalOrders = sum(days, (day) => day.orders);
    const previousOrders = sum(previousDays, (day) => day.orders);
    const orders = (count) => `${count} order${count === 1 ? "" : "s"}`;
    document.querySelector("#analytics-orders-total").textContent = days.length
      ? `${orders(totalOrders)} in this range` +
        (previousDays.length ? ` · ${orders(previousOrders)} ${before}` : "")
      : "";
    renderTrendBadge(
      "#analytics-orders-trend",
      days.length && previousDays.length ? trend(totalOrders, previousOrders) : null,
      `Compared with ${before}`
    );
    renderTrendBadge(
      "#analytics-orders-trend",
      days.length && previousDays.length
        ? trend(
            totalOrders,
            sum(previousDays, (day) => day.orders)
          )
        : null
    );

    const showSales = this.can("viewSalesAnalytics") && Boolean(this.analytics?.canViewSales);
    document.querySelector("#analytics-sales-card").hidden = !showSales;
    if (!showSales) return;

    document.querySelector("#analytics-sales-description").textContent =
      `What those orders' products sold for ${each}, after coupons, without delivery fees.`;
    renderChart(
      document.querySelector("#analytics-sales-chart"),
      series((day) => day.salesIqd),
      { unit, formatValue: formatIqd, formatAverage: (value) => formatIqd(Math.round(value)) }
    );
    const totalSales = sum(days, (day) => day.salesIqd);
    const previousSales = sum(previousDays, (day) => day.salesIqd);
    document.querySelector("#analytics-sales-total").textContent = days.length
      ? `${formatIqd(totalSales)} in this range` +
        (previousDays.length ? ` · ${formatIqd(previousSales)} ${before}` : "")
      : "";
    renderTrendBadge(
      "#analytics-sales-trend",
      days.length && previousDays.length ? trend(totalSales, previousSales) : null,
      `Compared with ${before}`
    );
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

  // Fresh numbers each time the page is opened.
  document
    .querySelector('[data-page="analytics"]')
    .addEventListener("click", () => portal.loadAnalytics());
}

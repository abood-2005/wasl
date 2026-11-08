import { apiRequest } from "../api.js";
import { monthPicker, monthRangePicker } from "../shared/date-picker.js";
import { renderChart } from "./analytics-chart.js";

// Spelled out: the browser's "en-GB" short name for September is "Sept".
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const NS = "http://www.w3.org/2000/svg";

const pad = (number) => String(number).padStart(2, "0");
const isoDay = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
const monthValue = (date = new Date()) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}`;
const shortDate = (date) => `${date.getDate()} ${MONTHS[date.getMonth()]}`;
const parseIso = (iso) => {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
};
const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;

function mondayOf(date) {
  const monday = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  monday.setDate(monday.getDate() - ((monday.getDay() || 7) - 1));
  return monday;
}

function bucketLabel(iso, unit) {
  const date = parseIso(iso);
  return unit === "month"
    ? `${MONTHS[date.getMonth()]} ${date.getFullYear()}`
    : `${WEEKDAYS[date.getDay()]} ${shortDate(date)}`;
}

// The same number of days just before [start, end], for the trend badges.
function previousRange(start, end) {
  const from = parseIso(start);
  const dayCount = Math.round((parseIso(end) - from) / 86_400_000) + 1;
  const previousEnd = new Date(from.getFullYear(), from.getMonth(), from.getDate() - 1);
  const previousStart = new Date(
    previousEnd.getFullYear(),
    previousEnd.getMonth(),
    previousEnd.getDate() - (dayCount - 1)
  );
  return { start: isoDay(previousStart), end: isoDay(previousEnd) };
}

// null when there's nothing meaningful to say (no earlier data, or no change).
function trend(current, previous) {
  if (previous <= 0) return current > 0 ? { text: "New", up: true } : null;
  const percent = ((current - previous) / previous) * 100;
  const shown = Math.abs(percent) < 10 ? percent.toFixed(1) : String(Math.round(percent));
  if (Number(shown) === 0) return null;
  return { text: `${percent > 0 ? "+" : ""}${shown}%`, up: percent > 0 };
}

function trendIcon(up) {
  const icon = document.createElementNS(NS, "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("class", "trend-icon");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", up ? "M3 17l6-6 4 4 8-8M15 7h6v6" : "M3 7l6 6 4-4 8 8M15 17h6v-6");
  icon.append(path);
  return icon;
}
// What the trend badge compares with, for the totals line: "the week before".
function previousName(mode, buckets, unit) {
  if (mode === "week") return "the week before";
  const months =
    unit === "month" ? buckets.length : new Set(buckets.map((b) => b.date.slice(0, 7))).size;
  return months > 1 ? `the ${months} months before` : "the month before";
}

// One chart per series; `key` matches the API's bucket fields and the page's ids.
const SERIES = [
  {
    key: "stores",
    one: "store",
    many: "stores",
    describe: (each) => `Stores added to Mooda ${each}.`,
    total: (count) => `${plural(count, "store", "stores")} joined in this range`
  },
  {
    key: "customers",
    one: "new customer",
    many: "new customers",
    describe: (each) => `Customers who signed in to the Mooda app for the first time ${each}.`,
    total: (count) => `${plural(count, "new customer", "new customers")} in this range`
  },
  {
    key: "buyers",
    one: "customer",
    many: "customers",
    describe: (each) =>
      `Customers who placed at least one order in the app ${each}. Cancelled orders don't count.`,
    total: (count) => `${plural(count, "customer", "customers")} bought in this range`
  },
  {
    key: "orders",
    one: "order",
    many: "orders",
    describe: (each) =>
      `Orders placed in the Mooda app ${each}, in all stores. Orders added on the seller site and cancelled orders don't count.`,
    total: (count) => `${plural(count, "order", "orders")} in this range`
  }
];

export class AnalyticsView {
  constructor(panel) {
    this.panel = panel;
    this.mode = panel.querySelector("#admin-analytics-mode");
    this.weekField = panel.querySelector("#admin-analytics-week-field");
    this.weekLabel = panel.querySelector("#admin-analytics-week-label");
    this.monthField = panel.querySelector("#admin-analytics-month-field");
    this.rangeField = panel.querySelector("#admin-analytics-range-field");
    this.month = panel.querySelector("#admin-analytics-month");
    this.fromMonth = panel.querySelector("#admin-analytics-from-month");
    this.toMonth = panel.querySelector("#admin-analytics-to-month");
    this.message = panel.querySelector("#admin-analytics-message");
    this.monday = mondayOf(new Date());
    this.data = null;
    this.previous = null;
    this.requestId = 0;

    this.month.value = monthValue();
    this.fromMonth.value = monthValue();
    this.toMonth.value = monthValue();
    monthPicker(this.month);
    monthRangePicker(this.fromMonth, this.toMonth);
    this.showModeFields();

    this.mode.addEventListener("change", () => {
      this.showModeFields();
      this.load();
    });
    panel
      .querySelector("#admin-analytics-week-prev")
      .addEventListener("click", () => this.moveWeek(-7));
    panel
      .querySelector("#admin-analytics-week-next")
      .addEventListener("click", () => this.moveWeek(7));
    // A month range announces its change on its end field, once both ends are set.
    this.month.addEventListener("change", () => this.load());
    this.toMonth.addEventListener("change", () => this.load());
  }

  showModeFields() {
    const mode = this.mode.value;
    this.weekField.hidden = mode !== "week";
    this.monthField.hidden = mode !== "month";
    this.rangeField.hidden = mode !== "range";
    const sunday = new Date(this.monday);
    sunday.setDate(sunday.getDate() + 6);
    this.weekLabel.textContent = `${shortDate(this.monday)} \u2013 ${shortDate(sunday)} ${sunday.getFullYear()}`;
  }

  moveWeek(days) {
    this.monday.setDate(this.monday.getDate() + days);
    this.showModeFields();
    this.load();
  }

  // The dates to show, and whether each bar is a day or a month.
  range() {
    const mode = this.mode.value;
    if (mode === "week") {
      const sunday = new Date(this.monday);
      sunday.setDate(sunday.getDate() + 6);
      return { start: isoDay(this.monday), end: isoDay(sunday), unit: "day" };
    }
    const parts = (value) => (value || monthValue()).split("-").map(Number);
    const [fromYear, fromMonth] = parts(mode === "month" ? this.month.value : this.fromMonth.value);
    const [toYear, toMonth] = parts(
      mode === "month" ? this.month.value : this.toMonth.value || this.fromMonth.value
    );
    return {
      start: isoDay(new Date(fromYear, fromMonth - 1, 1)),
      end: isoDay(new Date(toYear, toMonth, 0)),
      unit: mode === "range" ? "month" : "day"
    };
  }

  async load() {
    const { start, end, unit } = this.range();
    if (start > end) {
      this.message.textContent = "The end of the range is before its start.";
      return;
    }
    const requestId = ++this.requestId;
    this.message.textContent = "Loading...";
    const previous = previousRange(start, end);
    const fetchRange = (from, to) =>
      apiRequest(`/api/admin/analytics?${new URLSearchParams({ start: from, end: to, unit })}`);

    try {
      const [data, before] = await Promise.all([
        fetchRange(start, end),
        fetchRange(previous.start, previous.end)
      ]);
      if (!Array.isArray(data?.buckets) || !data?.totals || !before?.totals) {
        throw new Error("Unexpected analytics response.");
      }
      if (requestId !== this.requestId) return;
      this.data = data;
      this.previous = before;
      this.dataMode = this.mode.value;
      this.message.textContent = "";
      this.render();
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not load analytics.";
    }
  }

  render() {
    const { unit, buckets, totals } = this.data;
    const each = unit === "month" ? "each month" : "each day";
    const beforeName = previousName(this.dataMode ?? "week", buckets, unit);
    for (const series of SERIES) {
      const field = (name) => this.panel.querySelector(`#admin-analytics-${series.key}-${name}`);
      field("description").textContent = series.describe(each);
      renderChart(
        field("chart"),
        buckets.map((bucket) => ({
          iso: bucket.date,
          label: bucketLabel(bucket.date, unit),
          value: bucket[series.key]
        })),
        { unit, formatValue: (count) => plural(count, series.one, series.many) }
      );
      const previousTotal = this.previous.totals[series.key];
      field("total").textContent =
        `${series.total(totals[series.key])} · ` +
        `${plural(previousTotal, series.one, series.many)} ${beforeName}`;

      const badge = field("trend");
      const change = trend(totals[series.key], previousTotal);
      badge.hidden = !change;
      if (change) {
        badge.title = `Compared with ${beforeName}`;
        badge.replaceChildren(trendIcon(change.up), change.text);
        badge.classList.toggle("is-up", change.up);
        badge.classList.toggle("is-down", !change.up);
      }
    }
  }
}
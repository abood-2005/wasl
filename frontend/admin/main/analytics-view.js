import { apiRequest } from "../api.js";
import { monthPicker, monthRangePicker } from "../shared/date-picker.js";

// Spelled out: the browser's "en-GB" short name for September is "Sept".
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const NS = "http://www.w3.org/2000/svg";
const FONT = "Georgia, 'Times New Roman', serif";
const COLORS = { line: "#0c1736", fill: "rgba(12, 23, 54, 0.14)", before: "#b08d57", grid: "#ece8df" };

// A dashed up-and-down line on the day under the mouse, drawn behind the lines.
const HOVER_LINE = {
  id: "hoverLine",
  beforeDatasetsDraw(chart) {
    const active = chart.tooltip?.getActiveElements() ?? [];
    if (!active.length) return;
    const { ctx, chartArea } = chart;
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(active[0].element.x, chartArea.top);
    ctx.lineTo(active[0].element.x, chartArea.bottom);
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ctx.strokeStyle = "rgba(12, 23, 54, 0.45)";
    ctx.stroke();
    ctx.restore();
  }
};

const pad = (number) => String(number).padStart(2, "0");
const isoDay = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
const monthValue = (date = new Date()) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}`;
const shortDate = (date) => `${date.getDate()} ${MONTHS[date.getMonth()]}`;
const parseIso = (iso) => {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
};
const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;
const addDays = (date, days) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);

function bucketLabel(iso, unit) {
  const date = parseIso(iso);
  return unit === "month"
    ? `${MONTHS[date.getMonth()]} ${date.getFullYear()}`
    : `${WEEKDAYS[date.getDay()]} ${shortDate(date)}`;
}

// "3 – 9 Nov 2026", "28 Oct – 3 Nov 2026", "Oct 2026", "Sep – Nov 2026".
function rangeName(start, end, byMonth) {
  const from = parseIso(start);
  const to = parseIso(end);
  if (byMonth) {
    const first = `${MONTHS[from.getMonth()]}${from.getFullYear() === to.getFullYear() ? "" : ` ${from.getFullYear()}`}`;
    return start.slice(0, 7) === end.slice(0, 7)
      ? `${MONTHS[to.getMonth()]} ${to.getFullYear()}`
      : `${first} – ${MONTHS[to.getMonth()]} ${to.getFullYear()}`;
  }
  if (from.getMonth() === to.getMonth() && from.getFullYear() === to.getFullYear()) {
    return `${from.getDate()} – ${shortDate(to)} ${to.getFullYear()}`;
  }
  return `${shortDate(from)} – ${shortDate(to)} ${to.getFullYear()}`;
}

// The period just before [start, end], for the trend badges and the dashed line: the same
// number of days for weeks, the same number of whole months for months.
function previousRange(start, end, byMonth) {
  const from = parseIso(start);
  if (byMonth) {
    const to = parseIso(end);
    const months = (to.getFullYear() - from.getFullYear()) * 12 + to.getMonth() - from.getMonth() + 1;
    return {
      start: isoDay(new Date(from.getFullYear(), from.getMonth() - months, 1)),
      end: isoDay(new Date(from.getFullYear(), from.getMonth(), 0))
    };
  }
  const dayCount = Math.round((parseIso(end) - from) / 86_400_000) + 1;
  const previousEnd = addDays(from, -1);
  return { start: isoDay(addDays(previousEnd, -(dayCount - 1))), end: isoDay(previousEnd) };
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

function showTrend(badge, change, beforeName) {
  badge.hidden = !change;
  if (!change) return;
  badge.title = `Compared with ${beforeName}`;
  badge.replaceChildren(trendIcon(change.up), change.text);
  badge.classList.toggle("is-up", change.up);
  badge.classList.toggle("is-down", !change.up);
}

// One measure per card; `key` matches the API's bucket and total fields.
const SERIES = [
  {
    key: "stores",
    title: "Stores joined",
    one: "store",
    many: "stores",
    describe: (each) => `Stores added to Mooda ${each}.`
  },
  {
    key: "customers",
    title: "New app customers",
    one: "new customer",
    many: "new customers",
    describe: (each) => `Customers who signed in to the Mooda app for the first time ${each}.`
  },
  {
    key: "buyers",
    title: "Customers buying",
    one: "customer",
    many: "customers",
    describe: (each) =>
      `Customers who placed at least one order in the app ${each}. Cancelled orders don't count.`
  },
  {
    key: "orders",
    title: "Total orders",
    one: "order",
    many: "orders",
    describe: (each) =>
      `Orders placed in the Mooda app ${each}, in all stores. Orders added on the seller site and cancelled orders don't count.`
  }
];

// The admin Analytics page: a card per measure with its total and trend; choosing a card
// shows its chart (Chart.js, loaded by index.html as window.Chart), with the period before
// as a dashed line.
export class AnalyticsView {
  constructor(panel) {
    this.panel = panel;
    this.mode = panel.querySelector("#admin-analytics-mode");
    this.weeks = panel.querySelector("#admin-analytics-weeks");
    this.weekField = panel.querySelector("#admin-analytics-week-field");
    this.monthField = panel.querySelector("#admin-analytics-month-field");
    this.rangeField = panel.querySelector("#admin-analytics-range-field");
    this.month = panel.querySelector("#admin-analytics-month");
    this.fromMonth = panel.querySelector("#admin-analytics-from-month");
    this.toMonth = panel.querySelector("#admin-analytics-to-month");
    this.message = panel.querySelector("#admin-analytics-message");
    this.cards = panel.querySelector("#admin-analytics-cards");
    this.chartPanel = panel.querySelector("#admin-analytics-chart-panel");
    this.hint = panel.querySelector("#admin-analytics-hint");
    this.selected = null;
    this.chart = null;
    this.data = null;
    this.requestId = 0;

    this.month.value = monthValue();
    this.fromMonth.value = monthValue();
    this.toMonth.value = monthValue();
    monthPicker(this.month);
    monthRangePicker(this.fromMonth, this.toMonth);
    this.buildCards();
    this.showModeFields();

    this.mode.addEventListener("change", () => {
      this.showModeFields();
      this.load();
    });
    this.weeks.addEventListener("change", () => this.load());
    // A month range announces its change on its end field, once both ends are set.
    this.month.addEventListener("change", () => this.load());
    this.toMonth.addEventListener("change", () => this.load());
    panel
      .querySelector("#admin-analytics-chart-close")
      .addEventListener("click", () => this.choose(null));
  }

  buildCards() {
    this.cardFor = new Map();
    for (const series of SERIES) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "analytics-measure";
      card.setAttribute("aria-pressed", "false");
      card.setAttribute("aria-controls", "admin-analytics-chart-panel");
      const title = document.createElement("span");
      title.className = "analytics-measure-title";
      title.textContent = series.title;
      const total = document.createElement("strong");
      total.className = "analytics-measure-total";
      total.textContent = "\u2013";
      const badge = document.createElement("span");
      badge.className = "trend-badge";
      badge.hidden = true;
      const before = document.createElement("span");
      before.className = "analytics-measure-before";
      const row = document.createElement("span");
      row.className = "analytics-measure-row";
      row.append(total, badge);
      card.append(title, row, before);
      card.addEventListener("click", () =>
        this.choose(this.selected === series.key ? null : series.key)
      );
      this.cards.append(card);
      this.cardFor.set(series.key, { card, total, badge, before });
    }
  }

  showModeFields() {
    const mode = this.mode.value;
    this.weekField.hidden = mode !== "week";
    this.monthField.hidden = mode !== "month";
    this.rangeField.hidden = mode !== "range";
  }

  // The dates to show, and whether each point is a day or a month.
  range() {
    const mode = this.mode.value;
    if (mode === "week") {
      const today = new Date();
      const days = 7 * Number(this.weeks.value || 1);
      return { start: isoDay(addDays(today, -(days - 1))), end: isoDay(today), unit: "day" };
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

  // What the trend compares with: "the week before", "the 2 weeks before".
  beforeName() {
    const mode = this.data?.mode;
    if (mode === "week") {
      const weeks = this.data.weeks;
      return weeks === 1 ? "the week before" : `the ${weeks} weeks before`;
    }
    const months =
      this.data.unit === "month"
        ? this.data.buckets.length
        : new Set(this.data.buckets.map((bucket) => bucket.date.slice(0, 7))).size;
    return months > 1 ? `the ${months} months before` : "the month before";
  }

  async load() {
    const { start, end, unit } = this.range();
    if (start > end) {
      this.message.textContent = "The end of the range is before its start.";
      return;
    }
    const requestId = ++this.requestId;
    this.message.textContent = "Loading...";
    const previous = previousRange(start, end, this.mode.value !== "week");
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
      this.data = {
        ...data,
        before,
        mode: this.mode.value,
        weeks: Number(this.weeks.value || 1),
        name: rangeName(start, end, this.mode.value !== "week"),
        beforeRange: rangeName(previous.start, previous.end, this.mode.value !== "week")
      };
      this.message.textContent = `${this.data.name} \u00b7 compared with ${this.data.beforeRange}`;
      this.render();
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not load analytics.";
    }
  }

  render() {
    const beforeName = this.beforeName();
    for (const series of SERIES) {
      const { total, badge, before } = this.cardFor.get(series.key);
      const now = this.data.totals[series.key];
      const then = this.data.before.totals[series.key];
      total.textContent = String(now);
      showTrend(badge, trend(now, then), beforeName);
      before.textContent = `${plural(then, series.one, series.many)} ${beforeName}`;
    }
    this.renderChart();
  }

  // Shows the chosen measure's chart, or none (null).
  choose(key) {
    this.selected = key;
    for (const [seriesKey, { card }] of this.cardFor) {
      const active = seriesKey === key;
      card.classList.toggle("is-selected", active);
      card.setAttribute("aria-pressed", String(active));
    }
    this.renderChart();
    if (key) this.chartPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  renderChart() {
    const series = SERIES.find((item) => item.key === this.selected);
    this.chartPanel.hidden = !series;
    this.hint.hidden = Boolean(series);
    if (!series) {
      this.chart?.destroy();
      this.chart = null;
      return;
    }

    const field = (name) => this.panel.querySelector(`#admin-analytics-chart-${name}`);
    field("title").textContent = series.title;
    if (!this.data) {
      field("description").textContent = "Loading...";
      return;
    }
    const { unit, buckets, before } = this.data;
    const beforeName = this.beforeName();
    field("description").textContent = series.describe(
      unit === "month" ? "each month" : "each day"
    );
    showTrend(
      field("trend"),
      trend(this.data.totals[series.key], before.totals[series.key]),
      beforeName
    );
    field("total").textContent =
      `${plural(this.data.totals[series.key], series.one, series.many)} in ${this.data.name} \u00b7 ` +
      `${plural(before.totals[series.key], series.one, series.many)} ${beforeName}`;

    const note = field("unavailable");
    const canvas = field("canvas");
    if (typeof window.Chart !== "function") {
      note.hidden = false;
      canvas.parentElement.hidden = true;
      return;
    }
    note.hidden = true;
    canvas.parentElement.hidden = false;

    const labels = buckets.map((bucket) => bucketLabel(bucket.date, unit));
    const earlier = buckets.map((_, index) => before.buckets?.[index]?.[series.key] ?? null);
    const data = {
      labels,
      datasets: [
        {
          label: this.data.name,
          data: buckets.map((bucket) => bucket[series.key]),
          borderColor: COLORS.line,
          backgroundColor: COLORS.fill,
          fill: "origin",
          // Smooth, but never above or below the real counts between two days.
          cubicInterpolationMode: "monotone",
          borderWidth: 2.5,
          pointRadius: buckets.length > 40 ? 0 : 3,
          pointHoverRadius: 6,
          pointBackgroundColor: COLORS.line
        },
        {
          label: this.data.beforeRange,
          data: earlier,
          borderColor: COLORS.before,
          borderDash: [6, 5],
          borderWidth: 2,
          fill: false,
          cubicInterpolationMode: "monotone",
          pointRadius: 0,
          pointHoverRadius: 5,
          pointHoverBackgroundColor: COLORS.before
        }
      ]
    };
    // Month views show only the chosen months; the cards still compare with the months before.
    const compare = this.data.mode === "week";
    if (!compare) data.datasets.pop();
    canvas.setAttribute(
      "aria-label",
      `${series.title}: ${labels.map((label, index) => `${label} ${data.datasets[0].data[index]}`).join(", ")}`
    );

    if (this.chart) {
      this.chart.data = data;
      this.chart.options.plugins.tooltip.callbacks.label = this.tooltipLabel(series);
      this.chart.options.plugins.tooltip.callbacks.title = this.tooltipTitle(series);
      this.chart.options.plugins.legend.display = compare;
      this.chart.update();
      return;
    }
    this.chart = new window.Chart(canvas, {
      type: "line",
      data,
      plugins: [HOVER_LINE],
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { intersect: false, mode: "index" },
        plugins: {
          filler: { propagate: false },
          title: { display: false },
          legend: {
            display: compare,
            position: "bottom",
            labels: {
              usePointStyle: true,
              pointStyle: "line",
              padding: 16,
              color: "#33261f",
              font: { family: FONT, size: 13 }
            }
          },
          tooltip: {
            backgroundColor: "white",
            borderColor: "#e4e0d6",
            borderWidth: 1,
            cornerRadius: 8,
            padding: 12,
            caretSize: 7,
            titleColor: "#33261f",
            bodyColor: "#33261f",
            titleFont: { family: FONT, size: 16, weight: "bold" },
            bodyFont: { family: FONT, size: 14 },
            titleMarginBottom: 8,
            bodySpacing: 6,
            boxWidth: 10,
            boxHeight: 10,
            boxPadding: 6,
            // The period before can be shorter (a 30-day month after a 31-day one).
            filter: (item) => item.raw !== null,
            callbacks: {
              title: this.tooltipTitle(series),
              label: this.tooltipLabel(series),
              labelColor: (item) => ({
                borderColor: item.dataset.borderColor,
                backgroundColor: item.dataset.borderColor
              })
            }
          }
        },
        scales: {
          x: {
            grid: { display: false },
            ticks: { color: "#6b615a", font: { family: FONT }, maxRotation: 0, autoSkipPadding: 12 }
          },
          y: {
            beginAtZero: true,
            grid: { color: COLORS.grid },
            border: { display: false },
            ticks: { color: "#6b615a", font: { family: FONT }, precision: 0 }
          }
        }
      }
    });
  }

  // The hover box: "Mon 2 Nov" over "4 orders", then "Fri 2 Oct: 6 orders" for the period before.
  tooltipTitle(series) {
    return (items) => {
      const item = items[0];
      return item ? `${item.label} \u00b7 ${series.title}` : "";
    };
  }

  tooltipLabel(series) {
    return (item) => {
      const count = plural(item.raw, series.one, series.many);
      if (item.datasetIndex === 0) return ` ${count}`;
      const earlier = this.data?.before.buckets?.[item.dataIndex];
      return earlier ? ` ${bucketLabel(earlier.date, this.data.unit)}: ${count}` : ` ${count}`;
    };
  }
}

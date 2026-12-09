import { sellerApi } from "../api.js";
import { formatIqd, localDate, showMessage } from "./helpers.js";

// Spelled out: the browser's "en-GB" short name for September is "Sept". In Arabic
// (language.js), the month names used in Iraq.
const ARABIC = window.moodaLanguage === "ar";
const MONTHS = ARABIC
  ? [
      "كانون الثاني",
      "شباط",
      "آذار",
      "نيسان",
      "أيار",
      "حزيران",
      "تموز",
      "آب",
      "أيلول",
      "تشرين الأول",
      "تشرين الثاني",
      "كانون الأول"
    ]
  : ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ARABIC
  ? ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]
  : ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const NS = "http://www.w3.org/2000/svg";
const FONT = "Georgia, 'Times New Roman', serif";
const COLORS = {
  line: "#0c1736",
  fill: "rgba(12, 23, 54, 0.14)",
  middle: "#2f7d6d",
  before: "#b08d57",
  grid: "#ece8df"
};

const pad = (number) => String(number).padStart(2, "0");
const monthValue = (date = new Date()) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}`;
const shortDate = (date) => `${date.getDate()} ${MONTHS[date.getMonth()]}`;
const parseIso = (iso) => {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
};
const addDays = (date, days) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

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

// The period just before [start, end], for the trend badges: the same number of days for
// weeks, the same number of whole months for months.
function previousRange(start, end, byMonth) {
  const from = parseIso(start);
  if (byMonth) {
    const to = parseIso(end);
    const months = (to.getFullYear() - from.getFullYear()) * 12 + to.getMonth() - from.getMonth() + 1;
    return {
      start: localDate(new Date(from.getFullYear(), from.getMonth() - months, 1)),
      end: localDate(new Date(from.getFullYear(), from.getMonth(), 0))
    };
  }
  const dayCount = Math.round((parseIso(end) - from) / 86_400_000) + 1;
  const previousEnd = addDays(from, -1);
  return { start: localDate(addDays(previousEnd, -(dayCount - 1))), end: localDate(previousEnd) };
}

// The API answers day by day; Multiple months adds them up into one point per month.
function buckets(days, unit) {
  if (unit !== "month") {
    return days.map((day) => ({ date: day.date, orders: day.orders ?? 0, sales: day.salesIqd ?? 0 }));
  }
  const months = [];
  for (const day of days) {
    const date = `${day.date.slice(0, 7)}-01`;
    if (months.at(-1)?.date !== date) months.push({ date, orders: 0, sales: 0 });
    months.at(-1).orders += day.orders ?? 0;
    months.at(-1).sales += day.salesIqd ?? 0;
  }
  return months;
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

const orders = (count) => `${count} order${count === 1 ? "" : "s"}`;

// One measure per card; `key` matches the bucket fields above.
const SERIES = [
  {
    key: "orders",
    title: "Orders",
    format: orders,
    short: String,
    axis: (value) => value,
    describe: (each) => `Orders received ${each}, not counting cancelled ones.`
  },
  {
    key: "sales",
    title: "Sales",
    format: formatIqd,
    short: formatIqd,
    axis: (value) => compact.format(value),
    describe: (each) =>
      `What those orders' products sold for ${each}, after coupons, without delivery fees.`
  }
];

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

// The seller Analytics page: an Orders card and (for roles that may see money) a Sales card,
// each with its total and trend; choosing a card shows its chart (Chart.js, loaded by
// index.html as window.Chart). "Past week" also draws the week before as a dashed line;
// "Past 2 weeks" and "Past 3 weeks" draw each week as its own line over the same 7 days
// (the latest dark navy, the week before it teal, the oldest gold dashed), with a small
// legend beside the chart saying which line is which.
class SellerAnalytics {
  constructor(portal) {
    this.portal = portal;
    const $ = (id) => document.querySelector(`#analytics-${id}`);
    this.$ = $;
    this.mode = $("mode");
    this.weeks = $("weeks");
    this.month = $("month");
    this.fromMonth = $("from-month");
    this.toMonth = $("to-month");
    this.cards = $("cards");
    this.chartPanel = $("chart-panel");
    this.hint = $("hint");
    this.selected = null;
    this.chart = null;
    this.data = null;
    this.requestId = 0;

    this.month.value = monthValue();
    this.fromMonth.value = monthValue();
    this.toMonth.value = monthValue();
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
    $("chart-close").addEventListener("click", () => this.choose(null));
  }

  buildCards() {
    this.cardFor = new Map();
    for (const series of SERIES) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "analytics-measure";
      card.setAttribute("aria-pressed", "false");
      card.setAttribute("aria-controls", "analytics-chart-panel");
      card.hidden = series.key === "sales" && !this.portal.can("viewSalesAnalytics");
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
    this.$("week-field").hidden = mode !== "week";
    this.$("month-field").hidden = mode !== "month";
    this.$("range-field").hidden = mode !== "range";
  }

  // The dates to show, and whether each point is a day or a month.
  range() {
    const mode = this.mode.value;
    if (mode === "week") {
      const today = new Date();
      const days = 7 * Number(this.weeks.value || 1);
      return { start: localDate(addDays(today, -(days - 1))), end: localDate(today), unit: "day" };
    }
    const parts = (value) => (value || monthValue()).split("-").map(Number);
    const [fromYear, fromMonth] = parts(mode === "month" ? this.month.value : this.fromMonth.value);
    const [toYear, toMonth] = parts(
      mode === "month" ? this.month.value : this.toMonth.value || this.fromMonth.value
    );
    return {
      start: localDate(new Date(fromYear, fromMonth - 1, 1)),
      end: localDate(new Date(toYear, toMonth, 0)),
      unit: mode === "range" ? "month" : "day"
    };
  }

  // What the trend compares with: "the week before", "the 2 weeks before".
  beforeName() {
    const { mode, weeks, months } = this.data;
    if (mode === "week") return weeks === 1 ? "the week before" : `the ${weeks} weeks before`;
    return months > 1 ? `the ${months} months before` : "the month before";
  }

  canSeeSales() {
    return this.portal.can("viewSalesAnalytics") && Boolean(this.data?.canViewSales);
  }

  async load() {
    const { start, end, unit } = this.range();
    if (start > end) {
      showMessage("#analytics-message", "The end of the range is before its start.", true);
      return;
    }
    const mode = this.mode.value;
    const requestId = ++this.requestId;
    showMessage("#analytics-message", "Loading...");
    const previous = previousRange(start, end, mode !== "week");
    const fetchRange = (from, to) =>
      sellerApi.request(`/api/store/analytics?${new URLSearchParams({ start: from, end: to })}`);

    try {
      const [data, before] = await Promise.all([
        fetchRange(start, end),
        fetchRange(previous.start, previous.end)
      ]);
      if (!Array.isArray(data?.days) || !Array.isArray(before?.days)) {
        throw new Error("Invalid analytics response.");
      }
      if (requestId !== this.requestId) return;
      const current = buckets(data.days, unit);
      const earlier = buckets(before.days, unit);
      const total = (list, key) => list.reduce((sum, bucket) => sum + bucket[key], 0);
      this.data = {
        unit,
        mode,
        canViewSales: data.canViewSales,
        weeks: Number(this.weeks.value || 1),
        months: new Set(data.days.map((day) => day.date.slice(0, 7))).size,
        buckets: current,
        before: earlier,
        totals: { orders: total(current, "orders"), sales: total(current, "sales") },
        beforeTotals: { orders: total(earlier, "orders"), sales: total(earlier, "sales") },
        name: rangeName(start, end, mode !== "week"),
        beforeRange: rangeName(previous.start, previous.end, mode !== "week")
      };
      showMessage("#analytics-message", `${this.data.name} \u00b7 compared with ${this.data.beforeRange}`);
      this.render();
    } catch (error) {
      if (requestId !== this.requestId) return;
      showMessage("#analytics-message", error.message || "Could not load analytics.", true);
    }
  }

  render() {
    const beforeName = this.beforeName();
    const showSales = this.canSeeSales();
    for (const series of SERIES) {
      const { card, total, badge, before } = this.cardFor.get(series.key);
      card.hidden = series.key === "sales" && !showSales;
      const now = this.data.totals[series.key];
      const then = this.data.beforeTotals[series.key];
      total.textContent = series.short(now);
      showTrend(badge, trend(now, then), beforeName);
      before.textContent = `${series.format(then)} ${beforeName}`;
    }
    if (this.selected === "sales" && !showSales) {
      this.choose(null);
      return;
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

    const field = (name) => this.$(`chart-${name}`);
    field("title").textContent = series.title;
    if (!this.data) {
      field("description").textContent = "Loading...";
      return;
    }
    const { unit, buckets: current } = this.data;
    const beforeName = this.beforeName();
    field("description").textContent = series.describe(
      unit === "month" ? "each month" : "each day"
    );
    const now = this.data.totals[series.key];
    const then = this.data.beforeTotals[series.key];
    showTrend(field("trend"), trend(now, then), beforeName);
    field("total").textContent =
      `${series.format(now)} in ${this.data.name} \u00b7 ${series.format(then)} ${beforeName}`;

    const note = field("unavailable");
    const canvas = field("canvas");
    if (typeof window.Chart !== "function") {
      note.hidden = false;
      canvas.parentElement.hidden = true;
      return;
    }
    note.hidden = true;
    canvas.parentElement.hidden = false;

    const lines = this.lines(series);
    const overlay = this.data.mode === "week" && this.data.weeks > 1;
    // Weeks on top of each other share the weekdays; otherwise each point is its own day.
    const labels = overlay
      ? lines[0].dates.map((date) => WEEKDAYS[parseIso(date).getDay()])
      : current.map((bucket) => bucketLabel(bucket.date, unit));
    const data = {
      labels,
      datasets: lines.map((line, index) => ({
        label: line.range,
        dates: line.dates,
        data: line.values,
        borderColor: line.color,
        backgroundColor: index === 0 ? COLORS.fill : line.color,
        fill: index === 0 ? "origin" : false,
        borderDash: line.dashed ? [6, 5] : [],
        // Smooth, but never above or below the real numbers between two days.
        cubicInterpolationMode: "monotone",
        borderWidth: index === 0 ? 2.5 : 2,
        pointRadius: index === 0 ? (line.values.length > 40 ? 0 : 3) : overlay ? 2 : 0,
        pointHoverRadius: index === 0 ? 6 : 5,
        pointBackgroundColor: line.color,
        pointHoverBackgroundColor: line.color
      }))
    };
    this.renderLegend(lines, series);
    canvas.setAttribute(
      "aria-label",
      `${series.title}: ` +
        lines
          .map(
            (line) =>
              `${line.meaning} (${line.range}): ${line.values
                .map((value, index) =>
                  value === null ? "" : `${labels[index]} ${series.format(value)}`
                )
                .filter(Boolean)
                .join(", ")}`
          )
          .join("; ")
    );

    if (this.chart) {
      this.chart.data = data;
      this.chart.options.plugins.tooltip.callbacks.title = this.tooltipTitle(series);
      this.chart.options.plugins.tooltip.callbacks.label = this.tooltipLabel(series);
      this.chart.options.scales.y.ticks.callback = series.axis;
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
          // The legend is beside the chart (renderLegend).
          legend: { display: false },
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
            ticks: { color: "#6b615a", font: { family: FONT }, precision: 0, callback: series.axis }
          }
        }
      }
    });
  }

  // The chart's lines, newest first: { meaning, range, dates, values, color, dashed }.
  // Past week: the 7 days and the 7 days before (dashed). Past 2 or 3 weeks: each week of
  // the range as its own line over the same 7 days. Month views: the chosen months only.
  lines(series) {
    const { mode, weeks, buckets: current, before } = this.data;
    const line = (meaning, list, color, dashed = false) => ({
      meaning,
      range: list.length ? rangeName(list[0].date, list.at(-1).date, false) : "",
      dates: list.map((bucket) => bucket.date),
      values: list.map((bucket) => bucket[series.key]),
      total: list.reduce((sum, bucket) => sum + bucket[series.key], 0),
      color,
      dashed
    });
    if (mode !== "week") {
      return [{ ...line(this.data.name, current, COLORS.line), range: this.data.name }];
    }
    if (weeks === 1) {
      const earlier = line("The week before", before.slice(0, current.length), COLORS.before, true);
      // The week before can't be longer than the chart.
      earlier.values = current.map((_, index) => earlier.values[index] ?? null);
      return [line("Last 7 days", current, COLORS.line), earlier];
    }
    // Newest week first: the last 7 days, the 7 before them, and so on.
    const week = (index) =>
      current.slice(Math.max(0, current.length - 7 * (index + 1)), current.length - 7 * index);
    const styles = [
      ["Last 7 days", COLORS.line, false],
      ["The week before", weeks === 2 ? COLORS.before : COLORS.middle, weeks === 2],
      ["2 weeks before", COLORS.before, true]
    ];
    return styles
      .slice(0, weeks)
      .map(([meaning, color, dashed], index) => line(meaning, week(index), color, dashed));
  }

  // The small list beside the chart: each line's look, what it is, its days and its total.
  renderLegend(lines, series) {
    const legend = this.$("chart-legend");
    legend.replaceChildren();
    legend.hidden = lines.length < 2;
    for (const line of lines) {
      const item = document.createElement("li");
      const swatch = document.createElement("span");
      swatch.className = `analytics-legend-line${line.dashed ? " is-dashed" : ""}`;
      swatch.style.color = line.color;
      swatch.setAttribute("aria-hidden", "true");
      const text = document.createElement("span");
      text.className = "analytics-legend-text";
      const meaning = document.createElement("strong");
      meaning.textContent = line.meaning;
      const range = document.createElement("span");
      range.textContent = line.range;
      const total = document.createElement("span");
      total.textContent = series.format(line.total);
      text.append(meaning, range, total);
      item.append(swatch, text);
      legend.append(item);
    }
  }

  // The hover box: "Mon 2 Nov · Orders" over "4 orders", then "Mon 26 Oct: 6 orders" for the
  // week before. With the weeks on top of each other: "Mon · Orders", then each week's day.
  tooltipTitle(series) {
    return (items) => (items[0] ? `${items[0].label} \u00b7 ${series.title}` : "");
  }

  tooltipLabel(series) {
    return (item) => {
      const value = series.format(item.raw);
      const overlay = this.data?.mode === "week" && this.data.weeks > 1;
      if (item.datasetIndex === 0 && !overlay) return ` ${value}`;
      const date = item.dataset.dates?.[item.dataIndex];
      if (!date) return ` ${value}`;
      return ` ${overlay ? shortDate(parseIso(date)) : bucketLabel(date, this.data.unit)}: ${value}`;
    };
  }
}

let analytics = null;

export const analyticsMethods = {
  loadAnalytics() {
    return analytics?.load();
  }
};

export function bindAnalytics(portal) {
  analytics = new SellerAnalytics(portal);
  // Fresh numbers each time the page is opened.
  document
    .querySelector('[data-page="analytics"]')
    .addEventListener("click", () => portal.loadAnalytics());
}

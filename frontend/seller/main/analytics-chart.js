// A small, dependency-free SVG bar chart. No external library: keeps the
// site's strict script-src 'self' CSP and its zero-dependency style.
//
// The chart is drawn at its real pixel size (and redrawn when that changes),
// never stretched with preserveAspectRatio="none": stretching distorts the
// labels and the bars' rounded corners.

const NS = "http://www.w3.org/2000/svg";
const HEIGHT = 240;
const PADDING = { top: 16, right: 8, bottom: 32, left: 8 };
const LABEL_GAP = 14;
// Empty space on each side of a bar, as a share of its slot; and a cap so a
// week's 7 bars don't turn into wide blocks on a big screen.
const BAR_GAP = 0.15;
const MAX_BAR_WIDTH = 56;
const CORNER = 6;
// A day with any value at all stays visible next to a much busier day.
const MIN_BAR_HEIGHT = 3;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// Where labels may go, densest first; the first that fits without
// overlapping wins. Calendar steps (Mondays, the 1st of the month), the way
// d3's time scales pick ticks, so labels land on dates that mean something.
const DAY_STEPS = [
  { keep: () => true },
  { keep: (_date, i) => i % 2 === 0 },
  { keep: (date) => date.getDay() === 1 },
  { keep: (date) => date.getDay() === 1 && weekNumber(date) % 2 === 0 },
  { monthly: true, keep: (date) => date.getDate() === 1 }
];
const MONTH_STEPS = [
  { monthly: true, keep: () => true },
  { monthly: true, keep: (_date, i) => i % 2 === 0 },
  { monthly: true, keep: (_date, i) => i % 3 === 0 }
];

function weekNumber(date) {
  const dayNumber = Math.round(
    Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86_400_000
  );
  return Math.floor((dayNumber + 3) / 7); // 1 Jan 1970 was a Thursday
}

function parseDay(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
}

function tickLabel(date, monthly) {
  if (!monthly) return `${date.getDate()} ${MONTHS[date.getMonth()]}`;
  return date.getMonth() === 0 ? `Jan ${date.getFullYear()}` : MONTHS[date.getMonth()];
}

function el(tag, attrs = {}) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

// Picks the densest step whose labels don't overlap at this width.
function chooseTicks(dates, xs, measure, steps) {
  let fallback = null;
  for (const step of steps) {
    const ticks = [];
    dates.forEach((date, i) => {
      if (step.keep(date, i)) {
        const label = tickLabel(date, step.monthly);
        ticks.push({ i, label, width: measure(label) });
      }
    });
    if (ticks.length === 0) continue;
    fallback = ticks;
    const fits = ticks.every(
      (tick, k) =>
        k === 0 ||
        xs[tick.i] - xs[ticks[k - 1].i] >= (tick.width + ticks[k - 1].width) / 2 + LABEL_GAP
    );
    if (fits) return ticks;
  }
  return fallback ?? [];
}

function ensureTooltip(container) {
  let tooltip = container.querySelector(":scope > .chart-tooltip");
  if (!tooltip) {
    tooltip = document.createElement("div");
    tooltip.className = "chart-tooltip";
    tooltip.hidden = true;
    container.append(tooltip);
  }
  return tooltip;
}

const charts = new WeakMap();
const resizeObserver =
  typeof ResizeObserver === "function"
    ? new ResizeObserver((entries) => {
        for (const entry of entries) {
          const chart = charts.get(entry.target);
          if (chart && Math.round(entry.contentRect.width) !== chart.drawnWidth) {
            draw(entry.target, chart);
          }
        }
      })
    : null;

// points: [{ iso: "YYYY-MM-DD", label, value }], one per bar; for unit
// "month", iso is the month's 1st. `label` is the tooltip's date text.
// `svg`'s parent must have the "chart-card" class (it's given position:
// relative there) so the tooltip can place itself.
// formatAverage: how the dashed average line's label shows the average
// ("avg 6.9 / day"); one decimal when not given.
export function renderChart(
  svg,
  points,
  { formatValue = String, unit = "day", formatAverage = averageText } = {}
) {
  if (!charts.has(svg)) resizeObserver?.observe(svg);
  const chart = { points, formatValue, unit, formatAverage, drawnWidth: -1 };
  charts.set(svg, chart);
  draw(svg, chart);
}

// 6.9, 12, 1,250: one decimal under 10, whole numbers above.
function averageText(value) {
  return value < 10
    ? String(Math.round(value * 10) / 10)
    : Math.round(value).toLocaleString("en-US");
}

function draw(svg, chart) {
  const { points, formatValue, unit, formatAverage } = chart;
  const width = Math.round(svg.getBoundingClientRect().width);
  chart.drawnWidth = width;

  svg.replaceChildren();
  svg.classList.remove("is-hovering");
  svg.removeAttribute("preserveAspectRatio");
  svg.setAttribute("viewBox", `0 0 ${Math.max(width, 1)} ${HEIGHT}`);

  const card = svg.parentElement;
  const tooltip = ensureTooltip(card);
  tooltip.hidden = true;

  // Hidden (another page, or the sales card for a Seller): the observer
  // draws it once it has a size.
  if (points.length === 0 || width < 80) return;

  // Unique per chart (svg has a page-wide id already), so several charts on
  // one page don't fight over the same <defs> id. The colors come from the
  // stylesheet (classes), not inline style="": the CSP blocks those.
  const gradientId = `${svg.id}-bar-fill`;
  const defs = el("defs");
  const gradient = el("linearGradient", { id: gradientId, x1: "0", y1: "0", x2: "0", y2: "1" });
  gradient.append(
    el("stop", { offset: "0%", class: "chart-bar-stop-top" }),
    el("stop", { offset: "50%", class: "chart-bar-stop-middle" }),
    el("stop", { offset: "100%", class: "chart-bar-stop-bottom" })
  );
  defs.append(gradient);
  svg.append(defs);

  const max = Math.max(1, ...points.map((point) => point.value));

  // The average line's label gets its own space right of the bars, so it never
  // covers one: measured first, and the bars fit in what is left.
  const average = points.reduce((total, point) => total + point.value, 0) / points.length;
  const showAverage = points.length > 1 && average > 0;
  const averageLabel = el("text", { class: "chart-average-label", "text-anchor": "end" });
  let labelSpace = 0;
  if (showAverage) {
    averageLabel.textContent = `avg ${formatAverage(average)} / ${unit}`;
    averageLabel.setAttribute("y", -100);
    svg.append(averageLabel);
    labelSpace = averageLabel.getComputedTextLength() + LABEL_GAP;
    averageLabel.remove();
  }
  const plotRight = width - PADDING.right - labelSpace;
  const plotWidth = plotRight - PADDING.left;
  const plotHeight = HEIGHT - PADDING.top - PADDING.bottom;
  const baseline = PADDING.top + plotHeight;
  const slot = plotWidth / points.length;
  const barWidth = Math.min(MAX_BAR_WIDTH, slot * (1 - 2 * BAR_GAP));
  const xs = points.map((_point, i) => PADDING.left + slot * (i + 0.5));
  const heights = points.map((point) =>
    point.value > 0 ? Math.max(MIN_BAR_HEIGHT, (point.value / max) * plotHeight) : 0
  );

  const bars = points.map((_point, i) => {
    const height = heights[i];
    const corner = Math.min(CORNER, barWidth / 2, height / 2);
    return el("rect", {
      x: xs[i] - barWidth / 2,
      y: baseline - height,
      width: barWidth,
      height,
      rx: corner,
      ry: corner,
      fill: `url(#${gradientId})`,
      class: "chart-bar"
    });
  });
  bars.forEach((bar) => svg.append(bar));

  // A dashed line at the average of the bars, labelled at its right end:
  // bars above it were busier than usual, bars below it quieter.
  if (showAverage) {
    const y = baseline - (average / max) * plotHeight;
    svg.append(
      el("line", { x1: PADDING.left, x2: plotRight, y1: y, y2: y, class: "chart-average-line" })
    );
    averageLabel.setAttribute("x", width - PADDING.right);
    averageLabel.setAttribute("y", y + 4);
    svg.append(averageLabel);
  }

  // Labels are measured with the real font before any is placed.
  const probe = el("text", { class: "chart-axis-label", x: 0, y: -100 });
  svg.append(probe);
  const measure = (label) => {
    probe.textContent = label;
    return probe.getComputedTextLength();
  };
  const steps = unit === "month" ? MONTH_STEPS : DAY_STEPS;
  const ticks = chooseTicks(
    points.map((point) => parseDay(point.iso)),
    xs,
    measure,
    steps
  );
  probe.remove();

  for (const tick of ticks) {
    const half = tick.width / 2;
    const label = el("text", {
      x: Math.min(Math.max(xs[tick.i], half + 2), plotRight + PADDING.right - half - 2),
      y: baseline + 22,
      "text-anchor": "middle",
      class: "chart-axis-label"
    });
    label.textContent = tick.label;
    svg.append(label);
  }

  // Invisible hit areas, a whole slot tall and wide, so even a short or
  // empty bar is easy to point at. The others fade while one is pointed at.
  points.forEach((point, i) => {
    const hit = el("rect", {
      x: xs[i] - slot / 2,
      y: PADDING.top,
      width: slot,
      height: plotHeight,
      fill: "transparent"
    });
    hit.addEventListener("pointerenter", () => {
      svg.classList.add("is-hovering");
      bars[i].classList.add("is-active");
      tooltip.textContent = `${point.label}: ${formatValue(point.value)}`;
      tooltip.hidden = false;
      // Placed relative to the card, where the tooltip lives, keeping it
      // inside the card at the far left and right.
      const svgBox = svg.getBoundingClientRect();
      const cardBox = card.getBoundingClientRect();
      const half = tooltip.offsetWidth / 2;
      const left = svgBox.left - cardBox.left + xs[i];
      tooltip.style.left = `${Math.min(Math.max(left, half), card.clientWidth - half)}px`;
      tooltip.style.top = `${svgBox.top - cardBox.top + baseline - heights[i]}px`;
    });
    hit.addEventListener("pointerleave", () => {
      svg.classList.remove("is-hovering");
      bars[i].classList.remove("is-active");
      tooltip.hidden = true;
    });
    svg.append(hit);
  });
}
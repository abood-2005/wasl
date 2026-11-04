// A small, dependency-free SVG chart for a daily series. No external library:
// keeps the site's strict script-src 'self' CSP and its zero-dependency style.
//
// The chart is drawn at its real pixel size (and redrawn when that changes),
// never stretched with preserveAspectRatio="none": stretching distorts the
// date labels and turns the dots into ovals.

const NS = "http://www.w3.org/2000/svg";
const HEIGHT = 240;
const PADDING = { top: 16, right: 24, bottom: 36, left: 24 };
const LABEL_GAP = 14;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// Where axis labels may go, densest first; the first that fits without
// overlapping wins. Calendar steps (Mondays, the 1st of the month), the way
// d3's time scales pick ticks, so labels land on dates that mean something.
const TICK_STEPS = [
  { keep: () => true },
  { keep: (_date, i) => i % 2 === 0 },
  { keep: (date) => date.getDay() === 1 },
  { keep: (date) => date.getDay() === 1 && weekNumber(date) % 2 === 0 },
  { monthly: true, keep: (date) => date.getDate() === 1 },
  { monthly: true, keep: (date) => date.getDate() === 1 && date.getMonth() % 3 === 0 }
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

// A monotone cubic (Fritsch-Carlson) curve through evenly spaced points: it
// stays between each pair of values, so a flat run of zeros never dips below
// the axis the way a plain Catmull-Rom spline can.
function monotonePath(xs, ys) {
  const n = xs.length;
  if (n < 2) return "";
  if (n === 2) return `M${xs[0]},${ys[0]} L${xs[1]},${ys[1]}`;

  const d = [];
  for (let i = 0; i < n - 1; i++) d.push((ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]));

  const m = new Array(n);
  m[0] = d[0];
  m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) {
    m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
  }

  for (let i = 0; i < n - 1; i++) {
    if (d[i] === 0) {
      m[i] = 0;
      m[i + 1] = 0;
      continue;
    }
    const alpha = m[i] / d[i];
    const beta = m[i + 1] / d[i];
    if (alpha < 0) m[i] = 0;
    if (beta < 0) m[i + 1] = 0;
    const sumSquares = alpha * alpha + beta * beta;
    if (sumSquares > 9) {
      const tau = 3 / Math.sqrt(sumSquares);
      m[i] = tau * alpha * d[i];
      m[i + 1] = tau * beta * d[i];
    }
  }

  let path = `M${xs[0]},${ys[0]}`;
  for (let i = 0; i < n - 1; i++) {
    const h = xs[i + 1] - xs[i];
    const c1x = xs[i] + h / 3;
    const c1y = ys[i] + (m[i] * h) / 3;
    const c2x = xs[i + 1] - h / 3;
    const c2y = ys[i + 1] - (m[i + 1] * h) / 3;
    path += ` C${c1x},${c1y} ${c2x},${c2y} ${xs[i + 1]},${ys[i + 1]}`;
  }
  return path;
}

// Picks the densest tick step whose labels don't overlap at this width.
function chooseTicks(dates, xs, measure) {
  let fallback = null;
  for (const step of TICK_STEPS) {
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

// points: [{ iso: "YYYY-MM-DD", label, value }], one per day. `label` is the
// tooltip's date text. `svg`'s parent must have the "chart-card" class (it's
// given position: relative there) so the tooltip can place itself.
export function renderChart(svg, points, { formatValue = String } = {}) {
  if (!charts.has(svg)) resizeObserver?.observe(svg);
  const chart = { points, formatValue, drawnWidth: -1 };
  charts.set(svg, chart);
  draw(svg, chart);
}

function draw(svg, chart) {
  const { points, formatValue } = chart;
  const width = Math.round(svg.getBoundingClientRect().width);
  chart.drawnWidth = width;

  svg.replaceChildren();
  svg.removeAttribute("preserveAspectRatio");
  svg.setAttribute("viewBox", `0 0 ${Math.max(width, 1)} ${HEIGHT}`);

  const card = svg.parentElement;
  const tooltip = ensureTooltip(card);
  tooltip.hidden = true;

  // Hidden (another page, or the sales card for a Seller): the observer
  // draws it once it has a size.
  if (points.length === 0 || width < 80) return;

  // Unique per chart (svg has a page-wide id already), so several charts on
  // one page don't fight over the same <defs> ids. Colors come from the
  // stylesheet (classes), not inline style="": the CSP blocks those.
  const gradientId = `${svg.id}-fill`;
  const glowId = `${svg.id}-glow`;
  const defs = el("defs");
  const gradient = el("linearGradient", { id: gradientId, x1: "0", y1: "0", x2: "0", y2: "1" });
  gradient.append(
    el("stop", { offset: "5%", class: "chart-fill-stop-start" }),
    el("stop", { offset: "95%", class: "chart-fill-stop-end" })
  );
  const glow = el("filter", { id: glowId, x: "-30%", y: "-30%", width: "160%", height: "160%" });
  const merge = el("feMerge");
  merge.append(el("feMergeNode", { in: "blur" }), el("feMergeNode", { in: "SourceGraphic" }));
  glow.append(el("feGaussianBlur", { stdDeviation: "2.5", result: "blur" }), merge);
  defs.append(gradient, glow);
  svg.append(defs);

  const max = Math.max(1, ...points.map((point) => point.value));
  const plotWidth = width - PADDING.left - PADDING.right;
  const plotHeight = HEIGHT - PADDING.top - PADDING.bottom;
  const baseline = PADDING.top + plotHeight;
  const stepX = points.length > 1 ? plotWidth / (points.length - 1) : 0;
  const xs = points.map((_point, i) => (points.length > 1 ? PADDING.left + i * stepX : width / 2));
  const ys = points.map((point) => PADDING.top + plotHeight - (point.value / max) * plotHeight);

  for (const fraction of [0, 0.5, 1]) {
    const lineY = PADDING.top + plotHeight * (1 - fraction);
    svg.append(
      el("line", {
        x1: PADDING.left,
        y1: lineY,
        x2: width - PADDING.right,
        y2: lineY,
        class: "chart-grid"
      })
    );
  }

  if (points.length > 1) {
    const linePath = monotonePath(xs, ys);
    svg.append(
      el("path", {
        d: `${linePath} L${xs[xs.length - 1]},${baseline} L${xs[0]},${baseline} Z`,
        fill: `url(#${gradientId})`,
        stroke: "none"
      })
    );
    svg.append(el("path", { d: linePath, class: "chart-line", filter: `url(#${glowId})` }));
  }

  // Dots closer than this would merge into a thick band: then they only
  // appear on hover.
  const restRadius = points.length === 1 || stepX >= 10 ? 3 : 0;
  const dots = points.map((_point, i) =>
    el("circle", { cx: xs[i], cy: ys[i], r: restRadius, class: "chart-dot" })
  );
  dots.forEach((dot) => svg.append(dot));

  // Labels are measured with the real font before any is placed.
  const probe = el("text", { class: "chart-axis-label", x: 0, y: -100 });
  svg.append(probe);
  const measure = (label) => {
    probe.textContent = label;
    return probe.getComputedTextLength();
  };
  const ticks = chooseTicks(
    points.map((point) => parseDay(point.iso)),
    xs,
    measure
  );
  probe.remove();

  for (const tick of ticks) {
    const half = tick.width / 2;
    const labelX = Math.min(Math.max(xs[tick.i], half + 2), width - half - 2);
    svg.append(
      el("line", {
        x1: xs[tick.i],
        y1: baseline,
        x2: xs[tick.i],
        y2: baseline + 5,
        class: "chart-tick"
      })
    );
    const label = el("text", {
      x: labelX,
      y: baseline + 22,
      "text-anchor": "middle",
      class: "chart-axis-label"
    });
    label.textContent = tick.label;
    svg.append(label);
  }

  // Invisible hit areas that grow the dot and show a tooltip on hover.
  points.forEach((point, i) => {
    const hit = el("rect", {
      x: points.length > 1 ? xs[i] - stepX / 2 : 0,
      y: PADDING.top,
      width: points.length > 1 ? stepX : width,
      height: plotHeight,
      fill: "transparent"
    });
    const show = () => {
      dots[i].setAttribute("r", restRadius ? "5" : "4");
      tooltip.textContent = `${point.label}: ${formatValue(point.value)}`;
      tooltip.hidden = false;
      // Placed relative to the card, where the tooltip lives, keeping it
      // inside the card at the far left and right.
      const svgBox = svg.getBoundingClientRect();
      const cardBox = card.getBoundingClientRect();
      const half = tooltip.offsetWidth / 2;
      const left = svgBox.left - cardBox.left + xs[i];
      tooltip.style.left = `${Math.min(Math.max(left, half), card.clientWidth - half)}px`;
      tooltip.style.top = `${svgBox.top - cardBox.top + ys[i]}px`;
    };
    hit.addEventListener("pointerenter", show);
    hit.addEventListener("pointerleave", () => {
      dots[i].setAttribute("r", String(restRadius));
      tooltip.hidden = true;
    });
    svg.append(hit);
  });
}

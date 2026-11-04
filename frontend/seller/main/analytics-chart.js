// A small, dependency-free SVG chart for a daily series. No external library:
// keeps the site's strict script-src 'self' CSP and its zero-dependency style.

const NS = "http://www.w3.org/2000/svg";
const WIDTH = 600;
const HEIGHT = 240;
const PADDING = { top: 16, right: 12, bottom: 30, left: 12 };

function el(tag, attrs = {}) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

function text(x, y, anchor, className) {
  return el("text", { x, y, "text-anchor": anchor, class: className });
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

// points: [{ label, value }]. Draws a smooth curved line with a dot per point,
// and a tooltip that follows the pointer. `svg`'s parent must have the
// "chart-card" class (it's given position: relative there) for the tooltip
// to place itself correctly.
export function renderChart(svg, points, { formatValue = String } = {}) {
  svg.replaceChildren();
  svg.setAttribute("viewBox", `0 0 ${WIDTH} ${HEIGHT}`);
  svg.setAttribute("preserveAspectRatio", "none");

  const tooltip = ensureTooltip(svg.parentElement);
  tooltip.hidden = true;

  if (points.length === 0) return;

  const max = Math.max(1, ...points.map((point) => point.value));
  const plotWidth = WIDTH - PADDING.left - PADDING.right;
  const plotHeight = HEIGHT - PADDING.top - PADDING.bottom;
  const stepX = points.length > 1 ? plotWidth / (points.length - 1) : 0;
  const x = (i) => PADDING.left + i * stepX;
  const y = (value) => PADDING.top + plotHeight - (value / max) * plotHeight;

  for (const fraction of [0, 0.5, 1]) {
    const lineY = PADDING.top + plotHeight * (1 - fraction);
    svg.append(
      el("line", {
        x1: PADDING.left,
        y1: lineY,
        x2: WIDTH - PADDING.right,
        y2: lineY,
        class: "chart-grid"
      })
    );
  }

  const xs = points.map((_point, i) => (points.length > 1 ? x(i) : WIDTH / 2));
  const ys = points.map((point) => y(point.value));
  svg.append(el("path", { d: monotonePath(xs, ys), class: "chart-line" }));
  points.forEach((point, i) => {
    svg.append(el("circle", { cx: xs[i], cy: ys[i], r: 3, class: "chart-dot" }));
  });

  const labelEvery = Math.max(1, Math.ceil(points.length / 7));
  points.forEach((point, i) => {
    if (i % labelEvery !== 0 && i !== points.length - 1) return;
    const anchor = i === 0 ? "start" : i === points.length - 1 ? "end" : "middle";
    const label = text(x(i), HEIGHT - 10, anchor, "chart-axis-label");
    label.textContent = point.label;
    svg.append(label);
  });

  // Invisible hit areas that show a tooltip with the exact value on hover.
  points.forEach((point, i) => {
    const hit = el("rect", {
      x: points.length > 1 ? x(i) - stepX / 2 : 0,
      y: PADDING.top,
      width: points.length > 1 ? stepX : plotWidth,
      height: plotHeight,
      fill: "transparent"
    });
    const show = () => {
      tooltip.textContent = `${point.label}: ${formatValue(point.value)}`;
      tooltip.style.left = `${(xs[i] / WIDTH) * 100}%`;
      tooltip.style.top = `${(ys[i] / HEIGHT) * 100}%`;
      tooltip.hidden = false;
    };
    hit.addEventListener("pointerenter", show);
    hit.addEventListener("pointermove", show);
    hit.addEventListener("pointerleave", () => {
      tooltip.hidden = true;
    });
    svg.append(hit);
  });
}

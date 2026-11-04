// A small, dependency-free SVG chart for a daily series. No external library:
// keeps the site's strict script-src 'self' CSP and its zero-dependency style.

const NS = "http://www.w3.org/2000/svg";
const WIDTH = 600;
const HEIGHT = 220;
const PADDING = { top: 16, right: 12, bottom: 28, left: 12 };

function el(tag, attrs = {}) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

function text(x, y, anchor, className) {
  const node = el("text", { x, y, "text-anchor": anchor, class: className });
  return node;
}

// points: [{ label, value }]. kind: "area" (line + fill) or "bars".
export function renderChart(svg, points, { kind = "area", formatValue = String } = {}) {
  svg.replaceChildren();
  svg.setAttribute("viewBox", `0 0 ${WIDTH} ${HEIGHT}`);
  svg.setAttribute("preserveAspectRatio", "none");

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

  if (kind === "bars") {
    const barWidth = Math.min(28, plotWidth / points.length / 1.6);
    points.forEach((point, i) => {
      const centerX = points.length > 1 ? x(i) : WIDTH / 2;
      const barY = y(point.value);
      svg.append(
        el("rect", {
          x: centerX - barWidth / 2,
          y: barY,
          width: barWidth,
          height: Math.max(0, PADDING.top + plotHeight - barY),
          rx: 3,
          class: "chart-bar"
        })
      );
    });
  } else {
    const linePoints = points.map((point, i) => `${x(i)},${y(point.value)}`).join(" ");
    const baseline = PADDING.top + plotHeight;
    const areaPoints = `${x(0)},${baseline} ${linePoints} ${x(points.length - 1)},${baseline}`;
    svg.append(el("polygon", { points: areaPoints, class: "chart-area" }));
    svg.append(el("polyline", { points: linePoints, class: "chart-line" }));
    points.forEach((point, i) => {
      svg.append(el("circle", { cx: x(i), cy: y(point.value), r: 2.5, class: "chart-dot" }));
    });
  }

  const labelEvery = Math.max(1, Math.ceil(points.length / 7));
  points.forEach((point, i) => {
    if (i % labelEvery !== 0 && i !== points.length - 1) return;
    const anchor = i === 0 ? "start" : i === points.length - 1 ? "end" : "middle";
    const label = text(x(i), HEIGHT - 8, anchor, "chart-axis-label");
    label.textContent = point.label;
    svg.append(label);
  });

  // Invisible hit areas with native <title> tooltips, so a reader can see an
  // exact value on hover without any extra script.
  points.forEach((point, i) => {
    const hit = el("rect", {
      x: points.length > 1 ? x(i) - stepX / 2 : 0,
      y: PADDING.top,
      width: points.length > 1 ? stepX : plotWidth,
      height: plotHeight,
      fill: "transparent"
    });
    const title = el("title");
    title.textContent = `${point.label}: ${formatValue(point.value)}`;
    hit.append(title);
    svg.append(hit);
  });
}

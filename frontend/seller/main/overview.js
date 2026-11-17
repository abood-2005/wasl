import { sellerApi } from "../api.js";
import { addImage } from "./helpers.js";
import { showProductPhoto, startPhotoGroup } from "./products.js";

// The Overview's two circle charts (Chart.js, loaded by index.html as window.Chart), drawn
// like the admin site's Security page: a doughnut with its total in the middle.
const charts = new Map();
// What each chart shows now, so the page's minute-by-minute redraw changes nothing.
const shownData = new Map();
const INK = "#33261f";
// Today's orders by status, in the order and colours the chart shows them.
const TODAY_STATUSES = [
  { key: "New", label: "New", color: "#c77c0a" },
  { key: "Confirmed", label: "Confirmed", color: "#0c1736" },
  { key: "With courier", label: "With courier", color: "#5b3f8c" },
  { key: "Delivered", label: "Delivered", color: "#2f6f4e" },
  { key: "Cancelled", label: "Cancelled", color: "#b3261e" }
];
const MUTED = "#6b615a";

const centerTotal = {
  id: "centerTotal",
  afterDraw(chart) {
    const total = chart.data.datasets[0].data.reduce((sum, value) => sum + value, 0);
    const { left, right, top, bottom } = chart.chartArea;
    const x = (left + right) / 2;
    const y = (top + bottom) / 2;
    const { ctx } = chart;
    const font = getComputedStyle(chart.canvas).fontFamily;
    ctx.save();
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = INK;
    ctx.font = `700 28px ${font}`;
    ctx.fillText(String(total), x, y - 8);
    ctx.fillStyle = MUTED;
    ctx.font = `13px ${font}`;
    ctx.fillText(chart.data.datasets[0].label, x, y + 16);
    ctx.restore();
  }
};

// Draws (or updates) the chart in #overview-<id>-chart; parts with nothing are left out,
// and with nothing at all the card says `empty` instead.
function drawDoughnut(id, { parts, centerLabel, empty }) {
  const card = document.querySelector(`#overview-${id}-chart`);
  const canvas = card.querySelector("canvas");
  const note = card.querySelector(".overview-chart-empty");
  const shown = parts.filter((part) => part.value > 0);
  const chartsLoaded = typeof window.Chart === "function";
  const hasData = shown.length > 0 && chartsLoaded;

  const key = JSON.stringify({ shown, empty, chartsLoaded });
  if (shownData.get(id) === key) return;
  shownData.set(id, key);

  canvas.parentElement.hidden = !hasData;
  note.hidden = hasData;
  note.textContent = chartsLoaded || shown.length === 0 ? empty : "The chart could not load.";
  canvas.setAttribute(
    "aria-label",
    shown.map((part) => `${part.label}: ${part.value}`).join(", ") || empty
  );
  if (!hasData) {
    charts.get(id)?.destroy();
    charts.delete(id);
    return;
  }

  const data = {
    labels: shown.map((part) => part.label),
    datasets: [
      {
        label: centerLabel,
        data: shown.map((part) => part.value),
        backgroundColor: shown.map((part) => part.color),
        borderColor: "#ffffff",
        borderWidth: 2,
        hoverOffset: 6
      }
    ]
  };
  const existing = charts.get(id);
  if (existing) {
    existing.data = data;
    existing.update();
    return;
  }
  const font = getComputedStyle(canvas).fontFamily;
  charts.set(
    id,
    new window.Chart(canvas, {
      type: "doughnut",
      data,
      plugins: [centerTotal],
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "68%",
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              boxWidth: 12,
              boxHeight: 12,
              padding: 14,
              color: INK,
              font: { family: font, size: 13 }
            }
          },
          title: { display: false },
          tooltip: {
            bodyFont: { family: font },
            callbacks: { label: (item) => ` ${item.label}: ${item.raw}` }
          }
        }
      }
    })
  );
}

export const overviewMethods = {
  // background: true for the page's own refresh (it doesn't count as activity).
  // Only the first load shows "Loading overview...". Later loads keep the numbers
  // on screen and redraw only when the server's answer is different.
  async loadOverview({ background = false } = {}) {
    const requestId = (this.overviewRequestId ?? 0) + 1;
    this.overviewRequestId = requestId;
    const refreshing = Boolean(this.overview);
    if (!refreshing) {
      this.overviewState = "loading";
      this.overviewError = "";
      this.renderOverview();
    }

    try {
      const overview = await sellerApi.request("/api/store/overview", { background });
      if (
        !Number.isInteger(overview?.ordersToday) ||
        !overview?.ordersTodayByStatus ||
        typeof overview.ordersTodayByStatus !== "object" ||
        !Number.isInteger(overview?.activeProducts) ||
        !Number.isInteger(overview?.outOfStockProducts) ||
        !Number.isInteger(overview?.inactiveProducts) ||
        !overview?.openOrdersByStatus ||
        typeof overview.openOrdersByStatus !== "object" ||
        !Array.isArray(overview?.topProducts) ||
        !Array.isArray(overview?.needsReview)
      ) {
        throw new Error("Invalid overview response.");
      }

      if (requestId !== this.overviewRequestId) return;
      const snapshot = JSON.stringify(overview);
      if (this.overviewState === "ready" && snapshot === this.overviewSnapshot) return;
      this.overviewSnapshot = snapshot;
      this.overview = overview;
      this.overviewState = "ready";
    } catch (error) {
      if (requestId !== this.overviewRequestId) return;
      // A failed refresh keeps the numbers already shown, with the error above them.
      this.overviewState = "error";
      this.overviewError = error.message || "Could not load overview.";
    }

    this.renderOverview();
  },

  renderOverview() {
    const status = document.querySelector("#overview-status");
    status.hidden = this.overviewState === "ready";
    status.textContent =
      this.overviewState === "loading"
        ? "Loading overview..."
        : this.overviewError || "Could not load overview.";
    status.classList.toggle("error", this.overviewState === "error");

    const overview = this.overview;
    const waiting = overview
      ? ""
      : this.overviewState === "loading"
        ? "Loading..."
        : "Unavailable.";
    drawDoughnut("today", {
      parts: TODAY_STATUSES.map((status) => ({
        ...status,
        value: overview?.ordersTodayByStatus?.[status.key] ?? 0
      })),
      centerLabel: "orders today",
      empty: waiting || "No orders yet today."
    });
    // Orders from before today that are not finished yet: New, Confirmed, With courier.
    drawDoughnut("orders", {
      parts: TODAY_STATUSES.slice(0, 3).map((status) => ({
        ...status,
        value: overview?.openOrdersByStatus?.[status.key] ?? 0
      })),
      centerLabel: "open orders",
      empty: waiting || "No open orders from before today."
    });
    drawDoughnut("products", {
      parts: [
        {
          label: "In stock",
          value: (overview?.activeProducts ?? 0) - (overview?.outOfStockProducts ?? 0),
          color: "#0c1736"
        },
        { label: "Out of stock", value: overview?.outOfStockProducts ?? 0, color: "#c77c0a" },
        { label: "Deleted", value: overview?.inactiveProducts ?? 0, color: "#b08d57" }
      ],
      centerLabel: "products",
      empty: waiting || "No products yet."
    });

    const trendList = document.querySelector("#top-products-list");
    trendList.replaceChildren();
    startPhotoGroup("overview");
    if (!overview?.topProducts.length) {
      const item = document.createElement("li");
      item.textContent = overview ? "No products purchased yet." : "Overview unavailable.";
      trendList.append(item);
    }

    overview?.topProducts.forEach((entry, index) => {
      const item = document.createElement("li");

      const rank = document.createElement("span");
      rank.className = "trend-rank";
      rank.textContent = String(index + 1);

      const picture = document.createElement("span");
      picture.className = "trend-image";
      const product = this.product(entry.productId);
      const initial = (entry.name || "Product")[0].toUpperCase();
      if (product) showProductPhoto(picture, product, initial, "overview");
      else addImage(picture, undefined, initial);

      const name = document.createElement("span");
      name.className = "trend-name";
      name.textContent = entry.name || entry.productId || "Product";

      const purchased = document.createElement("span");
      purchased.className = "trend-count";
      purchased.textContent = `${entry.quantitySold} sold`;

      item.append(rank, picture, name, purchased);
      trendList.append(item);
    });

    const reviewList = document.querySelector("#review-list");
    reviewList.replaceChildren();
    if (!overview?.needsReview.length) {
      const item = document.createElement("li");
      item.textContent = overview ? "Nothing needs review right now." : "Overview unavailable.";
      reviewList.append(item);
    }

    overview?.needsReview.forEach((reference) => {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.textContent = `${reference}: new order awaiting confirmation.`;

      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "Open";
      button.addEventListener("click", () => {
        document.querySelector("#orders-status-filter").value = "New";
        document.querySelector("#orders-product-filter").value = "";
        this.navigation.showPage("orders");
        this.loadOrders();
      });

      item.append(label, button);
      reviewList.append(item);
    });
  }
};

export function bindOverview(portal) {
  document
    .querySelector('[data-page="overview"]')
    .addEventListener("click", () => portal.loadOverview());
}

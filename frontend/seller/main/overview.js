import { sellerApi } from "../api.js";
import { addImage, formatIqd, paymentMismatchText } from "./helpers.js";
import { showProductPhoto, startPhotoGroup } from "./products.js";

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
        !Number.isInteger(overview?.activeProducts) ||
        !Array.isArray(overview?.topProducts) ||
        !Array.isArray(overview?.needsReview) ||
        !Array.isArray(overview?.receiptMismatches) ||
        (this.can("viewSettlements") && !Number.isInteger(overview?.receiptsTodayIqd))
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

    const showReceipts = this.can("viewSettlements");
    document.querySelector("#overview-receipts-card").hidden = !showReceipts;
    document.querySelector("#overview-metrics").classList.toggle("without-receipts", !showReceipts);

    const overview = this.overview;
    document.querySelector("#orders-today").textContent = overview?.ordersToday ?? "—";
    document.querySelector("#products-count").textContent = overview?.activeProducts ?? "—";
    if (showReceipts) {
      document.querySelector("#receipts-today").textContent = overview
        ? formatIqd(overview.receiptsTodayIqd)
        : "—";
    }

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
    if (!overview || (!overview.needsReview.length && !overview.receiptMismatches.length)) {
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

    // Partial payments are allowed, so the API compares each order's total received.
    overview?.receiptMismatches.forEach(({ receipt, order, receivedIqd, receiptCount }) => {
      const count = receiptCount ?? 1;
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.textContent = paymentMismatchText(order, receivedIqd ?? receipt.amountIqd, count);

      const button = document.createElement("button");
      button.type = "button";
      button.textContent = count > 1 ? "View latest receipt" : "View receipt";
      button.addEventListener("click", () => {
        this.navigation.showPage("settlements");
        this.receiptView.show(receipt, order);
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

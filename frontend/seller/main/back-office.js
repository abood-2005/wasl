import { sellerApi } from "../api.js";
import { couponDiscountText, rulesText, usesText, whoPays } from "./coupons.js";
import {
  appendNew,
  emptyRow,
  fillDeliveryFee,
  fillProductValue,
  orderLines,
  orderStatusSelect
} from "./helpers.js";
import { fillFlashSaleCells } from "./flash-sales.js";
import { makeRowOpenDetails } from "./order-details.js";
export const backOfficeMethods = {
  // Ended flash sales (backend/store_flash_sales.py, backOffice=true): loaded once, again
  // after one is moved here.
  async loadBackOfficeFlashSales() {
    if (!this.backOfficeShows("flash-sales")) return;
    if (this.backOfficeFlashSales || this.backOfficeFlashState === "loading") return;
    this.backOfficeFlashState = "loading";
    this.renderBackOffice();
    try {
      const sales = await sellerApi.request("/api/store/flash-sales?backOffice=true");
      if (!Array.isArray(sales)) throw new Error("Could not load flash sales.");
      this.backOfficeFlashSales = sales;
      this.backOfficeFlashState = "ready";
    } catch {
      this.backOfficeFlashState = "error";
    }
    this.renderBackOffice();
  },

  backOfficeQuery() {
    return document.querySelector("#back-office-search").value.trim();
  },

  backOfficeShows(kind) {
    const filter = document.querySelector("#back-office-search-filter").value;
    return this.backOfficeQuery()
      ? filter === "all" || filter === kind
      : this.backOfficeView === kind;
  },

  // All orders (older than 24 hours too), searched by the API, 40 at a time.
  async loadBackOfficeOrders({ append = false } = {}) {
    if (!this.backOfficeShows("orders")) return;

    const offset = append ? this.nextBackOfficeOrdersOffset : 0;
    if (offset == null) return;
    const params = new URLSearchParams({
      offset: String(offset),
      period: "all",
      search: this.backOfficeQuery()
    });

    const requestId = (this.backOfficeOrdersRequestId ?? 0) + 1;
    this.backOfficeOrdersRequestId = requestId;
    this.backOfficeOrdersState = "loading";
    if (!append) {
      this.backOfficeOrders = [];
      this.nextBackOfficeOrdersOffset = null;
    }
    this.renderBackOffice();

    try {
      const page = await sellerApi.request(`/api/store/orders?${params}`);
      if (requestId !== this.backOfficeOrdersRequestId) return;
      if (!Array.isArray(page?.items)) throw new Error("Invalid orders response.");
      this.backOfficeOrders = append
        ? appendNew(this.backOfficeOrders, page.items, "reference")
        : page.items;
      this.nextBackOfficeOrdersOffset = page.nextOffset;
      this.backOfficeOrdersState = "ready";
    } catch {
      if (requestId !== this.backOfficeOrdersRequestId) return;
      this.backOfficeOrdersState = "error";
    }
    this.renderBackOffice();
  },

  renderBackOffice() {
    const query = this.backOfficeQuery().toLowerCase();
    const searching = query.length > 0;
    const showOrders = this.backOfficeShows("orders");
    const showProducts = this.backOfficeShows("products");
    const showCoupons = this.backOfficeShows("coupons");
    const showFlash = this.backOfficeShows("flash-sales");
    const matches = (...values) =>
      values.some((value) =>
        String(value ?? "")
          .toLowerCase()
          .includes(query)
      );

    const ordersBody = document.querySelector("#back-office-orders-body");
    ordersBody.replaceChildren();
    const orders = showOrders ? this.backOfficeOrders : [];
    orders.forEach((order) => {
      const row = ordersBody.insertRow();
      row.insertCell().textContent = order.reference;
      row.insertCell().textContent = new Date(order.createdAt).toLocaleString("en-GB");
      row.insertCell().textContent = order.customer;
      row.insertCell().textContent = orderLines(order)
        .map(
          (line) =>
            (line.sku ?? this.product(line.productId)?.sku ?? "Unknown product") +
            (line.size ? ` · ${line.size}` : "")
        )
        .join(", ");
      row.insertCell().append(orderStatusSelect(this, order));
      fillProductValue(row.insertCell(), order);
      fillDeliveryFee(row.insertCell(), order);
      makeRowOpenDetails(row, order);
    });
    if (showOrders && !orders.length) {
      emptyRow(
        ordersBody,
        7,
        this.backOfficeOrdersState === "loading"
          ? "Loading orders..."
          : this.backOfficeOrdersState === "error"
            ? "Could not load orders."
            : "No orders found."
      );
    }
    document.querySelector("#load-more-back-office-orders").hidden =
      !showOrders || this.nextBackOfficeOrdersOffset == null;

    const productsBody = document.querySelector("#back-office-products-body");
    productsBody.replaceChildren();
    const products = showProducts
      ? this.products
          .filter((product) => matches(product.sku, product.id, product.name))
          .sort((a, b) => new Date(b.createdAt ?? 0) - new Date(a.createdAt ?? 0))
      : [];
    products.forEach((product) => {
      const row = productsBody.insertRow();
      row.insertCell().textContent = product.sku;
      row.insertCell().textContent = product.name;
      row.insertCell().textContent = product.stock;
      // Deleted first; then hidden from the app by Mooda (admin site), with the reason.
      const status = row.insertCell();
      status.textContent = product.deletedAt
        ? "Deleted"
        : product.hiddenByMooda
          ? "Hidden by Mooda"
          : "Active";
      if (!product.deletedAt && product.hiddenByMooda) {
        status.title = product.hiddenByMooda.reason;
        status.className = "stock-low";
      }
      const actionCell = row.insertCell();
      if (product.deletedAt && this.can("productDelete")) {
        const restoreButton = document.createElement("button");
        restoreButton.type = "button";
        restoreButton.className = "table-action";
        restoreButton.textContent = "Restore";
        restoreButton.addEventListener("click", () => this.restoreProduct(product));
        const foreverButton = document.createElement("button");
        foreverButton.type = "button";
        foreverButton.className = "table-action";
        foreverButton.textContent = "Delete forever";
        foreverButton.addEventListener("click", () => this.deleteProductForever(product));
        actionCell.append(restoreButton, foreverButton);
      }
    });
    if (showProducts && !products.length) emptyRow(productsBody, 5, "No products found.");

    // Coupons that are deleted, or whose last day has passed; the store's own and Mooda's.
    const couponsBody = document.querySelector("#back-office-coupons-body");
    couponsBody.replaceChildren();
    const archivedCoupons = showCoupons
      ? [
          ...this.archivedCoupons.map((coupon) => ({ ...coupon, fromMooda: false })),
          ...this.archivedMoodaCoupons.map((coupon) => ({ ...coupon, fromMooda: true }))
        ].filter((coupon) => matches(coupon.code))
      : [];
    archivedCoupons.forEach((coupon) => {
      const row = couponsBody.insertRow();
      row.insertCell().textContent = coupon.code;
      row.insertCell().textContent = coupon.fromMooda ? "Mooda" : "Your store";
      row.insertCell().textContent = couponDiscountText(coupon);
      row.insertCell().textContent = rulesText(coupon);
      row.insertCell().textContent = coupon.fromMooda
        ? (whoPays[coupon.storeSharePercent] ?? "—")
        : "Your store";
      row.insertCell().textContent = coupon.deleted ? "Deleted" : "Ended";
      row.insertCell().textContent = usesText(coupon);
    });
    if (showCoupons && !archivedCoupons.length) {
      emptyRow(
        couponsBody,
        7,
        this.couponsState === "loading"
          ? "Loading coupons..."
          : this.couponsState === "error"
            ? "Could not load coupons."
            : "No deleted or ended coupons found."
      );
    }

    // Ended flash sales: moved here from Discounts, or ended over 30 days ago.
    const flashBody = document.querySelector("#back-office-flash-body");
    flashBody.replaceChildren();
    const flashSales = showFlash
      ? (this.backOfficeFlashSales ?? []).filter((sale) => matches(sale.productName, sale.sku))
      : [];
    flashSales.forEach((sale) => fillFlashSaleCells(flashBody.insertRow(), sale));
    if (showFlash && !flashSales.length) {
      emptyRow(
        flashBody,
        5,
        this.backOfficeFlashState === "error"
          ? "Could not load flash sales."
          : this.backOfficeFlashSales
            ? "No ended flash sales found."
            : "Loading flash sales..."
      );
    }
    document.querySelector("#back-office-flash-card").hidden =
      !showFlash || (searching && !flashSales.length);

    document.querySelector("#back-office-orders-card").hidden =
      !showOrders || (searching && !orders.length && this.backOfficeOrdersState !== "loading");
    document.querySelector("#back-office-products-card").hidden =
      !showProducts || (searching && !products.length);
    document.querySelector("#back-office-coupons-card").hidden =
      !showCoupons || (searching && !archivedCoupons.length);
    document.querySelector("#back-office-intro").hidden = searching || Boolean(this.backOfficeView);
    document.querySelector("#back-office-no-results").hidden =
      !searching ||
      Boolean(orders.length + products.length + archivedCoupons.length + flashSales.length) ||
      this.backOfficeOrdersState === "loading";
    document.querySelectorAll("[data-back-office-view]").forEach((button) => {
      const active = !searching && button.dataset.backOfficeView === this.backOfficeView;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  }
};

export function bindBackOffice(portal) {
  const search = document.querySelector("#back-office-search");
  const filter = document.querySelector("#back-office-search-filter");

  document.querySelector('[data-page="back-office"]').addEventListener("click", () => {
    portal.backOfficeView = null;
    search.value = "";
    filter.value = "all";
    portal.renderBackOffice();
  });

  let searchTimer = null;
  search.addEventListener("input", () => {
    if (search.value.trim()) portal.backOfficeView = null;
    portal.renderBackOffice();
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      portal.loadBackOfficeOrders();
      portal.loadBackOfficeFlashSales();
    }, 300);
  });
  filter.addEventListener("change", () => {
    portal.renderBackOffice();
    portal.loadBackOfficeOrders();
    portal.loadBackOfficeFlashSales();
  });

  document.querySelectorAll("[data-back-office-view]").forEach((button) => {
    button.addEventListener("click", () => {
      portal.backOfficeView = button.dataset.backOfficeView;
      search.value = "";
      filter.value = "all";
      portal.renderBackOffice();
      portal.loadBackOfficeOrders();
      portal.loadBackOfficeFlashSales();
    });
  });

  document.querySelector("#load-more-back-office-orders").addEventListener("click", () => {
    portal.loadBackOfficeOrders({ append: true });
  });
}
import { sellerApi } from "../api.js";
import { couponDiscountText, rulesText, usesText, whoPays } from "./coupons.js";
import {
  appendNew,
  emptyRow,
  fillProductValue,
  formatIqd,
  orderLines,
  orderStatusSelect
} from "./helpers.js";
import { makeRowOpenDetails } from "./order-details.js";
export const backOfficeMethods = {
  backOfficeQuery() {
    return document.querySelector("#back-office-search").value.trim();
  },

  backOfficeShows(kind) {
    // Receipts only for the roles that see settlements.
    if (kind === "receipts" && !this.can("viewSettlements")) return false;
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

  // All receipts (older than 24 hours too), newest first, searched by the API, 40 at a time.
  async loadBackOfficeReceipts({ append = false } = {}) {
    if (!this.backOfficeShows("receipts")) return;

    const offset = append ? this.nextBackOfficeReceiptsOffset : 0;
    if (offset == null) return;
    const params = new URLSearchParams({ offset: String(offset), search: this.backOfficeQuery() });

    const requestId = (this.backOfficeReceiptsRequestId ?? 0) + 1;
    this.backOfficeReceiptsRequestId = requestId;
    this.backOfficeReceiptsState = "loading";
    if (!append) {
      this.backOfficeReceipts = [];
      this.nextBackOfficeReceiptsOffset = null;
    }
    this.renderBackOffice();

    try {
      const page = await sellerApi.request(`/api/store/receipts?${params}`);
      if (requestId !== this.backOfficeReceiptsRequestId) return;
      if (!Array.isArray(page?.items)) throw new Error("Invalid receipts response.");
      this.backOfficeReceipts = append
        ? appendNew(this.backOfficeReceipts, page.items, "reference")
        : page.items;
      this.nextBackOfficeReceiptsOffset = page.nextOffset;
      this.backOfficeReceiptsState = "ready";
    } catch {
      if (requestId !== this.backOfficeReceiptsRequestId) return;
      this.backOfficeReceiptsState = "error";
    }
    this.renderBackOffice();
  },

  renderBackOffice() {
    const query = this.backOfficeQuery().toLowerCase();
    const searching = query.length > 0;
    const showOrders = this.backOfficeShows("orders");
    const showProducts = this.backOfficeShows("products");
    const showCoupons = this.backOfficeShows("coupons");
    const showReceipts = this.backOfficeShows("receipts");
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
      row.insertCell().textContent = formatIqd(order.deliveryFeeIqd);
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
      row.insertCell().textContent = product.deletedAt ? "Deleted" : "Active";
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

    const receiptsBody = document.querySelector("#back-office-receipts-body");
    receiptsBody.replaceChildren();
    const receipts = showReceipts ? this.backOfficeReceipts : [];
    receipts.forEach((receipt) => {
      const row = receiptsBody.insertRow();
      row.insertCell().textContent = receipt.reference;
      row.insertCell().textContent = receipt.orderRef;
      row.insertCell().textContent = receipt.order?.customer ?? "";
      row.insertCell().textContent = formatIqd(receipt.amountIqd);
      row.insertCell().textContent = new Date(receipt.confirmedAt).toLocaleString("en-GB");
      row.insertCell().textContent = receipt.recordedByEmail ?? "";

      const actions = row.insertCell();
      const viewButton = document.createElement("button");
      viewButton.type = "button";
      viewButton.className = "table-action";
      viewButton.textContent = "View receipt";
      // Opens on this page; "Back to back office" returns to the list.
      viewButton.addEventListener("click", () => {
        this.receiptView.show(
          receipt,
          receipt.order,
          document.querySelector('[data-view="back-office"]')
        );
        window.scrollTo(0, 0);
      });
      actions.append(viewButton);
      if (this.can("receiptDelete")) {
        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "table-action";
        deleteButton.textContent = "Delete";
        deleteButton.setAttribute("aria-label", `Delete receipt ${receipt.reference}`);
        deleteButton.addEventListener("click", () => this.deleteReceipt(receipt, deleteButton));
        actions.append(" ", deleteButton);
      }
    });
    if (showReceipts && !receipts.length) {
      emptyRow(
        receiptsBody,
        7,
        this.backOfficeReceiptsState === "loading"
          ? "Loading receipts..."
          : this.backOfficeReceiptsState === "error"
            ? "Could not load receipts."
            : "No receipts found."
      );
    }
    document.querySelector("#load-more-back-office-receipts").hidden =
      !showReceipts || this.nextBackOfficeReceiptsOffset == null;

    document.querySelector("#back-office-orders-card").hidden =
      !showOrders || (searching && !orders.length && this.backOfficeOrdersState !== "loading");
    document.querySelector("#back-office-products-card").hidden =
      !showProducts || (searching && !products.length);
    document.querySelector("#back-office-coupons-card").hidden =
      !showCoupons || (searching && !archivedCoupons.length);
    document.querySelector("#back-office-receipts-card").hidden =
      !showReceipts ||
      (searching && !receipts.length && this.backOfficeReceiptsState !== "loading");
    document.querySelector("#back-office-intro").hidden = searching || Boolean(this.backOfficeView);
    document.querySelector("#back-office-no-results").hidden =
      !searching ||
      Boolean(orders.length + products.length + archivedCoupons.length + receipts.length) ||
      this.backOfficeOrdersState === "loading" ||
      this.backOfficeReceiptsState === "loading";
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

  // Receipts are only for the roles that see settlements.
  if (!portal.can("viewSettlements")) {
    filter.querySelector('option[value="receipts"]').remove();
    document.querySelector('[data-back-office-view="receipts"]').remove();
  }

  document.querySelector('[data-page="back-office"]').addEventListener("click", () => {
    // A receipt left open on Back office closes when the page is opened again.
    if (portal.receiptView.section.dataset.view === "back-office") portal.receiptView.hide();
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
      portal.loadBackOfficeReceipts();
    }, 300);
  });
  filter.addEventListener("change", () => {
    portal.renderBackOffice();
    portal.loadBackOfficeOrders();
    portal.loadBackOfficeReceipts();
  });

  document.querySelectorAll("[data-back-office-view]").forEach((button) => {
    button.addEventListener("click", () => {
      portal.backOfficeView = button.dataset.backOfficeView;
      search.value = "";
      filter.value = "all";
      portal.renderBackOffice();
      portal.loadBackOfficeOrders();
      portal.loadBackOfficeReceipts();
    });
  });

  document.querySelector("#load-more-back-office-receipts").addEventListener("click", () => {
    portal.loadBackOfficeReceipts({ append: true });
  });

  document.querySelector("#load-more-back-office-orders").addEventListener("click", () => {
    portal.loadBackOfficeOrders({ append: true });
  });
}
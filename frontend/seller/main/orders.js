import { sellerApi } from "../api.js";
import {
  appendNew,
  emptyRow,
  fillDeliveryFee,
  fillProductValue,
  formatIqd,
  orderItemText,
  orderStatusSelect,
  showMessage,
  sizes,
  shownName,
  statusOptions
} from "./helpers.js";
import { makeRowOpenDetails } from "./order-details.js";
import { printSlips } from "./order-slips.js";

export const orderMethods = {
  // Orders from the last 24 hours (or of every date), 40 at a time, filtered by the API.
  // The orders list's address with the chosen filters, from `offset`.
  ordersQuery(offset) {
    const period = document.querySelector("#orders-period-filter").value || "recent";
    const params = new URLSearchParams({ offset: String(offset), period });
    const status = document.querySelector("#orders-status-filter").value;
    const productId = document.querySelector("#orders-product-filter").value;
    if (status) params.set("status", status);
    if (productId) params.set("productId", productId);
    return `/api/store/orders?${params}`;
  },

  async loadOrders({ append = false } = {}) {
    const offset = append ? this.nextOrdersOffset : 0;
    if (offset == null) return;

    const requestId = (this.ordersRequestId ?? 0) + 1;
    this.ordersRequestId = requestId;
    this.ordersLoading = true;
    this.ordersLoadError = "";

    if (!append) {
      this.loadExchanges();
      this.orders = [];
      this.nextOrdersOffset = null;
      const body = document.querySelector("#orders-body");
      body.replaceChildren();
      emptyRow(body, 7, "Loading orders...");
      document.querySelector("#load-more-orders").hidden = true;
    }
    showMessage("#orders-list-message", append ? "Loading next 40 orders..." : "Loading orders...");

    try {
      const page = await sellerApi.request(this.ordersQuery(offset));
      if (requestId !== this.ordersRequestId) return;
      if (
        !Array.isArray(page?.items) ||
        (page.nextOffset !== null && !Number.isInteger(page.nextOffset))
      ) {
        throw new Error("Invalid orders response.");
      }

      this.orders = append ? appendNew(this.orders, page.items, "reference") : page.items;
      this.nextOrdersOffset = page.nextOffset;
      this.ordersLoading = false;
      showMessage("#orders-list-message", "");
      this.renderOrderFilterOptions();
      this.renderOrders();
    } catch (error) {
      if (requestId !== this.ordersRequestId) return;
      this.ordersLoading = false;
      this.ordersLoadError = error.message || "Could not load orders.";
      showMessage("#orders-list-message", this.ordersLoadError, true);
      if (!append) {
        const body = document.querySelector("#orders-body");
        body.replaceChildren();
        emptyRow(body, 7, this.ordersLoadError);
      }
    }
  },

  // The page asks every 30 seconds (app.js): orders placed meanwhile, in the Mooda app or by
  // another account, appear at the top, and orders a customer cancelled show their new status.
  async checkNewOrders() {
    if (this.ordersLoading || document.hidden) return;
    // Only while Orders or Overview is on screen: nothing to show it on elsewhere.
    const showing = ["orders", "overview"].some(
      (page) => !document.querySelector(`[data-view="${page}"]`).hidden
    );
    if (!showing) return;
    const requestId = this.ordersRequestId;
    this.loadExchanges();
    try {
      const page = await sellerApi.request(this.ordersQuery(0), { background: true });
      // A filter changed or the list reloaded meanwhile: that answer is newer.
      if (requestId !== this.ordersRequestId || !Array.isArray(page?.items)) return;

      const latest = new Map(page.items.map((order) => [order.reference, order]));
      const known = new Set(this.orders.map((order) => order.reference));
      const arrived = page.items.filter((order) => !known.has(order.reference));
      const updated = this.orders.map((order) => latest.get(order.reference) ?? order);
      const changed = updated.some((order, index) => order !== this.orders[index]);
      if (!arrived.length && !changed) return;

      this.orders = [...arrived, ...updated];
      this.renderOrders();
      if (arrived.length) {
        showMessage(
          "#orders-list-message",
          arrived.length === 1 ? "1 new order arrived." : `${arrived.length} new orders arrived.`
        );
        // Their pieces left stock, and "Orders today" changed.
        this.loadOverview({ background: true });
      }
    } catch {
      // No answer this time (offline, for example): the next check tries again.
    }
  },

  renderOrderFilterOptions() {
    const select = document.querySelector("#orders-product-filter");
    const selectedProduct = select.value;
    select.replaceChildren(new Option("All products", ""));
    this.products.forEach((product) => select.add(new Option(product.name, product.id)));
    select.value = this.products.some((product) => product.id === selectedProduct)
      ? selectedProduct
      : "";
  },

  renderOrders() {
    document.querySelector("#show-order-form").hidden = !this.can("orderWrite");
    if (!this.can("orderWrite")) document.querySelector("#order-form").hidden = true;

    const body = document.querySelector("#orders-body");
    body.replaceChildren();

    // Ticked orders, for printing their slips; only the orders shown can stay ticked.
    this.selectedOrders = new Set(
      this.orders
        .map((order) => order.reference)
        .filter((reference) => this.selectedOrders?.has(reference))
    );

    this.orders.forEach((order) => {
      const row = body.insertRow();
      const tick = document.createElement("input");
      tick.type = "checkbox";
      tick.checked = this.selectedOrders.has(order.reference);
      tick.setAttribute("aria-label", `Select order ${order.reference} for printing`);
      tick.addEventListener("change", () => {
        if (tick.checked) this.selectedOrders.add(order.reference);
        else this.selectedOrders.delete(order.reference);
        this.renderPrintSelection();
      });
      const tickCell = row.insertCell();
      tickCell.className = "select-cell";
      tickCell.append(tick);
      row.insertCell().textContent = order.reference;
      row.insertCell().textContent = order.customer;
      row.insertCell().textContent = orderItemText(this, order);
      row.insertCell().append(orderStatusSelect(this, order));
      fillProductValue(row.insertCell(), order);
      fillDeliveryFee(row.insertCell(), order);
      makeRowOpenDetails(row, order);
    });

    if (!this.orders.length) {
      emptyRow(
        body,
        7,
        this.ordersLoading
          ? "Loading orders..."
          : this.ordersLoadError || "No orders match these filters."
      );
    }

    document.querySelector("#load-more-orders").hidden =
      this.ordersLoading || this.nextOrdersOffset == null;
    this.renderPrintSelection();
  },

  // "Print slips (3)" and the select-all box follow the ticked orders.
  renderPrintSelection() {
    const count = this.selectedOrders?.size ?? 0;
    const button = document.querySelector("#print-selected-orders");
    button.disabled = count === 0;
    button.textContent = count ? `Print slips (${count})` : "Print slips";
    // Changing the status of the ticked orders together (Owner, Admin and Seller).
    document.querySelector("#bulk-status-group").hidden = !this.can("orderWrite");
    const apply = document.querySelector("#apply-bulk-status");
    apply.disabled = count === 0 || this.bulkStatusRunning === true;
    apply.textContent = count ? `Change status (${count})` : "Change status";
    const all = document.querySelector("#select-all-orders");
    all.checked = count > 0 && count === this.orders.length;
    all.indeterminate = count > 0 && count < this.orders.length;
  },

  printSelectedOrders() {
    const chosen = this.orders.filter((order) => this.selectedOrders?.has(order.reference));
    const printed = printSlips(chosen);
    const skipped = chosen.length - printed;
    showMessage(
      "#orders-list-message",
      skipped
        ? `Cancelled orders have no slip: ${skipped === 1 ? "1 was" : `${skipped} were`} left out.`
        : "",
      skipped > 0 && printed === 0
    );
  },

  // Sets every ticked order to the chosen status, one after another, then reloads the list
  // once. Cancelled orders stay cancelled (reopening one takes stock again: do that one by
  // one). The customers get the same notification as for a single change.
  async applyBulkStatus() {
    const nextStatus = document.querySelector("#bulk-status").value;
    if (!this.can("orderWrite") || !statusOptions.includes(nextStatus)) {
      return showMessage("#orders-list-message", "Choose the new status first.", true);
    }
    const chosen = this.orders.filter((order) => this.selectedOrders?.has(order.reference));
    const toChange = chosen.filter(
      (order) => order.status !== nextStatus && order.status !== "Cancelled"
    );
    const leftOut = chosen.length - toChange.length;
    if (!toChange.length) {
      return showMessage(
        "#orders-list-message",
        `The ticked orders are already ${nextStatus} or cancelled: nothing to change.`,
        true
      );
    }
    const question =
      toChange.length === 1
        ? `Change order ${toChange[0].reference} to "${nextStatus}"?`
        : `Change ${toChange.length} orders to "${nextStatus}"?`;
    if (!window.confirm(`${question} Their customers are notified.`)) return;

    this.bulkStatusRunning = true;
    this.renderPrintSelection();
    const failed = [];
    for (const [index, order] of toChange.entries()) {
      showMessage("#orders-list-message", `Changing ${index + 1} of ${toChange.length}...`);
      try {
        await sellerApi.request(
          `/api/store/orders/${encodeURIComponent(order.reference)}/status`,
          { method: "PATCH", body: { status: nextStatus } }
        );
        this.selectedOrders.delete(order.reference);
      } catch (error) {
        failed.push(`${order.reference} (${error.message || "not changed"})`);
      }
    }
    this.bulkStatusRunning = false;

    await this.loadOrders();
    this.loadBackOfficeOrders();
    this.loadOverview({ background: true });
    const changed = toChange.length - failed.length;
    const parts = [
      changed === 1 ? `1 order is now ${nextStatus}.` : `${changed} orders are now ${nextStatus}.`
    ];
    if (leftOut) parts.push(`${leftOut} already ${nextStatus} or cancelled, left as they were.`);
    if (failed.length) parts.push(`Not changed: ${failed.join(", ")}.`);
    showMessage("#orders-list-message", parts.join(" "), failed.length > 0);
  },

  renderOrderChoices() {
    const productSelect = document.querySelector("#order-product");
    const previousProduct = productSelect.value;
    const available = this.products.filter((product) => !product.deletedAt && product.stock > 0);
    productSelect.replaceChildren(new Option("Choose a product", ""));
    available.forEach((product) => {
      productSelect.add(new Option(`${product.name} (${product.stock} in stock)`, product.id));
    });
    productSelect.value = available.some((product) => product.id === previousProduct)
      ? previousProduct
      : "";
    this.renderOrderSizes();
    this.renderOrderPricePreview();
  },

  // A product with colours: choose one, then a size of that colour (a product with sizes);
  // colours and sizes with none left can't be chosen.
  renderOrderSizes() {
    const product = this.product(document.querySelector("#order-product").value);
    const colorField = document.querySelector("#order-color-field");
    const colorSelect = document.querySelector("#order-color");
    const previousColor = colorSelect.value;
    colorField.hidden = !product?.colorStock;
    colorSelect.required = Boolean(product?.colorStock);
    colorSelect.replaceChildren(new Option("Choose a colour", ""));
    for (const entry of product?.colorStock ?? []) {
      const option = new Option(`${entry.color} (${entry.stock} left)`, entry.color);
      option.disabled = entry.stock < 1;
      colorSelect.add(option);
    }
    const chosenColor = product?.colorStock?.find(
      (entry) => entry.color === previousColor && entry.stock > 0
    );
    colorSelect.value = chosenColor ? previousColor : "";

    const field = document.querySelector("#order-size-field");
    const select = document.querySelector("#order-size");
    const previousSize = select.value;
    field.hidden = !product?.sizeStock;
    select.required = Boolean(product?.sizeStock);
    select.replaceChildren(new Option("Choose a size", ""));
    if (!product?.sizeStock) return;

    // The chosen colour's sizes; every colour's together until one is chosen.
    const sizeStock = chosenColor?.sizeStock ?? product.sizeStock;
    for (const size of sizes) {
      const option = new Option(`${size} (${sizeStock[size]} left)`, size);
      option.disabled = sizeStock[size] < 1;
      select.add(option);
    }
    select.value = sizeStock[previousSize] > 0 ? previousSize : "";
  },

  // The governorates in the New order form (from the delivery fees, settlements.js).
  renderOrderGovernorates() {
    const select = document.querySelector("#order-governorate");
    const previous = select.value;
    select.replaceChildren(new Option("Choose a governorate", ""));
    for (const governorate of this.deliveryFees?.governorates ?? []) {
      select.add(new Option(shownName(governorate.name), governorate.id));
    }
    select.value = previous;
  },

  renderOrderPricePreview() {
    const preview = document.querySelector("#order-price-preview");
    const governorateId = document.querySelector("#order-governorate").value;
    const fee = this.deliveryFeeFor(governorateId);
    if (!Number.isInteger(fee) || fee < 0) {
      preview.textContent =
        "Delivery fee unavailable: Mooda hasn't set this store's delivery fee yet. Contact Mooda.";
      return;
    }
    if (!governorateId) {
      preview.textContent = "Choose the governorate to see its delivery fee.";
      return;
    }

    const product = this.product(document.querySelector("#order-product").value);
    const quantity = Number(document.querySelector("#order-quantity").value);
    preview.textContent =
      product && quantity > 0
        ? `Product value: ${formatIqd(product.priceIqd * quantity)} · Delivery fee (separate): ${formatIqd(fee)}`
        : `Current delivery fee for a new order: ${formatIqd(fee)} (shown separately).`;
  },

  async changeOrderStatus(order, nextStatus) {
    if (!this.can("orderWrite") || !statusOptions.includes(nextStatus)) return;

    try {
      await sellerApi.request(`/api/store/orders/${encodeURIComponent(order.reference)}/status`, {
        method: "PATCH",
        body: { status: nextStatus }
      });
      // Cancelling or reopening changes stock, so reload products too.
      await this.loadProducts();
      await this.loadOrders();
      await this.loadBackOfficeOrders();
      this.renderOrderChoices();
    } catch (error) {
      window.alert(error.message || "Could not change order status.");
      this.renderOrders();
      this.renderBackOffice();
    }
  },

  async createOrder(form) {
    if (!this.can("orderWrite")) return;

    const data = new FormData(form);
    const customer = String(data.get("customer")).trim();
    const phone = String(data.get("phone")).trim();
    const address = String(data.get("address")).trim();
    const governorateId = String(data.get("governorateId") ?? "");
    const product = this.product(String(data.get("productId")));
    const quantity = Number(data.get("quantity"));
    const size = product?.sizeStock ? String(data.get("size") ?? "") : null;
    const color = product?.colorStock ? String(data.get("color") ?? "") : null;
    if (!customer || !phone || !address || !governorateId) {
      return showMessage("#order-message", "Complete every order field.", true);
    }
    if (product?.colorStock && !color) {
      return showMessage("#order-message", "Choose a colour.", true);
    }
    if (product?.sizeStock && !size) {
      return showMessage("#order-message", "Choose a size.", true);
    }
    // What is left of the chosen colour (and size), or of the product.
    const stockOf = color ? product.colorStock.find((entry) => entry.color === color) : product;
    const available = size ? stockOf?.sizeStock?.[size] : stockOf?.stock;
    if (
      !product ||
      product.deletedAt ||
      !Number.isInteger(quantity) ||
      quantity < 1 ||
      quantity > available
    ) {
      return showMessage(
        "#order-message",
        "Choose a product and a quantity within its available stock.",
        true
      );
    }

    const saveButton = form.querySelector('button[type="submit"]');
    saveButton.disabled = true;
    try {
      await sellerApi.request("/api/store/orders", {
        method: "POST",
        body: {
          customer,
          phone,
          address,
          governorateId,
          productId: product.id,
          quantity,
          ...(size ? { size } : {}),
          ...(color ? { color } : {})
        }
      });
      form.reset();
      form.hidden = true;
      showMessage("#order-message", "");
      await this.loadProducts();
      await this.loadOrders();
      this.renderOrderChoices();
    } catch (error) {
      showMessage("#order-message", error.message || "Could not save order.", true);
    } finally {
      saveButton.disabled = false;
    }
  }
};

export function bindOrders(portal) {
  document.querySelector("#show-order-form").addEventListener("click", () => {
    document.querySelector("#order-form").hidden = false;
    document.querySelector('#order-form [name="customer"]').focus();
  });
  document.querySelector("#cancel-order-form").addEventListener("click", () => {
    document.querySelector("#order-form").hidden = true;
  });
  document.querySelector("#order-form").addEventListener("submit", (event) => {
    event.preventDefault();
    portal.createOrder(event.currentTarget);
  });
  document.querySelector("#order-product").addEventListener("change", () => {
    portal.renderOrderSizes();
    portal.renderOrderPricePreview();
  });
  // Each colour has its own sizes' stock.
  document.querySelector("#order-color").addEventListener("change", () => portal.renderOrderSizes());
  document
    .querySelector("#order-quantity")
    .addEventListener("input", () => portal.renderOrderPricePreview());
  document
    .querySelector("#order-governorate")
    .addEventListener("change", () => portal.renderOrderPricePreview());

  document
    .querySelector("#apply-bulk-status")
    .addEventListener("click", () => portal.applyBulkStatus());

  for (const selector of [
    "#orders-period-filter",
    "#orders-status-filter",
    "#orders-product-filter"
  ]) {
    document.querySelector(selector).addEventListener("change", () => portal.loadOrders());
  }

  document.querySelector("#select-all-orders").addEventListener("change", (event) => {
    portal.selectedOrders = new Set(
      event.currentTarget.checked ? portal.orders.map((order) => order.reference) : []
    );
    portal.renderOrders();
  });
  document
    .querySelector("#print-selected-orders")
    .addEventListener("click", () => portal.printSelectedOrders());

  const loadMoreButton = document.querySelector("#load-more-orders");
  loadMoreButton.addEventListener("click", async () => {
    loadMoreButton.disabled = true;
    try {
      await portal.loadOrders({ append: true });
    } finally {
      loadMoreButton.disabled = false;
    }
  });
}

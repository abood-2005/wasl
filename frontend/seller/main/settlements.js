import { sellerApi } from "../api.js";
import {
  appendNew,
  clockAllowance,
  dayInMilliseconds,
  emptyRow,
  fillProductValue,
  formatIqd,
  inLast24Hours,
  localDate,
  orderItemText,
  settlementStatuses,
  showMessage
} from "./helpers.js";

export const settlementMethods = {
  // Orders a receipt can be recorded for, 40 at a time.
  async loadSettlementOrders({ append = false } = {}) {
    const offset = append ? this.nextSettlementOrdersOffset : 0;
    if (offset == null) return;

    // Opening the page again with the same search keeps the list on screen and
    // redraws only if the first page changed. A new search starts afresh.
    let refreshing = false;
    if (!append) {
      const search = document.querySelector("#settlement-order-search").value.trim();
      refreshing =
        this.settlementOrdersState === "ready" && search === this.activeSettlementOrderSearch;
      this.activeSettlementOrderSearch = search;
    }
    const params = new URLSearchParams({
      offset: String(offset),
      search: this.activeSettlementOrderSearch ?? ""
    });

    const requestId = (this.settlementOrderRequestId ?? 0) + 1;
    this.settlementOrderRequestId = requestId;
    if (!append && !refreshing) {
      this.settlementOrdersState = "loading";
      this.settlementOrders = [];
      this.nextSettlementOrdersOffset = null;
      this.settlementOrdersSnapshot = null;
      this.renderSettlements();
      document.querySelector("#load-more-settlement-orders").hidden = true;
    }
    if (!refreshing) showMessage("#settlement-order-message", "Loading eligible orders...");

    try {
      const page = await sellerApi.request(`/api/store/settlement-orders?${params}`);
      if (requestId !== this.settlementOrderRequestId) return;
      if (
        !Array.isArray(page?.items) ||
        !(page.nextOffset === null || Number.isInteger(page.nextOffset))
      ) {
        throw new Error("Invalid settlement orders response.");
      }

      if (!append) {
        const snapshot = JSON.stringify(page);
        if (refreshing && snapshot === this.settlementOrdersSnapshot) {
          if (this.settlementOrders.length) showMessage("#settlement-order-message", "");
          return;
        }
        this.settlementOrdersSnapshot = snapshot;
      }
      this.settlementOrders = append
        ? appendNew(this.settlementOrders, page.items, "reference")
        : page.items;
      this.nextSettlementOrdersOffset = page.nextOffset;
      this.settlementOrdersState = "ready";
      this.renderSettlements();
      document.querySelector("#load-more-settlement-orders").hidden =
        this.nextSettlementOrdersOffset == null;
      showMessage(
        "#settlement-order-message",
        this.settlementOrders.length ? "" : "No eligible orders found."
      );
    } catch (error) {
      if (requestId !== this.settlementOrderRequestId) return;
      // A failed refresh keeps the list already shown, with the error above it.
      if (!append && !refreshing) {
        this.settlementOrdersState = "error";
        this.renderSettlements();
      }
      showMessage(
        "#settlement-order-message",
        error.message || "Could not load eligible orders.",
        true
      );
    }
  },

  // Every receipt confirmed between start and end, following the API's pages.
  async fetchReceipts(start, end) {
    const receipts = [];
    let offset = 0;
    while (true) {
      const params = new URLSearchParams({
        offset: String(offset),
        start: start.toISOString(),
        end: end.toISOString()
      });
      const page = await sellerApi.request(`/api/store/receipts?${params}`);
      if (!Array.isArray(page?.items)) throw new Error("Invalid receipts response.");
      receipts.push(...page.items);

      if (page.nextOffset === null) return receipts;
      if (
        !Number.isInteger(page.nextOffset) ||
        page.nextOffset <= offset ||
        page.items.length === 0
      ) {
        throw new Error("Invalid receipts pagination.");
      }
      offset = page.nextOffset;
    }
  },

  // Only the first load shows "Loading recent receipts...". Later loads keep the
  // list on screen and redraw only when a receipt was added or changed.
  async loadRecentReceipts() {
    if (!this.can("viewSettlements")) return false;

    const now = Date.now();
    const start = new Date(now - dayInMilliseconds);
    const end = new Date(now + clockAllowance);
    const requestId = (this.recentReceiptsRequestId ?? 0) + 1;
    this.recentReceiptsRequestId = requestId;
    const refreshing = this.receiptsState === "ready";
    if (!refreshing) {
      this.receiptsState = "loading";
      this.renderSettlements();
      showMessage("#receipt-message", "Loading recent receipts...");
    }

    try {
      const receipts = await this.fetchReceipts(start, end);
      if (requestId !== this.recentReceiptsRequestId) return false;
      showMessage("#receipt-message", "");
      const snapshot = JSON.stringify(receipts);
      if (refreshing && snapshot === this.receiptsSnapshot) return true;
      this.receiptsSnapshot = snapshot;
      this.receipts = receipts;
      this.receiptsState = "ready";
      this.renderSettlements();
      return true;
    } catch (error) {
      if (requestId !== this.recentReceiptsRequestId) return false;
      // A failed refresh keeps the list already shown, with the error above it.
      if (!refreshing) {
        this.receipts = [];
        this.receiptsState = "error";
        this.renderSettlements();
      }
      showMessage("#receipt-message", error.message || "Could not load recent receipts.", true);
      return false;
    }
  },

  renderSettlements() {
    document.querySelector("#settlement-fee").textContent =
      this.store.deliveryFeeIqd == null ? "Unavailable" : formatIqd(this.store.deliveryFeeIqd);

    // Re-rendered every minute, so receipts drop off once they are 24 hours old.
    const recentReceipts = this.receipts.filter((receipt) => inLast24Hours(receipt.confirmedAt));
    const receiptsReady = this.receiptsState === "ready";
    document.querySelector("#receipt-total").textContent = receiptsReady
      ? formatIqd(recentReceipts.reduce((sum, receipt) => sum + receipt.amountIqd, 0))
      : this.receiptsState === "error"
        ? "Unavailable"
        : "Loading...";

    const ordersBody = document.querySelector("#settlement-orders-body");
    ordersBody.replaceChildren();
    this.settlementOrders.forEach((order) => {
      const row = ordersBody.insertRow();
      row.insertCell().textContent = order.reference;
      row.insertCell().textContent = order.customer;
      row.insertCell().textContent = orderItemText(this, order);
      // A delivered order found by search may have a receipt already.
      row.insertCell().textContent = order.hasReceipt
        ? `${order.status} · has a receipt`
        : order.status;
      fillProductValue(row.insertCell(), order);
      row.insertCell().textContent = formatIqd(order.deliveryFeeIqd);

      const selectButton = document.createElement("button");
      selectButton.type = "button";
      selectButton.className = "table-action";
      selectButton.textContent = "Select";
      selectButton.setAttribute("aria-label", `Select order ${order.reference}`);
      selectButton.addEventListener("click", () => {
        document.querySelector('#receipt-form [name="orderRef"]').value = order.reference;
        document.querySelector('#receipt-form [name="amountIqd"]').focus();
      });
      row.insertCell().append(selectButton);
    });
    if (!this.settlementOrders.length) {
      emptyRow(
        ordersBody,
        7,
        this.settlementOrdersState === "ready"
          ? this.activeSettlementOrderSearch
            ? "No delivered order matches this search."
            : "No delivered orders waiting for a receipt."
          : this.settlementOrdersState === "error"
            ? "Could not load eligible orders."
            : "Loading eligible orders..."
      );
    }

    const receiptsBody = document.querySelector("#receipts-body");
    receiptsBody.replaceChildren();
    if (!receiptsReady) {
      emptyRow(
        receiptsBody,
        8,
        this.receiptsState === "error"
          ? "Could not load recent receipts."
          : "Loading recent receipts..."
      );
      return;
    }

    recentReceipts.forEach((receipt) => {
      const order = receipt.order;
      const row = receiptsBody.insertRow();
      row.insertCell().textContent = receipt.reference;
      row.insertCell().textContent = receipt.orderRef;
      row.insertCell().textContent = receipt.storeName;
      fillProductValue(row.insertCell(), order);
      row.insertCell().textContent = formatIqd(order.deliveryFeeIqd);
      row.insertCell().textContent = formatIqd(receipt.amountIqd);
      row.insertCell().textContent = new Date(receipt.confirmedAt).toLocaleString("en-GB");

      const viewButton = document.createElement("button");
      viewButton.type = "button";
      viewButton.className = "table-action";
      viewButton.textContent = "View receipt";
      viewButton.addEventListener("click", () => this.receiptView.show(receipt, order));
      const actions = row.insertCell();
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
    if (!recentReceipts.length)
      emptyRow(receiptsBody, 8, "No confirmed receipts in the last 24 hours.");
  },

  async recordReceipt(form) {
    if (!this.can("settlementWrite")) return;

    const data = new FormData(form);
    const orderRef = String(data.get("orderRef"));
    const amountIqd = Number(data.get("amountIqd"));
    const order = this.settlementOrders.find((item) => item.reference === orderRef);
    if (
      !order ||
      !settlementStatuses.has(order.status) ||
      !Number.isInteger(amountIqd) ||
      amountIqd < 1
    ) {
      showMessage("#receipt-message", "Choose an eligible order and a valid amount.", true);
      return;
    }

    // The same request ID on a retry, so a receipt is never saved twice.
    const key = `${orderRef}:${amountIqd}`;
    if (this.pendingReceipt?.key !== key) {
      this.pendingReceipt = { key, requestId: crypto.randomUUID() };
    }

    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    showMessage("#receipt-message", "Saving receipt...");
    try {
      const receipt = await sellerApi.request("/api/store/receipts", {
        method: "POST",
        body: { requestId: this.pendingReceipt.requestId, orderRef, amountIqd }
      });
      this.pendingReceipt = null;
      form.reset();
      // The order now has a receipt, so it leaves "Orders ready for settlement".
      this.loadSettlementOrders();
      const refreshed = await this.loadRecentReceipts();
      this.loadOverview();
      showMessage(
        "#receipt-message",
        refreshed
          ? `Receipt ${receipt.reference} saved.`
          : `Receipt ${receipt.reference} saved, but the list could not refresh.`,
        !refreshed
      );
    } catch (error) {
      showMessage(
        "#receipt-message",
        error.message || "Could not save receipt. You can retry.",
        true
      );
    } finally {
      button.disabled = false;
    }
  },

  // Deletes a receipt recorded by mistake (Owners and Admins). Its order waits for a
  // receipt again, and reports and totals leave the receipt out.
  async deleteReceipt(receipt, button) {
    if (!this.can("receiptDelete")) return;
    if (
      !window.confirm(
        `Delete receipt ${receipt.reference} for order ${receipt.orderRef} ` +
          `(${formatIqd(receipt.amountIqd)})? It will no longer count in settlements, ` +
          "reports or totals."
      )
    ) {
      return;
    }

    button.disabled = true;
    try {
      await sellerApi.request(`/api/store/receipts/${encodeURIComponent(receipt.reference)}`, {
        method: "DELETE",
        responseType: "none"
      });
      showMessage("#receipt-message", `Receipt ${receipt.reference} deleted.`);
            this.loadSettlementOrders();
      this.loadOverview();
      this.loadBackOfficeReceipts();
      await this.loadRecentReceipts();
    } catch (error) {
      button.disabled = false;
      showMessage("#receipt-message", error.message || "Could not delete the receipt.", true);
      // Deleting from Back office: the message above is on another page.
      if (this.backOfficeShows("receipts")) {
        window.alert(error.message || "Could not delete the receipt.");
      }
    }
  },

  // The API builds the Excel file from all receipts in the period at once.
  async downloadSettlementReport(kind) {
    const dateValue = document.querySelector("#settlement-report-date").value;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(dateValue)) throw new Error("Choose a valid report date.");

    showMessage("#settlement-report-message", "Preparing the Excel report...");
    const params = new URLSearchParams({ period: kind, date: dateValue });
    const response = await sellerApi.request(`/api/store/reports/settlements?${params}`, {
      responseType: "response"
    });
    // The file is named after the store; filename* keeps Arabic store names.
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const encodedName = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
    const filename = encodedName
      ? decodeURIComponent(encodedName)
      : (/filename="([^"]+)"/.exec(disposition)?.[1] ?? `settlements-${kind}-${dateValue}.xlsx`);
    const count = Number(response.headers.get("X-Settlement-Count") ?? 0);

    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);

    showMessage(
      "#settlement-report-message",
      `Downloaded ${filename} with ${count} settlement${count === 1 ? "" : "s"}.`
    );
  }
};

export function bindSettlements(portal) {
  document.querySelector('[data-page="settlements"]').addEventListener("click", () => {
    if (!portal.can("viewSettlements")) return;
    portal.loadSettlementOrders();
    portal.loadRecentReceipts();
  });

  function searchSettlementOrders() {
    document.querySelector('#receipt-form [name="orderRef"]').value = "";
    portal.loadSettlementOrders();
  }
  document
    .querySelector("#search-settlement-orders")
    .addEventListener("click", searchSettlementOrders);
  document.querySelector("#settlement-order-search").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      searchSettlementOrders();
    }
  });

  const loadMoreButton = document.querySelector("#load-more-settlement-orders");
  loadMoreButton.addEventListener("click", async () => {
    loadMoreButton.disabled = true;
    try {
      await portal.loadSettlementOrders({ append: true });
    } finally {
      loadMoreButton.disabled = false;
    }
  });

  document.querySelector("#receipt-form").addEventListener("submit", (event) => {
    event.preventDefault();
    portal.recordReceipt(event.currentTarget);
  });

  document.querySelector("#settlement-report-date").value = localDate(new Date());
  const reportButtons = [...document.querySelectorAll("[data-settlement-report]")];
  reportButtons.forEach((button) => {
    button.addEventListener("click", async () => {
      if (!portal.can("viewSettlements")) return;
      reportButtons.forEach((item) => {
        item.disabled = true;
      });
      try {
        await portal.downloadSettlementReport(button.dataset.settlementReport);
      } catch (error) {
        showMessage(
          "#settlement-report-message",
          error.message || "Could not create the Excel report.",
          true
        );
      } finally {
        reportButtons.forEach((item) => {
          item.disabled = false;
        });
      }
    });
  });
}

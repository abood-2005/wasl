import { sellerApi } from "../api.js";
import { formatIqd, localDate, shortDate, showMessage, statusCell } from "./helpers.js";

const orderCount = (count) => (count === 1 ? "1 order" : `${count} orders`);

// Why Mooda pays the store for an order: one line per Mooda-paid discount.
function reasonText(reason) {
  if (reason.kind === "coupon") return `Mooda coupon ${reason.code}`;
  if (reason.kind === "invite code") return `Invite code ${reason.code}`;
  if (reason.kind === "invite reward") return `Invite reward ${reason.code}`;
  if (reason.kind === "points") return `Mooda points: ${reason.used} used`;
  return reason.kind;
}

// The orders behind "Delivered orders" and "On their way", newest first.
function fillOwedOrders(orders, limited) {
  const body = document.querySelector("#mooda-owed-body");
  body.replaceChildren();
  for (const order of orders) {
    const row = body.insertRow();
    const reference = row.insertCell();
    reference.className = "discount-figures discount-nowrap";
    reference.textContent = order.reference;
    // Green: delivered, so ready to be paid.
    statusCell(row, order.status, order.status === "Delivered");
    const placed = row.insertCell();
    placed.className = "discount-figures discount-nowrap";
    placed.textContent = shortDate(order.placedAt);
    const why = row.insertCell();
    for (const reason of order.reasons ?? []) {
      const line = document.createElement("div");
      line.dir = "auto";
      line.textContent = reasonText(reason);
      why.append(line);
    }
    const pays = row.insertCell();
    pays.className = "discount-figures discount-amount";
    pays.textContent = formatIqd(order.moodaPaysIqd);
  }
  if (!orders.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = 5;
    cell.textContent = "Mooda owes you nothing right now.";
  }
  document.querySelector("#mooda-owed-limited").hidden = !limited;
}

// Settlements: the store's coupons (coupons.js) and the Excel settlement reports. A report
// lists the orders marked Delivered in the chosen day, week or month; an order whose status
// changes away from Delivered leaves the report by itself.
export const settlementMethods = {
  // What Mooda owes the store for its part of discounts, and Mooda's payments
  // (GET /api/store/mooda-payments). Loaded each time Settlements is opened.
  async loadMoodaPayments() {
    const body = document.querySelector("#mooda-payments-body");
    showMessage("#mooda-payments-message", "");
    try {
      const result = await sellerApi.request("/api/store/mooda-payments");
      if (!Array.isArray(result?.payments)) throw new Error("Invalid payments response.");
      document.querySelector("#mooda-owes-delivered").textContent = formatIqd(result.deliveredIqd);
      document.querySelector("#mooda-owes-delivered-count").textContent = orderCount(
        result.deliveredOrders
      );
      document.querySelector("#mooda-owes-open").textContent = formatIqd(result.openIqd);
      document.querySelector("#mooda-owes-open-count").textContent = orderCount(result.openOrders);
      fillOwedOrders(Array.isArray(result.orders) ? result.orders : [], result.ordersLimited);
      body.replaceChildren();
      for (const payment of result.payments) {
        const row = body.insertRow();
        const paidOn = row.insertCell();
        paidOn.className = "discount-figures discount-nowrap";
        paidOn.textContent = shortDate(payment.paidOn);
        const amount = row.insertCell();
        amount.className = "discount-figures discount-amount";
        amount.textContent = formatIqd(payment.amountIqd);
        // How many orders, and which ones.
        const orders = row.insertCell();
        orders.className = "discount-figures";
        orders.textContent = String(payment.orders);
        if (payment.references?.length) {
          const list = document.createElement("div");
          list.className = "muted mooda-paid-orders";
          list.textContent = payment.references.join(", ");
          orders.append(list);
        }
        const note = row.insertCell();
        note.dir = "auto";
        note.textContent = payment.note || "";
      }
      if (!result.payments.length) {
        const cell = body.insertRow().insertCell();
        cell.colSpan = 4;
        cell.textContent = "No payments from Mooda yet.";
      }
    } catch (error) {
      showMessage(
        "#mooda-payments-message",
        error.message || "Could not load what Mooda owes you.",
        true
      );
    }
  },

  // The delivery fees (GET /api/store/delivery-fees, read only: Mooda sets them in the admin
  // site): a default fee, and a fee for each governorate that costs differently. Every role
  // loads them: the New order form shows the fee of the governorate chosen.
  async loadDeliveryFees() {
    try {
      const fees = await sellerApi.request("/api/store/delivery-fees");
      if (
        !Array.isArray(fees?.governorates) ||
        !fees.byGovernorate ||
        typeof fees.byGovernorate !== "object"
      ) {
        throw new Error("Invalid delivery fees response.");
      }
      this.applyDeliveryFees(fees);
    } catch (error) {
      showMessage(
        "#order-price-preview",
        error.message || "Could not load the delivery fees.",
        true
      );
    }
  },

  applyDeliveryFees(fees) {
    this.deliveryFees = fees;
    this.renderOrderGovernorates();
    this.renderOrderPricePreview();
  },

  // The fee a new order to this governorate pays: its own fee, or the default one.
  deliveryFeeFor(governorateId) {
    const fees = this.deliveryFees;
    if (!Number.isInteger(fees?.defaultFeeIqd)) return null;
    return fees.byGovernorate[governorateId] ?? fees.defaultFeeIqd;
  },

  // The API builds the Excel file from the period's delivered orders at once.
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
      `Downloaded ${filename} with ${count} delivered order${count === 1 ? "" : "s"}.`
    );
  }
};

export function bindSettlements(portal) {
  document.querySelector("#settlement-report-date").value = localDate(new Date());
  document
    .querySelector('[data-page="settlements"]')
    .addEventListener("click", () => portal.loadMoodaPayments());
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

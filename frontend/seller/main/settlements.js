import { sellerApi } from "../api.js";
import { localDate, showMessage } from "./helpers.js";

// Settlements: the store's delivery fees, its coupons (coupons.js) and the Excel settlement
// reports. A report lists the orders marked Delivered in the chosen day, week or month; an
// order whose status changes away from Delivered leaves the report by itself.
export const settlementMethods = {
  // The delivery fees (GET /api/store/delivery-fees): a default fee, and a fee for each
  // governorate that costs differently. Every role loads them: the New order form uses them.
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
        "#delivery-fees-message",
        error.message || "Could not load the delivery fees.",
        true
      );
    }
  },

  applyDeliveryFees(fees) {
    this.deliveryFees = fees;
    this.store.deliveryFeeIqd = fees.defaultFeeIqd;
    this.renderDeliveryFees();
    this.renderOrderGovernorates();
    this.renderOrderPricePreview();
  },

  // The fee a new order to this governorate pays: its own fee, or the default one.
  deliveryFeeFor(governorateId) {
    const fees = this.deliveryFees;
    if (!Number.isInteger(fees?.defaultFeeIqd)) return null;
    return fees.byGovernorate[governorateId] ?? fees.defaultFeeIqd;
  },

  renderDeliveryFees() {
    const form = document.querySelector("#delivery-fees-form");
    const fees = this.deliveryFees;
    const canEdit = this.can("editStore");
    form.elements.namedItem("defaultFeeIqd").value = fees?.defaultFeeIqd ?? "";

    const list = document.querySelector("#governorate-fees");
    list.replaceChildren();
    for (const governorate of fees?.governorates ?? []) {
      const label = document.createElement("label");
      label.textContent = governorate.name.en;
      const input = document.createElement("input");
      input.type = "number";
      input.min = "0";
      input.step = "1";
      input.dataset.governorate = governorate.id;
      input.placeholder = "Default fee";
      input.value = fees.byGovernorate[governorate.id] ?? "";
      label.append(input);
      list.append(label);
    }

    // Owners and Admins change the fees; Accountants see them.
    for (const field of form.elements) field.disabled = !canEdit;
    form.querySelector('button[type="submit"]').hidden = !canEdit;
    document.querySelector("#delivery-fees-read-only").hidden = canEdit;
  },

  async saveDeliveryFees(form) {
    if (!this.can("editStore")) return;

    const invalid = "Delivery fees are whole amounts of 0 IQD or more.";
    const defaultField = form.elements.namedItem("defaultFeeIqd");
    const defaultFeeIqd = Number(defaultField.value);
    if (defaultField.value === "") {
      return showMessage("#delivery-fees-message", "Enter the default delivery fee.", true);
    }
    if (!Number.isInteger(defaultFeeIqd) || defaultFeeIqd < 0) {
      return showMessage("#delivery-fees-message", invalid, true);
    }
    const byGovernorate = {};
    for (const input of form.querySelectorAll("[data-governorate]")) {
      if (input.value === "") continue;
      const fee = Number(input.value);
      if (!Number.isInteger(fee) || fee < 0) {
        return showMessage("#delivery-fees-message", invalid, true);
      }
      byGovernorate[input.dataset.governorate] = fee;
    }

    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    showMessage("#delivery-fees-message", "Saving delivery fees...");
    try {
      const fees = await sellerApi.request("/api/store/delivery-fees", {
        method: "PUT",
        body: { defaultFeeIqd, byGovernorate }
      });
      this.applyDeliveryFees(fees);
      showMessage("#delivery-fees-message", "Delivery fees saved. New orders use them.");
    } catch (error) {
      showMessage(
        "#delivery-fees-message",
        error.message || "Could not save the delivery fees.",
        true
      );
    } finally {
      button.disabled = false;
    }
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
  document.querySelector('[data-page="settlements"]').addEventListener("click", () => {
    if (portal.can("viewSettlements")) portal.loadDeliveryFees();
  });
  document.querySelector("#delivery-fees-form").addEventListener("submit", (event) => {
    event.preventDefault();
    portal.saveDeliveryFees(event.currentTarget);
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

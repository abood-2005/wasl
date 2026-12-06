import { sellerApi } from "../api.js";
import { formatIqd, localDate, showMessage, shownName } from "./helpers.js";

// The id saveFee uses for the default fee.
const DEFAULT_ROW = "default";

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

  // The default fee part; the governorate select list (choosing one with a different fee puts
  // that fee in the box to change); and the governorates whose fee is different, each with
  // "Use default fee". With none different, that list isn't shown.
  renderDeliveryFees() {
    const fees = this.deliveryFees;
    const canEdit = this.can("editStore");
    document.querySelector("#delivery-fees-read-only").hidden = canEdit;
    for (const selector of ["#default-fee-amount", "#fee-amount", "#fee-governorate"]) {
      document.querySelector(selector).disabled = !canEdit || !fees;
    }
    for (const selector of ["#save-default-fee", "#save-fee"]) {
      document.querySelector(selector).hidden = !canEdit;
    }
    document.querySelector("#default-fee-amount").value = fees?.defaultFeeIqd ?? "";

    const select = document.querySelector("#fee-governorate");
    const chosen = select.value;
    select.replaceChildren(new Option("Choose a governorate", ""));
    for (const governorate of fees?.governorates ?? []) {
      select.add(new Option(shownName(governorate.name), governorate.id));
    }
    select.value = chosen;
    this.showChosenFee();

    const list = document.querySelector("#governorate-fee-list");
    list.replaceChildren();
    const different = (fees?.governorates ?? []).filter(
      (governorate) => fees.byGovernorate[governorate.id] != null
    );
    list.hidden = different.length === 0;
    for (const governorate of different) {
      const item = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = shownName(governorate.name);
      const amount = document.createElement("strong");
      amount.textContent = formatIqd(fees.byGovernorate[governorate.id]);
      item.append(name, amount);
      if (canEdit) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "table-action";
        button.textContent = "Use default fee";
        button.setAttribute("aria-label", `Use the default fee for ${shownName(governorate.name)}`);
        button.addEventListener("click", () => this.saveFee(governorate.id, null));
        item.append(button);
      }
      list.append(item);
    }
  },

  // The chosen governorate's different fee in the amount box (empty when it has none).
  showChosenFee() {
    const fees = this.deliveryFees;
    const choice = document.querySelector("#fee-governorate").value;
    const amount = document.querySelector("#fee-amount");
    amount.value = (choice && fees?.byGovernorate[choice]) ?? "";
    amount.placeholder = fees?.defaultFeeIqd != null ? String(fees.defaultFeeIqd) : "";
  },

  // Saves the default fee, a governorate's different fee, or (null) its default fee again.
  async saveFee(id, value) {
    if (!this.can("editStore") || this.savingFee) return;
    const fees = this.deliveryFees;
    if (id !== DEFAULT_ROW && !Number.isInteger(fees?.defaultFeeIqd)) {
      showMessage("#delivery-fees-message", "Set the default fee first.", true);
      return;
    }
    let fee = null;
    if (value !== null) {
      fee = Number(value);
      if (value === "" || !Number.isInteger(fee) || fee < 0) {
        showMessage("#delivery-fees-message", "Enter a whole amount of 0 IQD or more.", true);
        return;
      }
    }
    const byGovernorate = { ...fees.byGovernorate };
    let defaultFeeIqd = fees.defaultFeeIqd;
    if (id === DEFAULT_ROW) defaultFeeIqd = fee;
    else if (fee === null) delete byGovernorate[id];
    else byGovernorate[id] = fee;

    this.savingFee = true;
    showMessage("#delivery-fees-message", "Saving the delivery fee...");
    try {
      const saved = await sellerApi.request("/api/store/delivery-fees", {
        method: "PUT",
        body: { defaultFeeIqd, byGovernorate }
      });
      this.applyDeliveryFees(saved);
      showMessage("#delivery-fees-message", "Delivery fee saved. New orders use it.");
    } catch (error) {
      showMessage(
        "#delivery-fees-message",
        error.message || "Could not save the delivery fee.",
        true
      );
    } finally {
      this.savingFee = false;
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
  const saveDefaultFee = () =>
    portal.saveFee(DEFAULT_ROW, document.querySelector("#default-fee-amount").value);
  document.querySelector("#save-default-fee").addEventListener("click", saveDefaultFee);
  document.querySelector("#default-fee-amount").addEventListener("keydown", (event) => {
    if (event.key === "Enter") saveDefaultFee();
  });

  document.querySelector("#fee-governorate").addEventListener("change", () => {
    showMessage("#delivery-fees-message", "");
    portal.showChosenFee();
  });
  const saveGovernorateFee = () => {
    const governorate = document.querySelector("#fee-governorate").value;
    if (!governorate) {
      showMessage("#delivery-fees-message", "Choose a governorate.", true);
      return;
    }
    portal.saveFee(governorate, document.querySelector("#fee-amount").value);
  };
  document.querySelector("#save-fee").addEventListener("click", saveGovernorateFee);
  document.querySelector("#fee-amount").addEventListener("keydown", (event) => {
    if (event.key === "Enter") saveGovernorateFee();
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

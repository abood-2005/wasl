import { sellerApi } from "../api.js";
import { formatIqd, localDate, showMessage } from "./helpers.js";

// The list's first choice: the fee of every governorate without its own.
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

  // The select list: the default fee first, then each governorate with its fee. Choosing one
  // puts its fee in the amount box to change.
  renderDeliveryFees() {
    const fees = this.deliveryFees;
    const canEdit = this.can("editStore");
    const defaultFee = fees?.defaultFeeIqd ?? null;
    const select = document.querySelector("#fee-governorate");
    const amount = document.querySelector("#fee-amount");
    document.querySelector("#delivery-fees-read-only").hidden = canEdit;
    amount.disabled = !canEdit || !fees;
    document.querySelector("#save-fee").hidden = !canEdit;

    const defaultText = defaultFee == null ? "not set" : formatIqd(defaultFee);
    select.replaceChildren(new Option(`Default fee (all others): ${defaultText}`, DEFAULT_ROW));
    for (const governorate of fees?.governorates ?? []) {
      const own = fees.byGovernorate[governorate.id];
      const text = own == null ? `default (${defaultText})` : formatIqd(own);
      select.add(new Option(`${governorate.name.en}: ${text}`, governorate.id));
    }
    const choice = [...select.options].some((option) => option.value === this.feeChoice)
      ? this.feeChoice
      : DEFAULT_ROW;
    select.value = choice;
    this.showChosenFee();

    const own = (fees?.governorates ?? []).filter(
      (governorate) => fees.byGovernorate[governorate.id] != null
    );
    const ownText = own
      .map((governorate) => `${governorate.name.en} ${formatIqd(fees.byGovernorate[governorate.id])}`)
      .join(", ");
    document.querySelector("#fee-own-list").textContent = own.length
      ? `With their own fee: ${ownText}.`
      : "No governorate has its own fee: every order pays the default fee.";
  },

  // The chosen governorate's fee in the amount box, and what it pays now.
  showChosenFee() {
    const fees = this.deliveryFees;
    const choice = document.querySelector("#fee-governorate").value || DEFAULT_ROW;
    this.feeChoice = choice;
    const defaultFee = fees?.defaultFeeIqd ?? null;
    const own = choice === DEFAULT_ROW ? defaultFee : (fees?.byGovernorate[choice] ?? null);
    const name =
      fees?.governorates.find((governorate) => governorate.id === choice)?.name.en ?? "";

    const amount = document.querySelector("#fee-amount");
    amount.value = own ?? "";
    amount.placeholder = choice !== DEFAULT_ROW && defaultFee != null ? String(defaultFee) : "";
    document.querySelector("#use-default-fee").hidden =
      !this.can("editStore") || choice === DEFAULT_ROW || own == null;
    document.querySelector("#fee-current").textContent =
      choice === DEFAULT_ROW
        ? defaultFee == null
          ? "The default fee isn't set yet: the store can't take orders until it is."
          : `Every governorate without its own fee pays ${formatIqd(defaultFee)}.`
        : own == null
          ? `${name} pays the default fee${defaultFee == null ? "" : ` (${formatIqd(defaultFee)})`}.` +
            " Enter an amount to give it its own fee."
          : `${name} pays its own fee, ${formatIqd(own)}.`;
  },

  // Saves one choice: the default fee, a governorate's own fee, or (null) back to the default.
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
  document.querySelector("#fee-governorate").addEventListener("change", () => {
    showMessage("#delivery-fees-message", "");
    portal.showChosenFee();
  });
  const saveChosenFee = () =>
    portal.saveFee(portal.feeChoice, document.querySelector("#fee-amount").value);
  document.querySelector("#save-fee").addEventListener("click", saveChosenFee);
  document.querySelector("#fee-amount").addEventListener("keydown", (event) => {
    if (event.key === "Enter") saveChosenFee();
  });
  document
    .querySelector("#use-default-fee")
    .addEventListener("click", () => portal.saveFee(portal.feeChoice, null));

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

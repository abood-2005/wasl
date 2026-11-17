import { sellerApi } from "../api.js";
import { emptyRow, formatIqd, localDate, showMessage } from "./helpers.js";

// The list's first row: the fee of every governorate without its own.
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

  // The fees as a list: the default fee first, then each governorate with its fee (its own,
  // or the default). Choosing a row opens its fee to edit in that row.
  renderDeliveryFees() {
    const fees = this.deliveryFees;
    const canEdit = this.can("editStore");
    const defaultFee = fees?.defaultFeeIqd ?? null;
    const body = document.querySelector("#delivery-fees-body");
    body.replaceChildren();
    document.querySelector("#delivery-fees-read-only").hidden = canEdit;
    if (!fees) {
      emptyRow(body, 3, "Loading delivery fees...");
      return;
    }

    const rows = [
      {
        id: DEFAULT_ROW,
        name: "Default fee",
        note: "Every governorate without its own fee",
        fee: defaultFee
      },
      ...fees.governorates.map((governorate) => ({
        id: governorate.id,
        name: governorate.name.en,
        fee: fees.byGovernorate[governorate.id] ?? null
      }))
    ];
    for (const item of rows) {
      const row = body.insertRow();
      const editing = this.editingFee === item.id;
      row.classList.toggle("fee-default-row", item.id === DEFAULT_ROW);
      row.classList.toggle("is-editing", editing);
      row.classList.toggle("is-choosable", canEdit && !editing);

      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = item.name;
      if (item.note) {
        const note = document.createElement("span");
        note.className = "fee-note";
        note.textContent = item.note;
        name.append(note);
      }
      row.append(name);

      const feeCell = row.insertCell();
      const actions = row.insertCell();
      if (editing) {
        this.fillFeeEditor(item, feeCell, actions);
        continue;
      }
      if (item.id === DEFAULT_ROW) {
        feeCell.textContent = defaultFee == null ? "Not set" : formatIqd(defaultFee);
      } else if (item.fee != null) {
        feeCell.textContent = formatIqd(item.fee);
      } else {
        feeCell.textContent = defaultFee == null ? "Default (not set)" : formatIqd(defaultFee);
        const note = document.createElement("span");
        note.className = "fee-note";
        note.textContent = "Default fee";
        feeCell.append(note);
      }
      if (canEdit) {
        const edit = document.createElement("button");
        edit.type = "button";
        edit.className = "table-action";
        edit.textContent = "Edit";
        edit.setAttribute("aria-label", `Edit the delivery fee for ${item.name}`);
        actions.append(edit);
        row.addEventListener("click", () => this.chooseFee(item.id));
      }
    }
  },

  // Opens a row's fee to edit (or closes it with null).
  chooseFee(id) {
    if (!this.can("editStore")) return;
    if (id !== null && id !== DEFAULT_ROW && !Number.isInteger(this.deliveryFees?.defaultFeeIqd)) {
      showMessage("#delivery-fees-message", "Set the default fee first.", true);
      id = DEFAULT_ROW;
    } else {
      showMessage("#delivery-fees-message", "");
    }
    this.editingFee = id;
    this.renderDeliveryFees();
    document.querySelector("#delivery-fees-body input")?.focus();
  },

  // The open row: an amount box, Save, Cancel and (a governorate with its own fee) Use default.
  fillFeeEditor(item, feeCell, actions) {
    const input = document.createElement("input");
    input.type = "number";
    input.min = "0";
    input.step = "1";
    input.required = true;
    input.value = item.fee ?? "";
    input.placeholder = "IQD";
    input.setAttribute("aria-label", `Delivery fee for ${item.name} (IQD)`);
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") this.saveFee(item.id, input.value);
      if (event.key === "Escape") this.chooseFee(null);
    });
    feeCell.append(input);

    const buttons = document.createElement("div");
    buttons.className = "fee-actions";
    const button = (text, onClick, primary = false) => {
      const element = document.createElement("button");
      element.type = "button";
      element.className = primary ? "action-button" : "table-action";
      element.textContent = text;
      element.addEventListener("click", (event) => {
        event.stopPropagation();
        onClick();
      });
      buttons.append(element);
    };
    button("Save", () => this.saveFee(item.id, input.value), true);
    if (item.id !== DEFAULT_ROW && item.fee != null) {
      button("Use default", () => this.saveFee(item.id, null));
    }
    button("Cancel", () => this.chooseFee(null));
    actions.append(buttons);
  },

  // Saves one row: the default fee, a governorate's own fee, or (null) back to the default.
  async saveFee(id, value) {
    if (!this.can("editStore") || this.savingFee) return;
    const fees = this.deliveryFees;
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
      this.editingFee = null;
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

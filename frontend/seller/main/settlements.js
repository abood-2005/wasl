import { sellerApi } from "../api.js";
import { formatIqd, localDate, showMessage } from "./helpers.js";

// Settlements: the store's delivery fee and the Excel settlement reports. A report lists the
// orders marked Delivered in the chosen day, week or month; an order whose status changes
// away from Delivered leaves the report by itself (the API reads the orders as they are now).
export const settlementMethods = {
  renderSettlements() {
    document.querySelector("#settlement-fee").textContent =
      this.store.deliveryFeeIqd == null ? "Unavailable" : formatIqd(this.store.deliveryFeeIqd);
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

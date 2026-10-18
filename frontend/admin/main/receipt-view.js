import { ReceiptExporter } from "./receipt-exporter.js";

export class ReceiptView {
  constructor(panel) {
    this.panel = panel;
        this.subscriptionTable = panel
      .closest('[data-view="subscriptions"]')
      .querySelector(".table-scroll");
    this.receipt = null;
    this.exporter = new ReceiptExporter();

    panel.querySelector("#close-receipt").addEventListener("click", () => {
      this.hide();
    });

    panel.querySelector("#download-receipt-png").addEventListener("click", () => {
      if (this.receipt) {
        this.exporter.downloadPng(this.receipt);
      }
    });

    panel.querySelector("#save-receipt-pdf").addEventListener("click", () => {
      if (this.receipt) {
        this.exporter.savePdf();
      }
    });
  }

    show(receipt) {
    this.receipt = receipt;

    this.panel.querySelector("#receipt-store").textContent =
      receipt.storeName;
    this.panel.querySelector("#receipt-owner").textContent =
      receipt.ownerName;
    this.panel.querySelector("#receipt-amount").textContent =
      `${receipt.amountIqd.toLocaleString("en-US")} IQD`;
    this.panel.querySelector("#receipt-payment-date").textContent =
      receipt.paymentDate;
    this.panel.querySelector("#receipt-next-date").textContent =
      receipt.nextPaymentDate;

    this.subscriptionTable.hidden = true;
    this.panel.hidden = false;
  }

  hide() {
    this.panel.hidden = true;
    this.subscriptionTable.hidden = false;
    this.receipt = null;
  }
}
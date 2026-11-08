import { SellerReceiptExporter } from "./seller-receipt-exporter.js";

// One receipt, shown in place of the page it was opened from: Settlements (its home) or
// Back office. "Back" returns to that page as it was.
export class SellerReceiptView {
  constructor(panel) {
    this.panel = panel;
    this.home = panel.closest('[data-view="settlements"]');
    this.homeNext = panel.nextSibling;
    this.section = this.home;
    this.hiddenElements = [];
    this.backButton = panel.querySelector("#close-seller-receipt");
    this.receipt = null;
    this.order = null;
    this.exporter = new SellerReceiptExporter();

    this.backButton.addEventListener("click", () => this.hide());

    panel.querySelector("#download-seller-receipt-png").addEventListener("click", () => {
      if (this.receipt && this.order) {
        this.exporter.downloadPng(this.receipt, this.order);
      }
    });

    panel.querySelector("#save-seller-receipt-pdf").addEventListener("click", () => {
      if (this.receipt) this.exporter.savePdf();
    });
  }

  // `section` is the page to show it on; Settlements when not given.
  show(receipt, order, section = this.home) {
    this.hide();
    this.receipt = receipt;
    this.order = order;

    this.panel.querySelector("#seller-receipt-reference").textContent = receipt.reference;
    this.panel.querySelector("#seller-receipt-store").textContent = receipt.storeName;
    this.panel.querySelector("#seller-receipt-order").textContent = receipt.orderRef;
    this.panel.querySelector("#seller-receipt-customer").textContent = order.customer;
    this.panel.querySelector("#seller-receipt-product-value").textContent =
      `${order.productValueIqd.toLocaleString("en-US")} IQD`;
    this.panel.querySelector("#seller-receipt-delivery-fee").textContent =
      `${order.deliveryFeeIqd.toLocaleString("en-US")} IQD`;
    this.panel.querySelector("#seller-receipt-amount").textContent =
      `${receipt.amountIqd.toLocaleString("en-US")} IQD`;
    this.panel.querySelector("#seller-receipt-confirmed").textContent = new Date(
      receipt.confirmedAt
    ).toLocaleString("en-GB");

    this.section = section;
    if (section !== this.home) section.append(this.panel);
    this.backButton.textContent =
      section === this.home ? "Back to settlements" : "Back to back office";

    // Only what is showing now is hidden, so "Back" shows the page exactly as it was.
    this.hiddenElements = [...section.children].filter(
      (element) => element !== this.panel && !element.hidden
    );
    this.hiddenElements.forEach((element) => {
      element.hidden = true;
    });
    this.panel.hidden = false;
  }

  hide() {
    if (this.panel.hidden) return;
    this.panel.hidden = true;
    this.hiddenElements.forEach((element) => {
      element.hidden = false;
    });
    this.hiddenElements = [];
    if (this.section !== this.home) {
      this.home.insertBefore(this.panel, this.homeNext);
      this.section = this.home;
    }
    this.receipt = null;
    this.order = null;
  }
}
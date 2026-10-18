import { SellerReceiptExporter } from "./seller-receipt-exporter.js";

export class SellerReceiptView {
  constructor(panel) {
    this.panel = panel;
    this.section = panel.closest('[data-view="settlements"]');
    this.listElements = [...this.section.children].filter(
      (element) => element !== panel
    );
    this.receipt = null;
    this.order = null;
    this.exporter = new SellerReceiptExporter();

    panel.querySelector("#close-seller-receipt").addEventListener(
      "click",
      () => this.hide()
    );

    panel.querySelector("#download-seller-receipt-png").addEventListener(
      "click",
      () => {
        if (this.receipt && this.order) {
          this.exporter.downloadPng(this.receipt, this.order);
        }
      }
    );

    panel.querySelector("#save-seller-receipt-pdf").addEventListener(
      "click",
      () => {
        if (this.receipt) this.exporter.savePdf();
      }
    );
  }

  show(receipt, order) {
    this.receipt = receipt;
    this.order = order;

    this.panel.querySelector("#seller-receipt-reference").textContent =
      receipt.reference;
    this.panel.querySelector("#seller-receipt-store").textContent =
      receipt.storeName;
    this.panel.querySelector("#seller-receipt-order").textContent =
      receipt.orderRef;
    this.panel.querySelector("#seller-receipt-customer").textContent =
      order.customer;
    this.panel.querySelector("#seller-receipt-product-value").textContent =
      `${order.productValueIqd.toLocaleString("en-US")} IQD`;
    this.panel.querySelector("#seller-receipt-delivery-fee").textContent =
      `${order.deliveryFeeIqd.toLocaleString("en-US")} IQD`;
    this.panel.querySelector("#seller-receipt-amount").textContent =
      `${receipt.amountIqd.toLocaleString("en-US")} IQD`;
    this.panel.querySelector("#seller-receipt-confirmed").textContent =
      new Date(receipt.confirmedAt).toLocaleString("en-GB");

    this.listElements.forEach((element) => {
      element.hidden = true;
    });
    this.panel.hidden = false;
  }

  hide() {
    this.panel.hidden = true;
    this.listElements.forEach((element) => {
      element.hidden = false;
    });
    this.receipt = null;
    this.order = null;
  }
}

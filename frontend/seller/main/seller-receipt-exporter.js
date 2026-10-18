export class SellerReceiptExporter {
  downloadPng(receipt, order) {
    const canvas = document.createElement("canvas");
    canvas.width = 1200;
    canvas.height = 1000;

    const context = canvas.getContext("2d");
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);

    context.fillStyle = "#116b52";
    context.fillRect(70, 70, 85, 85);

    context.fillStyle = "#ffffff";
    context.font = "bold 48px Arial";
    context.fillText("W", 91, 130);

    context.fillStyle = "#13252b";
    context.font = "bold 50px Arial";
    context.fillText("Wasl", 180, 132);

    context.font = "bold 30px Arial";
    context.fillText("Confirmed receipt (demo)", 70, 220);

    context.fillStyle = "#f5f7f4";
    context.fillRect(70, 260, 1060, 650);

    const rows = [
      ["Settlement ref", receipt.reference],
      ["Store", receipt.storeName],
      ["Order", receipt.orderRef],
      ["Customer", order.customer],
      ["Product value", `${order.productValueIqd.toLocaleString("en-US")} IQD`],
      ["Delivery fee", `${order.deliveryFeeIqd.toLocaleString("en-US")} IQD`],
      ["Amount received", `${receipt.amountIqd.toLocaleString("en-US")} IQD`],
      ["Confirmed", new Date(receipt.confirmedAt).toLocaleString("en-GB")]
    ];

    rows.forEach(([label, value], index) => {
      const y = 310 + index * 75;

      context.fillStyle = "#53645d";
      context.font = "26px Arial";
      context.fillText(label, 100, y);

      context.fillStyle = "#13252b";
      context.font = "bold 28px Arial";
      context.fillText(String(value), 440, y, 650);
    });

    context.fillStyle = "#53645d";
    context.font = "20px Arial";
    context.fillText(
      "Delivery fee is shown separately from the amount received.",
      100,
      950
    );

    const safeReference =
      receipt.reference.replace(/[^a-zA-Z0-9_-]/g, "-") || "settlement";

    const link = document.createElement("a");
    link.download = `wasl-seller-receipt-${safeReference}.png`;
    link.href = canvas.toDataURL("image/png");
    document.body.append(link);
    link.click();
    link.remove();
  }

  savePdf() {
    window.print();
  }
}

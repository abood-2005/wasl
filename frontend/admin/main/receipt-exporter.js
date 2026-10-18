export class ReceiptExporter {
  downloadPng(receipt) {
    const canvas = document.createElement("canvas");
    canvas.width = 1200;
    canvas.height = 820;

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
    context.fillText("Subscription receipt (demo)", 70, 220);

    context.fillStyle = "#f5f7f4";
    context.fillRect(70, 260, 1060, 470);

    const rows = [
      ["Store", receipt.storeName],
      ["Owner", receipt.ownerName],
      ["Amount paid", `${receipt.amountIqd.toLocaleString("en-US")} IQD`],
      ["Payment date", receipt.paymentDate],
      ["Next payment date", receipt.nextPaymentDate]
    ];

    rows.forEach(([label, value], index) => {
      const y = 330 + index * 82;

      context.fillStyle = "#53645d";
      context.font = "26px Arial";
      context.fillText(label, 100, y);

      context.fillStyle = "#13252b";
      context.font = "bold 28px Arial";
      context.fillText(String(value), 440, y, 650);
    });

    const safeName =
      receipt.storeName.toLowerCase().replace(/[^a-z0-9]+/g, "-") ||
      "store";

    const link = document.createElement("a");
    link.download = `wasl-receipt-${safeName}.png`;
    link.href = canvas.toDataURL("image/png");
    document.body.append(link);
    link.click();
    link.remove();
  }

  savePdf() {
    window.print();
  }
}
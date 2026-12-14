import { apiRequest } from "../api.js";
import { iqd } from "./coupons-view.js";

// Analytics > Money by month (GET /api/admin/money-report): each month's delivered orders,
// sales, discounts and who paid them, subscriptions, and payments to stores; the same table
// as a CSV file for the accountant.
const COLUMNS = [
  ["Month", "month"],
  ["Delivered orders", "deliveredOrders"],
  ["App orders", "appOrders"],
  ["Sales (IQD)", "salesIqd"],
  ["Delivery fees (IQD)", "deliveryFeesIqd"],
  ["Discounts (IQD)", "discountsIqd"],
  ["Stores paid (IQD)", "storesPaidIqd"],
  ["Mooda paid (IQD)", "moodaPaidIqd"],
  ["Subscriptions (IQD)", "subscriptionsIqd"],
  ["Subscription payments", "subscriptionPayments"],
  ["Paid to stores (IQD)", "paidToStoresIqd"]
];
const SUMMED = COLUMNS.slice(1).map(([, key]) => key);

const monthName = (key) =>
  new Date(`${key}-01T12:00:00Z`).toLocaleDateString("en-GB", { month: "long", year: "numeric" });

// One CSV field: quoted when it holds a comma, quote or line break.
function csvField(value) {
  const text = String(value ?? "");
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function moneyReportCsv(months) {
  const totals = Object.fromEntries(
    SUMMED.map((key) => [key, months.reduce((sum, month) => sum + (month[key] ?? 0), 0)])
  );
  const lines = [
    COLUMNS.map(([title]) => title),
    ...months.map((month) => COLUMNS.map(([, key]) => month[key] ?? 0)),
    COLUMNS.map(([, key]) => (key === "month" ? "Total" : totals[key]))
  ];
  // The byte order mark makes Excel read the file as UTF-8.
  return "\ufeff" + lines.map((line) => line.map(csvField).join(",")).join("\r\n") + "\r\n";
}

export class MoneyReportView {
  constructor(panel) {
    this.body = panel.querySelector("#money-report-body");
    this.owed = panel.querySelector("#money-report-owed");
    this.monthsSelect = panel.querySelector("#money-report-months");
    this.csvButton = panel.querySelector("#money-report-csv");
    this.months = [];
    this.requestId = 0;
    this.monthsSelect.addEventListener("change", () => this.load());
    this.csvButton.addEventListener("click", () => this.download());
  }

  emptyRow(text) {
    const cell = this.body.insertRow().insertCell();
    cell.colSpan = 9;
    cell.textContent = text;
  }

  async load() {
    const requestId = ++this.requestId;
    this.csvButton.disabled = true;
    this.body.replaceChildren();
    this.emptyRow("Loading...");
    try {
      const result = await apiRequest(
        `/api/admin/money-report?months=${encodeURIComponent(this.monthsSelect.value)}`
      );
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.months)) throw new Error("Invalid money report response.");
      this.months = result.months;
      const owed = result.owedNow ?? {};
      this.owed.textContent =
        `Mooda owes stores now: ${iqd(owed.deliveredIqd)} on delivered orders, ` +
        `${iqd(owed.onTheWayIqd)} more on orders on their way.`;
      this.render();
      this.csvButton.disabled = false;
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.body.replaceChildren();
      this.emptyRow(error.message || "Could not load the money report.");
    }
  }

  render() {
    this.body.replaceChildren();
    for (const month of this.months) {
      const row = this.body.insertRow();
      row.insertCell().textContent = monthName(month.month);
      row.insertCell().textContent = month.appOrders
        ? `${month.deliveredOrders} (${month.appOrders} from the app)`
        : String(month.deliveredOrders);
      for (const key of ["salesIqd", "deliveryFeesIqd", "discountsIqd", "storesPaidIqd", "moodaPaidIqd"]) {
        row.insertCell().textContent = iqd(month[key]);
      }
      row.insertCell().textContent = month.subscriptionPayments
        ? `${iqd(month.subscriptionsIqd)} (${month.subscriptionPayments})`
        : iqd(0);
      row.insertCell().textContent = iqd(month.paidToStoresIqd);
    }
    if (!this.months.length) this.emptyRow("No months.");
  }

  download() {
    const blob = new Blob([moneyReportCsv(this.months)], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    const newest = this.months[0]?.month ?? "report";
    link.download = `mooda-money-by-month-${newest}.csv`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
}

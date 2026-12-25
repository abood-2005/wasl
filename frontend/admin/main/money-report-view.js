import { apiRequest } from "../api.js";
import { iqd } from "./coupons-view.js";

// Analytics > Money by month or week (GET /api/admin/money-report): each period's delivered
// orders, sales, delivery fees, the courier's fees Mooda paid for free delivery, discounts and
// who paid them, subscriptions, and payments to stores; the same table as a CSV file for the
// accountant.
const COLUMNS = [
  ["Period", "period"],
  ["Delivered orders", "deliveredOrders"],
  ["App orders", "appOrders"],
  ["Sales (IQD)", "salesIqd"],
  ["Delivery fees (IQD)", "deliveryFeesIqd"],
  ["Free delivery by Mooda (IQD)", "freeDeliveryIqd"],
  ["Discounts (IQD)", "discountsIqd"],
  ["Stores paid (IQD)", "storesPaidIqd"],
  ["Mooda paid (IQD)", "moodaPaidIqd"],
  ["Subscriptions (IQD)", "subscriptionsIqd"],
  ["Subscription payments", "subscriptionPayments"],
  ["Paid to stores (IQD)", "paidToStoresIqd"]
];
const SUMMED = COLUMNS.slice(1).map(([, key]) => key);

// How many periods "Show" offers, the default first.
const COUNTS = {
  month: [
    [12, "Last 12 months"],
    [1, "This month"],
    [6, "Last 6 months"],
    [24, "Last 24 months"]
  ],
  week: [
    [8, "Last 8 weeks"],
    [1, "This week"],
    [4, "Last 4 weeks"],
    [26, "Last 26 weeks"]
  ]
};

const day = (key, options) =>
  new Date(`${key}T12:00:00Z`).toLocaleDateString("en-GB", { timeZone: "UTC", ...options });

// "December 2026", or a week "12 Dec – 18 Dec 2026" (its Saturday to its Friday).
export function periodName(key) {
  if (key.length === 7) return day(`${key}-01`, { month: "long", year: "numeric" });
  const friday = new Date(`${key}T12:00:00Z`);
  friday.setUTCDate(friday.getUTCDate() + 6);
  const last = friday.toISOString().slice(0, 10);
  return `${day(key, { day: "numeric", month: "short" })} – ${day(last, {
    day: "numeric",
    month: "short",
    year: "numeric"
  })}`;
}

// One CSV field: quoted when it holds a comma, quote or line break. Text Excel would run as a
// formula (a seller's product or store name starting with =, +, -, @, a tab or a line break,
// such as =HYPERLINK(...)) gets a ' in front, so Excel shows it as plain text. The same after a
// semicolon, tab or line break inside the text: Excel in Arabic (Iraq) separates columns with
// semicolons, so "Shirt;=1+1" would be two cells there. Numbers stay numbers.
export function csvField(value) {
  let text = String(value ?? "");
  if (typeof value === "string") {
    text = text.replace(/(^|[;\t\r\n])([\s"]*)(?=[=+\-@])/g, "$1$2'");
    if (/^[\t\r\n]/.test(text)) text = `'${text}`;
  }
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function moneyReportCsv(months, by = "month") {
  const totals = Object.fromEntries(
    SUMMED.map((key) => [key, months.reduce((sum, month) => sum + (month[key] ?? 0), 0)])
  );
  const lines = [
    COLUMNS.map(([title], index) => (index ? title : by === "week" ? "Week (Saturday)" : "Month")),
    ...months.map((month) => COLUMNS.map(([, key]) => month[key] ?? 0)),
    COLUMNS.map(([, key]) => (key === "period" ? "Total" : totals[key]))
  ];
  // The byte order mark makes Excel read the file as UTF-8.
  return "\ufeff" + lines.map((line) => line.map(csvField).join(",")).join("\r\n") + "\r\n";
}

export class MoneyReportView {
  constructor(panel) {
    this.body = panel.querySelector("#money-report-body");
    this.owed = panel.querySelector("#money-report-owed");
    this.bySelect = panel.querySelector("#money-report-by");
    this.countSelect = panel.querySelector("#money-report-count");
    this.periodTitle = panel.querySelector("#money-report-period-title");
    this.csvButton = panel.querySelector("#money-report-csv");
    this.months = [];
    this.by = "month";
    this.requestId = 0;
    this.fillCounts();
    this.bySelect.addEventListener("change", () => {
      this.fillCounts();
      this.load();
    });
    this.countSelect.addEventListener("change", () => this.load());
    this.csvButton.addEventListener("click", () => this.download());
  }

  // The "Show" choices for months or weeks.
  fillCounts() {
    this.countSelect.replaceChildren(
      ...COUNTS[this.bySelect.value].map(([value, label]) => new Option(label, String(value)))
    );
  }

  emptyRow(text) {
    const cell = this.body.insertRow().insertCell();
    cell.colSpan = 10;
    cell.textContent = text;
  }

  async load() {
    const requestId = ++this.requestId;
    this.csvButton.disabled = true;
    this.body.replaceChildren();
    this.emptyRow("Loading...");
    try {
      const params = new URLSearchParams({
        by: this.bySelect.value,
        count: this.countSelect.value
      });
      const result = await apiRequest(`/api/admin/money-report?${params}`);
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.periods)) throw new Error("Invalid money report response.");
      this.months = result.periods;
      this.by = result.by === "week" ? "week" : "month";
      this.periodTitle.textContent = this.by === "week" ? "Week" : "Month";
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
      row.insertCell().textContent = periodName(month.period);
      row.insertCell().textContent = month.appOrders
        ? `${month.deliveredOrders} (${month.appOrders} from the app)`
        : String(month.deliveredOrders);
      for (const key of [
        "salesIqd",
        "deliveryFeesIqd",
        "freeDeliveryIqd",
        "discountsIqd",
        "storesPaidIqd",
        "moodaPaidIqd"
      ]) {
        row.insertCell().textContent = iqd(month[key]);
      }
      row.insertCell().textContent = month.subscriptionPayments
        ? `${iqd(month.subscriptionsIqd)} (${month.subscriptionPayments})`
        : iqd(0);
      row.insertCell().textContent = iqd(month.paidToStoresIqd);
    }
    if (!this.months.length) this.emptyRow("Nothing to show.");
  }

  download() {
    const blob = new Blob([moneyReportCsv(this.months, this.by)], {
      type: "text/csv;charset=utf-8"
    });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    const newest = this.months[0]?.period ?? "report";
    link.download = `mooda-money-by-${this.by}-${newest}.csv`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
}

import { apiRequest } from "../api.js";

// "4 Dec", with the year only when it isn't this year (Baghdad time).
const yearOf = (date) => date.toLocaleDateString("en-GB", { timeZone: "Asia/Baghdad", year: "numeric" });
function day(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  return date.toLocaleDateString("en-GB", {
    timeZone: "Asia/Baghdad",
    day: "numeric",
    month: "short",
    ...(yearOf(date) === yearOf(new Date()) ? {} : { year: "numeric" })
  });
}
const share = (value) => (value === null || value === undefined ? "—" : `${value}%`);
// 3.5 -> "3.5 h", 0.4 -> "24 min", 50 -> "2 d 2 h" (how long a store usually takes to confirm).
function hoursText(hours) {
  if (hours === null || hours === undefined) return "—";
  if (hours < 1) return `${Math.max(1, Math.round(hours * 60))} min`;
  if (hours < 24) return `${Math.round(hours * 10) / 10} h`;
  const days = Math.floor(Math.round(hours) / 24);
  const rest = Math.round(hours) % 24;
  return rest ? `${days} d ${rest} h` : `${days} d`;
}

// The "Needs a look" filter: each kind matches the start of a problem's words
// (backend/admin_store_health.py problems).
const PROBLEM_KINDS = {
  subscription: /^(Subscription |No subscription start date)/,
  signIn: /^No sign-in /,
  stuckNew: / still New after a day$/,
  slowConfirm: /^Slow to confirm:/,
  cancelled: /% of this month's orders cancelled$/,
  stars: /^Low stars:/,
  noProducts: /^No products$/,
  outOfStock: / out of stock$/,
  noPhoto: / without a photo$/,
  noSizes: / without sizes$/,
  hidden: / hidden by Mooda$/
};

// Problems a store should hear about now (money, customers waiting, a quiet store); the rest
// are catalog chores and are shown quieter.
const CHORES = [PROBLEM_KINDS.outOfStock, PROBLEM_KINDS.noPhoto, PROBLEM_KINDS.noSizes, PROBLEM_KINDS.hidden];
const isChore = (text) => CHORES.some((kind) => kind.test(text));

function shown(store, filter) {
  if (filter === "all") return true;
  if (filter === "any") return store.problems.length > 0;
  if (filter === "none") return store.problems.length === 0;
  const kind = PROBLEM_KINDS[filter];
  return Boolean(kind) && store.problems.some((text) => kind.test(text));
}

function cell(row, text, className = "") {
  const element = row.insertCell();
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

// A cell with a figure on top and quieter detail lines under it.
function lines(row, [first, ...rest], className = "") {
  const element = row.insertCell();
  element.className = className ? `health-figures ${className}` : "health-figures";
  const top = document.createElement("div");
  top.textContent = first;
  element.append(top);
  for (const text of rest.filter(Boolean)) {
    const line = document.createElement("div");
    line.className = "health-sub";
    line.textContent = text;
    element.append(line);
  }
  return element;
}

// The admin Store health page (backend/admin_store_health.py): one row per store, the
// stores with problems first.
export class StoreHealthView {
  constructor(panel) {
    this.panel = panel;
    this.body = panel.querySelector("#store-health-body");
    this.message = panel.querySelector("#store-health-message");
    this.filter = panel.querySelector("#store-health-filter");
    this.stores = [];
    this.requestId = 0;
    panel.querySelector("#store-health-refresh").addEventListener("click", () => this.load());
    this.filter.addEventListener("change", () => this.show());
  }

  async load() {
    const requestId = ++this.requestId;
    this.message.textContent = "Loading...";
    try {
      const result = await apiRequest("/api/admin/store-health");
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.stores)) throw new Error("Invalid store health response.");
      this.stores = result.stores;
      this.show();
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not load store health.";
    }
  }

  // The stores the filter keeps, and how many that is.
  show() {
    const stores = this.stores.filter((store) => shown(store, this.filter.value));
    this.render(stores);
    const troubled = this.stores.filter((store) => store.problems.length).length;
    const needLook = `${troubled} need a look`;
    this.message.textContent =
      this.filter.value === "all"
        ? `${this.stores.length} stores, ${needLook}`
        : `Showing ${stores.length} of ${this.stores.length} stores, ${needLook}`;
  }

  render(stores) {
    this.body.replaceChildren();
    if (!stores.length) {
      const empty = this.body.insertRow().insertCell();
      empty.colSpan = 10;
      empty.textContent = this.stores.length ? "No stores match this filter." : "No stores.";
    }
    for (const store of stores) {
      const row = this.body.insertRow();
      const name = cell(row, store.name, "health-store");
      name.dir = "auto";

      const problems = row.insertCell();
      if (store.problems.length) {
        const list = document.createElement("ul");
        list.className = "health-problems";
        for (const text of store.problems) {
          const item = document.createElement("li");
          item.className = isChore(text) ? "is-chore" : "is-urgent";
          item.textContent = text;
          list.append(item);
        }
        problems.append(list);
      } else {
        problems.textContent = "All good";
        problems.className = "health-ok";
      }

      lines(row, [String(store.ordersThisMonth)]);
      lines(row, [share(store.deliveredPercent)]);
      lines(
        row,
        [share(store.cancelledPercent)],
        store.ordersThisMonth >= 5 && store.cancelledPercent >= 30 ? "health-bad" : ""
      );
      lines(
        row,
        store.confirmed
          ? [hoursText(store.confirmHours), `${store.confirmed} ${store.confirmed === 1 ? "order" : "orders"}`]
          : ["—"],
        store.confirmed >= 3 && store.confirmHours >= 3 ? "health-bad" : ""
      );
      lines(
        row,
        store.averageStars === null
          ? ["—"]
          : [`${store.averageStars} ★`, `${store.ratings} ${store.ratings === 1 ? "rating" : "ratings"}`],
        store.ratings >= 3 && store.averageStars < 3.5 ? "health-bad" : ""
      );
      const details = [
        store.noPhoto && `${store.noPhoto} no photo`,
        store.outOfStock && `${store.outOfStock} out of stock`,
        store.noSizes && `${store.noSizes} no sizes`,
        store.hidden && `${store.hidden} hidden`
      ].filter(Boolean);
      lines(row, [String(store.products), details.join(" · ")], "health-products");
      lines(
        row,
        [store.lastSignInAt ? day(store.lastSignInAt) : "Not in 90 days"],
        store.daysSinceSignIn === null || store.daysSinceSignIn >= 14 ? "health-bad" : ""
      );
      const due = store.subscription;
      const subscription = lines(row, due.dueDate ? [day(due.dueDate), due.status] : ["Unknown"]);
      if (due.status !== "Paid") subscription.classList.add("health-unpaid");
    }
  }
}

import { apiRequest } from "../api.js";

const day = (iso) =>
  iso
    ? new Date(iso).toLocaleDateString("en-GB", {
        timeZone: "Asia/Baghdad",
        day: "numeric",
        month: "short",
        year: "numeric"
      })
    : "—";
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
    const total = `${this.stores.length} stores, ${troubled} need a look.`;
    this.message.textContent =
      this.filter.value === "all" ? total : `Showing ${stores.length}. ${total}`;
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
      cell(row, store.name).dir = "auto";

      const problems = row.insertCell();
      if (store.problems.length) {
        const list = document.createElement("ul");
        list.className = "health-problems";
        for (const text of store.problems) {
          const item = document.createElement("li");
          item.textContent = text;
          list.append(item);
        }
        problems.append(list);
      } else {
        problems.textContent = "All good";
        problems.className = "health-ok";
      }

      cell(row, String(store.ordersThisMonth));
      cell(row, share(store.deliveredPercent));
      cell(
        row,
        share(store.cancelledPercent),
        store.ordersThisMonth >= 5 && store.cancelledPercent >= 30 ? "health-bad" : ""
      );
      cell(
        row,
        store.confirmed ? `${hoursText(store.confirmHours)} (${store.confirmed})` : "—",
        store.confirmed >= 3 && store.confirmHours >= 3 ? "health-bad" : ""
      );
      cell(
        row,
        store.averageStars === null ? "—" : `${store.averageStars} ★ (${store.ratings})`,
        store.ratings >= 3 && store.averageStars < 3.5 ? "health-bad" : ""
      );
      cell(
        row,
        `${store.products} · ${store.noPhoto} no photo · ${store.outOfStock} out of stock` +
          (store.noSizes ? ` · ${store.noSizes} no sizes` : "") +
          (store.hidden ? ` · ${store.hidden} hidden` : "")
      );
      cell(
        row,
        store.lastSignInAt ? day(store.lastSignInAt) : "Not in 90 days",
        store.daysSinceSignIn === null || store.daysSinceSignIn >= 14 ? "health-bad" : ""
      );
      const due = store.subscription;
      cell(
        row,
        due.dueDate ? `${day(due.dueDate)} (${due.status})` : "Unknown",
        due.status !== "Paid" ? "health-bad" : ""
      );
    }
  }
}

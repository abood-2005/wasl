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
    this.requestId = 0;
    panel.querySelector("#store-health-refresh").addEventListener("click", () => this.load());
  }

  async load() {
    const requestId = ++this.requestId;
    this.message.textContent = "Loading...";
    try {
      const result = await apiRequest("/api/admin/store-health");
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.stores)) throw new Error("Invalid store health response.");
      this.render(result.stores);
      const troubled = result.stores.filter((store) => store.problems.length).length;
      this.message.textContent = `${result.stores.length} stores, ${troubled} need a look.`;
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not load store health.";
    }
  }

  render(stores) {
    this.body.replaceChildren();
    if (!stores.length) {
      const empty = this.body.insertRow().insertCell();
      empty.colSpan = 9;
      empty.textContent = "No stores.";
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
        store.averageStars === null ? "—" : `${store.averageStars} ★ (${store.ratings})`,
        store.ratings >= 3 && store.averageStars < 3.5 ? "health-bad" : ""
      );
      cell(
        row,
        `${store.products} · ${store.noPhoto} no photo · ${store.outOfStock} out of stock` +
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

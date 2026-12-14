import { sellerApi } from "../api.js";

// Restock suggestions on the Analytics page (backend/store_restock.py): each size and colour
// sold in the chosen days, how many are left, how long they last at that pace, and how many
// to order so they last the next coverDays days. Sold-out pieces first.
const STATE_NAMES = { out: "Sold out", soon: "Runs out soon", ok: "Enough for now" };

function lastsText(item) {
  if (item.state === "out") return "Sold out";
  if (item.daysLeft === null) return "—";
  if (item.daysLeft < 1) return "Under a day";
  return item.daysLeft === 1 ? "1 day" : `${item.daysLeft} days`;
}

export const restockMethods = {
  async loadRestock() {
    const days = document.querySelector("#restock-days").value;
    const body = document.querySelector("#restock-body");
    const message = document.querySelector("#restock-message");
    message.textContent = "Loading…";
    try {
      const result = await sellerApi.request(`/api/store/restock?days=${encodeURIComponent(days)}`);
      if (!Array.isArray(result?.items)) throw new Error("Could not load the restock suggestions.");
      body.replaceChildren();
      for (const item of result.items) {
        const row = body.insertRow();
        row.className = `restock-${item.state}`;
        const product = row.insertCell();
        const name = document.createElement("strong");
        name.textContent = item.name;
        const sku = document.createElement("div");
        sku.className = "muted";
        sku.textContent = item.sku;
        product.append(name, sku);
        row.insertCell().textContent = item.color ?? "—";
        row.insertCell().textContent = item.size ?? "—";
        row.insertCell().textContent = String(item.sold);
        row.insertCell().textContent = String(item.left);
        const lasts = row.insertCell();
        const badge = document.createElement("span");
        badge.className = `restock-badge restock-badge-${item.state}`;
        badge.textContent = lastsText(item);
        badge.title = STATE_NAMES[item.state] ?? "";
        lasts.append(badge);
        row.insertCell().textContent = item.reorder > 0 ? `Order ${item.reorder}` : "Enough";
      }
      message.textContent = result.items.length ? "" : "Nothing sold in these days yet.";
    } catch (error) {
      body.replaceChildren();
      message.textContent = error.message || "Could not load the restock suggestions.";
    }
  }
};

export function bindRestock(portal) {
  document
    .querySelector('[data-page="analytics"]')
    .addEventListener("click", () => portal.loadRestock());
  document.querySelector("#restock-days").addEventListener("change", () => portal.loadRestock());
}

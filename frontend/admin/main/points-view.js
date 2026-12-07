// Mooda points, on the Coupons page: for each store, who pays the points discount
// (backend/admin_points.py), and how many points customers hold now.
import { apiRequest } from "../api.js";
import { iqd, whoPays } from "./coupons-view.js";

const SAVED = {
  0: "Mooda pays the whole points discount",
  50: "the store and Mooda pay half each",
  100: "the store pays the whole points discount"
};

export class PointsView {
  constructor(section) {
    this.body = section.querySelector("#points-store-body");
    this.summary = section.querySelector("#points-summary");
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/points");
      if (!Array.isArray(result?.stores)) throw new Error("Invalid points response.");
      this.render(result);
    } catch (error) {
      this.summary.textContent = error.message || "Could not load Mooda points.";
      this.summary.classList.add("error");
    }
  }

  render(result) {
    this.summary.classList.remove("error");
    const customers = result.customers === 1 ? "1 customer" : `${result.customers} customers`;
    this.summary.textContent =
      `Customers hold ${result.heldPoints.toLocaleString("en-US")} points ` +
      `(${iqd(result.heldIqd)}) · ${customers}.`;
    this.body.replaceChildren();
    for (const store of result.stores) {
      const row = this.body.insertRow();
      row.insertCell().textContent = store.name;
      const select = document.createElement("select");
      select.className = "role-select";
      select.setAttribute("aria-label", `Who pays the points discount at ${store.name}`);
      for (const share of [0, 50, 100]) {
        select.add(new Option(whoPays[share], String(share)));
      }
      select.value = String(store.storeSharePercent);
      select.addEventListener("change", () => this.save(store, select));
      row.insertCell().append(select);
    }
    if (!result.stores.length) {
      const cell = this.body.insertRow().insertCell();
      cell.colSpan = 2;
      cell.textContent = "No stores yet.";
    }
  }

  async save(store, select) {
    const share = Number(select.value);
    select.disabled = true;
    try {
      await apiRequest(`/api/admin/points/stores/${encodeURIComponent(store.id)}`, {
        method: "PUT",
        body: { storeSharePercent: share }
      });
      store.storeSharePercent = share;
      this.summary.classList.remove("error");
      this.summary.textContent = `${store.name}: ${SAVED[share]}, on new orders.`;
    } catch (error) {
      select.value = String(store.storeSharePercent);
      this.summary.textContent = error.message || "Could not save.";
      this.summary.classList.add("error");
    } finally {
      select.disabled = false;
    }
  }
}

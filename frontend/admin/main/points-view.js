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
    this.valuesForm = section.querySelector("#point-values-form");
    this.valuesForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this.saveValues();
    });
    // The limits against fake sales (backend/sale_limits.py).
    this.limitsForm = section.querySelector("#sale-limits-form");
    this.limitsMessage = section.querySelector("#sale-limits-message");
    this.limitsForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this.saveLimits();
    });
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
    // Points owed: taken back from orders cancelled after the customer had spent them.
    const owing = result.customersOwing === 1 ? "1 customer owes" : `${result.customersOwing} customers owe`;
    const owed = result.owedPoints > 0
      ? ` ${owing} ${result.owedPoints.toLocaleString("en-US")} points, taken back from cancelled orders ` +
        "after they were spent (paid off by their next points)."
      : "";
    this.summary.textContent =
      `Customers hold ${result.heldPoints.toLocaleString("en-US")} points ` +
      `(${iqd(result.heldIqd)} at their tiers' values) · ${customers}.${owed}`;
    for (const tier of ["bronze", "silver", "gold"]) {
      this.valuesForm.elements[tier].value = String(result.values?.[tier] ?? "");
    }
    this.valuesForm.elements.pointsPer1000Iqd.value = String(result.pointsPer1000Iqd ?? "");
    for (const limit of ["maxPriceIqd", "mostPointsPerOrder"]) {
      this.limitsForm.elements[limit].value = String(result.limits?.[limit] ?? "");
    }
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

  async saveValues() {
    const form = this.valuesForm;
    const values = {};
    for (const tier of ["bronze", "silver", "gold"]) values[tier] = Number(form.elements[tier].value);
    if (!(values.bronze <= values.silver && values.silver <= values.gold)) {
      this.summary.textContent = "Silver must be worth at least Bronze, and Gold at least Silver.";
      this.summary.classList.add("error");
      return;
    }
    const earn = Number(form.elements.pointsPer1000Iqd.value);
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      await apiRequest("/api/admin/points/values", {
        method: "PUT",
        body: { pointsPer1000Iqd: earn, ...values }
      });
      this.summary.classList.remove("error");
      this.summary.textContent =
        `Saved: ${earn} ${earn === 1 ? "point" : "points"} for each 1,000 IQD; a point is worth ` +
        `${iqd(values.bronze)} for Bronze, ${iqd(values.silver)} for Silver and ` +
        `${iqd(values.gold)} for Gold.`;
    } catch (error) {
      this.summary.textContent = error.message || "Could not save the point values.";
      this.summary.classList.add("error");
    } finally {
      button.disabled = false;
    }
  }

  async saveLimits() {
    const form = this.limitsForm;
    const maxPriceIqd = Number(form.elements.maxPriceIqd.value);
    const mostPointsPerOrder = Number(form.elements.mostPointsPerOrder.value);
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      await apiRequest("/api/admin/points/limits", {
        method: "PUT",
        body: { maxPriceIqd, mostPointsPerOrder }
      });
      this.limitsMessage.classList.remove("error");
      this.limitsMessage.textContent =
        `Saved: a product costs at most ${iqd(maxPriceIqd)}, and an order earns at most ` +
        `${mostPointsPerOrder.toLocaleString("en-US")} ${mostPointsPerOrder === 1 ? "point" : "points"}.`;
    } catch (error) {
      this.limitsMessage.textContent = error.message || "Could not save the limits.";
      this.limitsMessage.classList.add("error");
    } finally {
      button.disabled = false;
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

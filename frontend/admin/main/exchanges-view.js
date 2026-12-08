// Exchanges, on the Orders page (backend/admin_exchanges.py): for each store, whether it takes
// exchange requests and for how many days after delivery (1 to 30).
import { apiRequest } from "../api.js";

function dayText(days) {
  return days === 1 ? "1 day" : `${days} days`;
}

function ruleText(store) {
  return store.allowed
    ? `takes exchange requests within ${dayText(store.days)} after delivery`
    : "takes no exchanges";
}

export class ExchangesView {
  constructor(section) {
    this.body = section.querySelector("#exchange-rules-body");
    this.summary = section.querySelector("#exchange-rules-summary");
  }

  showSummary(text, isError = false) {
    this.summary.textContent = text;
    this.summary.classList.toggle("error", isError);
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/exchanges");
      if (!Array.isArray(result?.stores)) throw new Error("Invalid exchanges response.");
      this.render(result.stores);
    } catch (error) {
      this.showSummary(error.message || "Could not load the exchange rules.", true);
    }
  }

  render(stores) {
    this.showSummary("");
    this.body.replaceChildren();
    for (const store of stores) {
      const row = this.body.insertRow();
      row.insertCell().textContent = store.name;

      const allowed = document.createElement("input");
      allowed.type = "checkbox";
      allowed.checked = store.allowed;
      allowed.setAttribute("aria-label", `${store.name} takes exchanges`);
      row.insertCell().append(allowed);

      const days = document.createElement("input");
      days.type = "number";
      days.min = "1";
      days.max = "30";
      days.step = "1";
      days.required = true;
      days.className = "role-select exchange-days";
      days.value = String(store.days);
      days.disabled = !store.allowed;
      days.setAttribute("aria-label", `Days after delivery at ${store.name}`);
      row.insertCell().append(days);

      row.insertCell().textContent = String(store.waiting);

      const save = document.createElement("button");
      save.type = "button";
      save.className = "table-action";
      save.textContent = "Save";
      save.disabled = true;
      row.insertCell().append(save);

      const changed = () => {
        days.disabled = !allowed.checked;
        save.disabled = allowed.checked === store.allowed && Number(days.value) === store.days;
      };
      allowed.addEventListener("change", changed);
      days.addEventListener("input", changed);
      save.addEventListener("click", () => this.save(store, allowed, days, save));
    }
    if (!stores.length) {
      const cell = this.body.insertRow().insertCell();
      cell.colSpan = 5;
      cell.textContent = "No stores yet.";
    }
  }

  async save(store, allowed, days, save) {
    const count = Number(days.value);
    if (!Number.isInteger(count) || count < 1 || count > 30) {
      this.showSummary(`${store.name}: the days must be a whole number from 1 to 30.`, true);
      days.focus();
      return;
    }
    save.disabled = true;
    allowed.disabled = true;
    days.disabled = true;
    try {
      const saved = await apiRequest(
        `/api/admin/exchanges/stores/${encodeURIComponent(store.id)}`,
        { method: "PUT", body: { allowed: allowed.checked, days: count } }
      );
      store.allowed = saved.allowed;
      store.days = saved.days;
      this.showSummary(`Saved: ${store.name} ${ruleText(store)}.`);
    } catch (error) {
      save.disabled = false;
      this.showSummary(error.message || "Could not save.", true);
    } finally {
      allowed.disabled = false;
      days.disabled = !allowed.checked;
    }
  }
}

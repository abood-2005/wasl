// A store's exchange rule, on its page in Stores (backend/admin_exchanges.py): whether it takes
// exchange requests and for how many days after delivery (1 to 30).
import { apiRequest } from "../api.js";

function dayText(days) {
  return days === 1 ? "1 day" : `${days} days`;
}

function waitingText(count) {
  if (!count) return "No requests waiting for the store's answer.";
  return `${count} ${count === 1 ? "request" : "requests"} waiting for the store's answer.`;
}

export class ExchangesView {
  constructor(section, onSaved) {
    this.onSaved = onSaved;
    this.storeId = null;
    this.rule = null;
    this.saving = false;

    this.allowed = section.querySelector("#store-exchanges-allowed");
    this.days = section.querySelector("#store-exchange-days");
    this.saveButton = section.querySelector("#save-store-exchanges");
    this.waiting = section.querySelector("#store-exchanges-waiting");
    this.message = section.querySelector("#store-exchanges-message");

    const changed = () => {
      this.say("");
      this.updateControls();
    };
    this.allowed.addEventListener("change", changed);
    this.days.addEventListener("input", changed);
    this.days.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        if (!this.saveButton.disabled) this.save();
      }
    });
    this.saveButton.addEventListener("click", () => this.save());
  }

  say(text, error = false) {
    this.message.textContent = text;
    this.message.classList.toggle("error", error);
  }

  // Days only when the store takes exchanges; Save only when something is different.
  updateControls() {
    const { rule, saving } = this;
    const same =
      rule && this.allowed.checked === rule.allowed && Number(this.days.value) === rule.days;
    this.allowed.disabled = !rule || saving;
    this.days.disabled = !rule || saving || !this.allowed.checked;
    this.saveButton.disabled = !rule || saving || same;
  }

  async show(storeId) {
    this.storeId = storeId;
    this.rule = null;
    this.saving = false;
    this.allowed.checked = false;
    this.days.value = "";
    this.waiting.textContent = "";
    this.updateControls();
    this.say("Loading the exchange rule...");
    try {
      const result = await apiRequest("/api/admin/exchanges");
      if (storeId !== this.storeId) return; // Another store was opened meanwhile.
      const rule = result?.stores?.find((store) => store.id === storeId);
      if (!rule) throw new Error("Could not find this store's exchange rule.");
      this.rule = rule;
      this.allowed.checked = rule.allowed;
      this.days.value = String(rule.days);
      this.waiting.textContent = waitingText(rule.waiting);
      this.say("");
      this.updateControls();
    } catch (error) {
      if (storeId === this.storeId) {
        this.say(error.message || "Could not load the exchange rule.", true);
      }
    }
  }

  async save() {
    // Turned off, the days don't matter: a box left empty or wrong keeps the saved ones.
    const typed = Number(this.days.value);
    const valid = Number.isInteger(typed) && typed >= 1 && typed <= 30;
    if (!valid && this.allowed.checked) {
      this.say("The days must be a whole number from 1 to 30.", true);
      this.days.focus();
      return;
    }

    const { storeId, rule } = this;
    const body = { allowed: this.allowed.checked, days: valid ? typed : rule.days };
    this.saving = true;
    this.updateControls();
    this.say("Saving...");
    try {
      const saved = await apiRequest(`/api/admin/exchanges/stores/${encodeURIComponent(storeId)}`, {
        method: "PUT",
        body
      });
      if (rule !== this.rule) return; // Another store was opened meanwhile.
      rule.allowed = saved.allowed;
      rule.days = saved.days;
      this.days.value = String(saved.days);
      this.say(
        saved.allowed
          ? `Saved. Customers can ask within ${dayText(saved.days)} after delivery.`
          : "Saved. The store takes no new exchange requests."
      );
      await this.onSaved?.();
    } catch (error) {
      if (rule === this.rule) this.say(error.message || "Could not save the exchange rule.", true);
    } finally {
      if (rule === this.rule) {
        this.saving = false;
        this.updateControls();
      }
    }
  }
}

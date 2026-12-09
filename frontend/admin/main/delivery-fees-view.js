// A store's delivery fees, on its page in Stores (backend/delivery_fees.py). Mooda has the
// contracts with the delivery companies, so only Mooda sets them: a default fee for every
// governorate, and a different fee for some (for example Baghdad 5,000 IQD while the default
// is 7,000 IQD). New orders pay the fee of their address's governorate; orders already
// placed keep their fee.
import { apiRequest } from "../api.js";

function iqd(amount) {
  return `${Number(amount).toLocaleString("en-US")} IQD`;
}

export class DeliveryFeesView {
  constructor(section, onSaved) {
    this.section = section;
    this.onSaved = onSaved;
    this.storeId = null;
    this.fees = null;
    this.saving = false;

    this.defaultAmount = section.querySelector("#store-default-fee");
    this.governorate = section.querySelector("#store-fee-governorate");
    this.amount = section.querySelector("#store-fee-amount");
    this.list = section.querySelector("#store-fee-list");
    this.message = section.querySelector("#store-fees-message");

    const saveDefault = () => this.save("default", this.defaultAmount.value);
    section.querySelector("#save-store-default-fee").addEventListener("click", saveDefault);
    this.defaultAmount.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        saveDefault();
      }
    });

    const saveGovernorate = () => {
      if (!this.governorate.value) {
        this.say("Choose a governorate.", true);
        return;
      }
      this.save(this.governorate.value, this.amount.value);
    };
    section.querySelector("#save-store-fee").addEventListener("click", saveGovernorate);
    this.amount.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        saveGovernorate();
      }
    });
    this.governorate.addEventListener("change", () => {
      this.say("");
      this.showChosenFee();
    });
  }

  say(text, error = false) {
    this.message.textContent = text;
    this.message.classList.toggle("error", error);
  }

  path() {
    return `/api/admin/stores/${encodeURIComponent(this.storeId)}/delivery-fees`;
  }

  async show(storeId) {
    this.storeId = storeId;
    this.fees = null;
    this.say("Loading the delivery fees...");
    this.render();
    try {
      const fees = await apiRequest(this.path());
      if (storeId !== this.storeId) return; // Another store was opened meanwhile.
      if (!Array.isArray(fees?.governorates) || typeof fees.byGovernorate !== "object") {
        throw new Error("Invalid delivery fees response.");
      }
      this.fees = fees;
      this.say(
        Number.isInteger(fees.defaultFeeIqd)
          ? ""
          : "No delivery fee yet: this store can't take orders until you set one."
      );
      this.render();
    } catch (error) {
      if (storeId === this.storeId) {
        this.say(error.message || "Could not load the delivery fees.", true);
      }
    }
  }

  // The default fee; the governorate list (choosing one with a different fee puts that fee in
  // the box); and the governorates whose fee is different, each with "Use default fee".
  render() {
    const fees = this.fees;
    for (const control of [this.defaultAmount, this.governorate, this.amount]) {
      control.disabled = !fees;
    }
    this.defaultAmount.value = fees?.defaultFeeIqd ?? "";

    const chosen = this.governorate.value;
    this.governorate.replaceChildren(new Option("Choose a governorate", ""));
    for (const governorate of fees?.governorates ?? []) {
      this.governorate.add(new Option(governorate.name.en, governorate.id));
    }
    this.governorate.value = chosen;
    this.showChosenFee();

    this.list.replaceChildren();
    const different = (fees?.governorates ?? []).filter(
      (governorate) => fees.byGovernorate[governorate.id] != null
    );
    this.list.hidden = different.length === 0;
    for (const governorate of different) {
      const item = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = governorate.name.en;
      const amount = document.createElement("strong");
      amount.textContent = iqd(fees.byGovernorate[governorate.id]);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "table-action";
      button.textContent = "Use default fee";
      button.setAttribute("aria-label", `Use the default fee for ${governorate.name.en}`);
      button.addEventListener("click", () => this.save(governorate.id, null));
      item.append(name, amount, button);
      this.list.append(item);
    }
  }

  // The chosen governorate's different fee in the amount box (empty when it has none).
  showChosenFee() {
    const choice = this.governorate.value;
    this.amount.value = (choice && this.fees?.byGovernorate[choice]) ?? "";
    this.amount.placeholder =
      this.fees?.defaultFeeIqd != null ? String(this.fees.defaultFeeIqd) : "";
  }

  // Saves the default fee ("default"), a governorate's different fee, or (null) its default
  // fee again.
  async save(id, value) {
    if (this.saving || !this.fees) return;
    const fees = this.fees;
    if (id !== "default" && !Number.isInteger(fees.defaultFeeIqd)) {
      this.say("Set the default fee first.", true);
      return;
    }
    let fee = null;
    if (value !== null) {
      fee = Number(value);
      if (value === "" || !Number.isInteger(fee) || fee < 0) {
        this.say("Enter a whole amount of 0 IQD or more.", true);
        return;
      }
    }
    const byGovernorate = { ...fees.byGovernorate };
    let defaultFeeIqd = fees.defaultFeeIqd;
    if (id === "default") defaultFeeIqd = fee;
    else if (fee === null) delete byGovernorate[id];
    else byGovernorate[id] = fee;

    const storeId = this.storeId;
    this.saving = true;
    this.say("Saving the delivery fee...");
    try {
      const saved = await apiRequest(this.path(), {
        method: "PUT",
        body: { defaultFeeIqd, byGovernorate }
      });
      if (storeId !== this.storeId) return;
      this.fees = saved;
      this.render();
      this.say("Delivery fee saved. New orders use it.");
      await this.onSaved?.();
    } catch (error) {
      if (storeId === this.storeId) {
        this.say(error.message || "Could not save the delivery fee.", true);
      }
    } finally {
      this.saving = false;
    }
  }
}

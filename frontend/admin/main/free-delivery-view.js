// Free delivery, on the Coupons page (backend/admin_free_delivery.py): for each store, an
// offer of free delivery on orders of at least an amount, without a coupon or Mooda points.
// It runs while it is on and today is within its days (both optional). Each store is one
// line with its offer in short; clicking it opens the offer's fields under it.
import { apiRequest } from "../api.js";
import { iqd, whoPays } from "./coupons-view.js";

const NEW_OFFER = {
  on: false,
  minimumIqd: 50000,
  storeSharePercent: 100,
  startsOn: null,
  endsOn: null
};

const PAYS = { 100: "the store pays", 50: "half each", 0: "Mooda pays" };

function dayText(day) {
  return new Date(`${day}T12:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric"
  });
}

function offerText(offer) {
  if (!offer?.on) return "Off";
  const parts = ["On", `${iqd(offer.minimumIqd)} or more`, PAYS[offer.storeSharePercent]];
  if (offer.startsOn && offer.endsOn) parts.push(`${dayText(offer.startsOn)} – ${dayText(offer.endsOn)}`);
  else if (offer.startsOn) parts.push(`from ${dayText(offer.startsOn)}`);
  else if (offer.endsOn) parts.push(`until ${dayText(offer.endsOn)}`);
  return parts.join(" · ");
}

function field(labelText, control) {
  const label = document.createElement("label");
  label.className = "free-delivery-field";
  label.append(labelText, control);
  return label;
}

function input(type, value) {
  const element = document.createElement("input");
  element.type = type;
  element.className = "role-select";
  if (type === "checkbox") element.checked = value;
  else element.value = value ?? "";
  return element;
}

export class FreeDeliveryView {
  constructor(section) {
    this.body = section.querySelector("#free-delivery-body");
    this.summary = section.querySelector("#free-delivery-summary");
    this.openId = null;
  }

  showSummary(text, isError = false) {
    this.summary.textContent = text;
    this.summary.classList.toggle("error", isError);
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/free-delivery");
      if (!Array.isArray(result?.stores)) throw new Error("Invalid free delivery response.");
      this.stores = result.stores;
      this.render();
    } catch (error) {
      this.showSummary(error.message || "Could not load free delivery.", true);
    }
  }

  render() {
    this.body.replaceChildren();
    for (const store of this.stores) {
      const row = this.body.insertRow();
      row.className = "free-delivery-row";
      row.tabIndex = 0;
      row.setAttribute("aria-expanded", String(store.id === this.openId));
      row.insertCell().textContent = store.name;
      row.insertCell().textContent = offerText(store.offer);
      const today = row.insertCell();
      today.textContent = store.runningNow ? "Running now" : "Not running";
      today.classList.toggle("free-delivery-running", store.runningNow);
      const toggle = () => {
        this.openId = this.openId === store.id ? null : store.id;
        this.showSummary("");
        this.render();
      };
      row.addEventListener("click", toggle);
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          toggle();
        }
      });
      if (store.id === this.openId) this.renderEditor(store);
    }
    if (!this.stores.length) {
      const cell = this.body.insertRow().insertCell();
      cell.colSpan = 3;
      cell.textContent = "No stores yet.";
    }
  }

  renderEditor(store) {
    const offer = store.offer ?? NEW_OFFER;
    const cell = this.body.insertRow().insertCell();
    cell.colSpan = 3;
    const box = document.createElement("div");
    box.className = "free-delivery-editor";

    const on = input("checkbox", offer.on);
    const minimum = input("number", offer.minimumIqd);
    minimum.min = "1000";
    minimum.step = "1000";
    minimum.classList.add("free-delivery-amount");
    const share = document.createElement("select");
    share.className = "role-select";
    for (const percent of [100, 50, 0]) share.add(new Option(whoPays[percent], String(percent)));
    share.value = String(offer.storeSharePercent);
    const starts = input("date", offer.startsOn);
    const ends = input("date", offer.endsOn);

    const save = document.createElement("button");
    save.type = "button";
    save.className = "table-action";
    save.textContent = "Save";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "table-action";
    cancel.textContent = "Cancel";
    cancel.addEventListener("click", () => {
      this.openId = null;
      this.render();
    });
    const buttons = document.createElement("div");
    buttons.className = "free-delivery-buttons";
    buttons.append(save, cancel);

    const onField = field("On", on);
    onField.classList.add("free-delivery-switch");
    box.append(
      onField,
      field("Minimum (IQD)", minimum),
      field("Who pays the courier", share),
      field("First day (optional)", starts),
      field("Last day (optional)", ends),
      buttons
    );
    cell.append(box);

    const controls = [on, minimum, share, starts, ends, save, cancel];
    save.addEventListener("click", () =>
      this.save(store, { on, minimum, share, starts, ends }, controls)
    );
    minimum.focus();
  }

  async save(store, fields, controls) {
    const minimumIqd = Number(fields.minimum.value);
    if (!Number.isInteger(minimumIqd) || minimumIqd < 1000) {
      this.showSummary(`${store.name}: the minimum must be a whole number of at least 1,000 IQD.`, true);
      fields.minimum.focus();
      return;
    }
    const startsOn = fields.starts.value || null;
    const endsOn = fields.ends.value || null;
    if (startsOn && endsOn && endsOn < startsOn) {
      this.showSummary(`${store.name}: the last day must be on or after the first day.`, true);
      fields.ends.focus();
      return;
    }
    for (const control of controls) control.disabled = true;
    try {
      const saved = await apiRequest(
        `/api/admin/free-delivery/stores/${encodeURIComponent(store.id)}`,
        {
          method: "PUT",
          body: {
            on: fields.on.checked,
            minimumIqd,
            storeSharePercent: Number(fields.share.value),
            startsOn,
            endsOn
          }
        }
      );
      store.offer = saved.offer;
      store.runningNow = saved.runningNow;
      this.openId = null;
      this.render();
      this.showSummary(
        saved.offer.on
          ? `Saved: ${store.name} gives free delivery on orders of ${iqd(saved.offer.minimumIqd)} or more` +
              (saved.runningNow ? "." : " (not running today: check its days).")
          : `Saved: free delivery is off at ${store.name}.`
      );
    } catch (error) {
      for (const control of controls) control.disabled = false;
      this.showSummary(error.message || "Could not save.", true);
    }
  }
}

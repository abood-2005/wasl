// Free delivery, on the Coupons page (backend/admin_free_delivery.py): for each store, an
// offer of free delivery on orders of at least an amount, without a coupon or Mooda points.
// It runs while it is on and today is within its days (both optional).
import { apiRequest } from "../api.js";
import { iqd, whoPays } from "./coupons-view.js";

function input(type, label, value) {
  const element = document.createElement("input");
  element.type = type;
  element.setAttribute("aria-label", label);
  if (type === "checkbox") element.checked = value;
  else element.value = value ?? "";
  return element;
}

export class FreeDeliveryView {
  constructor(section) {
    this.body = section.querySelector("#free-delivery-body");
    this.summary = section.querySelector("#free-delivery-summary");
  }

  showSummary(text, isError = false) {
    this.summary.textContent = text;
    this.summary.classList.toggle("error", isError);
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/free-delivery");
      if (!Array.isArray(result?.stores)) throw new Error("Invalid free delivery response.");
      this.render(result.stores);
    } catch (error) {
      this.showSummary(error.message || "Could not load free delivery.", true);
    }
  }

  render(stores) {
    this.showSummary("");
    this.body.replaceChildren();
    for (const store of stores) this.renderRow(store);
    if (!stores.length) {
      const cell = this.body.insertRow().insertCell();
      cell.colSpan = 8;
      cell.textContent = "No stores yet.";
    }
  }

  renderRow(store) {
    const offer = store.offer ?? {
      on: false,
      minimumIqd: 50000,
      storeSharePercent: 100,
      startsOn: null,
      endsOn: null
    };
    const row = this.body.insertRow();
    row.insertCell().textContent = store.name;

    const on = input("checkbox", `Free delivery on at ${store.name}`, offer.on);
    row.insertCell().append(on);

    const minimum = input("number", `Minimum order at ${store.name}, IQD`, offer.minimumIqd);
    minimum.min = "1000";
    minimum.step = "1000";
    minimum.className = "role-select free-delivery-amount";
    row.insertCell().append(minimum);

    const share = document.createElement("select");
    share.className = "role-select";
    share.setAttribute("aria-label", `Who pays the courier at ${store.name}`);
    for (const percent of [100, 50, 0]) share.add(new Option(whoPays[percent], String(percent)));
    share.value = String(offer.storeSharePercent);
    row.insertCell().append(share);

    const starts = input("date", `First day at ${store.name}`, offer.startsOn);
    starts.className = "role-select";
    row.insertCell().append(starts);
    const ends = input("date", `Last day at ${store.name}`, offer.endsOn);
    ends.className = "role-select";
    row.insertCell().append(ends);

    const state = row.insertCell();
    state.textContent = store.runningNow ? "Running now" : "Not running";

    const save = document.createElement("button");
    save.type = "button";
    save.className = "table-action";
    save.textContent = "Save";
    row.insertCell().append(save);

    const controls = [on, minimum, share, starts, ends, save];
    save.addEventListener("click", () => this.save(store, { on, minimum, share, starts, ends }, controls, state));
  }

  async save(store, fields, controls, state) {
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
      state.textContent = saved.runningNow ? "Running now" : "Not running";
      this.showSummary(
        saved.offer.on
          ? `Saved: ${store.name} gives free delivery on orders of ${iqd(saved.offer.minimumIqd)} or more` +
              (saved.runningNow ? "." : " (not running today: check its days).")
          : `Saved: free delivery is off at ${store.name}.`
      );
    } catch (error) {
      this.showSummary(error.message || "Could not save.", true);
    } finally {
      for (const control of controls) control.disabled = false;
    }
  }
}

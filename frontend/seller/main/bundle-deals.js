// Bundle deals on the Settlements page, under Coupons: "Buy 2 or more, get 10% off", on all
// the store's products or on chosen ones (backend/store_bundle_deals.py). The page saves the
// whole list each time.

import { sellerApi } from "../api.js";
import { emptyRow, shortDate, showMessage, statusCell } from "./helpers.js";

// Today in Baghdad, as YYYY-MM-DD, like the deal's days.
function baghdadToday() {
  return new Date(Date.now() + 3 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

function dealText(deal) {
  return `Buy ${deal.minPieces}, get ${deal.percent}% off`;
}

function daysText(deal) {
  if (deal.startsOn && deal.endsOn) return `${shortDate(deal.startsOn)} to ${shortDate(deal.endsOn)}`;
  if (deal.startsOn) return `From ${shortDate(deal.startsOn)}`;
  if (deal.endsOn) return `Until ${shortDate(deal.endsOn)}`;
  return "Any time";
}

function statusText(deal) {
  const today = baghdadToday();
  if (!deal.on) return "Off";
  if (deal.endsOn && deal.endsOn < today) return "Ended";
  if (deal.startsOn && deal.startsOn > today) return "Not started";
  return "Working";
}

// What the API takes back: the saved fields only.
function saved(deal) {
  return {
    id: deal.id,
    on: deal.on,
    minPieces: deal.minPieces,
    percent: deal.percent,
    productIds: deal.productIds,
    startsOn: deal.startsOn || null,
    endsOn: deal.endsOn || null,
  };
}

export const bundleDealMethods = {
  async loadBundleDeals() {
    if (!this.can("manageCoupons")) return;
    if (this.bundleDealsState !== "ready") {
      this.bundleDealsState = "loading";
      this.renderBundleDeals();
    }
    try {
      const result = await sellerApi.request("/api/store/bundle-deals");
      if (!Array.isArray(result?.deals)) throw new Error("Invalid bundle deals response.");
      this.bundleDeals = result.deals;
      this.bundleDealsState = "ready";
    } catch (error) {
      showMessage("#bundle-message", error.message || "Could not load bundle deals.", true);
      if (this.bundleDealsState === "ready") return;
      this.bundleDealsState = "error";
    }
    this.renderBundleDeals();
  },

  // The products a deal names, by name; deleted ones are left out.
  bundleProductsText(deal) {
    if (deal.productIds === null) return "All products";
    const names = deal.productIds
      .map((id) => (this.products ?? []).find((product) => product.id === id))
      .filter((product) => product && !product.deletedAt)
      .map((product) => product.name);
    if (!names.length) return "No products left";
    return names.length <= 3 ? names.join(", ") : `${names.length} products`;
  },

  renderBundleDeals() {
    if (!this.can("manageCoupons")) return;
    const body = document.querySelector("#bundle-deals-body");
    body.replaceChildren();
    if (this.bundleDealsState !== "ready") {
      const text =
        this.bundleDealsState === "error" ? "Could not load bundle deals." : "Loading...";
      emptyRow(body, 5, text);
      return;
    }
    this.bundleDeals.forEach((deal) => {
      const row = body.insertRow();
      const name = row.insertCell();
      name.className = "discount-nowrap";
      name.textContent = dealText(deal);
      row.insertCell().textContent = this.bundleProductsText(deal);
      const days = row.insertCell();
      days.className = "discount-figures discount-nowrap";
      days.textContent = daysText(deal);
      statusCell(row, statusText(deal), statusText(deal) === "Working");
      const actions = document.createElement("div");
      actions.className = "account-actions";
      row.insertCell().append(actions);
      const addButton = (text, onClick, extraClass = "") => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `table-action ${extraClass}`.trim();
        button.textContent = text;
        button.addEventListener("click", () => onClick(button));
        actions.append(button);
      };
      addButton("Edit", () => this.openBundleForm(deal));
      addButton(deal.on ? "Turn off" : "Turn on", (button) =>
        this.saveBundleDeals(
          this.bundleDeals.map((each) => (each === deal ? { ...each, on: !each.on } : each)),
          button
        )
      );
      addButton(
        "Delete",
        (button) => {
          if (!window.confirm(`Delete the deal "${dealText(deal)}"?`)) return;
          this.saveBundleDeals(
            this.bundleDeals.filter((each) => each !== deal),
            button
          );
        },
        "account-delete"
      );
    });
    if (!this.bundleDeals.length) emptyRow(body, 5, "No bundle deals yet.");
    document.querySelector("#show-bundle-form").disabled = this.bundleDeals.length >= 10;
  },

  // The products to choose from: the store's products now, the deal's ones ticked.
  renderBundleProducts(chosen) {
    const list = document.querySelector("#bundle-products");
    list.replaceChildren();
    const products = (this.products ?? [])
      .filter((product) => !product.deletedAt)
      .sort((a, b) => a.name.localeCompare(b.name));
    if (!products.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "No products yet.";
      list.append(empty);
      return;
    }
    products.forEach((product) => {
      const label = document.createElement("label");
      label.className = "bundle-product";
      label.dataset.search = `${product.name} ${product.sku ?? ""}`.toLowerCase();
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = product.id;
      box.checked = chosen.includes(product.id);
      const name = document.createElement("span");
      name.textContent = product.sku ? `${product.name} (${product.sku})` : product.name;
      name.setAttribute("translate", "no");
      label.append(box, name);
      list.append(label);
    });
  },

  filterBundleProducts(text) {
    const wanted = text.trim().toLowerCase();
    document.querySelectorAll("#bundle-products .bundle-product").forEach((label) => {
      label.hidden = Boolean(wanted) && !label.dataset.search.includes(wanted);
    });
  },

  renderBundleWhich() {
    const form = document.querySelector("#bundle-form");
    const chosen = form.elements.namedItem("which").value === "chosen";
    document.querySelector("#bundle-products-field").hidden = !chosen;
  },

  // A new deal, or `deal` to change it.
  openBundleForm(deal = null) {
    const form = document.querySelector("#bundle-form");
    form.reset();
    this.editingBundle = deal;
    document.querySelector("#bundle-form-title").textContent = deal
      ? "Change bundle deal"
      : "New bundle deal";
    const field = (name) => form.elements.namedItem(name);
    field("minPieces").value = deal?.minPieces ?? 2;
    field("percent").value = deal?.percent ?? 10;
    field("which").value = deal?.productIds ? "chosen" : "all";
    field("startsOn").value = deal?.startsOn ?? "";
    field("endsOn").value = deal?.endsOn ?? "";
    this.renderBundleProducts(deal?.productIds ?? []);
    this.renderBundleWhich();
    showMessage("#bundle-form-message", "");
    form.hidden = false;
    document.querySelector("#show-bundle-form").hidden = true;
    field("minPieces").focus();
  },

  closeBundleForm() {
    document.querySelector("#bundle-form").hidden = true;
    document.querySelector("#show-bundle-form").hidden = false;
    this.editingBundle = null;
  },

  async submitBundleForm(form) {
    const field = (name) => form.elements.namedItem(name);
    const minPieces = Number(field("minPieces").value);
    const percent = Number(field("percent").value);
    if (!Number.isInteger(minPieces) || minPieces < 2 || minPieces > 10) {
      showMessage("#bundle-form-message", "Pieces must be 2 to 10.", true);
      return;
    }
    if (!Number.isInteger(percent) || percent < 5 || percent > 50) {
      showMessage("#bundle-form-message", "The discount must be 5% to 50%.", true);
      return;
    }
    let productIds = null;
    if (field("which").value === "chosen") {
      productIds = [...document.querySelectorAll("#bundle-products input:checked")].map(
        (box) => box.value
      );
      if (!productIds.length) {
        showMessage("#bundle-form-message", "Choose at least one product.", true);
        return;
      }
    }
    const startsOn = field("startsOn").value || null;
    const endsOn = field("endsOn").value || null;
    if (startsOn && endsOn && endsOn < startsOn) {
      showMessage("#bundle-form-message", "The last day must not be before the first.", true);
      return;
    }
    const deal = {
      id: this.editingBundle?.id ?? null,
      on: this.editingBundle ? this.editingBundle.on : true,
      minPieces,
      percent,
      productIds,
      startsOn,
      endsOn,
    };
    const deals = this.editingBundle
      ? this.bundleDeals.map((each) => (each === this.editingBundle ? deal : each))
      : [...this.bundleDeals, deal];
    const button = form.querySelector('button[type="submit"]');
    if (await this.saveBundleDeals(deals, button, "#bundle-form-message")) {
      this.closeBundleForm();
    }
  },

  // Saves the whole list; true when it was saved.
  async saveBundleDeals(deals, button, messageAt = "#bundle-message") {
    button.disabled = true;
    showMessage(messageAt, "Saving...");
    try {
      const result = await sellerApi.request("/api/store/bundle-deals", {
        method: "PUT",
        body: { deals: deals.map(saved) },
      });
      this.bundleDeals = Array.isArray(result?.deals) ? result.deals : [];
      showMessage(messageAt, "");
      showMessage("#bundle-message", "Saved.");
      this.renderBundleDeals();
      return true;
    } catch (error) {
      showMessage(messageAt, error.message || "Could not save the bundle deals.", true);
      return false;
    } finally {
      button.disabled = false;
    }
  },
};

export function bindBundleDeals(portal) {
  document.querySelector("#bundle-section").hidden = !portal.can("manageCoupons");
  document.querySelector("#show-bundle-form").addEventListener("click", () => {
    portal.openBundleForm();
  });
  document.querySelector("#cancel-bundle-form").addEventListener("click", () => {
    portal.closeBundleForm();
  });
  const form = document.querySelector("#bundle-form");
  form.querySelectorAll('input[name="which"]').forEach((radio) => {
    radio.addEventListener("change", () => portal.renderBundleWhich());
  });
  document.querySelector("#bundle-search").addEventListener("input", (event) => {
    portal.filterBundleProducts(event.currentTarget.value);
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    portal.submitBundleForm(event.currentTarget);
  });
  document
    .querySelector('[data-page="discounts"]')
    .addEventListener("click", () => portal.loadBundleDeals());
}

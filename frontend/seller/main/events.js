// The Events page: Mooda's events (such as Christmas) and, for each, the store's products to
// choose from, so many can be sent at once (backend/store_events.py). Mooda approves each
// product before the app shows it. The product form's "Mooda events" box shows the same
// choices one product at a time; both read portal.storeEvents.
import { sellerApi } from "../api.js";
import { showMessage, shownName } from "./helpers.js";
import { EVENT_STATUS, showProductPhoto, startPhotoGroup } from "./products.js";

// The most products one request sends (MAX_AT_ONCE in backend/store_events.py).
const SEND_AT_ONCE = 200;

const sent = (status) => status === "waiting" || status === "approved";

function part(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

const eventName = (event) => shownName({ en: event.nameEn, ar: event.nameAr });

export const eventMethods = {
  // The page opens on the list of events; "Choose products" opens one.
  async openEventsPage() {
    this.chosenEventId = null;
    this.renderEventsPage();
    if (!this.storeEvents) showMessage("#events-message", "Loading events...");
    await this.loadStoreEvents();
    if (!this.storeEvents) {
      showMessage("#events-message", "Could not load events.", true);
      return;
    }
    showMessage("#events-message", "");
    this.renderEventsPage();
  },

  chosenEvent() {
    return (this.storeEvents ?? []).find((event) => event.id === this.chosenEventId);
  },

  renderEventsPage() {
    const event = this.chosenEvent();
    document.querySelector("#events-list").hidden = Boolean(event);
    document.querySelector("#event-picker").hidden = !event;
    if (event) this.renderEventPicker();
    else this.renderEventList();
  },

  renderEventList() {
    const list = document.querySelector("#events-list");
    list.replaceChildren();
    const events = this.storeEvents;
    if (!events) return;
    if (!events.length) {
      list.append(
        part(
          "p",
          "muted",
          "Mooda has no events right now. When Mooda adds one, such as Christmas, it shows here."
        )
      );
      return;
    }
    for (const event of events) {
      const card = part("article", "content-card event-card");
      const copy = part("div", "event-card-copy");
      copy.append(
        part("h2", "", eventName(event)),
        part("p", "muted", `From ${event.startsOn} to ${event.endsOn}`)
      );
      const counts = part("p", "event-counts");
      const statuses = Object.values(event.products);
      for (const [status, label] of [
        ["approved", "Approved"],
        ["waiting", "Waiting"],
        ["refused", "Not approved"]
      ]) {
        const count = statuses.filter((item) => item === status).length;
        counts.append(part("span", `event-count is-${status}`, `${label}: ${count}`));
      }
      copy.append(counts);
      const choose = part("button", "action-button", "Choose products");
      choose.type = "button";
      choose.addEventListener("click", () => {
        this.chosenEventId = event.id;
        this.chosenProducts = new Set();
        document.querySelector("#event-search").value = "";
        document.querySelector("#event-filter").value = "all";
        showMessage("#events-message", "");
        this.renderEventsPage();
        document.querySelector("#event-picker-title").focus();
      });
      card.append(copy, choose);
      list.append(card);
    }
  },

  // The store's products the search and filter show, for the chosen event.
  eventPickerProducts(event) {
    const search = document.querySelector("#event-search").value.trim().toLocaleLowerCase();
    const filter = document.querySelector("#event-filter").value;
    return this.products.filter((product) => {
      if (product.deletedAt) return false;
      const status = event.products[product.id];
      if (filter === "not-sent" && status) return false;
      if (filter === "sent" && !status) return false;
      return (
        product.name.toLocaleLowerCase().includes(search) ||
        product.sku.toLocaleLowerCase().includes(search)
      );
    });
  },

  renderEventPicker() {
    const event = this.chosenEvent();
    if (!event) return;
    this.chosenProducts ??= new Set();
    document.querySelector("#event-picker-title").textContent = eventName(event);
    document.querySelector("#event-picker-days").textContent =
      `From ${event.startsOn} to ${event.endsOn}`;

    const shown = this.eventPickerProducts(event);
    const list = document.querySelector("#event-products");
    list.replaceChildren();
    startPhotoGroup("events");
    if (!shown.length) {
      const empty = part("li", "muted event-products-empty");
      const searching = document.querySelector("#event-search").value.trim();
      empty.textContent = searching
        ? "No products match your search."
        : this.products.some((product) => !product.deletedAt)
          ? "No products here."
          : "No products yet.";
      list.append(empty);
    }
    for (const product of shown) {
      const status = event.products[product.id];
      const row = part("li", "event-product");
      const pick = part("label", "event-product-pick");
      const tick = document.createElement("input");
      tick.type = "checkbox";
      tick.dataset.productId = product.id;
      // Already sent (or refused): its status shows instead.
      tick.disabled = Boolean(status);
      tick.checked = sent(status) || this.chosenProducts.has(product.id);
      tick.addEventListener("change", () => {
        if (tick.checked) this.chosenProducts.add(product.id);
        else this.chosenProducts.delete(product.id);
        this.renderEventChosen();
      });
      const picture = part("div", "product-image event-product-image");
      showProductPhoto(picture, product, product.name[0].toUpperCase(), "events");
      const copy = part("span", "event-product-copy");
      const name = part("strong", "", product.name);
      name.dir = "auto";
      copy.append(name, part("small", "muted", `SKU: ${product.sku}`));
      pick.append(tick, picture, copy);
      row.append(pick);

      const side = part("div", "event-product-side");
      if (status) {
        side.append(part("small", `product-event-status is-${status}`, EVENT_STATUS[status]));
      }
      if (sent(status)) {
        const takeOut = part("button", "table-action", "Take out");
        takeOut.type = "button";
        takeOut.setAttribute("aria-label", `Take ${product.name} out of the event`);
        takeOut.addEventListener("click", () => this.takeOutOfEvent(event, product, takeOut));
        side.append(takeOut);
      }
      row.append(side);
      list.append(row);
    }
    this.renderEventChosen();
  },

  // The count, the Send button and "Select all shown", from the ticked products.
  renderEventChosen() {
    const event = this.chosenEvent();
    if (!event) return;
    const chosen = this.chosenProducts.size;
    document.querySelector("#event-chosen-count").textContent =
      chosen === 1 ? "1 product chosen" : `${chosen} products chosen`;
    document.querySelector("#event-send").disabled = chosen === 0 || this.sendingToEvent;
    const open = [...document.querySelectorAll("#event-products input:not(:disabled)")];
    const all = document.querySelector("#event-select-all");
    all.disabled = open.length === 0;
    all.checked = open.length > 0 && open.every((box) => box.checked);
    all.indeterminate = !all.checked && open.some((box) => box.checked);
  },

  selectAllShown(checked) {
    for (const box of document.querySelectorAll("#event-products input:not(:disabled)")) {
      box.checked = checked;
      if (checked) this.chosenProducts.add(box.dataset.productId);
      else this.chosenProducts.delete(box.dataset.productId);
    }
    this.renderEventChosen();
  },

  async sendToEvent() {
    const event = this.chosenEvent();
    if (!event || !this.chosenProducts.size || this.sendingToEvent) return;
    const ids = [...this.chosenProducts];
    this.sendingToEvent = true;
    this.renderEventChosen();
    showMessage("#events-message", "Sending...");
    let count = 0;
    try {
      for (let start = 0; start < ids.length; start += SEND_AT_ONCE) {
        const batch = ids.slice(start, start + SEND_AT_ONCE);
        const result = await sellerApi.request(
          `/api/store/events/${encodeURIComponent(event.id)}/products`,
          { method: "PUT", body: { productIds: batch } }
        );
        Object.assign(event.products, result.products);
        count += result.sent;
        for (const id of batch) this.chosenProducts.delete(id);
      }
      showMessage(
        "#events-message",
        count === 1
          ? "1 product sent to Mooda for approval."
          : count
            ? `${count} products sent to Mooda for approval.`
            : "These products were already sent."
      );
    } catch (error) {
      // The parts already sent stay sent; the rest stay chosen to try again.
      showMessage("#events-message", error.message || "Could not send.", true);
      if (error.status === 404) await this.loadStoreEvents();
    } finally {
      this.sendingToEvent = false;
      this.renderEventsPage();
    }
  },

  async takeOutOfEvent(event, product, button) {
    if (
      event.products[product.id] === "approved" &&
      !window.confirm(
        `Take ${product.name} out of the event? To show it again, Mooda has to approve it again.`
      )
    ) {
      return;
    }
    button.disabled = true;
    try {
      await sellerApi.request(
        `/api/store/events/${encodeURIComponent(event.id)}/products/` +
          encodeURIComponent(product.id),
        { method: "DELETE", responseType: "none" }
      );
      delete event.products[product.id];
      showMessage("#events-message", "Taken out of the event.");
      this.renderEventPicker();
    } catch (error) {
      button.disabled = false;
      showMessage("#events-message", error.message || "Could not save.", true);
    }
  }
};

export function bindEvents(portal) {
  document
    .querySelector('[data-page="events"]')
    .addEventListener("click", () => portal.openEventsPage());
  document.querySelector("#event-picker-close").addEventListener("click", () => {
    portal.chosenEventId = null;
    showMessage("#events-message", "");
    portal.renderEventsPage();
  });
  document.querySelector("#event-search").addEventListener("input", () => {
    portal.renderEventPicker();
  });
  document.querySelector("#event-filter").addEventListener("change", () => {
    portal.renderEventPicker();
  });
  document
    .querySelector("#event-select-all")
    .addEventListener("change", (event) => portal.selectAllShown(event.target.checked));
  document.querySelector("#event-send").addEventListener("click", () => portal.sendToEvent());
}

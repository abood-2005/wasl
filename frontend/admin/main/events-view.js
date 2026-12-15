import { apiRequest } from "../api.js";
import { csvField } from "./money-report-view.js";

const STATES = { upcoming: "Upcoming", running: "Running", ended: "Ended" };
const LISTS = {
  waiting: "Waiting for you",
  approved: "Approved (shown in the app while the event runs)",
  refused: "Refused"
};
// An order's time in Baghdad: "24 Dec, 18:00" on the page, "2026-12-24 18:00" in the CSV.
function placedAt(iso, forCsv = false) {
  if (!iso) return forCsv ? "" : "—";
  const date = new Date(iso);
  if (!forCsv) {
    return date.toLocaleString("en-GB", {
      timeZone: "Asia/Baghdad",
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit"
    });
  }
  return date.toLocaleString("sv-SE", { timeZone: "Asia/Baghdad" }).slice(0, 16);
}

// The event's orders as a CSV file: one row per product, Excel opens it in Arabic too.
export function eventOrdersCsv(orders) {
  const lines = [
    [
      "Order number",
      "Store",
      "Product",
      "Size",
      "Colour",
      "Pieces",
      "Price (IQD)",
      "Order's event products (IQD)",
      "Placed (Baghdad)",
      "Status"
    ]
  ];
  for (const order of orders) {
    for (const product of order.products) {
      lines.push([
        order.reference,
        order.storeName,
        product.name,
        product.size ?? "",
        product.color ?? "",
        product.pieces,
        product.priceIqd ?? "",
        order.productsIqd,
        placedAt(order.createdAt, true),
        order.status
      ]);
    }
  }
  return "\ufeff" + lines.map((line) => line.map(csvField).join(",")).join("\r\n") + "\r\n";
}

const iqd = (amount) => `${Number(amount).toLocaleString("en-US")} IQD`;

function cell(row, text) {
  const element = row.insertCell();
  element.textContent = text;
  return element;
}

function actionButton(parent, text, label, onClick, danger = false) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = danger ? "table-action danger" : "table-action";
  element.textContent = text;
  element.setAttribute("aria-label", label);
  element.addEventListener("click", onClick);
  parent.append(element);
  return element;
}

// The admin Events page (backend/admin_events.py): make an event such as Christmas, then
// approve or refuse the products sellers ask to show in it. A Home banner opens its page.
export class EventsView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#event-form");
    this.message = panel.querySelector("#event-message");
    this.body = panel.querySelector("#event-body");
    this.saveButton = panel.querySelector("#event-save");
    this.cancelButton = panel.querySelector("#event-cancel");
    this.review = panel.querySelector("#event-review");
    this.reviewTitle = panel.querySelector("#event-review-title");
    this.reviewStatus = panel.querySelector("#event-review-status");
    this.reviewMessage = panel.querySelector("#event-review-message");
    this.reviewBody = panel.querySelector("#event-review-body");
    this.reviewMore = panel.querySelector("#event-review-more");
    this.ordersPanel = panel.querySelector("#event-orders");
    this.ordersTitle = panel.querySelector("#event-orders-title");
    this.ordersMessage = panel.querySelector("#event-orders-message");
    this.ordersBody = panel.querySelector("#event-orders-body");
    this.ordersRequest = 0;
    // The orders shown, for Download CSV, and the event they are from.
    this.orders = [];
    this.ordersEvent = null;
    this.ordersCsv = panel.querySelector("#event-orders-csv");
    this.ordersCsv.addEventListener("click", () => this.downloadOrders());
    panel.querySelector("#event-orders-close").addEventListener("click", () => {
      this.ordersRequest += 1;
      this.ordersPanel.hidden = true;
    });
    // Where "Show more" goes on from (the last product shown), or null: all shown.
    this.next = null;
    this.requestId = 0;
    this.items = [];
    this.editing = null;
    this.reviewing = null;
    this.photoUrls = [];

    for (const [status, label] of Object.entries(LISTS)) {
      this.reviewStatus.append(new Option(label, status));
    }
    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.save();
    });
    this.cancelButton.addEventListener("click", () => this.stopEditing());
    this.reviewStatus.addEventListener("change", () => this.loadProducts());
    this.reviewMore.addEventListener("click", () => this.loadProducts({ append: true }));
  }

  open() {
    this.load();
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/events");
      if (!Array.isArray(result?.items)) throw new Error("Invalid events response.");
      this.items = result.items;
      this.render();
    } catch (error) {
      this.message.textContent = error.message || "Could not load the events.";
    }
  }

  render() {
    this.body.replaceChildren();
    if (!this.items.length) {
      const empty = this.body.insertRow().insertCell();
      empty.colSpan = 7;
      empty.textContent = "No events yet.";
    }
    for (const item of this.items) {
      const row = this.body.insertRow();
      const name = cell(row, item.nameEn);
      const arabic = document.createElement("div");
      arabic.dir = "rtl";
      arabic.textContent = item.nameAr;
      name.append(arabic);
      cell(row, `${item.startsOn} to ${item.endsOn}`);
      cell(row, STATES[item.state] ?? item.state);
      const waiting = cell(row, String(item.waiting));
      if (item.waiting) waiting.className = "event-waiting";
      cell(row, String(item.approved));
      cell(row, String(item.orders ?? 0));
      // A box inside the cell keeps the table's row line straight.
      const actions = document.createElement("div");
      actions.className = "category-actions";
      row.insertCell().append(actions);
      actionButton(actions, "Review products", `Review products for ${item.nameEn}`, () =>
        this.startReview(item)
      );
      actionButton(actions, "Orders", `Orders from ${item.nameEn}`, () => this.showOrders(item));
      actionButton(actions, "Edit", `Edit ${item.nameEn}`, () => this.edit(item));
      actionButton(actions, "Delete", `Delete ${item.nameEn}`, () => this.remove(item), true);
    }
  }

  formBody() {
    const fields = this.form.elements;
    return {
      nameEn: fields.nameEn.value.trim(),
      nameAr: fields.nameAr.value.trim(),
      startsOn: fields.startsOn.value,
      endsOn: fields.endsOn.value
    };
  }

  edit(item) {
    const fields = this.form.elements;
    this.editing = item.id;
    fields.nameEn.value = item.nameEn;
    fields.nameAr.value = item.nameAr;
    fields.startsOn.value = item.startsOn;
    fields.endsOn.value = item.endsOn;
    this.saveButton.textContent = "Save changes";
    this.cancelButton.hidden = false;
    this.message.textContent = `Editing "${item.nameEn}".`;
    fields.nameEn.focus();
  }

  stopEditing() {
    this.editing = null;
    this.form.reset();
    this.saveButton.textContent = "Add event";
    this.cancelButton.hidden = true;
    this.message.textContent = "";
  }

  async save() {
    const body = this.formBody();
    if (body.endsOn < body.startsOn) {
      this.message.textContent = "The last day can't be before the first day.";
      return;
    }
    this.saveButton.disabled = true;
    this.message.textContent = "Saving...";
    try {
      const added = !this.editing;
      await apiRequest(
        added ? "/api/admin/events" : `/api/admin/events/${encodeURIComponent(this.editing)}`,
        { method: added ? "POST" : "PUT", body }
      );
      this.stopEditing();
      await this.load();
      this.message.textContent = added
        ? "Event added. Sellers can now ask to add their products to it."
        : "Event saved.";
    } catch (error) {
      this.message.textContent = error.message || "Could not save.";
    } finally {
      this.saveButton.disabled = false;
    }
  }

  async remove(item) {
    if (
      !window.confirm(
        `Delete the event "${item.nameEn}" and the sellers' requests for it? ` +
          "Banners that open it will be hidden. It can't be brought back."
      )
    ) {
      return;
    }
    try {
      await apiRequest(`/api/admin/events/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      if (this.editing === item.id) this.stopEditing();
      if (this.reviewing?.id === item.id) {
        this.reviewing = null;
        this.review.hidden = true;
      }
      await this.load();
      this.message.textContent = "Event deleted.";
    } catch (error) {
      this.message.textContent = error.message || "Could not delete.";
    }
  }

  // The event's orders: order number, store, its event products, amount, when, status.
  async showOrders(item) {
    const requestId = ++this.ordersRequest;
    this.ordersTitle.textContent = `Orders from ${item.nameEn}`;
    this.ordersMessage.textContent = "Loading...";
    this.ordersBody.replaceChildren();
    this.orders = [];
    this.ordersEvent = item;
    this.ordersCsv.disabled = true;
    this.ordersPanel.hidden = false;
    this.ordersPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    try {
      const result = await apiRequest(`/api/admin/events/${encodeURIComponent(item.id)}/orders`);
      if (requestId !== this.ordersRequest) return;
      if (!Array.isArray(result?.items)) throw new Error("Invalid orders response.");
      this.ordersMessage.textContent = result.orders
        ? `${result.orders} ${result.orders === 1 ? "order" : "orders"}, ` +
          `${iqd(result.productsIqd)} of the event's products` +
          (result.limited ? " (the newest 1,000 products shown)." : ".")
        : "No orders from this event yet.";
      this.orders = result.items;
      this.ordersCsv.disabled = !result.items.length;
      for (const order of result.items) {
        const row = this.ordersBody.insertRow();
        cell(row, order.reference);
        cell(row, order.storeName);
        const products = row.insertCell();
        for (const product of order.products) {
          const line = document.createElement("div");
          line.dir = "auto";
          const details = [product.size, product.color].filter(Boolean).join(", ");
          line.textContent =
            `${product.name}${details ? ` (${details})` : ""} × ${product.pieces}`;
          products.append(line);
        }
        cell(row, iqd(order.productsIqd));
        cell(row, placedAt(order.createdAt));
        cell(row, order.status);
      }
    } catch (error) {
      if (requestId !== this.ordersRequest) return;
      this.ordersMessage.textContent = error.message || "Could not load the orders.";
    }
  }

  downloadOrders() {
    if (!this.orders.length) return;
    const blob = new Blob([eventOrdersCsv(this.orders)], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    const name = (this.ordersEvent?.nameEn ?? "event").replace(/[^A-Za-z0-9]+/g, "-");
    link.download = `mooda-event-orders-${name}.csv`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  startReview(item) {
    this.reviewing = item;
    this.reviewTitle.textContent = `Products for ${item.nameEn}`;
    this.reviewStatus.value = item.waiting || !item.approved ? "waiting" : "approved";
    this.review.hidden = false;
    this.loadProducts();
    this.review.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // 100 at a time; "Show more" adds the next ones.
  async loadProducts({ append = false } = {}) {
    if (!this.reviewing) return;
    const requestId = ++this.requestId;
    const status = this.reviewStatus.value;
    const params = new URLSearchParams({ status });
    if (append && this.next) {
      params.set("afterAskedAt", this.next.askedAt);
      params.set("afterStore", this.next.storeId);
      params.set("afterProduct", this.next.productId);
    }
    this.reviewMessage.textContent = "Loading...";
    this.reviewMore.disabled = true;
    try {
      const result = await apiRequest(
        `/api/admin/events/${encodeURIComponent(this.reviewing.id)}/products?${params}`
      );
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.items)) throw new Error("Invalid products response.");
      if (!append) this.clearProducts();
      this.renderProducts(result.items, status);
      this.next = result.next ?? null;
      this.reviewMore.hidden = this.next === null;
      this.showCount();
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.reviewMessage.textContent = error.message || "Could not load the products.";
    } finally {
      this.reviewMore.disabled = false;
    }
  }

  showCount() {
    const shown = this.reviewBody.rows.length;
    if (!shown) this.reviewMessage.textContent = "Nothing here.";
    else if (this.next) this.reviewMessage.textContent = `${shown} shown, oldest request first.`;
    else this.reviewMessage.textContent = "";
  }

  clearProducts() {
    for (const url of this.photoUrls) URL.revokeObjectURL(url);
    this.photoUrls = [];
    this.reviewBody.replaceChildren();
    this.next = null;
    this.reviewMore.hidden = true;
  }

  renderProducts(items, status) {
    for (const item of items) {
      const row = this.reviewBody.insertRow();
      const photo = cell(row, item.hasPhoto ? "Loading..." : "No photo");
      photo.className = "product-browse-photo";
      if (item.hasPhoto) this.showPhoto(photo, item);
      const name = cell(row, item.name);
      if (item.notShown) {
        const note = document.createElement("small");
        note.textContent = " (deleted or hidden: not in the app)";
        name.append(note);
      }
      cell(row, item.storeName);
      cell(row, iqd(item.priceIqd));
      cell(row, String(item.stock));
      const actions = document.createElement("div");
      actions.className = "category-actions";
      row.insertCell().append(actions);
      if (status !== "approved") {
        actionButton(actions, "Approve", `Approve ${item.name}`, () =>
          this.decide(item, "approve", row)
        );
      }
      if (status !== "refused") {
        actionButton(
          actions,
          status === "approved" ? "Take out" : "Refuse",
          `${status === "approved" ? "Take out" : "Refuse"} ${item.name}`,
          () => this.decide(item, "refuse", row),
          true
        );
      }
    }
  }

  async showPhoto(target, item) {
    try {
      const blob = await apiRequest(
        `/api/admin/products/${encodeURIComponent(item.storeId)}/` +
          `${encodeURIComponent(item.productId)}/photo`,
        { responseType: "blob" }
      );
      const url = URL.createObjectURL(blob);
      this.photoUrls.push(url);
      const image = document.createElement("img");
      image.src = url;
      image.alt = "";
      target.replaceChildren(image);
    } catch {
      target.textContent = "Photo not loaded";
    }
  }

  // The product leaves this list; the rest stay as they are, with what "Show more" added.
  async decide(item, decision, row) {
    this.reviewMessage.textContent = "Saving...";
    try {
      await apiRequest(
        `/api/admin/events/${encodeURIComponent(this.reviewing.id)}/products/` +
          `${encodeURIComponent(item.storeId)}/${encodeURIComponent(item.productId)}`,
        { method: "POST", body: { decision } }
      );
      const image = row.querySelector("img");
      if (image) URL.revokeObjectURL(image.src);
      row.remove();
      if (!this.reviewBody.rows.length && this.next) await this.loadProducts();
      await this.load();
      this.reviewMessage.textContent =
        decision === "approve" ? `"${item.name}" approved.` : `"${item.name}" refused.`;
    } catch (error) {
      this.reviewMessage.textContent = error.message || "Could not save.";
    }
  }
}

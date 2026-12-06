import { apiRequest } from "../api.js";
import { fillTimeline, iqd, waitingDays, when } from "./customers-view.js";

function cell(row, text) {
  const element = row.insertCell();
  element.textContent = text;
  return element;
}

// The admin Orders page (backend/admin_orders.py): an order by its reference in every store
// (each store numbers its own orders). Click an order for where it goes and its timeline.
export class OrdersView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#order-lookup");
    this.message = panel.querySelector("#order-lookup-message");
    this.body = panel.querySelector("#order-lookup-body");
    this.requestId = 0;
    this.result = null;
    this.openOrder = null;

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.find();
    });
  }

  async find() {
    const reference = this.form.elements.reference.value.trim();
    if (!reference) {
      this.message.textContent = "Type a reference, like ORD-1038 or 1038.";
      return;
    }
    const requestId = ++this.requestId;
    this.message.textContent = "Searching...";
    try {
      const result = await apiRequest(`/api/admin/orders?${new URLSearchParams({ reference })}`);
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.orders)) throw new Error("Invalid orders response.");
      this.result = result;
      this.openOrder = result.orders.length === 1 ? this.key(result.orders[0]) : null;
      this.render();
      const count = result.orders.length;
      this.message.textContent = count
        ? `${result.reference}: in ${count} store${count === 1 ? "" : "s"}.`
        : `No store has an order ${result.reference}.`;
      if (count === 1) this.loadTimeline(result.orders[0]);
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not search.";
    }
  }

  key(order) {
    return `${order.storeId}/${order.reference}`;
  }

  render() {
    this.body.replaceChildren();
    const { orders, storeOwners } = this.result;
    if (!orders.length) {
      const empty = this.body.insertRow().insertCell();
      empty.colSpan = 7;
      empty.textContent = "No orders.";
    }
    for (const order of orders) {
      const key = this.key(order);
      const row = this.body.insertRow();
      row.className = "customer-order";
      row.tabIndex = 0;
      row.setAttribute("role", "button");
      row.setAttribute("aria-expanded", String(this.openOrder === key));
      cell(row, when(order.placedAt));

      const store = row.insertCell();
      const storeName = document.createElement("span");
      storeName.dir = "auto";
      storeName.textContent = order.storeName;
      store.append(storeName);
      for (const email of storeOwners?.[order.storeId] ?? []) {
        const link = document.createElement("a");
        link.className = "customer-store-email";
        link.href = `mailto:${email}?subject=${encodeURIComponent(`Order ${order.reference}`)}`;
        link.textContent = email;
        store.append(link);
      }

      const statusText = order.status ?? "—";
      const status = cell(row, order.deletedAt ? `${statusText} (deleted by the store)` : statusText);
      if (order.deliveredAt) status.title = `Delivered ${when(order.deliveredAt)}`;
      if (order.cancelledAt) status.title = `Cancelled ${when(order.cancelledAt)}`;
      const days = order.deletedAt ? null : waitingDays(order);
      if (days !== null) {
        const badge = document.createElement("span");
        badge.className = "customer-waiting-badge";
        badge.textContent = `Waiting ${days} days`;
        status.append(badge);
      }
      cell(row, `${order.customer || "—"} · ${order.phone || "—"}`).dir = "auto";
      cell(row, order.products || "—").dir = "auto";
      cell(
        row,
        `${iqd((order.productValueIqd ?? 0) + (order.deliveryFeeIqd ?? 0))} ` +
          `(${iqd(order.deliveryFeeIqd)} delivery)`
      );
      cell(row, order.source === "app" ? "Mooda app" : "Seller site");

      const toggle = () => this.toggle(order);
      row.addEventListener("click", (event) => {
        if (event.target.closest("a")) return;
        toggle();
      });
      row.addEventListener("keydown", (event) => {
        if (event.target !== row || (event.key !== "Enter" && event.key !== " ")) return;
        event.preventDefault();
        toggle();
      });
      if (this.openOrder === key) {
        const holder = document.createElement("tr");
        holder.className = "customer-timeline-row";
        row.after(holder);
        const space = holder.insertCell();
        space.colSpan = 7;
        fillTimeline(space, order);
      }
    }
  }

  toggle(order) {
    const key = this.key(order);
    if (this.openOrder === key) {
      this.openOrder = null;
      this.render();
      return;
    }
    this.openOrder = key;
    this.loadTimeline(order);
  }

  async loadTimeline(order) {
    const key = this.key(order);
    order.timeline = null;
    this.render();
    try {
      const params = new URLSearchParams({ storeId: order.storeId, reference: order.reference });
      const result = await apiRequest(`/api/admin/customers/orders/timeline?${params}`);
      if (!Array.isArray(result?.items)) throw new Error("Invalid timeline response.");
      order.timeline = result.items;
    } catch (error) {
      order.timeline = error.message || "Could not load the timeline.";
    }
    if (this.openOrder === key) this.render();
  }
}

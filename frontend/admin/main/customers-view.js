import { apiRequest } from "../api.js";

const when = (iso) =>
  iso ? new Date(iso).toLocaleString("en-GB", { timeZone: "Asia/Baghdad" }) : "—";
const day = (iso) =>
  iso
    ? new Date(iso).toLocaleDateString("en-GB", {
        timeZone: "Asia/Baghdad",
        day: "numeric",
        month: "short",
        year: "numeric"
      })
    : "—";
const iqd = (value) => `${Number(value ?? 0).toLocaleString("en-US")} IQD`;

function cell(row, text) {
  const element = row.insertCell();
  element.textContent = text;
  return element;
}

function emptyRow(body, columns, text) {
  const element = body.insertRow().insertCell();
  element.colSpan = columns;
  element.textContent = text;
}

// The admin Customers page (backend/admin_customers.py): find an app customer by phone or
// name, see their orders in every store, block or unblock them, or delete their account when
// they ask Mooda to.
export class CustomersView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#customer-search");
    this.message = panel.querySelector("#customer-search-message");
    this.results = panel.querySelector("#customer-results-body");
    this.detail = panel.querySelector("#customer-detail");
    this.detailMessage = panel.querySelector("#customer-detail-message");
    this.blockForm = panel.querySelector("#customer-block-form");
    this.requestId = 0;
    this.customer = null;

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.search();
    });
    this.blockForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this.block();
    });
    panel.querySelector("#customer-unblock").addEventListener("click", () => this.unblock());
    panel.querySelector("#customer-delete").addEventListener("click", () => this.remove());
    panel.querySelector("#customer-close").addEventListener("click", () => {
      this.detail.hidden = true;
      this.customer = null;
    });
  }

  async search() {
    const q = this.form.elements.q.value.trim();
    if (q.length < 2) {
      this.message.textContent = "Type at least 2 letters or 4 digits.";
      return;
    }
    const requestId = ++this.requestId;
    this.message.textContent = "Searching...";
    try {
      const result = await apiRequest(`/api/admin/customers?${new URLSearchParams({ q })}`);
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.items)) throw new Error("Invalid customers response.");
      this.renderResults(result.items);
      this.message.textContent = result.items.length
        ? `${result.items.length} found${result.items.length === 20 ? " (the newest 20)" : ""}.`
        : "No customer found. Try fewer digits, or the name.";
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not search.";
    }
  }

  renderResults(items) {
    this.results.replaceChildren();
    if (!items.length) emptyRow(this.results, 5, "No customers.");
    for (const customer of items) {
      const row = this.results.insertRow();
      row.className = "customer-result";
      row.tabIndex = 0;
      row.setAttribute("role", "button");
      cell(row, customer.name || "(no name yet)").dir = "auto";
      cell(row, customer.phone).dir = "ltr";
      cell(row, day(customer.joinedAt));
      cell(row, String(customer.orders));
      cell(row, customer.blocked ? "Blocked" : "Active").className = customer.blocked
        ? "customer-blocked-text"
        : "";
      const open = () => this.open(customer.id);
      row.addEventListener("click", open);
      row.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        open();
      });
    }
  }

  async open(customerId) {
    const requestId = ++this.requestId;
    this.detail.hidden = false;
    this.detailMessage.textContent = "Loading the customer...";
    try {
      const customer = await apiRequest(`/api/admin/customers/${encodeURIComponent(customerId)}`);
      if (requestId !== this.requestId) return;
      if (!Array.isArray(customer?.orders)) throw new Error("Invalid customer response.");
      this.customer = customer;
      this.detailMessage.textContent = "";
      this.renderDetail();
      this.detail.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.detailMessage.textContent = error.message || "Could not load the customer.";
    }
  }

  renderDetail() {
    const customer = this.customer;
    const field = (id, text) => {
      this.panel.querySelector(id).textContent = text;
    };
    field("#customer-name", customer.name || "(no name yet)");
    field("#customer-phone", customer.phone);
    field("#customer-joined", when(customer.joinedAt));
    field("#customer-last-seen", when(customer.lastSeenAt));
    field("#customer-phones", String(customer.signedInPhones));

    const blocked = customer.blocked;
    const banner = this.panel.querySelector("#customer-blocked");
    banner.hidden = !blocked;
    if (blocked) {
      banner.textContent =
        `Blocked on ${when(blocked.at)}${blocked.by ? ` by ${blocked.by}` : ""}: ${blocked.reason}. ` +
        "This number can't get a sign-in code or use the app.";
    }
    this.blockForm.hidden = Boolean(blocked);
    this.blockForm.reset();
    this.panel.querySelector("#customer-unblock").hidden = !blocked;
    this.panel.querySelector("#customer-delete").hidden = Boolean(blocked);

    const orders = customer.orders;
    field(
      "#customer-orders-title",
      `Orders (${orders.length}${orders.length === 200 ? ", the newest 200" : ""})`
    );
    const body = this.panel.querySelector("#customer-orders-body");
    body.replaceChildren();
    if (!orders.length) emptyRow(body, 7, "No orders yet.");
    for (const order of orders) {
      const row = body.insertRow();
      cell(row, when(order.placedAt));
      cell(row, order.storeName).dir = "auto";
      cell(row, order.reference);
      const status = cell(row, order.status ?? "—");
      if (order.deliveredAt) status.title = `Delivered ${when(order.deliveredAt)}`;
      if (order.cancelledAt) status.title = `Cancelled ${when(order.cancelledAt)}`;
      cell(row, order.products || "—").dir = "auto";
      cell(
        row,
        `${iqd((order.productValueIqd ?? 0) + (order.deliveryFeeIqd ?? 0))} ` +
          `(${iqd(order.deliveryFeeIqd)} delivery)`
      );
      cell(row, order.source === "app" ? "Mooda app" : "Seller site");
      const address = [order.area, order.address].filter(Boolean).join(" · ");
      if (address) row.title = `${order.customer} · ${order.phone} · ${address}`;
    }
  }

  async act(path, body, doneText) {
    const customer = this.customer;
    if (!customer) return false;
    const buttons = this.detail.querySelectorAll("button");
    buttons.forEach((button) => {
      button.disabled = true;
    });
    this.detailMessage.textContent = "Saving...";
    try {
      await apiRequest(`/api/admin/customers/${encodeURIComponent(customer.id)}/${path}`, {
        method: "POST",
        body
      });
      this.detailMessage.textContent = doneText;
      return true;
    } catch (error) {
      this.detailMessage.textContent = error.message || "Could not save.";
      return false;
    } finally {
      buttons.forEach((button) => {
        button.disabled = false;
      });
    }
  }

  async block() {
    const reason = this.blockForm.elements.reason.value.trim();
    if (reason.length < 3) {
      this.detailMessage.textContent = "Write why (for example: 4 fake orders refused at the door).";
      return;
    }
    if (
      !window.confirm(
        `Block ${this.customer.phone}? They are signed out at once and can't get a sign-in code.`
      )
    ) {
      return;
    }
    if (await this.act("block", { reason }, "Blocked.")) await this.refresh();
  }

  async unblock() {
    if (!window.confirm(`Unblock ${this.customer.phone}? They can sign in again.`)) return;
    if (await this.act("unblock", undefined, "Unblocked.")) await this.refresh();
  }

  async remove() {
    if (
      !window.confirm(
        `Delete the account of ${this.customer.phone} for good? Their name, phone and ` +
          "Favorites are removed and they are signed out. Their past orders stay with the " +
          "stores. This can't be undone."
      )
    ) {
      return;
    }
    if (await this.act("delete", undefined, "")) {
      this.detail.hidden = true;
      this.customer = null;
      this.message.textContent = "Account deleted.";
      if (this.form.elements.q.value.trim().length >= 2) await this.search();
    }
  }

  async refresh() {
    const text = this.detailMessage.textContent;
    await this.open(this.customer.id);
    this.detailMessage.textContent = text;
    if (this.form.elements.q.value.trim().length >= 2) await this.search();
  }
}

// The Customers page: who ordered, how often and how much (GET /api/store/customers).
// Clicking a customer shows their orders underneath; an order opens its details.
import { sellerApi } from "../api.js";
import { emptyRow, formatIqd, showMessage } from "./helpers.js";
import { makeRowOpenDetails } from "./order-details.js";

const COLUMNS = 6;
const shortDate = (value) =>
  value
    ? new Date(value).toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric"
      })
    : "—";
const percent = (part, whole) => (whole ? Math.round((part / whole) * 100) : 0);

function cell(row, text, className) {
  const element = row.insertCell();
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

export const customerMethods = {
  customersQuery(offset) {
    const params = new URLSearchParams({
      offset: String(offset),
      period: document.querySelector("#customers-period").value,
      sort: document.querySelector("#customers-sort").value,
      repeat: String(document.querySelector("#customers-repeat").checked)
    });
    return `/api/store/customers?${params}`;
  },

  async loadCustomers({ append = false } = {}) {
    const offset = append ? this.customersNextOffset : 0;
    if (offset == null) return;
    const requestId = (this.customersRequestId ?? 0) + 1;
    this.customersRequestId = requestId;
    const body = document.querySelector("#customers-body");
    if (!append) {
      this.customers = [];
      this.openCustomerKey = null;
      body.replaceChildren();
      emptyRow(body, COLUMNS, "Loading customers...");
      document.querySelector("#customers-more").hidden = true;
    }

    try {
      const page = await sellerApi.request(this.customersQuery(offset));
      if (requestId !== this.customersRequestId) return;
      if (!Array.isArray(page?.items) || !page.summary) {
        throw new Error("Invalid customers response.");
      }
      this.customers = append ? [...this.customers, ...page.items] : page.items;
      this.customersNextOffset = page.nextOffset;
      showMessage("#customers-message", "");
      this.renderCustomerSummary(page.summary);
      this.renderCustomers();
    } catch (error) {
      if (requestId !== this.customersRequestId) return;
      if (!append) body.replaceChildren();
      showMessage("#customers-message", error.message || "Could not load customers.", true);
    }
  },

  renderCustomerSummary({ customers, repeatCustomers, spentIqd, repeatSpentIqd }) {
    document.querySelector("#customers-count").textContent = customers.toLocaleString("en-US");
    document.querySelector("#customers-repeat-count").textContent =
      repeatCustomers.toLocaleString("en-US");
    document.querySelector("#customers-repeat-note").textContent =
      `${percent(repeatCustomers, customers)}% ordered 2 times or more`;
    document.querySelector("#customers-repeat-share").textContent =
      `${percent(repeatSpentIqd, spentIqd)}%`;
    document.querySelector("#customers-repeat-share-note").textContent =
      `${formatIqd(repeatSpentIqd)} of ${formatIqd(spentIqd)} delivered`;
  },

  renderCustomers() {
    const body = document.querySelector("#customers-body");
    body.replaceChildren();
    if (!this.customers.length) {
      emptyRow(
        body,
        COLUMNS,
        document.querySelector("#customers-repeat").checked
          ? "No repeat customers in this period yet."
          : "No customers in this period yet."
      );
    }
    for (const customer of this.customers) {
      const row = body.insertRow();
      row.className = "order-row-clickable customer-row";
      row.tabIndex = 0;
      row.setAttribute("role", "button");
      row.setAttribute("aria-expanded", String(this.openCustomerKey === customer.key));
      cell(row, customer.name || "—").dir = "auto";
      cell(row, customer.phone || "—").dir = "ltr";
      cell(row, String(customer.orders), customer.orders >= 2 ? "customer-repeat" : "");
      cell(row, formatIqd(customer.spentIqd));
      cell(row, shortDate(customer.firstOrderAt));
      cell(row, shortDate(customer.lastOrderAt));
      const toggle = () => this.toggleCustomerOrders(customer);
      row.addEventListener("click", toggle);
      row.addEventListener("keydown", (event) => {
        if (event.target !== row || (event.key !== "Enter" && event.key !== " ")) return;
        event.preventDefault();
        toggle();
      });
      if (this.openCustomerKey === customer.key) this.renderCustomerOrders(row, customer);
    }
    document.querySelector("#customers-more").hidden = this.customersNextOffset == null;
  },

  async toggleCustomerOrders(customer) {
    if (this.openCustomerKey === customer.key) {
      this.openCustomerKey = null;
      this.renderCustomers();
      return;
    }
    this.openCustomerKey = customer.key;
    customer.loadedOrders = null;
    this.renderCustomers();
    try {
      const page = await sellerApi.request(
        `/api/store/customers/orders?${new URLSearchParams({ key: customer.key })}`
      );
      if (!Array.isArray(page?.items)) throw new Error("Invalid orders response.");
      customer.loadedOrders = page.items;
    } catch (error) {
      customer.loadedOrders = error.message || "Could not load the orders.";
    }
    if (this.openCustomerKey === customer.key) this.renderCustomers();
  },

  // The customer's orders, in a row under theirs.
  renderCustomerOrders(customerRow, customer) {
    const holder = document.createElement("tr");
    holder.className = "customer-orders-row";
    customerRow.after(holder);
    const space = holder.insertCell();
    space.colSpan = COLUMNS;

    const orders = customer.loadedOrders;
    if (orders == null || typeof orders === "string") {
      space.textContent = orders ?? "Loading orders...";
      return;
    }
    const table = document.createElement("table");
    table.className = "customer-orders";
    const head = table.createTHead().insertRow();
    for (const title of ["Order", "Placed", "Status", "Products total"]) {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = title;
      head.append(th);
    }
    const body = table.createTBody();
    for (const order of orders) {
      const row = body.insertRow();
      cell(row, order.reference);
      cell(row, shortDate(order.createdAt));
      cell(row, order.status ?? "—");
      cell(row, formatIqd(order.productValueIqd ?? 0));
      makeRowOpenDetails(row, order);
    }
    if (!orders.length) emptyRow(body, 4, "No orders.");
    space.append(table);
  }
};

export function bindCustomers(portal) {
  // Fresh numbers each time the page is opened.
  document
    .querySelector('[data-page="customers"]')
    .addEventListener("click", () => portal.loadCustomers());
  for (const selector of ["#customers-period", "#customers-sort", "#customers-repeat"]) {
    document.querySelector(selector).addEventListener("change", () => portal.loadCustomers());
  }
  const more = document.querySelector("#customers-more");
  more.addEventListener("click", async () => {
    more.disabled = true;
    try {
      await portal.loadCustomers({ append: true });
    } finally {
      more.disabled = false;
    }
  });
}

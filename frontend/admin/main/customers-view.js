import { apiRequest } from "../api.js";

export const when = (iso) =>
  iso ? new Date(iso).toLocaleString("en-GB", { timeZone: "Asia/Baghdad" }) : "—";
// The year only when it isn't this year (Baghdad time).
const yearOf = (date) =>
  date.toLocaleDateString("en-GB", { timeZone: "Asia/Baghdad", year: "numeric" });
const yearIfOld = (date) => (yearOf(date) === yearOf(new Date()) ? {} : { year: "numeric" });
// "20 Dec" (or "20 Dec 2025").
const day = (iso) => {
  if (!iso) return "—";
  const date = new Date(iso);
  return date.toLocaleDateString("en-GB", {
    timeZone: "Asia/Baghdad",
    day: "numeric",
    month: "short",
    ...yearIfOld(date)
  });
};
// "18 Dec, 17:20" (or "18 Dec 2025, 17:20"), Baghdad time. Also used by orders-view.js.
export function shortWhen(iso) {
  if (!iso) return "—";
  const time = new Date(iso).toLocaleTimeString("en-GB", {
    timeZone: "Asia/Baghdad",
    hour: "2-digit",
    minute: "2-digit"
  });
  return `${day(iso)}, ${time}`;
}
export const iqd = (value) => `${Number(value ?? 0).toLocaleString("en-US")} IQD`;

// A customer's tier (backend/customer_tiers.py): from their delivered app orders.
const TIER_NAMES = { bronze: "Bronze", silver: "Silver", gold: "Gold" };
export function tierName(tier) {
  return TIER_NAMES[tier] ?? "No tier yet";
}

// The coupons a customer used, from their orders (cancelled ones left out): each code once,
// such as "EID10 (Mooda) × 2, 8,000 IQD off; SUNNY5 × 1, 2,500 IQD off". Orders past the
// newest 200 are not counted.
export function couponsUsedText(orders) {
  const used = new Map();
  for (const order of orders) {
    if (!order.coupon || order.status === "Cancelled") continue;
    const name = `${order.coupon.code}${order.coupon.fromMooda ? " (Mooda)" : ""}`;
    const total = used.get(name) ?? { orders: 0, discount: 0 };
    total.orders += 1;
    total.discount += order.coupon.discountIqd ?? 0;
    used.set(name, total);
  }
  if (!used.size) return "None";
  return [...used]
    .map(([name, total]) => `${name} × ${total.orders}, ${iqd(total.discount)} off`)
    .join("; ");
}

// An order still New, Confirmed or With courier this many days after it was placed is waiting.
const WAIT_DAYS = 2;
const OPEN = new Set(["New", "Confirmed", "With courier"]);
const DAY_MS = 24 * 60 * 60 * 1000;
// Whole days since the order was placed, when it is open and older than WAIT_DAYS; else null.
export function waitingDays(order) {
  if (!OPEN.has(order.status) || !order.placedAt) return null;
  const waited = Date.now() - new Date(order.placedAt).getTime();
  return waited > WAIT_DAYS * DAY_MS ? Math.floor(waited / DAY_MS) : null;
}

// An exchange request's status (backend/order_exchanges.py), as shown here.
const EXCHANGE_STATUS = {
  requested: "Waiting for the store",
  accepted: "Accepted",
  declined: "Declined",
  cancelled: "Withdrawn by the customer"
};

function subLine(element, text) {
  const line = document.createElement("div");
  line.className = "customer-sub";
  line.dir = "auto";
  line.textContent = text;
  element.append(line);
}

// "1 × Dress: Black, size M → Black, size L", each name in its own direction, so an Arabic
// one doesn't turn the line (and its arrow) around.
function appendExchangeItem(element, item) {
  const line = document.createElement("div");
  const name = (text) => {
    const part = document.createElement("bdi");
    part.textContent = text;
    return part;
  };
  line.append(`${item.quantity} × `, name(item.name), ": ", name(item.from), " → ", name(item.to));
  element.append(line);
}

function cell(row, text, className = "") {
  const element = row.insertCell();
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

// An order's total, its delivery fee under it, and the coupon it used (if any). Also used by
// orders-view.js.
export function fillTotal(element, order) {
  element.classList.add("customer-figures");
  const total = document.createElement("div");
  total.textContent = iqd((order.productValueIqd ?? 0) + (order.deliveryFeeIqd ?? 0));
  const delivery = document.createElement("div");
  delivery.className = "customer-sub";
  delivery.textContent = `${iqd(order.deliveryFeeIqd)} delivery`;
  element.append(total, delivery);
  if (order.coupon) {
    const coupon = document.createElement("div");
    coupon.className = "customer-sub";
    coupon.textContent =
      `Coupon ${order.coupon.code}${order.coupon.fromMooda ? " (Mooda)" : ""}, ` +
      `${iqd(order.coupon.discountIqd)} off`;
    element.append(coupon);
  }
}

// The store's Owners' emails, cut short, each a mail link about the order. Also used by
// orders-view.js.
export function appendStoreEmails(element, emails, reference) {
  for (const email of emails ?? []) {
    const link = document.createElement("a");
    link.className = "customer-store-email";
    link.href = `mailto:${email}?subject=${encodeURIComponent(`Order ${reference}`)}`;
    link.title = email;
    link.textContent = email;
    element.append(link);
  }
}

function emptyRow(body, columns, text) {
  const element = body.insertRow().insertCell();
  element.colSpan = columns;
  element.textContent = text;
}

// Where the order goes, then each step from the store's activity log. order.timeline: the
// steps, null while loading, or the error text. Also used by orders-view.js.
export function fillTimeline(space, order) {
  const to = document.createElement("p");
  to.className = "customer-timeline-to";
  to.dir = "auto";
  to.textContent =
    `Deliver to: ${order.customer || "—"} · ${order.phone || "—"} · ` +
    [order.area, order.address].filter(Boolean).join(" · ");
  space.append(to);

  const steps = order.timeline;
  if (steps == null || typeof steps === "string") {
    space.append(steps ?? "Loading the timeline...");
    return;
  }
  if (!steps.length) {
    space.append("No steps in the activity log (it may have been cleared).");
    return;
  }
  const list = document.createElement("ol");
  list.className = "customer-timeline";
  for (const step of steps) {
    const item = document.createElement("li");
    const time = document.createElement("span");
    time.className = "customer-timeline-time";
    time.textContent = shortWhen(step.at);
    const what = document.createElement("span");
    what.dir = "auto";
    what.textContent = `${step.action}: ${step.details}`;
    const who = document.createElement("small");
    who.textContent = `by ${step.by}`;
    item.append(time, what, who);
    list.append(item);
  }
  space.append(list);
}

// The admin Customers page (backend/admin_customers.py): find an app customer by phone or
// name, see their orders in every store, block or unblock them, or delete their account when
// they ask Mooda to.
// Why a customer is on "Customers to watch", in a line.
export function watchReasonText(reason) {
  const names = (reason.others ?? [])
    .map((other) => other.name || other.phone || "a deleted account")
    .join(", ");
  if (reason.kind === "cancelled") {
    return `${reason.cancelled} of ${reason.orders} orders cancelled or refused in 90 days`;
  }
  if (reason.kind === "phone") {
    return `Their phone signed in to ${(reason.others?.length ?? 0) + 1} accounts (also ${names})`;
  }
  if (reason.kind === "inviteUsedOnOwnPhone") {
    return `Their invite code was used by ${names}, on their own phone`;
  }
  if (reason.kind === "usedInviteOnSamePhone") {
    return `Used the invite code of ${names}, on the same phone`;
  }
  return "";
}

export class CustomersView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#customer-search");
    this.message = panel.querySelector("#customer-search-message");
    this.results = panel.querySelector("#customer-results-body");
    this.moreButton = panel.querySelector("#customer-more");
    // The list shown: its search ("" for every customer) and the customers so far.
    this.query = "";
    this.items = [];
    this.detail = panel.querySelector("#customer-detail");
    this.detailMessage = panel.querySelector("#customer-detail-message");
    this.blockForm = panel.querySelector("#customer-block-form");
    this.watchBody = panel.querySelector("#customer-watch-body");
    this.watchTitle = panel.querySelector("#customer-watch-title");
    this.watchId = 0;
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
    this.moreButton.addEventListener("click", () => this.search(true));
    panel.querySelector("#customer-unblock").addEventListener("click", () => this.unblock());
    panel.querySelector("#customer-delete").addEventListener("click", () => this.remove());
    panel.querySelector("#customer-close").addEventListener("click", () => {
      this.detail.hidden = true;
      this.customer = null;
    });
  }

  // Every customer when the page opens (an empty search), 20 at a time.
  load() {
    this.form.elements.q.value = "";
    this.search();
    this.loadWatch();
  }

  // Customers to watch (GET /api/admin/customers/watch), each with why.
  async loadWatch() {
    const watchId = ++this.watchId;
    this.watchBody.replaceChildren();
    emptyRow(this.watchBody, 3, "Loading...");
    try {
      const result = await apiRequest("/api/admin/customers/watch");
      if (watchId !== this.watchId) return;
      if (!Array.isArray(result?.items)) throw new Error("Invalid customers to watch response.");
      this.renderWatch(result.items);
    } catch (error) {
      if (watchId !== this.watchId) return;
      this.watchBody.replaceChildren();
      emptyRow(this.watchBody, 3, error.message || "Could not load customers to watch.");
    }
  }

  renderWatch(items) {
    this.watchBody.replaceChildren();
    this.watchTitle.textContent = items.length
      ? `Customers to watch (${items.length})`
      : "Customers to watch";
    if (!items.length) emptyRow(this.watchBody, 3, "No one to watch right now.");
    for (const item of items) {
      const row = this.watchBody.insertRow();
      const person = row.insertCell();
      const name = document.createElement("div");
      name.dir = "auto";
      name.textContent = item.name || "No name yet";
      const phone = document.createElement("div");
      phone.className = "customer-sub customer-figures";
      phone.dir = "ltr";
      phone.textContent = item.phone;
      person.append(name, phone);
      const why = row.insertCell();
      for (const reason of item.reasons) {
        const line = document.createElement("div");
        line.dir = "auto";
        line.textContent = watchReasonText(reason);
        why.append(line);
      }
      const actions = row.insertCell();
      actions.className = "customer-watch-actions";
      const open = document.createElement("button");
      open.type = "button";
      open.className = "table-action";
      open.textContent = "Open";
      open.addEventListener("click", () => this.open(item.id));
      const block = document.createElement("button");
      block.type = "button";
      block.className = "table-action danger";
      block.textContent = "Block";
      block.setAttribute("aria-label", `Block ${item.phone}`);
      block.addEventListener("click", () => this.blockWatched(item, block));
      actions.append(open, block);
    }
  }

  // Block from the list: the reason starts as why they are on it, and can be changed.
  async blockWatched(item, button) {
    const reason = window.prompt(
      `Block ${item.phone}? They are signed out at once and can't get a sign-in code.\n\nWhy:`,
      item.reasons.map(watchReasonText).join("; ").slice(0, 200)
    );
    if (reason === null) return;
    if (reason.trim().length < 3) {
      window.alert("Write why (for example: 4 fake orders refused at the door).");
      return;
    }
    button.disabled = true;
    try {
      await apiRequest(`/api/admin/customers/${encodeURIComponent(item.id)}/block`, {
        method: "POST",
        body: { reason: reason.trim() }
      });
      this.items = this.items.filter((customer) => customer.id !== item.id);
      this.renderResults(this.items);
      if (this.customer?.id === item.id) {
        this.detail.hidden = true;
        this.customer = null;
      }
      this.message.textContent = "Blocked. They are now in Database > All customers.";
      this.loadWatch();
    } catch (error) {
      window.alert(error.message || "Could not block.");
      button.disabled = false;
    }
  }

  // The search box's customers, newest first; `more` adds the next 20 of the same list.
  async search(more = false) {
    const q = more ? this.query : this.form.elements.q.value.trim();
    if (q.length === 1) {
      this.message.textContent = "Type at least 2 letters or 4 digits.";
      return;
    }
    const offset = more ? this.items.length : 0;
    const requestId = ++this.requestId;
    this.message.textContent = more ? "Loading more..." : q ? "Searching..." : "Loading...";
    this.moreButton.disabled = true;
    try {
      const params = new URLSearchParams({ q, offset: String(offset) });
      const result = await apiRequest(`/api/admin/customers?${params}`);
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.items)) throw new Error("Invalid customers response.");
      this.query = q;
      this.items = more ? [...this.items, ...result.items] : result.items;
      this.renderResults(this.items);
      this.moreButton.hidden = !result.more;
      const count = `${this.items.length}${result.more ? "+" : ""}`;
      this.message.textContent = !this.items.length
        ? q
          ? "No customer found. Try fewer digits, or the name."
          : "No customers yet."
        : q
          ? `${count} found`
          : `Showing ${count} customers, newest first`;
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not search.";
    } finally {
      this.moreButton.disabled = false;
    }
  }

  renderResults(items) {
    this.results.replaceChildren();
    if (!items.length) emptyRow(this.results, 6, "No customers.");
    for (const customer of items) {
      const row = this.results.insertRow();
      row.className = "customer-result";
      row.tabIndex = 0;
      row.setAttribute("role", "button");
      cell(row, customer.name || "No name yet", customer.name ? "" : "customer-muted").dir =
        "auto";
      cell(row, customer.phone, "customer-figures customer-nowrap").dir = "ltr";
      cell(row, day(customer.joinedAt), "customer-figures customer-nowrap");
      cell(row, String(customer.orders), "customer-figures customer-number");
      cell(row, tierName(customer.tier), customer.tier ? "" : "customer-muted");
      const state = document.createElement("span");
      state.className = customer.blocked ? "customer-state is-blocked" : "customer-state";
      state.textContent = customer.blocked ? "Blocked" : "Active";
      row.insertCell().append(state);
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
    field("#customer-name", customer.name || "No name yet");
    field("#customer-phone", customer.phone);
    field("#customer-joined", shortWhen(customer.joinedAt));
    const tier = this.panel.querySelector("#customer-tier");
    tier.textContent = tierName(customer.tier);
    const delivered = document.createElement("span");
    delivered.className = "customer-sub";
    const count = customer.deliveredOrders;
    delivered.textContent = `${count} delivered app ${count === 1 ? "order" : "orders"}`;
    tier.append(delivered);
    this.renderPoints(customer.points);
    field("#customer-last-seen", shortWhen(customer.lastSeenAt));
    const phones = customer.signedInPhones;
    field("#customer-phones", `${phones} ${phones === 1 ? "phone" : "phones"}`);
    field("#customer-coupons", couponsUsedText(customer.orders));

    const blocked = customer.blocked;
    const banner = this.panel.querySelector("#customer-blocked");
    banner.hidden = !blocked;
    if (blocked) {
      banner.textContent =
        `Blocked on ${shortWhen(blocked.at)}${blocked.by ? ` by ${blocked.by}` : ""}: ${blocked.reason}. ` +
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
    const waiting = orders.filter((order) => waitingDays(order) !== null).length;
    const warning = this.panel.querySelector("#customer-waiting");
    warning.hidden = !waiting;
    warning.textContent = `${waiting} order${waiting === 1 ? " is" : "s are"} still open after more than ${WAIT_DAYS} days.`;
    this.renderExchanges();
    this.openOrder = null;
    this.renderOrders();
  }

  // How many points they hold, and what those are worth at their tier.
  renderPoints(points) {
    const element = this.panel.querySelector("#customer-points");
    if (!points) {
      element.textContent = "—";
      return;
    }
    element.textContent = points.balance.toLocaleString("en-US");
    subLine(
      element,
      points.owed
        ? `Owes ${points.owed.toLocaleString("en-US")}: spent before an order was cancelled`
        : `Worth ${iqd(points.valueIqd)} (${points.iqdPerPoint} each)`
    );
  }

  // Their exchange requests in every store: waiting ones first, then the newest.
  renderExchanges() {
    const exchanges = this.customer.exchanges ?? [];
    const waiting = exchanges.filter((exchange) => exchange.status === "requested").length;
    this.panel.querySelector("#customer-exchanges-title").textContent =
      `Exchange requests (${exchanges.length}${waiting ? `, ${waiting} waiting` : ""})`;
    const body = this.panel.querySelector("#customer-exchanges-body");
    body.replaceChildren();
    if (!exchanges.length) emptyRow(body, 5, "No exchange requests.");
    for (const exchange of exchanges) {
      const row = body.insertRow();
      cell(row, shortWhen(exchange.requestedAt), "customer-figures customer-nowrap");
      const store = row.insertCell();
      const storeName = document.createElement("span");
      storeName.dir = "auto";
      storeName.textContent = exchange.storeName;
      store.append(storeName);
      appendStoreEmails(store, this.customer.storeOwners?.[exchange.storeId], exchange.reference);
      cell(row, exchange.reference, "customer-figures customer-nowrap");
      const items = row.insertCell();
      for (const item of exchange.items) appendExchangeItem(items, item);
      if (exchange.note) subLine(items, `Customer's note: ${exchange.note}`);
      const status = cell(row, EXCHANGE_STATUS[exchange.status] ?? exchange.status);
      if (exchange.answeredAt) subLine(status, shortWhen(exchange.answeredAt));
      if (exchange.declineReason) subLine(status, `Why: ${exchange.declineReason}`);
    }
  }

  renderOrders() {
    const customer = this.customer;
    const body = this.panel.querySelector("#customer-orders-body");
    body.replaceChildren();
    if (!customer.orders.length) emptyRow(body, 7, "No orders yet.");
    for (const order of customer.orders) {
      const key = `${order.storeId}/${order.reference}`;
      const row = body.insertRow();
      row.className = "customer-order";
      row.tabIndex = 0;
      row.setAttribute("role", "button");
      row.setAttribute("aria-expanded", String(this.openOrder === key));
      cell(row, shortWhen(order.placedAt), "customer-figures customer-nowrap");

      // The store, and its Owners' emails to contact it.
      const store = row.insertCell();
      const storeName = document.createElement("span");
      storeName.dir = "auto";
      storeName.textContent = order.storeName;
      store.append(storeName);
      appendStoreEmails(store, customer.storeOwners?.[order.storeId], order.reference);

      cell(row, order.reference, "customer-figures customer-nowrap");
      const status = cell(row, order.status ?? "—");
      if (order.deliveredAt) status.title = `Delivered ${shortWhen(order.deliveredAt)}`;
      if (order.cancelledAt) status.title = `Cancelled ${shortWhen(order.cancelledAt)}`;
      const days = waitingDays(order);
      if (days !== null) {
        const badge = document.createElement("span");
        badge.className = "customer-waiting-badge";
        badge.textContent = `Waiting ${days} days`;
        status.append(badge);
      }
      cell(row, order.products || "—").dir = "auto";
      fillTotal(row.insertCell(), order);
      cell(row, order.source === "app" ? "Mooda app" : "Seller site", "customer-nowrap");

      const toggle = () => this.toggleTimeline(order, key);
      row.addEventListener("click", (event) => {
        if (event.target.closest("a")) return;
        toggle();
      });
      row.addEventListener("keydown", (event) => {
        if (event.target !== row || (event.key !== "Enter" && event.key !== " ")) return;
        event.preventDefault();
        toggle();
      });
      if (this.openOrder === key) this.renderTimeline(row, order);
    }
  }

  async toggleTimeline(order, key) {
    if (this.openOrder === key) {
      this.openOrder = null;
      this.renderOrders();
      return;
    }
    this.openOrder = key;
    order.timeline = null;
    this.renderOrders();
    try {
      const params = new URLSearchParams({ storeId: order.storeId, reference: order.reference });
      const result = await apiRequest(`/api/admin/customers/orders/timeline?${params}`);
      if (!Array.isArray(result?.items)) throw new Error("Invalid timeline response.");
      order.timeline = result.items;
    } catch (error) {
      order.timeline = error.message || "Could not load the timeline.";
    }
    if (this.openOrder === key) this.renderOrders();
  }

  // Under the order: where it goes, then each step from the store's activity log.
  renderTimeline(orderRow, order) {
    const holder = document.createElement("tr");
    holder.className = "customer-timeline-row";
    orderRow.after(holder);
    const space = holder.insertCell();
    space.colSpan = 7;
    fillTimeline(space, order);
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
    if (await this.act("block", { reason }, "Blocked.")) {
      // Out of this page: blocked customers are only in Database > All customers.
      const customerId = this.customer.id;
      this.detail.hidden = true;
      this.customer = null;
      this.items = this.items.filter((item) => item.id !== customerId);
      this.renderResults(this.items);
      this.message.textContent = "Blocked. They are now in Database > All customers.";
    }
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
    const customerId = this.customer.id;
    if (await this.act("delete", undefined, "")) {
      this.detail.hidden = true;
      this.customer = null;
      // Out of the list, keeping the customers already shown.
      this.items = this.items.filter((item) => item.id !== customerId);
      this.renderResults(this.items);
      this.message.textContent = "Account deleted.";
    }
  }

  async refresh() {
    const text = this.detailMessage.textContent;
    await this.open(this.customer.id);
    this.detailMessage.textContent = text;
    // Blocked or active in the list too, keeping the customers already shown.
    const customer = this.customer;
    if (!customer) return;
    this.items = this.items.map((item) =>
      item.id === customer.id ? { ...item, blocked: Boolean(customer.blocked) } : item
    );
    this.renderResults(this.items);
  }
}

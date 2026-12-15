// A small pop-up with every detail of one order: reference, when it was placed, the
// customer's name, phone and address, its products and prices, and its status. Opened by
// clicking an order row in Orders or Back office. Nothing here changes the order; status
// changes still happen from the table's own select. Print slip prints its courier slip
// (order-slips.js).
import { exchangeItemsText } from "./exchanges.js";
import { formatIqd, lineChoiceText, orderLines } from "./helpers.js";
import { printSlips } from "./order-slips.js";

let shownOrder = null; // the order the pop-up shows, for its Print slip button

const STATUS_LABELS = {
  New: "New",
  Confirmed: "Confirmed",
  "With courier": "With courier",
  Delivered: "Delivered",
  Cancelled: "Cancelled"
};

function addRow(body, label, content) {
  const row = document.createElement("div");
  row.className = "order-detail-row";
  const term = document.createElement("span");
  term.className = "order-detail-label";
  term.textContent = label;
  const value = document.createElement("span");
  value.className = "order-detail-value";
  if (typeof content === "function") content(value);
  else value.textContent = content;
  row.append(term, value);
  body.append(row);
  return value;
}

// The app may add a Google Maps link to a pinned location at the end of the address text,
// such as "Baghdad, Karrada — street 12 https://maps.google.com/?q=33.3,44.4".
function fillAddress(value, order) {
  const text = order.address || "—";
  const match = text.match(/https:\/\/maps\.google\.com\/\?q=\S+$/);
  if (!match) {
    value.textContent = text;
    return;
  }
  value.append(text.slice(0, match.index).trim());
  value.append(document.createElement("br"));
  const link = document.createElement("a");
  link.href = match[0];
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = "View on map";
  value.append(link);
}

function fillPhone(value, order) {
  const link = document.createElement("a");
  link.href = `tel:${order.phone}`;
  link.textContent = order.phone;
  value.append(link);
}

function fillProducts(value, order) {
  const list = document.createElement("ul");
  list.className = "order-detail-products";
  orderLines(order).forEach((line) => {
    const item = document.createElement("li");
    const name = line.name ?? "Product";
    item.textContent =
      `${line.quantity} × ${name}` +
      (lineChoiceText(line) ? ` (${lineChoiceText(line)})` : "") +
      ` — ${formatIqd(line.priceIqd * line.quantity)}`;
    list.append(item);
  });
  value.append(list);
}

export function renderOrderDetails(order) {
  const dialog = document.querySelector("#order-details-dialog");
  const body = dialog.querySelector("#order-details-body");
  body.replaceChildren();
  dialog.querySelector("#order-details-title").textContent = `Order ${order.reference}`;
  shownOrder = order;
  // A cancelled order goes to no courier.
  dialog.querySelector("#order-details-print").hidden = order.status === "Cancelled";

  addRow(body, "Status", STATUS_LABELS[order.status] ?? order.status);
  addRow(body, "Placed", order.createdAt ? new Date(order.createdAt).toLocaleString("en-GB") : "—");
  addRow(body, "Where from", order.source === "app" ? "Mooda app" : "Seller site");
  addRow(body, "Customer", order.customer || "—");
  if (order.phone) addRow(body, "Phone", (value) => fillPhone(value, order));
  addRow(body, "Address", (value) => fillAddress(value, order));
  // The map pin's area in Arabic (backend/order_areas.py).
  if (order.area) {
    addRow(body, "Area", order.area).dir = "auto";
  }
  addRow(body, "Products", (value) => fillProducts(value, order));

  const subtotal = order.subtotalIqd ?? order.productValueIqd;
  addRow(body, "Products subtotal", formatIqd(subtotal));
  (order.bundles ?? []).forEach((bundle) => {
    addRow(
      body,
      `Bundle deal: buy ${bundle.minPieces}, get ${bundle.percent}% off`,
      `− ${formatIqd(bundle.discountIqd)}`
    );
  });
  if (order.discountIqd) {
    addRow(body, `Coupon (${order.coupon?.code ?? "—"})`, `− ${formatIqd(order.discountIqd)}`);
  }
  if (order.points?.discountIqd) {
    addRow(body, `Mooda points (${order.points.used})`, `− ${formatIqd(order.points.discountIqd)}`);
  }
  const moodaPays = (order.coupon?.moodaPaysIqd ?? 0) + (order.points?.moodaPaysIqd ?? 0);
  if (moodaPays) {
    addRow(body, "Mooda pays you", formatIqd(moodaPays));
  }
  addRow(body, "Products total", formatIqd(order.productValueIqd));
  if (order.freeDelivery) {
    const free = order.freeDelivery;
    addRow(
      body,
      "Delivery fee",
      free.goldTier
        ? "Free delivery (Mooda Gold customer)"
        : `Free delivery (orders of ${formatIqd(free.minimumIqd)} or more)`
    );
  } else {
    // App orders go with Mooda's delivery company: their delivery fee is Mooda's, not the
    // store's (the store gets the products total).
    addRow(
      body,
      order.source === "app" ? "Delivery fee (Mooda's delivery company)" : "Delivery fee",
      formatIqd(order.deliveryFeeIqd)
    );
  }
  addRow(body, "Customer pays", formatIqd(order.productValueIqd + order.deliveryFeeIqd));

  if (order.addressChangedAt) {
    addRow(body, "Address changed", new Date(order.addressChangedAt).toLocaleString("en-GB"));
  }
  if (order.cancelledAt) {
    addRow(body, "Cancelled", new Date(order.cancelledAt).toLocaleString("en-GB"));
  }
  if (order.rating) {
    addRow(
      body,
      "Customer's rating",
      `${order.rating.store} ★` + (order.rating.comment ? ` — "${order.rating.comment}"` : "")
    );
  }

  if (order.exchange) {
    const answer = {
      requested: "Waiting for your answer (Orders page, Exchange requests)",
      accepted: "Accepted",
      declined: "Declined",
      cancelled: "Withdrawn by the customer"
    }[order.exchange.status];
    addRow(body, "Exchange", (value) => {
      value.append(answer ?? order.exchange.status);
      for (const text of exchangeItemsText(order.exchange.items)) {
        value.append(document.createElement("br"), text);
      }
      if (order.exchange.declineReason) {
        value.append(document.createElement("br"), `"${order.exchange.declineReason}"`);
      }
    });
    if (order.exchange.status !== "declined" && order.exchange.status !== "cancelled") {
      addRow(body, "Customer pays the courier", formatIqd(order.exchange.deliveryFeeIqd));
    }
  }

  dialog.showModal();
}

export function bindOrderDetails() {
  const dialog = document.querySelector("#order-details-dialog");
  dialog.querySelector("#order-details-close").addEventListener("click", () => dialog.close());
  dialog.querySelector("#order-details-print").addEventListener("click", () => {
    dialog.close(); // the slip is printed alone, without the pop-up over it
    if (shownOrder) printSlips([shownOrder]);
  });
  // Click outside the panel (on the backdrop) closes it too.
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}

// Makes a table row open this order's details on click, except clicks on something
// interactive inside it, such as the status select.
export function makeRowOpenDetails(row, order) {
  row.classList.add("order-row-clickable");
  row.tabIndex = 0;
  row.setAttribute("role", "button");
  row.setAttribute("aria-label", `View details for order ${order.reference}`);
  const open = () => renderOrderDetails(order);
  row.addEventListener("click", (event) => {
    if (event.target.closest("select, a, button, input")) return;
    open();
  });
  row.addEventListener("keydown", (event) => {
    if (event.target !== row || (event.key !== "Enter" && event.key !== " ")) return;
    event.preventDefault();
    open();
  });
}
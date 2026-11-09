// Small helpers shared by the seller pages.

const money = new Intl.NumberFormat("en-US");

// Clothes sizes, in the order they are shown; short names for product cards.
export const sizes = ["Small", "Medium", "Large", "XLarge"];
const shortSizes = { Small: "S", Medium: "M", Large: "L", XLarge: "XL" };

export function sizeStockText(sizeStock) {
  return sizes.map((size) => `${shortSizes[size]} ${sizeStock[size]}`).join(" · ");
}

// An order's products: `lines` for an order from the Mooda app (several products, their
// names kept from when it was ordered), else the one product of a seller-site order.
export function orderLines(order) {
  return order.lines ?? [{ productId: order.productId, size: order.size, quantity: order.quantity }];
}

// "T-shirt (Medium) x 2, Cap x 1" for an order row.
export function orderItemText(portal, order) {
  return orderLines(order)
    .map((line) => {
      const name = line.name ?? portal.product(line.productId)?.name ?? "Unknown product";
      return `${name}${line.size ? ` (${line.size})` : ""} x ${line.quantity}`;
    })
    .join(", ");
}

// A page added after the rows shown, without the ones already shown (same `key`): when
// something new arrives while the list is open, it moves by one and a page can repeat a row.
export function appendNew(shown, more, key) {
  const seen = new Set(shown.map((item) => item[key]));
  return [...shown, ...more.filter((item) => !seen.has(item[key]))];
}

export const statusOptions = ["New", "Confirmed", "With courier", "Delivered", "Cancelled"];
export const settlementStatuses = new Set(["Delivered"]);
export const dayInMilliseconds = 24 * 60 * 60 * 1000;

// This computer's clock may be a little behind the server's, so something
// saved just now can look a few seconds in the future: still count it.
export const clockAllowance = 5 * 60 * 1000;

export function inLast24Hours(value) {
  const age = Date.now() - new Date(value).getTime();
  return age > -clockAllowance && age < dayInMilliseconds;
}

export function formatIqd(value) {
  return `${money.format(value)} IQD`;
}

export function paymentMismatchText(order, receivedIqd, receiptCount) {
  const difference = order.productValueIqd - receivedIqd;
  const where = receiptCount > 1 ? ` in ${receiptCount} receipts` : "";
  const gap =
    difference > 0
      ? `${formatIqd(difference)} still due`
      : `${formatIqd(-difference)} more than the order value`;
  return (
    `${order.reference}: received ${formatIqd(receivedIqd)}${where}, ` +
    `but the order value is ${formatIqd(order.productValueIqd)} (${gap}).`
  );
}

export function localDate(value) {
  const date = new Date(value);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function showMessage(selector, message, error = false) {
  const element = document.querySelector(selector);
  element.textContent = message;
  element.classList.toggle("error", error);
}

// The products' value; with a coupon, the price before it and the discount underneath.
export function fillProductValue(cell, order) {
  cell.textContent = formatIqd(order.productValueIqd);
  if (!order.discountIqd) return;
  const note = document.createElement("small");
  note.className = "coupon-note";
  const moodaPays = order.coupon?.moodaPaysIqd;
  note.textContent =
    `${formatIqd(order.subtotalIqd)} − ${formatIqd(order.discountIqd)} ` +
    `coupon ${order.coupon?.code ?? ""}` +
    (moodaPays ? ` · Mooda pays you ${formatIqd(moodaPays)}` : "");
  cell.append(note);
}

export function emptyRow(body, columns, message) {
  const cell = body.insertRow().insertCell();
  cell.colSpan = columns;
  cell.textContent = message;
}

export function addImage(container, url, fallback) {
  if (url) {
    const image = document.createElement("img");
    image.src = url;
    image.alt = "";
    container.append(image);
  } else {
    container.textContent = fallback;
  }
}

// A status dropdown for an order row (Orders and Back office).
export function orderStatusSelect(portal, order) {
  const select = document.createElement("select");
  select.setAttribute("aria-label", `Status for ${order.reference}`);
  statusOptions.forEach((status) => select.add(new Option(status, status)));
  select.value = order.status;
  select.disabled = !portal.can("orderWrite");
  select.addEventListener("change", () => portal.changeOrderStatus(order, select.value));
  return select;
}

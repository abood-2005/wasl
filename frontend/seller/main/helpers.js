// Small helpers shared by the seller pages.

const money = new Intl.NumberFormat("en-US");

// Sizes, in the order they are shown: clothes, and shoes (EU numbers, for a category whose
// size type is "shoes"); short names for product cards.
export const sizes = ["Small", "Medium", "Large", "XLarge"];
export const shoeSizes = Array.from({ length: 12 }, (_, index) => String(35 + index));
export const allSizes = [...sizes, ...shoeSizes];
const shortSizes = { Small: "S", Medium: "M", Large: "L", XLarge: "XL" };

// A product's sizes: shoe sizes or clothes sizes.
export const sizesOf = (sizeStock) =>
  sizeStock && shoeSizes[0] in sizeStock ? shoeSizes : sizes;

export function sizeStockText(sizeStock) {
  return sizesOf(sizeStock)
    .map((size) => `${shortSizes[size] ?? size} ${sizeStock[size]}`)
    .join(" · ");
}

// The colours a product can come in (the API's list, backend/store_helpers.py COLORS), in the
// order the colour picker shows them, with the swatch each one gets.
export const colorSwatches = {
  Black: "#111111",
  White: "#ffffff",
  Grey: "#9ca3af",
  Beige: "#e8d9bf",
  Brown: "#7b4b2a",
  Red: "#d62828",
  Pink: "#f4a6c0",
  Orange: "#f28c28",
  Yellow: "#f5d33b",
  Green: "#2e8b57",
  Olive: "#6b7a2e",
  Blue: "#2f6fde",
  Navy: "#1f2a5a",
  Purple: "#7a4fb5",
  Gold: "#c9a43b",
  Silver: "#c0c4cc",
  Multicolour: "conic-gradient(#d62828, #f5d33b, #2e8b57, #2f6fde, #7a4fb5, #d62828)"
};
export const colors = Object.keys(colorSwatches);

// A small round swatch of the colour, for labels and lists.
export function colorSwatch(color) {
  const swatch = document.createElement("span");
  swatch.className = "color-swatch";
  swatch.style.background = colorSwatches[color] ?? "transparent";
  swatch.setAttribute("aria-hidden", "true");
  return swatch;
}

// "Black 3 · White 0" for product cards.
export function colorStockText(colorStock) {
  return colorStock.map((entry) => `${entry.color} ${entry.stock}`).join(" · ");
}

// "Black, Large" for a line with a colour and a size; "" for neither.
export function lineChoiceText(line) {
  const say = window.moodaTranslate ?? ((text) => text);
  return [line.color, line.size].filter(Boolean).map(say).join(", ");
}

// An order's products: `lines` for an order from the Mooda app (several products, their
// names kept from when it was ordered), else the one product of a seller-site order.
export function orderLines(order) {
  return (
    order.lines ?? [
      {
        productId: order.productId,
        size: order.size,
        color: order.color,
        quantity: order.quantity
      }
    ]
  );
}

// "T-shirt (Black, Medium) x 2, Cap x 1" for an order row.
export function orderItemText(portal, order) {
  return orderLines(order)
    .map((line) => {
      const name = line.name ?? portal.product(line.productId)?.name ?? "Unknown product";
      const choice = lineChoiceText(line);
      return `${name}${choice ? ` (${choice})` : ""} x ${line.quantity}`;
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
export const dayInMilliseconds = 24 * 60 * 60 * 1000;

// This computer's clock may be a little behind the server's, so something
// saved just now can look a few seconds in the future: still count it.
export const clockAllowance = 5 * 60 * 1000;

export function inLast24Hours(value) {
  const age = Date.now() - new Date(value).getTime();
  return age > -clockAllowance && age < dayInMilliseconds;
}

export function formatIqd(value) {
  return `${money.format(value)} ${window.moodaLanguage === "ar" ? "د.ع" : "IQD"}`;
}

// A category's or governorate's name ({en, ar} from the API) in the site's language.
export function shownName(name) {
  return (window.moodaLanguage === "ar" && name?.ar) || name?.en || "";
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

// The products' value; with a coupon or Mooda points, the price before them and the
// discounts underneath, and what Mooda pays the store for them.
export function fillProductValue(cell, order) {
  cell.textContent = formatIqd(order.productValueIqd);
  const pointsOff = order.points?.discountIqd ?? 0;
  const bundleOff = order.bundleDiscountIqd ?? 0;
  if (!order.discountIqd && !pointsOff && !bundleOff) return;
  const note = document.createElement("small");
  note.className = "coupon-note";
  const parts = [];
  if (bundleOff) {
    parts.push(`${formatIqd(order.subtotalIqd)} − ${formatIqd(bundleOff)} bundle deal`);
  }
  if (order.discountIqd) {
    const before = bundleOff ? "" : `${formatIqd(order.subtotalIqd)} `;
    parts.push(
      `${before}− ${formatIqd(order.discountIqd)} coupon ${order.coupon?.code ?? ""}`
    );
  }
  if (pointsOff) {
    const before = order.discountIqd || bundleOff ? "" : `${formatIqd(order.subtotalIqd)} `;
    parts.push(`${before}− ${formatIqd(pointsOff)} for ${order.points.used} Mooda points`);
  }
  const moodaPays = (order.coupon?.moodaPaysIqd ?? 0) + (order.points?.moodaPaysIqd ?? 0);
  if (moodaPays) parts.push(`Mooda pays you ${formatIqd(moodaPays)}`);
  // Each part on its own, so the Arabic page translates each one.
  parts.forEach((text, index) => {
    if (index) note.append(" · ");
    const part = document.createElement("span");
    part.textContent = text;
    note.append(part);
  });
  cell.append(note);
}

// The delivery fee the customer pays; with free delivery (backend/free_delivery.py), "Free
// delivery" and the courier's fee, with what Mooda pays the store of it.
export function fillDeliveryFee(cell, order) {
  if (!order.freeDelivery) {
    cell.textContent = formatIqd(order.deliveryFeeIqd);
    return;
  }
  cell.textContent = "Free delivery";
  const note = document.createElement("small");
  note.className = "coupon-note";
  const courier = document.createElement("span");
  courier.textContent = `Courier: ${formatIqd(order.freeDelivery.feeIqd)}`;
  note.append(courier);
  if (order.freeDelivery.moodaPaysIqd) {
    const mooda = document.createElement("span");
    mooda.textContent = `Mooda pays you ${formatIqd(order.freeDelivery.moodaPaysIqd)}`;
    note.append(" · ", mooda);
  }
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

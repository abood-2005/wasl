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

// A day as Baghdad sees it: a "2026-12-15" day as it is, a moment in Baghdad time.
function baghdadParts(value) {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [year, month, day] = value.split("-").map(Number);
    return { year, month, day, time: "" };
  }
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Baghdad",
      year: "numeric",
      month: "numeric",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23"
    })
      .formatToParts(new Date(value))
      .map((part) => [part.type, part.value])
  );
  return {
    year: Number(parts.year),
    month: Number(parts.month),
    day: Number(parts.day),
    time: `${parts.hour}:${parts.minute}`
  };
}
const MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// The month names used in Iraq, as in shared/date-picker.js.
const MONTHS_AR = [
  "كانون الثاني",
  "شباط",
  "آذار",
  "نيسان",
  "أيار",
  "حزيران",
  "تموز",
  "آب",
  "أيلول",
  "تشرين الأول",
  "تشرين الثاني",
  "كانون الأول"
];

// "22 Dec" ("22 Dec 2025" in another year), or with `withTime` "22 Dec, 04:16"; Baghdad time,
// and the Iraqi month names in Arabic.
export function shortDate(value, withTime = false) {
  if (!value) return "—";
  const date = baghdadParts(value);
  const arabic = window.moodaLanguage === "ar";
  const thisYear = baghdadParts(new Date().toISOString()).year;
  const month = (arabic ? MONTHS_AR : MONTHS_EN)[date.month - 1];
  const text = `${date.day} ${month}${date.year === thisYear ? "" : ` ${date.year}`}`;
  return withTime && date.time ? `${text}${arabic ? " " : ", "}${date.time}` : text;
}

// A status word with a small dot before it: green when `live` (running, working, or ready to
// be paid), grey otherwise.
export function statusCell(row, text, live) {
  const status = document.createElement("span");
  status.className = live ? "discount-status is-live" : "discount-status";
  status.textContent = text;
  row.insertCell().append(status);
}

// A page's own status (Settings, Profile): a dot ("live" green, "closed" red, "" grey), the
// status, and a quieter line under it.
export function showStatus(selector, text, state, note) {
  const status = document.createElement("span");
  status.className = state ? `discount-status is-${state}` : "discount-status";
  status.textContent = text;
  const quiet = document.createElement("span");
  quiet.className = "discount-sub";
  quiet.textContent = note;
  document.querySelector(selector).replaceChildren(status, quiet);
}

// A figure with quieter lines under it.
export function linesCell(row, [first, ...rest], className = "discount-figures") {
  const cell = row.insertCell();
  cell.className = className;
  cell.textContent = first;
  for (const text of rest.filter(Boolean)) {
    const line = document.createElement("span");
    line.className = "discount-sub";
    line.textContent = text;
    cell.append(line);
  }
  return cell;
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

// The products' value, after every discount. The discounts and what Mooda pays the store
// for them are in the order's details (order-details.js), not in the table.
export function fillProductValue(cell, order) {
  cell.textContent = formatIqd(order.productValueIqd);
}

// The delivery fee the customer pays, or "Free delivery" (backend/free_delivery.py). The
// courier's fee and what Mooda pays of it are in the order's details.
export function fillDeliveryFee(cell, order) {
  cell.textContent = order.freeDelivery ? "Free delivery" : formatIqd(order.deliveryFeeIqd);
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

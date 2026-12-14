// Cash-on-delivery slips to stick on parcels: for each order, the customer's name, phone and
// address, its products, and the amount the courier collects (products + delivery fee). Printed
// from an order's details (one order) or from the Orders page (the ticked orders), on any
// printer: several slips fit on an A4 page, each kept whole, with space to cut between them.
// While printing, the page shows only the slips (style.css, body.printing-slips).
import { formatIqd, lineChoiceText, orderLines } from "./helpers.js";

// The app may end the address with a Google Maps link to a pinned location. The slip shows
// the pin's area in Arabic, such as "بغداد، المنصور، حي الاندلس" (the API looks it up a
// minute or so after the order, backend/order_areas.py), or its coordinates until then.
const MAP_LINK = /\s*https:\/\/maps\.google\.com\/\?q=(-?[\d.]+),(-?[\d.]+)\s*$/;

function part(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// A label and its value; dir="auto" so Arabic names and addresses read right to left.
function field(label, value) {
  const row = part("div", "slip-field");
  const text = part("span", "slip-value", value || "—");
  text.dir = "auto";
  row.append(part("span", "slip-label", label), text);
  return row;
}

function amountRow(label, value, className = "") {
  const row = part("div", `slip-amount ${className}`.trim());
  row.append(part("span", "", label), part("span", "", value));
  return row;
}

function slip(order, storeName) {
  const box = part("article", "slip");

  const heading = part("header", "slip-heading");
  const store = part("strong", "slip-store", storeName || "Mooda store");
  store.dir = "auto";
  const reference = part("div", "slip-reference");
  reference.append(
    part("strong", "", order.reference),
    part("small", "", order.createdAt ? new Date(order.createdAt).toLocaleDateString("en-GB") : "")
  );
  heading.append(store, reference);

  const total = (order.productValueIqd ?? 0) + (order.deliveryFeeIqd ?? 0);
  const collect = part("div", "slip-collect");
  collect.append(
    part("span", "", "Cash on delivery: collect"),
    part("strong", "", formatIqd(total))
  );

  const address = order.address ?? "";
  const pin = address.match(MAP_LINK);
  const customer = part("section", "slip-customer");
  customer.append(
    field("Customer", order.customer),
    field("Phone", order.phone),
    field("Address", pin ? address.slice(0, pin.index) : address)
  );
  if (order.area) customer.append(field("Area", order.area));
  else if (pin) customer.append(field("Map pin", `${pin[1]}, ${pin[2]}`));

  const products = part("ul", "slip-products");
  for (const line of orderLines(order)) {
    const choice = lineChoiceText(line);
    const item = part(
      "li",
      "",
      `${line.quantity} × ${line.name ?? "Product"}${choice ? ` (${choice})` : ""}`
    );
    item.dir = "auto";
    products.append(item);
  }

  const amounts = part("section", "slip-amounts");
  const subtotal = order.subtotalIqd ?? order.productValueIqd;
  amounts.append(amountRow("Products", formatIqd(subtotal)));
  if (order.bundleDiscountIqd) {
    amounts.append(amountRow("Bundle discount", `− ${formatIqd(order.bundleDiscountIqd)}`));
  }
  if (order.discountIqd) {
    amounts.append(amountRow("Coupon discount", `− ${formatIqd(order.discountIqd)}`));
  }
  if (order.points?.discountIqd) {
    amounts.append(amountRow("Points discount", `− ${formatIqd(order.points.discountIqd)}`));
  }
  amounts.append(
    amountRow("Delivery fee", order.freeDelivery ? "Free" : formatIqd(order.deliveryFeeIqd)),
    amountRow("Total to collect", formatIqd(total), "slip-total")
  );

  box.append(heading, collect, customer, products, amounts);
  return box;
}

// Prints a slip for each order that isn't cancelled; answers how many were printed.
export function printSlips(orders) {
  const printable = orders.filter((order) => order.status !== "Cancelled");
  if (!printable.length) return 0;

  const storeName =
    window.waslCloudProfile?.storeName ||
    document.querySelector("#header-store-name")?.textContent;
  const sheet = document.querySelector("#print-slips");
  sheet.replaceChildren(...printable.map((order) => slip(order, storeName)));
  document.body.classList.add("printing-slips");
  window.addEventListener(
    "afterprint",
    () => {
      document.body.classList.remove("printing-slips");
      sheet.replaceChildren();
    },
    { once: true }
  );
  window.print();
  return printable.length;
}

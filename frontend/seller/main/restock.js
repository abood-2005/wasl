import { sellerApi } from "../api.js";

// Sales and stock by product on the Analytics page (backend/store_restock.py): every
// product, deleted ones marked, with how many sold in the chosen days and how many are left
// now. A product with colours or sizes opens a pop-up with each one. Sorted and filtered
// here, without asking the API again.
const DASH = "—";
const byName = (a, b) => a.name.localeCompare(b.name);
// Products deleted for good have no date: they go last for both "Newest" and "Oldest".
const byDate = (direction) => (a, b) => {
  if (!a.createdAt || !b.createdAt) return (a.createdAt ? -1 : 0) + (b.createdAt ? 1 : 0);
  return direction * a.createdAt.localeCompare(b.createdAt);
};
const SORTS = {
  most: (a, b) => b.sold - a.sold,
  least: (a, b) => a.sold - b.sold,
  newest: byDate(-1),
  oldest: byDate(1),
  name: byName
};
const SHOWN = {
  all: () => true,
  active: (product) => !product.deleted,
  deleted: (product) => product.deleted
};

const number = (value) => (value === null || value === undefined ? DASH : String(value));

// Text the seller typed (names, SKUs): never translated.
function own(text, tag = "span") {
  const element = document.createElement(tag);
  element.setAttribute("translate", "no");
  element.textContent = text || DASH;
  return element;
}

// Colours come from the site's colour list, so the Arabic page translates them: each one in
// its own element, as the page translates whole texts only.
function colorsCell(cell, colors) {
  if (!colors.length) {
    cell.textContent = DASH;
    return;
  }
  const comma = window.moodaLanguage === "ar" ? "، " : ", ";
  colors.forEach((color, index) => {
    const name = document.createElement("span");
    name.textContent = color;
    if (index) cell.append(comma);
    cell.append(name);
  });
}

function nameCell(cell, product) {
  const name = own(product.name, "strong");
  cell.append(name);
  if (product.deleted) {
    const mark = document.createElement("span");
    mark.className = "product-sales-deleted";
    mark.textContent = "(deleted)";
    cell.append(" ", mark);
  }
}

function openDetails(product) {
  const dialog = document.querySelector("#product-sales-dialog");
  const title = document.querySelector("#product-sales-title");
  title.replaceChildren();
  nameCell(title, product);
  document.querySelector("#product-sales-sku").replaceChildren(own(product.sku));
  const body = document.querySelector("#product-sales-pieces");
  body.replaceChildren();
  for (const piece of product.pieces) {
    const row = body.insertRow();
    colorsCell(row.insertCell(), piece.color ? [piece.color] : []);
    row.insertCell().textContent = piece.size ?? DASH;
    row.insertCell().textContent = number(piece.sold);
    row.insertCell().textContent = number(piece.left);
  }
  dialog.showModal();
}

export const restockMethods = {
  async loadRestock() {
    const days = document.querySelector("#restock-days").value;
    const message = document.querySelector("#restock-message");
    message.textContent = "Loading...";
    try {
      const result = await sellerApi.request(`/api/store/restock?days=${encodeURIComponent(days)}`);
      if (!Array.isArray(result?.products)) throw new Error("Could not load the products' sales.");
      this.productSales = result.products;
      message.textContent = "";
      this.renderRestock();
    } catch (error) {
      this.productSales = [];
      this.renderRestock();
      message.textContent = error.message || "Could not load the products' sales.";
    }
  },

  renderRestock() {
    const sort = SORTS[document.querySelector("#restock-sort").value] ?? SORTS.most;
    const shown = SHOWN[document.querySelector("#restock-show").value] ?? SHOWN.all;
    const products = (this.productSales ?? [])
      .filter(shown)
      .sort((a, b) => sort(a, b) || byName(a, b));
    const body = document.querySelector("#restock-body");
    body.replaceChildren();
    for (const product of products) {
      const row = body.insertRow();
      if (product.deleted) row.className = "product-sales-gone";
      nameCell(row.insertCell(), product);
      row.insertCell().append(own(product.sku));
      colorsCell(row.insertCell(), product.colors);
      row.insertCell().textContent = number(product.sold);
      row.insertCell().textContent = number(product.left);
      if (product.pieces.length) {
        // Colours or sizes: the whole row opens them, with the mouse or the keyboard.
        row.classList.add("product-sales-open");
        row.tabIndex = 0;
        row.title = "Show each colour and size";
        row.addEventListener("click", () => openDetails(product));
        row.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            openDetails(product);
          }
        });
      }
    }
    const empty = document.querySelector("#restock-empty");
    empty.hidden = products.length > 0 || this.productSales === undefined;
  }
};

export function bindRestock(portal) {
  document
    .querySelector('[data-page="analytics"]')
    .addEventListener("click", () => portal.loadRestock());
  document.querySelector("#restock-days").addEventListener("change", () => portal.loadRestock());
  for (const id of ["#restock-sort", "#restock-show"]) {
    document.querySelector(id).addEventListener("change", () => portal.renderRestock());
  }
  const dialog = document.querySelector("#product-sales-dialog");
  document.querySelector("#product-sales-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}

import { sellerApi } from "../api.js";
import { emptyRow, formatIqd, showMessage } from "./helpers.js";

// Flash sales on the Discounts page (backend/store_flash_sales.py): a discount on one
// product for a set time, optionally only for a set number of pieces. The page lists them
// with a button to end each; the product cards on Products show a short line for theirs.
const LONGEST_HOURS = 7 * 24;
const PRICE_STEP = 250;

const pad = (number) => String(number).padStart(2, "0");
// For <input type="datetime-local">: the computer's own time.
const inputValue = (date) =>
  `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
  `T${pad(date.getHours())}:${pad(date.getMinutes())}`;

// "15/12 20:00", in Baghdad time, the same in English and Arabic.
function when(iso) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Baghdad",
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23"
    })
      .formatToParts(new Date(iso))
      .map((part) => [part.type, part.value])
  );
  return `${parts.day}/${parts.month} ${parts.hour}:${parts.minute}`;
}

// The same rule as the API (flash_sales.flash_price): `value` percent or IQD off, rounded
// down to 250 IQD.
function flashPrice(price, kind, value) {
  const cut =
    kind === "amount"
      ? Math.floor((price - value) / PRICE_STEP) * PRICE_STEP
      : Math.floor((price * (100 - value)) / 100 / PRICE_STEP) * PRICE_STEP;
  return cut > 0 && cut < price ? cut : null;
}

// Short, on the card: "−20% · Until 15/12 15:31 · 7/7 left" (the ⚡ comes from the style).
function saleLine(sale) {
  const parts = [
    sale.amountIqd ? `−${formatIqd(sale.amountIqd)}` : `−${sale.percent}%`,
    sale.state === "running" ? `Until ${when(sale.endsAt)}` : `From ${when(sale.startsAt)}`
  ];
  if (sale.quantity) parts.push(`${sale.quantity - sale.sold}/${sale.quantity} left`);
  return parts.join(" · ");
}

const STATUS_TEXT = {
  scheduled: "Not started",
  running: "Running",
  ended: "Ended",
  cancelled: "Cancelled"
};

// A sale's first five cells: product, discount, when, pieces, status (Discounts and Back
// office).
export function fillFlashSaleCells(row, sale) {
  const name = row.insertCell();
  name.textContent = sale.sku ? `${sale.productName} (${sale.sku})` : sale.productName;
  name.setAttribute("translate", "no");
  row.insertCell().textContent = sale.amountIqd
    ? `−${formatIqd(sale.amountIqd)}`
    : `−${sale.percent}%`;
  row.insertCell().textContent = `${when(sale.startsAt)} to ${when(sale.endsAt)}`;
  row.insertCell().textContent = sale.quantity
    ? `${sale.sold}/${sale.quantity} sold`
    : `${sale.sold} sold`;
  row.insertCell().textContent = STATUS_TEXT[sale.state] ?? sale.state;
}

export const flashSaleMethods = {
  async loadFlashSales() {
    try {
      const sales = await sellerApi.request("/api/store/flash-sales");
      if (!Array.isArray(sales)) return;
      this.allFlashSales = sales;
      this.flashSales = sales.filter((sale) => ["scheduled", "running"].includes(sale.state));
      showMessage("#flash-sales-message", "");
      this.renderProducts();
    } catch (error) {
      // The cards show no flash sales; the rest of the page works.
      showMessage("#flash-sales-message", error.message || "Could not load flash sales.", true);
    }
    this.renderFlashSales();
  },

  // The Discounts page's table: coming and running sales first, then the last 30 days' ended
  // ones.
  renderFlashSales() {
    const body = document.querySelector("#flash-sales-body");
    body.replaceChildren();
    document.querySelector("#show-flash-form").hidden = !this.can("productWrite");
    const sales = this.allFlashSales;
    if (!sales) {
      emptyRow(body, 6, "Loading...");
      return;
    }
    sales.forEach((sale) => {
      const row = body.insertRow();
      fillFlashSaleCells(row, sale);
      const actions = row.insertCell();
      if (this.can("productWrite") && ["scheduled", "running"].includes(sale.state)) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "table-action account-delete";
        button.textContent = sale.state === "running" ? "End" : "Cancel";
        button.addEventListener("click", () => this.endFlashSale(sale));
        actions.append(button);
      } else if (this.can("productWrite")) {
        // Ended or cancelled: it can leave this page for Back office.
        const button = document.createElement("button");
        button.type = "button";
        button.className = "table-action";
        button.textContent = "Move to back office";
        button.addEventListener("click", () => this.moveFlashSaleToBackOffice(sale, button));
        actions.append(button);
      }
    });
    if (!sales.length) emptyRow(body, 6, "No flash sales yet.");
  },

  // On a product card: a short line for its running or coming sale.
  appendFlashSale(copy, product) {
    if (product.deletedAt) return;
    const sale = (this.flashSales ?? []).find((item) => item.productId === product.id);
    if (sale) {
      const line = document.createElement("p");
      line.className = `flash-sale-line flash-sale-${sale.state}`;
      line.textContent = saleLine(sale);
      line.title =
        sale.state === "running" ? "Flash sale running" : `Flash sale until ${when(sale.endsAt)}`;
      copy.append(line);
    }
  },

  // The products a sale can be on: not deleted, priced, and without a coming or running sale.
  openFlashSaleForm() {
    const dialog = document.querySelector("#flash-sale-dialog");
    const form = document.querySelector("#flash-sale-form");
    form.reset();
    const busy = new Set((this.flashSales ?? []).map((sale) => sale.productId));
    const choices = (this.products ?? [])
      .filter((product) => !product.deletedAt && product.priceIqd > 0 && !busy.has(product.id))
      .sort((a, b) => a.name.localeCompare(b.name));
    if (!choices.length) {
      showMessage("#flash-sales-message", "No product can have a flash sale now.", true);
      return;
    }
    const select = document.querySelector("#flash-sale-product");
    select.replaceChildren(
      ...choices.map((product) => {
        const option = document.createElement("option");
        option.value = product.id;
        option.textContent = product.sku ? `${product.name} (${product.sku})` : product.name;
        return option;
      })
    );
    select.setAttribute("translate", "no");
    this.flashSaleProduct = choices[0];
    const now = new Date();
    form.elements.namedItem("startsAt").value = inputValue(now);
    form.elements.namedItem("endsAt").value = inputValue(
      new Date(now.getTime() + 24 * 60 * 60 * 1000)
    );
    showMessage("#flash-sale-message", "");
    this.showFlashKind();
    dialog.showModal();
  },

  // Percent off or IQD off: the value field's label and limits follow.
  showFlashKind() {
    const form = document.querySelector("#flash-sale-form");
    const amount = form.elements.namedItem("kind").value === "amount";
    const value = form.elements.namedItem("value");
    value.min = amount ? "250" : "5";
    value.max = amount ? "" : "90";
    value.step = amount ? "250" : "1";
    document.querySelector("#flash-sale-value-label").textContent = amount
      ? "IQD off"
      : "Percent off (5 to 90)";
    this.showFlashPrice();
  },

  showFlashPrice() {
    const product = this.flashSaleProduct;
    const form = document.querySelector("#flash-sale-form");
    const kind = form.elements.namedItem("kind").value;
    const value = Number(form.elements.namedItem("value").value);
    const price =
      product && Number.isInteger(value) && value > 0
        ? flashPrice(product.priceIqd, kind, value)
        : null;
    document.querySelector("#flash-sale-preview").textContent =
      price === null
        ? `Price now: ${formatIqd(product?.priceIqd ?? 0)}`
        : `Flash price: ${formatIqd(price)} (was ${formatIqd(product.priceIqd)})`;
  },

  async saveFlashSale(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const kind = data.get("kind") === "amount" ? "amount" : "percent";
    const value = Number(data.get("value"));
    const startsAt = new Date(String(data.get("startsAt") ?? ""));
    const endsAt = new Date(String(data.get("endsAt") ?? ""));
    const quantityText = String(data.get("quantity") ?? "").trim();
    const quantity = quantityText ? Number(quantityText) : null;
    const product = this.flashSaleProduct;

    let problem = "";
    if (kind === "percent" && (!Number.isInteger(value) || value < 5 || value > 90))
      problem = "Choose a discount from 5% to 90%.";
    else if (kind === "amount" && (!Number.isInteger(value) || value < 250))
      problem = "Enter the IQD off, 250 or more.";
    else if (flashPrice(product.priceIqd, kind, value) === null)
      problem = "This discount leaves no price. Choose a smaller discount.";
    else if (Number.isNaN(startsAt.getTime()) || Number.isNaN(endsAt.getTime()))
      problem = "Choose when it starts and ends.";
    else if (endsAt <= startsAt || endsAt <= new Date())
      problem = "The end must be after the start, and still to come.";
    else if (endsAt - startsAt > LONGEST_HOURS * 60 * 60 * 1000)
      problem = "A flash sale can last at most 7 days.";
    else if (quantity !== null && (!Number.isInteger(quantity) || quantity < 1))
      problem = "The limited quantity must be a whole number, 1 or more.";
    if (problem) {
      showMessage("#flash-sale-message", problem, true);
      return;
    }

    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    showMessage("#flash-sale-message", "Saving...");
    try {
      await sellerApi.request("/api/store/flash-sales", {
        method: "POST",
        body: {
          productId: product.id,
          ...(kind === "amount" ? { amountIqd: value } : { percent: value }),
          startsAt: startsAt.toISOString(),
          endsAt: endsAt.toISOString(),
          quantity
        }
      });
      document.querySelector("#flash-sale-dialog").close();
      await this.loadProducts();
    } catch (error) {
      showMessage("#flash-sale-message", error.message || "Could not save the flash sale.", true);
    } finally {
      button.disabled = false;
    }
  },

  async moveFlashSaleToBackOffice(sale, button) {
    button.disabled = true;
    try {
      await sellerApi.request(
        `/api/store/flash-sales/${encodeURIComponent(sale.id)}/move-to-back-office`,
        { method: "POST" }
      );
      this.allFlashSales = (this.allFlashSales ?? []).filter((item) => item.id !== sale.id);
      this.backOfficeFlashSales = null;
      this.renderFlashSales();
      showMessage("#flash-sales-message", "Moved to Back office.");
    } catch (error) {
      button.disabled = false;
      showMessage("#flash-sales-message", error.message || "Could not move the flash sale.", true);
    }
  },

  async endFlashSale(sale) {
    const question =
      sale.state === "running"
        ? `End the flash sale on ${sale.productName} now? Its price goes back to what it was.`
        : `Cancel the flash sale on ${sale.productName}?`;
    if (!window.confirm(question)) return;
    try {
      await sellerApi.request(`/api/store/flash-sales/${encodeURIComponent(sale.id)}/end`, {
        method: "POST"
      });
    } catch (error) {
      window.alert(error.message || "Could not end the flash sale.");
    }
    await this.loadProducts();
  }
};

export function bindFlashSales(portal) {
  const dialog = document.querySelector("#flash-sale-dialog");
  const form = document.querySelector("#flash-sale-form");
  form.addEventListener("submit", (event) => portal.saveFlashSale(event));
  form.elements.namedItem("kind").addEventListener("change", () => portal.showFlashKind());
  form.elements.namedItem("productId").addEventListener("change", (event) => {
    portal.flashSaleProduct = portal.product(event.currentTarget.value);
    portal.showFlashPrice();
  });
  document.querySelector("#show-flash-form").addEventListener("click", () => {
    portal.openFlashSaleForm();
  });
  document
    .querySelector('[data-page="discounts"]')
    .addEventListener("click", () => portal.loadFlashSales());
  form.elements.namedItem("value").addEventListener("input", () => portal.showFlashPrice());
  for (const id of ["#flash-sale-close", "#flash-sale-cancel"]) {
    document.querySelector(id).addEventListener("click", () => dialog.close());
  }
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}

import { sellerApi } from "../api.js";
import {
  addImage,
  allSizes,
  colorStockText,
  colorSwatch,
  colors,
  formatIqd,
  shoeSizes,
  showMessage,
  sizes,
  sizesOf,
  shownName,
  sizeStockText
} from "./helpers.js";
import {
  resetProductVideo,
  saveProductVideo,
  setupProductVideo,
  showProductVideo
} from "./product-video.js";

// Low stock: on a product's card, the total when it is under LOW_STOCK, and each size or
// colour with 1 to 6 left (one at 0 doesn't count), are shown in red.
const LOW_STOCK = 7;

// A size's or colour's count that is low: some left, but fewer than LOW_STOCK.
const lowCount = (count) => Number.isInteger(count) && count > 0 && count < LOW_STOCK;

// The most a product can cost; the API checks the same number (backend/store_products.py).
const MAX_PRICE_IQD = 10_000_000;

// On sale: a price before the sale more than today's (the app shows only these too).
const onSale = (product) =>
  Number.isInteger(product.wasPriceIqd) && product.wasPriceIqd > product.priceIqd;

// A product's place in one of Mooda's events (backend/store_events.py), as the form shows it.
export const EVENT_STATUS = {
  waiting: "Waiting for Mooda's approval",
  approved: "Approved: shown in the app while the event runs",
  refused: "Not approved by Mooda"
};

// The API shrinks photos after upload, so phone photos up to 8 MB are fine.
const maxPhotoBytes = 8 * 1024 * 1024;


// Each size's measurements, in centimetres: the API's key and the column heading.
const measurements = [
  ["length", "Length"],
  ["width", "Waist"],
  ["chest", "Chest"],
  ["sleeve", "Sleeve length"],
  ["shoulder", "Shoulder width"]
];
const measureField = (size, key) => `measure-${size}-${key}`;

// Each category's size type (GET /api/store/categories, chosen by Mooda): which sizes and
// measurements the form asks for. Unknown (no category yet): clothes sizes, all five.
let categorySizeTypes = new Map();
const TYPE_MEASUREMENTS = {
  tops: ["length", "chest", "sleeve", "shoulder"],
  trousers: ["length", "width"]
};
const sizeType = (form) =>
  categorySizeTypes.get(form.elements.namedItem("categoryId").value) ?? null;
const formSizes = (form) => (sizeType(form) === "shoes" ? shoeSizes : sizes);
const formMeasures = (form) =>
  TYPE_MEASUREMENTS[sizeType(form)] ?? measurements.map(([key]) => key);

// A stock box for every size, clothes and shoes; updateSizeFields shows the category's.
function buildSizeInputs() {
  const box = document.querySelector("#product-sizes");
  for (const size of allSizes) {
    const label = document.createElement("label");
    label.dataset.size = size;
    label.append(size, numberInput(`size${size}`, 0));
    box.append(label);
  }
}

// One row per size, one number box per measurement, in the form's table.
function buildMeasurementRows() {
  const body = document.querySelector("#product-measurements-body");
  for (const size of sizes) {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = size;
    row.append(heading);
    for (const [key, label] of measurements) {
      const cell = row.insertCell();
      cell.dataset.measure = key;
      const input = document.createElement("input");
      input.type = "number";
      input.name = measureField(size, key);
      input.min = "0.1";
      input.max = "500";
      input.step = "0.1";
      input.inputMode = "decimal";
      input.setAttribute("aria-label", `${size} ${label} (cm)`);
      cell.append(input);
    }
  }
}

function isAllowedPhoto(file) {
  return (
    ["image/png", "image/jpeg"].includes(file.type) && file.size > 0 && file.size <= maxPhotoBytes
  );
}

function photoPath(productId) {
  return `/api/store/products/${encodeURIComponent(productId)}/photo`;
}

// The address names the photo's version, so the browser keeps the photo until
// it changes instead of downloading it again on every visit.
async function loadProductPhoto(product) {
  const version = product.photoVersion ? `?v=${encodeURIComponent(product.photoVersion)}` : "";
  const photo = await sellerApi.request(`${photoPath(product.id)}${version}`, {
    responseType: "blob"
  });
  return URL.createObjectURL(photo);
}

// Product photos load only when their picture comes into view (or is about to), instead of
// every photo in the store when the site opens. A photo already loading is not asked for twice.
const loadingPhotos = new Map(); // "id:version" -> the photo's address, while it loads
const photoGroups = new Map(); // "products", "overview" -> the IntersectionObserver for that list
const waitingPictures = new WeakMap(); // picture element -> its product and initial

function photoFor(product) {
  const key = `${product.id}:${product.photoVersion ?? ""}`;
  let load = loadingPhotos.get(key);
  if (!load) {
    load = loadProductPhoto(product).finally(() => loadingPhotos.delete(key));
    loadingPhotos.set(key, load);
  }
  return load;
}

function showLoadedPhoto(picture, product, fallback) {
  photoFor(product)
    .then((url) => {
      product.imageUrl = url;
      if (picture.isConnected) {
        picture.replaceChildren();
        addImage(picture, url, fallback);
      }
    })
    .catch(() => {
      // The product's initial stays if its photo can't be loaded.
    });
}

// A list (the product grid, the Overview's top products) is being drawn again: the pictures
// it showed before are gone, so stop watching them.
export function startPhotoGroup(group) {
  photoGroups.get(group)?.disconnect();
  const observer =
    typeof IntersectionObserver === "function"
      ? new IntersectionObserver(
          (entries) => {
            for (const entry of entries) {
              if (!entry.isIntersecting) continue;
              observer.unobserve(entry.target);
              const waiting = waitingPictures.get(entry.target);
              if (waiting) showLoadedPhoto(entry.target, waiting.product, waiting.fallback);
            }
          },
          { rootMargin: "300px" }
        )
      : null;
  photoGroups.set(group, observer);
}

// The product's photo in `picture`; its initial until the photo has loaded.
export function showProductPhoto(picture, product, fallback, group) {
  if (product.imageUrl || !product.hasPhoto || product.deletedAt) {
    addImage(picture, product.imageUrl, fallback);
    return;
  }
  picture.textContent = fallback;
  const observer = photoGroups.get(group);
  if (!observer) {
    showLoadedPhoto(picture, product, fallback);
    return;
  }
  waitingPictures.set(picture, { product, fallback });
  observer.observe(picture);
}

function colorPhotoPath(productId, color) {
  return `/api/store/products/${encodeURIComponent(productId)}/colors/${encodeURIComponent(color)}/photo`;
}

// Colour photos shown in the open form, given back to the browser when it closes.
const colorThumbs = [];

function colorRows() {
  return [...document.querySelectorAll("#product-color-rows .color-row")];
}

// Each chosen colour's stock, in the order the seller chose them: with sizes, the stock of each
// size and their total; without, the colour's own number.
function readColors(form) {
  const hasSizes = form.elements.namedItem("hasSizes").checked;
  return colorRows().map((row) => {
    const color = row.dataset.color;
    const number = (name) => Number(form.elements.namedItem(name).value);
    if (!hasSizes) return { color, stock: number(`color-${color}-stock`), sizeStock: null };
    const sizeStock = Object.fromEntries(
      formSizes(form).map((size) => [size, number(`color-${color}-size-${size}`)])
    );
    const stock = Object.values(sizeStock).reduce((total, count) => total + count, 0);
    return { color, stock, sizeStock };
  });
}

function numberInput(name, value, label) {
  const input = document.createElement("input");
  input.type = "number";
  input.name = name;
  input.min = "0";
  input.step = "1";
  input.value = String(value ?? 0);
  if (label) input.setAttribute("aria-label", label);
  return input;
}

// One chosen colour in the form: its stock (or its sizes' stock) and its own photo.
function addColorRow(form, color, entry = null, product = null) {
  const row = document.createElement("div");
  row.className = "color-row";
  row.dataset.color = color;

  const heading = document.createElement("div");
  heading.className = "color-row-heading";
  const title = document.createElement("strong");
  title.append(colorSwatch(color), color);
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "text-button";
  remove.textContent = "Remove";
  remove.addEventListener("click", () => toggleColor(form, color));
  heading.append(title, remove);

  const plain = document.createElement("label");
  plain.className = "color-stock";
  plain.append("Items in stock", numberInput(`color-${color}-stock`, entry?.stock));

  const sized = document.createElement("div");
  sized.className = "color-size-grid";
  for (const size of allSizes) {
    const label = document.createElement("label");
    label.dataset.size = size;
    label.append(
      size,
      numberInput(`color-${color}-size-${size}`, entry?.sizeStock?.[size], `${color} ${size}`)
    );
    sized.append(label);
  }

  const photo = document.createElement("div");
  photo.className = "color-photo";
  const thumb = document.createElement("div");
  thumb.className = "color-photo-thumb";
  const file = document.createElement("input");
  file.type = "file";
  file.name = `color-${color}-photo`;
  file.accept = "image/png,image/jpeg";
  file.hidden = true;
  const choose = document.createElement("button");
  choose.type = "button";
  choose.className = "file-button";
  choose.textContent = "Choose photo";
  choose.addEventListener("click", () => file.click());
  const note = document.createElement("span");
  note.className = "muted";
  const version = product?.colorPhotos?.[color];
  // Every colour needs its own photo, so customers always see the colour they choose.
  note.textContent = version
    ? `${color}'s photo (choose another to change it)`
    : `Required: a photo of the product in ${color}`;
  file.addEventListener("change", () => {
    const chosen = file.files[0];
    if (!chosen) return;
    note.textContent = chosen.name;
    const url = URL.createObjectURL(chosen);
    colorThumbs.push(url);
    thumb.replaceChildren();
    addImage(thumb, url, "");
  });
  photo.append(thumb, choose, file, note);
  if (version) {
    sellerApi
      .request(`${colorPhotoPath(product.id, color)}?v=${encodeURIComponent(version)}`, {
        responseType: "blob"
      })
      .then((blob) => {
        const url = URL.createObjectURL(blob);
        colorThumbs.push(url);
        if (row.isConnected) addImage(thumb, url, "");
      })
      .catch(() => {
        // The note still says it has a photo.
      });
  }

  row.append(heading, plain, sized, photo);
  document.querySelector("#product-color-rows").append(row);
}

// The colour chips: choosing one adds its row; choosing it again (or Remove) takes it away.
function toggleColor(form, color) {
  const row = colorRows().find((item) => item.dataset.color === color);
  if (row) row.remove();
  else addColorRow(form, color);
  updateSizeFields(form);
}

function clearColorRows() {
  document.querySelector("#product-color-rows").replaceChildren();
  for (const url of colorThumbs.splice(0)) URL.revokeObjectURL(url);
}

function buildColorChoices(form) {
  const box = document.querySelector("#product-color-choices");
  for (const color of colors) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "color-chip";
    chip.dataset.color = color;
    chip.setAttribute("aria-pressed", "false");
    chip.append(colorSwatch(color), color);
    chip.addEventListener("click", () => toggleColor(form, color));
    box.append(chip);
  }
}

// With sizes on, stock is entered per size and the total is filled in, and
// every size's measurements become required. With colours on, stock (and each size's)
// is entered per colour and the totals are filled in. The category's size type decides the
// sizes (clothes or shoes), the measurements, and whether sizes are offered at all.
function updateSizeFields(form) {
  const hasSizesBox = form.elements.namedItem("hasSizes");
  const type = sizeType(form);
  const shown = formSizes(form);
  const keys = formMeasures(form);
  // "No sizes": not offered, unless the product already has them (it can be unticked).
  hasSizesBox.closest("label").hidden = type === "none" && !hasSizesBox.checked;
  document.querySelector("#product-has-sizes").textContent =
    type === "shoes"
      ? "This product has shoe sizes (35 to 46)"
      : "This product has sizes (Small, Medium, Large, XLarge)";
  for (const label of form.querySelectorAll("label[data-size]")) {
    label.hidden = !shown.includes(label.dataset.size);
  }
  for (const cell of form.querySelectorAll("#product-measurements [data-measure]")) {
    cell.hidden = !keys.includes(cell.dataset.measure);
  }
  const hasSizes = hasSizesBox.checked;
  const hasColors = form.elements.namedItem("hasColors").checked;
  document.querySelector("#product-colors").hidden = !hasColors;
  const chosen = new Set(colorRows().map((row) => row.dataset.color));
  for (const chip of document.querySelectorAll("#product-color-choices .color-chip")) {
    chip.setAttribute("aria-pressed", String(chosen.has(chip.dataset.color)));
  }
  for (const row of colorRows()) {
    row.querySelector(".color-stock").hidden = hasSizes;
    row.querySelector(".color-size-grid").hidden = !hasSizes;
  }
  const colorStock = hasColors ? readColors(form) : null;
  if (colorStock && hasSizes) {
    for (const size of shown) {
      form.elements.namedItem(`size${size}`).value = String(
        colorStock.reduce((total, entry) => total + (entry.sizeStock[size] || 0), 0)
      );
    }
  }
  document.querySelector("#product-sizes").hidden = !hasSizes || hasColors;
  const measured = hasSizes && type !== "shoes";
  document.querySelector("#product-measurements").hidden = !measured;
  // Only a size with stock needs its measurements; the others may stay empty.
  for (const size of sizes) {
    const needed = measured && Number(form.elements.namedItem(`size${size}`).value) > 0;
    for (const [key] of measurements) {
      const input = form.elements.namedItem(measureField(size, key));
      input.required = needed && keys.includes(key);
      input.placeholder = measured && !needed ? "Optional" : "";
    }
  }
  const stock = form.elements.namedItem("stock");
  stock.readOnly = hasSizes || hasColors;
  if (colorStock) {
    stock.value = String(colorStock.reduce((total, entry) => total + (entry.stock || 0), 0));
  } else if (hasSizes) {
    stock.value = String(
      shown.reduce(
        (total, size) => total + (Number(form.elements.namedItem(`size${size}`).value) || 0),
        0
      )
    );
  }
}

function uploadProductPhoto(productId, file) {
  return sellerApi.request(photoPath(productId), { method: "PUT", file, responseType: "none" });
}
// Shown after the category in the product list.
const GENDER_NAMES = { women: "Women", men: "Men", unisex: "Unisex" };

export const productMethods = {
  // The category list for the product form's menu, loaded once when the page opens.
  async loadCategories() {
    try {
      const categories = await sellerApi.request("/api/store/categories");
      if (!Array.isArray(categories)) throw new Error("Invalid categories response.");
      this.categories = categories;
      categorySizeTypes = new Map(categories.map((category) => [category.id, category.sizeType]));
    } catch {
      // The menu stays empty; saving then asks to refresh the page.
      this.categories = [];
    }

    const select = document.querySelector("#product-category");
    const chosen = select.value;
    select.replaceChildren(new Option("Choose a category", ""));
    for (const category of this.categories) {
      select.append(new Option(shownName(category.name), category.id));
    }
    select.value = chosen;
    updateSizeFields(document.querySelector("#product-form"));
    this.renderProducts();
  },

  categoryName(categoryId) {
    return shownName(this.categories.find((category) => category.id === categoryId)?.name);
  },

  // Mooda's events that haven't ended, with this store's products in each (the form's
  // "Mooda events" box and the Events page, events.js).
  async loadStoreEvents() {
    if (!this.can("productWrite")) return;
    try {
      const events = await sellerApi.request("/api/store/events");
      if (Array.isArray(events)) this.storeEvents = events;
    } catch {
      // The box stays as it was; the product form still works.
    }
  },

  renderEventChoices(product) {
    const events = this.storeEvents ?? [];
    const box = document.querySelector("#product-events");
    const list = document.querySelector("#product-event-list");
    list.replaceChildren();
    box.hidden = events.length === 0;
    for (const event of events) {
      const status = product ? event.products[product.id] : undefined;
      const row = document.createElement("label");
      row.className = "check-row product-event";
      const tick = document.createElement("input");
      tick.type = "checkbox";
      tick.dataset.eventId = event.id;
      tick.checked = status === "waiting" || status === "approved";
      // Refused: Mooda decided; taking it out and asking again isn't offered here.
      tick.disabled = status === "refused";
      const text = document.createElement("span");
      const name = document.createElement("strong");
      name.textContent = shownName({ en: event.nameEn, ar: event.nameAr });
      const days = document.createElement("small");
      days.textContent = `From ${event.startsOn} to ${event.endsOn}`;
      text.append(name, days);
      if (status) {
        const note = document.createElement("small");
        note.className = `product-event-status is-${status}`;
        note.textContent = EVENT_STATUS[status];
        text.append(note);
      }
      row.append(tick, text);
      list.append(row);
    }
  },

  // Sends the event boxes' changes for the saved product; returns an error text or null.
  async saveEventChoices(productId) {
    let failed = null;
    for (const box of document.querySelectorAll("#product-event-list input[data-event-id]")) {
      if (box.disabled) continue;
      const event = (this.storeEvents ?? []).find((item) => item.id === box.dataset.eventId);
      if (!event) continue;
      const status = event.products[productId];
      const was = status === "waiting" || status === "approved";
      if (box.checked === was) continue;
      const path =
        `/api/store/events/${encodeURIComponent(event.id)}/products/` +
        encodeURIComponent(productId);
      try {
        if (box.checked) {
          const result = await sellerApi.request(path, { method: "PUT" });
          event.products[productId] = result.status;
        } else {
          await sellerApi.request(path, { method: "DELETE", responseType: "none" });
          delete event.products[productId];
        }
      } catch (error) {
        failed ??= `${shownName({ en: event.nameEn, ar: event.nameAr })}: ${
          error.message || "Could not save."
        }`;
      }
    }
    return failed;
  },

  async loadProducts() {
    this.loadStoreEvents();
    this.loadFlashSales();
    try {
      const products = await sellerApi.request("/api/store/products");
      if (!Array.isArray(products)) throw new Error("Invalid products response.");

      // Keep photos already on the page when their version has not changed.
      const shown = new Map(this.products.map((product) => [product.id, product]));
      for (const product of products) {
        const old = shown.get(product.id);
        if (product.hasPhoto && old?.imageUrl && old.photoVersion === product.photoVersion) {
          product.imageUrl = old.imageUrl;
        }
      }
      const kept = new Set(products.map((product) => product.imageUrl));
      for (const old of this.products) {
        if (old.imageUrl?.startsWith("blob:") && !kept.has(old.imageUrl))
          URL.revokeObjectURL(old.imageUrl);
      }

      this.products = products;
      this.renderProducts();
      this.renderBackOffice();
      this.renderOrderFilterOptions();
      this.renderOrderChoices();
      this.renderOrders();
      this.renderOverview();
      // Photos load as their cards come into view (showProductPhoto).
    } catch (error) {
      document.querySelector("#products-grid").textContent =
        error.message || "Could not load products.";
    }
  },

  renderProducts() {
    document.querySelector("#show-product-form").hidden = !this.can("productWrite");
    if (!this.can("productWrite")) document.querySelector("#product-form").hidden = true;
    document.querySelector("#products-description").textContent = this.can("productWrite")
      ? "Manage product details, pictures, and stock."
      : "Browse products and stock.";

    const searchText = document.querySelector("#product-search").value.trim().toLocaleLowerCase();
    const visibleProducts = this.products.filter(
      (product) =>
        !product.deletedAt &&
        (product.name.toLocaleLowerCase().includes(searchText) ||
          product.sku.toLocaleLowerCase().includes(searchText))
    );

    const grid = document.querySelector("#products-grid");
    grid.replaceChildren();
    startPhotoGroup("products");
    if (!visibleProducts.length) {
      const message = document.createElement("p");
      message.className = "muted";
      message.textContent = searchText ? "No products match your search." : "No products yet.";
      grid.append(message);
      return;
    }

    visibleProducts.forEach((product) => {
      const card = document.createElement("article");
      card.className = "product-card";

      const picture = document.createElement("div");
      picture.className = "product-image";
      showProductPhoto(picture, product, product.name[0].toUpperCase(), "products");

      const copy = document.createElement("div");
      copy.className = "product-copy";

      const title = document.createElement("h2");
      title.textContent = product.name;

      const sku = document.createElement("small");
      sku.textContent = `SKU: ${product.sku}`;
      const category = this.categoryName(product.categoryId);
      if (category) sku.textContent += ` · ${category}`;
      const forWhom = GENDER_NAMES[product.gender];
      if (forWhom) sku.textContent += ` · ${forWhom}`;

      const description = document.createElement("p");
      description.textContent = product.description;

      const facts = document.createElement("div");
      facts.className = "product-facts";
      const stock = document.createElement("span");
      stock.textContent = `${product.stock} in stock`;
      if (product.stock < LOW_STOCK) stock.className = "stock-low";
      const price = document.createElement("span");
      price.className = "product-price";
      const now = document.createElement("strong");
      now.textContent = formatIqd(product.priceIqd);
      if (onSale(product)) {
        // On sale: the price before it crossed out, as the app shows it.
        const badge = document.createElement("span");
        badge.className = "sale-badge";
        badge.textContent = "Sale";
        const was = document.createElement("s");
        was.textContent = formatIqd(product.wasPriceIqd);
        price.append(badge, was, " ");
      }
      price.append(now);
      facts.append(stock, price);

      copy.append(title, sku, description);
      if (product.hiddenByMooda) {
        // Hidden from the app by Mooda; only Mooda can show it again.
        const hidden = document.createElement("p");
        hidden.className = "product-hidden-notice";
        hidden.textContent =
          `Hidden by Mooda: ${product.hiddenByMooda.reason}. Customers can't see or order ` +
          "it. Fix it, then write to support@mooda.company.";
        copy.append(hidden);
      }
      if (product.colorStock) {
        const colorLine = document.createElement("div");
        colorLine.className = "product-colors";
        colorLine.setAttribute("aria-label", colorStockText(product.colorStock));
        for (const entry of product.colorStock) {
          const item = document.createElement("span");
          item.append(colorSwatch(entry.color), `${entry.color} ${entry.stock}`);
          if (lowCount(entry.stock)) item.classList.add("stock-low");
          colorLine.append(item);
        }
        copy.append(colorLine);
      }
      if (product.sizeStock) {
        const sizeLine = document.createElement("div");
        sizeLine.className = "product-sizes";
        sizeLine.setAttribute("aria-label", sizeStockText(product.sizeStock));
        // "S 3 · M 9 · L 12 · XL 0", with the low sizes (1 to 6) in red.
        sizeStockText(product.sizeStock)
          .split(" · ")
          .forEach((text, index) => {
            if (index) sizeLine.append(" · ");
            const item = document.createElement("span");
            item.textContent = text;
            const size = sizesOf(product.sizeStock)[index];
            if (lowCount(product.sizeStock[size])) item.className = "stock-low";
            sizeLine.append(item);
          });
        copy.append(sizeLine);
      }
      if (product.waitingForStock?.length) {
        // Customers who tapped "Notify me" in the app on a sold-out piece; they get a
        // notification when it has stock again.
        const waiting = document.createElement("p");
        waiting.className = "product-waiting";
        const say = window.moodaTranslate ?? ((text) => text);
        waiting.textContent =
          "Waiting for stock: " +
          product.waitingForStock
            .map((entry) => {
              const piece = [entry.color, entry.size].filter(Boolean).map(say).join(", ");
              return `${piece || "Any"} ${entry.count}`;
            })
            .join(" · ");
        waiting.title = "Customers who asked the app to tell them when it's back in stock";
        copy.append(waiting);
      }
      copy.append(facts);
      // A running or coming flash sale, and its button (flash-sales.js).
      this.appendFlashSale(copy, product);
      if (this.can("productWrite")) {
        const editButton = document.createElement("button");
        editButton.type = "button";
        editButton.className = "table-action";
        editButton.textContent = "Edit product";
        editButton.addEventListener("click", () => this.startProductForm(product));
        copy.append(editButton);
      }
      if (this.can("productDelete")) {
        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "table-action";
        deleteButton.textContent = "Delete product";
        deleteButton.addEventListener("click", () => this.deleteProduct(product));
        copy.append(deleteButton);
      }
      card.append(picture, copy);
      grid.append(card);
    });
  },

  startProductForm(product = null) {
    if (!this.can("productWrite")) return;
    this.closeProductForm();

    const form = document.querySelector("#product-form");
    form.reset();
    this.editingProductId = product?.id ?? null;
    // The stock shown when the form opened, so the API can tell an edited
    // stock number from one that orders have changed in the meantime.
    this.editingProductStock = product?.stock ?? null;
    this.editingProductSizes = product?.sizeStock ?? null;
    this.editingProductColors = product?.colorStock ?? null;
    clearColorRows();
    if (product) {
      for (const field of ["name", "sku", "priceIqd", "stock", "description"]) {
        form.elements.namedItem(field).value = product[field] ?? "";
      }
    }
    form.elements.namedItem("wasPriceIqd").value =
      product && onSale(product) ? product.wasPriceIqd : "";
    form.elements.namedItem("categoryId").value = product?.categoryId ?? "";
    form.elements.namedItem("gender").value = product?.gender ?? "";
    form.elements.namedItem("hasSizes").checked = Boolean(product?.sizeStock);
    form.elements.namedItem("hasColors").checked = Boolean(product?.colorStock);
    for (const entry of product?.colorStock ?? []) addColorRow(form, entry.color, entry, product);
    for (const size of allSizes) {
      form.elements.namedItem(`size${size}`).value = product?.sizeStock?.[size] ?? 0;
    }
    for (const size of sizes) {
      for (const [key] of measurements) {
        form.elements.namedItem(measureField(size, key)).value =
          product?.sizeMeasurements?.[size]?.[key] ?? "";
      }
    }
    updateSizeFields(form);
    this.renderEventChoices(product);
    document.querySelector("#product-form-title").textContent = product
      ? "Edit product"
      : "New product";
    document.querySelector("#product-form-submit").textContent = product
      ? "Save changes"
      : "Save product";
    document.querySelector("#product-image-filename").textContent = product
      ? "Keep current photo unless you choose another"
      : "No photo selected";
    showProductVideo(product);
    showMessage("#product-message", "");

    if (product) {
      const dialog = document.querySelector("#product-edit-dialog");
      dialog.append(form);
      dialog.showModal();
    }
    form.hidden = false;
    form.elements.namedItem("name").focus();
  },

  closeProductForm() {
    const form = document.querySelector("#product-form");
    const dialog = document.querySelector("#product-edit-dialog");
    if (dialog.open) dialog.close();
    document.querySelector("#product-form-home").append(form);
    form.reset();
    clearColorRows();
    updateSizeFields(form);
    form.hidden = true;
    this.editingProductId = null;
    this.editingProductStock = null;
    this.editingProductSizes = null;
    this.editingProductColors = null;
    document.querySelector("#product-image-filename").textContent = "No photo selected";
    resetProductVideo();
    showMessage("#product-message", "");
  },

  async saveProduct(form) {
    if (!this.can("productWrite")) return;
    const existing = this.editingProductId ? this.product(this.editingProductId) : null;
    if (this.editingProductId && (!existing || existing.deletedAt)) return;

    const data = new FormData(form);
    const name = String(data.get("name")).trim();
    const sku = String(data.get("sku")).trim();
    const description = String(data.get("description")).trim();
    const categoryId = String(data.get("categoryId") ?? "");
    const gender = String(data.get("gender") ?? "");
    const priceIqd = Number(data.get("priceIqd"));
    // Empty: not on sale.
    const wasText = String(data.get("wasPriceIqd") ?? "").trim();
    const wasPriceIqd = wasText ? Number(wasText) : null;
    const colorStock = data.get("hasColors") === "on" ? readColors(form) : null;
    const sizeStock =
      data.get("hasSizes") === "on"
        ? Object.fromEntries(
            formSizes(form).map((size) => [
              size,
              colorStock
                ? colorStock.reduce((total, entry) => total + entry.sizeStock[size], 0)
                : Number(data.get(`size${size}`))
            ])
          )
        : null;
    const stock = colorStock
      ? colorStock.reduce((total, entry) => total + entry.stock, 0)
      : sizeStock
        ? Object.values(sizeStock).reduce((total, count) => total + count, 0)
        : Number(data.get("stock"));
    // Each colour's new photo, and the colours that still have none.
    const colorPhotos = (colorStock ?? []).flatMap(({ color }) => {
      const chosen = data.get(`color-${color}-photo`);
      return chosen instanceof File && chosen.size > 0 ? [{ color, file: chosen }] : [];
    });
    const colorsWithoutPhoto = (colorStock ?? [])
      .map(({ color }) => color)
      .filter(
        (color) =>
          !existing?.colorPhotos?.[color] && !colorPhotos.some((photo) => photo.color === color)
      );
    // Only the measurements the category asks for (none for shoes). A size with no stock and
    // every box empty sends null (no measurements).
    const keys = formMeasures(form);
    const sizeMeasurements =
      sizeStock && sizeType(form) !== "shoes"
        ? Object.fromEntries(
            sizes.map((size) => {
              const typed = keys.map((key) =>
                String(data.get(measureField(size, key)) ?? "").trim()
              );
              if (sizeStock[size] === 0 && typed.every((text) => text === "")) return [size, null];
              return [
                size,
                Object.fromEntries(keys.map((key, index) => [key, Number(typed[index])]))
              ];
            })
          )
        : null;
    const file = data.get("image");
    const hasNewPhoto = file instanceof File && file.size > 0;

    if (!name || !sku) {
      return showMessage("#product-message", "Complete the product name and SKU.", true);
    }
    if (
      sizeMeasurements &&
      !Object.values(sizeMeasurements).every(
        (measures) =>
          measures === null ||
          Object.values(measures).every((cm) => Number.isFinite(cm) && cm > 0 && cm <= 500)
      )
    ) {
      return showMessage(
        "#product-message",
        "Enter every measurement (in cm) for each size that has stock.",
        true
      );
    }
    // Required for new products; older ones may stay without it when edited.
    if (!existing && !gender) {
      return showMessage("#product-message", "Choose who this product is for.", true);
    }
    if (!categoryId) {
      return showMessage(
        "#product-message",
        this.categories.length
          ? "Choose a category."
          : "Could not load the categories. Refresh the page and try again.",
        true
      );
    }
    if (
      this.products.some(
        (product) => product !== existing && product.sku.toLowerCase() === sku.toLowerCase()
      )
    ) {
      return showMessage("#product-message", "This SKU already exists.", true);
    }
    if (colorStock && !colorStock.length) {
      return showMessage("#product-message", "Choose at least one colour.", true);
    }
    if (colorsWithoutPhoto.length) {
      return showMessage(
        "#product-message",
        `Choose a photo for ${colorsWithoutPhoto.join(", ")}. Each colour needs its own photo.`,
        true
      );
    }
    const counts = [
      stock,
      ...Object.values(sizeStock ?? {}),
      ...(colorStock ?? []).flatMap((entry) => [entry.stock, ...Object.values(entry.sizeStock ?? {})])
    ];
    if (
      !Number.isInteger(priceIqd) ||
      priceIqd < 0 ||
      !counts.every((count) => Number.isInteger(count) && count >= 0)
    ) {
      return showMessage(
        "#product-message",
        "Enter a valid whole-number price and stock quantity.",
        true
      );
    }
    if (priceIqd > MAX_PRICE_IQD) {
      return showMessage("#product-message", "The price can be at most 10,000,000 IQD.", true);
    }
    if (wasPriceIqd !== null && (!Number.isInteger(wasPriceIqd) || wasPriceIqd <= priceIqd)) {
      return showMessage(
        "#product-message",
        "The price before the sale must be a whole number more than the price.",
        true
      );
    }
    if (hasNewPhoto && !isAllowedPhoto(file)) {
      return showMessage("#product-message", "Choose a PNG or JPEG photo under 8 MB.", true);
    }
    const badColorPhoto = colorPhotos.find((photo) => !isAllowedPhoto(photo.file));
    if (badColorPhoto) {
      return showMessage(
        "#product-message",
        `Choose a PNG or JPEG photo under 8 MB for ${badColorPhoto.color}.`,
        true
      );
    }

    const button = document.querySelector("#product-form-submit");
    button.disabled = true;
    try {
      const product = await sellerApi.request(
        existing ? `/api/store/products/${encodeURIComponent(existing.id)}` : "/api/store/products",
        {
          method: existing ? "PUT" : "POST",
          body: {
            name,
            sku,
            priceIqd,
            wasPriceIqd,
            stock,
            sizeStock,
            sizeMeasurements,
            colorStock,
            description,
            categoryId,
            ...(gender ? { gender } : {}),
            ...(existing
              ? {
                  expectedStock: this.editingProductStock,
                  expectedSizeStock: this.editingProductSizes,
                  expectedColorStock: this.editingProductColors
                }
              : {})
          }
        }
      );

      if (existing) {
        const currentPhotoUrl = existing.imageUrl;
        Object.assign(existing, product);
        existing.imageUrl = currentPhotoUrl;
      } else {
        this.products.push(product);
      }
      const savedProduct = existing ?? product;

      let photoError = null;
      const eventError = await this.saveEventChoices(savedProduct.id);
      if (hasNewPhoto) {
        try {
          await uploadProductPhoto(savedProduct.id, file);
          if (savedProduct.imageUrl?.startsWith("blob:"))
            URL.revokeObjectURL(savedProduct.imageUrl);
          savedProduct.imageUrl = URL.createObjectURL(file);
          savedProduct.hasPhoto = true;
        } catch (error) {
          photoError = error.message || "Photo upload failed.";
        }
      }
      for (const { color, file: colorFile } of colorPhotos) {
        try {
          await sellerApi.request(colorPhotoPath(savedProduct.id, color), {
            method: "PUT",
            file: colorFile,
            responseType: "none"
          });
        } catch (error) {
          photoError ??= `${color}: ${error.message || "Photo upload failed."}`;
        }
      }
      // The video goes last: the biggest file, and the product is saved already.
      const videoError = await saveProductVideo(savedProduct);
      // The colours' photo versions changed: read them again.
      if (colorPhotos.length) await this.loadProducts();

      this.closeProductForm();
      this.renderProducts();
      this.renderOrderFilterOptions();
      this.renderOrderChoices();
      this.renderBackOffice();
      if (photoError)
        window.alert(`Product details were saved, but the photo was not: ${photoError}`);
      if (eventError)
        window.alert(`Product details were saved, but not its Mooda events: ${eventError}`);
      if (videoError)
        window.alert(`Product details were saved, but the video was not: ${videoError}`);
    } catch (error) {
      showMessage("#product-message", error.message || "Could not save product.", true);
    } finally {
      button.disabled = false;
    }
  },

  async deleteProduct(product) {
    if (!this.can("productDelete")) return;
    if (!window.confirm(`Delete ${product.name}? It can be restored later.`)) return;

    try {
      await sellerApi.request(`/api/store/products/${encodeURIComponent(product.id)}`, {
        method: "DELETE",
        responseType: "none"
      });
      product.deletedAt = new Date().toISOString();
      this.renderProducts();
      this.renderOrderChoices();
      this.renderBackOffice();
    } catch (error) {
      window.alert(error.message || "Could not delete product.");
    }
  },

  // Back office: removes a deleted product and its photo for good. Its orders keep its name.
  async deleteProductForever(product) {
    if (!this.can("productDelete") || !product.deletedAt) return;
    const confirmed = window.confirm(
      `Delete ${product.name} (${product.sku}) forever?\n\n` +
        "Its photo is removed too and it can't be restored. Orders keep its name."
    );
    if (!confirmed) return;

    try {
      await sellerApi.request(`/api/store/products/${encodeURIComponent(product.id)}/forever`, {
        method: "DELETE",
        responseType: "none"
      });
      if (product.imageUrl?.startsWith("blob:")) URL.revokeObjectURL(product.imageUrl);
      this.products = this.products.filter((item) => item !== product);
      this.renderBackOffice();
      this.renderOrderFilterOptions();
    } catch (error) {
      window.alert(error.message || "Could not delete the product.");
    }
  },

  async restoreProduct(product) {
    if (!this.can("productDelete") || !product.deletedAt) return;

    try {
      const restored = await sellerApi.request(
        `/api/store/products/${encodeURIComponent(product.id)}/restore`,
        { method: "POST" }
      );
      Object.assign(product, restored);

      if (product.hasPhoto && !product.imageUrl) {
        try {
          product.imageUrl = await loadProductPhoto(product);
        } catch {
          // The product is restored even if its photo cannot be displayed.
        }
      }

      this.renderProducts();
      this.renderOrderChoices();
      this.renderBackOffice();
    } catch (error) {
      window.alert(error.message || "Could not restore product.");
    }
  }
};

export function bindProducts(portal) {
  buildSizeInputs();
  buildMeasurementRows();
  buildColorChoices(document.querySelector("#product-form"));
  // Opening Products reloads them: stock changes as orders come in.
  document
    .querySelector('[data-page="products"]')
    .addEventListener("click", () => portal.loadProducts());
  document
    .querySelector("#show-product-form")
    .addEventListener("click", () => portal.startProductForm());
  document
    .querySelector("#cancel-product-form")
    .addEventListener("click", () => portal.closeProductForm());

  const dialog = document.querySelector("#product-edit-dialog");
  dialog.addEventListener("close", () => {
    if (document.querySelector("#product-form").parentElement === dialog) portal.closeProductForm();
  });

  const productForm = document.querySelector("#product-form");
  productForm.addEventListener("submit", (event) => {
    event.preventDefault();
    portal.saveProduct(event.currentTarget);
  });
  productForm.elements
    .namedItem("hasSizes")
    .addEventListener("change", () => updateSizeFields(productForm));
  productForm.elements
    .namedItem("hasColors")
    .addEventListener("change", () => updateSizeFields(productForm));
  // Another category may take other sizes, or none.
  productForm.elements.namedItem("categoryId").addEventListener("change", () => {
    if (sizeType(productForm) === "none") productForm.elements.namedItem("hasSizes").checked = false;
    updateSizeFields(productForm);
  });
  document
    .querySelector("#product-color-rows")
    .addEventListener("input", () => updateSizeFields(productForm));
  document
    .querySelector("#product-sizes")
    .addEventListener("input", () => updateSizeFields(productForm));
  // Redrawn a moment after typing stops: each redraw rebuilds every product card.
  let productSearchTimer = null;
  document.querySelector("#product-search").addEventListener("input", () => {
    clearTimeout(productSearchTimer);
    productSearchTimer = setTimeout(() => portal.renderProducts(), 150);
  });

  setupProductVideo(portal);
  document.querySelector("#choose-product-image").addEventListener("click", () => {
    document.querySelector("#product-image-input").click();
  });
  document.querySelector("#product-image-input").addEventListener("change", (event) => {
    document.querySelector("#product-image-filename").textContent =
      event.currentTarget.files[0]?.name ?? "No photo selected";
  });
}

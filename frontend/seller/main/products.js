import { sellerApi } from "../api.js";
import { addImage, formatIqd, showMessage, sizes, sizeStockText } from "./helpers.js";

// The API shrinks photos after upload, so phone photos up to 8 MB are fine.
const maxPhotoBytes = 8 * 1024 * 1024;


// Each size's measurements, in centimetres: the API's key and the column heading.
const measurements = [
  ["length", "Length"],
  ["width", "Width"],
  ["chest", "Chest"],
  ["sleeve", "Sleeve length"],
  ["shoulder", "Shoulder width"]
];
const measureField = (size, key) => `measure-${size}-${key}`;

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
      const input = document.createElement("input");
      input.type = "number";
      input.name = measureField(size, key);
      input.min = "0.1";
      input.max = "500";
      input.step = "0.1";
      input.inputMode = "decimal";
      input.setAttribute("aria-label", `${size} ${label} (cm)`);
      row.insertCell().append(input);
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

// With sizes on, stock is entered per size and the total is filled in.
// With sizes on, stock is entered per size and the total is filled in, and
// every size's measurements become required.
function updateSizeFields(form) {
  const hasSizes = form.elements.namedItem("hasSizes").checked;
  document.querySelector("#product-sizes").hidden = !hasSizes;
  document.querySelector("#product-measurements").hidden = !hasSizes;
  // Only a size with stock needs its measurements; the others may stay empty.
  for (const size of sizes) {
    const needed = hasSizes && Number(form.elements.namedItem(`size${size}`).value) > 0;
    for (const [key] of measurements) {
      const input = form.elements.namedItem(measureField(size, key));
      input.required = needed;
      input.placeholder = hasSizes && !needed ? "Optional" : "";
    }
  }
  const stock = form.elements.namedItem("stock");
  stock.readOnly = hasSizes;
  if (hasSizes) {
    stock.value = String(
      sizes.reduce(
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
    } catch {
      // The menu stays empty; saving then asks to refresh the page.
      this.categories = [];
    }

    const select = document.querySelector("#product-category");
    const chosen = select.value;
    select.replaceChildren(new Option("Choose a category", ""));
    for (const category of this.categories) {
      select.append(new Option(category.name.en, category.id));
    }
    select.value = chosen;
    this.renderProducts();
  },

  categoryName(categoryId) {
    return this.categories.find((category) => category.id === categoryId)?.name.en ?? "";
  },

  async loadProducts() {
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
      const price = document.createElement("strong");
      price.textContent = formatIqd(product.priceIqd);
      facts.append(stock, price);

      copy.append(title, sku, description);
      if (product.sizeStock) {
        const sizeLine = document.createElement("div");
        sizeLine.className = "product-sizes";
        sizeLine.textContent = sizeStockText(product.sizeStock);
        copy.append(sizeLine);
      }
      copy.append(facts);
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
    if (product) {
      for (const field of ["name", "sku", "priceIqd", "stock", "description"]) {
        form.elements.namedItem(field).value = product[field] ?? "";
      }
    }
    form.elements.namedItem("categoryId").value = product?.categoryId ?? "";
    form.elements.namedItem("gender").value = product?.gender ?? "";
    form.elements.namedItem("hasSizes").checked = Boolean(product?.sizeStock);
    for (const size of sizes) {
      form.elements.namedItem(`size${size}`).value = product?.sizeStock?.[size] ?? 0;
    }
    for (const size of sizes) {
      for (const [key] of measurements) {
        form.elements.namedItem(measureField(size, key)).value =
          product?.sizeMeasurements?.[size]?.[key] ?? "";
      }
    }
    updateSizeFields(form);
    document.querySelector("#product-form-title").textContent = product
      ? "Edit product"
      : "New product";
    document.querySelector("#product-form-submit").textContent = product
      ? "Save changes"
      : "Save product";
    document.querySelector("#product-image-filename").textContent = product
      ? "Keep current photo unless you choose another"
      : "No photo selected";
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
    updateSizeFields(form);
    form.hidden = true;
    this.editingProductId = null;
    this.editingProductStock = null;
    this.editingProductSizes = null;
    document.querySelector("#product-image-filename").textContent = "No photo selected";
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
    const sizeStock =
      data.get("hasSizes") === "on"
        ? Object.fromEntries(sizes.map((size) => [size, Number(data.get(`size${size}`))]))
        : null;
    const stock = sizeStock
      ? Object.values(sizeStock).reduce((total, count) => total + count, 0)
      : Number(data.get("stock"));
    // A size with no stock and every box empty sends null (no measurements).
    const sizeMeasurements = sizeStock
      ? Object.fromEntries(
          sizes.map((size) => {
            const typed = measurements.map(([key]) =>
              String(data.get(measureField(size, key)) ?? "").trim()
            );
            if (sizeStock[size] === 0 && typed.every((text) => text === "")) return [size, null];
            return [
              size,
              Object.fromEntries(measurements.map(([key], index) => [key, Number(typed[index])]))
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
    const counts = [stock, ...Object.values(sizeStock ?? {})];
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
    if (hasNewPhoto && !isAllowedPhoto(file)) {
      return showMessage("#product-message", "Choose a PNG or JPEG photo under 8 MB.", true);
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
            stock,
            sizeStock,
            sizeMeasurements,
            description,
            categoryId,
            ...(gender ? { gender } : {}),
            ...(existing
              ? {
                  expectedStock: this.editingProductStock,
                  expectedSizeStock: this.editingProductSizes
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

      this.closeProductForm();
      this.renderProducts();
      this.renderOrderFilterOptions();
      this.renderOrderChoices();
      this.renderBackOffice();
      if (photoError)
        window.alert(`Product details were saved, but the photo was not: ${photoError}`);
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
  buildMeasurementRows();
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
  document
    .querySelector("#product-sizes")
    .addEventListener("input", () => updateSizeFields(productForm));
  // Redrawn a moment after typing stops: each redraw rebuilds every product card.
  let productSearchTimer = null;
  document.querySelector("#product-search").addEventListener("input", () => {
    clearTimeout(productSearchTimer);
    productSearchTimer = setTimeout(() => portal.renderProducts(), 150);
  });

  document.querySelector("#choose-product-image").addEventListener("click", () => {
    document.querySelector("#product-image-input").click();
  });
  document.querySelector("#product-image-input").addEventListener("change", (event) => {
    document.querySelector("#product-image-filename").textContent =
      event.currentTarget.files[0]?.name ?? "No photo selected";
  });
}

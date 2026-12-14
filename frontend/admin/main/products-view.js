import { apiRequest } from "../api.js";

const iqd = (value) => `${Number(value ?? 0).toLocaleString("en-US")} IQD`;
const day = (iso) =>
  iso
    ? new Date(iso).toLocaleDateString("en-GB", {
        timeZone: "Asia/Baghdad",
        day: "numeric",
        month: "short",
        year: "numeric"
      })
    : "—";

function cell(row, text) {
  const element = row.insertCell();
  element.textContent = text;
  return element;
}

// The admin Products page (backend/admin_products.py): the products of every store, with
// filters for the usual mistakes, hiding a wrong or inappropriate product, and watching or
// removing a product's video.
export class ProductsView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#product-browse");
    this.body = panel.querySelector("#product-browse-body");
    this.message = panel.querySelector("#product-browse-message");
    this.more = panel.querySelector("#product-browse-more");
    this.requestId = 0;
    this.nextOffset = null;
    this.photoUrls = [];
    this.loaded = false;

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.load();
    });
    this.form.elements.filter.addEventListener("change", () => this.load());
    this.more.addEventListener("click", () => this.load({ append: true }));
  }

  // The first time the page is opened.
  open() {
    if (!this.loaded) this.load();
  }

  async load({ append = false } = {}) {
    const requestId = ++this.requestId;
    const params = new URLSearchParams({
      filter: this.form.elements.filter.value,
      q: this.form.elements.q.value.trim(),
      offset: append ? String(this.nextOffset ?? 0) : "0"
    });
    this.message.textContent = "Loading...";
    this.more.disabled = true;
    try {
      const result = await apiRequest(`/api/admin/products?${params}`);
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.items)) throw new Error("Invalid products response.");
      this.loaded = true;
      if (!append) this.clear();
      this.render(result.items);
      this.nextOffset = result.nextOffset;
      this.more.hidden = result.nextOffset === null;
      const shown = this.body.querySelectorAll("tr.product-browse-row").length;
      this.message.textContent = shown
        ? `${shown} shown${result.nextOffset === null ? "" : " (newest first)"}.`
        : "No products match.";
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not load the products.";
    } finally {
      this.more.disabled = false;
    }
  }

  clear() {
    this.photoUrls.forEach((url) => URL.revokeObjectURL(url));
    this.photoUrls = [];
    this.body.replaceChildren();
  }

  render(items) {
    for (const product of items) {
      const row = this.body.insertRow();
      row.className = "product-browse-row";
      if (product.hidden) row.classList.add("is-hidden");

      const photo = row.insertCell();
      photo.className = "product-browse-photo";
      if (product.hasPhoto) this.showPhoto(photo, product);
      else photo.textContent = "No photo";

      const name = cell(row, product.name || "(no name)");
      name.dir = "auto";
      const sku = document.createElement("small");
      sku.textContent = `SKU ${product.sku} · added ${day(product.createdAt)}`;
      name.append(document.createElement("br"), sku);
      cell(row, product.storeName).dir = "auto";
      cell(row, product.priceIqd ? iqd(product.priceIqd) : "0 IQD").className = product.priceIqd
        ? ""
        : "health-bad";
      cell(row, String(product.stock ?? 0)).className = product.stock > 0 ? "" : "health-bad";
      cell(row, product.category ?? "No category").className = product.category
        ? ""
        : "health-bad";

      const actions = row.insertCell();
      if (product.hidden) {
        const note = document.createElement("p");
        note.className = "product-browse-hidden";
        note.textContent =
          `Hidden ${day(product.hidden.at)}` +
          `${product.hidden.by ? ` by ${product.hidden.by}` : ""}: ${product.hidden.reason}`;
        actions.append(note);
      }
      const button = document.createElement("button");
      button.type = "button";
      button.className = product.hidden ? "table-action" : "table-action danger";
      button.textContent = product.hidden ? "Show again" : "Hide";
      button.addEventListener("click", () => this.toggle(product, button));
      actions.append(button);
      if (product.videoSeconds) this.addVideoButtons(actions, product);
    }
  }

  // The product's video (backend/product_videos.py): watch it, or remove a wrong one.
  addVideoButtons(actions, product) {
    const path =
      `/api/admin/products/${encodeURIComponent(product.storeId)}/` +
      `${encodeURIComponent(product.id)}/video`;
    const watch = document.createElement("button");
    watch.type = "button";
    watch.className = "table-action";
    watch.textContent = `Watch video (${product.videoSeconds} s)`;
    watch.addEventListener("click", async () => {
      // Opened at once, so the browser doesn't block it; the link follows.
      const tab = window.open("about:blank", "_blank");
      try {
        const { url } = await apiRequest(path);
        if (tab) {
          tab.opener = null;
          tab.location.href = url;
        }
      } catch (error) {
        tab?.close();
        this.message.textContent = error.message || "Could not load the video.";
      }
    });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "table-action danger";
    remove.textContent = "Remove video";
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Remove the video of "${product.name}"? The store sees this.`)) return;
      remove.disabled = true;
      this.message.textContent = "Saving...";
      try {
        await apiRequest(path, { method: "DELETE", responseType: "none" });
        await this.load();
        this.message.textContent = "Video removed.";
      } catch (error) {
        this.message.textContent = error.message || "Could not save.";
        remove.disabled = false;
      }
    });
    actions.append(watch, remove);
  }

  async showPhoto(target, product) {
    try {
      const blob = await apiRequest(
        `/api/admin/products/${encodeURIComponent(product.storeId)}/` +
          `${encodeURIComponent(product.id)}/photo`,
        { responseType: "blob" }
      );
      const url = URL.createObjectURL(blob);
      this.photoUrls.push(url);
      const image = document.createElement("img");
      image.src = url;
      image.alt = "";
      target.replaceChildren(image);
    } catch {
      target.textContent = "Photo not loaded";
    }
  }

  async toggle(product, button) {
    const path =
      `/api/admin/products/${encodeURIComponent(product.storeId)}/` +
      `${encodeURIComponent(product.id)}/${product.hidden ? "unhide" : "hide"}`;
    let body;
    if (product.hidden) {
      if (!window.confirm(`Show "${product.name}" in the app again?`)) return;
    } else {
      const reason = window.prompt(
        `Why hide "${product.name}"? The store sees this reason.`,
        "Wrong price or photo"
      );
      if (reason === null) return;
      if (reason.trim().length < 3) {
        this.message.textContent = "Write why, in 3 letters or more.";
        return;
      }
      body = { reason: reason.trim() };
    }
    button.disabled = true;
    this.message.textContent = "Saving...";
    try {
      await apiRequest(path, { method: "POST", body });
      const done = product.hidden ? "Shown again." : "Hidden from the app.";
      await this.load();
      this.message.textContent = done;
    } catch (error) {
      this.message.textContent = error.message || "Could not save.";
    } finally {
      button.disabled = false;
    }
  }
}

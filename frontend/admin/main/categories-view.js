import { apiRequest } from "../api.js";

// What the seller's product form asks for in a category (backend/store_helpers.py).
const SIZE_TYPES = {
  tops: "Tops: Small to XLarge; length, chest, sleeve, shoulder",
  trousers: "Trousers: Small to XLarge; length, waist",
  shoes: "Shoes: sizes 35 to 46",
  none: "No sizes"
};

function sizeTypeSelect(value, label) {
  const select = document.createElement("select");
  select.setAttribute("aria-label", label);
  for (const [type, text] of Object.entries(SIZE_TYPES)) select.append(new Option(text, type));
  select.value = value ?? "none";
  return select;
}

// The admin Categories page (backend/admin_categories.py): add a category, rename one, change
// its sizes, or move it up or down the list sellers and the app show.
export class CategoriesView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#category-add");
    this.message = panel.querySelector("#category-message");
    this.body = panel.querySelector("#category-body");
    this.items = [];
    this.editing = null;

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.add();
    });
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/categories");
      if (!Array.isArray(result?.items)) throw new Error("Invalid categories response.");
      this.items = result.items;
      this.render();
    } catch (error) {
      this.message.textContent = error.message || "Could not load the categories.";
    }
  }

  render() {
    this.body.replaceChildren();
    this.items.forEach((category, index) => {
      const row = this.body.insertRow();
      row.insertCell().textContent = String(index + 1);
      if (this.editing === category.id) {
        this.renderEditor(row, category);
        return;
      }
      row.insertCell().textContent = category.nameEn;
      const arabic = row.insertCell();
      arabic.dir = "rtl";
      arabic.textContent = category.nameAr;
      row.insertCell().textContent = SIZE_TYPES[category.sizeType] ?? SIZE_TYPES.none;
      row.insertCell().textContent = String(category.products);

      const actions = row.insertCell();
      actions.className = "category-actions";
      const button = (text, label, onClick, disabled = false) => {
        const element = document.createElement("button");
        element.type = "button";
        element.className = "table-action";
        element.textContent = text;
        element.setAttribute("aria-label", label);
        element.disabled = disabled;
        element.addEventListener("click", onClick);
        actions.append(element);
      };
      button("Edit", `Edit ${category.nameEn}`, () => {
        this.editing = category.id;
        this.render();
      });
      button("↑", `Move ${category.nameEn} up`, () => this.move(category, "up"), index === 0);
      button(
        "↓",
        `Move ${category.nameEn} down`,
        () => this.move(category, "down"),
        index === this.items.length - 1
      );
    });
  }

  renderEditor(row, category) {
    const input = (value, label, dir) => {
      const element = document.createElement("input");
      element.type = "text";
      element.maxLength = 40;
      element.value = value;
      element.dir = dir;
      element.setAttribute("aria-label", label);
      row.insertCell().append(element);
      return element;
    };
    const english = input(category.nameEn, "English name", "ltr");
    const arabic = input(category.nameAr, "Arabic name", "rtl");
    const sizeType = sizeTypeSelect(category.sizeType, "Sizes");
    row.insertCell().append(sizeType);
    row.insertCell().textContent = String(category.products);
    const actions = row.insertCell();
    actions.className = "category-actions";
    const save = document.createElement("button");
    save.type = "button";
    save.className = "table-action";
    save.textContent = "Save";
    save.addEventListener("click", () =>
      this.save(category, english.value.trim(), arabic.value.trim(), sizeType.value)
    );
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "table-action";
    cancel.textContent = "Cancel";
    cancel.addEventListener("click", () => {
      this.editing = null;
      this.render();
    });
    actions.append(save, cancel);
    english.focus();
  }

  async change(path, options, doneText) {
    this.message.textContent = "Saving...";
    try {
      const result = await apiRequest(path, options);
      this.editing = null;
      await this.load();
      this.message.textContent = doneText;
      return result;
    } catch (error) {
      this.message.textContent = error.message || "Could not save.";
      return null;
    }
  }

  async add() {
    const nameEn = this.form.elements.nameEn.value.trim();
    const nameAr = this.form.elements.nameAr.value.trim();
    const sizeType = this.form.elements.sizeType.value;
    if (nameEn.length < 2 || nameAr.length < 2) {
      this.message.textContent = "Write the name in English and Arabic.";
      return;
    }
    const result = await this.change(
      "/api/admin/categories",
      { method: "POST", body: { nameEn, nameAr, sizeType } },
      `Added "${nameEn}" at the end. Sellers can choose it now.`
    );
    if (result) this.form.reset();
  }

  async save(category, nameEn, nameAr, sizeType) {
    if (nameEn.length < 2 || nameAr.length < 2) {
      this.message.textContent = "Write the name in English and Arabic.";
      return;
    }
    await this.change(
      `/api/admin/categories/${encodeURIComponent(category.id)}`,
      { method: "PATCH", body: { nameEn, nameAr, sizeType } },
      sizeType === (category.sizeType ?? "none")
        ? `Saved. Its ${category.products} products keep it.`
        : `Saved. Its products' sizes change the next time a seller edits each one.`
    );
  }

  async move(category, direction) {
    await this.change(
      `/api/admin/categories/${encodeURIComponent(category.id)}/move`,
      { method: "POST", body: { direction } },
      `Moved "${category.nameEn}" ${direction}.`
    );
  }
}

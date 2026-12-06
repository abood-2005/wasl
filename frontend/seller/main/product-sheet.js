// Adding many products at once from a sheet (backend/store_product_sheet.py): download the
// Mooda sheet, choose the filled file (it is checked at once, nothing added), then add every
// product in one go. Photos are added afterwards from each product's Edit, as before.
import { sellerApi } from "../api.js";
import { showMessage } from "./helpers.js";

const MAX_BYTES = 2 * 1024 * 1024;
const TEMPLATE_NAME = "mooda-products-sheet.xlsx";

const counted = (count, word) =>
  `${Number(count).toLocaleString("en-US")} ${word}${count === 1 ? "" : "s"}`;

function upload(file, check) {
  return sellerApi.request(`/api/store/products/import${check ? "?check=true" : ""}`, {
    method: "POST",
    file: new Blob([file], { type: "application/octet-stream" })
  });
}

export const productSheetMethods = {
  openProductSheet() {
    const panel = document.querySelector("#product-sheet");
    panel.hidden = false;
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  },

  closeProductSheet() {
    document.querySelector("#product-sheet").hidden = true;
    this.resetProductSheet();
  },

  resetProductSheet() {
    this.sheetChosen = null;
    this.sheetReady = null;
    document.querySelector("#product-sheet-input").value = "";
    document.querySelector("#product-sheet-filename").textContent = "No file chosen";
    this.clearSheetResult();
    showMessage("#product-sheet-message", "");
  },

  clearSheetResult() {
    const summary = document.querySelector("#product-sheet-summary");
    summary.hidden = true;
    summary.classList.remove("error");
    const problems = document.querySelector("#product-sheet-problems");
    problems.hidden = true;
    problems.replaceChildren();
    document.querySelector("#add-product-sheet").hidden = true;
  },

  async downloadProductSheet() {
    showMessage("#product-sheet-message", "Preparing the sheet...");
    try {
      const blob = await sellerApi.request("/api/store/products/sheet-template", {
        responseType: "blob"
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = TEMPLATE_NAME;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      showMessage(
        "#product-sheet-message",
        `Downloaded ${TEMPLATE_NAME}. Fill it in Excel, save it, then choose it below.`
      );
    } catch (error) {
      showMessage("#product-sheet-message", error.message || "Could not download the sheet.", true);
    }
  },

  // Checked as soon as it is chosen: the API reads every row and adds nothing.
  async checkProductSheet(file) {
    this.sheetChosen = file;
    this.sheetReady = null;
    this.clearSheetResult();
    document.querySelector("#product-sheet-filename").textContent = file.name;
    if (file.size > MAX_BYTES) {
      showMessage("#product-sheet-message", "The sheet must be under 2 MB.", true);
      return;
    }
    showMessage("#product-sheet-message", "Checking the sheet...");
    try {
      const result = await upload(file, true);
      if (this.sheetChosen !== file) return;
      this.showSheetResult(result, file);
    } catch (error) {
      if (this.sheetChosen !== file) return;
      showMessage("#product-sheet-message", error.message || "Could not check the sheet.", true);
    }
  },

  showSheetResult(result, file) {
    if (!Array.isArray(result?.errors)) throw new Error("Invalid sheet response.");
    showMessage("#product-sheet-message", "");
    const summary = document.querySelector("#product-sheet-summary");
    summary.hidden = false;

    const errorCount = result.errors.length + (result.moreErrors ?? 0);
    if (errorCount) {
      summary.textContent = `Nothing was added. Fix ${counted(errorCount, "problem")} in the sheet, save it, and choose it again.`;
      summary.classList.add("error");
      const problems = document.querySelector("#product-sheet-problems");
      for (const { row, message } of result.errors) {
        const item = document.createElement("li");
        const where = document.createElement("strong");
        where.textContent = `Row ${row}: `;
        item.append(where, message);
        problems.append(item);
      }
      if (result.moreErrors) {
        const more = document.createElement("li");
        more.textContent = `...and ${counted(result.moreErrors, "more problem")}.`;
        problems.append(more);
      }
      problems.hidden = false;
      return;
    }

    summary.textContent =
      `Ready to add ${counted(result.products, "product")} ` +
      `(${result.withSizes} with sizes, ${result.withColours} with colours, ` +
      `${Number(result.stock).toLocaleString("en-US")} in stock). ` +
      "Nothing is added until you click the button below.";
    const add = document.querySelector("#add-product-sheet");
    add.textContent = `Add ${counted(result.products, "product")}`;
    add.hidden = false;
    this.sheetReady = file;
  },

  async addProductSheet() {
    const file = this.sheetReady;
    if (!file || this.addingSheet || !this.can("productWrite")) return;
    this.addingSheet = true;
    const add = document.querySelector("#add-product-sheet");
    add.disabled = true;
    showMessage("#product-sheet-message", "Adding the products...");
    try {
      const result = await upload(file, false);
      if (result?.added) {
        this.resetProductSheet();
        showMessage(
          "#product-sheet-message",
          `Added ${counted(result.added, "product")}. Add their photos from each product's Edit.`
        );
        await this.loadProducts();
      } else {
        // Something changed since the check, e.g. a SKU added by hand meanwhile.
        this.clearSheetResult();
        this.showSheetResult(result, file);
      }
    } catch (error) {
      showMessage("#product-sheet-message", error.message || "Could not add the products.", true);
    } finally {
      this.addingSheet = false;
      add.disabled = false;
    }
  }
};

export function bindProductSheet(portal) {
  const open = document.querySelector("#show-product-sheet");
  open.hidden = !portal.can("productWrite");
  open.addEventListener("click", () => portal.openProductSheet());
  document
    .querySelector("#close-product-sheet")
    .addEventListener("click", () => portal.closeProductSheet());
  document
    .querySelector("#download-product-sheet")
    .addEventListener("click", () => portal.downloadProductSheet());

  const input = document.querySelector("#product-sheet-input");
  document
    .querySelector("#choose-product-sheet")
    .addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    const file = input.files?.[0];
    if (file) portal.checkProductSheet(file);
    // Choosing the same file again (after fixing it) checks it again.
    input.value = "";
  });
  document
    .querySelector("#add-product-sheet")
    .addEventListener("click", () => portal.addProductSheet());
}

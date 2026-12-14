// Flash sales on the Banners page (backend/admin_flash_sales.py): a switch that shows or hides
// Home's "Flash sale" row in the app. Sellers' flash sales still run and their prices still
// apply while it is off; only the row is hidden.
import { apiRequest } from "../api.js";

function summaryText(state) {
  const parts = [state.homeSection ? "Shown on Home" : "Hidden from Home"];
  parts.push(`${state.running} running now`, `${state.scheduled} coming`);
  return parts.join(" · ");
}

export class FlashSalesView {
  constructor(section) {
    this.toggle = section.querySelector("#flash-sales-home");
    this.status = section.querySelector("#flash-sales-status");
    this.toggle.addEventListener("change", () => this.save());
  }

  show(text, isError = false) {
    this.status.textContent = text;
    this.status.classList.toggle("error", isError);
  }

  async open() {
    this.toggle.disabled = true;
    try {
      const state = await apiRequest("/api/admin/flash-sales");
      this.toggle.checked = Boolean(state.homeSection);
      this.show(summaryText(state));
      this.toggle.disabled = false;
    } catch (error) {
      this.show(error.message || "Could not load the flash sales switch.", true);
    }
  }

  async save() {
    const wanted = this.toggle.checked;
    this.toggle.disabled = true;
    try {
      const state = await apiRequest("/api/admin/flash-sales", {
        method: "PUT",
        body: { homeSection: wanted }
      });
      this.toggle.checked = Boolean(state.homeSection);
      this.show(summaryText(state));
    } catch (error) {
      this.toggle.checked = !wanted;
      this.show(error.message || "Could not change the flash sales switch.", true);
    } finally {
      this.toggle.disabled = false;
    }
  }
}

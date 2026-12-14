import { apiRequest } from "../api.js";
import { when } from "./customers-view.js";

// Analytics > What customers search for (GET /api/admin/searches): the top searches typed in
// the app, and the ones that found nothing.
export class SearchReportView {
  constructor(panel) {
    this.days = panel.querySelector("#search-report-days");
    this.summary = panel.querySelector("#search-report-summary");
    this.topBody = panel.querySelector("#search-report-top");
    this.nothingBody = panel.querySelector("#search-report-nothing");
    this.requestId = 0;
    this.days.addEventListener("change", () => this.load());
  }

  async load() {
    const requestId = ++this.requestId;
    this.summary.textContent = "Loading...";
    try {
      const result = await apiRequest(
        `/api/admin/searches?days=${encodeURIComponent(this.days.value)}`
      );
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.top) || !Array.isArray(result?.nothing)) {
        throw new Error("Invalid searches response.");
      }
      this.summary.textContent = result.searches
        ? `${result.searches} searches, ${result.foundNothing} found nothing.`
        : "No searches yet.";
      this.fill(this.topBody, result.top, (item) => [
        String(item.times),
        item.foundNothing ? String(item.foundNothing) : "—"
      ]);
      this.fill(this.nothingBody, result.nothing, (item) => [String(item.times), when(item.lastAt)]);
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.summary.textContent = error.message || "Could not load the searches.";
    }
  }

  // Each search: its words, Stores or Products in a store, then `rest` (two more cells).
  fill(body, items, rest) {
    body.replaceChildren();
    for (const item of items) {
      const row = body.insertRow();
      const words = row.insertCell();
      words.dir = "auto";
      words.textContent = item.query;
      const where = row.insertCell();
      where.dir = "auto";
      where.textContent =
        item.kind === "stores" ? "Stores" : `Products in ${item.storeName || "a store"}`;
      for (const text of rest(item)) row.insertCell().textContent = text;
    }
    if (!items.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = 4;
      cell.textContent = "None.";
    }
  }
}

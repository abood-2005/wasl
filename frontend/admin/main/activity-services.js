import { apiRequest } from "../api.js";

// Entries shown at a time; "Load more" adds the next ones.
const PAGE_SIZE = 40;

export class ActivityService {
  constructor() {
    this.events = [];
    // True when there are older entries that match the same filters.
    this.hasMore = false;
    this.filters = {};
  }

  // The newest 40 entries that match: a new list.
  async load({ storeId = "all", fromAt = "", toAt = "" } = {}) {
    const filters = { storeId, fromAt, toAt };
    const page = await this.fetchPage(filters, 0);
    this.filters = filters;
    this.events = page.slice(0, PAGE_SIZE);
    this.hasMore = page.length > PAGE_SIZE;
  }

  // The next 40 older entries, with the same filters as the list already loaded.
  async loadMore() {
    const page = await this.fetchPage(this.filters, this.events.length);
    // New activity since the list loaded pushes entries down; skip the ones already shown.
    const shown = new Set(this.events.map((event) => event.id));
    this.events = [
      ...this.events,
      ...page.slice(0, PAGE_SIZE).filter((event) => !shown.has(event.id))
    ];
    this.hasMore = page.length > PAGE_SIZE;
  }

  async fetchPage({ storeId, fromAt, toAt }, offset) {
    // One more than a page, to know whether there are older entries.
    const params = new URLSearchParams({ limit: String(PAGE_SIZE + 1), offset: String(offset) });

    if (storeId !== "all") params.set("store_id", storeId);
    if (fromAt) params.set("from_at", fromAt);
    if (toAt) params.set("to_at", toAt);

    const events = await apiRequest(`/api/admin/activity?${params.toString()}`);
    if (!Array.isArray(events)) {
      throw new Error("Invalid activity response.");
    }
    return events;
  }

  async deleteSelected(ids, currentPassword) {
    return apiRequest("/api/admin/activity/delete", {
      method: "POST",
      body: {
        ids,
        current_password: currentPassword
      }
    });
  }

  list(storeId = "all") {
    if (storeId === "all") {
      return [...this.events];
    }

    return this.events.filter((event) => event.storeId === storeId);
  }
}
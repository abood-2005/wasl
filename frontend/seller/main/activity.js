import { sellerApi } from "../api.js";
import { appendNew, emptyRow, showMessage } from "./helpers.js";

export const activityMethods = {
  // The store's activity log, newest first, 40 at a time, matching the search and the
  // dates. Opening the page again with the same filters keeps the log on screen and
  // redraws only if new activity arrived. New filters start afresh.
  async loadActivity({ append = false } = {}) {
    if (!this.can("viewActivity")) return;
    const offset = append ? this.nextActivityOffset : 0;
    if (offset == null) return;

    const search = document.querySelector("#activity-search").value.trim();
    const fromAt = document.querySelector("#activity-from").value;
    const toAt = document.querySelector("#activity-to").value;
    if (fromAt && toAt && fromAt > toAt) {
      showMessage("#activity-message", "From must be before To.", true);
      return;
    }
    const filters = JSON.stringify([search, fromAt, toAt]);
    const refreshing = !append && this.activityState === "ready" && filters === this.activityFilters;
    const params = new URLSearchParams({ offset: String(offset), search });
    if (fromAt) params.set("from_at", fromAt);
    if (toAt) params.set("to_at", toAt);
    const requestId = (this.activityRequestId ?? 0) + 1;
    this.activityRequestId = requestId;
    if (!refreshing) {
      this.activityState = "loading";
      if (!append) {
        this.activity = [];
        this.nextActivityOffset = null;
        this.activitySnapshot = null;
        this.activityFilters = filters;
      }
      this.renderActivity();
    }

    try {
      const page = await sellerApi.request(`/api/store/activity?${params}`);
      if (requestId !== this.activityRequestId) return;
      if (!Array.isArray(page?.items)) throw new Error("Invalid activity response.");
      showMessage("#activity-message", "");
      if (!append) {
        const snapshot = JSON.stringify(page);
        if (refreshing && snapshot === this.activitySnapshot) return;
        this.activitySnapshot = snapshot;
      }
      this.activity = append ? appendNew(this.activity, page.items, "id") : page.items;
      this.nextActivityOffset = page.nextOffset;
      this.activityState = "ready";
    } catch (error) {
      if (requestId !== this.activityRequestId) return;
      showMessage("#activity-message", error.message || "Could not load activity.", true);
      // A failed refresh keeps the log already shown, with the error above it.
      if (refreshing) return;
      this.activityState = "error";
    }
    this.renderActivity();
  },

  renderActivity() {
    const body = document.querySelector("#activity-body");
    body.replaceChildren();

    (this.activity ?? []).forEach((entry) => {
      const row = body.insertRow();
      row.insertCell().textContent = new Date(entry.at).toLocaleString("en-GB");
      row.insertCell().textContent = entry.role ? `${entry.who} (${entry.role})` : entry.who;
      row.insertCell().textContent = entry.action;
      row.insertCell().textContent = entry.details ?? "";
    });

    if (!this.activity?.length) {
      emptyRow(
        body,
        4,
        this.activityState === "loading"
          ? "Loading activity..."
          : this.activityState === "error"
            ? "Could not load activity."
            : "No activity matches these filters."
      );
    }
    document.querySelector("#load-more-activity").hidden =
      this.activityState === "loading" || this.nextActivityOffset == null;
  }
};

export function bindActivity(portal) {
  document
    .querySelector('[data-page="activity"]')
    .addEventListener("click", () => portal.loadActivity());

  let searchTimer = null;
  document.querySelector("#activity-search").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => portal.loadActivity(), 300);
  });

  // Dates apply as soon as they are picked.
  const fromInput = document.querySelector("#activity-from");
  const toInput = document.querySelector("#activity-to");
  for (const input of [fromInput, toInput]) {
    input.addEventListener("change", () => portal.loadActivity());
  }
  document.querySelector("#activity-clear-dates").addEventListener("click", () => {
    fromInput.value = "";
    toInput.value = "";
    portal.loadActivity();
  });

  const loadMoreButton = document.querySelector("#load-more-activity");
  loadMoreButton.addEventListener("click", async () => {
    loadMoreButton.disabled = true;
    try {
      await portal.loadActivity({ append: true });
    } finally {
      loadMoreButton.disabled = false;
    }
  });
}

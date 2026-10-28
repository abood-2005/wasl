import { sellerApi } from "../api.js";
import { emptyRow, showMessage } from "./helpers.js";

export const activityMethods = {
  // The store's activity log, newest first, 40 at a time.
  async loadActivity({ append = false } = {}) {
    if (!this.can("viewActivity")) return;
    const offset = append ? this.nextActivityOffset : 0;
    if (offset == null) return;

    const params = new URLSearchParams({
      offset: String(offset),
      search: document.querySelector("#activity-search").value.trim()
    });
    const requestId = (this.activityRequestId ?? 0) + 1;
    this.activityRequestId = requestId;
    this.activityState = "loading";
    if (!append) {
      this.activity = [];
      this.nextActivityOffset = null;
    }
    this.renderActivity();

    try {
      const page = await sellerApi.request(`/api/store/activity?${params}`);
      if (requestId !== this.activityRequestId) return;
      if (!Array.isArray(page?.items)) throw new Error("Invalid activity response.");
      this.activity = append ? [...this.activity, ...page.items] : page.items;
      this.nextActivityOffset = page.nextOffset;
      this.activityState = "ready";
      showMessage("#activity-message", "");
    } catch (error) {
      if (requestId !== this.activityRequestId) return;
      this.activityState = "error";
      showMessage("#activity-message", error.message || "Could not load activity.", true);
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
            : "No activity found."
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

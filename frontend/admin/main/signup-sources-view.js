import { apiRequest } from "../api.js";
import { when } from "./customers-view.js";

// Analytics > Where customers come from (GET /api/admin/signup-sources): the sign-ups of the
// last days by what brought them, and the store links and announcements that brought most.
const SOURCES = [
  ["invite", "Invite from a friend"],
  ["store_link", "Store link"],
  ["announcement", "Announcement"],
  ["none", "Not tracked"]
];

export class SignupSourcesView {
  constructor(panel) {
    this.days = panel.querySelector("#signup-sources-days");
    this.summary = panel.querySelector("#signup-sources-summary");
    this.totalsBody = panel.querySelector("#signup-sources-totals");
    this.storesBody = panel.querySelector("#signup-sources-stores");
    this.announcementsBody = panel.querySelector("#signup-sources-announcements");
    this.nudges = panel.querySelector("#signup-sources-nudges");
    this.requestId = 0;
    this.days.addEventListener("change", () => this.load());
  }

  async load() {
    const requestId = ++this.requestId;
    this.summary.textContent = "Loading...";
    try {
      const result = await apiRequest(
        `/api/admin/signup-sources?days=${encodeURIComponent(this.days.value)}`
      );
      if (requestId !== this.requestId) return;
      if (!result?.sources || !Array.isArray(result.stores) || !Array.isArray(result.announcements)) {
        throw new Error("Invalid sign-ups response.");
      }
      const total = result.signUps;
      this.summary.textContent = total
        ? `${total} sign-up${total === 1 ? "" : "s"}.`
        : "No sign-ups in this time.";
      const share = (count) => (total ? `${Math.round((count / total) * 100)}%` : "—");
      this.fill(
        this.totalsBody,
        SOURCES.map(([key, label]) => [label, String(result.sources[key] ?? 0), share(result.sources[key] ?? 0)])
      );
      this.fill(
        this.storesBody,
        result.stores.map((item) => [item.storeName || "A deleted store", String(item.signUps)])
      );
      const nudges = result.firstOrderReminders;
      this.nudges.textContent = nudges?.sent
        ? `First-order reminders: ${nudges.sent} sent, ${nudges.ordered} ordered with the code ` +
          `(${Math.round((nudges.ordered / nudges.sent) * 100)}%).`
        : "First-order reminders: none sent in this time.";
      this.fill(
        this.announcementsBody,
        result.announcements.map((item) => [
          item.title || "A deleted announcement",
          item.sentAt ? when(item.sentAt) : "—",
          String(item.signUps)
        ])
      );
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.summary.textContent = error.message || "Could not load the sign-ups.";
    }
  }

  fill(body, rows) {
    body.replaceChildren();
    for (const cells of rows) {
      const row = body.insertRow();
      cells.forEach((text, index) => {
        const cell = row.insertCell();
        cell.textContent = text;
        if (index === 0) cell.dir = "auto";
      });
    }
    if (!rows.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = 3;
      cell.textContent = "None.";
    }
  }
}

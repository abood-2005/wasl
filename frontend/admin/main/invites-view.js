// Invite a friend, on the Coupons page: how many invite codes were made and used
// (backend/admin_invites.py), and the last orders that used a code, to spot a customer who
// invites themself.
import { codeTag } from "./coupons-view.js";
import { apiRequest } from "../api.js";

export class InvitesView {
  constructor(section) {
    this.body = section.querySelector("#invites-body");
    this.summary = section.querySelector("#invites-summary");
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/invites");
      if (!Array.isArray(result?.items)) throw new Error("Invalid invites response.");
      this.render(result);
    } catch (error) {
      this.summary.textContent = error.message || "Could not load invites.";
      this.summary.classList.add("error");
    }
  }

  render(result) {
    this.summary.classList.remove("error");
    this.summary.textContent =
      `${result.codes} invite codes made · ${result.used} used by a friend`;
    this.body.replaceChildren();
    for (const item of result.items) {
      const row = this.body.insertRow();
      row.insertCell().append(codeTag(item.code));
      row.insertCell().textContent = item.inviterName || "Deleted account";
      row.insertCell().textContent = item.friendName;
      row.insertCell().textContent = `${item.storeName} · ${item.reference}`;
      row.insertCell().textContent = item.status;
    }
    if (!result.items.length) {
      const cell = this.body.insertRow().insertCell();
      cell.colSpan = 5;
      cell.textContent = "No friend has used an invite code yet.";
    }
  }
}

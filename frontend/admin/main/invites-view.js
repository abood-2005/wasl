// Invite a friend, on the Coupons page: how many invite codes were used and the rewards
// given (backend/admin_invites.py), and the last orders that used a code, to spot a
// customer who invites themself.
import { apiRequest } from "../api.js";

const REWARD = {
  none: "Not yet (order not delivered)",
  alreadyRewarded: "None (the inviter already had their reward)",
  given: "Given, not used yet",
  used: "Used",
  takenBack: "Taken back (order no longer delivered)"
};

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
      `${result.codes} invite codes made · ${result.used} used by a friend · ` +
      `${result.rewards} rewards given, ${result.rewardsUsed} of them used.`;
    this.body.replaceChildren();
    for (const item of result.items) {
      const row = this.body.insertRow();
      row.insertCell().textContent = item.code;
      row.insertCell().textContent = item.inviterName || "Deleted account";
      row.insertCell().textContent = item.friendName;
      row.insertCell().textContent = `${item.storeName} · ${item.reference}`;
      row.insertCell().textContent = item.status;
      row.insertCell().textContent = REWARD[item.reward] ?? item.reward;
    }
    if (!result.items.length) {
      const cell = this.body.insertRow().insertCell();
      cell.colSpan = 6;
      cell.textContent = "No friend has used an invite code yet.";
    }
  }
}

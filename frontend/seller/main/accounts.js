import { sellerApi } from "../api.js";
import { emptyRow, showMessage } from "./helpers.js";

export const accountMethods = {
  async loadAccounts() {
    if (!this.can("passwordReset")) return;
    this.accountsState = "loading";
    this.renderAccounts();
    try {
      const page = await sellerApi.request("/api/store/accounts");
      if (!Array.isArray(page?.items)) throw new Error("Invalid accounts response.");
      this.accounts = page.items;
      this.accountsState = "ready";
    } catch (error) {
      this.accountsState = "error";
      showMessage("#account-message", error.message || "Could not load accounts.", true);
    }
    this.renderAccounts();
  },

  // The API checks the same rule: an Admin cannot reset an Owner's password.
  canResetPassword(account) {
    return this.can("passwordReset") &&
      account.email !== this.account.email &&
      !account.blocked &&
      (account.role !== "Owner" || this.account.role === "Owner");
  },

  renderAccounts() {
    if (!this.permissions.pages.includes("accounts")) return;

    const body = document.querySelector("#accounts-body");
    body.replaceChildren();
    if (this.accountsState !== "ready") {
      emptyRow(body, 6, this.accountsState === "error" ? "Could not load accounts." : "Loading accounts...");
      return;
    }

    this.accounts.forEach((account) => {
      const row = body.insertRow();
      row.insertCell().textContent = account.name;
      row.insertCell().textContent = account.email;
      row.insertCell().textContent = account.role;
      row.insertCell().textContent = account.blocked
        ? "Blocked"
        : account.passwordResetRequired ? "Must set a new password" : "Active";
      row.insertCell().textContent = account.createdAt
        ? new Date(account.createdAt).toLocaleDateString("en-GB")
        : "—";

      const actions = row.insertCell();
      if (!this.canResetPassword(account)) {
        actions.textContent = "—";
        return;
      }
      const resetButton = document.createElement("button");
      resetButton.type = "button";
      resetButton.className = "table-action";
      resetButton.textContent = "Reset password";
      resetButton.setAttribute("aria-label", `Reset password for ${account.name}`);
      resetButton.addEventListener("click", () => this.resetAccountPassword(account, resetButton));
      actions.append(resetButton);
    });
  },

  async resetAccountPassword(account, button) {
    if (!this.canResetPassword(account)) return;
    if (!window.confirm(
      `Give ${account.name} a new temporary password? They will be signed out and must choose a new password when they sign in.`
    )) return;

    button.disabled = true;
    showMessage("#account-message", "Creating a temporary password...");
    try {
      const result = await sellerApi.request(
        `/api/store/accounts/${encodeURIComponent(account.email)}/temporary-password`,
        { method: "POST" }
      );
      if (typeof result?.temporaryPassword !== "string") throw new Error("Invalid password response.");
      await this.loadAccounts();
      showMessage(
        "#account-message",
        `Temporary password for ${account.email}: ${result.temporaryPassword} — ` +
        `give it to them privately. It works for ${result.expiresInHours} hours, ` +
        "and they must choose a new password when they sign in."
      );
    } catch (error) {
      button.disabled = false;
      showMessage("#account-message", error.message || "Could not reset the password.", true);
    }
  }
};

export function bindAccounts(portal) {
  document.querySelector('[data-page="accounts"]').addEventListener("click", () => portal.loadAccounts());
}
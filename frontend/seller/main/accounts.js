import { sellerApi } from "../api.js";
import { emptyRow, showMessage } from "./helpers.js";

export const accountMethods = {
  // Only the first load shows "Loading accounts...". Later loads keep the table
  // on screen and redraw only when an account was added or changed.
  async loadAccounts() {
    if (!this.can("passwordReset")) return;
    const refreshing = this.accountsState === "ready";
    if (!refreshing) {
      this.accountsState = "loading";
      this.renderAccounts();
    }
    try {
      const page = await sellerApi.request("/api/store/accounts");
      if (!Array.isArray(page?.items)) throw new Error("Invalid accounts response.");
      const snapshot = JSON.stringify(page.items);
      if (refreshing && snapshot === this.accountsSnapshot) return;
      this.accountsSnapshot = snapshot;
      this.accounts = page.items;
      this.accountsState = "ready";
    } catch (error) {
      showMessage("#account-message", error.message || "Could not load accounts.", true);
      // A failed refresh keeps the table already shown, with the error above it.
      if (refreshing) return;
      this.accountsState = "error";
    }
    this.renderAccounts();
  },

  // The API checks the same rule: an Admin cannot reset an Owner's password.
  canResetPassword(account) {
    return (
      this.can("passwordReset") &&
      account.email !== this.account.email &&
      !account.blocked &&
      (account.role !== "Owner" || this.account.role === "Owner")
    );
  },

  // The API checks the same rules: only accounts blocked by wrong passwords,
  // and never an Owner (only Wasl unblocks Owners).
  canUnblock(account) {
    return (
      this.can("passwordReset") &&
      account.blocked &&
      account.blockedReason === "failed_sign_ins" &&
      account.role !== "Owner"
    );
  },

  // The API checks the same rule as for passwords: only an Owner resets an Owner.
  canResetTwoFactor(account) {
    return (
      this.can("passwordReset") &&
      account.email !== this.account.email &&
      account.twoFactorEnabled &&
      (account.role !== "Owner" || this.account.role === "Owner")
    );
  },

  renderAccounts() {
    if (!this.permissions.pages.includes("accounts")) return;

    const body = document.querySelector("#accounts-body");
    body.replaceChildren();
    if (this.accountsState !== "ready") {
      emptyRow(
        body,
        6,
        this.accountsState === "error" ? "Could not load accounts." : "Loading accounts..."
      );
      return;
    }

    this.accounts.forEach((account) => {
      const row = body.insertRow();
      row.insertCell().textContent = account.name;
      row.insertCell().textContent = account.email;
      row.insertCell().textContent = account.role;
      row.insertCell().textContent = account.blocked
        ? account.blockedReason === "failed_sign_ins"
          ? "Blocked: 6 wrong passwords"
          : "Blocked"
        : account.passwordResetRequired
          ? "Must set a new password"
          : account.twoFactorEnabled
            ? "Active · two-step on"
            : "Active";
      row.insertCell().textContent = account.createdAt
        ? new Date(account.createdAt).toLocaleDateString("en-GB")
        : "—";

      const cell = row.insertCell();
      const actions = document.createElement("div");
      actions.className = "account-actions";
      cell.append(actions);
      const addButton = (text, label, onClick) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "table-action";
        button.textContent = text;
        button.setAttribute("aria-label", `${label} ${account.name}`);
        button.addEventListener("click", () => onClick(button));
        actions.append(button);
      };

      if (this.canUnblock(account)) {
        addButton("Unblock", "Unblock", (button) => this.unblockAccount(account, button));
      }
      if (this.canResetPassword(account)) {
        addButton("Reset password", "Reset password for", (button) =>
          this.resetAccountPassword(account, button)
        );
      }
      if (this.canResetTwoFactor(account)) {
        addButton("Reset two-step sign-in", "Reset two-step sign-in for", (button) =>
          this.resetAccountTwoFactor(account, button)
        );
      }
      if (!actions.childElementCount) {
        cell.textContent =
          account.blocked && account.role === "Owner" ? "Ask Mooda to unblock" : "—";
      }
    });
  },

  async resetAccountTwoFactor(account, button) {
    if (!this.canResetTwoFactor(account)) return;
    if (
      !window.confirm(
        `Reset two-step sign-in for ${account.name}? Use this when they lost their phone. ` +
          "They will be signed out, and sign in with their password only (or set it up again, " +
          "if your store requires it)."
      )
    )
      return;

    button.disabled = true;
    showMessage("#account-message", "Resetting two-step sign-in...");
    try {
      await sellerApi.request(
        `/api/store/accounts/${encodeURIComponent(account.email)}/two-factor/reset`,
        { method: "POST" }
      );
      await this.loadAccounts();
      showMessage("#account-message", `Two-step sign-in was reset for ${account.name}.`);
    } catch (error) {
      button.disabled = false;
      showMessage("#account-message", error.message || "Could not reset two-step sign-in.", true);
    }
  },

  async unblockAccount(account, button) {
    if (!this.canUnblock(account)) return;
    if (!window.confirm(`Unblock ${account.name}? They can sign in again with their password.`))
      return;

    button.disabled = true;
    showMessage("#account-message", "Unblocking...");
    try {
      await sellerApi.request(`/api/store/accounts/${encodeURIComponent(account.email)}/unblock`, {
        method: "POST"
      });
      await this.loadAccounts();
      showMessage("#account-message", `${account.name} is unblocked and can sign in again.`);
    } catch (error) {
      button.disabled = false;
      showMessage("#account-message", error.message || "Could not unblock the account.", true);
    }
  },

  async resetAccountPassword(account, button) {
    if (!this.canResetPassword(account)) return;
    if (
      !window.confirm(
        `Give ${account.name} a new temporary password? They will be signed out and must choose a new password when they sign in.`
      )
    )
      return;

    button.disabled = true;
    showMessage("#account-message", "Creating a temporary password...");
    try {
      const result = await sellerApi.request(
        `/api/store/accounts/${encodeURIComponent(account.email)}/temporary-password`,
        { method: "POST" }
      );
      if (typeof result?.temporaryPassword !== "string")
        throw new Error("Invalid password response.");
      await this.loadAccounts();
      showMessage(
        "#account-message",
        `Temporary password for ${account.email}: ${result.temporaryPassword} — ` +
          `give it to them privately. It works for ${result.expiresInMinutes} minutes, ` +
          "and they must choose a new password when they sign in."
      );
    } catch (error) {
      button.disabled = false;
      showMessage("#account-message", error.message || "Could not reset the password.", true);
    }
  }
};

export function bindAccounts(portal) {
  document
    .querySelector('[data-page="accounts"]')
    .addEventListener("click", () => portal.loadAccounts());
}

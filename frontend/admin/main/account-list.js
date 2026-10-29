export class AccountListView {
  constructor(
    tableBody,
    onRoleChange,
    onToggleBlocked,
    onDelete,
    onTemporaryPassword,
    onResetTwoFactor
  ) {
    this.tableBody = tableBody;
    this.onRoleChange = onRoleChange;
    this.onToggleBlocked = onToggleBlocked;
    this.onDelete = onDelete;
    this.onTemporaryPassword = onTemporaryPassword;
    this.onResetTwoFactor = onResetTwoFactor;
  }

  render(accounts) {
    this.tableBody.replaceChildren();

    if (accounts.length === 0) {
      const row = this.tableBody.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 5;
      cell.textContent = "No accounts yet.";
      return;
    }

    for (const account of accounts) {
      const row = this.tableBody.insertRow();
      row.insertCell().textContent = account.name;
      row.insertCell().textContent = account.email;

      const select = document.createElement("select");
      select.className = "role-select";
      select.setAttribute("aria-label", `Role for ${account.name}`);

      for (const role of ["Owner", "Admin", "Seller", "Accountant"]) {
        const option = document.createElement("option");
        option.value = role;
        option.textContent = role;
        select.append(option);
      }

      select.value = account.role;
      select.addEventListener("change", () => {
        this.onRoleChange(account, select.value);
      });

      row.insertCell().append(select);
      row.insertCell().textContent = account.blocked
        ? account.blockedReason === "failed_sign_ins"
          ? "Blocked: 6 wrong passwords"
          : "Blocked"
        : account.twoFactorEnabled
          ? "Active · two-step on"
          : "Active";

      const actionCell = row.insertCell();
      const button = document.createElement("button");
      button.type = "button";
      button.className = account.blocked ? "table-action" : "table-action danger";
      button.textContent = account.blocked ? "Unblock" : "Block";
      button.addEventListener("click", () => {
        this.onToggleBlocked(account);
      });
      actionCell.append(button);
      const passwordButton = document.createElement("button");
      passwordButton.type = "button";
      passwordButton.className = "table-action";
      passwordButton.textContent = "Set temporary password";
      passwordButton.disabled = account.blocked;
      passwordButton.addEventListener("click", () => {
        this.onTemporaryPassword(account);
      });
      actionCell.append(passwordButton);

      if (account.twoFactorEnabled) {
        const twoFactorButton = document.createElement("button");
        twoFactorButton.type = "button";
        twoFactorButton.className = "table-action";
        twoFactorButton.textContent = "Reset two-step sign-in";
        twoFactorButton.addEventListener("click", () => this.onResetTwoFactor(account));
        actionCell.append(twoFactorButton);
      }
      const deleteButton = document.createElement("button");
      deleteButton.type = "button";
      deleteButton.className = "table-action danger";
      deleteButton.textContent = "Delete";
      deleteButton.addEventListener("click", () => this.onDelete(account));
      actionCell.append(deleteButton);
    }
  }
}

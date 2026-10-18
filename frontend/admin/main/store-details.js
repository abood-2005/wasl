import { AccountListView } from "./account-list.js";

export class StoreDetailsView {
  constructor(panel, accountService, onDeleteStore, onAccountsChanged) {
    this.panel = panel;
    this.storeSection = panel.closest('[data-view="stores"]');
    this.addStoreButton = this.storeSection.querySelector("#show-store-form");
    this.storeForm = this.storeSection.querySelector("#store-form");
    this.storeSearch = this.storeSection.querySelector("#store-search-field");
    this.storeTable = this.storeSection
      .querySelector("#store-table-body")
      .closest(".table-scroll");
    this.accountService = accountService;
    this.onDeleteStore = onDeleteStore;
    this.onAccountsChanged = onAccountsChanged;

    this.name = panel.querySelector("#store-name");
    this.owner = panel.querySelector("#store-owner");
    this.accounts = panel.querySelector("#store-accounts");
    this.accountForm = panel.querySelector("#account-form");

    this.accountList = new AccountListView(
      panel.querySelector("#account-table-body"),

      async (account, newRole) => {
  const previousRole = account.role;

  try {
    const result = await this.accountService.changeRole(
      this.currentStore,
      account,
      newRole
    );

    await this.refreshAccounts(
      result,
      "Account role changed",
      `${account.email}: ${previousRole} to ${newRole}.`
    );
  } catch (error) {
    window.alert(error.message || "Could not change the account role.");
    this.accountList.render(this.activeAccounts());
  }
},

     async (account) => {
  const wasBlocked = account.blocked;

  try {
    const result = await this.accountService.toggleBlocked(
      this.currentStore,
      account
    );

    await this.refreshAccounts(
      result,
      wasBlocked ? "Account unblocked" : "Account blocked",
      account.email
    );
  } catch (error) {
    window.alert(error.message || "Could not change the account status.");
    this.accountList.render(this.activeAccounts());
  }
},

      async (account) => {
  const confirmed = window.confirm(
    `Delete the account ${account.email}?`
  );
  if (!confirmed) return;

  try {
    const result = await this.accountService.deleteAccount(
      this.currentStore,
      account
    );
    await this.refreshAccounts(result, "Account deleted", account.email);
  } catch (error) {
    window.alert(error.message || "Could not delete the account.");
    this.accountList.render(this.activeAccounts());
  }
}
    );

    panel.querySelector("#show-account-form").addEventListener(
      "click",
      () => {
        this.accountForm.hidden = false;
        this.accountForm.querySelector('input[name="name"]').focus();
      }
    );

    panel.querySelector("#cancel-account-form").addEventListener(
      "click",
      () => {
        this.accountForm.hidden = true;
      }
    );

    this.accountForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = this.accountForm.querySelector('button[type="submit"]');
  if (button) button.disabled = true;

  try {
    const data = Object.fromEntries(new FormData(this.accountForm));
    const result = await this.accountService.createAccount(
      this.currentStore,
      data
    );

   await this.refreshAccounts(
      result,
      "Account created",
      `${data.email} (${data.role}).`
    );

    if (result.ok) {
      this.accountForm.reset();
      this.accountForm.hidden = true;
    }
  } catch (error) {
    window.alert(error.message || "Could not create account.");
  } finally {
    if (button) button.disabled = false;
  }
});

    panel.querySelector("#close-store-details").addEventListener(
      "click",
      () => this.hide()
    );

    panel.querySelector("#delete-store").addEventListener(
      "click",
      () => this.onDeleteStore(this.currentStore)
    );
  }

  async refreshAccounts(result, action, details) {
  if (!result.ok) {
    window.alert(result.message);
    this.accountList.render(this.activeAccounts());
    return;
  }

  if (typeof this.accountService.load === "function") {
    await this.accountService.load();
    const updatedStore = this.accountService
      .listAllStores()
      .find((store) => store.id === this.currentStore.id);

    if (!updatedStore) throw new Error("Store is no longer available.");
    this.currentStore = updatedStore;
  }

  this.accountList.render(this.activeAccounts());
  this.accounts.textContent = `Accounts: ${this.activeAccounts().length}`;
  await this.onAccountsChanged(this.currentStore, action, details);
}

  activeAccounts() {
    return this.currentStore.accounts.filter((account) => !account.deletedAt);
  }

  show(store) {
    this.currentStore = store;
    this.name.textContent = store.name;
    this.owner.textContent = `Owner: ${store.owner}`;
    this.accounts.textContent = `Accounts: ${this.activeAccounts().length}`;
    this.accountList.render(this.activeAccounts());
    this.accountForm.reset();
    this.accountForm.hidden = true;

    this.storeForm.hidden = true;
    this.addStoreButton.hidden = true;
    this.storeSearch.hidden = true;
    this.storeTable.hidden = true;
    this.panel.hidden = false;
  }

  hide() {
    this.accountForm.hidden = true;
    this.panel.hidden = true;
    this.addStoreButton.hidden = false;
    this.storeSearch.hidden = false;
    this.storeTable.hidden = false;
  }
}

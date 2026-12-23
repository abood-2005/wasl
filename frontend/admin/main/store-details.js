import { AccountListView } from "./account-list.js";
import { DeliveryFeesView } from "./delivery-fees-view.js";
import { ExchangesView } from "./exchanges-view.js";

export class StoreDetailsView {
  constructor(panel, accountService, onDeleteStore, onAccountsChanged, onSetArea) {
    this.panel = panel;
    this.storeSection = panel.closest('[data-view="stores"]');
    this.addStoreButton = this.storeSection.querySelector("#show-store-form");
    this.storeForm = this.storeSection.querySelector("#store-form");
    this.storeSearch = this.storeSection.querySelector("#store-search-field");
    this.storeTable = this.storeSection.querySelector("#store-table-body").closest(".table-scroll");
    this.accountService = accountService;
    this.onDeleteStore = onDeleteStore;
    this.onAccountsChanged = onAccountsChanged;

    this.name = panel.querySelector("#store-name");
    this.owner = panel.querySelector("#store-owner");
    this.accounts = panel.querySelector("#store-accounts");
    this.totalOrders = panel.querySelector("#store-total-orders");
    this.activeProducts = panel.querySelector("#store-active-products");
    this.accountForm = panel.querySelector("#account-form");
    this.passwordPanel = panel.querySelector("#temporary-password-panel");
    this.passwordAccount = panel.querySelector("#temporary-password-account");
    this.passwordValue = panel.querySelector("#temporary-password-value");
    this.passwordMessage = panel.querySelector("#temporary-password-message");
    this.passwordRequestPending = false;
    this.area = panel.querySelector("#store-area");
    this.areaMessage = panel.querySelector("#store-area-message");
    panel.querySelector("#save-store-area").addEventListener("click", () => this.saveArea());
    this.onSetArea = onSetArea;
    // Saving the fees records "Delivery fees changed" in the activity log.
    this.deliveryFees = new DeliveryFeesView(panel.querySelector("#store-delivery-fees"), () =>
      this.onAccountsChanged(this.currentStore)
    );
    // Saving the exchange rule records "Exchange rule changed" there too.
    this.exchanges = new ExchangesView(panel.querySelector("#store-exchanges"), () =>
      this.onAccountsChanged(this.currentStore)
    );
    this.accountList = new AccountListView(
      panel.querySelector("#account-table-body"),

      async (account, newRole) => {
        const previousRole = account.role;

        try {
          const result = await this.accountService.changeRole(this.currentStore, account, newRole);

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
          const result = await this.accountService.toggleBlocked(this.currentStore, account);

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
        const confirmed = window.confirm(`Delete the account ${account.email}?`);
        if (!confirmed) return;

        try {
          const result = await this.accountService.deleteAccount(this.currentStore, account);
          await this.refreshAccounts(result, "Account deleted", account.email);
        } catch (error) {
          window.alert(error.message || "Could not delete the account.");
          this.accountList.render(this.activeAccounts());
        }
      },
      async (account) => {
        if (this.passwordRequestPending) return;

        const confirmed = window.confirm(
          `Issue a new temporary password for ${account.email}? This replaces their current password and signs them out.`
        );
        if (!confirmed) return;

        this.passwordRequestPending = true;
        try {
          const result = await this.accountService.issueTemporaryPassword(
            this.currentStore,
            account
          );
          if (!result?.temporaryPassword) {
            throw new Error("The API did not return a temporary password.");
          }

          this.passwordAccount.textContent = `Account: ${account.email}`;
          this.passwordValue.value = result.temporaryPassword;
          this.passwordMessage.textContent = "";
          this.passwordPanel.hidden = false;
          this.passwordValue.focus();
          this.passwordValue.select();
        } catch (error) {
          window.alert(error.message || "Could not issue a temporary password.");
        } finally {
          this.passwordRequestPending = false;
        }
      },
      async (account) => {
        const confirmed = window.confirm(
          `Reset two-step sign-in for ${account.email}? Use this when they lost their phone. It signs them out.`
        );
        if (!confirmed) return;

        try {
          const result = await this.accountService.resetTwoFactor(this.currentStore, account);
          await this.refreshAccounts(result, "Two-step sign-in reset", account.email);
        } catch (error) {
          window.alert(error.message || "Could not reset two-step sign-in.");
          this.accountList.render(this.activeAccounts());
        }
      }
    );

    panel.querySelector("#copy-temporary-password").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(this.passwordValue.value);
        this.passwordMessage.textContent = "Password copied.";
      } catch {
        this.passwordValue.focus();
        this.passwordValue.select();
        this.passwordMessage.textContent =
          "Copy was blocked. Press Ctrl+C to copy the selected password.";
      }
    });

    document.querySelectorAll(".nav-button").forEach((button) => {
      button.addEventListener("click", () => {
        if (button.dataset.page !== "stores") {
          this.clearTemporaryPassword();
        }
      });
    });

    window.addEventListener("pagehide", () => this.clearTemporaryPassword());

    panel.querySelector("#close-temporary-password").addEventListener("click", () => {
      this.clearTemporaryPassword();
    });

    panel.querySelector("#show-account-form").addEventListener("click", () => {
      this.accountForm.hidden = false;
      this.accountForm.querySelector('input[name="name"]').focus();
    });

    panel.querySelector("#cancel-account-form").addEventListener("click", () => {
      this.accountForm.hidden = true;
    });

    this.accountForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = this.accountForm.querySelector('button[type="submit"]');
      if (button) button.disabled = true;

      try {
        const data = Object.fromEntries(new FormData(this.accountForm));
        const result = await this.accountService.createAccount(this.currentStore, data);

        await this.refreshAccounts(result, "Account created", `${data.email} (${data.role}).`);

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

    panel.querySelector("#close-store-details").addEventListener("click", () => this.hide());

    panel
      .querySelector("#delete-store")
      .addEventListener("click", () => this.onDeleteStore(this.currentStore));
  }

  // The store's area (shown in the Mooda app); saving records "Store area changed".
  async saveArea() {
    const store = this.currentStore;
    const button = this.panel.querySelector("#save-store-area");
    button.disabled = true;
    this.areaMessage.classList.remove("error");
    this.areaMessage.textContent = "Saving the area...";
    try {
      const updated = await this.onSetArea(store, this.area.value || null);
      if (this.currentStore?.id !== store.id) return;
      if (updated) this.currentStore = updated;
      this.areaMessage.textContent = "Area saved. The Mooda app shows it.";
    } catch (error) {
      this.areaMessage.classList.add("error");
      this.areaMessage.textContent = error.message || "Could not save the area.";
    } finally {
      button.disabled = false;
    }
  }

  clearTemporaryPassword() {
    this.passwordValue.value = "";
    this.passwordAccount.textContent = "";
    this.passwordMessage.textContent = "";
    this.passwordPanel.hidden = true;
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
    this.totalOrders.textContent = `Total orders: ${this.currentStore.totalOrders ?? 0}`;
    this.activeProducts.textContent = `Active products: ${this.currentStore.activeProducts ?? 0}`;
    await this.onAccountsChanged(this.currentStore, action, details);
  }

  activeAccounts() {
    return this.currentStore.accounts.filter((account) => !account.deletedAt);
  }

  show(store) {
    this.clearTemporaryPassword();
    this.currentStore = store;
    this.name.textContent = store.name;
    this.owner.textContent = `Owner: ${store.owner}`;
    this.accounts.textContent = `Accounts: ${this.activeAccounts().length}`;
    this.totalOrders.textContent = `Total orders: ${store.totalOrders ?? 0}`;
    this.activeProducts.textContent = `Active products: ${store.activeProducts ?? 0}`;
    this.accountList.render(this.activeAccounts());
    this.accountForm.reset();
    this.accountForm.hidden = true;
    this.deliveryFees.show(store.id);
    this.exchanges.show(store.id);
    this.area.value = store.area ?? "";
    this.areaMessage.textContent = "";

    this.storeForm.hidden = true;
    this.addStoreButton.hidden = true;
    this.storeSearch.hidden = true;
    this.storeTable.hidden = true;
    this.panel.hidden = false;
  }

  hide() {
    this.clearTemporaryPassword();
    this.accountForm.hidden = true;
    this.panel.hidden = true;
    this.addStoreButton.hidden = false;
    this.storeSearch.hidden = false;
    this.storeTable.hidden = false;
  }
}

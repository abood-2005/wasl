export class DatabasePreviewView {
  constructor(panel, getStores, onRestoreAccount, onRestoreStore) {
    this.panel = panel;
    this.getStores = getStores;
    this.onRestoreAccount = onRestoreAccount;
    this.onRestoreStore = onRestoreStore;
    this.search = panel.querySelector("#database-search");
    this.filter = panel.querySelector("#database-search-filter");
    this.message = panel.querySelector("#database-message");
    this.storeSection = panel.querySelector("#database-stores");
    this.accountSection = panel.querySelector("#database-accounts");
    this.storeBody = panel.querySelector("#database-store-body");
    this.accountBody = panel.querySelector("#database-account-body");
    this.mode = "none";

    this.search.addEventListener("input", () => {
      this.mode = this.search.value.trim() ? "search" : "none";
      this.render();
    });
    this.filter.addEventListener("change", () => {
      this.mode = this.search.value.trim() ? "search" : "none";
      this.render();
    });
    panel
      .querySelector("#database-all-stores")
      .addEventListener("click", () => this.showAll("stores"));
    panel
      .querySelector("#database-all-accounts")
      .addEventListener("click", () => this.showAll("accounts"));
  }

  showAll(type) {
    this.search.value = "";
    this.mode = type;
    this.render();
  }

  render() {
    const query = this.search.value.trim().toLowerCase();
    const stores = this.getStores();
    const searchStores = this.mode === "search" && this.filter.value !== "accounts";
    const searchAccounts = this.mode === "search" && this.filter.value !== "stores";
    const showStores = this.mode === "stores" || searchStores;
    const showAccounts = this.mode === "accounts" || searchAccounts;

    this.storeSection.hidden = !showStores;
    this.accountSection.hidden = !showAccounts;
    this.message.hidden = showStores || showAccounts;
    if (this.mode === "none") {
      this.message.textContent = "Search for a record or choose All stores or All accounts.";
      return;
    }

    if (showStores) {
      const matches = stores.filter(
        (store) =>
          !searchStores ||
          [store.id, store.name, store.owner].some((value) =>
            String(value).toLowerCase().includes(query)
          )
      );
      this.renderStores(matches, Boolean(query));
    }
    if (showAccounts) {
      const matches = stores.flatMap((store) =>
        store.accounts
          .filter(
            (account) =>
              !searchAccounts ||
              [store.id, store.name, store.owner, account.name, account.email, account.role].some(
                (value) => String(value).toLowerCase().includes(query)
              )
          )
          .map((account) => ({ store, account }))
      );
      this.renderAccounts(matches, Boolean(query));
    }
  }

  renderStores(stores, searched) {
    this.storeBody.replaceChildren();

    if (!stores.length) {
      this.emptyRow(
        this.storeBody,
        8,
        searched ? "No stores match this search." : "No stores yet."
      );
      return;
    }

    for (const store of stores) {
      const row = this.storeBody.insertRow();
      const values = [
        store.id,
        store.name,
        store.owner,
        store.createdAt,
        String(store.accounts.filter((account) => !account.deletedAt).length),
        store.subscription.amountIqd.toLocaleString("en-US"),
        store.deletedAt ? "Deleted" : "Active"
      ];
      values.forEach((value) => {
        row.insertCell().textContent = value;
      });

      const actionCell = row.insertCell();
      if (store.deletedAt) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "table-action";
        button.textContent = "Restore";
        button.addEventListener("click", async () => {
          const confirmed = window.confirm(
            `Restore "${store.name}" and its retained records? Items deleted separately will stay deleted.`
          );
          if (!confirmed) return;

          button.disabled = true;
          try {
            await this.onRestoreStore(store);
          } catch (error) {
            window.alert(error.message || "Could not restore store.");
            button.disabled = false;
          }
        });
        actionCell.append(button);
      }
    }
  }

  renderAccounts(accounts, searched) {
    this.accountBody.replaceChildren();

    if (!accounts.length) {
      this.emptyRow(
        this.accountBody,
        6,
        searched ? "No accounts match this search." : "No accounts yet."
      );
      return;
    }

    for (const { store, account } of accounts) {
      const row = this.accountBody.insertRow();
      const status = account.deletedAt
        ? "Deleted"
        : store.deletedAt
          ? "Store deleted"
          : account.blocked
            ? "Blocked"
            : "Active";

      [store.name, account.name, account.email, account.role, status].forEach((value) => {
        row.insertCell().textContent = value;
      });

      const actionCell = row.insertCell();
      if (account.deletedAt && !store.deletedAt) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "table-action";
        button.textContent = "Restore";
        button.addEventListener("click", async () => {
          if (!window.confirm(`Restore ${account.email} in ${store.name}?`)) return;

          button.disabled = true;
          try {
            await this.onRestoreAccount(store, account);
          } catch (error) {
            window.alert(error.message || "Could not restore account.");
            button.disabled = false;
          }
        });
        actionCell.append(button);
      }
    }
  }

  emptyRow(body, columns, text) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = columns;
    cell.textContent = text;
  }
}

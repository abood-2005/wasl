import { apiRequest } from "../api.js";
import { discountText, rulesText, usesText, whoPays } from "./coupons-view.js";
import { when } from "./customers-view.js";

// A phone's digits as the Customers page searches it: "0770 123 4567" -> "7701234567".
const phoneDigits = (text) =>
  String(text)
    .replace(/[٠-٩]/g, (digit) => String(digit.charCodeAt(0) - 0x0660))
    .replace(/[^0-9]/g, "")
    .replace(/^(00)?964/, "")
    .replace(/^0/, "");

export class DatabasePreviewView {
  constructor(
    panel,
    getStores,
    getCoupons,
    onRestoreAccount,
    onRestoreStore,
    onDeleteStoreForever,
    onWipeTestData,
    onDeleteAccountForever
  ) {
    this.panel = panel;
    this.getStores = getStores;
    // Mooda coupons that are deleted, or whose last day has passed.
    this.getCoupons = getCoupons;
    this.onRestoreAccount = onRestoreAccount;
    this.onRestoreStore = onRestoreStore;
    this.onDeleteStoreForever = onDeleteStoreForever;
    this.onWipeTestData = onWipeTestData;
    this.onDeleteAccountForever = onDeleteAccountForever;
    this.search = panel.querySelector("#database-search");
    this.filter = panel.querySelector("#database-search-filter");
    this.message = panel.querySelector("#database-message");
    this.storeSection = panel.querySelector("#database-stores");
    this.accountSection = panel.querySelector("#database-accounts");
    this.couponSection = panel.querySelector("#database-coupons");
    this.storeBody = panel.querySelector("#database-store-body");
    this.accountBody = panel.querySelector("#database-account-body");
    this.couponBody = panel.querySelector("#database-coupon-body");
    this.customerSection = panel.querySelector("#database-customers");
    this.customerBody = panel.querySelector("#database-customer-body");
    this.customerSummary = panel.querySelector("#database-customer-summary");
    this.announcementSection = panel.querySelector("#database-announcement-list");
    // Set by app.js: loads the sent announcements (announcements-view.js).
    this.onShowAnnouncements = () => {};
    // Every app customer, loaded from the API the first time they are shown.
    this.customers = null;
    this.customersLimited = false;
    this.customersState = "idle";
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
    panel
      .querySelector("#database-all-coupons")
      .addEventListener("click", () => this.showAll("coupons"));
    panel
      .querySelector("#database-announcements")
      .addEventListener("click", () => this.showAll("announcements"));
    panel
      .querySelector("#database-all-customers")
      .addEventListener("click", () => {
        // Asked for again: the newest list, blocks and new sign-ups included.
        if (this.customersState !== "loading") this.customersState = "idle";
        this.showAll("customers");
      });
  }

  async loadCustomers() {
    if (this.customersState === "loading" || this.customersState === "ready") return;
    this.customersState = "loading";
    try {
      const result = await apiRequest("/api/admin/customers/all");
      if (!Array.isArray(result?.items)) throw new Error("Invalid customers response.");
      this.customers = result.items;
      this.customersLimited = Boolean(result.limited);
      this.customersState = "ready";
    } catch (error) {
      this.customersState = "error";
      this.customersError = error.message || "Could not load customers.";
    }
    this.render();
  }

  showAll(type) {
    this.search.value = "";
    this.mode = type;
    this.render();
  }

  render() {
    const query = this.search.value.trim().toLowerCase();
    const stores = this.getStores();
    const searchStores =
      this.mode === "search" && this.filter.value !== "accounts" && this.filter.value !== "coupons";
    const searchAccounts =
      this.mode === "search" && this.filter.value !== "stores" && this.filter.value !== "coupons";
    const searchCoupons =
      this.mode === "search" && (this.filter.value === "all" || this.filter.value === "coupons");
    const searchCustomers =
      this.mode === "search" && (this.filter.value === "all" || this.filter.value === "customers");
    const showStores = this.mode === "stores" || searchStores;
    const showAccounts = this.mode === "accounts" || searchAccounts;
    const showCoupons = this.mode === "coupons" || searchCoupons;
    const showCustomers = this.mode === "customers" || searchCustomers;
    // Customers only: stores, accounts and coupons don't match "customers".
    const onlyCustomers = this.mode === "search" && this.filter.value === "customers";

    this.storeSection.hidden = !showStores || onlyCustomers;
    this.accountSection.hidden = !showAccounts || onlyCustomers;
    this.couponSection.hidden = !showCoupons;
    this.customerSection.hidden = !showCustomers;
    const showAnnouncements = this.mode === "announcements";
    this.announcementSection.hidden = !showAnnouncements;
    this.message.hidden =
      showStores || showAccounts || showCoupons || showCustomers || showAnnouncements;
    if (this.mode === "none") {
      this.message.textContent =
        "Search for a record or choose All stores, All accounts, Deleted & ended coupons, " +
        "All customers or Sent announcements.";
      return;
    }
    if (showAnnouncements) {
      this.onShowAnnouncements();
      return;
    }

    if (showCustomers) this.renderCustomers(searchCustomers ? query : "");
    if (onlyCustomers) return;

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
    if (showCoupons) {
      const matches = this.getCoupons().filter(
        (coupon) => !searchCoupons || coupon.code.toLowerCase().includes(query)
      );
      this.renderCoupons(matches, Boolean(query));
    }
  }

  // Every customer, or with `query` those whose name, phone (any form) or ID matches.
  renderCustomers(query) {
    this.customerBody.replaceChildren();
    if (this.customersState !== "ready") {
      this.loadCustomers();
      this.customerSummary.textContent = "App customers, blocked ones too, newest first.";
      this.emptyRow(
        this.customerBody,
        7,
        this.customersState === "error" ? this.customersError : "Loading customers..."
      );
      return;
    }
    const digits = phoneDigits(query);
    const matches = this.customers.filter(
      (customer) =>
        !query ||
        customer.name.toLowerCase().includes(query) ||
        customer.id.toLowerCase().includes(query) ||
        (digits.length >= 4 && phoneDigits(customer.phone).includes(digits))
    );
    const blocked = this.customers.filter((customer) => customer.blocked).length;
    this.customerSummary.textContent =
      `${this.customers.length}${this.customersLimited ? " (the newest)" : ""} customers, ` +
      `${blocked} blocked. Newest first.`;
    if (!matches.length) {
      this.emptyRow(
        this.customerBody,
        7,
        query ? "No customers match this search." : "No customers yet."
      );
      return;
    }
    for (const customer of matches) {
      const row = this.customerBody.insertRow();
      const name = row.insertCell();
      name.dir = "auto";
      name.textContent = customer.name || "(no name yet)";
      const phone = row.insertCell();
      phone.dir = "ltr";
      phone.textContent = customer.phone;
      row.insertCell().textContent = when(customer.joinedAt);
      row.insertCell().textContent = when(customer.lastSeenAt);
      row.insertCell().textContent = String(customer.orders);
      const status = row.insertCell();
      if (customer.blocked) {
        status.textContent = "Blocked";
        status.className = "database-customer-blocked";
        status.title =
          `Blocked on ${when(customer.blocked.at)}` +
          (customer.blocked.reason ? `: ${customer.blocked.reason}` : "");
        const reason = document.createElement("small");
        reason.dir = "auto";
        reason.textContent = customer.blocked.reason;
        status.append(reason);
      } else {
        status.textContent = "Active";
      }
      const action = row.insertCell();
      if (customer.blocked) {
        // Unblocked, they show on the Customers page again.
        action.append(
          this.actionButton("Unblock", async () => {
            if (!window.confirm(`Unblock ${customer.phone}? They can sign in again.`)) return;
            await apiRequest(
              `/api/admin/customers/${encodeURIComponent(customer.id)}/unblock`,
              { method: "POST" }
            );
            this.customersState = "idle";
            this.render();
          })
        );
      }
    }
  }

  renderCoupons(coupons, searched) {
    this.couponBody.replaceChildren();
    if (!coupons.length) {
      this.emptyRow(
        this.couponBody,
        6,
        searched ? "No deleted or ended coupons match this search." : "No deleted or ended coupons."
      );
      return;
    }
    for (const coupon of coupons) {
      const row = this.couponBody.insertRow();
      row.insertCell().textContent = coupon.code;
      row.insertCell().textContent = discountText(coupon);
      row.insertCell().textContent = rulesText(coupon);
      row.insertCell().textContent = whoPays[coupon.storeSharePercent] ?? "—";
      row.insertCell().textContent = coupon.deleted ? "Deleted" : "Ended";
      row.insertCell().textContent = usesText(coupon);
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
        actionCell.append(
          this.actionButton("Delete forever", async () => {
            const name = this.confirmStoreName(
              store,
              `Delete "${store.name}" forever, with its accounts, products, photos, orders, ` +
                "settlements and activity log? This can't be undone."
            );
            if (!name) return;
            const result = await this.onDeleteStoreForever(store, name);
            window.alert(
              `"${store.name}" was deleted forever ` +
                `(${result.deletedOrders} orders, ${result.deletedProducts} products).`
            );
          })
        );
      } else {
        // Before a store starts selling: its test orders or products, removed for good.
        actionCell.append(
          this.actionButton("Wipe test orders", async () => {
            const name = this.confirmStoreName(
              store,
              `Remove all orders and settlements of "${store.name}" for good? ` +
                "Order numbers start again at ORD-1001. This can't be undone."
            );
            if (!name) return;
            const result = await this.onWipeTestData(store, name, "orders");
            window.alert(`${result.deletedOrders} orders of "${store.name}" were removed.`);
          }),
          this.actionButton("Wipe test products", async () => {
            const name = this.confirmStoreName(
              store,
              `Remove all products of "${store.name}" and their photos for good, deleted ones ` +
                "too? Orders keep their names. This can't be undone."
            );
            if (!name) return;
            const result = await this.onWipeTestData(store, name, "products");
            window.alert(`${result.deletedProducts} products of "${store.name}" were removed.`);
          })
        );
      }
    }
  }

  // A table button that turns off while its action runs and shows the error if it fails.
  actionButton(label, action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "table-action";
    button.textContent = label;
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await action();
      } catch (error) {
        window.alert(error.message || "Could not do that.");
      } finally {
        button.disabled = false;
      }
    });
    return button;
  }

  // Asks the admin to type the store's name; returns it, or null when cancelled or different.
  confirmStoreName(store, warning) {
    const typed = window.prompt(`${warning}\n\nType the store's name to confirm: ${store.name}`);
    if (typed === null) return null;
    if (typed.trim().toLowerCase() !== store.name.toLowerCase()) {
      window.alert("The name didn't match, so nothing was removed.");
      return null;
    }
    return typed.trim();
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
        actionCell.append(
          button,
          this.actionButton("Delete forever", async () => {
            const confirmed = window.confirm(
              `Delete ${account.email} in ${store.name} forever? It can't be restored. ` +
                "The store's activity log keeps the email."
            );
            if (confirmed) await this.onDeleteAccountForever(store, account);
          })
        );
      }
    }
  }

  emptyRow(body, columns, text) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = columns;
    cell.textContent = text;
  }
}
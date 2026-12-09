import { apiRequest } from "../api.js";

export class CloudStoreService {
  constructor() {
    this.stores = [];
  }

  async load({ background = false } = {}) {
    const stores = await apiRequest("/api/admin/stores", { background });
    if (!Array.isArray(stores)) {
      throw new Error("Invalid stores response");
    }
    this.stores = stores;
  }

  listStores() {
    return this.stores.filter((store) => !store.deletedAt);
  }

  listAllStores() {
    return [...this.stores];
  }
  async createStore(data) {
    const result = await apiRequest("/api/admin/stores", {
      method: "POST",
      body: {
        name: data.name.trim(),
        owner_name: data.ownerName.trim(),
        owner_email: data.ownerEmail.trim(),
        amount_iqd: Number(data.amountIqd),
        delivery_fee_iqd: Number(data.deliveryFeeIqd),
        area: data.area || null
      }
    });
    await this.load();
    const store = this.stores.find((item) => item.id === result.id);
    if (!store) throw new Error("Store was created but could not be loaded.");
    return { ok: true, store };
  }

  // Where in Baghdad the store is (shown in the Mooda app); null: not set.
  async setArea(storeId, area) {
    await apiRequest(`/api/admin/stores/${encodeURIComponent(storeId)}/area`, {
      method: "PUT",
      body: { area: area || null }
    });
    await this.load();
  }

  async deleteStore(storeId) {
    await apiRequest(`/api/admin/stores/${encodeURIComponent(storeId)}`, {
      method: "DELETE"
    });
    await this.load();
  }

  // Only a deleted store; `confirmName` is its name, typed again. Can't be undone.
  async deleteStoreForever(storeId, confirmName) {
    const result = await apiRequest(
      `/api/admin/stores/${encodeURIComponent(storeId)}/delete-forever`,
      { method: "POST", body: { confirmName } }
    );
    await this.load();
    return result;
  }

  // Only a deleted account of a live store. Can't be undone.
  async deleteAccountForever(store, account) {
    await apiRequest(
      `/api/admin/stores/${encodeURIComponent(store.id)}/accounts/${encodeURIComponent(account.email)}/delete-forever`,
      { method: "POST" }
    );
    await this.load();
  }

  // A live store's test "orders" (with settlements) or "products", removed for good.
  async wipeTestData(storeId, confirmName, what) {
    const result = await apiRequest(
      `/api/admin/stores/${encodeURIComponent(storeId)}/wipe-test-data`,
      {
        method: "POST",
        body: { confirmName, orders: what === "orders", products: what === "products" }
      }
    );
    await this.load();
    return result;
  }

  async restoreStore(storeId) {
    await apiRequest(`/api/admin/stores/${encodeURIComponent(storeId)}/restore`, {
      method: "POST"
    });
    await this.load();
    return { ok: true };
  }

  async createAccount(store, data) {
    await apiRequest(`/api/admin/stores/${encodeURIComponent(store.id)}/accounts`, {
      method: "POST",
      body: {
        name: data.name.trim(),
        email: data.email.trim(),
        role: data.role
      }
    });
    return { ok: true };
  }

  async issueTemporaryPassword(store, account) {
    return apiRequest(
      `/api/admin/stores/${encodeURIComponent(store.id)}/accounts/${encodeURIComponent(account.email)}/temporary-password`,
      { method: "POST" }
    );
  }

  async resetTwoFactor(store, account) {
    await apiRequest(
      `/api/admin/stores/${encodeURIComponent(store.id)}/accounts/${encodeURIComponent(account.email)}/two-factor/reset`,
      { method: "POST" }
    );
    return { ok: true };
  }

  async changeRole(store, account, newRole) {
    await apiRequest(
      `/api/admin/stores/${encodeURIComponent(store.id)}/accounts/${encodeURIComponent(account.email)}`,
      {
        method: "PATCH",
        body: { role: newRole }
      }
    );
    return { ok: true };
  }
  async toggleBlocked(store, account) {
    await apiRequest(
      `/api/admin/stores/${encodeURIComponent(store.id)}/accounts/${encodeURIComponent(account.email)}`,
      {
        method: "PATCH",
        body: { blocked: !account.blocked }
      }
    );
    return { ok: true };
  }

  async deleteAccount(store, account) {
    await apiRequest(
      `/api/admin/stores/${encodeURIComponent(store.id)}/accounts/${encodeURIComponent(account.email)}`,
      { method: "DELETE" }
    );
    return { ok: true };
  }

  async restoreAccount(store, account) {
    await apiRequest(
      `/api/admin/stores/${encodeURIComponent(store.id)}/accounts/${encodeURIComponent(account.email)}/restore`,
      { method: "POST" }
    );
    await this.load();
    return { ok: true };
  }

  async setSubscriptionPaid(store, paid) {
    await apiRequest(`/api/admin/stores/${encodeURIComponent(store.id)}/subscription`, {
      method: "PATCH",
      body: { paid }
    });
    await this.load();
  }
}

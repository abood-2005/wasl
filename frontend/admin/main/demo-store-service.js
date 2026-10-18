export class DemoStoreService {
  constructor(stores) {
    this.storageKey = "wasl-admin-demo-stores-v1";
    try {
      const saved = JSON.parse(localStorage.getItem(this.storageKey));
      this.stores = Array.isArray(saved) ? saved : stores;
    } catch {
      this.stores = stores;
    }
  }

  listStores() {
    return this.stores.filter((store) => !store.deletedAt).reverse();
  }

  listAllStores() {
    return [...this.stores].reverse();
  }

  save() {
    try {
      localStorage.setItem(this.storageKey, JSON.stringify(this.stores));
    } catch {
      // The demo still works during this visit if browser storage is unavailable.
    }
  }

  createStore(data) {
    const name = data.name.trim();
    const ownerName = data.ownerName.trim();
    const ownerEmail = data.ownerEmail.trim().toLowerCase();
    const amountIqd = Number(data.amountIqd);

    if (!name || !ownerName || !ownerEmail) {
      return { ok: false, message: "Complete all store and owner fields." };
    }

    if (!Number.isSafeInteger(amountIqd) || amountIqd <= 0) {
      return { ok: false, message: "Enter a whole IQD amount above zero." };
    }

    const nameAlreadyUsed = this.stores.some(
      (store) => !store.deletedAt && store.name.toLowerCase() === name.toLowerCase()
    );

    if (nameAlreadyUsed) {
      return { ok: false, message: "A store with this name already exists." };
    }

    const now = new Date();
    const today = [
      now.getFullYear(),
      String(now.getMonth() + 1).padStart(2, "0"),
      String(now.getDate()).padStart(2, "0")
    ].join("-");

    const store = {
      id: crypto.randomUUID(),
      name,
      owner: ownerName,
      createdAt: today,
      subscription: {
        startedAt: today,
        paidCycleIndex: -1,
        paidAt: null,
        amountIqd
      },
      accounts: [
        {
          name: ownerName,
          email: ownerEmail,
          role: "Owner",
          blocked: false
        }
      ]
    };

    this.stores.push(store);
    this.save();
    return { ok: true, store };
  }

  deleteStore(id) {
    const store = this.stores.find((item) => item.id === id && !item.deletedAt);
    if (!store) return false;
    store.deletedAt = new Date().toISOString();
    this.save();
    return true;
  }
}

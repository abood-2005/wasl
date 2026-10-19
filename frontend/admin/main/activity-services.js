import { apiRequest } from "../api.js";

export class ActivityService {
  constructor() {
    this.events = [];
  }

 async load({ storeId = "all", fromAt = "", toAt = "" } = {}) {
  const params = new URLSearchParams({ limit: "500" });

  if (storeId !== "all") params.set("store_id", storeId);
  if (fromAt) params.set("from_at", fromAt);
  if (toAt) params.set("to_at", toAt);

  const events = await apiRequest(`/api/admin/activity?${params.toString()}`);
  if (!Array.isArray(events)) {
    throw new Error("Invalid activity response.");
  }
  this.events = events;
}

  async deleteSelected(ids, currentPassword) {
    return apiRequest("/api/admin/activity/delete", {
      method: "POST",
      body: {
        ids,
        current_password: currentPassword
      }
    });
  }

  record(store, actor, action, details) {
    const event = {
      storeId: store.id,
      storeName: store.name,
      actor,
      action,
      details,
      at: new Date().toISOString()
    };

    this.events.unshift(event);
    return event;
  }

  list(storeId = "all") {
    if (storeId === "all") {
      return [...this.events];
    }

    return this.events.filter((event) => event.storeId === storeId);
  }
}
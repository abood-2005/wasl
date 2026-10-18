export class ActivityService {
  constructor() {
    this.events = [];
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
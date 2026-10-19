export class ActivityLogView {
  constructor(storeFilter, tableBody, activityService) {
    this.storeFilter = storeFilter;
    this.tableBody = tableBody;
    this.activityService = activityService;

    this.storeFilter.addEventListener("change", () => {
      this.renderRows();
    });
  }

  render(stores) {
    const selectedStore = this.storeFilter.value || "all";
    const storeNames = new Map();

    for (const store of stores) {
      storeNames.set(store.id, store.name);
    }

    for (const event of this.activityService.list()) {
      storeNames.set(event.storeId, event.storeName);
    }

    this.storeFilter.replaceChildren();

    const allOption = document.createElement("option");
    allOption.value = "all";
    allOption.textContent = "All stores";
    this.storeFilter.append(allOption);

    for (const [id, name] of storeNames) {
      const option = document.createElement("option");
      option.value = id;
      option.textContent = name;
      this.storeFilter.append(option);
    }

    this.storeFilter.value = storeNames.has(selectedStore)
      ? selectedStore
      : "all";

    this.renderRows();
  }

  renderRows() {
    const events = this.activityService.list(this.storeFilter.value);
    this.tableBody.replaceChildren();

    if (events.length === 0) {
      const row = this.tableBody.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 5;
      cell.textContent = "No activity matches these filters.";
      return;
    }

    for (const event of events) {
      const row = this.tableBody.insertRow();

      row.insertCell().textContent = new Date(event.at).toLocaleString(
        "en-IQ",
        { timeZone: "Asia/Baghdad" }
      );
      row.insertCell().textContent = event.storeName;
      row.insertCell().textContent = event.actor;
      row.insertCell().textContent = event.action;
      row.insertCell().textContent = event.details;
    }
  }
}
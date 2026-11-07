export class ActivityLogView {
  constructor(storeFilter, tableBody, activityService) {
    this.storeFilter = storeFilter;
    this.tableBody = tableBody;
    this.activityService = activityService;
    this.selectAll = document.querySelector("#activity-select-all");
    this.deleteButton = document.querySelector("#activity-delete-selected");
    this.selected = new Set();

    this.storeFilter.addEventListener("change", () => this.renderRows());

    this.selectAll.addEventListener("change", () => {
      const checkboxes = this.tableBody.querySelectorAll(".activity-row-select:not(:disabled)");

      for (const checkbox of checkboxes) {
        checkbox.checked = this.selectAll.checked;
        const id = Number(checkbox.value);
        if (checkbox.checked) this.selected.add(id);
        else this.selected.delete(id);
      }

      this.updateSelection();
    });
  }

  selectedIds() {
    return [...this.selected];
  }

  updateSelection() {
    const checkboxes = [...this.tableBody.querySelectorAll(".activity-row-select:not(:disabled)")];
    const checked = checkboxes.filter((checkbox) => checkbox.checked).length;

    this.selectAll.disabled = checkboxes.length === 0;
    this.selectAll.checked = checkboxes.length > 0 && checked === checkboxes.length;
    this.selectAll.indeterminate = checked > 0 && checked < checkboxes.length;

    this.deleteButton.disabled = this.selected.size === 0;
    this.deleteButton.textContent = this.selected.size
      ? `Delete selected (${this.selected.size})`
      : "Delete selected";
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

    this.storeFilter.value = storeNames.has(selectedStore) ? selectedStore : "all";

    this.renderRows();
  }

  renderRows() {
    const events = this.activityService.list(this.storeFilter.value);
    // Ticked rows stay ticked when more entries are added below them.
    const shownIds = new Set(events.map((event) => event.id));
    for (const id of this.selected) {
      if (!shownIds.has(id)) this.selected.delete(id);
    }
    this.tableBody.replaceChildren();

    if (events.length === 0) {
      const row = this.tableBody.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 6;
      cell.textContent = "No activity matches these filters.";
      this.updateSelection();
      return;
    }

    for (const event of events) {
      const row = this.tableBody.insertRow();
      const checkbox = document.createElement("input");
      const canDelete = Number.isSafeInteger(event.id);

      checkbox.type = "checkbox";
      checkbox.className = "activity-row-select";
      checkbox.value = String(event.id ?? "");
      checkbox.disabled = !canDelete;
      checkbox.checked = canDelete && this.selected.has(event.id);
      checkbox.setAttribute(
        "aria-label",
        canDelete ? `Select log ${event.id}` : "This log cannot be deleted"
      );

      checkbox.addEventListener("change", () => {
        if (checkbox.checked) this.selected.add(event.id);
        else this.selected.delete(event.id);
        this.updateSelection();
      });

      row.insertCell().append(checkbox);
      row.insertCell().textContent = new Date(event.at).toLocaleString("en-IQ", {
        timeZone: "Asia/Baghdad"
      });
      row.insertCell().textContent = event.storeName;
      row.insertCell().textContent = event.actor;
      row.insertCell().textContent = event.action;
      row.insertCell().textContent = event.details;
    }

    this.updateSelection();
  }
}

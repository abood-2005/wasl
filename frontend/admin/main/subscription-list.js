// Shows each store's subscription. The API works out the status and due date
// (backend/subscriptions.py); this page only displays them.
export function dueText(status) {
  const days = status.daysUntilDue;
  if (days == null) return "—";
  if (status.status === "Paid") return `${days} day${days === 1 ? "" : "s"} left`;
  if (days === 0) return "Due today";
  return `${-days} day${days === -1 ? "" : "s"} overdue`;
}

export class SubscriptionListView {
  constructor(tableBody, onTogglePaid, onShowReceipt, statusFilter, searchInput) {
    this.tableBody = tableBody;
    this.onTogglePaid = onTogglePaid;
    this.onShowReceipt = onShowReceipt;
    this.statusFilter = statusFilter;
    this.searchInput = searchInput;
  }

  render(stores) {
    this.tableBody.replaceChildren();
    const status = this.statusFilter.value;
    const query = this.searchInput.value.trim().toLowerCase();
    const visibleStores = stores.filter(
      (store) =>
        store.subscriptionStatus.status === status &&
        [store.name, store.owner].some((value) => value.toLowerCase().includes(query))
    );

    if (visibleStores.length === 0) {
      const row = this.tableBody.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 8;
      cell.textContent = stores.length
        ? "No subscriptions match this status and search."
        : "No stores yet.";
      return;
    }

    for (const store of visibleStores) {
      const summary = store.subscriptionStatus;

      const row = this.tableBody.insertRow();
      row.insertCell().textContent = store.name;
      row.insertCell().textContent = store.owner;
      row.insertCell().textContent = summary.status;
      row.insertCell().textContent = `${store.subscription.amountIqd.toLocaleString("en-US")} IQD`;
      row.insertCell().textContent = store.subscription.paidAt ?? "—";
      row.insertCell().textContent = summary.dueDate ?? "—";
      row.insertCell().textContent = dueText(summary);

      const actionCell = row.insertCell();

      const statusButton = document.createElement("button");
      statusButton.type = "button";
      statusButton.className = "table-action";
      statusButton.textContent = summary.status === "Paid" ? "Mark not paid" : "Mark paid";
      statusButton.addEventListener("click", () => this.onTogglePaid(store));
      actionCell.append(statusButton);

      if (summary.status === "Paid") {
        const receiptButton = document.createElement("button");
        receiptButton.type = "button";
        receiptButton.className = "table-action";
        receiptButton.textContent = "Receipt";
        receiptButton.addEventListener("click", () => {
          this.onShowReceipt(store);
        });
        actionCell.append(receiptButton);
      }
    }
  }
}

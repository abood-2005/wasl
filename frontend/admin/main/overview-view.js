export class OverviewView {
  constructor(panel) {
    this.stores = panel.querySelector("#overview-stores");
    this.accounts = panel.querySelector("#overview-accounts");
    this.paid = panel.querySelector("#overview-paid");
    this.unpaid = panel.querySelector("#overview-unpaid");
    this.dueSoonBody = panel.querySelector("#overview-due-soon-body");
    this.topStoresBody = panel.querySelector("#overview-top-stores-body");
  }

  render(summary) {
    this.stores.textContent = summary.stores;
    this.accounts.textContent = summary.activeAccounts;
    this.paid.textContent = summary.paidSubscriptions;
    this.unpaid.textContent = summary.unpaidSubscriptions;

    this.renderDueSoon(summary.dueSoon);
    this.renderTopStores(summary.topStoresToday);
  }

  renderDueSoon(dueSoon) {
    this.dueSoonBody.replaceChildren();

    if (dueSoon.length === 0) {
      const cell = this.dueSoonBody.insertRow().insertCell();
      cell.colSpan = 4;
      cell.textContent = "No overdue payments or payments due within the next 7 days.";
      return;
    }

    for (const payment of dueSoon) {
      const row = this.dueSoonBody.insertRow();

      row.insertCell().textContent = payment.storeName;
      row.insertCell().textContent = payment.dueDate;
      row.insertCell().textContent = `${payment.amountIqd.toLocaleString("en-US")} IQD`;

      const days = payment.daysUntilDue;
      row.insertCell().textContent =
        days < 0
          ? `${-days} day${days === -1 ? "" : "s"} overdue`
          : days === 0
            ? "Due today"
            : `In ${days} day${days === 1 ? "" : "s"}`;
    }
  }

  renderTopStores(topStores) {
    this.topStoresBody.replaceChildren();

    if (topStores.length === 0) {
      const cell = this.topStoresBody.insertRow().insertCell();
      cell.colSpan = 2;
      cell.textContent = "No orders placed yet today.";
      return;
    }

    for (const store of topStores) {
      const row = this.topStoresBody.insertRow();
      row.insertCell().textContent = store.storeName;
      row.insertCell().textContent = store.ordersToday;
    }
  }
}
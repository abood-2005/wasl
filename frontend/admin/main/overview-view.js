// The admin Overview page: four counts, subscriptions due or overdue, and the busiest stores
// today (worked out by overview-service.js).

// "2026-12-16" -> "16 Dec", with the year only when it isn't this year.
function dayText(isoDate) {
  const date = new Date(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return isoDate ?? "—";
  const sameYear = date.getUTCFullYear() === new Date().getUTCFullYear();
  return date.toLocaleDateString("en-GB", {
    timeZone: "UTC",
    day: "numeric",
    month: "short",
    ...(sameYear ? {} : { year: "numeric" })
  });
}

function timingText(days) {
  if (days < 0) return `${-days} day${days === -1 ? "" : "s"} overdue`;
  if (days === 0) return "Due today";
  return `In ${days} day${days === 1 ? "" : "s"}`;
}

export class OverviewView {
  constructor(panel) {
    this.stores = panel.querySelector("#overview-stores");
    this.accounts = panel.querySelector("#overview-accounts");
    this.paid = panel.querySelector("#overview-paid");
    this.unpaid = panel.querySelector("#overview-unpaid");
    this.dueSoonBody = panel.querySelector("#overview-due-soon-body");
    this.topStores = panel.querySelector("#overview-top-stores");
  }

  render(summary) {
    this.stores.textContent = summary.stores;
    this.accounts.textContent = summary.activeAccounts;
    this.paid.textContent = summary.paidSubscriptions;
    this.unpaid.textContent = summary.unpaidSubscriptions;
    this.unpaid.classList.toggle("is-owed", summary.unpaidSubscriptions > 0);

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

      const name = row.insertCell();
      name.textContent = payment.storeName;
      name.dir = "auto";
      const due = row.insertCell();
      due.className = "overview-figures";
      due.textContent = dayText(payment.dueDate);
      const amount = row.insertCell();
      amount.className = "overview-figures overview-amount";
      amount.textContent = `${payment.amountIqd.toLocaleString("en-US")} IQD`;

      const days = payment.daysUntilDue;
      const timing = document.createElement("span");
      timing.className =
        days < 0 ? "overview-timing is-overdue" : days === 0 ? "overview-timing is-today" : "overview-timing";
      timing.textContent = timingText(days);
      row.insertCell().append(timing);
    }
  }

  // A ranked list with a thin bar per store, sized against the busiest one.
  renderTopStores(topStores) {
    this.topStores.replaceChildren();

    if (topStores.length === 0) {
      const empty = document.createElement("li");
      empty.className = "overview-ranking-empty";
      empty.textContent = "No orders placed yet today.";
      this.topStores.append(empty);
      return;
    }

    const most = Math.max(...topStores.map((store) => store.ordersToday));
    topStores.forEach((store, index) => {
      const item = document.createElement("li");

      const rank = document.createElement("span");
      rank.className = "overview-rank";
      rank.textContent = String(index + 1);

      const name = document.createElement("span");
      name.className = "overview-store";
      name.dir = "auto";
      name.textContent = store.storeName;

      const track = document.createElement("span");
      track.className = "overview-bar";
      const fill = document.createElement("span");
      fill.style.width = `${Math.max(2, Math.round((store.ordersToday / most) * 100))}%`;
      track.append(fill);

      const count = document.createElement("span");
      count.className = "overview-count";
      count.textContent = store.ordersToday;

      item.append(rank, name, track, count);
      this.topStores.append(item);
    });
  }
}

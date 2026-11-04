export class OverviewService {
  summarize(stores) {
    let activeAccounts = 0;
    let paidSubscriptions = 0;
    const dueSoon = [];
    const topStoresToday = [];

    for (const store of stores) {
      activeAccounts += store.accounts.filter((account) => !account.blocked).length;

      // Worked out by the API (backend/subscriptions.py).
      const subscription = store.subscriptionStatus;

      if (subscription.status === "Paid") {
        paidSubscriptions += 1;
      }

      const daysUntilDue = subscription.daysUntilDue;

      if (Number.isFinite(daysUntilDue) && daysUntilDue <= 7) {
        dueSoon.push({
          storeName: store.name,
          dueDate: subscription.dueDate,
          amountIqd: store.subscription.amountIqd,
          daysUntilDue
        });
      }

      if (store.ordersToday > 0) {
        topStoresToday.push({ storeName: store.name, ordersToday: store.ordersToday });
      }
    }

    dueSoon.sort(
      (a, b) => a.daysUntilDue - b.daysUntilDue || a.storeName.localeCompare(b.storeName)
    );

    topStoresToday.sort(
      (a, b) => b.ordersToday - a.ordersToday || a.storeName.localeCompare(b.storeName)
    );

    return {
      stores: stores.length,
      activeAccounts,
      paidSubscriptions,
      unpaidSubscriptions: stores.length - paidSubscriptions,
      dueSoon,
      topStoresToday: topStoresToday.slice(0, 5)
    };
  }
}

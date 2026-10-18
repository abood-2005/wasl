const MS_PER_DAY = 24 * 60 * 60 * 1000;

export class SubscriptionService {
  dayNumber(dateText) {
    return Date.parse(`${dateText}T00:00:00Z`) / MS_PER_DAY;
  }

  todayNumber() {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Baghdad",
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).formatToParts(new Date());

  const values = Object.fromEntries(
    parts.map(({ type, value }) => [type, value])
  );

  return Date.UTC(
    Number(values.year),
    Number(values.month) - 1,
    Number(values.day)
  ) / MS_PER_DAY;
}

  currentCycle(subscription) {
    const start = this.dayNumber(subscription.startedAt);
    const today = this.todayNumber();

    return Math.max(0, Math.floor((today - start) / 30));
  }

  setPaid(subscription, paid) {
  const cycle = this.currentCycle(subscription);

  if (paid) {
    subscription.paidCycleIndex = cycle;
    subscription.paidAt = new Date(this.todayNumber() * MS_PER_DAY)
      .toISOString()
      .slice(0, 10);
  } else {
    subscription.paidCycleIndex = cycle - 1;
    subscription.paidAt = null;
  }
}

  getSummary(subscription) {
    const start = this.dayNumber(subscription.startedAt);
    const today = this.todayNumber();
    const cycle = this.currentCycle(subscription);
    const paid = subscription.paidCycleIndex === cycle;

    const dueDay = paid
      ? start + (cycle + 1) * 30
      : start + cycle * 30;

    const dueDate = new Date(dueDay * MS_PER_DAY)
      .toISOString()
      .slice(0, 10);

    const difference = Math.abs(dueDay - today);
    const time = paid
      ? `${difference} days left`
      : difference === 0
        ? "Due today"
        : `${difference} days overdue`;

    return {
      status: paid ? "Paid" : "Not paid",
      dueDate,
      time
    };
  }
}
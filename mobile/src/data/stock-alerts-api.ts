import { apiSend } from '@/data/api-client';

// "Notify me" on a sold-out product, colour or size (backend/stock_alerts.py). The phone is
// known by its push token, so it works signed in or not. color and size are '' when not
// chosen: both '' is the whole product, a colour alone is any size of that colour.

export type StockAlert = { productId: string; color: string; size: string };

export async function addStockAlert(token: string, alert: StockAlert): Promise<void> {
  await apiSend('/api/customer/stock-alerts', { method: 'POST', body: { token, ...alert } });
}

export async function removeStockAlert(token: string, alert: StockAlert): Promise<void> {
  await apiSend('/api/customer/stock-alerts/remove', { method: 'POST', body: { token, ...alert } });
}

// What this phone waits for, oldest first.
export async function listStockAlerts(token: string): Promise<StockAlert[]> {
  const answer = await apiSend<{ alerts?: unknown }>('/api/customer/stock-alerts/list', {
    method: 'POST',
    body: { token },
  });
  const alerts = Array.isArray(answer?.alerts) ? answer.alerts : [];
  return alerts.filter(
    (alert): alert is StockAlert =>
      typeof alert?.productId === 'string' && typeof alert.color === 'string' && typeof alert.size === 'string',
  );
}

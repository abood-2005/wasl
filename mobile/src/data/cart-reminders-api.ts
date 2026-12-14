import { apiSend } from '@/data/api-client';

// The smart "still in your cart" reminder (backend/cart_reminders.py): the whole cart after each
// change, so the API can remind with a price drop or how few are left. The phone is known by
// its push token, so it works signed in or not. The phone's own 24-hour reminder
// (notifications/cart-reminders.ts) stays as well.
export type CartPiece = { productId: string; size: string | null; color: string | null };

export async function saveCartForReminders(token: string, items: CartPiece[]): Promise<void> {
  await apiSend('/api/customer/cart-reminders', { method: 'POST', body: { token, items } });
}

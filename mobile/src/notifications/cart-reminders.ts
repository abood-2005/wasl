import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Notifications from 'expo-notifications';

// "You left something in your cart": scheduled on the phone (no server needed) 24 hours after
// a product goes into the cart. Taking the product out, or buying it, cancels its reminder.
// Each product gets one reminder ever: once it has been shown, that product never gets another.
// Products added while a reminder is still waiting join it, so a few products don't send a few
// reminders.
const DELAY_SECONDS = 24 * 60 * 60;
const STORAGE_KEY = 'mooda.cartReminders';

// For each product: the scheduled reminder's id, and when it shows (ms since 1970).
type Reminders = Record<string, { id: string; at: number }>;

function readReminders(text: string | null): Reminders {
  const reminders: Reminders = {};
  try {
    const parsed: unknown = text ? JSON.parse(text) : {};
    if (typeof parsed !== 'object' || parsed === null) return reminders;
    for (const [productId, value] of Object.entries(parsed)) {
      const v = value as Record<string, unknown> | null;
      if (typeof v?.id === 'string' && typeof v.at === 'number') reminders[productId] = { id: v.id, at: v.at };
    }
  } catch {
    // A damaged value is ignored: products may get a reminder again.
  }
  return reminders;
}

async function sync(productIds: string[], text: { title: string; body: string }) {
  const reminders = readReminders(await AsyncStorage.getItem(STORAGE_KEY));
  const inCart = new Set(productIds);
  const now = Date.now();
  const before = JSON.stringify(reminders);

  // Out of the cart before its reminder showed: forget it, so adding it again starts over.
  for (const [productId, reminder] of Object.entries(reminders)) {
    if (!inCart.has(productId) && reminder.at > now) delete reminders[productId];
  }

  for (const productId of inCart) {
    if (reminders[productId]) continue; // waiting, or already shown once
    const waiting = Object.entries(reminders).find(([id, r]) => inCart.has(id) && r.at > now)?.[1];
    if (waiting) {
      reminders[productId] = waiting;
      continue;
    }
    const id = await Notifications.scheduleNotificationAsync({
      content: { title: text.title, body: text.body, data: { url: '/cart' } },
      trigger: { type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL, seconds: DELAY_SECONDS },
    });
    reminders[productId] = { id, at: now + DELAY_SECONDS * 1000 };
  }

  // A waiting reminder that no product in the cart needs any more is cancelled.
  const needed = new Set(Object.values(reminders).map((r) => r.id));
  const cancelled = new Set(Object.values(readReminders(before)).map((r) => r.id).filter((id) => !needed.has(id)));
  for (const id of cancelled) {
    await Notifications.cancelScheduledNotificationAsync(id).catch(() => {});
  }

  if (JSON.stringify(reminders) !== before) {
    await AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(reminders));
  }
}

let queue: Promise<void> = Promise.resolve();

// Called with the products in the cart after every change; one sync runs at a time.
export function syncCartReminders(productIds: string[], text: { title: string; body: string }) {
  queue = queue.then(() => sync(productIds, text)).catch(() => {});
}
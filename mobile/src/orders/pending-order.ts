import AsyncStorage from '@react-native-async-storage/async-storage';

import { randomId } from '@/utils/random-id';

// The order being sent, kept on the phone until the API answers it. If the app closes before
// the answer (the order may already be placed), placing the same cart again sends the same
// request id, and the API gives back the order it already placed instead of making a second
// one (backend/customer_orders.py).
const KEY = 'mooda.pendingOrder';
// After this long, the same cart is a new order.
const KEEP_MS = 24 * 60 * 60 * 1000;

type Pending = { requestId: string; cart: string; at: number };

function readPending(text: string | null): Pending | null {
  if (!text) return null;
  const value: unknown = JSON.parse(text);
  if (typeof value !== 'object' || value === null) return null;
  const { requestId, cart, at } = value as Record<string, unknown>;
  if (typeof requestId !== 'string' || typeof cart !== 'string' || typeof at !== 'number') return null;
  return { requestId, cart, at };
}

// The request id to send this cart with: the kept one if this same cart was sent in the last
// 24 hours without an answer, otherwise a new one (kept before the order is sent). `cart` is the
// order's store and lines as text; `fallback` is used if the phone's storage can't be read.
export async function requestIdFor(cart: string, fallback: string): Promise<string> {
  try {
    const kept = readPending(await AsyncStorage.getItem(KEY));
    if (kept && kept.cart === cart && Date.now() - kept.at < KEEP_MS) return kept.requestId;
    const fresh = randomId();
    await AsyncStorage.setItem(KEY, JSON.stringify({ requestId: fresh, cart, at: Date.now() }));
    return fresh;
  } catch {
    return fallback;
  }
}

// The API answered with the order: the next order is a new one.
export function orderAnswered() {
  AsyncStorage.removeItem(KEY).catch(() => {});
}

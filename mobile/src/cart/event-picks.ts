import AsyncStorage from '@react-native-async-storage/async-storage';

// Products added to the cart from an event's page (event/[id].tsx opens them with its id):
// sent with the order (checkout.tsx) so the admin's event orders count only these. Kept on
// the phone like the cart, for at most KEEP_MS.
const STORAGE_KEY = 'wasl.eventPicks';
const KEEP_MS = 14 * 24 * 60 * 60 * 1000;

type Pick = { eventId: string; at: number };

let picks: Record<string, Pick> = {};

AsyncStorage.getItem(STORAGE_KEY)
  .then((text) => {
    if (!text) return;
    const saved = JSON.parse(text);
    if (saved && typeof saved === 'object') picks = { ...saved, ...picks };
  })
  .catch(() => {});

function save() {
  const now = Date.now();
  for (const [productId, pick] of Object.entries(picks)) {
    if (!pick || typeof pick.at !== 'number' || now - pick.at > KEEP_MS) delete picks[productId];
  }
  AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(picks)).catch(() => {});
}

// Added to the cart from the event's page: the product counts for the event.
export function pickFromEvent(productId: string, eventId: string) {
  picks[productId] = { eventId, at: Date.now() };
  save();
}

// Added again from anywhere else: it no longer counts for an event.
export function pickedElsewhere(productId: string) {
  if (!picks[productId]) return;
  delete picks[productId];
  save();
}

// The event the product was added to the cart from, if any.
export function eventOfPick(productId: string): string | undefined {
  const pick = picks[productId];
  if (!pick || typeof pick.eventId !== 'string' || Date.now() - pick.at > KEEP_MS) return undefined;
  return pick.eventId;
}

import AsyncStorage from '@react-native-async-storage/async-storage';

// Answers the app saw before, kept so a page can show them at once and refresh them in the
// background ("show the last one, then update"). In memory for this run of the app; Home's also
// on the phone, so it shows straight away when the app opens. Orders, the cart, checkout and
// coupons never come from here: they are always asked for fresh.

type Entry = { savedAt: number; data: unknown };

const PREFIX = 'mooda.cache.';
const memory = new Map<string, Entry>();

function fresh(entry: Entry | undefined | null, maxAgeMs: number): entry is Entry {
  return !!entry && Date.now() - entry.savedAt < maxAgeMs;
}

// What was kept under `key` in memory, if not older than maxAgeMs; null otherwise. No waiting,
// so a page can start with it.
export function peekCache<T>(key: string, maxAgeMs: number): T | null {
  const entry = memory.get(key);
  return fresh(entry, maxAgeMs) ? (entry.data as T) : null;
}

// Like peekCache, and also looks on the phone (for what was kept with `onPhone`).
export async function readCache<T>(key: string, maxAgeMs: number): Promise<T | null> {
  const inMemory = peekCache<T>(key, maxAgeMs);
  if (inMemory !== null) return inMemory;
  try {
    const text = await AsyncStorage.getItem(PREFIX + key);
    const entry = text ? (JSON.parse(text) as Entry) : null;
    if (!fresh(entry, maxAgeMs)) return null;
    memory.set(key, entry);
    return entry.data as T;
  } catch {
    // Unreadable (or damaged): as if nothing was kept.
    return null;
  }
}

// Keeps `data` under `key`; with `onPhone`, on the phone too, for the next time the app opens.
export function writeCache(key: string, data: unknown, { onPhone = false } = {}) {
  const entry = { savedAt: Date.now(), data };
  memory.set(key, entry);
  if (onPhone) AsyncStorage.setItem(PREFIX + key, JSON.stringify(entry)).catch(() => {});
}

// Forgets everything kept, in memory and on the phone: when the customer signs out, so the next
// person on this phone doesn't see their "For you".
export function forgetCache() {
  memory.clear();
  AsyncStorage.getAllKeys()
    .then((keys) => AsyncStorage.multiRemove(keys.filter((key) => key.startsWith(PREFIX))))
    .catch(() => {});
}
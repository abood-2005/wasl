import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Application from 'expo-application';
import { Platform } from 'react-native';

import { announcementOfThisVisit } from '@/notifications/announcement-visit';

// What brought this person to Mooda, sent once when they sign up (auth-api.ts) for the
// admin's "Where customers come from" (backend/admin_signups.py):
// - an announcement whose tap opened this app visit;
// - a store's link (backend/store_links.py) that opened the app in the last KEEP_MS;
// - on Android, a store link's Google Play button that the app was installed from (Google
//   Play keeps "store=<id>" for the app).
// Nothing else is kept: no phone or customer details, only the store or announcement.
const STORAGE_KEY = 'wasl.storeLink';
const KEEP_MS = 7 * 24 * 60 * 60 * 1000;

export type CameFrom =
  | { kind: 'storeLink'; storeId: string }
  | { kind: 'announcement'; announcementId: number };

type StoreLink = { storeId: string; at: number };

// The store page opened from a store link (?from=link): the latest one counts.
export function rememberStoreLink(storeId: string) {
  const link: StoreLink = { storeId, at: Date.now() };
  AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(link)).catch(() => {});
}

async function recentStoreLink(): Promise<string | undefined> {
  try {
    const saved = JSON.parse((await AsyncStorage.getItem(STORAGE_KEY)) ?? 'null') as StoreLink | null;
    if (saved && typeof saved.storeId === 'string' && Date.now() - saved.at <= KEEP_MS) return saved.storeId;
  } catch {
    // Nothing usable kept.
  }
  return undefined;
}

// "store=<id>" from Google Play's install referrer; Android only.
async function installedFromStoreLink(): Promise<string | undefined> {
  if (Platform.OS !== 'android') return undefined;
  try {
    const referrer = await Application.getInstallReferrerAsync();
    const storeId = new URLSearchParams(referrer).get('store');
    return storeId && storeId.length <= 64 ? storeId : undefined;
  } catch {
    return undefined;
  }
}

export async function cameFromForSignUp(): Promise<CameFrom | undefined> {
  const announcementId = announcementOfThisVisit();
  if (announcementId !== undefined) return { kind: 'announcement', announcementId };
  const storeId = (await recentStoreLink()) ?? (await installedFromStoreLink());
  return storeId ? { kind: 'storeLink', storeId } : undefined;
}

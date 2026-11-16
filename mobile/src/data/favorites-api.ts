import { apiGet, apiSend } from '@/data/api-client';

// A signed-in customer's Favorites on the Mooda API (backend/customer_favorites.py).
// Every call needs the customer's token.

export type FavoriteLists = { productIds: string[]; storeIds: string[] };
export type FavoriteKind = 'products' | 'stores';

function onlyStrings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function readLists(answer: unknown): FavoriteLists {
  const lists = answer as Partial<FavoriteLists> | null;
  return { productIds: onlyStrings(lists?.productIds), storeIds: onlyStrings(lists?.storeIds) };
}

export async function fetchFavorites(token: string): Promise<FavoriteLists> {
  return readLists(await apiGet<FavoriteLists>('/api/customer/favorites', {}, token));
}

// Saves (on = true) or removes one product or store.
export async function setFavorite(token: string, kind: FavoriteKind, id: string, on: boolean) {
  await apiSend(`/api/customer/favorites/${kind}/${encodeURIComponent(id)}`, {
    method: on ? 'PUT' : 'DELETE',
    token,
  });
}

// Adds what was saved on the phone while signed out; answers the account's whole lists.
export async function mergeFavorites(token: string, lists: FavoriteLists): Promise<FavoriteLists> {
  return readLists(await apiSend<FavoriteLists>('/api/customer/favorites/merge', { method: 'POST', body: lists, token }));
}

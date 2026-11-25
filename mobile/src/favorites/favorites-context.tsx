import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useRef, useState, type PropsWithChildren } from 'react';

import { useAuth } from '@/auth/auth-context';
import { posthog } from '@/config/posthog';
import { fetchFavorites, mergeFavorites, setFavorite, type FavoriteKind } from '@/data/favorites-api';
import { tapFeedback } from '@/utils/haptics';

type Saved = {
  productIds: string[];
  storeIds: string[];
};

type Favorites = Saved & {
  isFavoriteProduct: (id: string) => boolean;
  isFavoriteStore: (id: string) => boolean;
  toggleProduct: (id: string) => void;
  toggleStore: (id: string) => void;
  // Removes saved products or stores that no longer exist (their store deleted them).
  forgetProducts: (ids: string[]) => void;
  forgetStores: (ids: string[]) => void;
  // False until the saved lists have been read from the phone.
  loaded: boolean;
};

// The lists kept on the phone, and whether they are the signed-in account's (a copy of the
// server's) or a guest's. Signing out always empties an account's copy.
type Kept = Saved & { account: boolean };

const STORAGE_KEY = 'wasl.favorites';
const EMPTY: Kept = { productIds: [], storeIds: [], account: false };

const FavoritesContext = createContext<Favorites | null>(null);

function toggle(list: string[], id: string) {
  return list.includes(id) ? list.filter((item) => item !== id) : [...list, id];
}

function onlyStrings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

// The saved lists from the phone, or null when the value is damaged. Lists saved before
// accounts kept them were a guest's.
function readKept(text: string): Kept | null {
  try {
    const parsed = JSON.parse(text);
    return {
      productIds: onlyStrings(parsed?.productIds),
      storeIds: onlyStrings(parsed?.storeIds),
      account: parsed?.account === true,
    };
  } catch {
    return null;
  }
}

// Signed out, Favorites are kept on the phone. Signing in adds them to the account, and from
// then on the server keeps them (backend/customer_favorites.py), so they follow the customer
// to another phone. Signing out empties them here; they stay in the account.
export function FavoritesProvider({ children }: PropsWithChildren) {
  const { customer, ready } = useAuth();
  const [kept, setKept] = useState<Kept>(EMPTY);
  const [loaded, setLoaded] = useState(false);
  // The lists as last drawn, for the steps below that run outside drawing.
  const keptNow = useRef(kept);
  useEffect(() => {
    keptNow.current = kept;
  }, [kept]);

  useEffect(() => {
    AsyncStorage.getItem(STORAGE_KEY)
      .then((text) => {
        // A damaged value is ignored, and the lists start empty.
        const found = text ? readKept(text) : null;
        if (found) setKept(found);
      })
      .finally(() => setLoaded(true));
  }, []);

  // Save after every change, but not before the saved lists were read.
  useEffect(() => {
    if (loaded) {
      AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(kept));
    }
  }, [kept, loaded]);

  // Whenever who is signed in is known or changes: take the account's lists from the server.
  const token = customer?.token ?? null;
  useEffect(() => {
    if (!loaded || !ready) return;
    const now = keptNow.current;
    if (!token) {
      // Signed out: the lists were the account's, so they leave the phone.
      if (now.account) setKept(EMPTY);
      return;
    }
    let current = true;
    // A guest's lists are added to the account; a copy of the account's is refreshed.
    const answer = now.account
      ? fetchFavorites(token)
      : mergeFavorites(token, { productIds: now.productIds, storeIds: now.storeIds });
    answer
      .then((lists) => {
        if (current) setKept({ ...lists, account: true });
      })
      // Offline, for example: the copy on the phone stays until the next time.
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [loaded, ready, token]);

  // Changes the list here at once; signed in, also on the server, and back if that fails.
  function change(kind: FavoriteKind, id: string) {
    tapFeedback();
    const field = kind === 'products' ? 'productIds' : 'storeIds';
    const on = !keptNow.current[field].includes(id);
    posthog?.capture('favorite_updated', {
      favorite_type: kind === 'products' ? 'product' : 'store',
      action: on ? 'saved' : 'removed',
      favorite_id: id,
    });
    setKept((current) => ({ ...current, [field]: toggle(current[field], id) }));
    if (!token || !keptNow.current.account) return;
    setFavorite(token, kind, id, on).catch(() => {
      setKept((current) =>
        current[field].includes(id) === on ? { ...current, [field]: toggle(current[field], id) } : current,
      );
    });
  }

  const value: Favorites = {
    productIds: kept.productIds,
    storeIds: kept.storeIds,
    loaded,
    isFavoriteProduct: (id) => kept.productIds.includes(id),
    isFavoriteStore: (id) => kept.storeIds.includes(id),
    // Every ♡ in the app comes through here, so each one gives a light tap.
    toggleProduct: (id) => change('products', id),
    toggleStore: (id) => change('stores', id),
    // The server already leaves out what no longer exists, so only the phone's copy changes.
    forgetProducts: (ids) => {
      setKept((current) => ({ ...current, productIds: current.productIds.filter((id) => !ids.includes(id)) }));
    },
    forgetStores: (ids) => {
      setKept((current) => ({ ...current, storeIds: current.storeIds.filter((id) => !ids.includes(id)) }));
    },
  };

  return <FavoritesContext.Provider value={value}>{children}</FavoritesContext.Provider>;
}

export function useFavorites() {
  const favorites = useContext(FavoritesContext);
  if (!favorites) {
    throw new Error('useFavorites must be used inside FavoritesProvider');
  }
  return favorites;
}

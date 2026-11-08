import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useState, type PropsWithChildren } from 'react';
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

const STORAGE_KEY = 'wasl.favorites';
const EMPTY: Saved = { productIds: [], storeIds: [] };

const FavoritesContext = createContext<Favorites | null>(null);

function toggle(list: string[], id: string) {
  return list.includes(id) ? list.filter((item) => item !== id) : [...list, id];
}

function onlyStrings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

// The saved lists from the phone, or null when the value is damaged.
function readSaved(text: string): Saved | null {
  try {
    const parsed = JSON.parse(text);
    return { productIds: onlyStrings(parsed?.productIds), storeIds: onlyStrings(parsed?.storeIds) };
  } catch {
    return null;
  }
}

// Saved on the phone for now; once customers can sign in, the backend keeps them.
export function FavoritesProvider({ children }: PropsWithChildren) {
  const [saved, setSaved] = useState<Saved>(EMPTY);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    AsyncStorage.getItem(STORAGE_KEY)
      .then((text) => {
        // A damaged value is ignored, and the lists start empty.
        const found = text ? readSaved(text) : null;
        if (found) setSaved(found);
      })
      .finally(() => setLoaded(true));
  }, []);

  // Save after every change, but not before the saved lists were read.
  useEffect(() => {
    if (loaded) {
      AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
    }
  }, [saved, loaded]);

  const value: Favorites = {
    ...saved,
    loaded,
    isFavoriteProduct: (id) => saved.productIds.includes(id),
    isFavoriteStore: (id) => saved.storeIds.includes(id),
    // Every ♡ in the app comes through here, so each one gives a light tap.
    toggleProduct: (id) => {
      tapFeedback();
      setSaved((current) => ({ ...current, productIds: toggle(current.productIds, id) }));
    },
    toggleStore: (id) => {
      tapFeedback();
      setSaved((current) => ({ ...current, storeIds: toggle(current.storeIds, id) }));
    },
    forgetProducts: (ids) => {
      setSaved((current) => ({ ...current, productIds: current.productIds.filter((id) => !ids.includes(id)) }));
    },
    forgetStores: (ids) => {
      setSaved((current) => ({ ...current, storeIds: current.storeIds.filter((id) => !ids.includes(id)) }));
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
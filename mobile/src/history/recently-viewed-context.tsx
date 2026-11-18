import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useRef, useState, type PropsWithChildren } from 'react';

import { useAuth } from '@/auth/auth-context';

type RecentlyViewed = {
  // Newest first.
  viewedIds: string[];
  addViewed: (productId: string) => void;
  // False until the saved list has been read from the phone.
  loaded: boolean;
};

const STORAGE_KEY = 'wasl.recentlyViewed';
const MAX_ITEMS = 20;

const RecentlyViewedContext = createContext<RecentlyViewed | null>(null);

// The products opened lately, kept on the phone. A guest's list stays when they sign in; signing
// out or deleting the account empties it, so the next person on this phone doesn't see it.
export function RecentlyViewedProvider({ children }: PropsWithChildren) {
  const [viewedIds, setViewedIds] = useState<string[]>([]);
  const [loaded, setLoaded] = useState(false);
  const { customer } = useAuth();
  const signedIn = customer !== null;

  useEffect(() => {
    AsyncStorage.getItem(STORAGE_KEY)
      .then((text) => {
        if (!text) return;
        try {
          const parsed = JSON.parse(text);
          if (Array.isArray(parsed)) {
            setViewedIds(parsed.filter((id): id is string => typeof id === 'string').slice(0, MAX_ITEMS));
          }
        } catch {
          // A damaged value is ignored, and the list starts empty.
        }
      })
      .finally(() => setLoaded(true));
  }, []);

  const wasSignedIn = useRef(signedIn);
  useEffect(() => {
    if (wasSignedIn.current && !signedIn) setViewedIds([]);
    wasSignedIn.current = signedIn;
  }, [signedIn]);

  // Save after every change, but not before the saved list was read.
  useEffect(() => {
    if (loaded) {
      AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(viewedIds));
    }
  }, [viewedIds, loaded]);

  // Stays the same function between renders, so screens can call it from an effect.
  const addViewed = useCallback((productId: string) => {
    setViewedIds((current) =>
      current[0] === productId ? current : [productId, ...current.filter((id) => id !== productId)].slice(0, MAX_ITEMS),
    );
  }, []);

  return <RecentlyViewedContext.Provider value={{ viewedIds, addViewed, loaded }}>{children}</RecentlyViewedContext.Provider>;
}

export function useRecentlyViewed() {
  const recentlyViewed = useContext(RecentlyViewedContext);
  if (!recentlyViewed) {
    throw new Error('useRecentlyViewed must be used inside RecentlyViewedProvider');
  }
  return recentlyViewed;
}
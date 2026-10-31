import AsyncStorage from '@react-native-async-storage/async-storage';
import { useEffect, useState, type Dispatch, type SetStateAction } from 'react';

import { holdOpening } from '@/utils/opening-gate';

// State that is kept on the phone: read once when the app opens, then saved after every change.
// `read` checks what was saved and returns null for anything it doesn't accept,
// so a damaged or old value is ignored and `initial` is used instead.
export function useStoredState<T>(
  key: string,
  initial: T,
  read: (saved: unknown) => T | null,
): [T, Dispatch<SetStateAction<T>>] {
  const [value, setValue] = useState<T>(initial);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    // The opening screen stays until this has been read.
    const release = holdOpening();
    AsyncStorage.getItem(key)
      .then((text) => {
        if (!text) return;
        try {
          const saved = read(JSON.parse(text));
          if (saved !== null) setValue(saved);
        } catch {
          // Not valid JSON: keep `initial`.
        }
      })
      .finally(() => {
        setLoaded(true);
        release();
      });
  }, [key, read]);

  // Save after every change, but not before the saved value was read.
  useEffect(() => {
    if (loaded) {
      AsyncStorage.setItem(key, JSON.stringify(value));
    }
  }, [key, value, loaded]);

  return [value, setValue];
}
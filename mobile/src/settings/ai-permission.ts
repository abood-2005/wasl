import AsyncStorage from '@react-native-async-storage/async-storage';
import { useCallback, useEffect, useState } from 'react';

// The customer's permission to send what they write to Anthropic and the photos they search with
// to Voyage AI. Asked before the first message or photo (the App Store requires it), kept on this
// phone per customer, and turned off again in Profile. The key starts like the conversations'
// (app/assistant.tsx), so signing out forgets it too (auth/auth-context.tsx).

const listeners = new Set<(phone: string, allowed: boolean) => void>();

function storageKey(phone: string) {
  return `mooda.assistant.permission.${phone}`;
}

// `allowed`: null until the phone's saved answer was read (and while signed out).
export function useAiPermission(phone: string | undefined) {
  const [answer, setAnswer] = useState<{ phone: string; allowed: boolean } | null>(null);

  useEffect(() => {
    if (!phone) return;
    let current = true;
    let changed = false;
    const listener = (changedPhone: string, allowed: boolean) => {
      if (changedPhone !== phone) return;
      changed = true;
      setAnswer({ phone, allowed });
    };
    listeners.add(listener);
    AsyncStorage.getItem(storageKey(phone))
      .catch(() => null)
      .then((saved) => {
        // A choice made while this was read is newer.
        if (current && !changed) setAnswer({ phone, allowed: saved === 'yes' });
      });
    return () => {
      current = false;
      listeners.delete(listener);
    };
  }, [phone]);

  const setAllowed = useCallback(
    (allowed: boolean) => {
      if (!phone) return;
      listeners.forEach((listener) => listener(phone, allowed));
      const saved = allowed
        ? AsyncStorage.setItem(storageKey(phone), 'yes')
        : AsyncStorage.removeItem(storageKey(phone));
      saved.catch(() => {});
    },
    [phone],
  );

  return { allowed: answer && answer.phone === phone ? answer.allowed : null, setAllowed };
}

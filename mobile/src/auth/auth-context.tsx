import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';
import { createContext, useContext, useEffect, useState, type PropsWithChildren } from 'react';

import { deleteAccount, endSession, fetchMe, saveName, type Customer } from '@/data/auth-api';
import { forgetCache } from '@/data/cache';
import { thisPhonesPushToken } from '@/notifications/push-token';
import { holdOpening } from '@/utils/opening-gate';
import { posthog } from '@/config/posthog';

type Session = Customer & {
  // Sent with the customer's requests ("Authorization: Bearer …").
  token: string;
};

// Sessions saved by older app versions did not contain the server customer id. They remain valid
// and receive the id from /api/customer/me before PostHog identifies them.
type SavedSession = Omit<Session, 'id'> & { id?: string };

type Auth = {
  // null while nobody is signed in on this phone.
  customer: SavedSession | null;
  // False until the sign-in saved on the phone has been read when the app opens.
  ready: boolean;
  signIn: (session: Session) => void;
  signOut: () => void;
  // Changes the name stores see on orders. Rejects when the API couldn't save it.
  updateName: (name: string) => Promise<void>;
  // Deletes the account on the server, then signs out. Rejects when the API couldn't.
  deleteMyAccount: () => Promise<void>;
};

const AuthContext = createContext<Auth | null>(null);

// In the phone's secure storage (the iPhone Keychain, Android's Keystore), because the token signs in.
const SESSION_KEY = 'mooda.session';
// Where the sample sign-in used to keep it; removed when the app opens.
const OLD_SESSION_KEY = 'wasl.session';

function readSession(saved: unknown): SavedSession | null {
  if (typeof saved !== 'object' || saved === null) return null;
  const s = saved as Record<string, unknown>;
  return typeof s.phone === 'string' && typeof s.name === 'string' && typeof s.token === 'string'
    ? { phone: s.phone, name: s.name, token: s.token, ...(typeof s.id === 'string' ? { id: s.id } : {}) }
    : null;
}

function identifyCustomer(session: SavedSession) {
  if (!session.id) return;
  posthog?.identify(session.id, {
    $set: {
      name: session.name,
      phone: session.phone,
    },
  });
}

// The assistant's conversations on this phone (app/assistant.tsx keeps them as
// mooda.assistant.<phone>).
const ASSISTANT_PREFIX = 'mooda.assistant.';

function forgetAssistantChats() {
  AsyncStorage.getAllKeys()
    .then((keys) => AsyncStorage.multiRemove(keys.filter((key) => key.startsWith(ASSISTANT_PREFIX))))
    .catch(() => {});
}

// Saves the sign-in on the phone, or removes it (null). Signing out also forgets the pages kept
// for showing at once (data/cache.ts) and the assistant conversations, so the next person on
// this phone doesn't see their Home or what they asked.
function saveSession(session: SavedSession | null) {
  if (!session) {
    forgetCache();
    forgetAssistantChats();
  }
  const saving = session
    ? SecureStore.setItemAsync(SESSION_KEY, JSON.stringify(session))
    : SecureStore.deleteItemAsync(SESSION_KEY);
  saving.catch(() => {});
}

// The signed-in customer stays saved on the phone, so they stay signed in until they sign out.
export function AuthProvider({ children }: PropsWithChildren) {
  const [customer, setCustomer] = useState<SavedSession | null>(null);
  const [ready, setReady] = useState(false);

  function keep(session: SavedSession | null) {
    setCustomer(session);
    saveSession(session);
  }

  // Read the saved sign-in when the app opens (the opening screen waits for it), then ask the
  // API whether it still works: signed out elsewhere or deleted ends it here; a new name is kept.
  useEffect(() => {
    const release = holdOpening();
    AsyncStorage.removeItem(OLD_SESSION_KEY).catch(() => {});
    SecureStore.getItemAsync(SESSION_KEY)
      .then((text) => {
        const saved = text ? readSession(JSON.parse(text)) : null;
        if (!saved) {
          // Nobody signed in: conversations left from before (an older app) go too.
          forgetAssistantChats();
          return;
        }
        setCustomer(saved);
        fetchMe(saved.token)
          .then((me) => {
            if (me === null) {
              posthog?.reset();
              keep(null);
              return;
            }
            const now = { ...saved, ...me };
            setCustomer(now);
            saveSession(now);
            // Existing sessions from before the customer id was stored are identified once it arrives.
            if (!saved.id) identifyCustomer(now);
          })
          // No answer (offline, for example): stay signed in.
          .catch(() => {});
      })
      .catch(() => {})
      .finally(() => {
        setReady(true);
        release();
      });
  }, []);

  const value: Auth = {
    customer,
    ready,
    signIn: (session) => {
      identifyCustomer(session);
      keep(session);
    },
    signOut: () => {
      const token = customer?.token;
      posthog?.reset();
      keep(null);
      // Ends the sign-in on the server too; signed out here even when that fails.
      if (token) endSession(token, thisPhonesPushToken()).catch(() => {});
    },
    updateName: async (name) => {
      if (!customer) return;
      const updated = await saveName(customer.token, name);
      keep({ ...customer, ...updated });
    },
    deleteMyAccount: async () => {
      if (!customer) return;
      await deleteAccount(customer.token);
      posthog?.reset();
      keep(null);
    },
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const auth = useContext(AuthContext);
  if (!auth) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return auth;
}
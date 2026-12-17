import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';
import { createContext, useContext, useEffect, useRef, useState, type PropsWithChildren } from 'react';
import { Alert, AppState } from 'react-native';

import { forgetCustomer, identifyCustomer } from '@/analytics/analytics';
import { whenSignInEnds } from '@/data/api-client';
import { deleteAccount, endSession, fetchMe, saveName, type Customer } from '@/data/auth-api';
import { forgetCache } from '@/data/cache';
import { thisPhonesPushToken } from '@/notifications/push-token';
import { useSettings } from '@/settings/settings-context';
import { holdOpening } from '@/utils/opening-gate';

type Session = Customer & {
  // Sent with the customer's requests ("Authorization: Bearer …").
  token: string;
};

type Auth = {
  // null while nobody is signed in on this phone.
  customer: Session | null;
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

// Coming back to the app after this long checks the sign-in again.
const RECHECK_MS = 60 * 60 * 1000;

// In the phone's secure storage (the iPhone Keychain, Android's Keystore), because the token signs in.
const SESSION_KEY = 'mooda.session';
// Where the sample sign-in used to keep it; removed when the app opens.
const OLD_SESSION_KEY = 'wasl.session';

function readSession(saved: unknown): Session | null {
  if (typeof saved !== 'object' || saved === null) return null;
  const s = saved as Record<string, unknown>;
  return typeof s.phone === 'string' && typeof s.name === 'string' && typeof s.token === 'string'
    ? // Sign-ins saved before the id was kept get it from the API when the app opens.
      { id: typeof s.id === 'string' ? s.id : '', phone: s.phone, name: s.name, token: s.token }
    : null;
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
function saveSession(session: Session | null) {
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
  const [customer, setCustomer] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const { t } = useSettings();
  // The signed-in customer and the words as of now, for the listeners below (set up once).
  const current = useRef<Session | null>(null);
  const words = useRef(t);
  useEffect(() => {
    current.current = customer;
  }, [customer]);
  useEffect(() => {
    words.current = t;
  }, [t]);
  // When the sign-in was last checked with the API.
  const lastCheck = useRef(0);

  // The API said this token's sign-in no longer works (blocked, deleted, signed out on every
  // phone, or unused for 90 days): sign out here too and say so, instead of leaving the
  // customer with "check your internet" errors. A late answer for an older sign-in changes
  // nothing. Uses only refs and setters, so the copy the listeners keep stays right.
  function ended(token: string) {
    if (current.current?.token !== token) return;
    current.current = null;
    forgetCustomer();
    setCustomer(null);
    saveSession(null);
    Alert.alert(words.current('signInEndedTitle'), words.current('signInEnded'));
  }

  useEffect(() => {
    whenSignInEnds(ended);
    return () => whenSignInEnds(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Back in the app after a while (it may have sat in the background for days): check the
  // sign-in again, as when it opens. No answer (offline): stay signed in.
  useEffect(() => {
    const listener = AppState.addEventListener('change', (state) => {
      const saved = current.current;
      if (state !== 'active' || !saved || Date.now() - lastCheck.current < RECHECK_MS) return;
      lastCheck.current = Date.now();
      fetchMe(saved.token)
        .then((me) => {
          if (me === null) ended(saved.token);
        })
        .catch(() => {});
    });
    return () => listener.remove();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function keep(session: Session | null) {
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
        identifyCustomer(saved.id);
        lastCheck.current = Date.now();
        fetchMe(saved.token)
          .then((me) => {
            if (me === null) {
              forgetCustomer();
              setCustomer(null);
              saveSession(null);
              return;
            }
            const name = me.name || saved.name;
            if (name === saved.name && me.id === saved.id) return;
            const now = { ...saved, id: me.id, name };
            setCustomer(now);
            saveSession(now);
            if (!saved.id) identifyCustomer(me.id);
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
      identifyCustomer(session.id);
      keep(session);
    },
    signOut: () => {
      const token = customer?.token;
      forgetCustomer();
      keep(null);
      // Ends the sign-in on the server too; signed out here even when that fails.
      if (token) endSession(token, thisPhonesPushToken()).catch(() => {});
    },
    updateName: async (name) => {
      if (!customer) return;
      await saveName(customer.token, name);
      keep({ ...customer, name });
    },
    deleteMyAccount: async () => {
      if (!customer) return;
      await deleteAccount(customer.token);
      forgetCustomer();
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
import { createContext, useContext, type PropsWithChildren } from 'react';

import type { Customer } from '@/data/auth-api';
import { useStoredState } from '@/utils/use-stored-state';

type Session = Customer & {
  // Sent with every request once the backend is connected.
  token: string;
};

type Auth = {
  // null while nobody is signed in on this phone.
  customer: Session | null;
  signIn: (session: Session) => void;
  signOut: () => void;
  // Changes the name stores see on orders. With the backend, the API saves it too.
  updateName: (name: string) => void;
};

const AuthContext = createContext<Auth | null>(null);

function readSession(saved: unknown): Session | null {
  if (typeof saved !== 'object' || saved === null) return null;
  const s = saved as Record<string, unknown>;
  return typeof s.phone === 'string' && typeof s.name === 'string' && typeof s.token === 'string'
    ? { phone: s.phone, name: s.name, token: s.token }
    : null;
}

// The signed-in customer stays saved on the phone, so they stay signed in until they sign out.
export function AuthProvider({ children }: PropsWithChildren) {
  const [customer, setCustomer] = useStoredState<Session | null>('wasl.session', null, readSession);

  function updateName(name: string) {
    setCustomer((current) => (current ? { ...current, name } : current));
  }

  return (
    <AuthContext.Provider value={{ customer, signIn: setCustomer, signOut: () => setCustomer(null), updateName }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const auth = useContext(AuthContext);
  if (!auth) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return auth;
}
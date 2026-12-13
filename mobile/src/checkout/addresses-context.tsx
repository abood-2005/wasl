import { createContext, useContext, useEffect, useRef, type PropsWithChildren } from 'react';

import { useAuth } from '@/auth/auth-context';
import { useStoredState } from '@/utils/use-stored-state';

// A point on the map.
export type Coords = { latitude: number; longitude: number };

// Either pinned on the map (`location`, with `street` holding optional extra details),
// or typed in (`governorateId`, `regionId`, `street` and `landmark`).
export type Address = {
  id: string;
  governorateId?: string;
  regionId?: string;
  // Street, alley and house number; for a pinned address, the optional extra details.
  street: string;
  landmark: string;
  // The door's pin on the map; the driver can open it in a maps app.
  location?: Coords;
  // The area's name around the pin, such as "Karrada, Baghdad".
  placeName?: string;
  // The customer's name for it: 'home', 'work', or their own words ("Mum's house"). Kept on
  // the phone only: orders never send it to the store.
  label?: string;
};

export type NewAddress = Omit<Address, 'id'>;

type Addresses = {
  addresses: Address[];
  // Saves the address (or finds the same one saved before) and returns it.
  addAddress: (address: NewAddress) => Address;
  // Changes a saved address. Orders already placed keep the address they were sent to.
  updateAddress: (id: string, address: NewAddress) => void;
  removeAddress: (id: string) => void;
};

const AddressesContext = createContext<Addresses | null>(null);

function isAddress(value: unknown): value is Address {
  if (typeof value !== 'object' || value === null) return false;
  const a = value as Record<string, unknown>;
  if (!['id', 'street', 'landmark'].every((field) => typeof a[field] === 'string')) return false;
  if (
    !['governorateId', 'regionId', 'placeName', 'label'].every(
      (field) => a[field] === undefined || typeof a[field] === 'string',
    )
  ) {
    return false;
  }
  if (a.location !== undefined) return isCoords(a.location);
  // Without a pin, the governorate and region are needed.
  return typeof a.governorateId === 'string' && typeof a.regionId === 'string';
}

function isCoords(value: unknown): value is Coords {
  if (typeof value !== 'object' || value === null) return false;
  const c = value as Record<string, unknown>;
  return typeof c.latitude === 'number' && typeof c.longitude === 'number';
}

function readAddresses(saved: unknown): Address[] | null {
  return Array.isArray(saved) ? saved.filter(isAddress) : null;
}

function sameAddress(a: NewAddress, b: NewAddress) {
  return (
    a.governorateId === b.governorateId &&
    a.regionId === b.regionId &&
    a.street === b.street &&
    a.landmark === b.landmark &&
    a.location?.latitude === b.location?.latitude &&
    a.location?.longitude === b.location?.longitude
  );
}

// The customer's saved addresses, kept on the phone for now; the backend keeps them once sign-in is built.
export function AddressesProvider({ children }: PropsWithChildren) {
  const [addresses, setAddresses] = useStoredState<Address[]>('wasl.addresses', [], readAddresses);
  const { customer } = useAuth();
  const signedIn = customer !== null;

  // Signing out or deleting the account removes the saved addresses from this phone for good,
  // so the next person who uses it can't see them.
  const wasSignedIn = useRef(signedIn);
  useEffect(() => {
    if (wasSignedIn.current && !signedIn) setAddresses([]);
    wasSignedIn.current = signedIn;
  }, [signedIn, setAddresses]);

  function addAddress(address: NewAddress): Address {
    const existing = addresses.find((saved) => sameAddress(saved, address));
    if (existing) {
      // The same place saved again with a name: the saved one takes the name.
      if (address.label && address.label !== existing.label) {
        const named = { ...existing, label: address.label };
        setAddresses((current) => current.map((saved) => (saved.id === existing.id ? named : saved)));
        return named;
      }
      return existing;
    }
    const added = { ...address, id: Date.now().toString(36) };
    // Newest first, so it is chosen first next time.
    setAddresses((current) => [added, ...current]);
    return added;
  }

  function updateAddress(id: string, address: NewAddress) {
    setAddresses((current) => current.map((saved) => (saved.id === id ? { ...address, id } : saved)));
  }

  function removeAddress(id: string) {
    setAddresses((current) => current.filter((address) => address.id !== id));
  }

  return (
    <AddressesContext.Provider value={{ addresses, addAddress, updateAddress, removeAddress }}>
      {children}
    </AddressesContext.Provider>
  );
}

export function useAddresses() {
  const addresses = useContext(AddressesContext);
  if (!addresses) {
    throw new Error('useAddresses must be used inside AddressesProvider');
  }
  return addresses;
}
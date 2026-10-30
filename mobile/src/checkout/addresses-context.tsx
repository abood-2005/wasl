import { createContext, useContext, type PropsWithChildren } from 'react';

import { useStoredState } from '@/utils/use-stored-state';

export type Address = {
  id: string;
  governorateId: string;
  regionId: string;
  // Street, alley and house number.
  street: string;
  landmark: string;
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
  return ['id', 'governorateId', 'regionId', 'street', 'landmark'].every((field) => typeof a[field] === 'string');
}

function readAddresses(saved: unknown): Address[] | null {
  return Array.isArray(saved) ? saved.filter(isAddress) : null;
}

function sameAddress(a: NewAddress, b: NewAddress) {
  return (
    a.governorateId === b.governorateId &&
    a.regionId === b.regionId &&
    a.street === b.street &&
    a.landmark === b.landmark
  );
}

// The customer's saved addresses, kept on the phone for now; the backend keeps them once sign-in is built.
export function AddressesProvider({ children }: PropsWithChildren) {
  const [addresses, setAddresses] = useStoredState<Address[]>('wasl.addresses', [], readAddresses);

  function addAddress(address: NewAddress): Address {
    const existing = addresses.find((saved) => sameAddress(saved, address));
    if (existing) return existing;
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
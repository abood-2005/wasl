import { createContext, useContext, type PropsWithChildren } from 'react';

import type { NewAddress } from '@/checkout/addresses-context';
import type { Size } from '@/data/types';
import { useStoredState } from '@/utils/use-stored-state';

// What the customer bought, copied at the moment of ordering, so later price changes don't alter it.
export type OrderLine = {
  productId: string;
  name: string;
  photo: string;
  size: Size | null;
  quantity: number;
  price: number;
};

export type OrderStatus = 'pending' | 'confirmed' | 'onTheWay' | 'delivered' | 'cancelled';

export type Order = {
  // ORD-1001, ORD-1002, … counted per store, like the seller site.
  reference: string;
  storeId: string;
  storeName: string;
  lines: OrderLine[];
  subtotal: number;
  deliveryFee: number;
  total: number;
  address: NewAddress;
  // ISO date and time of the last address change, if the customer changed it.
  addressChangedAt?: string;
  status: OrderStatus;
  // ISO date and time.
  createdAt: string;
};

export type NewOrder = Omit<Order, 'reference' | 'status' | 'createdAt' | 'addressChangedAt'>;

type Orders = {
  // Newest first.
  orders: Order[];
  placeOrder: (order: NewOrder) => Order;
  // Returns false when the order is already on its way (or done), so the address can't change.
  changeAddress: (key: string, address: NewAddress) => boolean;
};

const OrdersContext = createContext<Orders | null>(null);

// References repeat between stores (each store has its own ORD-1001), so an order is found by both.
export function orderKey(order: Pick<Order, 'storeId' | 'reference'>) {
  return `${order.storeId}-${order.reference}`;
}

// The address can change only before the driver has the order.
export function canChangeAddress(order: Pick<Order, 'status'>) {
  return order.status === 'pending' || order.status === 'confirmed';
}

function isOrder(value: unknown): value is Order {
  if (typeof value !== 'object' || value === null) return false;
  const o = value as Record<string, unknown>;
  return (
    typeof o.reference === 'string' &&
    typeof o.storeId === 'string' &&
    Array.isArray(o.lines) &&
    typeof o.total === 'number' &&
    typeof o.createdAt === 'string'
  );
}

function readOrders(saved: unknown): Order[] | null {
  return Array.isArray(saved) ? saved.filter(isOrder) : null;
}

// Orders kept on the phone for now, so "My orders" works on sample data;
// once the backend part is built, placing an order sends it to the store instead.
export function OrdersProvider({ children }: PropsWithChildren) {
  const [orders, setOrders] = useStoredState<Order[]>('wasl.orders', [], readOrders);

  function placeOrder(order: NewOrder): Order {
    const storeCount = orders.filter((o) => o.storeId === order.storeId).length;
    const placed: Order = {
      ...order,
      reference: `ORD-${1001 + storeCount}`,
      status: 'pending',
      createdAt: new Date().toISOString(),
    };
    setOrders((current) => [placed, ...current]);
    return placed;
  }

  // On sample data the change stays on the phone. With the backend, the API checks the status
  // again, saves the new address and tells the store on the seller site.
  function changeAddress(key: string, address: NewAddress) {
    const order = orders.find((o) => orderKey(o) === key);
    if (!order || !canChangeAddress(order)) return false;
    const changedAt = new Date().toISOString();
    setOrders((current) =>
      current.map((o) => (orderKey(o) === key ? { ...o, address, addressChangedAt: changedAt } : o)),
    );
    return true;
  }

  return <OrdersContext.Provider value={{ orders, placeOrder, changeAddress }}>{children}</OrdersContext.Provider>;
}

export function useOrders() {
  const orders = useContext(OrdersContext);
  if (!orders) {
    throw new Error('useOrders must be used inside OrdersProvider');
  }
  return orders;
}
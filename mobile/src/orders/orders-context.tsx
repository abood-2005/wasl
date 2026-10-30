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
  status: OrderStatus;
  // ISO date and time.
  createdAt: string;
};

export type NewOrder = Omit<Order, 'reference' | 'status' | 'createdAt'>;

type Orders = {
  // Newest first.
  orders: Order[];
  placeOrder: (order: NewOrder) => Order;
};

const OrdersContext = createContext<Orders | null>(null);

// References repeat between stores (each store has its own ORD-1001), so an order is found by both.
export function orderKey(order: Pick<Order, 'storeId' | 'reference'>) {
  return `${order.storeId}-${order.reference}`;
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

  return <OrdersContext.Provider value={{ orders, placeOrder }}>{children}</OrdersContext.Provider>;
}

export function useOrders() {
  const orders = useContext(OrdersContext);
  if (!orders) {
    throw new Error('useOrders must be used inside OrdersProvider');
  }
  return orders;
}
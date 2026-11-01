import { createContext, useContext, type PropsWithChildren } from 'react';

import type { NewAddress } from '@/checkout/addresses-context';
import type { Size } from '@/data/types';
import { useStoredState } from '@/utils/use-stored-state';

// What the customer bought, copied at the moment of ordering, so later price changes don't alter it.
export type OrderLine = {
  productId: string;
  name: string;
  photo: string | null;
  size: Size | null;
  quantity: number;
  price: number;
};

export type OrderStatus = 'pending' | 'confirmed' | 'onTheWay' | 'delivered' | 'cancelled';

// The customer's stars (1 to 5) for a delivered order. Products left unrated are not in `products`.
export type OrderRating = {
  store: number;
  products: Record<string, number>;
  comment: string;
  // ISO date and time.
  ratedAt: string;
};

export type Order = {
  // ORD-1001, ORD-1002, … counted per store, like the seller site.
  reference: string;
  storeId: string;
  storeName: string;
  storePhoto?: string | null;
  lines: OrderLine[];
  subtotal: number;
  // Taken off by a coupon code, if the customer used one.
  discount?: number;
  couponCode?: string;
  deliveryFee: number;
  total: number;
  address: NewAddress;
  // ISO date and time of the last address change, if the customer changed it.
  addressChangedAt?: string;
  // ISO date and time, if the customer cancelled the order.
  cancelledAt?: string;
  rating?: OrderRating;
  status: OrderStatus;
  // ISO date and time.
  createdAt: string;
};

export type NewOrder = Omit<Order, 'reference' | 'status' | 'createdAt' | 'addressChangedAt' | 'cancelledAt' | 'rating'>;

type Orders = {
  // Newest first.
  orders: Order[];
  placeOrder: (order: NewOrder) => Order;
  // Each returns false when the order's status no longer allows it.
  changeAddress: (key: string, address: NewAddress) => boolean;
  cancelOrder: (key: string) => boolean;
  rateOrder: (key: string, rating: Omit<OrderRating, 'ratedAt'>) => boolean;
  // Sample only: moves an order to Delivered, to try rating before stores can deliver real orders.
  markDeliveredSample: (key: string) => void;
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

// The customer can cancel only until the store confirms the order.
export function canCancel(order: Pick<Order, 'status'>) {
  return order.status === 'pending';
}

// Ratings come only from Delivered orders, once per order.
export function canRate(order: Pick<Order, 'status' | 'rating'>) {
  return order.status === 'delivered' && !order.rating;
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

// Orders kept on the phone for now, so "My orders" works on sample data. Once the backend part
// is built, these changes go to the API, which checks the status again and tells the store
// on the seller site (new order, new address, cancelled, rated).
export function OrdersProvider({ children }: PropsWithChildren) {
  const [orders, setOrders] = useStoredState<Order[]>('wasl.orders', [], readOrders);

  function update(key: string, change: (order: Order) => Order) {
    setOrders((current) => current.map((o) => (orderKey(o) === key ? change(o) : o)));
  }

  function find(key: string) {
    return orders.find((o) => orderKey(o) === key);
  }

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

  function changeAddress(key: string, address: NewAddress) {
    const order = find(key);
    if (!order || !canChangeAddress(order)) return false;
    const changedAt = new Date().toISOString();
    update(key, (o) => ({ ...o, address, addressChangedAt: changedAt }));
    return true;
  }

  function cancelOrder(key: string) {
    const order = find(key);
    if (!order || !canCancel(order)) return false;
    const cancelledAt = new Date().toISOString();
    update(key, (o) => ({ ...o, status: 'cancelled', cancelledAt }));
    return true;
  }

  function rateOrder(key: string, rating: Omit<OrderRating, 'ratedAt'>) {
    const order = find(key);
    if (!order || !canRate(order)) return false;
    const ratedAt = new Date().toISOString();
    update(key, (o) => ({ ...o, rating: { ...rating, ratedAt } }));
    return true;
  }

  function markDeliveredSample(key: string) {
    update(key, (o) => (o.status === 'cancelled' ? o : { ...o, status: 'delivered' }));
  }

  return (
    <OrdersContext.Provider
      value={{ orders, placeOrder, changeAddress, cancelOrder, rateOrder, markDeliveredSample }}>
      {children}
    </OrdersContext.Provider>
  );
}

export function useOrders() {
  const orders = useContext(OrdersContext);
  if (!orders) {
    throw new Error('useOrders must be used inside OrdersProvider');
  }
  return orders;
}
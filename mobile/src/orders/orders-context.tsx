import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useRef, useState, type PropsWithChildren } from 'react';

import { useAuth } from '@/auth/auth-context';
import type { NewAddress } from '@/checkout/addresses-context';
import * as api from '@/data/orders-api';
import type { Color } from '@/data/colors';
import type { Size } from '@/data/types';

// What the customer bought, copied at the moment of ordering, so later price changes don't alter it.
export type OrderLine = {
  productId: string;
  name: string;
  photo: string | null;
  size: Size | null;
  // Missing on orders the phone kept from before colours.
  color?: Color | null;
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
  // The customer's photo with the rating, if any (backend/rating_photos.py); it needs their
  // sign-in to load. Gone when Mooda hid it.
  photoUrl?: string | null;
  // The id of the product the photo is of; the reviews show the photo on that product only.
  photoProduct?: string;
};

// What the app sends to rate an order: the photo (JPEG in base64) is optional, and with it
// the product it is of.
export type NewRating = Pick<OrderRating, 'store' | 'products' | 'comment'> & {
  photo?: string;
  photoProduct?: string;
};

// A piece of an exchange: what the customer has (from) and what they get (to).
export type ExchangeItem = {
  line: number;
  productId: string;
  name: string;
  quantity: number;
  fromSize: string | null;
  fromColor: string | null;
  toSize: string | null;
  toColor: string | null;
};

// The customer's latest exchange request for a delivered order (backend/order_exchanges.py).
export type OrderExchange = {
  status: 'requested' | 'accepted' | 'declined' | 'cancelled';
  items: ExchangeItem[];
  note: string;
  // Paid to the courier for the exchange trip.
  deliveryFeeIqd: number;
  requestedAt: string;
  answeredAt?: string;
  declineReason?: string;
};

export type Order = {
  // ORD-1001, ORD-1002, … counted per store, like the seller site.
  reference: string;
  storeId: string;
  storeName: string;
  storePhoto?: string | null;
  lines: OrderLine[];
  subtotal: number;
  // Taken off by the store's bundle deals, before the coupon.
  bundleDiscount?: number;
  // Taken off by a coupon code, if the customer used one.
  discount?: number;
  couponCode?: string;
  // Mooda points used on it, and the IQD they took off.
  pointsUsed?: number;
  pointsDiscount?: number;
  // Earned when the customer rated it (while it is Delivered).
  pointsEarned?: number;
  deliveryFee: number;
  // The store's free delivery offer made the delivery fee 0.
  freeDelivery?: boolean;
  total: number;
  address: NewAddress;
  // ISO date and time of the last address change, if the customer changed it.
  addressChangedAt?: string;
  // ISO date and time, if the order was cancelled.
  cancelledAt?: string;
  rating?: OrderRating;
  exchange?: OrderExchange;
  // Until when an exchange can be asked for (the store's days after delivery); missing when it
  // can't.
  exchangeUntil?: string;
  status: OrderStatus;
  // ISO date and time.
  createdAt: string;
  // When the order reached each status (ISO), for the timeline; a step from before the API
  // saved these, or not reached, has none.
  statusTimes?: Partial<Record<OrderStatus, string>>;
};

type Orders = {
  // The signed-in customer's orders, newest first; empty while nobody is signed in.
  orders: Order[];
  loading: boolean;
  // Loading them failed (no internet, for example): My orders shows Try again.
  failed: boolean;
  reload: () => Promise<void>;
  // Each sends the change to the API and rejects with its error (an ApiError) when refused,
  // for example when the store confirmed the order a moment before it was cancelled.
  placeOrder: (request: api.PlaceOrderRequest) => Promise<Order>;
  // expectedDeliveryFee: a new fee the customer agreed to; the order's own fee otherwise.
  changeAddress: (key: string, address: api.OrderAddress, expectedDeliveryFee?: number) => Promise<void>;
  cancelOrder: (key: string) => Promise<void>;
  rateOrder: (key: string, rating: NewRating) => Promise<void>;
  // The customer can delete their rating's photo at any time.
  deleteRatingPhoto: (key: string) => Promise<void>;
  requestExchange: (key: string, request: api.ExchangeRequest) => Promise<void>;
  // Withdraw a request the store hasn't answered.
  withdrawExchange: (key: string) => Promise<void>;
};

const OrdersContext = createContext<Orders | null>(null);

// Where the app kept its sample orders before they came from the API; removed when the app opens.
const OLD_ORDERS_KEY = 'wasl.orders';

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

// Within the store's days after delivery, with no request waiting or accepted.
export function canExchange(order: Pick<Order, 'status' | 'exchange' | 'exchangeUntil'>) {
  return (
    order.status === 'delivered' &&
    !!order.exchangeUntil &&
    Date.now() < Date.parse(order.exchangeUntil) &&
    order.exchange?.status !== 'requested' &&
    order.exchange?.status !== 'accepted'
  );
}

// The customer's orders on the Wasl API. The store sees each one on the seller site, and the
// API checks every change again (stock, prices, status) before it is made.
export function OrdersProvider({ children }: PropsWithChildren) {
  const { customer } = useAuth();
  const token = customer?.token ?? null;
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  // The token the latest load was for, so an answer for someone who signed out is ignored.
  const latestToken = useRef(token);
  useEffect(() => {
    latestToken.current = token;
  }, [token]);

  useEffect(() => {
    AsyncStorage.removeItem(OLD_ORDERS_KEY).catch(() => {});
  }, []);

  const reload = useCallback(async () => {
    if (!token) {
      setOrders([]);
      setFailed(false);
      return;
    }
    setLoading(true);
    setFailed(false);
    try {
      const mine = await api.fetchMyOrders(token);
      if (latestToken.current === token) setOrders(mine);
    } catch {
      if (latestToken.current === token) setFailed(true);
    }
    setLoading(false);
  }, [token]);

  // Loaded when someone signs in, emptied when they sign out.
  useEffect(() => {
    reload();
  }, [reload]);

  function signedIn(): string {
    if (!token) throw new Error('Sign in first.');
    return token;
  }

  function find(key: string): Order {
    const order = orders.find((o) => orderKey(o) === key);
    if (!order) throw new Error('Order not found.');
    return order;
  }

  function replace(changed: Order) {
    setOrders((current) => current.map((o) => (orderKey(o) === orderKey(changed) ? changed : o)));
  }

  const value: Orders = {
    orders,
    loading,
    failed,
    reload,
    placeOrder: async (request) => {
      const placed = await api.placeOrder(signedIn(), request);
      setOrders((current) => [placed, ...current.filter((o) => orderKey(o) !== orderKey(placed))]);
      return placed;
    },
    changeAddress: async (key, address, expectedDeliveryFee) => {
      const order = find(key);
      replace(await api.changeOrderAddress(signedIn(), order, address, expectedDeliveryFee ?? order.deliveryFee));
    },
    cancelOrder: async (key) => {
      replace(await api.cancelOrder(signedIn(), find(key)));
    },
    rateOrder: async (key, rating) => {
      replace(await api.rateOrder(signedIn(), find(key), rating));
    },
    deleteRatingPhoto: async (key) => {
      replace(await api.deleteRatingPhoto(signedIn(), find(key)));
    },
    requestExchange: async (key, request) => {
      replace(await api.requestExchange(signedIn(), find(key), request));
    },
    withdrawExchange: async (key) => {
      replace(await api.withdrawExchange(signedIn(), find(key)));
    },
  };

  return <OrdersContext.Provider value={value}>{children}</OrdersContext.Provider>;
}

export function useOrders() {
  const orders = useContext(OrdersContext);
  if (!orders) {
    throw new Error('useOrders must be used inside OrdersProvider');
  }
  return orders;
}
import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useRef, useState, type PropsWithChildren } from 'react';

import { track } from '@/analytics/analytics';
import { useAuth } from '@/auth/auth-context';
import { isColor, type Color } from '@/data/colors';
import { isSize, type Size } from '@/data/types';
import { syncCartReminders } from '@/notifications/cart-reminders';
import { strings } from '@/i18n/strings';
export type CartItem = {
  productId: string;
  // The chosen size for clothes; null for a product without sizes.
  size: Size | null;
  // The chosen colour; null for a product without colours.
  color: Color | null;
  quantity: number;
};

type Cart = {
  items: CartItem[];
  // All the pieces in the cart, for the number on the cart button.
  count: number;
  // Adds to the same product, size and colour if it is already in the cart, never above `max`
  // (the stock left).
  addItem: (item: CartItem, max: number) => void;
  setQuantity: (item: CartItem, quantity: number) => void;
  removeItem: (item: CartItem) => void;
};

const STORAGE_KEY = 'wasl.cart';

const CartContext = createContext<Cart | null>(null);

// A saved cart line, or null for anything damaged. Lines saved before colours have none.
function readCartItem(value: unknown): CartItem | null {
  if (typeof value !== 'object' || value === null) return null;
  const item = value as Record<string, unknown>;
  const valid =
    typeof item.productId === 'string' &&
    (item.size === null || isSize(item.size)) &&
    (item.color === undefined || item.color === null || isColor(item.color)) &&
    typeof item.quantity === 'number' &&
    Number.isInteger(item.quantity) &&
    item.quantity > 0;
  if (!valid) return null;
  return {
    productId: item.productId as string,
    size: item.size as Size | null,
    color: (item.color as Color | undefined) ?? null,
    quantity: item.quantity as number,
  };
}

// The same product in the same size and colour is one line.
function sameLine(item: CartItem, other: Pick<CartItem, 'productId' | 'size' | 'color'>) {
  return item.productId === other.productId && item.size === other.size && item.color === other.color;
}

// Saved on the phone; at checkout the backend checks prices and stock again. A guest's cart stays
// when they sign in; signing out or deleting the account empties it (and so cancels its reminders),
// so the next person on this phone doesn't see it.
export function CartProvider({ children }: PropsWithChildren) {
  const [items, setItems] = useState<CartItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const { customer } = useAuth();
  const signedIn = customer !== null;

  useEffect(() => {
    AsyncStorage.getItem(STORAGE_KEY)
      .then((text) => {
        if (!text) return;
        try {
          const parsed = JSON.parse(text);
          if (Array.isArray(parsed)) {
            setItems(parsed.flatMap((value) => readCartItem(value) ?? []));
          }
        } catch {
          // A damaged value is ignored, and the cart starts empty.
        }
      })
      .finally(() => setLoaded(true));
  }, []);

  const wasSignedIn = useRef(signedIn);
  useEffect(() => {
    if (wasSignedIn.current && !signedIn) setItems([]);
    wasSignedIn.current = signedIn;
  }, [signedIn]);

  // Save after every change, but not before the saved cart was read.
  useEffect(() => {
    if (loaded) {
      AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(items));
    }
  }, [items, loaded]);

  // The one-time "still in your cart" reminder for each product (notifications/cart-reminders.ts),
  // in Arabic whatever the app's language, like every notification.
  useEffect(() => {
    if (loaded) {
      syncCartReminders(
        items.map((item) => item.productId),
        { title: strings.ar.cartReminderTitle, body: strings.ar.cartReminderBody },
      );
    }
  }, [items, loaded]);
  function addItem(item: CartItem, max: number) {
    track('cart_item_added', {
      product_id: item.productId,
      quantity: Math.min(item.quantity, max),
      has_size: item.size !== null,
      has_color: item.color !== null,
    });
    setItems((current) => {
      const existing = current.find((other) => sameLine(other, item));
      if (!existing) {
        return [...current, { ...item, quantity: Math.min(item.quantity, max) }];
      }
      const quantity = Math.min(existing.quantity + item.quantity, max);
      return current.map((other) => (sameLine(other, item) ? { ...other, quantity } : other));
    });
  }

  function removeItem(line: CartItem) {
    setItems((current) => current.filter((item) => !sameLine(item, line)));
  }

  function setQuantity(line: CartItem, quantity: number) {
    if (quantity < 1) {
      removeItem(line);
      return;
    }
    setItems((current) => current.map((item) => (sameLine(item, line) ? { ...item, quantity } : item)));
  }

  const count = items.reduce((sum, item) => sum + item.quantity, 0);

  return (
    <CartContext.Provider value={{ items, count, addItem, setQuantity, removeItem }}>{children}</CartContext.Provider>
  );
}

export function useCart() {
  const cart = useContext(CartContext);
  if (!cart) {
    throw new Error('useCart must be used inside CartProvider');
  }
  return cart;
}
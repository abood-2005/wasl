import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useState, type PropsWithChildren } from 'react';

import { SIZES, type Size } from '@/data/types';
import { syncCartReminders } from '@/notifications/cart-reminders';
import { useSettings } from '@/settings/settings-context';
export type CartItem = {
  productId: string;
  // The chosen size for clothes; null for a product without sizes.
  size: Size | null;
  quantity: number;
};

type Cart = {
  items: CartItem[];
  // All the pieces in the cart, for the number on the cart button.
  count: number;
  // Adds to the same product and size if it is already in the cart, never above `max` (the stock left).
  addItem: (item: CartItem, max: number) => void;
  setQuantity: (productId: string, size: Size | null, quantity: number) => void;
  removeItem: (productId: string, size: Size | null) => void;
};

const STORAGE_KEY = 'wasl.cart';

const CartContext = createContext<Cart | null>(null);

function isCartItem(value: unknown): value is CartItem {
  if (typeof value !== 'object' || value === null) return false;
  const item = value as Record<string, unknown>;
  return (
    typeof item.productId === 'string' &&
    (item.size === null || SIZES.includes(item.size as Size)) &&
    typeof item.quantity === 'number' &&
    Number.isInteger(item.quantity) &&
    item.quantity > 0
  );
}

function sameLine(item: CartItem, productId: string, size: Size | null) {
  return item.productId === productId && item.size === size;
}

// Saved on the phone; at checkout the backend checks prices and stock again.
export function CartProvider({ children }: PropsWithChildren) {
  const { t } = useSettings();
  const [items, setItems] = useState<CartItem[]>([]);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    AsyncStorage.getItem(STORAGE_KEY)
      .then((text) => {
        if (!text) return;
        try {
          const parsed = JSON.parse(text);
          if (Array.isArray(parsed)) {
            setItems(parsed.filter(isCartItem));
          }
        } catch {
          // A damaged value is ignored, and the cart starts empty.
        }
      })
      .finally(() => setLoaded(true));
  }, []);

  // Save after every change, but not before the saved cart was read.
  useEffect(() => {
    if (loaded) {
      AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(items));
    }
  }, [items, loaded]);

  // The one-time "still in your cart" reminder for each product (notifications/cart-reminders.ts).
  useEffect(() => {
    if (loaded) {
      syncCartReminders(
        items.map((item) => item.productId),
        { title: t('cartReminderTitle'), body: t('cartReminderBody') },
      );
    }
  }, [items, loaded, t]);
  function addItem(item: CartItem, max: number) {
    setItems((current) => {
      const existing = current.find((other) => sameLine(other, item.productId, item.size));
      if (!existing) {
        return [...current, { ...item, quantity: Math.min(item.quantity, max) }];
      }
      const quantity = Math.min(existing.quantity + item.quantity, max);
      return current.map((other) => (sameLine(other, item.productId, item.size) ? { ...other, quantity } : other));
    });
  }

  function setQuantity(productId: string, size: Size | null, quantity: number) {
    if (quantity < 1) {
      removeItem(productId, size);
      return;
    }
    setItems((current) => current.map((item) => (sameLine(item, productId, size) ? { ...item, quantity } : item)));
  }

  function removeItem(productId: string, size: Size | null) {
    setItems((current) => current.filter((item) => !sameLine(item, productId, size)));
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
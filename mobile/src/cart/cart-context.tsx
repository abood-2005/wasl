import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useState, type PropsWithChildren } from 'react';

import { SIZES, type Size } from '@/data/types';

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

// Saved on the phone; at checkout the backend checks prices and stock again.
export function CartProvider({ children }: PropsWithChildren) {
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

  function addItem(item: CartItem, max: number) {
    setItems((current) => {
      const same = (other: CartItem) => other.productId === item.productId && other.size === item.size;
      const existing = current.find(same);
      if (!existing) {
        return [...current, { ...item, quantity: Math.min(item.quantity, max) }];
      }
      const quantity = Math.min(existing.quantity + item.quantity, max);
      return current.map((other) => (same(other) ? { ...other, quantity } : other));
    });
  }

  const count = items.reduce((sum, item) => sum + item.quantity, 0);

  return <CartContext.Provider value={{ items, count, addItem }}>{children}</CartContext.Provider>;
}

export function useCart() {
  const cart = useContext(CartContext);
  if (!cart) {
    throw new Error('useCart must be used inside CartProvider');
  }
  return cart;
}
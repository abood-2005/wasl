import { PRODUCTS, STORES } from '@/data/sample-data';
import type { Product, ProductCardItem, ProductDetails, ProductFilters, Size, Store } from '@/data/types';

const PAGE_SIZE = 10;

export type ProductPage = {
  items: ProductCardItem[];
  nextPage: number | null;
};

// Stands in for the Wasl API until the backend part is built: the same kind of
// answers, from sample data. `seed` keeps the random order the same from page to page.
export async function fetchProducts(page: number, filters: ProductFilters, seed: number): Promise<ProductPage> {
  await wait(400);
  const matching = shuffled(
    PRODUCTS.filter((product) => matches(product, filters)),
    seed,
  );
  const start = page * PAGE_SIZE;

  return {
    items: matching.slice(start, start + PAGE_SIZE).map(withStoreName),
    nextPage: start + PAGE_SIZE < matching.length ? page + 1 : null,
  };
}

// The given products in the same order; ids that no longer exist are left out.
export async function fetchProductsByIds(ids: string[]): Promise<ProductCardItem[]> {
  await wait(150);
  return ids.flatMap((id) => {
    const product = PRODUCTS.find((p) => p.id === id);
    return product ? [withStoreName(product)] : [];
  });
}

// One product with its store, or null when it no longer exists.
export async function fetchProduct(id: string): Promise<ProductDetails | null> {
  await wait(250);
  const product = PRODUCTS.find((p) => p.id === id);
  const store = product && STORES.find((s) => s.id === product.storeId);
  return product && store ? { ...product, store } : null;
}

export function listStores(): Store[] {
  return STORES;
}

// With sizes chosen, the product must have stock in at least one of them.
function inStock(product: Product, sizes: Size[]) {
  if (sizes.length === 0) {
    return product.stock > 0;
  }
  return sizes.some((size) => (product.sizeStock?.[size] ?? 0) > 0);
}

function matches(product: Product, filters: ProductFilters) {
  return (
    inStock(product, filters.sizes) &&
    (filters.storeIds.length === 0 || filters.storeIds.includes(product.storeId)) &&
    (filters.minPrice === null || product.price >= filters.minPrice) &&
    (filters.maxPrice === null || product.price <= filters.maxPrice)
  );
}

function withStoreName(product: Product): ProductCardItem {
  const store = STORES.find((s) => s.id === product.storeId);
  return { ...product, storeName: store?.name ?? '' };
}

function shuffled<T>(list: T[], seed: number): T[] {
  const result = [...list];
  let state = seed >>> 0 || 1;
  const random = () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

function wait(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
import { CATEGORIES, PRODUCTS, STORES } from '@/data/sample-data';
import { sampleDelay } from '@/data/sample-network';
import type {
  Category,
  Product,
  ProductCardItem,
  ProductDetails,
  ProductFilters,
  Size,
  SortOrder,
  Store,
} from '@/data/types';
const PAGE_SIZE = 10;

export type ProductPage = {
  items: ProductCardItem[];
  nextPage: number | null;
};

// Stands in for the Wasl API until the backend part is built: the same kind of
// answers, from sample data. `seed` keeps the random order the same from page to page.
export async function fetchProducts(page: number, filters: ProductFilters, seed: number): Promise<ProductPage> {
  await wait(400);
  const matching = sorted(
    PRODUCTS.filter((product) => matches(product, filters)),
    filters.sort,
    seed,
  );
  return pageOf(matching, page);
}

// The filter sheet's Sort; "random" keeps Home's shuffled order.
function sorted(products: Product[], sort: SortOrder, seed: number): Product[] {
  const list = [...products];
  switch (sort) {
    case 'priceLow':
      return list.sort((a, b) => a.price - b.price);
    case 'priceHigh':
      return list.sort((a, b) => b.price - a.price);
    case 'newest':
      return list.sort((a, b) => Date.parse(b.addedAt) - Date.parse(a.addedAt));
    case 'rating':
      return list.sort((a, b) => b.rating - a.rating || b.ratingCount - a.ratingCount);
    default:
      return shuffled(list, seed);
  }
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
  return withStore(id);
}

// The products in the cart, each with its store and current stock; ids that no longer exist are left out.
export async function fetchCartProducts(ids: string[]): Promise<ProductDetails[]> {
  await wait(250);
  return ids.flatMap((id) => {
    const details = withStore(id);
    return details ? [details] : [];
  });
}

export async function fetchStore(id: string): Promise<Store | null> {
  await wait(200);
  return STORES.find((s) => s.id === id) ?? null;
}

// Stores whose name contains `query` (all stores when it is empty), best rated first.
export async function fetchStores(query: string): Promise<Store[]> {
  await wait(200);
  const words = query.trim().toLowerCase();
  return STORES.filter((s) => words === '' || s.name.toLowerCase().includes(words)).sort(
    (a, b) => b.rating - a.rating,
  );
}

// The given stores in the same order; ids that no longer exist are left out.
export async function fetchStoresByIds(ids: string[]): Promise<Store[]> {
  await wait(150);
  return ids.flatMap((id) => {
    const store = STORES.find((s) => s.id === id);
    return store ? [store] : [];
  });
}

// The store's best sellers that are still in stock, most sold first.
export async function fetchBestSellers(storeId: string, limit = 6): Promise<ProductCardItem[]> {
  await wait(250);
  return PRODUCTS.filter((p) => p.storeId === storeId && p.stock > 0)
    .sort((a, b) => b.sold - a.sold)
    .slice(0, limit)
    .map(withStoreName);
}


// Home's "Trending this month": products in stock that sold the most in the last 30 days.
export async function fetchTrending(limit = 10): Promise<ProductCardItem[]> {
  await wait(300);
  return PRODUCTS.filter((p) => p.stock > 0 && p.soldLast30Days > 0)
    .sort((a, b) => b.soldLast30Days - a.soldLast30Days)
    .slice(0, limit)
    .map(withStoreName);
}

// Home's "New arrivals": products in stock added in the last 7 days, from all stores in random order.
// `seed` keeps the order the same until the list is pulled to refresh.
export async function fetchNewArrivals(seed: number, limit = 10): Promise<ProductCardItem[]> {
  await wait(300);
  const weekAgo = Date.now() - 7 * 24 * 60 * 60 * 1000;
  return shuffled(
    PRODUCTS.filter((p) => p.stock > 0 && Date.parse(p.addedAt) >= weekAgo),
    seed,
  )
    .slice(0, limit)
    .map(withStoreName);
}


// Home's "From stores you saved": the newest products in stock from the customer's favorite stores.
// The sample list is oldest first, so it is turned around; the backend will sort by the date added.
export async function fetchFromSavedStores(storeIds: string[], limit = 10): Promise<ProductCardItem[]> {
  await wait(300);
  return PRODUCTS.filter((p) => p.stock > 0 && storeIds.includes(p.storeId))
    .reverse()
    .slice(0, limit)
    .map(withStoreName);
}

// The product page's "More from this store": the store's other products in stock, newest first.
export async function fetchMoreFromStore(storeId: string, exceptProductId: string, limit = 10): Promise<ProductCardItem[]> {
  await wait(300);
  return PRODUCTS.filter((p) => p.storeId === storeId && p.id !== exceptProductId && p.stock > 0)
    .reverse()
    .slice(0, limit)
    .map(withStoreName);
}


// The categories the store has products in stock in, in the app's category order, for the store page's chips.
export async function fetchStoreCategories(storeId: string): Promise<Category[]> {
  await wait(250);
  const inStock = PRODUCTS.filter((p) => p.storeId === storeId && p.stock > 0);
  return CATEGORIES.filter((category) => inStock.some((p) => p.categoryId === category.id));
}

// The store's products in stock, newest first; with `query`, only names that contain it,
// and with `categoryId`, only that category.
export async function fetchStoreProducts(
  storeId: string,
  page: number,
  query: string,
  categoryId: string | null,
): Promise<ProductPage> {
  await wait(300);
  const words = query.toLowerCase();
  const matching = PRODUCTS.filter(
    (p) =>
      p.storeId === storeId &&
      p.stock > 0 &&
      (categoryId === null || p.categoryId === categoryId) &&
      (words === '' || p.name.toLowerCase().includes(words)),
  ).reverse();
  return pageOf(matching, page);
}

export function listStores(): Store[] {
  return STORES;
}

function pageOf(products: Product[], page: number): ProductPage {
  const start = page * PAGE_SIZE;
  return {
    items: products.slice(start, start + PAGE_SIZE).map(withStoreName),
    nextPage: start + PAGE_SIZE < products.length ? page + 1 : null,
  };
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

function withStore(productId: string): ProductDetails | null {
  const product = PRODUCTS.find((p) => p.id === productId);
  const store = product && STORES.find((s) => s.id === product.storeId);
  return product && store ? { ...product, store } : null;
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
  return sampleDelay(ms);
}
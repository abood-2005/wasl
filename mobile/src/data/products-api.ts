import { ApiError, apiGet, photoUrl } from '@/data/api-client';
import { peekCache, writeCache } from '@/data/cache';
import { isColor } from '@/data/colors';
import type {
  Category,
  ColorOption,
  ProductCardItem,
  ProductDetails,
  ProductFilters,
  Store,
} from '@/data/types';

export type ProductPage = {
  items: ProductCardItem[];
  nextPage: number | null;
};

// What the API sends (backend/customer_stores.py and customer_products.py). Photo addresses
// come without the server, so they are completed here.
type ApiStore = Omit<Store, 'photo'> & { photoUrl: string | null };
type ApiColor = Omit<ColorOption, 'photo'> & { photoUrl: string | null };
type ApiVideo = { url: string; coverUrl: string | null; seconds: number; first: boolean };
type ApiProduct = Omit<ProductCardItem, 'photo' | 'photos' | 'colors' | 'soldOutColors' | 'video'> & {
  photoUrl: string | null;
  photos: string[];
  // Missing from an older API.
  video?: ApiVideo | null;
  colors?: ApiColor[] | null;
  soldOutColors?: { color: string; photoUrl: string | null }[];
};
type ApiProductPage = { items: ApiProduct[]; nextPage: number | null };
export type ApiDetails = ApiProduct & { store: ApiStore };

function toStore({ photoUrl: photo, ...store }: ApiStore): Store {
  return { ...store, photo: photoUrl(photo) };
}

function toVideo(video: ApiVideo | null | undefined) {
  const url = photoUrl(video?.url ?? null);
  if (!video || !url) return null;
  return { url, cover: photoUrl(video.coverUrl), seconds: video.seconds, first: video.first };
}

function toProduct({ photoUrl: photo, photos, colors, soldOutColors, video, ...product }: ApiProduct): ProductCardItem {
  return {
    ...product,
    photo: photoUrl(photo),
    photos: photos.flatMap((path) => photoUrl(path) ?? []),
    video: toVideo(video),
    // Only the colours this app knows; a newer one is left out until the app is updated.
    colors: colors
      ? colors.flatMap(({ photoUrl: colorPhoto, ...option }) =>
          isColor(option.color) ? [{ ...option, photo: photoUrl(colorPhoto) }] : [],
        )
      : null,
    soldOutColors: (soldOutColors ?? []).flatMap(({ color, photoUrl: colorPhoto }) =>
      isColor(color) ? [{ color, stock: 0, sizeStock: null, photo: photoUrl(colorPhoto) }] : [],
    ),
  };
}

export function toDetails({ store, ...product }: ApiDetails): ProductDetails {
  return { ...toProduct(product), store: toStore(store) };
}

function toPage(page: ApiProductPage): ProductPage {
  return { items: page.items.map(toProduct), nextPage: page.nextPage };
}

// The API answers at most this many ids at a time, so a longer list (a customer with many
// favorites) is asked for in groups. Without this, the ones past 100 looked deleted.
const IDS_PER_REQUEST = 100;

function inGroups(ids: string[]): string[][] {
  const groups: string[][] = [];
  for (let start = 0; start < ids.length; start += IDS_PER_REQUEST) {
    groups.push(ids.slice(start, start + IDS_PER_REQUEST));
  }
  return groups;
}

// A page added after the ones shown, without the items already shown: when something new
// arrives while the customer scrolls, the list moves by one and a page can repeat an item.
export function addNewItems<T extends { id: string }>(shown: T[], more: T[]): T[] {
  const ids = new Set(shown.map((item) => item.id));
  return [...shown, ...more.filter((item) => !ids.has(item.id))];
}

// The answer, or null when the API says it doesn't exist (deleted, for example).
async function orNull<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

// What Home's "For you" order is based on, from the phone: saved products and stores, and the
// products viewed recently (newest first). The signed-in customer's orders come from `token`.
export type ForYouSignals = {
  savedProductIds: string[];
  savedStoreIds: string[];
  viewedProductIds: string[];
  token?: string;
};

// Home's list with the filter sheet's choices. `seed` keeps the order the same from page to page;
// so do the same `signals`, so Home keeps the ones it started the list with.
// `eventId`: only the products Mooda approved for that event (the event page).
export async function fetchProducts(
  page: number,
  filters: ProductFilters,
  seed: number,
  signals?: ForYouSignals,
  eventId?: string,
): Promise<ProductPage> {
  const forYou = filters.sort === 'random' && signals;
  return toPage(
    await apiGet<ApiProductPage>(
      '/api/customer/products',
      {
        page,
        seed,
        sort: filters.sort,
        sizes: filters.sizes,
        categoryIds: filters.categoryIds,
        gender: filters.gender,
        minPrice: filters.minPrice,
        maxPrice: filters.maxPrice,
        onSale: filters.onSale ? 'true' : null,
        eventId: eventId ?? null,
        savedProductIds: forYou ? signals.savedProductIds.slice(0, 50) : [],
        savedStoreIds: forYou ? signals.savedStoreIds.slice(0, 50) : [],
        viewedProductIds: forYou ? signals.viewedProductIds.slice(0, 20) : [],
      },
      forYou ? signals.token : undefined,
    ),
  );
}

// The given products in the same order; ones that no longer exist are left out.
export async function fetchProductsByIds(ids: string[]): Promise<ProductCardItem[]> {
  return (await fetchCartProducts(ids)).map(({ store, ...product }) => ({ ...product, storeName: store.name }));
}

// A product page opened again within this long shows at once, then refreshes.
const PRODUCT_KEPT_FOR = 10 * 60 * 1000;

// One product with its store, or null when it no longer exists.
export async function fetchProduct(id: string): Promise<ProductDetails | null> {
  const details = await orNull(apiGet<ApiDetails>(`/api/customer/products/${encodeURIComponent(id)}`));
  const product = details && toDetails(details);
  if (product) writeCache(`product:${id}`, product);
  return product;
}

// The product as its page last showed it (in the last few minutes), or null.
export function peekProduct(id: string): ProductDetails | null {
  return peekCache<ProductDetails>(`product:${id}`, PRODUCT_KEPT_FOR);
}

// The products in the cart, each with its store and current stock; ones that no longer exist are left out.
export async function fetchCartProducts(ids: string[]): Promise<ProductDetails[]> {
  if (ids.length === 0) return [];
  const groups = await Promise.all(
    inGroups(ids).map((group) => apiGet<ApiDetails[]>('/api/customer/products/by-ids', { ids: group })),
  );
  return groups.flat().map(toDetails);
}

export async function fetchStore(id: string): Promise<Store | null> {
  const store = await orNull(apiGet<ApiStore>(`/api/customer/stores/${encodeURIComponent(id)}`));
  return store && toStore(store);
}

// Stores whose name contains `query` (all stores when it is empty), A to Z.
export async function fetchStores(query: string): Promise<Store[]> {
  return (await apiGet<ApiStore[]>('/api/customer/stores', { query: query.trim() })).map(toStore);
}

// The given stores in the same order; ones that no longer exist are left out.
export async function fetchStoresByIds(ids: string[]): Promise<Store[]> {
  if (ids.length === 0) return [];
  const groups = await Promise.all(
    inGroups(ids).map((group) => apiGet<ApiStore[]>('/api/customer/stores', { ids: group })),
  );
  const stores = groups.flat().map(toStore);
  return ids.flatMap((id) => stores.find((store) => store.id === id) ?? []);
}

// The store's page "Most purchased".
export async function fetchBestSellers(storeId: string, limit = 6): Promise<ProductCardItem[]> {
  const path = `/api/customer/stores/${encodeURIComponent(storeId)}/best-sellers`;
  return (await apiGet<ApiProduct[]>(path, { limit })).map(toProduct);
}

// Home's "Trending this month".
export async function fetchTrending(limit = 10): Promise<ProductCardItem[]> {
  return (await apiGet<ApiProduct[]>('/api/customer/products/trending', { limit })).map(toProduct);
}

// Home's "Sale": products with a price before the sale, the biggest sales first.
// Home's "Flash sale": products in a running flash sale, the soonest to end first; none while
// Mooda has the row off.
export async function fetchFlashSale(limit = 10): Promise<ProductCardItem[]> {
  return (await apiGet<ApiProduct[]>('/api/customer/products/flash-sale', { limit })).map(toProduct);
}

export async function fetchOnSale(seed: number, limit = 10): Promise<ProductCardItem[]> {
  return (await apiGet<ApiProduct[]>('/api/customer/products/on-sale', { seed, limit })).map(toProduct);
}

// A picture at the top of Home (backend/customer_banners.py). `url`: the app page a tap
// opens, such as "/store/…" or "/section/sale"; null: nothing.
export type Banner = {
  id: string;
  title: { en: string; ar: string };
  photo: string | null;
  url: string | null;
};

type ApiBanner = Omit<Banner, 'photo'> & { photoUrl: string };

// Only pages the app has: a store's page, a Home section or an event.
function bannerUrl(url: string | null): string | null {
  return url && /^\/(store|section|event)\/[\w-]+$/.test(url) ? url : null;
}

// An event such as Christmas, while it runs (backend/customer_events.py). `endsOn`: its
// last day, such as "2026-12-26".
export type EventInfo = { id: string; name: { en: string; ar: string }; endsOn: string };

export async function fetchEvent(id: string): Promise<EventInfo> {
  return apiGet<EventInfo>(`/api/customer/events/${encodeURIComponent(id)}`);
}

// A product's reviews (backend/customer_reviews.py). `name` is like "Ali K."; null for a
// customer who deleted their account. `stars` in the summary: how many gave 5, 4, ... 1.
export type ReviewSummary = {
  average: number | null;
  count: number;
  stars: Record<'5' | '4' | '3' | '2' | '1', number>;
};
export type Review = {
  id: string;
  name: string | null;
  stars: number;
  comment: string;
  ratedAt: string;
  photoUrl: string | null;
};
export type ReviewsPage = {
  summary: ReviewSummary | null;
  items: Review[];
  next: string | null;
  // How many people's reviews this customer hid (data/reports-api.ts); on the first page.
  hiddenPeople?: number;
};

// 20 at a time, newest first; `after` is the `next` of the page before. Only the first page
// has the summary. With the customer's `token`, without the reviews of people they hid.
export async function fetchReviews(productId: string, after?: string, token?: string): Promise<ReviewsPage> {
  const page = await apiGet<ReviewsPage>(
    `/api/customer/products/${encodeURIComponent(productId)}/reviews`,
    after ? { after } : {},
    token,
  );
  return { ...page, items: page.items.map((review) => ({ ...review, photoUrl: photoUrl(review.photoUrl) })) };
}

export async function fetchBanners(): Promise<Banner[]> {
  const result = await apiGet<{ items: ApiBanner[] }>('/api/customer/banners');
  return result.items.map(({ photoUrl: path, url, ...banner }) => ({
    ...banner,
    photo: photoUrl(path),
    url: bannerUrl(url),
  }));
}

// Home's "New arrivals". `seed` keeps the order the same until the list is pulled to refresh.
export async function fetchNewArrivals(seed: number, limit = 10): Promise<ProductCardItem[]> {
  return (await apiGet<ApiProduct[]>('/api/customer/products/new-arrivals', { seed, limit })).map(toProduct);
}

// "New this week" (backend/weekly_news.py), opened from the Thursday notification: the newest
// pieces of the last 7 days from these saved stores and, signed in, the stores ordered from.
export async function fetchNewThisWeek(storeIds: string[], token?: string, limit = 40): Promise<ProductCardItem[]> {
  return (await apiGet<ApiProduct[]>('/api/customer/new-this-week', { storeIds, limit }, token)).map(toProduct);
}

// Home's "From stores you saved".
export async function fetchFromSavedStores(storeIds: string[], limit = 10): Promise<ProductCardItem[]> {
  if (storeIds.length === 0) return [];
  const products = await apiGet<ApiProduct[]>('/api/customer/products/from-stores', { storeIds, limit });
  return products.map(toProduct);
}

// The product page's "More from this store" (the API finds the store from the product).
export async function fetchMoreFromStore(
  _storeId: string,
  exceptProductId: string,
  limit = 10,
): Promise<ProductCardItem[]> {
  const path = `/api/customer/products/${encodeURIComponent(exceptProductId)}/more-from-store`;
  return (await apiGet<ApiProduct[]>(path, { limit })).map(toProduct);
}

// The product page's "Complete the look": 2 to 4 products from the same store that go with
// this one, chosen by the AI and kept by the API (backend/complete_look.py). Empty when there's
// no look; the page then shows "More from this store".
export async function fetchCompleteLook(productId: string): Promise<ProductCardItem[]> {
  const path = `/api/customer/products/${encodeURIComponent(productId)}/complete-look`;
  return (await apiGet<ApiProduct[]>(path)).map(toProduct);
}

// The product page's "Looks like this": products whose photos look most like this product's
// (backend/looks.py compares Voyage AI photo fingerprints). Empty until the photo is fingerprinted.
export async function fetchLooksLike(productId: string, limit = 10): Promise<ProductCardItem[]> {
  const path = `/api/customer/products/${encodeURIComponent(productId)}/looks-like`;
  return (await apiGet<ApiProduct[]>(path, { limit })).map(toProduct);
}

// The categories that have products to show, for the Home filter's Category row.
// They rarely change, so the list is asked for at most once every few minutes.
export async function fetchCategories(): Promise<Category[]> {
  const kept = peekCache<Category[]>('categories', 10 * 60 * 1000);
  if (kept) return kept;
  const categories = await apiGet<Category[]>('/api/customer/categories');
  writeCache('categories', categories);
  return categories;
}


// The categories the store has products in, for the store page's chips.
export async function fetchStoreCategories(storeId: string): Promise<Category[]> {
  return apiGet<Category[]>(`/api/customer/stores/${encodeURIComponent(storeId)}/categories`);
}

// The store's products, newest first; with `query`, only names that contain it,
// and with `categoryId`, only that category.
export async function fetchStoreProducts(
  storeId: string,
  page: number,
  query: string,
  categoryId: string | null,
): Promise<ProductPage> {
  const path = `/api/customer/stores/${encodeURIComponent(storeId)}/products`;
  return toPage(await apiGet<ApiProductPage>(path, { page, query: query.trim(), categoryId }));
}
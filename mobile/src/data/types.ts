import type Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';

import type { Color } from '@/data/colors';
import type { Language } from '@/i18n/strings';

// Clothes sizes, and shoe sizes (EU numbers) for products in a shoes category. A product with
// sizes has every size of one of the two.
export const SIZES = ['Small', 'Medium', 'Large', 'XLarge'] as const;
export const SHOE_SIZES = ['35', '36', '37', '38', '39', '40', '41', '42', '43', '44', '45', '46'] as const;
export const ALL_SIZES = [...SIZES, ...SHOE_SIZES] as const;
export type Size = (typeof ALL_SIZES)[number];
export type SizeStock = Partial<Record<Size, number>>;

export function isSize(value: unknown): value is Size {
  return typeof value === 'string' && (ALL_SIZES as readonly string[]).includes(value);
}

// A product's sizes in the order they're shown: shoe sizes or clothes sizes.
export function sizesOf(sizeStock: SizeStock): readonly Size[] {
  return SHOE_SIZES[0] in sizeStock ? SHOE_SIZES : SIZES;
}

export const MEASUREMENTS = ['length', 'width', 'chest', 'sleeve', 'shoulder'] as const;
export type Measurement = (typeof MEASUREMENTS)[number];

export type Area = 'karkh' | 'risafa';

export type Store = {
  id: string;
  name: string;
  // Null when the store has no photo yet.
  photo: string | null;
  // Average stars from customers with a Delivered order, and how many rated.
  rating: number;
  ratingCount: number;
  // Null until the store chooses it on the seller site.
  area: Area | null;
  // The store's default delivery fee (IQD); null until it sets one, and until then it can't take orders.
  deliveryFee: number | null;
  // Governorates (by id) the store delivers to for a different fee; the rest pay deliveryFee.
  // Missing from stores kept on the phone by an older app.
  deliveryFees?: Record<string, number>;
  // Closed to orders until `until` (YYYY-MM-DD, the day it opens again), with the store's
  // message; null or missing while it takes orders.
  paused?: { until: string; message: string } | null;
  // Free delivery on orders whose products cost minimumIqd or more, without a coupon or
  // points, until endsOn (YYYY-MM-DD, included; null: no last day). Null or missing while
  // the store has no offer running (backend/free_delivery.py).
  freeDelivery?: { minimumIqd: number; endsOn: string | null } | null;
  // Its bundle deals running today, such as "Buy 2, get 10% off" (productIds null: all its
  // products). Missing from an older API (backend/bundle_deals.py).
  bundleDeals?: BundleDeal[];
  // The store's link (backend/store_links.py), for Share: it opens the store in the app, or
  // the App Store or Google Play without it. Only on the store page; missing from an older API.
  shareUrl?: string;
};

export type BundleDeal = {
  id: string;
  minPieces: number;
  percent: number;
  productIds: string[] | null;
  endsOn: string | null;
};

// A kind of product, such as T-shirts or Sunglasses. Sellers will pick one for each product
// on the seller site; the list itself will come from the backend.
export type Category = {
  id: string;
  name: Record<Language, string>;
  icon: ComponentProps<typeof Ionicons>['name'];
};

export type Product = {
  id: string;
  storeId: string;
  // Null for products added before categories, until the seller chooses one.
  categoryId: string | null;
  name: string;
  // What the customer pays.
  price: number;
  // On sale: the price before the sale, shown crossed out (more than `price`); null or missing
  // when it isn't on sale.
  wasPrice?: number | null;
  // In a flash sale: when it ends, and how many are left at this price (null: no limit).
  // Missing from an older API.
  flashSale?: { endsAt: string; left: number | null } | null;
  // The seller's words about the product, shown on its page ('' when there are none).
  description: string;
  // The main photo, shown on cards (null when there is none); `photos` holds it first, then any others.
  photo: string | null;
  photos: string[];
  stock: number;
  // Stock of each size for clothes; null for a product without sizes.
  sizeStock: SizeStock | null;
  // Each clothes size's measurements in cm, the ones its category asks for (tops: length,
  // chest, sleeve, shoulder; trousers: length, width = the waist); a size the seller left
  // empty is null. Shoes have none.
  sizeMeasurements?: Partial<Record<Size, Partial<Record<Measurement, number>> | null>> | null;
  // The colours in stock, in the seller's order; null (or missing) for a product without colours.
  colors?: ColorOption[] | null;
  // The colours it has that are sold out (stock 0, sizeStock null), for "Notify me".
  soldOutColors?: ColorOption[];
  // Average stars from customers with a Delivered order, and how many rated.
  rating: number;
  ratingCount: number;
  // Pieces sold in Delivered orders, for the store's "Most purchased" row.
  sold: number;
  // When the store added the product (ISO date and time).
  addedAt: string | null;
  // Its video, shown among the photos on its page; null or missing when it has none.
  video?: ProductVideo | null;
};

// A product's video (backend/product_videos.py): up to 20 seconds, played without sound in
// the photo carousel, first or after the photos.
export type ProductVideo = {
  url: string;
  // The picture shown until it starts; null when the seller site couldn't make one.
  cover: string | null;
  seconds: number;
  first: boolean;
};

// One colour the product comes in, in stock: its stock (and each size's, for clothes with sizes)
// and its own photo (null: the product's photo shows).
export type ColorOption = {
  color: Color;
  stock: number;
  sizeStock: SizeStock | null;
  photo: string | null;
};

export type ProductCardItem = Product & { storeName: string };

export type ProductDetails = Product & { store: Store };

// "random" is Home's usual order; the others come from the filter sheet's Sort.
export type SortOrder = 'random' | 'priceLow' | 'priceHigh' | 'newest' | 'rating';
// The Home filter's "For": unisex products show under both.
export type Gender = 'women' | 'men';

// An empty list means "all" (no filter on that part).
export type ProductFilters = {
  sort: SortOrder;
  sizes: Size[];
  categoryIds: string[];
  // null: everyone.
  gender: Gender | null;
  minPrice: number | null;
  maxPrice: number | null;
  // Only products on sale (with a price before the sale, crossed out).
  onSale: boolean;
};

export const EMPTY_FILTERS: ProductFilters = {
  sort: 'random',
  sizes: [],
  categoryIds: [],
  gender: null,
  minPrice: null,
  maxPrice: null,
  onSale: false,
};
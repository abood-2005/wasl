import { apiGet } from '@/data/api-client';
import type { StringKey } from '@/i18n/strings';

// Mooda points (backend/customer_points.py): earned on delivered orders the customer rates,
// spent as a discount at checkout.
export type PointsChange = {
  // "spent" is minus; "returned" gives back a cancelled order's points.
  kind: 'earned' | 'spent' | 'returned';
  points: number;
  at: string;
  storeId: string;
  reference: string;
  storeName: string;
};

// Customer tiers (backend/customer_tiers.py), from delivered orders: Bronze from 1, Silver
// from 3, Gold from 7. A point is worth more the higher the tier; Gold also gets one free
// delivery a month.
export type Tier = 'bronze' | 'silver' | 'gold';

export const TIER_NAMES: Record<Tier, StringKey> = { bronze: 'tierBronze', silver: 'tierSilver', gold: 'tierGold' };

export type PointsInfo = {
  balance: number;
  valueIqd: number;
  // The rules, from the server: 5 points for each 1,000 IQD, 1 point = 10 IQD, and a
  // coupon and points together at most 50% of the products' price.
  pointsPer1000Iqd: number;
  // One order earns at most this many; missing from an older API.
  mostPointsPerOrder?: number;
  // What a point is worth now, at the customer's tier.
  iqdPerPoint: number;
  tier: Tier | null;
  deliveredOrders: number;
  nextTier: Tier | null;
  ordersToNextTier: number;
  tierValues: Record<Tier, number>;
  tierOrders: Record<Tier, number>;
  // 1 while a Gold customer's free delivery of this month is unused.
  goldDeliveryLeft: number;
  mostDiscountPercent: number;
  history: PointsChange[];
};

export async function fetchPoints(token: string): Promise<PointsInfo> {
  return apiGet<PointsInfo>('/api/customer/points', {}, token);
}

// The points an order would use: as many as fit under the discount limit (the server works
// it out the same way, backend/loyalty_points.py points_to_use).
export function pointsToUse(info: PointsInfo, subtotal: number, couponDiscount: number): number {
  const room = Math.floor((subtotal * info.mostDiscountPercent) / 100) - couponDiscount;
  return Math.max(0, Math.min(info.balance, Math.floor(room / info.iqdPerPoint)));
}

// The points an order earns when it is rated: so many for each 1,000 IQD of its products' price,
// up to the most one order can earn (backend/loyalty_points.py points_for).
export function pointsFor(productsValue: number, info: PointsInfo): number {
  const points = Math.floor((Math.max(0, productsValue) * info.pointsPer1000Iqd) / 1000);
  return Math.min(points, info.mostPointsPerOrder ?? Infinity);
}

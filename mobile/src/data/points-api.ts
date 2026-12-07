import { apiGet } from '@/data/api-client';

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

export type PointsInfo = {
  balance: number;
  valueIqd: number;
  // The rules, from the server: 5 points for each 1,000 IQD, 1 point = 10 IQD, and a
  // coupon and points together at most 50% of the products' price.
  pointsPer1000Iqd: number;
  iqdPerPoint: number;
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

// The points an order earns when it is rated: 5 for each 1,000 IQD of its products' price.
export function pointsFor(productsValue: number, pointsPer1000Iqd = 5): number {
  return Math.floor((Math.max(0, productsValue) * pointsPer1000Iqd) / 1000);
}

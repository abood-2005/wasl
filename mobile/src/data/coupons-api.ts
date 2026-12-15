import { apiGet, apiSend } from '@/data/api-client';

// Coupon codes on the Wasl API (backend/customer_coupons.py): made by a store for its own
// products, or by Mooda for every store or chosen ones. The code is checked here when the
// customer adds it, and again by the API when the order is placed.

export type Coupon = {
  code: string;
  // 'percent' takes `value` percent off the products; 'amount' takes `value` IQD off.
  kind: 'percent' | 'amount';
  value: number;
  // The most a percent coupon takes off, if it has a limit.
  maxDiscount: number | null;
  // The products must cost at least this much (IQD, before delivery).
  minOrder: number;
};

type ApiCoupon = Coupon & { discount: number; endsAt: string | null };

// What the coupon takes off these products, worked out like the API does: never more than its
// limit or the products' price, and never the delivery fee.
export function couponDiscount(coupon: Coupon, subtotal: number): number {
  const off = coupon.kind === 'percent' ? Math.floor((subtotal * coupon.value) / 100) : coupon.value;
  return Math.min(off, coupon.maxDiscount ?? off, subtotal);
}

// Checks a code for this store's products. Rejects with an ApiError with a `code` (such as
// 'coupon_expired') when it can't be used; order-problems.ts says why to the customer.
export async function checkCoupon(token: string, storeId: string, code: string, subtotal: number): Promise<Coupon> {
  const coupon = (await apiSend<ApiCoupon>('/api/customer/coupons/check', {
    method: 'POST',
    body: { storeId, code: code.trim(), subtotal },
    token,
  })) as ApiCoupon;
  return {
    code: coupon.code,
    kind: coupon.kind,
    value: coupon.value,
    maxDiscount: coupon.maxDiscount,
    minOrder: coupon.minOrder,
  };
}
// The customer's own first-order code (backend/first_order_nudge.py), sent in a reminder 3
// days after signing up without ordering; null when there's none or it can't be used any more.
export type FirstOrderCoupon = Coupon & { endsAt: string };

export async function fetchFirstOrderCoupon(token: string): Promise<FirstOrderCoupon | null> {
  return apiGet<FirstOrderCoupon | null>('/api/customer/first-order-coupon', {}, token);
}

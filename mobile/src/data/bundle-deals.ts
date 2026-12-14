import type { BundleDeal } from '@/data/types';

// A store's bundle deals, worked out the same way as the API (backend/bundle_deals.py), so
// the cart and checkout show the discount the order will get.

export type BundleLine = {
  productId: string;
  price: number;
  quantity: number;
  // At a flash sale price: these pieces don't count and get no bundle discount.
  flashSale: boolean;
};

export type ReachedBundle = {
  dealId: string;
  minPieces: number;
  percent: number;
  pieces: number;
  discount: number;
};

// The deal a product belongs to: one that names it, else the store's all-products deal.
export function dealFor(productId: string, deals: BundleDeal[] | undefined): BundleDeal | null {
  if (!deals) return null;
  return (
    deals.find((deal) => deal.productIds?.includes(productId)) ??
    deals.find((deal) => deal.productIds === null) ??
    null
  );
}

type Group = { deal: BundleDeal; pieces: number; amount: number };

function groups(lines: BundleLine[], deals: BundleDeal[] | undefined): Group[] {
  const found = new Map<string, Group>();
  for (const line of lines) {
    if (line.flashSale) continue;
    const deal = dealFor(line.productId, deals);
    if (!deal) continue;
    const group = found.get(deal.id) ?? { deal, pieces: 0, amount: 0 };
    group.pieces += line.quantity;
    group.amount += line.price * line.quantity;
    found.set(deal.id, group);
  }
  return [...found.values()];
}

// The deals the lines reach, each with its discount.
export function bundleDiscounts(lines: BundleLine[], deals: BundleDeal[] | undefined): ReachedBundle[] {
  return groups(lines, deals)
    .filter((group) => group.pieces >= group.deal.minPieces)
    .map(({ deal, pieces, amount }) => ({
      dealId: deal.id,
      minPieces: deal.minPieces,
      percent: deal.percent,
      pieces,
      discount: Math.floor((amount * deal.percent) / 100),
    }));
}

// The deal the lines are closest to reaching: how many more pieces it needs.
export function nextBundle(
  lines: BundleLine[],
  deals: BundleDeal[] | undefined,
): { missing: number; percent: number } | null {
  const waiting = groups(lines, deals)
    .filter((group) => group.pieces < group.deal.minPieces)
    .map((group) => ({ missing: group.deal.minPieces - group.pieces, percent: group.deal.percent }))
    .sort((a, b) => a.missing - b.missing || b.percent - a.percent);
  return waiting[0] ?? null;
}

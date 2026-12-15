import type { NewAddress } from '@/checkout/addresses-context';
import { apiGet, apiSend, photoUrl } from '@/data/api-client';
import { isColor, type Color } from '@/data/colors';
import type { Size } from '@/data/types';
import { announcementOfThisVisit } from '@/notifications/announcement-visit';
import type { NewRating, Order, OrderExchange, OrderRating, OrderStatus } from '@/orders/orders-context';

// The customer's orders on the Wasl API (backend/customer_orders.py). Every call needs the
// signed-in customer's token.

// The seller site's statuses, as the app names them.
const STATUSES: Record<string, OrderStatus> = {
  New: 'pending',
  Confirmed: 'confirmed',
  'With courier': 'onTheWay',
  Delivered: 'delivered',
  Cancelled: 'cancelled',
};

type ApiAddress = {
  governorateId: string | null;
  regionId: string | null;
  street: string;
  landmark: string;
  location: { latitude: number; longitude: number } | null;
  placeName: string | null;
};

export type ApiOrder = {
  reference: string;
  // When each step happened (backend/customer_orders.py status_times); missing from an
  // older API.
  statusTimes?: Partial<Record<OrderStatus, string | null>>;
  storeId: string;
  storeName: string;
  storePhotoUrl: string | null;
  status: string;
  lines: {
    productId: string;
    name: string;
    size: Size | null;
    // Missing on orders from before colours.
    color?: string | null;
    quantity: number;
    priceIqd: number;
    photoUrl?: string | null;
  }[];
  // The products' price before the coupon; total = subtotal - discount + deliveryFee.
  subtotal: number;
  discount: number;
  // The store's bundle deals; missing on answers from before them.
  bundleDiscount?: number;
  couponCode: string | null;
  // Mooda points (backend/loyalty_points.py); missing on orders from before them.
  pointsUsed?: number;
  pointsDiscount?: number;
  pointsEarned?: number;
  deliveryFee: number;
  // The store's free delivery offer made deliveryFee 0; missing on answers from before it.
  freeDelivery?: boolean;
  total: number;
  // What the store reads.
  address: string;
  addressDetails: ApiAddress | null;
  createdAt: string;
  addressChangedAt: string | null;
  cancelledAt: string | null;
  rating: OrderRating | null;
  // Missing on answers from before exchanges.
  exchange?: OrderExchange | null;
  exchangeUntil?: string | null;
};

// What each line of a delivered order can be exchanged for now (sizes and colours in stock).
export type ExchangeOptions = {
  until: string;
  deliveryFeeIqd: number;
  lines: {
    line: number;
    productId: string;
    name: string;
    size: string | null;
    color: string | null;
    quantity: number;
    photoUrl: string | null;
    options: { size: string | null; color: string | null }[];
  }[];
};

export type ExchangeRequest = {
  items: { line: number; quantity: number; size: string | null; color: string | null }[];
  note: string;
};

// What the app sends for an order's address: what the store reads, and the address itself.
export type OrderAddress = { text: string; details: NewAddress };

export type PlaceOrderRequest = {
  // A new one for each order; sending the same one again gets the same order, never a second.
  requestId: string;
  storeId: string;
  lines: {
    productId: string;
    size: Size | null;
    color: Color | null;
    quantity: number;
    // Added to the cart from this event's page.
    eventId?: string;
  }[];
  address: OrderAddress;
  // The products' total the customer saw (before the coupon); the API refuses the order when
  // prices changed since.
  expectedSubtotal: number;
  // The delivery fee the customer saw (0 with free delivery); the API refuses the order when
  // it is different now.
  expectedDeliveryFee?: number;
  // One coupon per order; the API checks it again and works out the discount itself.
  couponCode?: string;
  // Use the customer's Mooda points; the API works out how many fit.
  usePoints?: boolean;
  // The bundle deals' discount the customer saw; the API refuses the order when it is
  // different now.
  expectedBundleDiscount?: number;
};

function toAddress(details: ApiAddress | null, text: string): NewAddress {
  if (!details) return { street: text, landmark: '' };
  return {
    governorateId: details.governorateId ?? undefined,
    regionId: details.regionId ?? undefined,
    street: details.street,
    landmark: details.landmark,
    location: details.location ?? undefined,
    placeName: details.placeName ?? undefined,
  };
}

export function toOrder(order: ApiOrder): Order {
  return {
    reference: order.reference,
    storeId: order.storeId,
    storeName: order.storeName,
    storePhoto: photoUrl(order.storePhotoUrl),
    lines: order.lines.map((line) => ({
      productId: line.productId,
      name: line.name,
      photo: photoUrl(line.photoUrl ?? null),
      size: line.size,
      color: isColor(line.color) ? line.color : null,
      quantity: line.quantity,
      price: line.priceIqd,
    })),
    subtotal: order.subtotal,
    discount: order.discount || undefined,
    bundleDiscount: order.bundleDiscount || undefined,
    couponCode: order.couponCode ?? undefined,
    pointsUsed: order.pointsUsed || undefined,
    pointsDiscount: order.pointsDiscount || undefined,
    pointsEarned: order.pointsEarned || undefined,
    deliveryFee: order.deliveryFee,
    freeDelivery: order.freeDelivery || undefined,
    total: order.total,
    address: toAddress(order.addressDetails, order.address),
    addressChangedAt: order.addressChangedAt ?? undefined,
    cancelledAt: order.cancelledAt ?? undefined,
    rating: order.rating ? { ...order.rating, photoUrl: photoUrl(order.rating.photoUrl ?? null) } : undefined,
    exchange: order.exchange ?? undefined,
    exchangeUntil: order.exchangeUntil ?? undefined,
    status: STATUSES[order.status] ?? 'pending',
    createdAt: order.createdAt,
    statusTimes: toStatusTimes(order.statusTimes),
  };
}

function toStatusTimes(times: ApiOrder['statusTimes']): Order['statusTimes'] {
  const result: Partial<Record<OrderStatus, string>> = {};
  for (const [status, at] of Object.entries(times ?? {})) {
    if (typeof at === 'string' && !Number.isNaN(Date.parse(at))) result[status as OrderStatus] = at;
  }
  return result;
}

// The address as the API wants it: every part named, null for the ones it doesn't have.
function addressBody({ text, details }: OrderAddress) {
  return {
    text,
    details: {
      governorateId: details.governorateId ?? null,
      regionId: details.regionId ?? null,
      street: details.street,
      landmark: details.landmark,
      location: details.location ?? null,
      placeName: details.placeName ?? null,
    },
  };
}

function orderPath(order: Pick<Order, 'storeId' | 'reference'>) {
  return `/api/customer/orders/${encodeURIComponent(order.storeId)}/${encodeURIComponent(order.reference)}`;
}

// The customer's orders, newest first.
export async function fetchMyOrders(token: string): Promise<Order[]> {
  return (await apiGet<ApiOrder[]>('/api/customer/orders', {}, token)).map(toOrder);
}

export async function placeOrder(token: string, request: PlaceOrderRequest): Promise<Order> {
  const order = await apiSend<ApiOrder>('/api/customer/orders', {
    method: 'POST',
    body: {
      ...request,
      address: addressBody(request.address),
      // The announcement whose tap opened this visit, if any (admin Announcement results).
      announcementId: announcementOfThisVisit(),
    },
    token,
  });
  return toOrder(order as ApiOrder);
}

// Deletes the rating's photo for good; the stars and comment stay.
export async function deleteRatingPhoto(token: string, order: Order): Promise<Order> {
  return toOrder(
    (await apiSend<ApiOrder>(`${orderPath(order)}/rating/photo`, { method: 'DELETE', token })) as ApiOrder,
  );
}

export async function fetchExchangeOptions(token: string, order: Order): Promise<ExchangeOptions> {
  const options = await apiGet<ExchangeOptions>(`${orderPath(order)}/exchange-options`, {}, token);
  return { ...options, lines: options.lines.map((line) => ({ ...line, photoUrl: photoUrl(line.photoUrl) })) };
}

export async function requestExchange(token: string, order: Order, request: ExchangeRequest): Promise<Order> {
  return toOrder(
    (await apiSend<ApiOrder>(`${orderPath(order)}/exchange`, { method: 'POST', body: request, token })) as ApiOrder,
  );
}

export async function withdrawExchange(token: string, order: Order): Promise<Order> {
  return toOrder((await apiSend<ApiOrder>(`${orderPath(order)}/exchange`, { method: 'DELETE', token })) as ApiOrder);
}

export async function cancelOrder(token: string, order: Order): Promise<Order> {
  return toOrder((await apiSend<ApiOrder>(`${orderPath(order)}/cancel`, { method: 'POST', token })) as ApiOrder);
}

// `expectedDeliveryFee`: the fee the customer saw. When the new address is in a governorate
// with another fee, the API answers delivery_fee_changed with it (details.deliveryFee) until
// the customer has agreed to it.
export async function changeOrderAddress(
  token: string,
  order: Order,
  address: OrderAddress,
  expectedDeliveryFee: number,
): Promise<Order> {
  const changed = await apiSend<ApiOrder>(`${orderPath(order)}/address`, {
    method: 'PUT',
    body: { ...addressBody(address), expectedDeliveryFee },
    token,
  });
  return toOrder(changed as ApiOrder);
}

export async function rateOrder(
  token: string,
  order: Order,
  rating: NewRating,
): Promise<Order> {
  // A photo takes longer to send on a slow connection.
  const rated = await apiSend<ApiOrder>(`${orderPath(order)}/rating`, {
    method: 'POST',
    body: rating,
    token,
    timeout: rating.photo ? 60000 : undefined,
  });
  return toOrder(rated as ApiOrder);
}
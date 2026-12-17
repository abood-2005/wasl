import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useEffectEvent, useState, type ReactNode } from 'react';
import { Alert, Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { track } from '@/analytics/analytics';
import { useAuth } from '@/auth/auth-context';
import { useCart, type CartItem } from '@/cart/cart-context';
import { eventOfPick } from '@/cart/event-picks';
import { useAddresses, type NewAddress } from '@/checkout/addresses-context';
import {
  AddressChoices,
  AddressFields,
  AddressMissing,
  addressText,
  completeAddress,
  EMPTY_DRAFT,
  LabelPicker,
  NEW_ADDRESS,
  type AddressDraft,
} from '@/components/address-form';
import CouponBox from '@/components/coupon-box';
import ErrorState from '@/components/error-state';
import MarkLoader from '@/components/mark-loader';
import { formatOrderDate } from '@/components/order-status';
import ReceiptPrinter, { ReceiptRow, ReceiptRule, ReceiptText } from '@/components/receipt-printer';
import StoreClosed from '@/components/store-closed';
import { ApiError } from '@/data/api-client';
import { bundleDiscounts } from '@/data/bundle-deals';
import { fetchCheckoutInfo, type CheckoutInfo } from '@/data/checkout-api';
import { couponDiscount, type Coupon } from '@/data/coupons-api';
import { COLOR_LABELS } from '@/data/colors';
import { fetchPoints, pointsToUse, type PointsInfo } from '@/data/points-api';
import { fetchCartProducts } from '@/data/products-api';
import { piecesLeft } from '@/data/stock';
import { sizeLabel } from '@/data/size-labels';
import type { ProductDetails } from '@/data/types';
import { orderProblem } from '@/orders/order-problems';
import { orderAnswered, requestIdFor } from '@/orders/pending-order';
import { useOrders, type Order } from '@/orders/orders-context';
import { SECTION } from '@/constants/colors';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { useGlassTop } from '@/utils/glass-header';
import { randomId } from '@/utils/random-id';

// After these, the page loads the cart's products again, so it shows the new stock and prices.
const RELOAD_AFTER = [
  'not_enough_stock',
  'prices_changed',
  'product_unavailable',
  'delivery_fee_changed',
  'bundle_changed',
  'flash_sale_limit',
];

type Line = {
  item: CartItem;
  product: ProductDetails;
  available: number;
};

// A white rounded box with a heading, used for each part of the page.
function Section({ title, children }: { title: string; children: ReactNode }) {
  const { colors } = useSettings();
  return (
    <View style={[styles.section, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <Text style={[styles.sectionTitle, { color: colors.text, textAlign: 'left' }]}>{title}</Text>
      {children}
    </View>
  );
}

export default function CheckoutScreen() {
  const { storeId } = useLocalSearchParams<{ storeId: string }>();
  const { colors, language, t } = useSettings();
  // The on/off switches: dark green when on and the muted brown when off, so both show
  // clearly on the white card (the default off colour is almost white).
  const switchColors = {
    trackColor: { false: colors.muted, true: SECTION },
    thumbColor: '#FFFFFF',
    ios_backgroundColor: colors.muted,
  };
  const { items, removeItem } = useCart();
  const { addresses, addAddress } = useAddresses();
  const { placeOrder } = useOrders();
  const { customer } = useAuth();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();

  useEffect(() => {
    if (storeId) track('checkout_started', { store_id: storeId });
  }, [storeId]);

  const [info, setInfo] = useState<CheckoutInfo | null>(null);
  const [products, setProducts] = useState<Record<string, ProductDetails>>({});
  const [loading, setLoading] = useState(true);
  // A saved address's id, NEW_ADDRESS, or null for "the newest saved address, else a new one".
  const [addressChoice, setAddressChoice] = useState<string | null>(null);
  const [draft, setDraft] = useState<AddressDraft>(EMPTY_DRAFT);
  const [saveAddress, setSaveAddress] = useState(true);
  // One coupon per order, checked by the API when added and again when the order is placed.
  const [coupon, setCoupon] = useState<Coupon | null>(null);
  // The customer's Mooda points, and whether to use them on this order.
  const [points, setPoints] = useState<PointsInfo | null>(null);
  const [usePoints, setUsePoints] = useState(false);
  // Sent with the order; the same one again when the customer tries again after a failure,
  // so an order that did reach the store (only its answer was lost) isn't placed twice.
  const [requestId] = useState(randomId);
  // While the order is being sent the receipt printer says so; once the API answers it
  // prints the receipt (answer), then the next steps show (placed).
  const [sending, setSending] = useState(false);
  const [answer, setAnswer] = useState<Order | null>(null);
  const [placed, setPlaced] = useState<Order | null>(null);
  const [failed, setFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);

  // The products in the cart; looked up once when the page opens (and on Try again).
  const cartProductIds = useEffectEvent(() => [...new Set(items.map((item) => item.productId))]);
  useEffect(() => {
    let current = true;
    const ids = cartProductIds();
    setFailed(false);
    Promise.all([fetchCheckoutInfo(), fetchCartProducts(ids)])
      .then(([checkoutInfo, list]) => {
        if (!current) return;
        setInfo(checkoutInfo);
        setProducts(Object.fromEntries(list.map((product) => [product.id, product])));
        setLoading(false);
      })
      .catch(() => {
        if (!current) return;
        setFailed(true);
        setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [attempt]);

  useEffect(() => {
    if (!customer) return;
    let current = true;
    fetchPoints(customer.token)
      .then((found) => {
        if (current) setPoints(found);
      })
      // Without them, the order is placed without points.
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [customer, attempt]);

  if (sending) {
    return <OrderReceipt order={answer} printed={placed !== null} onPrinted={() => setPlaced(answer)} />;
  }

  if (failed) {
    return <ErrorState fill onRetry={() => setAttempt((n) => n + 1)} />;
  }

  if (loading || !info) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <MarkLoader />
      </View>
    );
  }

  // This store's lines only; the other stores stay in the cart for their own checkout.
  const lines: Line[] = items.flatMap((item) => {
    const product = products[item.productId];
    if (!product || product.store.id !== storeId) return [];
    const available = piecesLeft(product, item.size, item.color);
    return [{ item, product, available }];
  });

  if (lines.length === 0) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <Text style={[styles.message, { color: colors.muted }]}>{t('nothingToCheckout')}</Text>
        <Pressable onPress={() => router.back()} hitSlop={8}>
          <Text style={[styles.link, { color: colors.tint }]}>{t('goBack')}</Text>
        </Pressable>
      </View>
    );
  }

  const store = lines[0].product.store;
  const choice = addressChoice ?? addresses[0]?.id ?? NEW_ADDRESS;
  const savedAddress = addresses.find((address) => address.id === choice) ?? null;
  const address: NewAddress | null = choice === NEW_ADDRESS ? completeAddress(draft) : savedAddress;

  // The store's fee for the address's governorate, or its default fee; a store that hasn't
  // set one can't take orders yet. The API works it out the same way when the order is placed.
  const governorateFee = address?.governorateId ? store.deliveryFees?.[address.governorateId] : undefined;
  const deliveryFee = store.deliveryFee === null ? null : (governorateFee ?? store.deliveryFee);
  const subtotal = lines.reduce((sum, line) => sum + line.product.price * line.item.quantity, 0);
  // The store's bundle deals come off first; the coupon, points and free delivery then work
  // on the price after them, as in the API.
  const bundles = store.paused
    ? []
    : bundleDiscounts(
        lines.map(({ item, product }) => ({
          productId: product.id,
          price: product.price,
          quantity: item.quantity,
          flashSale: Boolean(product.flashSale),
        })),
        store.bundleDeals,
      );
  const bundleDiscount = bundles.reduce((sum, bundle) => sum + bundle.discount, 0);
  const afterBundles = subtotal - bundleDiscount;
  const discount = coupon ? couponDiscount(coupon, afterBundles) : 0;
  // As many points as fit: the coupon and the points together at most half the products' price.
  const pointsFit = points ? pointsToUse(points, afterBundles, discount) : 0;
  const pointsUsed = usePoints ? pointsFit : 0;
  const pointsDiscount = pointsUsed * (points?.iqdPerPoint ?? 0);
  // The store's free delivery offer: products at its minimum or more, with no coupon and no
  // points. The API decides it the same way and refuses the order if the fee it works out
  // isn't the one shown here (expectedDeliveryFee).
  const freeOffer = store.paused ? null : (store.freeDelivery ?? null);
  const reachesFree = freeOffer !== null && afterBundles >= freeOffer.minimumIqd;
  const freeDelivery =
    reachesFree && deliveryFee !== null && deliveryFee > 0 && coupon === null && pointsUsed === 0;
  // Gold's free delivery of the month (backend/customer_tiers.py): on an order that would pay
  // a fee and isn't free by the store's offer. The API decides it the same way.
  const goldDelivery =
    !freeDelivery && deliveryFee !== null && deliveryFee > 0 && points?.tier === 'gold' && points.goldDeliveryLeft > 0;
  const noFee = freeDelivery || goldDelivery;
  const chargedFee = deliveryFee === null ? null : noFee ? 0 : deliveryFee;
  const total = afterBundles - discount - pointsDiscount + (chargedFee ?? 0);
  const stockReady = lines.every((line) => line.item.quantity <= line.available);
  const ready = address !== null && stockReady && deliveryFee !== null && !store.paused;

  // Sends the order to the API, which checks the stock and prices again and gives it to the store.
  function orderFailed(error: unknown) {
    setSending(false);
    track('order_failed', {
      store_id: store.id,
      reason: error instanceof ApiError ? (error.code ?? `http_${error.status}`) : 'no_connection',
    });
    const nameOf = (id: string) => products[id]?.name ?? '';
    // The coupon stopped working since it was added (used up, expired, …): it comes off, so
    // the customer can place the order without it, or try another code.
    const couponProblem = error instanceof ApiError && error.code?.startsWith('coupon_');
    if (couponProblem) setCoupon(null);
    if (error instanceof ApiError && error.status === 0) {
      // No answer came: the order may have been placed. Placing it again is safe: it is sent
      // with the same request id (orders/pending-order.ts), so it can't be placed twice.
      Alert.alert(t('orderNoAnswerTitle'), t('orderNoAnswer'));
      return;
    }
    Alert.alert(
      t('orderFailedTitle'),
      orderProblem(error, t, nameOf) + (couponProblem ? `\n\n${t('couponRemoved')}` : ''),
    );
    if (error instanceof ApiError && error.code && RELOAD_AFTER.includes(error.code)) {
      setAttempt((n) => n + 1);
    }
  }

  async function submit() {
    if (!ready || !address || !info) return;
    setSending(true);
    const request = {
      requestId,
      storeId: store.id,
      lines: lines.map(({ item }) => ({
        productId: item.productId,
        size: item.size,
        color: item.color,
        quantity: item.quantity,
        // Added to the cart from an event's page (admin event orders).
        eventId: eventOfPick(item.productId),
      })),
      address: { text: addressText(address, info.governorates, language, t('pinnedLocation')), details: address },
      expectedSubtotal: subtotal,
      expectedDeliveryFee: chargedFee ?? undefined,
      couponCode: coupon?.code,
      usePoints: pointsUsed > 0,
      expectedBundleDiscount: bundleDiscount,
    };
    // The same cart sent again after a lost answer (even after the app closed) keeps its id.
    request.requestId = await requestIdFor(JSON.stringify({ storeId: store.id, lines: request.lines }), requestId);
    let order: Order;
    try {
      order = await placeOrder(request);
    } catch (error) {
      orderFailed(error);
      return;
    }
    orderAnswered();
    if (choice === NEW_ADDRESS && saveAddress) addAddress(address);
    track('order_placed', {
      store_id: store.id,
      line_count: lines.length,
      item_quantity: lines.reduce((count, line) => count + line.item.quantity, 0),
      total,
      has_coupon: coupon !== null,
      points_used: pointsUsed,
    });
    for (const line of lines) {
      removeItem(line.item);
    }
    setAnswer(order);
  }

  return (
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      <ScrollView
        contentContainerStyle={[styles.content, { paddingTop: 16 + top }]}
        scrollIndicatorInsets={{ top }}
        keyboardShouldPersistTaps="handled">
        <Section title={t('yourOrder')}>
          <View style={styles.storeRow}>
            <Image source={store.photo} style={styles.storePhoto} contentFit="cover" />
            <Text numberOfLines={1} style={[styles.storeName, { color: colors.text, textAlign: 'left' }]}>
              {store.name}
            </Text>
          </View>
          {lines.map(({ item, product, available }) => (
            <View key={`${product.id}-${item.size ?? ''}-${item.color ?? ''}`} style={styles.line}>
              <Image
                source={product.colors?.find((option) => option.color === item.color)?.photo ?? product.photo}
                style={[styles.linePhoto, { backgroundColor: colors.surface }]}
              />
              <View style={styles.lineInfo}>
                <Text numberOfLines={1} style={[styles.lineName, { color: colors.text, textAlign: 'left' }]}>
                  {product.name}
                </Text>
                <Text style={[styles.lineDetail, { color: colors.muted, textAlign: 'left' }]}>
                  {item.color ? `${t(COLOR_LABELS[item.color])} · ` : ''}
                  {item.size ? `${sizeLabel(item.size, t)} · ` : ''}×{item.quantity}
                </Text>
                {item.quantity > available && (
                  <Text style={[styles.lineDetail, { color: colors.danger, textAlign: 'left' }]}>
                    {available === 0 ? t('soldOut') : t('onlyLeft').replace('{n}', String(available))}
                  </Text>
                )}
              </View>
              <Text style={[styles.linePrice, { color: colors.text }]}>
                {formatPrice(product.price * item.quantity, t('currency'))}
              </Text>
            </View>
          ))}
        </Section>

        <Section title={t('deliveryAddress')}>
          <AddressChoices
            addresses={addresses}
            governorates={info.governorates}
            choice={choice}
            onChoose={setAddressChoice}
          />
          {choice === NEW_ADDRESS && (
            <>
              <AddressFields governorates={info.governorates} draft={draft} onChange={setDraft} />
              <View style={styles.switchRow}>
                <Text style={[styles.switchLabel, { color: colors.text, textAlign: 'left' }]}>{t('saveAddress')}</Text>
                <Switch value={saveAddress} onValueChange={setSaveAddress} {...switchColors} />
              </View>
              {saveAddress && <LabelPicker label={draft.label} onChange={(label) => setDraft({ ...draft, label })} />}
            </>
          )}
        </Section>

        <Section title={t('payment')}>
          <View style={styles.payRow}>
            <Ionicons name="cash-outline" size={24} color={colors.tint} />
            <View style={styles.payText}>
              <Text style={[styles.payTitle, { color: colors.text, textAlign: 'left' }]}>{t('cashOnDelivery')}</Text>
              <Text style={[styles.payHint, { color: colors.muted, textAlign: 'left' }]}>{t('cashHint')}</Text>
            </View>
          </View>
        </Section>

        <Section title={t('couponCode')}>
          <CouponBox storeId={store.id} subtotal={afterBundles} coupon={coupon} onChange={setCoupon} />
        </Section>

        {points && points.balance > 0 && (
          <Section title={t('moodaPoints')}>
            <View style={styles.pointsRow}>
              <View style={styles.pointsText}>
                <Text style={[styles.pointsTitle, { color: colors.text, textAlign: 'left' }]}>{t('usePoints')}</Text>
                <Text style={[styles.totalLabel, { color: colors.muted, textAlign: 'left' }]}>
                  {pointsFit > 0
                    ? t('usePointsHint')
                        .replace('{n}', pointsFit.toLocaleString('en-US'))
                        .replace('{price}', formatPrice(pointsFit * points.iqdPerPoint, t('currency')))
                    : t('pointsNoRoom').replace('{n}', String(points.mostDiscountPercent))}
                </Text>
                <Text style={[styles.totalLabel, { color: colors.muted, textAlign: 'left' }]}>
                  {t('pointsYouHave').replace('{n}', points.balance.toLocaleString('en-US'))}
                </Text>
              </View>
              <Switch
                value={pointsUsed > 0}
                onValueChange={setUsePoints}
                disabled={pointsFit === 0}
                accessibilityLabel={t('usePoints')}
                {...switchColors}
              />
            </View>
          </Section>
        )}

        <Section title={t('total')}>
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('subtotal')}</Text>
            <Text style={[styles.totalValue, { color: colors.text }]}>{formatPrice(subtotal, t('currency'))}</Text>
          </View>
          {bundles.map((bundle) => (
            <View key={bundle.dealId} style={styles.totalRow}>
              <Text style={[styles.totalLabel, { color: colors.muted }]}>
                {t('bundleDiscount').replace('{percent}', String(bundle.percent))}
              </Text>
              <Text style={[styles.totalValue, { color: colors.tint }]}>
                −{formatPrice(bundle.discount, t('currency'))}
              </Text>
            </View>
          ))}
          {coupon && discount > 0 && (
            <View style={styles.totalRow}>
              <Text style={[styles.totalLabel, { color: colors.muted }]}>
                {t('discount')} ({coupon.code})
              </Text>
              <Text style={[styles.totalValue, { color: colors.tint }]}>−{formatPrice(discount, t('currency'))}</Text>
            </View>
          )}
          {pointsDiscount > 0 && (
            <View style={styles.totalRow}>
              <Text style={[styles.totalLabel, { color: colors.muted }]}>
                {t('pointsDiscount').replace('{n}', pointsUsed.toLocaleString('en-US'))}
              </Text>
              <Text style={[styles.totalValue, { color: colors.tint }]}>
                −{formatPrice(pointsDiscount, t('currency'))}
              </Text>
            </View>
          )}
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('deliveryFee')}</Text>
            {noFee ? (
              <View style={styles.freeFee}>
                <Text style={[styles.totalLabel, styles.struck, { color: colors.muted }]}>
                  {formatPrice(deliveryFee ?? 0, t('currency'))}
                </Text>
                <Text style={[styles.totalValue, { color: colors.tint }]}>{t('free')}</Text>
              </View>
            ) : (
              <Text style={[styles.totalValue, { color: colors.text }]}>
                {deliveryFee === null ? '—' : formatPrice(deliveryFee, t('currency'))}
              </Text>
            )}
          </View>
          {goldDelivery && (
            <Text style={[styles.totalLabel, { color: colors.tint, textAlign: 'left' }]}>{t('goldFreeDelivery')}</Text>
          )}
          {freeOffer && !noFee && deliveryFee !== null && (
            <Text style={[styles.totalLabel, { color: colors.muted, textAlign: 'left' }]}>
              {reachesFree
                ? t('freeDeliveryNotWithDiscounts')
                : t('freeDeliveryAddMore').replace(
                    '{price}',
                    formatPrice(freeOffer.minimumIqd - afterBundles, t('currency')),
                  )}
            </Text>
          )}
          {store.paused ? (
            <StoreClosed store={store} />
          ) : (
            deliveryFee === null && (
              <Text style={[styles.totalLabel, { color: colors.danger, textAlign: 'left' }]}>{t('storeNotReady')}</Text>
            )
          )}
          <View style={[styles.divider, { backgroundColor: colors.border }]} />
          <View style={styles.totalRow}>
            <Text style={[styles.grandLabel, { color: colors.text }]}>{t('total')}</Text>
            <Text style={[styles.grandValue, { color: colors.text }]}>{formatPrice(total, t('currency'))}</Text>
          </View>
        </Section>
      </ScrollView>

      <View
        style={[
          styles.footer,
          { borderColor: colors.border, backgroundColor: colors.background, paddingBottom: insets.bottom + 12 },
        ]}>
        {choice === NEW_ADDRESS && <AddressMissing draft={draft} />}
        <Pressable
          onPress={submit}
          disabled={!ready}
          style={[styles.button, { backgroundColor: ready ? colors.tint : colors.surface }]}>
          <Text style={[styles.buttonText, !ready && { color: colors.muted }]}>
            {t('placeOrder')} · {formatPrice(total, t('currency'))}
          </Text>
        </Pressable>
      </View>
    </View>
  );
}

// While the order is sent, and after: a little receipt printer (components/receipt-printer.tsx)
// says it is placing the order, then prints the order's receipt, then shows what to do next.
function OrderReceipt({ order, printed, onPrinted }: { order: Order | null; printed: boolean; onPrinted: () => void }) {
  const { colors, language, t } = useSettings();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const stage = !order ? 'processing' : printed ? 'complete' : 'printing';
  const price = (amount: number) => formatPrice(amount, t('currency'));

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[
        styles.receiptContent,
        // Below the glass bar on iOS 26; elsewhere as before.
        { paddingTop: (top || insets.top) + 24, paddingBottom: insets.bottom + 32 },
      ]}>
      <ReceiptPrinter
        stage={stage}
        onPrinted={onPrinted}
        screen={
          order ? (
            <View style={styles.receiptScreen}>
              <Text numberOfLines={1} style={styles.receiptScreenText}>
                {order.storeName}
              </Text>
              <Text style={[styles.receiptScreenText, styles.receiptScreenTotal]}>{price(order.total)}</Text>
            </View>
          ) : null
        }
        paper={
          order ? (
            <>
              <ReceiptText center bold>
                MOODA · مودة
              </ReceiptText>
              <ReceiptText center>{order.storeName}</ReceiptText>
              <ReceiptText center muted>
                {order.reference} · {formatOrderDate(order, language)}
              </ReceiptText>
              <ReceiptRule />
              {order.lines.map((line, index) => (
                <ReceiptRow
                  key={`${line.productId}-${index}`}
                  label={`${line.name} ×${line.quantity}`}
                  value={price(line.price * line.quantity)}
                />
              ))}
              <ReceiptRule />
              <ReceiptRow label={t('subtotal')} value={price(order.subtotal)} />
              {order.discount ? (
                <ReceiptRow
                  label={order.couponCode ? `${t('discount')} (${order.couponCode})` : t('discount')}
                  value={`-${price(order.discount)}`}
                />
              ) : null}
              {order.pointsDiscount ? (
                <ReceiptRow
                  label={t('pointsDiscount').replace('{n}', (order.pointsUsed ?? 0).toLocaleString('en-US'))}
                  value={`-${price(order.pointsDiscount)}`}
                />
              ) : null}
              <ReceiptRow
                label={t('deliveryFee')}
                value={order.freeDelivery ? t('free') : price(order.deliveryFee)}
              />
              <ReceiptRow label={t('total')} value={price(order.total)} bold />
              <ReceiptRule />
              <ReceiptText center muted>
                {t('receiptThanks')}
              </ReceiptText>
            </>
          ) : null
        }
      />

      {printed && order ? (
        <View style={styles.receiptActions}>
          <Text style={[styles.message, { color: colors.muted }]}>{t('orderPlacedHint')}</Text>
          <Pressable
            onPress={() => router.replace('/orders')}
            style={[styles.button, styles.doneButton, { backgroundColor: colors.tint }]}>
            <Text style={styles.buttonText}>{t('viewMyOrders')}</Text>
          </Pressable>
          <Pressable onPress={() => router.dismissAll()} hitSlop={8}>
            <Text style={[styles.link, { color: colors.tint }]}>{t('keepShopping')}</Text>
          </Pressable>
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 12,
    padding: 24,
  },
  message: {
    fontSize: 15,
    textAlign: 'center',
  },
  link: {
    fontSize: 16,
    fontWeight: '600',
  },
  content: {
    gap: 14,
    padding: 16,
    paddingBottom: 32,
  },
  section: {
    gap: 12,
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 16,
  },
  sectionTitle: {
    fontSize: 18,
    fontWeight: '800',
  },
  storeRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  storePhoto: {
    width: 32,
    height: 32,
    borderRadius: 16,
  },
  storeName: {
    flex: 1,
    fontSize: 16,
    fontWeight: '700',
  },
  line: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  linePhoto: {
    width: 56,
    height: 56,
    borderRadius: 14,
  },
  lineInfo: {
    flex: 1,
    gap: 2,
  },
  lineName: {
    fontSize: 15,
    fontWeight: '600',
  },
  lineDetail: {
    fontSize: 13,
  },
  linePrice: {
    fontSize: 15,
    fontWeight: '700',
  },
  switchRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginTop: 8,
  },
  switchLabel: {
    flex: 1,
    fontSize: 15,
  },
  payRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  payText: {
    flex: 1,
    gap: 2,
  },
  payTitle: {
    fontSize: 15,
    fontWeight: '600',
  },
  payHint: {
    fontSize: 13,
  },
  pointsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  pointsText: {
    flex: 1,
    gap: 2,
  },
  pointsTitle: {
    fontSize: 16,
    fontWeight: '600',
  },
  totalRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
  totalLabel: {
    fontSize: 15,
  },
  totalValue: {
    fontSize: 15,
    fontWeight: '600',
  },
  freeFee: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  struck: {
    textDecorationLine: 'line-through',
  },
  divider: {
    height: StyleSheet.hairlineWidth,
  },
  grandLabel: {
    fontSize: 18,
    fontWeight: '700',
  },
  grandValue: {
    fontSize: 18,
    fontWeight: '800',
  },
  footer: {
    borderTopWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: 16,
    paddingTop: 12,
  },
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    height: 56,
    borderRadius: 28,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
  doneIcon: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 84,
    height: 84,
    borderRadius: 42,
    marginBottom: 8,
  },
  doneTitle: {
    fontSize: 26,
    fontWeight: '800',
  },
  doneReference: {
    fontSize: 20,
    fontWeight: '700',
  },
  doneButton: {
    alignSelf: 'stretch',
    marginTop: 16,
  },
  receiptContent: {
    gap: 20,
    paddingHorizontal: 16,
  },
  receiptScreen: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    gap: 12,
  },
  receiptScreenText: {
    flexShrink: 1,
    color: '#F4F3EE',
    fontSize: 15,
    fontWeight: '600',
  },
  receiptScreenTotal: {
    flexShrink: 0,
    fontWeight: '800',
  },
  receiptActions: {
    alignItems: 'center',
    gap: 12,
  },
});
import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useEffectEvent, useState, type ReactNode } from 'react';
import { Alert, Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useCart, type CartItem } from '@/cart/cart-context';
import { useAddresses, type NewAddress } from '@/checkout/addresses-context';
import {
  AddressChoices,
  AddressFields,
  addressText,
  completeAddress,
  EMPTY_DRAFT,
  NEW_ADDRESS,
  type AddressDraft,
} from '@/components/address-form';
import CouponBox from '@/components/coupon-box';
import ErrorState from '@/components/error-state';
import MarkLoader from '@/components/mark-loader';
import { ApiError } from '@/data/api-client';
import { fetchCheckoutInfo, type CheckoutInfo } from '@/data/checkout-api';
import { couponDiscount, type Coupon } from '@/data/coupons-api';
import { COLOR_LABELS } from '@/data/colors';
import { fetchCartProducts } from '@/data/products-api';
import { piecesLeft } from '@/data/stock';
import type { ProductDetails, Size } from '@/data/types';
import type { StringKey } from '@/i18n/strings';
import { orderProblem } from '@/orders/order-problems';
import { useOrders, type Order } from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { randomId } from '@/utils/random-id';

const SIZE_LABELS: Record<Size, StringKey> = {
  Small: 'sizeSmall',
  Medium: 'sizeMedium',
  Large: 'sizeLarge',
  XLarge: 'sizeXLarge',
};
// After these, the page loads the cart's products again, so it shows the new stock and prices.
const RELOAD_AFTER = ['not_enough_stock', 'prices_changed', 'product_unavailable'];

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
  const { items, removeItem } = useCart();
  const { addresses, addAddress } = useAddresses();
  const { placeOrder } = useOrders();
  const insets = useSafeAreaInsets();

  const [info, setInfo] = useState<CheckoutInfo | null>(null);
  const [products, setProducts] = useState<Record<string, ProductDetails>>({});
  const [loading, setLoading] = useState(true);
  // A saved address's id, NEW_ADDRESS, or null for "the newest saved address, else a new one".
  const [addressChoice, setAddressChoice] = useState<string | null>(null);
  const [draft, setDraft] = useState<AddressDraft>(EMPTY_DRAFT);
  const [saveAddress, setSaveAddress] = useState(true);
  // One coupon per order, checked by the API when added and again when the order is placed.
  const [coupon, setCoupon] = useState<Coupon | null>(null);
  // Sent with the order; the same one again when the customer tries again after a failure,
  // so an order that did reach the store (only its answer was lost) isn't placed twice.
  const [requestId] = useState(randomId);
  // While the order is being sent the M traces; once the API answers it fills in,
  // then "Order placed" shows.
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

  if (placed) {
    return <OrderPlaced order={placed} />;
  }

  if (sending) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <MarkLoader size={84} done={answer !== null} onFinished={() => setPlaced(answer)} />
        <Text style={[styles.message, { color: colors.muted }]}>{t('placingOrder')}</Text>
      </View>
    );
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

  // The store's own delivery fee; a store that hasn't set one can't take orders yet.
  const deliveryFee = store.deliveryFee;
  const subtotal = lines.reduce((sum, line) => sum + line.product.price * line.item.quantity, 0);
  const discount = coupon ? couponDiscount(coupon, subtotal) : 0;
  const total = subtotal - discount + (deliveryFee ?? 0);
  const stockReady = lines.every((line) => line.item.quantity <= line.available);
  const ready = address !== null && stockReady && deliveryFee !== null;

  // Sends the order to the API, which checks the stock and prices again and gives it to the store.
  function orderFailed(error: unknown) {
    setSending(false);
    const nameOf = (id: string) => products[id]?.name ?? '';
    // The coupon stopped working since it was added (used up, expired, …): it comes off, so
    // the customer can place the order without it, or try another code.
    const couponProblem = error instanceof ApiError && error.code?.startsWith('coupon_');
    if (couponProblem) setCoupon(null);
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
      })),
      address: { text: addressText(address, info.governorates, language, t('pinnedLocation')), details: address },
      expectedSubtotal: subtotal,
      couponCode: coupon?.code,
    };
    let order: Order;
    try {
      order = await placeOrder(request);
    } catch (error) {
      orderFailed(error);
      return;
    }
    if (choice === NEW_ADDRESS && saveAddress) addAddress(address);
    for (const line of lines) {
      removeItem(line.item);
    }
    setAnswer(order);
  }

  return (
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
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
                  {item.size ? `${t(SIZE_LABELS[item.size])} · ` : ''}×{item.quantity}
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
                <Switch value={saveAddress} onValueChange={setSaveAddress} trackColor={{ true: colors.tint }} />
              </View>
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
          <CouponBox storeId={store.id} subtotal={subtotal} coupon={coupon} onChange={setCoupon} />
        </Section>

        <Section title={t('total')}>
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('subtotal')}</Text>
            <Text style={[styles.totalValue, { color: colors.text }]}>{formatPrice(subtotal, t('currency'))}</Text>
          </View>
          {coupon && discount > 0 && (
            <View style={styles.totalRow}>
              <Text style={[styles.totalLabel, { color: colors.muted }]}>
                {t('discount')} ({coupon.code})
              </Text>
              <Text style={[styles.totalValue, { color: colors.tint }]}>−{formatPrice(discount, t('currency'))}</Text>
            </View>
          )}
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('deliveryFee')}</Text>
            <Text style={[styles.totalValue, { color: colors.text }]}>
              {deliveryFee === null ? '—' : formatPrice(deliveryFee, t('currency'))}
            </Text>
          </View>
          {deliveryFee === null && (
            <Text style={[styles.totalLabel, { color: colors.danger, textAlign: 'left' }]}>{t('storeNotReady')}</Text>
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

// Shown in place of the form once the order is placed.
function OrderPlaced({ order }: { order: Order }) {
  const { colors, t } = useSettings();

  return (
    <View style={[styles.center, { backgroundColor: colors.background }]}>
      <View style={[styles.doneIcon, { backgroundColor: colors.tint }]}>
        <Ionicons name="checkmark" size={44} color="#FFFFFF" />
      </View>
      <Text style={[styles.doneTitle, { color: colors.text }]}>{t('orderPlaced')}</Text>
      <Text style={[styles.doneReference, { color: colors.text }]}>{order.reference}</Text>
      <Text style={[styles.message, { color: colors.muted }]}>
        {order.storeName} · {formatPrice(order.total, t('currency'))}
      </Text>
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
});
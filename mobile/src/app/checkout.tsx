import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState, type ReactNode } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useCart, type CartItem } from '@/cart/cart-context';
import { useAddresses, type NewAddress } from '@/checkout/addresses-context';
import {
  AddressChoices,
  AddressFields,
  completeAddress,
  EMPTY_DRAFT,
  NEW_ADDRESS,
  type AddressDraft,
} from '@/components/address-form';
import { couponDiscount, fetchCheckoutInfo, type CheckoutInfo, type Coupon } from '@/data/checkout-api';
import CouponBox from '@/components/coupon-box';
import ErrorState from '@/components/error-state';
import MarkLoader from '@/components/mark-loader';
import { fetchCartProducts } from '@/data/products-api';
import type { ProductDetails, Size } from '@/data/types';
import type { StringKey } from '@/i18n/strings';
import { useOrders, type Order } from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';

const SIZE_LABELS: Record<Size, StringKey> = {
  Small: 'sizeSmall',
  Medium: 'sizeMedium',
  Large: 'sizeLarge',
  XLarge: 'sizeXLarge',
};
// Orders are kept on the phone for now, so this short wait stands in for sending the order to the store.
const SEND_TIME = 1200;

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
  const { colors, t } = useSettings();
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
  const [coupon, setCoupon] = useState<Coupon | null>(null);
  // The order being sent (the M traces), then placed ("Order placed" shows).
  const [sending, setSending] = useState<Order | null>(null);
  const [sent, setSent] = useState(false);
  const [placed, setPlaced] = useState<Order | null>(null);
  const [failed, setFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);

  // The products in the cart; looked up once when the page opens.
  useEffect(() => {
    let current = true;
    const ids = [...new Set(items.map((item) => item.productId))];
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
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the cart as it was when checkout opened (or Try again)
  }, [attempt]);

  // The M closes and fills in once the order is sent, then "Order placed" shows.
  useEffect(() => {
    if (!sending) return;
    const timer = setTimeout(() => setSent(true), SEND_TIME);
    return () => clearTimeout(timer);
  }, [sending]);

  if (placed) {
    return <OrderPlaced order={placed} />;
  }

  if (sending) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <MarkLoader size={84} done={sent} onFinished={() => setPlaced(sending)} />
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
    const available = item.size ? (product.sizeStock?.[item.size] ?? 0) : product.stock;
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

  const subtotal = lines.reduce((sum, line) => sum + line.product.price * line.item.quantity, 0);
  const discount = coupon ? couponDiscount(coupon, subtotal) : 0;
  const total = subtotal - discount + info.deliveryFee;
  const stockReady = lines.every((line) => line.item.quantity <= line.available);
  const ready = address !== null && stockReady;

  function submit() {
    if (!ready || !address) return;
    const chosen = choice === NEW_ADDRESS && saveAddress ? addAddress(address) : address;

    const order = placeOrder({
      storeId: store.id,
      storeName: store.name,
      storePhoto: store.photo,
      lines: lines.map(({ item, product }) => ({
        productId: product.id,
        name: product.name,
        photo: product.photo,
        size: item.size,
        quantity: item.quantity,
        price: product.price,
      })),
      subtotal,
      discount: coupon ? discount : undefined,
      couponCode: coupon?.code,
      deliveryFee: info?.deliveryFee ?? 0,
      total,
      address: {
        governorateId: chosen.governorateId,
        regionId: chosen.regionId,
        street: chosen.street,
        landmark: chosen.landmark,
        location: chosen.location,
        placeName: chosen.placeName,
      },
    });
    for (const line of lines) {
      removeItem(line.item.productId, line.item.size);
    }
    setSending(order);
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
            <View key={`${product.id}-${item.size ?? ''}`} style={styles.line}>
              <Image source={product.photo} style={[styles.linePhoto, { backgroundColor: colors.surface }]} />
              <View style={styles.lineInfo}>
                <Text numberOfLines={1} style={[styles.lineName, { color: colors.text, textAlign: 'left' }]}>
                  {product.name}
                </Text>
                <Text style={[styles.lineDetail, { color: colors.muted, textAlign: 'left' }]}>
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
          {coupon && (
            <View style={styles.totalRow}>
              <Text style={[styles.totalLabel, { color: colors.muted }]}>
                {t('discount')} ({coupon.code})
              </Text>
              <Text style={[styles.totalValue, { color: colors.tint }]}>
                −{formatPrice(discount, t('currency'))}
              </Text>
            </View>
          )}
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('deliveryFee')}</Text>
            <Text style={[styles.totalValue, { color: colors.text }]}>
              {formatPrice(info.deliveryFee, t('currency'))}
            </Text>
          </View>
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
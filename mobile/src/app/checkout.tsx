import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState, type ReactNode } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Switch, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useCart, type CartItem } from '@/cart/cart-context';
import { useAddresses, type Address, type NewAddress } from '@/checkout/addresses-context';
import OptionPicker from '@/components/option-picker';
import { fetchCheckoutInfo, placeNames, type CheckoutInfo } from '@/data/checkout-api';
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

const NEW_ADDRESS = 'new';

type Line = {
  item: CartItem;
  product: ProductDetails;
  available: number;
};

// A white rounded box with a heading, used for each part of the page.
function Section({ title, children }: { title: string; children: ReactNode }) {
  const { colors, isRTL } = useSettings();
  return (
    <View style={[styles.section, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <Text style={[styles.sectionTitle, { color: colors.text, textAlign: isRTL ? 'right' : 'left' }]}>{title}</Text>
      {children}
    </View>
  );
}

export default function CheckoutScreen() {
  const { storeId } = useLocalSearchParams<{ storeId: string }>();
  const { colors, isRTL, language, t } = useSettings();
  const { items, removeItem } = useCart();
  const { addresses, addAddress } = useAddresses();
  const { placeOrder } = useOrders();
  const insets = useSafeAreaInsets();
  const textAlign = isRTL ? 'right' : 'left';

  const [info, setInfo] = useState<CheckoutInfo | null>(null);
  const [products, setProducts] = useState<Record<string, ProductDetails>>({});
  const [loading, setLoading] = useState(true);
  // A saved address's id, NEW_ADDRESS, or null for "the newest saved address, else a new one".
  const [addressChoice, setAddressChoice] = useState<string | null>(null);
  const [governorateId, setGovernorateId] = useState<string | null>(null);
  const [regionId, setRegionId] = useState<string | null>(null);
  const [street, setStreet] = useState('');
  const [landmark, setLandmark] = useState('');
  const [saveAddress, setSaveAddress] = useState(true);
  const [picker, setPicker] = useState<'governorate' | 'region' | null>(null);
  const [placed, setPlaced] = useState<Order | null>(null);

  // The products in the cart; looked up once when the page opens.
  useEffect(() => {
    let current = true;
    const ids = [...new Set(items.map((item) => item.productId))];
    Promise.all([fetchCheckoutInfo(), fetchCartProducts(ids)]).then(([checkoutInfo, list]) => {
      if (!current) return;
      setInfo(checkoutInfo);
      setProducts(Object.fromEntries(list.map((product) => [product.id, product])));
      setLoading(false);
    });
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the cart as it was when checkout opened
  }, []);

  if (placed) {
    return <OrderPlaced order={placed} />;
  }

  if (loading || !info) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <ActivityIndicator color={colors.muted} />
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
  const governorates = info.governorates;
  const governorate = governorates.find((g) => g.id === governorateId) ?? null;
  const region = governorate?.regions.find((r) => r.id === regionId) ?? null;
  const choice = addressChoice ?? addresses[0]?.id ?? NEW_ADDRESS;
  const savedAddress = addresses.find((address) => address.id === choice) ?? null;

  const subtotal = lines.reduce((sum, line) => sum + line.product.price * line.item.quantity, 0);
  const total = subtotal + info.deliveryFee;
  const formComplete =
    governorate !== null && region !== null && street.trim().length >= 3 && landmark.trim().length >= 2;
  const addressReady = choice === NEW_ADDRESS ? formComplete : savedAddress !== null;
  const stockReady = lines.every((line) => line.item.quantity <= line.available);
  const ready = addressReady && stockReady;

  function chooseGovernorate(id: string) {
    if (id !== governorateId) {
      setGovernorateId(id);
      setRegionId(null);
    }
    setPicker(null);
  }

  function submit() {
    if (!ready) return;
    let address: NewAddress;
    if (choice === NEW_ADDRESS) {
      if (!governorate || !region) return;
      const fields = { governorateId: governorate.id, regionId: region.id, street: street.trim(), landmark: landmark.trim() };
      address = saveAddress ? addAddress(fields) : fields;
    } else {
      if (!savedAddress) return;
      address = savedAddress;
    }

    const order = placeOrder({
      storeId: store.id,
      storeName: store.name,
      lines: lines.map(({ item, product }) => ({
        productId: product.id,
        name: product.name,
        photo: product.photo,
        size: item.size,
        quantity: item.quantity,
        price: product.price,
      })),
      subtotal,
      deliveryFee: info?.deliveryFee ?? 0,
      total,
      address: {
        governorateId: address.governorateId,
        regionId: address.regionId,
        street: address.street,
        landmark: address.landmark,
      },
    });
    for (const line of lines) {
      removeItem(line.item.productId, line.item.size);
    }
    setPlaced(order);
  }

  function addressLabel(address: Address) {
    return placeNames(governorates, address.governorateId, address.regionId, language);
  }

  return (
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Section title={t('yourOrder')}>
          <View style={styles.storeRow}>
            <Image source={{ uri: store.photo }} style={styles.storePhoto} contentFit="cover" />
            <Text numberOfLines={1} style={[styles.storeName, { color: colors.text, textAlign }]}>
              {store.name}
            </Text>
          </View>
          {lines.map(({ item, product, available }) => (
            <View key={`${product.id}-${item.size ?? ''}`} style={styles.line}>
              <Image source={{ uri: product.photo }} style={[styles.linePhoto, { backgroundColor: colors.surface }]} />
              <View style={styles.lineInfo}>
                <Text numberOfLines={1} style={[styles.lineName, { color: colors.text, textAlign }]}>
                  {product.name}
                </Text>
                <Text style={[styles.lineDetail, { color: colors.muted, textAlign }]}>
                  {item.size ? `${t(SIZE_LABELS[item.size])} · ` : ''}×{item.quantity}
                </Text>
                {item.quantity > available && (
                  <Text style={[styles.lineDetail, { color: colors.danger, textAlign }]}>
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
          {addresses.map((address) => (
            <Pressable
              key={address.id}
              onPress={() => setAddressChoice(address.id)}
              accessibilityState={{ selected: choice === address.id }}
              style={[styles.choice, { borderColor: choice === address.id ? colors.tint : colors.border }]}>
              <Ionicons
                name={choice === address.id ? 'radio-button-on' : 'radio-button-off'}
                size={22}
                color={choice === address.id ? colors.tint : colors.muted}
              />
              <View style={styles.choiceText}>
                <Text style={[styles.choiceTitle, { color: colors.text, textAlign }]}>{addressLabel(address)}</Text>
                <Text style={[styles.choiceDetail, { color: colors.muted, textAlign }]}>{address.street}</Text>
                <Text style={[styles.choiceDetail, { color: colors.muted, textAlign }]}>{address.landmark}</Text>
              </View>
            </Pressable>
          ))}

          {addresses.length > 0 && (
            <Pressable
              onPress={() => setAddressChoice(NEW_ADDRESS)}
              accessibilityState={{ selected: choice === NEW_ADDRESS }}
              style={[styles.choice, { borderColor: choice === NEW_ADDRESS ? colors.tint : colors.border }]}>
              <Ionicons
                name={choice === NEW_ADDRESS ? 'radio-button-on' : 'radio-button-off'}
                size={22}
                color={choice === NEW_ADDRESS ? colors.tint : colors.muted}
              />
              <Text style={[styles.choiceTitle, { color: colors.text, textAlign }]}>{t('newAddress')}</Text>
            </Pressable>
          )}

          {choice === NEW_ADDRESS && (
            <View style={styles.form}>
              <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('governorate')}</Text>
              <Pressable
                onPress={() => setPicker('governorate')}
                style={[styles.select, { backgroundColor: colors.surface }]}>
                <Text style={[styles.selectText, { color: governorate ? colors.text : colors.muted, textAlign }]}>
                  {governorate ? governorate.name[language] : t('chooseGovernorate')}
                </Text>
                <Ionicons name="chevron-down" size={18} color={colors.muted} />
              </Pressable>

              <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('region')}</Text>
              <Pressable
                onPress={() => setPicker('region')}
                disabled={!governorate}
                style={[styles.select, { backgroundColor: colors.surface }, !governorate && styles.disabled]}>
                <Text style={[styles.selectText, { color: region ? colors.text : colors.muted, textAlign }]}>
                  {region ? region.name[language] : t('chooseRegion')}
                </Text>
                <Ionicons name="chevron-down" size={18} color={colors.muted} />
              </Pressable>

              <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('street')}</Text>
              <TextInput
                value={street}
                onChangeText={setStreet}
                placeholder={t('streetHint')}
                placeholderTextColor={colors.muted}
                style={[styles.input, { color: colors.text, backgroundColor: colors.surface, textAlign }]}
              />

              <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('landmark')}</Text>
              <TextInput
                value={landmark}
                onChangeText={setLandmark}
                placeholder={t('landmarkHint')}
                placeholderTextColor={colors.muted}
                style={[styles.input, { color: colors.text, backgroundColor: colors.surface, textAlign }]}
              />

              <View style={styles.switchRow}>
                <Text style={[styles.switchLabel, { color: colors.text, textAlign }]}>{t('saveAddress')}</Text>
                <Switch value={saveAddress} onValueChange={setSaveAddress} trackColor={{ true: colors.tint }} />
              </View>
            </View>
          )}
        </Section>

        <Section title={t('payment')}>
          <View style={styles.payRow}>
            <Ionicons name="cash-outline" size={24} color={colors.tint} />
            <View style={styles.choiceText}>
              <Text style={[styles.choiceTitle, { color: colors.text, textAlign }]}>{t('cashOnDelivery')}</Text>
              <Text style={[styles.choiceDetail, { color: colors.muted, textAlign }]}>{t('cashHint')}</Text>
            </View>
          </View>
        </Section>

        <Section title={t('total')}>
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('subtotal')}</Text>
            <Text style={[styles.totalValue, { color: colors.text }]}>{formatPrice(subtotal, t('currency'))}</Text>
          </View>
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

      {picker === 'governorate' && (
        <OptionPicker
          title={t('chooseGovernorate')}
          options={governorates.map((g) => ({ id: g.id, label: g.name[language] }))}
          selectedId={governorateId}
          onSelect={chooseGovernorate}
          onClose={() => setPicker(null)}
        />
      )}
      {picker === 'region' && governorate && (
        <OptionPicker
          title={t('chooseRegion')}
          options={governorate.regions.map((r) => ({ id: r.id, label: r.name[language] }))}
          selectedId={regionId}
          onSelect={(id) => {
            setRegionId(id);
            setPicker(null);
          }}
          onClose={() => setPicker(null)}
        />
      )}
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
  choice: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    borderWidth: 1.5,
    borderRadius: 16,
    padding: 14,
  },
  choiceText: {
    flex: 1,
    gap: 2,
  },
  choiceTitle: {
    fontSize: 15,
    fontWeight: '600',
  },
  choiceDetail: {
    fontSize: 13,
  },
  form: {
    gap: 8,
  },
  label: {
    fontSize: 14,
    fontWeight: '600',
    marginTop: 6,
  },
  select: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 13,
  },
  selectText: {
    flex: 1,
    fontSize: 16,
  },
  disabled: {
    opacity: 0.5,
  },
  input: {
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 13,
    fontSize: 16,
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
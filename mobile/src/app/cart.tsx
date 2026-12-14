import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router } from 'expo-router';
import { createContext, useContext, useEffect, useEffectEvent, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useAuth } from '@/auth/auth-context';
import { useCart, type CartItem } from '@/cart/cart-context';
import StoreRating from '@/components/store-rating';
import ErrorState from '@/components/error-state';
import MarkLoader from '@/components/mark-loader';
import UndoNotice from '@/components/undo-notice';
import { bundleDiscounts, dealFor, nextBundle } from '@/data/bundle-deals';
import { COLOR_LABELS } from '@/data/colors';
import { fetchCartProducts } from '@/data/products-api';
import { piecesLeft } from '@/data/stock';
import { sizeLabel } from '@/data/size-labels';
import type { ProductDetails, Store } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';


type Line = {
  item: CartItem;
  product: ProductDetails;
  // How many are left of this product (in this size and colour) right now.
  available: number;
};

type StoreGroup = {
  store: Store;
  lines: Line[];
};

// Each store is its own order (ORD-1001 is counted per store), so the cart is split by store,
// and each store has its own subtotal and checkout button.
function groupByStore(items: CartItem[], products: Record<string, ProductDetails>): StoreGroup[] {
  const groups: StoreGroup[] = [];
  for (const item of items) {
    const product = products[item.productId];
    if (!product) continue;
    const available = piecesLeft(product, item.size, item.color);
    let group = groups.find((g) => g.store.id === product.store.id);
    if (!group) {
      group = { store: product.store, lines: [] };
      groups.push(group);
    }
    group.lines.push({ item, product, available });
  }
  return groups;
}

// The cart opens as a sheet over the screen, so moving to another page closes it first.
// Told when the customer removes a line with the trash button, so the cart can offer Undo.
const RemovedContext = createContext<(item: CartItem) => void>(() => {});

function leaveCartFor(go: () => void) {
  router.back();
  go();
}

export default function CartScreen() {
  const { colors, isRTL, t } = useSettings();
  const { items, count, removeItem, addItem } = useCart();
  // The line just removed with the trash button, for "Removed from the cart · Undo".
  const [removed, setRemoved] = useState<{ item: CartItem; key: number } | null>(null);
  const insets = useSafeAreaInsets();
  const [products, setProducts] = useState<Record<string, ProductDetails>>({});
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);
  const textAlign = 'left';

  // The products to look up; a change in quantity alone doesn't reload them.
  const idsKey = [...new Set(items.map((item) => item.productId))].sort().join(',');

  // A product the store deleted can't be bought, so it leaves the cart.
  const removeGone = useEffectEvent((found: Set<string>) => {
    for (const item of items) {
      if (!found.has(item.productId)) removeItem(item);
    }
  });

  useEffect(() => {
    let current = true;
    const ids = idsKey === '' ? [] : idsKey.split(',');
    setFailed(false);
    fetchCartProducts(ids)
      .then((list) => {
        if (!current) return;
        setProducts(Object.fromEntries(list.map((product) => [product.id, product])));
        setLoading(false);
        removeGone(new Set(list.map((product) => product.id)));
      })
      .catch(() => {
        if (!current) return;
        setFailed(true);
        setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [idsKey, attempt]);

  const groups = groupByStore(items, products);

  return (
    <RemovedContext.Provider value={(item) => setRemoved({ item, key: Date.now() })}>
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      <View style={styles.header}>
        <Text style={[styles.title, { color: colors.text, textAlign }]}>
          {count > 0 ? `${t('cart')} (${count})` : t('cart')}
        </Text>
        <Pressable
          onPress={() => router.back()}
          hitSlop={8}
          accessibilityLabel={t('close')}
          style={[styles.close, { backgroundColor: colors.surface }]}>
          <Ionicons name="close" size={22} color={colors.text} />
        </Pressable>
      </View>

      {items.length === 0 ? (
        <View style={styles.empty}>
          <Ionicons name="cart-outline" size={56} color={colors.muted} />
          <Text style={[styles.emptyTitle, { color: colors.text }]}>{t('cartEmpty')}</Text>
          <Text style={[styles.emptyHint, { color: colors.muted }]}>{t('cartEmptyHint')}</Text>
          <Pressable onPress={() => router.back()} style={[styles.button, styles.emptyButton, { backgroundColor: colors.tint }]}>
            <Text style={styles.buttonText}>{t('startShopping')}</Text>
          </Pressable>
        </View>
      ) : loading ? (
        <MarkLoader style={styles.spinner} />
      ) : failed ? (
        <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
      ) : (
        <ScrollView contentContainerStyle={[styles.list, { paddingBottom: insets.bottom + 24 }]}>
          {groups.map((group) => (
            <StoreCart key={group.store.id} group={group} />
          ))}
        </ScrollView>
      )}

      {removed && (
        <UndoNotice
          key={removed.key}
          message={t('itemRemoved')}
          style={[styles.undo, { bottom: insets.bottom + 16 }]}
          onUndo={() => {
            addItem(removed.item, removed.item.quantity);
            setRemoved(null);
          }}
          onExpire={() => setRemoved(null)}
        />
      )}
    </View>
    </RemovedContext.Provider>
  );
}

function StoreCart({ group }: { group: StoreGroup }) {
  const { colors, isRTL, t } = useSettings();
  const { customer } = useAuth();
  const { store, lines } = group;
  const textAlign = 'left';
  const subtotal = lines.reduce((sum, line) => sum + line.product.price * line.item.quantity, 0);
  // The store's bundle deals: what they take off, or the pieces still needed for one.
  const bundleLines = lines.map(({ item, product }) => ({
    productId: product.id,
    price: product.price,
    quantity: item.quantity,
    flashSale: Boolean(product.flashSale),
  }));
  const deals = store.paused ? undefined : store.bundleDeals;
  const bundleOff = bundleDiscounts(bundleLines, deals).reduce((sum, bundle) => sum + bundle.discount, 0);
  const nextDeal = nextBundle(bundleLines, deals);
  const afterBundles = subtotal - bundleOff;
  // Checkout waits until every line fits in the stock that is left.
  const ready = lines.every((line) => line.item.quantity <= line.available);

  return (
    <View style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <Pressable
        onPress={() => leaveCartFor(() => router.push({ pathname: '/store/[id]', params: { id: store.id } }))}
        accessibilityLabel={store.name}
        style={styles.storeRow}>
        <View style={[styles.storeRing, { borderColor: colors.tint }]}>
          <Image source={store.photo} style={styles.storePhoto} contentFit="cover" />
        </View>
        <View style={styles.storeText}>
          <Text numberOfLines={1} style={[styles.storeName, { color: colors.text, textAlign }]}>
            {store.name}
          </Text>
          <StoreRating rating={store.rating} count={store.ratingCount} size={13} />
        </View>
      </Pressable>

      {lines.map((line) => (
        <CartLine
          key={`${line.item.productId}-${line.item.size ?? ''}-${line.item.color ?? ''}`}
          line={line}
          deals={deals}
        />
      ))}

      <View style={[styles.divider, { backgroundColor: colors.border }]} />

      <View style={styles.subtotalRow}>
        <Text style={[styles.subtotalLabel, { color: colors.text }]}>{t('subtotal')}</Text>
        <Text style={[styles.subtotalValue, { color: colors.text }]}>{formatPrice(subtotal, t('currency'))}</Text>
      </View>
      {bundleOff > 0 && (
        <View style={styles.subtotalRow}>
          <Text style={[styles.note, { color: colors.tint }]}>{t('bundleDiscountShort')}</Text>
          <Text style={[styles.note, { color: colors.tint }]}>−{formatPrice(bundleOff, t('currency'))}</Text>
        </View>
      )}
      <Text style={[styles.note, { color: colors.muted, textAlign }]}>{t('deliveryAtCheckout')}</Text>
      {nextDeal && (
        <Text style={[styles.note, { color: colors.tint, textAlign }]}>
          {t(nextDeal.missing === 1 ? 'bundleAddMore' : 'bundleAddMoreMany')
            .replace('{n}', String(nextDeal.missing))
            .replace('{percent}', String(nextDeal.percent))}
        </Text>
      )}
      {store.freeDelivery && !store.paused && (
        <Text style={[styles.note, { color: colors.tint, textAlign }]}>
          {afterBundles >= store.freeDelivery.minimumIqd
            ? t('freeDeliveryReached')
            : t('freeDeliveryAddMore').replace(
                '{price}',
                formatPrice(store.freeDelivery.minimumIqd - afterBundles, t('currency')),
              )}
        </Text>
      )}

      <Pressable
        onPress={() =>
          // Orders need the customer's name and phone, so a guest signs in first and then comes back here.
          leaveCartFor(() =>
            router.push({ pathname: customer ? '/checkout' : '/sign-in', params: { storeId: store.id } }),
          )
        }
        disabled={!ready}
        style={[styles.button, { backgroundColor: ready ? colors.tint : colors.surface }]}>
        <Text style={[styles.buttonText, !ready && { color: colors.muted }]}>{t('continueToCheckout')}</Text>
      </Pressable>
    </View>
  );
}

function CartLine({ line, deals }: { line: Line; deals: StoreGroup['store']['bundleDeals'] }) {
  const { colors, isRTL, t } = useSettings();
  const { setQuantity, removeItem } = useCart();
  const noteRemoved = useContext(RemovedContext);
  const { item, product, available } = line;
  const textAlign = 'left';
  const tooMany = item.quantity > available;

  function openProduct() {
    leaveCartFor(() => router.push({ pathname: '/product/[id]', params: { id: product.id } }));
  }
  // The chosen colour's own photo, when it has one.
  const photo = product.colors?.find((option) => option.color === item.color)?.photo ?? product.photo;
  // A product that got colours after it was added: the customer chooses one on its page.
  const needsColor = Boolean(product.colors && !item.color);
  // When the store has bundle deals, a piece that doesn't count toward them says why, so
  // "Add 1 more" makes sense: flash sale pieces never count, and a deal can name products.
  const outsideDeal = !deals?.length
    ? null
    : product.flashSale
      ? t('bundleNotFlash')
      : dealFor(product.id, deals)
        ? null
        : t('bundleNotInDeal');

  return (
    <View style={styles.line}>
      <Pressable onPress={openProduct}>
        <Image source={photo} style={[styles.linePhoto, { backgroundColor: colors.surface }]} />
      </Pressable>

      <View style={styles.lineInfo}>
        <View style={styles.lineTop}>
          <Text numberOfLines={2} style={[styles.lineName, { color: colors.text, textAlign }]}>
            {product.name}
          </Text>
          <Text style={[styles.linePrice, { color: colors.text }]}>
            {formatPrice(product.price * item.quantity, t('currency'))}
          </Text>
        </View>
        {item.color && (
          <Text style={[styles.lineSize, { color: colors.muted, textAlign }]}>
            {t('color')}: {t(COLOR_LABELS[item.color])}
          </Text>
        )}
        {item.size && (
          <Text style={[styles.lineSize, { color: colors.muted, textAlign }]}>
            {t('size')}: {sizeLabel(item.size, t)}
          </Text>
        )}
        {outsideDeal && (
          <Text style={[styles.lineSize, { color: colors.muted, textAlign }]}>{outsideDeal}</Text>
        )}
        {tooMany && (
          <Text style={[styles.warning, { color: colors.danger, textAlign }]}>
            {needsColor
              ? t('chooseColorAgain')
              : available === 0
                ? t('soldOut')
                : t('onlyLeft').replace('{n}', String(available))}
          </Text>
        )}

        <View style={[styles.stepper, { borderColor: colors.border }]}>
          <Pressable
            onPress={() => {
              if (item.quantity === 1) {
                removeItem(item);
                noteRemoved(item);
              } else {
                setQuantity(item, item.quantity - 1);
              }
            }}
            hitSlop={6}
            accessibilityLabel={item.quantity === 1 ? t('removeItem') : '−'}
            style={styles.stepButton}>
            <Ionicons name={item.quantity === 1 ? 'trash-outline' : 'remove'} size={19} color={colors.text} />
          </Pressable>
          <Text style={[styles.stepValue, { color: colors.text }]}>{item.quantity}</Text>
          <Pressable
            onPress={() => setQuantity(item, item.quantity + 1)}
            disabled={item.quantity >= available}
            hitSlop={6}
            accessibilityLabel="+"
            style={styles.stepButton}>
            <Ionicons name="add" size={19} color={item.quantity >= available ? colors.border : colors.text} />
          </Pressable>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  undo: {
    position: 'absolute',
    left: 16,
    right: 16,
  },
  screen: {
    flex: 1,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 20,
    paddingTop: 22,
    paddingBottom: 8,
  },
  title: {
    fontSize: 26,
    fontWeight: '800',
  },
  close: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 38,
    height: 38,
    borderRadius: 19,
  },
  spinner: {
    marginTop: 48,
  },
  empty: {
    alignItems: 'center',
    gap: 10,
    paddingHorizontal: 32,
    paddingTop: 56,
  },
  emptyTitle: {
    fontSize: 20,
    fontWeight: '700',
  },
  emptyHint: {
    fontSize: 15,
    textAlign: 'center',
  },
  emptyButton: {
    alignSelf: 'stretch',
    marginTop: 16,
  },
  list: {
    gap: 16,
    padding: 16,
  },
  card: {
    gap: 16,
    borderRadius: 26,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 16,
  },
  storeRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  storeRing: {
    padding: 2,
    borderWidth: 2,
    borderRadius: 26,
  },
  storePhoto: {
    width: 42,
    height: 42,
    borderRadius: 21,
  },
  storeText: {
    flex: 1,
    gap: 2,
  },
  storeName: {
    fontSize: 17,
    fontWeight: '700',
  },
  line: {
    flexDirection: 'row',
    gap: 12,
  },
  linePhoto: {
    width: 84,
    height: 84,
    borderRadius: 18,
  },
  lineInfo: {
    flex: 1,
    gap: 4,
  },
  lineTop: {
    flexDirection: 'row',
    gap: 8,
  },
  lineName: {
    flex: 1,
    fontSize: 15,
    fontWeight: '600',
  },
  linePrice: {
    fontSize: 15,
    fontWeight: '700',
  },
  lineSize: {
    fontSize: 13,
  },
  warning: {
    fontSize: 13,
    fontWeight: '600',
  },
  stepper: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    marginTop: 4,
    borderWidth: 1,
    borderRadius: 20,
  },
  stepButton: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 38,
    height: 36,
  },
  stepValue: {
    minWidth: 24,
    textAlign: 'center',
    fontSize: 15,
    fontWeight: '600',
  },
  divider: {
    height: StyleSheet.hairlineWidth,
  },
  subtotalRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
  subtotalLabel: {
    fontSize: 17,
  },
  subtotalValue: {
    fontSize: 17,
    fontWeight: '700',
  },
  note: {
    fontSize: 13,
    marginTop: -8,
  },
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    height: 54,
    borderRadius: 28,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
});
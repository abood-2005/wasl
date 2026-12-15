import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ActivityIndicator, Alert, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { track } from '@/analytics/analytics';
import { useAuth } from '@/auth/auth-context';
import { addressText, addressTitle } from '@/components/address-form';
import AddressSheet from '@/components/address-sheet';
import HoldToConfirm from '@/components/hold-to-confirm';
import StatusBadge, { formatDate, formatDateTime, formatOrderDate, STATUS_LABELS } from '@/components/order-status';
import StarPicker from '@/components/star-picker';
import UndoNotice from '@/components/undo-notice';
import { ApiError } from '@/data/api-client';
import { fetchCheckoutInfo, type Governorate } from '@/data/checkout-api';
import { COLOR_LABELS } from '@/data/colors';
import { fetchPoints, pointsFor } from '@/data/points-api';
import { sizeLabel } from '@/data/size-labels';
import { orderProblem } from '@/orders/order-problems';
import { choiceLabel } from '@/orders/exchange-text';
import {
  canCancel,
  canChangeAddress,
  canExchange,
  canRate,
  orderKey,
  useOrders,
  type Order,
  type OrderStatus,
} from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { useGlassTop } from '@/utils/glass-header';
import { pickProductPhoto, type ProductPhoto } from '@/utils/product-photo';


// The usual path of an order; a cancelled order shows a red note instead.
const STEPS: OrderStatus[] = ['pending', 'confirmed', 'onTheWay', 'delivered'];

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

export default function OrderScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors, isRTL, language, t } = useSettings();
  const { orders, loading, changeAddress, cancelOrder, deleteRatingPhoto } = useOrders();
  const [deletingPhoto, setDeletingPhoto] = useState(false);
  const { customer } = useAuth();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const [governorates, setGovernorates] = useState<Governorate[]>([]);
  const [changing, setChanging] = useState(false);
  // The order held to cancel: "Your order will be cancelled · Undo" shows for a few seconds
  // and the order is only cancelled when that runs out (or when the page is left).
  const [cancelling, setCancelling] = useState<string | null>(null);
  const pending = useRef({ key: cancelling, cancel: cancelOrder, t });
  useEffect(() => {
    pending.current = { key: cancelling, cancel: cancelOrder, t };
  }, [cancelling, cancelOrder, t]);
  useEffect(
    () => () => {
      const { key, cancel, t: say } = pending.current;
      if (key) cancel(key).catch((error) => Alert.alert(say('errorTitle'), orderProblem(error, say)));
    },
    [],
  );

  // Needed for the address's governorate and region names, and for changing the address.
  useEffect(() => {
    let current = true;
    // If this fails, the addresses just show without their governorate and region names.
    fetchCheckoutInfo()
      .then((info) => {
        if (current) setGovernorates(info.governorates);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, []);

  const order = orders.find((o) => orderKey(o) === id);
  // Opened from a notification while the orders are still loading: wait for them.
  if (!order && loading) {
    return <View style={[styles.center, { backgroundColor: colors.background }]} />;
  }
  if (!order) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <Text style={[styles.message, { color: colors.muted }]}>{t('orderNotFound')}</Text>
        <Pressable onPress={() => router.back()} hitSlop={8}>
          <Text style={[styles.link, { color: colors.tint }]}>{t('goBack')}</Text>
        </Pressable>
      </View>
    );
  }

  const key = orderKey(order);
  const stepIndex = STEPS.indexOf(order.status);
  // The store cancelled it (the customer's own cancel has its note below): when, for the timeline.
  const cancelledAt = order.statusTimes?.cancelled;
  const cancelledByStore = cancelledAt && cancelledAt !== order.cancelledAt ? cancelledAt : null;
  const place = addressTitle(order.address, governorates, language, t('pinnedLocation'));
  const changeable = canChangeAddress(order);

  function askToDeletePhoto() {
    Alert.alert(t('deleteRatingPhotoQuestion'), t('deleteRatingPhotoHint'), [
      { text: t('cancel'), style: 'cancel' },
      {
        text: t('deleteRatingPhoto'),
        style: 'destructive',
        onPress: () => {
          setDeletingPhoto(true);
          deleteRatingPhoto(key)
            .catch((error) => Alert.alert(t('errorTitle'), orderProblem(error, t)))
            .finally(() => setDeletingPhoto(false));
        },
      },
    ]);
  }

  function cancelNow() {
    setCancelling(null);
    cancelOrder(key)
      .then(() => track('order_cancelled', { item_quantity: order?.lines.reduce((count, line) => count + line.quantity, 0) ?? 0 }))
      .catch((error) => Alert.alert(t('errorTitle'), orderProblem(error, t)));
  }

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingTop: 16 + top, paddingBottom: insets.bottom + 32 }]}
      scrollIndicatorInsets={{ top }}
      keyboardShouldPersistTaps="handled">
      <View style={styles.heading}>
        <View style={styles.headingText}>
          <Text style={[styles.reference, { color: colors.text, textAlign: 'left' }]}>{order.reference}</Text>
          <Text style={[styles.message, { color: colors.muted, textAlign: 'left' }]}>
            {t('orderedOn').replace('{date}', formatOrderDate(order, language))}
          </Text>
        </View>
        <StatusBadge status={order.status} />
      </View>

      {canRate(order) && <RateOrder order={order} />}

      <Section title={t('orderStatus')}>
        {order.status === 'cancelled' ? (
          <>
            <View style={styles.stepRow}>
              <Ionicons name="close-circle" size={24} color={colors.danger} />
              <View style={styles.stepText}>
                <Text style={[styles.stepLabel, { color: colors.danger, textAlign: 'left' }]}>{t('statusCancelled')}</Text>
                {cancelledByStore && (
                  <Text style={[styles.stepTime, { color: colors.muted, textAlign: 'left' }]}>
                    {formatDateTime(cancelledByStore, language)}
                  </Text>
                )}
              </View>
            </View>
            {order.cancelledAt && !cancelledByStore && (
              <Text style={[styles.note, { color: colors.muted, textAlign: 'left' }]}>
                {t('cancelledNote').replace('{date}', formatDate(order.cancelledAt, language))}
              </Text>
            )}
          </>
        ) : (
          STEPS.map((step, index) => {
            const done = index <= stepIndex;
            const at = done ? order.statusTimes?.[step] : undefined;
            return (
              <View key={step} style={styles.stepRow}>
                <View style={styles.stepMarker}>
                  <Ionicons
                    name={done ? 'checkmark-circle' : 'ellipse-outline'}
                    size={24}
                    color={done ? colors.tint : colors.border}
                  />
                  {index < STEPS.length - 1 && (
                    <View style={[styles.stepLine, { backgroundColor: index < stepIndex ? colors.tint : colors.border }]} />
                  )}
                </View>
                <View style={styles.stepText}>
                  <Text
                    style={[
                      styles.stepLabel,
                      { color: done ? colors.text : colors.muted, textAlign: 'left' },
                      index === stepIndex && styles.stepCurrent,
                    ]}>
                    {t(STATUS_LABELS[step])}
                  </Text>
                  {at && (
                    <Text style={[styles.stepTime, { color: colors.muted, textAlign: 'left' }]}>
                      {formatDateTime(at, language)}
                    </Text>
                  )}
                </View>
              </View>
            );
          })
        )}

        {canCancel(order) &&
          (cancelling === key ? (
            <UndoNotice
              message={t('orderCancelling')}
              onUndo={() => setCancelling(null)}
              onExpire={cancelNow}
            />
          ) : (
            <View style={styles.cancelArea}>
              <Text style={[styles.cancelHint, { color: colors.muted }]}>{t('cancelHint')}</Text>
              <HoldToConfirm
                label={t('holdToCancelOrder')}
                icon="close-circle-outline"
                onConfirm={() => setCancelling(key)}
                style={styles.holdCancel}
              />
            </View>
          ))}


      </Section>

      {order.rating && (
        <Section title={t('yourRating')}>
          <View style={styles.ratingRow}>
            <Text style={[styles.ratingLabel, { color: colors.text, textAlign: 'left' }]}>{order.storeName}</Text>
            <StarPicker value={order.rating.store} size={20} />
          </View>
          {order.lines
            .filter((line) => order.rating?.products[line.productId])
            .map((line) => (
              <View key={line.productId} style={styles.ratingRow}>
                <Text numberOfLines={1} style={[styles.ratingLabel, { color: colors.muted, textAlign: 'left' }]}>
                  {line.name}
                </Text>
                <StarPicker value={order.rating?.products[line.productId] ?? 0} size={18} />
              </View>
            ))}
          {order.rating.comment !== '' && (
            <Text style={[styles.comment, { color: colors.text, textAlign: 'left' }]}>“{order.rating.comment}”</Text>
          )}
          {!!order.pointsEarned && (
            <Pressable onPress={() => router.push('/points')} accessibilityRole="button" style={styles.earned}>
              <Ionicons name="sparkles" size={18} color={colors.tint} />
              <Text style={[styles.earnedText, { color: colors.tint }]}>
                {t('pointsEarnedOnOrder').replace('{n}', order.pointsEarned.toLocaleString('en-US'))}
              </Text>
            </Pressable>
          )}
          {order.rating.photoUrl && customer && (
            <Image
              source={{ uri: order.rating.photoUrl, headers: { Authorization: `Bearer ${customer.token}` } }}
              accessibilityLabel={t('ratingPhoto')}
              style={[styles.ratingPhoto, { backgroundColor: colors.surface }]}
              contentFit="cover"
            />
          )}
          {order.rating.photoUrl && order.rating.photoProduct && (
            <Text style={[styles.note, { color: colors.muted, textAlign: 'left' }]}>
              {t('photoOf').replace(
                '{name}',
                order.lines.find((line) => line.productId === order.rating?.photoProduct)?.name ?? '',
              )}
            </Text>
          )}
          {order.rating.photoUrl && (
            <Pressable
              onPress={askToDeletePhoto}
              disabled={deletingPhoto}
              accessibilityRole="button"
              hitSlop={8}
              style={[styles.deletePhoto, deletingPhoto && { opacity: 0.5 }]}>
              <Ionicons name="trash-outline" size={18} color={colors.danger} />
              <Text style={[styles.deletePhotoText, { color: colors.danger }]}>{t('deleteRatingPhoto')}</Text>
            </Pressable>
          )}
        </Section>
      )}

      <ExchangeSection order={order} />

      <Section title={t('yourOrder')}>
        <Pressable
          onPress={() => router.push({ pathname: '/store/[id]', params: { id: order.storeId } })}
          style={styles.storeRow}>
          {order.storePhoto && <Image source={order.storePhoto} style={styles.storePhoto} contentFit="cover" />}
          <Text numberOfLines={1} style={[styles.storeName, { color: colors.text, textAlign: 'left' }]}>
            {order.storeName}
          </Text>
          <Ionicons name={isRTL ? 'chevron-back' : 'chevron-forward'} size={20} color={colors.muted} />
        </Pressable>

        {order.lines.map((line) => (
          <Pressable
            key={`${line.productId}-${line.size ?? ''}-${line.color ?? ''}`}
            onPress={() => router.push({ pathname: '/product/[id]', params: { id: line.productId } })}
            style={styles.line}>
            <Image source={line.photo} style={[styles.linePhoto, { backgroundColor: colors.surface }]} />
            <View style={styles.lineInfo}>
              <Text numberOfLines={1} style={[styles.lineName, { color: colors.text, textAlign: 'left' }]}>
                {line.name}
              </Text>
              <Text style={[styles.lineDetail, { color: colors.muted, textAlign: 'left' }]}>
                {line.color ? `${t(COLOR_LABELS[line.color])} · ` : ''}
                {line.size ? `${sizeLabel(line.size, t)} · ` : ''}×{line.quantity}
              </Text>
            </View>
            <Text style={[styles.linePrice, { color: colors.text }]}>
              {formatPrice(line.price * line.quantity, t('currency'))}
            </Text>
          </Pressable>
        ))}
      </Section>

      <Section title={t('deliveryAddress')}>
        <View style={styles.infoRow}>
          <Ionicons name="location-outline" size={22} color={colors.tint} />
          <View style={styles.infoText}>
            {place !== '' && <Text style={[styles.infoTitle, { color: colors.text, textAlign: 'left' }]}>{place}</Text>}
            {order.address.street !== '' && (
              <Text style={[styles.infoDetail, { color: colors.muted, textAlign: 'left' }]}>{order.address.street}</Text>
            )}
            {order.address.landmark !== '' && (
              <Text style={[styles.infoDetail, { color: colors.muted, textAlign: 'left' }]}>{order.address.landmark}</Text>
            )}
          </View>
        </View>

        {order.addressChangedAt && (
          <Text style={[styles.note, { color: colors.tint, textAlign: 'left' }]}>
            {t('addressChangedNote').replace('{date}', formatDate(order.addressChangedAt, language))}
          </Text>
        )}

        {changeable ? (
          <Pressable
            onPress={() => setChanging(true)}
            disabled={governorates.length === 0}
            style={[styles.outlineButton, { borderColor: colors.tint }]}>
            <Ionicons name="create-outline" size={18} color={colors.tint} />
            <Text style={[styles.outlineText, { color: colors.tint }]}>{t('changeAddress')}</Text>
          </Pressable>
        ) : (
          order.status !== 'cancelled' && (
            <Text style={[styles.note, { color: colors.muted, textAlign: 'left' }]}>{t('addressLocked')}</Text>
          )
        )}
      </Section>

      <Section title={t('payment')}>
        <View style={styles.infoRow}>
          <Ionicons name="cash-outline" size={22} color={colors.tint} />
          <Text style={[styles.infoTitle, { color: colors.text, textAlign: 'left' }]}>{t('cashOnDelivery')}</Text>
        </View>
        <View style={[styles.divider, { backgroundColor: colors.border }]} />
        <View style={styles.totalRow}>
          <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('subtotal')}</Text>
          <Text style={[styles.totalValue, { color: colors.text }]}>{formatPrice(order.subtotal, t('currency'))}</Text>
        </View>
        {!!order.bundleDiscount && (
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('bundleDiscountShort')}</Text>
            <Text style={[styles.totalValue, { color: colors.tint }]}>
              −{formatPrice(order.bundleDiscount, t('currency'))}
            </Text>
          </View>
        )}
        {!!order.discount && (
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>
              {t('discount')}
              {order.couponCode ? ` (${order.couponCode})` : ''}
            </Text>
            <Text style={[styles.totalValue, { color: colors.tint }]}>
              −{formatPrice(order.discount, t('currency'))}
            </Text>
          </View>
        )}
        {!!order.pointsDiscount && (
          <View style={styles.totalRow}>
            <Text style={[styles.totalLabel, { color: colors.muted }]}>
              {t('pointsDiscount').replace('{n}', (order.pointsUsed ?? 0).toLocaleString('en-US'))}
            </Text>
            <Text style={[styles.totalValue, { color: colors.tint }]}>
              −{formatPrice(order.pointsDiscount, t('currency'))}
            </Text>
          </View>
        )}
        <View style={styles.totalRow}>
          <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('deliveryFee')}</Text>
          <Text style={[styles.totalValue, { color: order.freeDelivery ? colors.tint : colors.text }]}>
            {order.freeDelivery ? t('free') : formatPrice(order.deliveryFee, t('currency'))}
          </Text>
        </View>
        <View style={styles.totalRow}>
          <Text style={[styles.grandLabel, { color: colors.text }]}>{t('total')}</Text>
          <Text style={[styles.grandValue, { color: colors.text }]}>{formatPrice(order.total, t('currency'))}</Text>
        </View>
      </Section>

      {changing && (
        <AddressSheet
          governorates={governorates}
          onSave={(address) => {
            const text = addressText(address, governorates, language, t('pinnedLocation'));
            const failed = (error: unknown) => Alert.alert(t('errorTitle'), orderProblem(error, t));
            changeAddress(key, { text, details: address })
              .then(() => setChanging(false))
              .catch((error) => {
                // Another governorate, another delivery fee: the customer agrees to it first.
                const fee = error instanceof ApiError ? error.details.deliveryFee : undefined;
                if (!(error instanceof ApiError && error.code === 'delivery_fee_changed') || typeof fee !== 'number') {
                  failed(error);
                  return;
                }
                Alert.alert(
                  t('newDeliveryFeeTitle'),
                  t('newDeliveryFeeAsk')
                    .replace('{new}', formatPrice(fee, t('currency')))
                    .replace('{old}', formatPrice(order.deliveryFee, t('currency'))),
                  [
                    { text: t('cancel'), style: 'cancel' },
                    {
                      text: t('changeAddress'),
                      onPress: () => {
                        changeAddress(key, { text, details: address }, fee)
                          .then(() => setChanging(false))
                          .catch(failed);
                      },
                    },
                  ],
                );
              });
          }}
          onClose={() => setChanging(false)}
        />
      )}
    </ScrollView>
  );
}

// The exchange part of a delivered order: within the store's days, a button to ask for another
// size or colour; then the request and the store's answer (backend/order_exchanges.py).
function ExchangeSection({ order }: { order: Order }) {
  const { colors, isRTL, language, t } = useSettings();
  const { withdrawExchange } = useOrders();
  const [withdrawing, setWithdrawing] = useState(false);
  const exchange = order.exchange;
  const canAsk = canExchange(order);
  if (!exchange && !canAsk) return null;
  const key = orderKey(order);
  const price = formatPrice(exchange?.deliveryFeeIqd ?? order.deliveryFee, t('currency'));
  const arrow = isRTL ? '←' : '→';
  const state = exchange
    ? {
        requested: t('exchangeRequested'),
        accepted: t('exchangeAccepted').replace('{price}', price),
        declined: t('exchangeDeclined'),
        cancelled: t('exchangeWithdrawn'),
      }[exchange.status]
    : null;

  const withdraw = () => {
    setWithdrawing(true);
    withdrawExchange(key)
      .catch((error) => Alert.alert(t('errorTitle'), orderProblem(error, t)))
      .finally(() => setWithdrawing(false));
  };

  return (
    <Section title={t('exchange')}>
      {exchange && (
        <View style={styles.exchangeBox}>
          <Text style={[styles.infoTitle, { color: colors.text, textAlign: 'left' }]}>{state}</Text>
          {exchange.items.map((item) => (
            <Text key={item.line} style={[styles.infoDetail, { color: colors.muted, textAlign: 'left' }]}>
              {`${item.quantity} × ${item.name}: ${choiceLabel(item.fromSize, item.fromColor, t)} ${arrow} ${choiceLabel(item.toSize, item.toColor, t)}`}
            </Text>
          ))}
          {exchange.status === 'declined' && !!exchange.declineReason && (
            <Text style={[styles.comment, { color: colors.text, textAlign: 'left' }]}>“{exchange.declineReason}”</Text>
          )}
          {exchange.status === 'requested' && (
            <>
              <Text style={[styles.note, { color: colors.muted, textAlign: 'left' }]}>
                {t('exchangeFeeNote').replace('{price}', price)}
              </Text>
              <Pressable
                onPress={withdraw}
                disabled={withdrawing}
                accessibilityRole="button"
                style={[styles.outlineButton, { borderColor: colors.danger }, withdrawing && { opacity: 0.5 }]}>
                <Ionicons name="close-outline" size={18} color={colors.danger} />
                <Text style={[styles.outlineText, { color: colors.danger }]}>{t('exchangeWithdraw')}</Text>
              </Pressable>
            </>
          )}
        </View>
      )}
      {canAsk && order.exchangeUntil && (
        <>
          <Text style={[styles.note, { color: colors.muted, textAlign: 'left' }]}>
            {t('exchangeUntil').replace('{date}', formatDate(order.exchangeUntil, language))}
          </Text>
          <Pressable
            onPress={() => router.push({ pathname: '/exchange/[id]', params: { id: key } })}
            accessibilityRole="button"
            style={[styles.outlineButton, { borderColor: colors.tint }]}>
            <Ionicons name="swap-horizontal-outline" size={18} color={colors.tint} />
            <Text style={[styles.outlineText, { color: colors.tint }]}>{t('exchangeAsk')}</Text>
          </Pressable>
        </>
      )}
    </Section>
  );
}

// Shown at the top of a Delivered order until the customer rates it: stars for the store
// (needed), stars for each product (each one optional), an optional comment and photo.
function RateOrder({ order }: { order: Order }) {
  const { colors, t } = useSettings();
  const { rateOrder } = useOrders();
  const [storeStars, setStoreStars] = useState(0);
  const [productStars, setProductStars] = useState<Record<string, number>>({});
  const [comment, setComment] = useState('');
  const [photo, setPhoto] = useState<ProductPhoto | null>(null);
  // The product the photo is of, chosen when the order has more than one.
  const [chosenPhotoProduct, setChosenPhotoProduct] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  // The same product can be in an order twice (two sizes); it is rated once.
  const products = order.lines.filter(
    (line, index) => order.lines.findIndex((other) => other.productId === line.productId) === index,
  );
  const photoProduct = products.length === 1 ? products[0].productId : chosenPhotoProduct;
  // Mooda points for rating it, for the products' price paid: the points per 1,000 IQD come
  // from the API (set on the admin site); none are shown until they're known.
  const { customer } = useAuth();
  const [perThousand, setPerThousand] = useState<number | null>(null);
  useEffect(() => {
    if (!customer) return;
    let current = true;
    fetchPoints(customer.token)
      .then((info) => {
        if (current) setPerThousand(info.pointsPer1000Iqd);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [customer]);
  const earns = perThousand === null ? 0 : pointsFor(order.total - order.deliveryFee, perThousand);
  // With a photo, the product it is of must be known before sending.
  const ready = storeStars > 0 && !sending && (photo === null || photoProduct !== null);

  async function choosePhoto(source: 'camera' | 'library') {
    try {
      const picked = await pickProductPhoto(source, t);
      if (picked) setPhoto(picked);
    } catch {
      Alert.alert(t('errorTitle'), t('ratingBadPhoto'));
    }
  }

  function askForPhoto() {
    if (Platform.OS === 'web') {
      choosePhoto('library');
      return;
    }
    Alert.alert(t('addRatingPhoto'), undefined, [
      { text: t('assistantTakePhoto'), onPress: () => choosePhoto('camera') },
      { text: t('assistantChoosePhoto'), onPress: () => choosePhoto('library') },
      { text: t('cancel'), style: 'cancel' },
    ]);
  }

  function send() {
    setSending(true);
    rateOrder(orderKey(order), {
      store: storeStars,
      products: productStars,
      comment: comment.trim(),
      ...(photo ? { photo: photo.base64, photoProduct: photoProduct ?? undefined } : {}),
    })
      .then(() =>
        track('order_rated', {
          store_rating: storeStars,
          rated_product_count: Object.values(productStars).filter((stars) => stars > 0).length,
          with_photo: photo !== null,
        }),
      )
      .catch((error) => {
        setSending(false);
        Alert.alert(t('errorTitle'), orderProblem(error, t));
      });
  }

  return (
    <Section title={t('rateOrder')}>
      {earns > 0 && (
        <View style={styles.earned}>
          <Ionicons name="sparkles" size={18} color={colors.tint} />
          <Text style={[styles.earnedText, { color: colors.tint }]}>
            {t('rateToEarn').replace('{n}', earns.toLocaleString('en-US'))}
          </Text>
        </View>
      )}
      <Text style={[styles.note, { color: colors.muted, textAlign: 'left' }]}>{t('rateHint')}</Text>

      <Text style={[styles.rateLabel, { color: colors.text, textAlign: 'left' }]}>{order.storeName}</Text>
      <StarPicker value={storeStars} onChange={setStoreStars} />

      <Text style={[styles.rateLabel, { color: colors.text, textAlign: 'left' }]}>{t('rateProducts')}</Text>
      {products.map((line) => (
        <View key={line.productId} style={styles.rateProduct}>
          <Image source={line.photo} style={[styles.ratePhoto, { backgroundColor: colors.surface }]} />
          <View style={styles.rateProductText}>
            <Text numberOfLines={1} style={[styles.lineName, { color: colors.text, textAlign: 'left' }]}>
              {line.name}
            </Text>
            <StarPicker
              value={productStars[line.productId] ?? 0}
              onChange={(stars) => setProductStars((current) => ({ ...current, [line.productId]: stars }))}
              size={24}
            />
          </View>
        </View>
      ))}

      <TextInput
        value={comment}
        onChangeText={setComment}
        placeholder={t('commentPlaceholder')}
        placeholderTextColor={colors.muted}
        multiline
        maxLength={500}
        style={[styles.commentInput, { color: colors.text, backgroundColor: colors.surface, textAlign: 'left' }]}
      />

      {photo ? (
        <View style={styles.chosenPhoto}>
          <Image
            source={photo.uri}
            accessibilityLabel={t('ratingPhoto')}
            style={[styles.ratingPhoto, { backgroundColor: colors.surface }]}
            contentFit="cover"
          />
          <Pressable
            onPress={() => {
              setPhoto(null);
              setChosenPhotoProduct(null);
            }}
            disabled={sending}
            accessibilityRole="button"
            accessibilityLabel={t('removeRatingPhoto')}
            hitSlop={8}
            style={styles.removePhoto}>
            <Ionicons name="close" size={18} color="#FFFFFF" />
          </Pressable>
        </View>
      ) : (
        <Pressable
          onPress={askForPhoto}
          disabled={sending}
          accessibilityRole="button"
          style={[styles.addPhoto, { borderColor: colors.border }]}>
          <Ionicons name="camera-outline" size={22} color={colors.text} />
          <Text style={[styles.addPhotoText, { color: colors.text }]}>{t('addRatingPhoto')}</Text>
        </Pressable>
      )}

      {photo && products.length > 1 && (
        <View style={styles.photoProducts}>
          <Text style={[styles.rateLabel, { color: colors.text, textAlign: 'left' }]}>{t('photoWhichProduct')}</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.photoProductRow}>
            {products.map((line) => {
              const chosen = chosenPhotoProduct === line.productId;
              return (
                <Pressable
                  key={line.productId}
                  onPress={() => setChosenPhotoProduct(line.productId)}
                  disabled={sending}
                  accessibilityRole="radio"
                  accessibilityState={{ selected: chosen }}
                  accessibilityLabel={line.name}
                  style={[
                    styles.photoProduct,
                    { borderColor: chosen ? colors.tint : colors.border, backgroundColor: colors.card },
                  ]}>
                  <Image source={line.photo} style={[styles.ratePhoto, { backgroundColor: colors.surface }]} />
                  <Text numberOfLines={2} style={[styles.photoProductName, { color: colors.text }]}>
                    {line.name}
                  </Text>
                  {chosen && (
                    <View style={[styles.photoProductCheck, { backgroundColor: colors.tint }]}>
                      <Ionicons name="checkmark" size={14} color="#FFFFFF" />
                    </View>
                  )}
                </Pressable>
              );
            })}
          </ScrollView>
          {chosenPhotoProduct !== null && !productStars[chosenPhotoProduct] && (
            <Text style={[styles.note, { color: colors.muted, textAlign: 'left' }]}>{t('photoNeedsStars')}</Text>
          )}
        </View>
      )}

      <Pressable
        onPress={send}
        disabled={!ready}
        style={[styles.button, { backgroundColor: ready ? colors.tint : colors.surface }]}>
        {sending ? (
          <View style={styles.sendingRow}>
            <ActivityIndicator color={colors.muted} />
            <Text style={[styles.buttonText, { color: colors.muted }]}>{t('sendingRating')}</Text>
          </View>
        ) : (
          <Text style={[styles.buttonText, !ready && { color: colors.muted }]}>{t('sendRating')}</Text>
        )}
      </Pressable>
    </Section>
  );
}

const styles = StyleSheet.create({
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 12,
    padding: 24,
  },
  message: {
    fontSize: 14,
  },
  link: {
    fontSize: 16,
    fontWeight: '600',
  },
  content: {
    gap: 14,
    padding: 16,
  },
  heading: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingHorizontal: 4,
  },
  headingText: {
    flex: 1,
    gap: 2,
  },
  reference: {
    fontSize: 26,
    fontWeight: '800',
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
  stepRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 12,
  },
  stepMarker: {
    alignItems: 'center',
    alignSelf: 'stretch',
  },
  stepLine: {
    width: 2,
    flexGrow: 1,
    minHeight: 18,
    marginVertical: 2,
  },
  stepText: {
    flex: 1,
    gap: 2,
    paddingBottom: 6,
  },
  stepLabel: {
    fontSize: 15,
    paddingTop: 2,
  },
  stepTime: {
    fontSize: 13,
  },
  stepCurrent: {
    fontWeight: '700',
  },
  sample: {
    fontSize: 13,
    fontStyle: 'italic',
    textDecorationLine: 'underline',
  },
  ratingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  ratingLabel: {
    flex: 1,
    fontSize: 15,
    fontWeight: '600',
  },
  comment: {
    fontSize: 15,
    fontStyle: 'italic',
  },
  rateLabel: {
    fontSize: 16,
    fontWeight: '700',
    marginTop: 4,
  },
  rateProduct: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  ratePhoto: {
    width: 48,
    height: 48,
    borderRadius: 12,
  },
  rateProductText: {
    flex: 1,
    gap: 4,
  },
  ratingPhoto: {
    width: '100%',
    aspectRatio: 4 / 3,
    borderRadius: 14,
  },
  earned: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: 6,
  },
  earnedText: {
    fontSize: 15,
    fontWeight: '600',
  },
  deletePhoto: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: 6,
  },
  deletePhotoText: {
    fontSize: 15,
    fontWeight: '600',
  },
  chosenPhoto: {
    position: 'relative',
  },
  removePhoto: {
    position: 'absolute',
    top: 8,
    right: 8,
    alignItems: 'center',
    justifyContent: 'center',
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: 'rgba(0, 0, 0, 0.55)',
  },
  addPhoto: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    height: 52,
    borderRadius: 14,
    borderWidth: 1,
    borderStyle: 'dashed',
  },
  addPhotoText: {
    fontSize: 15,
    fontWeight: '600',
  },
  photoProducts: {
    gap: 8,
  },
  photoProductRow: {
    gap: 10,
  },
  photoProduct: {
    alignItems: 'center',
    gap: 6,
    width: 96,
    borderRadius: 14,
    borderWidth: 2,
    padding: 8,
  },
  photoProductName: {
    fontSize: 13,
    textAlign: 'center',
  },
  photoProductCheck: {
    position: 'absolute',
    top: 6,
    right: 6,
    alignItems: 'center',
    justifyContent: 'center',
    width: 22,
    height: 22,
    borderRadius: 11,
  },
  sendingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  commentInput: {
    minHeight: 80,
    borderRadius: 14,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 15,
    textAlignVertical: 'top',
  },
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    height: 52,
    borderRadius: 26,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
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
  infoRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 12,
  },
  infoText: {
    flex: 1,
    gap: 2,
  },
  infoTitle: {
    fontSize: 15,
    fontWeight: '600',
  },
  infoDetail: {
    fontSize: 13,
  },
  note: {
    fontSize: 13,
    fontWeight: '600',
  },
  exchangeBox: {
    gap: 6,
  },
  outlineButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    height: 46,
    borderWidth: 1.5,
    borderRadius: 23,
  },
  outlineText: {
    fontSize: 15,
    fontWeight: '700',
  },
  cancelArea: {
    gap: 8,
  },
  cancelHint: {
    fontSize: 13,
    textAlign: 'center',
  },
  holdCancel: {
    minHeight: 46,
    borderRadius: 23,
  },
  divider: {
    height: StyleSheet.hairlineWidth,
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
  grandLabel: {
    fontSize: 18,
    fontWeight: '700',
  },
  grandValue: {
    fontSize: 18,
    fontWeight: '800',
  },
});
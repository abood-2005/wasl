import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState, type ReactNode } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import AddressSheet from '@/components/address-sheet';
import StatusBadge, { formatDate, formatOrderDate, STATUS_LABELS } from '@/components/order-status';
import { fetchCheckoutInfo, placeNames, type Governorate } from '@/data/checkout-api';
import { listStores } from '@/data/products-api';
import type { Size } from '@/data/types';
import type { StringKey } from '@/i18n/strings';
import { canChangeAddress, orderKey, useOrders, type OrderStatus } from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';

const SIZE_LABELS: Record<Size, StringKey> = {
  Small: 'sizeSmall',
  Medium: 'sizeMedium',
  Large: 'sizeLarge',
  XLarge: 'sizeXLarge',
};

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
  const { orders, changeAddress } = useOrders();
  const insets = useSafeAreaInsets();
  const [governorates, setGovernorates] = useState<Governorate[]>([]);
  const [changing, setChanging] = useState(false);

  // Needed for the address's governorate and region names, and for changing the address.
  useEffect(() => {
    let current = true;
    fetchCheckoutInfo().then((info) => {
      if (current) setGovernorates(info.governorates);
    });
    return () => {
      current = false;
    };
  }, []);

  const order = orders.find((o) => orderKey(o) === id);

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

  const storePhoto = listStores().find((store) => store.id === order.storeId)?.photo;
  const stepIndex = STEPS.indexOf(order.status);
  const place = placeNames(governorates, order.address.governorateId, order.address.regionId, language);
  const changeable = canChangeAddress(order);

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingBottom: insets.bottom + 32 }]}>
      <View style={styles.heading}>
        <View style={styles.headingText}>
          <Text style={[styles.reference, { color: colors.text, textAlign: 'left' }]}>{order.reference}</Text>
          <Text style={[styles.message, { color: colors.muted, textAlign: 'left' }]}>
            {t('orderedOn').replace('{date}', formatOrderDate(order, language))}
          </Text>
        </View>
        <StatusBadge status={order.status} />
      </View>

      <Section title={t('orderStatus')}>
        {order.status === 'cancelled' ? (
          <View style={styles.stepRow}>
            <Ionicons name="close-circle" size={24} color={colors.danger} />
            <Text style={[styles.stepLabel, { color: colors.danger, textAlign: 'left' }]}>{t('statusCancelled')}</Text>
          </View>
        ) : (
          STEPS.map((step, index) => {
            const done = index <= stepIndex;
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
                <Text
                  style={[
                    styles.stepLabel,
                    { color: done ? colors.text : colors.muted, textAlign: 'left' },
                    index === stepIndex && styles.stepCurrent,
                  ]}>
                  {t(STATUS_LABELS[step])}
                </Text>
              </View>
            );
          })
        )}
      </Section>

      <Section title={t('yourOrder')}>
        <Pressable
          onPress={() => router.push({ pathname: '/store/[id]', params: { id: order.storeId } })}
          style={styles.storeRow}>
          {storePhoto && <Image source={{ uri: storePhoto }} style={styles.storePhoto} contentFit="cover" />}
          <Text numberOfLines={1} style={[styles.storeName, { color: colors.text, textAlign: 'left' }]}>
            {order.storeName}
          </Text>
          <Ionicons name={isRTL ? 'chevron-back' : 'chevron-forward'} size={20} color={colors.muted} />
        </Pressable>

        {order.lines.map((line) => (
          <Pressable
            key={`${line.productId}-${line.size ?? ''}`}
            onPress={() => router.push({ pathname: '/product/[id]', params: { id: line.productId } })}
            style={styles.line}>
            <Image source={{ uri: line.photo }} style={[styles.linePhoto, { backgroundColor: colors.surface }]} />
            <View style={styles.lineInfo}>
              <Text numberOfLines={1} style={[styles.lineName, { color: colors.text, textAlign: 'left' }]}>
                {line.name}
              </Text>
              <Text style={[styles.lineDetail, { color: colors.muted, textAlign: 'left' }]}>
                {line.size ? `${t(SIZE_LABELS[line.size])} · ` : ''}×{line.quantity}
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
            <Text style={[styles.infoDetail, { color: colors.muted, textAlign: 'left' }]}>{order.address.street}</Text>
            <Text style={[styles.infoDetail, { color: colors.muted, textAlign: 'left' }]}>{order.address.landmark}</Text>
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
            style={[styles.changeButton, { borderColor: colors.tint }]}>
            <Ionicons name="create-outline" size={18} color={colors.tint} />
            <Text style={[styles.changeText, { color: colors.tint }]}>{t('changeAddress')}</Text>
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
        <View style={styles.totalRow}>
          <Text style={[styles.totalLabel, { color: colors.muted }]}>{t('deliveryFee')}</Text>
          <Text style={[styles.totalValue, { color: colors.text }]}>
            {formatPrice(order.deliveryFee, t('currency'))}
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
            changeAddress(orderKey(order), address);
            setChanging(false);
          }}
          onClose={() => setChanging(false)}
        />
      )}
    </ScrollView>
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
  },
  stepLine: {
    width: 2,
    height: 18,
    marginVertical: 2,
  },
  stepLabel: {
    flex: 1,
    fontSize: 15,
    paddingTop: 2,
  },
  stepCurrent: {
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
  changeButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    height: 46,
    borderWidth: 1.5,
    borderRadius: 23,
  },
  changeText: {
    fontSize: 15,
    fontWeight: '700',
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
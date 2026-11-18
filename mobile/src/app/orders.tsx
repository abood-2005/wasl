import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useFocusEffect } from 'expo-router';
import { useCallback } from 'react';
import { FlatList, Pressable, RefreshControl, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import ErrorState from '@/components/error-state';
import MarkLoader from '@/components/mark-loader';
import StatusBadge, { formatOrderDate } from '@/components/order-status';
import { orderKey, useOrders, type Order } from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { useGlassTop } from '@/utils/glass-header';

const MAX_THUMBNAILS = 4;

export default function OrdersScreen() {
  const { colors, t } = useSettings();
  const { orders, loading, failed, reload } = useOrders();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();

  // Loaded again each time the page opens, so a status the store changed shows.
  useFocusEffect(
    useCallback(() => {
      reload();
    }, [reload]),
  );

  if (orders.length === 0 && loading) {
    return (
      <View style={[styles.empty, { backgroundColor: colors.background }]}>
        <MarkLoader />
      </View>
    );
  }

  if (orders.length === 0 && failed) {
    return <ErrorState fill onRetry={reload} />;
  }

  if (orders.length === 0) {
    return (
      <View style={[styles.empty, { backgroundColor: colors.background }]}>
        <Ionicons name="receipt-outline" size={56} color={colors.muted} />
        <Text style={[styles.emptyTitle, { color: colors.text }]}>{t('noOrders')}</Text>
        <Text style={[styles.emptyHint, { color: colors.muted }]}>{t('noOrdersHint')}</Text>
        <Pressable onPress={() => router.dismissAll()} style={[styles.button, { backgroundColor: colors.tint }]}>
          <Text style={styles.buttonText}>{t('startShopping')}</Text>
        </Pressable>
      </View>
    );
  }

  return (
    <FlatList
      data={orders}
      keyExtractor={orderKey}
      refreshControl={
        <RefreshControl refreshing={loading} onRefresh={reload} tintColor={colors.tint} colors={[colors.tint]} />
      }
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.list, { paddingTop: 16 + top, paddingBottom: insets.bottom + 24 }]}
      scrollIndicatorInsets={{ top }}
      renderItem={({ item }) => <OrderCard order={item} />}
    />
  );
}

function OrderCard({ order }: { order: Order }) {
  const { colors, isRTL, language, t } = useSettings();
  const textAlign = 'left';
  const pieces = order.lines.reduce((sum, line) => sum + line.quantity, 0);
  const extra = order.lines.length - MAX_THUMBNAILS;

  return (
    <Pressable
      onPress={() => router.push({ pathname: '/order/[id]', params: { id: orderKey(order) } })}
      style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <View style={styles.top}>
        {order.storePhoto && <Image source={order.storePhoto} style={styles.storePhoto} contentFit="cover" />}
        <View style={styles.topText}>
          <Text numberOfLines={1} style={[styles.storeName, { color: colors.text, textAlign }]}>
            {order.storeName}
          </Text>
          <Text style={[styles.meta, { color: colors.muted, textAlign }]}>
            {order.reference} · {formatOrderDate(order, language)}
          </Text>
        </View>
        <StatusBadge status={order.status} />
      </View>

      <View style={styles.thumbnails}>
        {order.lines.slice(0, MAX_THUMBNAILS).map((line) => (
          <Image
            key={`${line.productId}-${line.size ?? ''}-${line.color ?? ''}`}
            source={line.photo}
            style={[styles.thumbnail, { backgroundColor: colors.surface }]}
            contentFit="cover"
          />
        ))}
        {extra > 0 && (
          <View style={[styles.thumbnail, styles.more, { backgroundColor: colors.surface }]}>
            <Text style={[styles.moreText, { color: colors.text }]}>+{extra}</Text>
          </View>
        )}
      </View>

      <View style={styles.bottom}>
        <Text style={[styles.meta, { color: colors.muted }]}>{t('pieces').replace('{n}', String(pieces))}</Text>
        <Text style={[styles.total, { color: colors.text }]}>{formatPrice(order.total, t('currency'))}</Text>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  list: {
    gap: 14,
    padding: 16,
  },
  empty: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
    padding: 32,
  },
  emptyTitle: {
    fontSize: 20,
    fontWeight: '700',
  },
  emptyHint: {
    fontSize: 15,
    textAlign: 'center',
  },
  button: {
    alignSelf: 'stretch',
    alignItems: 'center',
    justifyContent: 'center',
    height: 54,
    borderRadius: 27,
    marginTop: 16,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
  card: {
    gap: 14,
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 16,
  },
  top: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  storePhoto: {
    width: 40,
    height: 40,
    borderRadius: 20,
  },
  topText: {
    flex: 1,
    gap: 2,
  },
  storeName: {
    fontSize: 16,
    fontWeight: '700',
  },
  meta: {
    fontSize: 13,
  },
  thumbnails: {
    flexDirection: 'row',
    gap: 8,
  },
  thumbnail: {
    width: 56,
    height: 56,
    borderRadius: 14,
  },
  more: {
    alignItems: 'center',
    justifyContent: 'center',
  },
  moreText: {
    fontSize: 15,
    fontWeight: '700',
  },
  bottom: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  total: {
    fontSize: 17,
    fontWeight: '800',
  },
});
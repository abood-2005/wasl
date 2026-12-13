import { StyleSheet, Text, View } from 'react-native';

import type { Palette } from '@/constants/colors';
import type { StringKey } from '@/i18n/strings';
import type { Order, OrderStatus } from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';

export const STATUS_LABELS: Record<OrderStatus, StringKey> = {
  pending: 'statusPending',
  confirmed: 'statusConfirmed',
  onTheWay: 'statusOnTheWay',
  delivered: 'statusDelivered',
  cancelled: 'statusCancelled',
};

export function statusColor(status: OrderStatus, colors: Palette) {
  if (status === 'cancelled') return colors.danger;
  if (status === 'pending') return colors.star;
  return colors.tint;
}

// "12 Nov 2026" with Western digits in both languages, like the prices.
// "12 Nov 2026" with Western digits in both languages, like the prices.
export function formatDate(iso: string, language: 'en' | 'ar') {
  return new Date(iso).toLocaleDateString(language === 'ar' ? 'ar-u-nu-latn' : 'en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

// "13 Dec, 2:40 pm" for the order timeline, with Western digits in both languages.
export function formatDateTime(iso: string, language: 'en' | 'ar') {
  return new Date(iso).toLocaleString(language === 'ar' ? 'ar-u-nu-latn' : 'en-GB', {
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  });
}

export function formatOrderDate(order: Order, language: 'en' | 'ar') {
  return formatDate(order.createdAt, language);
}

// The small colored pill with the order's status.
export default function StatusBadge({ status }: { status: OrderStatus }) {
  const { colors, t } = useSettings();
  const color = statusColor(status, colors);

  return (
    <View style={[styles.badge, { borderColor: color }]}>
      <View style={[styles.dot, { backgroundColor: color }]} />
      <Text style={[styles.text, { color }]}>{t(STATUS_LABELS[status])}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    borderWidth: 1,
    borderRadius: 12,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  dot: {
    width: 7,
    height: 7,
    borderRadius: 4,
  },
  text: {
    fontSize: 12,
    fontWeight: '700',
  },
});
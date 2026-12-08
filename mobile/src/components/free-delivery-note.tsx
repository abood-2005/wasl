import Ionicons from '@expo/vector-icons/Ionicons';
import { StyleSheet, Text, View, type StyleProp, type ViewStyle } from 'react-native';

import { closedUntilDay } from '@/components/store-closed';
import type { Store } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';

// The store's free delivery offer (backend/free_delivery.py), on its page: "Free delivery on
// orders of 50,000 IQD or more", until when, and that a coupon or points don't get it.
// Nothing while the store has no offer running, or is closed.
export default function FreeDeliveryNote({ store, style }: { store: Store; style?: StyleProp<ViewStyle> }) {
  const { colors, language, t } = useSettings();
  const offer = store.freeDelivery;
  if (!offer || store.paused) return null;

  return (
    <View style={[styles.box, { borderColor: colors.tint, backgroundColor: colors.card }, style]}>
      <Ionicons name="bicycle-outline" size={22} color={colors.tint} />
      <View style={styles.text}>
        <Text style={[styles.title, { color: colors.tint, textAlign: 'left' }]}>
          {t('freeDeliveryOver').replace('{price}', formatPrice(offer.minimumIqd, t('currency')))}
        </Text>
        <Text style={[styles.message, { color: colors.muted, textAlign: 'left' }]}>
          {offer.endsOn
            ? t('freeDeliveryUntil').replace('{date}', closedUntilDay(offer.endsOn, language))
            : t('freeDeliveryNoDiscounts')}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 10,
    borderWidth: 1,
    borderRadius: 14,
    padding: 12,
  },
  text: {
    flex: 1,
    gap: 2,
  },
  title: {
    fontSize: 15,
    fontWeight: '700',
  },
  message: {
    fontSize: 14,
    lineHeight: 20,
  },
});

import Ionicons from '@expo/vector-icons/Ionicons';
import { StyleSheet, Text, View, type StyleProp, type ViewStyle } from 'react-native';

import type { Store } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

// "10 January" (and the year when it isn't this year), with Western digits in both languages.
export function closedUntilDay(until: string, language: 'en' | 'ar') {
  const day = new Date(`${until}T12:00:00`);
  return day.toLocaleDateString(language === 'ar' ? 'ar-u-nu-latn' : 'en-GB', {
    day: 'numeric',
    month: 'long',
    ...(day.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}),
  });
}

// The store closed itself to orders until a day (seller site, Settings): "Closed until
// 10 January" and the store's own message. Nothing when the store is open.
export default function StoreClosed({ store, style }: { store: Store; style?: StyleProp<ViewStyle> }) {
  const { colors, language, t, isRTL } = useSettings();
  if (!store.paused) return null;
  const textAlign = isRTL ? 'right' : 'left';

  return (
    <View style={[styles.box, { borderColor: colors.danger, backgroundColor: colors.card }, style]}>
      <Ionicons name="moon-outline" size={22} color={colors.danger} />
      <View style={styles.text}>
        <Text style={[styles.title, { color: colors.danger, textAlign }]}>
          {t('storeClosedUntil').replace('{date}', closedUntilDay(store.paused.until, language))}
        </Text>
        {store.paused.message ? (
          <Text style={[styles.message, { color: colors.text, textAlign }]}>{store.paused.message}</Text>
        ) : (
          <Text style={[styles.message, { color: colors.muted, textAlign }]}>{t('storeClosedNoOrders')}</Text>
        )}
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

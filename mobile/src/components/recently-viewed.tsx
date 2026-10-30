import { Image } from 'expo-image';
import { router } from 'expo-router';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';

import HeartButton from '@/components/heart-button';
import type { ProductCardItem } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';

const CARD_WIDTH = 150;

type Props = {
  products: ProductCardItem[];
};

// The dark "Recently viewed" box on Home, with a row of products that scrolls sideways.
export default function RecentlyViewed({ products }: Props) {
  const { colors, isDark, isRTL, t } = useSettings();
  const textAlign = isRTL ? 'right' : 'left';

  if (products.length === 0) {
    return null;
  }

  return (
    <View style={[styles.box, { backgroundColor: isDark ? colors.card : '#1B211E' }]}>
      <Text style={[styles.small, { textAlign }]}>{t('jumpBackIn')}</Text>

      {/* A sideways list only flips properly with the phone's own right-to-left setting,
          so it stays left-to-right and is mirrored ("inverted") for Arabic instead. */}
      <FlatList
        horizontal
        inverted={isRTL}
        data={products}
        keyExtractor={(item) => item.id}
        showsHorizontalScrollIndicator={false}
        style={styles.list}
        contentContainerStyle={styles.listContent}
        renderItem={({ item }) => (
          <Pressable
            onPress={() => router.push({ pathname: '/product/[id]', params: { id: item.id } })}
            style={[styles.card, { backgroundColor: colors.surface, direction: isRTL ? 'rtl' : 'ltr' }]}>
            <Image source={{ uri: item.photo }} style={styles.photo} contentFit="cover" transition={200} />
            <View style={styles.price}>
              <Text style={styles.priceText}>{formatPrice(item.price, t('currency'))}</Text>
            </View>
            <HeartButton productId={item.id} size={34} style={styles.heart} />
          </Pressable>
        )}
      />

      <Text style={[styles.big, { textAlign }]}>{t('recentlyViewed')}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    borderRadius: 28,
    paddingVertical: 18,
    marginBottom: 8,
  },
  small: {
    color: 'rgba(255, 255, 255, 0.8)',
    fontSize: 15,
    paddingHorizontal: 18,
  },
  list: {
    direction: 'ltr',
    marginVertical: 14,
  },
  listContent: {
    gap: 12,
    paddingHorizontal: 18,
  },
  card: {
    width: CARD_WIDTH,
    height: CARD_WIDTH,
    borderRadius: 20,
    overflow: 'hidden',
  },
  photo: {
    width: '100%',
    height: '100%',
  },
  price: {
    position: 'absolute',
    top: 10,
    start: 10,
    borderRadius: 12,
    paddingHorizontal: 8,
    paddingVertical: 3,
    backgroundColor: 'rgba(0, 0, 0, 0.45)',
  },
  priceText: {
    color: '#FFFFFF',
    fontSize: 13,
    fontWeight: '600',
  },
  heart: {
    position: 'absolute',
    bottom: 10,
    end: 10,
  },
  big: {
    color: '#FFFFFF',
    fontSize: 30,
    fontWeight: '800',
    paddingHorizontal: 18,
  },
});
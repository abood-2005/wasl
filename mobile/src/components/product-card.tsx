import { Image } from 'expo-image';
import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import HeartButton from '@/components/heart-button';
import RatingStars from '@/components/rating-stars';
import type { ProductCardItem } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';

type Props = {
  product: ProductCardItem;
  width: number;
  // Off on the store's own page, where every card is from the same store.
  showStore?: boolean;
};

export default function ProductCard({ product, width, showStore = true }: Props) {
  const { colors, isRTL, t } = useSettings();
  const textAlign = isRTL ? 'right' : 'left';

  function openProduct() {
    router.push({ pathname: '/product/[id]', params: { id: product.id } });
  }

  return (
    <Pressable onPress={openProduct} style={{ width }}>
      <View style={[styles.photoBox, { backgroundColor: colors.surface }]}>
        <Image source={{ uri: product.photo }} style={styles.photo} contentFit="cover" transition={200} />
        <HeartButton productId={product.id} style={styles.heart} />
      </View>

      <View style={styles.info}>
        {showStore && (
          <Text numberOfLines={1} style={[styles.store, { color: colors.muted, textAlign }]}>
            {product.storeName}
          </Text>
        )}
        <Text numberOfLines={1} style={[styles.name, { color: colors.text, textAlign }]}>
          {product.name}
        </Text>
        <RatingStars rating={product.rating} count={product.ratingCount} size={13} />
        <Text style={[styles.price, { color: colors.text, textAlign }]}>{formatPrice(product.price, t('currency'))}</Text>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  photoBox: {
    borderRadius: 22,
    overflow: 'hidden',
  },
  photo: {
    width: '100%',
    aspectRatio: 1,
  },
  heart: {
    position: 'absolute',
    bottom: 10,
    end: 10,
  },
  info: {
    gap: 3,
    paddingHorizontal: 4,
    paddingTop: 8,
  },
  store: {
    fontSize: 13,
  },
  name: {
    fontSize: 15,
    fontWeight: '600',
  },
  price: {
    fontSize: 16,
    fontWeight: '700',
  },
});
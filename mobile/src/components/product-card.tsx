import { Image } from 'expo-image';
import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { ProductCardItem } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';

type Props = {
  product: ProductCardItem;
  width: number;
};

export default function ProductCard({ product, width }: Props) {
  const { colors, isRTL, t } = useSettings();
  const textAlign = isRTL ? 'right' : 'left';

  function openProduct() {
    router.push({ pathname: '/product/[id]', params: { id: product.id } });
  }

  return (
    <Pressable onPress={openProduct} style={[styles.card, { width, backgroundColor: colors.card }]}>
      <Image source={{ uri: product.photo }} style={styles.photo} contentFit="cover" transition={200} />
      <View style={styles.info}>
        <Text numberOfLines={1} style={[styles.name, { color: colors.text, textAlign }]}>
          {product.name}
        </Text>
        <Text style={[styles.price, { color: colors.text, textAlign }]}>{formatPrice(product.price, t('currency'))}</Text>
        <Text numberOfLines={1} style={[styles.store, { color: colors.muted, textAlign }]}>
          {product.storeName}
        </Text>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: 12,
    overflow: 'hidden',
  },
  photo: {
    width: '100%',
    aspectRatio: 1,
  },
  info: {
    gap: 2,
    padding: 10,
  },
  name: {
    fontSize: 14,
  },
  price: {
    fontSize: 15,
    fontWeight: '700',
  },
  store: {
    fontSize: 12,
  },
});
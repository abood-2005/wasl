import { Image } from 'expo-image';
import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { tourTarget } from '@/components/first-tour';
import HeartButton from '@/components/heart-button';
import { usePeek } from '@/components/photo-peek';
import PriceTag, { isOnSale, SaleBadge } from '@/components/price-tag';
import RatingStars from '@/components/rating-stars';
import type { ProductCardItem } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

type Props = {
  product: ProductCardItem;
  width: number;
  // Off on the store's own page, where every card is from the same store.
  showStore?: boolean;
  // White text, for the dark Recently viewed box.
  onDark?: boolean;
  // The card the first-open tour points at (Home's first one).
  tour?: boolean;
  // Off on Home, where the cards show no stars.
  showRating?: boolean;
  // On an event's page: the product page knows it was opened from the event.
  eventId?: string;
};

export default function ProductCard({
  product,
  width,
  showStore = true,
  onDark = false,
  tour = false,
  showRating = true,
  eventId,
}: Props) {
  const { colors } = useSettings();
  const textColor = onDark ? '#FFFFFF' : colors.text;
  const mutedColor = onDark ? 'rgba(255, 255, 255, 0.65)' : colors.muted;
  const peek = usePeek();

  function openProduct() {
    router.push({
      pathname: '/product/[id]',
      params: eventId ? { id: product.id, eventId } : { id: product.id },
    });
  }

  return (
    // Holding the card shows its photo big until the finger lets go.
    <Pressable
      ref={tour ? tourTarget('product') : undefined}
      onPress={openProduct}
      onLongPress={() => peek.show(product)}
      onPressOut={peek.hide}
      delayLongPress={300}
      style={{ width }}>
      <View style={[styles.photoBox, { backgroundColor: colors.surface }]}>
        <Image source={product.photo} style={styles.photo} contentFit="cover" transition={200} />
        {isOnSale(product) && (
          <View style={styles.sale}>
            <SaleBadge price={product.price} wasPrice={product.wasPrice as number} />
          </View>
        )}
        <View ref={tour ? tourTarget('heart') : undefined} collapsable={false} style={styles.heart}>
          <HeartButton productId={product.id} />
        </View>
      </View>

      <View style={styles.info}>
        {showStore && (
          <Text numberOfLines={1} style={[styles.store, { color: mutedColor, textAlign: 'left' }]}>
            {product.storeName}
          </Text>
        )}
        <Text numberOfLines={1} style={[styles.name, { color: textColor, textAlign: 'left' }]}>
          {product.name}
        </Text>
        {showRating && (
          <RatingStars rating={product.rating} count={product.ratingCount} size={13} countColor={mutedColor} />
        )}
        <PriceTag
          price={product.price}
          wasPrice={product.wasPrice}
          style={styles.price}
          color={textColor}
          mutedColor={mutedColor}
          keepColor={onDark}
        />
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
  sale: {
    position: 'absolute',
    top: 10,
    start: 10,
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
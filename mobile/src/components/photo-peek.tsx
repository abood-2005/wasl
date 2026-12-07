import { Image } from 'expo-image';
import { createContext, useCallback, useContext, useMemo, useRef, useState, type PropsWithChildren } from 'react';
import { Animated, Easing, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import PriceTag from '@/components/price-tag';
import RatingStars from '@/components/rating-stars';
import type { ProductCardItem } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { peekFeedback } from '@/utils/haptics';

const OPEN = 220;
const CLOSE = 160;

type Peek = {
  // Shows the product's photo big in the middle of the screen, until `hide`.
  show: (product: ProductCardItem) => void;
  hide: () => void;
};

type PeekState = {
  product: ProductCardItem | null;
  appear: Animated.Value;
};

const PeekContext = createContext<Peek>({ show: () => {}, hide: () => {} });
const PeekStateContext = createContext<PeekState | null>(null);

export function usePeek() {
  return useContext(PeekContext);
}

// Holding a product card shows its photo big, like holding a post on Instagram; letting go hides it.
export function PeekProvider({ children }: PropsWithChildren) {
  const [product, setProduct] = useState<ProductCardItem | null>(null);
  const shown = useRef(false);
  const [appear] = useState(() => new Animated.Value(0));

  const show = useCallback(
    (next: ProductCardItem) => {
      shown.current = true;
      setProduct(next);
      peekFeedback();
      appear.stopAnimation();
      appear.setValue(0);
      Animated.timing(appear, {
        toValue: 1,
        duration: OPEN,
        easing: Easing.bezier(0.23, 1, 0.32, 1),
        useNativeDriver: true,
      }).start();
    },
    [appear],
  );

  const hide = useCallback(() => {
    if (!shown.current) return;
    shown.current = false;
    Animated.timing(appear, { toValue: 0, duration: CLOSE, easing: Easing.in(Easing.quad), useNativeDriver: true }).start(
      ({ finished }) => {
        // A new hold may have started while this one faded out.
        if (finished && !shown.current) setProduct(null);
      },
    );
  }, [appear]);

  const peek = useMemo(() => ({ show, hide }), [show, hide]);
  const state = useMemo(() => ({ product, appear }), [product, appear]);

  return (
    <PeekContext.Provider value={peek}>
      <PeekStateContext.Provider value={state}>{children}</PeekStateContext.Provider>
    </PeekContext.Provider>
  );
}

// The big photo, drawn over every screen. It takes no touches, so the finger stays on the card
// and the card knows when it is let go.
export function PeekOverlay() {
  const state = useContext(PeekStateContext);
  const { colors } = useSettings();
  const { width } = useWindowDimensions();
  if (!state?.product) return null;

  const { product, appear } = state;
  const cardWidth = Math.min(width - 40, 440);
  const scale = appear.interpolate({ inputRange: [0, 1], outputRange: [0.88, 1] });

  return (
    <Animated.View style={[styles.backdrop, { opacity: appear }]}>
      <Animated.View
        style={[styles.card, { width: cardWidth, backgroundColor: colors.card, transform: [{ scale }] }]}>
        <Text numberOfLines={1} style={[styles.store, { color: colors.text, textAlign: 'left' }]}>
          {product.storeName}
        </Text>
        <Image
          source={product.photo}
          style={[styles.photo, { backgroundColor: colors.surface }]}
          contentFit="cover"
        />
        <View style={styles.info}>
          <Text numberOfLines={1} style={[styles.name, { color: colors.text, textAlign: 'left' }]}>
            {product.name}
          </Text>
          <RatingStars rating={product.rating} count={product.ratingCount} size={14} countColor={colors.muted} />
          <PriceTag
            price={product.price}
            wasPrice={product.wasPrice}
            style={styles.price}
            color={colors.text}
            mutedColor={colors.muted}
          />
        </View>
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: 'rgba(0, 0, 0, 0.55)',
    pointerEvents: 'none',
  },
  card: {
    borderRadius: 26,
    overflow: 'hidden',
  },
  store: {
    fontSize: 15,
    fontWeight: '700',
    paddingHorizontal: 16,
    paddingVertical: 12,
  },
  photo: {
    width: '100%',
    aspectRatio: 1,
  },
  info: {
    gap: 4,
    padding: 16,
  },
  name: {
    fontSize: 17,
    fontWeight: '600',
  },
  price: {
    fontSize: 18,
    fontWeight: '700',
  },
});
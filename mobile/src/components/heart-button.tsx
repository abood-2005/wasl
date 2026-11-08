import Ionicons from '@expo/vector-icons/Ionicons';
import { useLayoutEffect, useRef, useState } from 'react';
import { Animated, Easing, Pressable, StyleSheet, type StyleProp, type ViewStyle } from 'react-native';

import { useFavorites } from '@/favorites/favorites-context';
import { useSettings } from '@/settings/settings-context';

type Props = {
  productId: string;
  size?: number;
  style?: StyleProp<ViewStyle>;
};

const DARK = 'rgba(0, 0, 0, 0.35)';
// Fast at the start, soft at the end.
const EASE_OUT = Easing.bezier(0.23, 1, 0.32, 1);

// The round ♡ on product photos; green once the product is saved.
// On a tap the old heart slides up and fades out while the new one slides up into its place,
// the circle fades to green (or back), and a saved heart gives a small pop.
export default function HeartButton({ productId, size = 38, style }: Props) {
  const { colors, t } = useSettings();
  const { isFavoriteProduct, toggleProduct } = useFavorites();
  const favorite = isFavoriteProduct(productId);
  const iconSize = Math.round(size * 0.52);
  const travel = size * 0.6;

  // 1 normally, a little smaller while the finger is down.
  const [press] = useState(() => new Animated.Value(1));
  // 0 = dark circle, 1 = green circle.
  const [fill] = useState(() => new Animated.Value(favorite ? 1 : 0));
  // Goes 0 → 1 while the hearts swap; 1 when nothing is moving.
  const [swap] = useState(() => new Animated.Value(1));
  // The heart that is sliding out (true = filled), or null when none is.
  const [leaving, setLeaving] = useState<boolean | null>(null);
  const last = useRef({ productId, favorite });

  // Runs before the screen is drawn, so the new heart never flashes in its final place first.
  useLayoutEffect(() => {
    const before = last.current;
    last.current = { productId, favorite };

    // A list reused this button for another product: jump straight there, no animation.
    if (before.productId !== productId) {
      fill.setValue(favorite ? 1 : 0);
      swap.setValue(1);
      setLeaving(null);
      return;
    }
    if (before.favorite === favorite) return;

    setLeaving(before.favorite);
    swap.setValue(0);
    Animated.parallel([
      Animated.timing(swap, { toValue: 1, duration: 280, easing: EASE_OUT, useNativeDriver: false }),
      Animated.timing(fill, { toValue: favorite ? 1 : 0, duration: 200, easing: EASE_OUT, useNativeDriver: false }),
    ]).start(({ finished }) => {
      if (finished) setLeaving(null);
    });
  }, [productId, favorite, fill, swap]);

  function pressIn() {
    Animated.timing(press, { toValue: 0.88, duration: 90, easing: EASE_OUT, useNativeDriver: false }).start();
  }

  function pressOut() {
    Animated.spring(press, { toValue: 1, speed: 18, bounciness: 12, useNativeDriver: false }).start();
  }

  const outgoing = {
    opacity: swap.interpolate({ inputRange: [0, 1], outputRange: [1, 0] }),
    transform: [{ translateY: swap.interpolate({ inputRange: [0, 1], outputRange: [0, -travel] }) }],
  };
  const incoming = {
    opacity: swap,
    transform: [
      { translateY: swap.interpolate({ inputRange: [0, 1], outputRange: [travel, 0] }) },
      // Only a newly saved heart pops; taking it off just slides.
      { scale: favorite ? swap.interpolate({ inputRange: [0, 0.6, 1], outputRange: [0.6, 1.2, 1] }) : 1 },
    ],
  };

  return (
    <Pressable
      onPress={() => toggleProduct(productId)}
      onPressIn={pressIn}
      onPressOut={pressOut}
      hitSlop={8}
      accessibilityLabel={favorite ? t('removeFavorite') : t('addFavorite')}
      style={style}>
      <Animated.View
        style={[
          styles.button,
          {
            width: size,
            height: size,
            borderRadius: size / 2,
            backgroundColor: fill.interpolate({ inputRange: [0, 1], outputRange: [DARK, colors.accent] }),
            transform: [{ scale: press }],
          },
        ]}>
        {leaving !== null && (
          <Animated.View style={[StyleSheet.absoluteFill, styles.center, outgoing]}>
            <Ionicons name={leaving ? 'heart' : 'heart-outline'} size={iconSize} color="#FFFFFF" />
          </Animated.View>
        )}
        <Animated.View style={[styles.center, incoming]}>
          <Ionicons name={favorite ? 'heart' : 'heart-outline'} size={iconSize} color="#FFFFFF" />
        </Animated.View>
      </Animated.View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
  center: {
    alignItems: 'center',
    justifyContent: 'center',
  },
});
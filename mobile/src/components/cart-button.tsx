import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useCart } from '@/cart/cart-context';
import { useSettings } from '@/settings/settings-context';

type Props = {
  // "header": plain icon in a page's top bar. "photo": white circle on top of the store's photo.
  variant?: 'header' | 'photo';
};

// The cart icon with the number of pieces, shown on every page so the cart is always one tap away.
// (The tabs have their own round cart button next to the tab bar.)
export default function CartButton({ variant = 'header' }: Props) {
  const { colors, t } = useSettings();
  const { count } = useCart();
  const onPhoto = variant === 'photo';

  return (
    <Pressable
      onPress={() => router.push('/cart')}
      hitSlop={8}
      accessibilityLabel={count > 0 ? `${t('cart')} (${count})` : t('cart')}
      style={onPhoto ? styles.photo : styles.header}>
      <Ionicons name="cart-outline" size={onPhoto ? 22 : 25} color={onPhoto ? '#141A17' : colors.text} />
      {count > 0 && (
        <View style={[styles.badge, { backgroundColor: colors.tint }]}>
          <Text style={styles.badgeText}>{count > 99 ? '99+' : count}</Text>
        </View>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  header: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 40,
    height: 40,
  },
  photo: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: 'rgba(255, 255, 255, 0.92)',
  },
  badge: {
    position: 'absolute',
    top: 0,
    end: -2,
    minWidth: 18,
    height: 18,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: 9,
    paddingHorizontal: 4,
  },
  badgeText: {
    color: '#FFFFFF',
    fontSize: 10,
    fontWeight: '700',
  },
});
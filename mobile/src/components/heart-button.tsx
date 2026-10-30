import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, type StyleProp, type ViewStyle } from 'react-native';

import { useFavorites } from '@/favorites/favorites-context';
import { useSettings } from '@/settings/settings-context';

type Props = {
  productId: string;
  size?: number;
  style?: StyleProp<ViewStyle>;
};

// The round ♡ on product photos; green once the product is saved.
export default function HeartButton({ productId, size = 38, style }: Props) {
  const { colors, t } = useSettings();
  const { isFavoriteProduct, toggleProduct } = useFavorites();
  const favorite = isFavoriteProduct(productId);

  return (
    <Pressable
      onPress={() => toggleProduct(productId)}
      hitSlop={8}
      accessibilityLabel={favorite ? t('removeFavorite') : t('addFavorite')}
      style={[
        styles.button,
        {
          width: size,
          height: size,
          borderRadius: size / 2,
          backgroundColor: favorite ? colors.tint : 'rgba(0, 0, 0, 0.35)',
        },
        style,
      ]}>
      <Ionicons name={favorite ? 'heart' : 'heart-outline'} size={Math.round(size * 0.52)} color="#FFFFFF" />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    alignItems: 'center',
    justifyContent: 'center',
  },
});
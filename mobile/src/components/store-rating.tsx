import Ionicons from '@expo/vector-icons/Ionicons';
import { StyleSheet, Text, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';
import { formatCount } from '@/utils/format';

type Props = {
  rating: number;
  count: number;
  size?: number;
  // White on top of the store's photo; the normal text color everywhere else.
  color?: string;
};

// A store's rating as "4.5 ★ (1.2K)": the average, a star, then how many customers rated.
// Products show stars instead (rating-stars.tsx).
export default function StoreRating({ rating, count, size = 15, color }: Props) {
  const { colors } = useSettings();
  const textColor = color ?? colors.text;

  return (
    <View style={styles.row}>
      <Text style={[styles.value, { color: textColor, fontSize: size }]}>{rating.toFixed(1)}</Text>
      <Ionicons name="star" size={size - 1} color={textColor} />
      <Text style={[styles.value, { color: textColor, fontSize: size }]}>({formatCount(count)})</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
  },
  value: {
    fontWeight: '600',
  },
});
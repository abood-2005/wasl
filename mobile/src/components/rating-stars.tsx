import Ionicons from '@expo/vector-icons/Ionicons';
import { StyleSheet, Text, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';
import { formatCount } from '@/utils/format';

type Props = {
  rating: number;
  count: number;
  size?: number;
  // For the number of ratings; a lighter color on the dark Recently viewed box.
  countColor?: string;
};

export default function RatingStars({ rating, count, size = 14, countColor }: Props) {
  const { colors, isRTL } = useSettings();

  return (
    <View style={styles.row}>
      {[1, 2, 3, 4, 5].map((n) => {
        const half = rating < n && rating >= n - 0.5;
        const name = rating >= n ? 'star' : half ? 'star-half' : 'star-outline';
        return (
          <Ionicons
            key={n}
            name={name}
            size={size}
            color={colors.star}
            // The half star is drawn filled on the left; flip it for right-to-left.
            style={half && isRTL ? styles.flipped : undefined}
          />
        );
      })}
      <Text style={[styles.count, { color: countColor ?? colors.muted, fontSize: size - 1 }]}>
        ({formatCount(count)})
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 1,
  },
  flipped: {
    transform: [{ scaleX: -1 }],
  },
  count: {
    marginStart: 4,
  },
});
import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';

type Props = {
  // 0 means "not rated yet".
  value: number;
  // Leave it out to only show the stars.
  onChange?: (value: number) => void;
  size?: number;
};

// Five stars to tap for a rating from 1 to 5, or to show one.
export default function StarPicker({ value, onChange, size = 30 }: Props) {
  const { colors } = useSettings();

  return (
    <View style={styles.row}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Pressable
          key={n}
          onPress={onChange ? () => onChange(n) : undefined}
          disabled={!onChange}
          hitSlop={4}
          accessibilityLabel={`${n} / 5`}
          accessibilityState={{ selected: value === n }}>
          <Ionicons name={n <= value ? 'star' : 'star-outline'} size={size} color={n <= value ? colors.star : colors.muted} />
        </Pressable>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    gap: 6,
  },
});
import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';

type Props = {
  value: number;
  max: number;
  onChange: (value: number) => void;
};

// The "−  1  +" pill. It never goes below 1 or above `max` (the stock left).
export default function QuantityStepper({ value, max, onChange }: Props) {
  const { colors } = useSettings();
  const canLower = value > 1;
  const canRaise = value < max;

  return (
    <View style={[styles.pill, { borderColor: colors.border, backgroundColor: colors.card }]}>
      <Pressable
        onPress={() => onChange(value - 1)}
        disabled={!canLower}
        hitSlop={8}
        accessibilityLabel="−"
        style={styles.button}>
        <Ionicons name="remove" size={22} color={canLower ? colors.text : colors.border} />
      </Pressable>
      <Text style={[styles.value, { color: colors.text }]}>{value}</Text>
      <Pressable
        onPress={() => onChange(value + 1)}
        disabled={!canRaise}
        hitSlop={8}
        accessibilityLabel="+"
        style={styles.button}>
        <Ionicons name="add" size={22} color={canRaise ? colors.text : colors.border} />
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  pill: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    borderWidth: 1,
    borderRadius: 28,
    paddingHorizontal: 6,
  },
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 46,
    height: 50,
  },
  value: {
    minWidth: 32,
    textAlign: 'center',
    fontSize: 18,
    fontWeight: '600',
  },
});
import { Pressable, StyleSheet, Text } from 'react-native';

import { useSettings } from '@/settings/settings-context';

type Props = {
  label: string;
  selected: boolean;
  onPress: () => void;
  // Shown faded and crossed out, and can't be pressed (for example a sold-out size).
  disabled?: boolean;
  // Shown faded and crossed out, but can still be pressed (a sold-out size, for "Notify me").
  crossedOut?: boolean;
};

export default function Chip({ label, selected, onPress, disabled = false, crossedOut = false }: Props) {
  const { colors } = useSettings();
  const faded = disabled || crossedOut;

  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityState={{ selected, disabled }}
      style={[
        styles.chip,
        { borderColor: selected ? colors.tint : colors.border, backgroundColor: selected ? colors.tint : 'transparent' },
        faded && !selected && styles.disabled,
      ]}>
      <Text
        style={[styles.label, { color: selected ? '#FFFFFF' : colors.text }, faded && styles.crossedOut]}>
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  chip: {
    borderWidth: 1,
    borderRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  label: {
    fontSize: 14,
  },
  disabled: {
    opacity: 0.4,
  },
  crossedOut: {
    textDecorationLine: 'line-through',
  },
});
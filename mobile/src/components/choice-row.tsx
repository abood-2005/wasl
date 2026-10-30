import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';

type Props<T extends string> = {
  options: { value: T; label: string }[];
  selected: T;
  onSelect: (value: T) => void;
};

export default function ChoiceRow<T extends string>({ options, selected, onSelect }: Props<T>) {
  const { colors } = useSettings();

  return (
    <View style={[styles.row, { borderColor: colors.border }]}>
      {options.map((option) => {
        const active = option.value === selected;
        return (
          <Pressable
            key={option.value}
            onPress={() => onSelect(option.value)}
            style={[styles.option, active && { backgroundColor: colors.tint }]}>
            <Text style={[styles.label, { color: active ? '#FFFFFF' : colors.text }]}>{option.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    borderWidth: 1,
    borderRadius: 10,
    overflow: 'hidden',
  },
  option: {
    flex: 1,
    alignItems: 'center',
    paddingVertical: 10,
  },
  label: {
    fontSize: 15,
    fontWeight: '500',
  },
});
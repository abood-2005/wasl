import { Image } from 'expo-image';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { COLOR_LABELS, COLOR_SWATCHES, type Color } from '@/data/colors';
import type { ColorOption } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { tapFeedback } from '@/utils/haptics';

type Props = {
  options: ColorOption[];
  selected: Color | null;
  onSelect: (color: Color) => void;
};

const SIZE = 44;

// The product page's colours, like Shein: "Colour: Black" and a round button for each colour,
// showing the colour's own photo when the seller added one, otherwise its swatch. Sold-out
// colours (stock 0) are faded; choosing one offers "Notify me".
export default function ColorPicker({ options, selected, onSelect }: Props) {
  const { colors, t } = useSettings();

  return (
    <View style={styles.wrapper}>
      <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>
        {t('color')}
        {selected && <Text style={[styles.chosen, { color: colors.muted }]}>: {t(COLOR_LABELS[selected])}</Text>}
      </Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row}>
        {options.map((option) => {
          const isSelected = option.color === selected;
          return (
            <Pressable
              key={option.color}
              onPress={() => {
                if (isSelected) return;
                tapFeedback();
                onSelect(option.color);
              }}
              accessibilityRole="button"
              accessibilityLabel={t(COLOR_LABELS[option.color])}
              accessibilityState={{ selected: isSelected }}
              hitSlop={4}
              style={[
                styles.ring,
                { borderColor: isSelected ? colors.tint : 'transparent' },
                option.stock === 0 && !isSelected && styles.soldOut,
              ]}>
              {option.photo ? (
                <Image
                  source={option.photo}
                  contentFit="cover"
                  style={[styles.inner, { borderColor: colors.border, backgroundColor: colors.surface }]}
                />
              ) : (
                <Swatch color={option.color} border={colors.border} />
              )}
            </Pressable>
          );
        })}
      </ScrollView>
    </View>
  );
}

// A round swatch; Multicolour is four colours in quarters.
export function Swatch({ color, border, size = SIZE - 4 }: { color: Color; border: string; size?: number }) {
  const fill = COLOR_SWATCHES[color];
  const shape = { width: size, height: size, borderRadius: size / 2, borderColor: border };
  if (fill) return <View style={[styles.swatch, shape, { backgroundColor: fill }]} />;
  return (
    <View style={[styles.swatch, styles.quarters, shape]}>
      {['#D62828', '#F5D33B', '#2F6FDE', '#2E8B57'].map((quarter) => (
        <View key={quarter} style={[styles.quarter, { backgroundColor: quarter }]} />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  wrapper: {
    gap: 10,
  },
  // A sold-out colour, still chosen for "Notify me".
  soldOut: {
    opacity: 0.35,
  },
  label: {
    fontSize: 17,
    fontWeight: '600',
  },
  chosen: {
    fontSize: 16,
    fontWeight: '400',
  },
  row: {
    gap: 6,
  },
  ring: {
    alignItems: 'center',
    justifyContent: 'center',
    width: SIZE + 4,
    height: SIZE + 4,
    borderRadius: (SIZE + 4) / 2,
    borderWidth: 2,
  },
  inner: {
    width: SIZE - 4,
    height: SIZE - 4,
    borderRadius: (SIZE - 4) / 2,
    borderWidth: StyleSheet.hairlineWidth,
  },
  swatch: {
    borderWidth: StyleSheet.hairlineWidth,
    overflow: 'hidden',
  },
  quarters: {
    flexDirection: 'row',
    flexWrap: 'wrap',
  },
  quarter: {
    width: '50%',
    height: '50%',
  },
});

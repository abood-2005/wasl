import { useEffect, useState } from 'react';
import { Animated, StyleSheet, View, type DimensionValue, type StyleProp, type ViewStyle } from 'react-native';

import { useSettings } from '@/settings/settings-context';

// Grey shapes that gently pulse while something loads, shaped like what is coming,
// so a page feels ready sooner than with a spinner.

type BlockProps = {
  width: DimensionValue;
  height: DimensionValue;
  radius?: number;
  style?: StyleProp<ViewStyle>;
};

export function SkeletonBlock({ width, height, radius = 10, style }: BlockProps) {
  const { colors } = useSettings();
  const [opacity] = useState(() => new Animated.Value(0.55));

  useEffect(() => {
    const pulse = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 1, duration: 700, useNativeDriver: true }),
        Animated.timing(opacity, { toValue: 0.55, duration: 700, useNativeDriver: true }),
      ]),
    );
    pulse.start();
    return () => pulse.stop();
  }, [opacity]);

  return (
    <Animated.View
      style={[{ width, height, borderRadius: radius, backgroundColor: colors.surface, opacity }, style]}
    />
  );
}

// The shape of a product card: square photo, then store, name, stars and price lines.
export function SkeletonCard({ width }: { width: number }) {
  return (
    <View style={{ width }}>
      <SkeletonBlock width={width} height={width} radius={22} />
      <View style={styles.lines}>
        <SkeletonBlock width="45%" height={11} radius={6} />
        <SkeletonBlock width="80%" height={14} radius={7} />
        <SkeletonBlock width="55%" height={11} radius={6} />
        <SkeletonBlock width="40%" height={15} radius={7} />
      </View>
    </View>
  );
}

// Rows of two card shapes, for a grid that is still loading.
export function SkeletonGrid({ cardWidth, rows = 3 }: { cardWidth: number; rows?: number }) {
  return (
    <View style={styles.grid}>
      {Array.from({ length: rows }, (_, row) => (
        <View key={row} style={styles.row}>
          <SkeletonCard width={cardWidth} />
          <SkeletonCard width={cardWidth} />
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  lines: {
    gap: 7,
    paddingHorizontal: 4,
    paddingTop: 10,
  },
  grid: {
    gap: 20,
  },
  row: {
    flexDirection: 'row',
    gap: 14,
  },
});
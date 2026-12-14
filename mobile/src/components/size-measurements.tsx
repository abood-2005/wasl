import Ionicons from '@expo/vector-icons/Ionicons';
import { StyleSheet, Text, View } from 'react-native';

import { MEASUREMENTS, type Measurement } from '@/data/types';
import type { StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';

const LABELS: Record<Measurement, StringKey> = {
  length: 'measureLength',
  width: 'measureWidth',
  chest: 'measureChest',
  sleeve: 'measureSleeve',
  shoulder: 'measureShoulder',
};

type Props = {
  // The chosen size's name, or null before one is chosen.
  sizeLabel: string | null;
  // The ones the category asks for (all five on older products).
  values: Partial<Record<Measurement, number>> | null;
};

// The chosen size's measurements as a card of tiles; before a size is chosen, a hint.
export default function SizeMeasurements({ sizeLabel, values }: Props) {
  const { colors, t } = useSettings();

  if (!sizeLabel) {
    return (
      <View style={[styles.hint, { backgroundColor: colors.surface }]}>
        <Ionicons name="resize-outline" size={18} color={colors.muted} />
        <Text style={[styles.hintText, { color: colors.muted }]}>{t('measurementsHint')}</Text>
      </View>
    );
  }
  const shown = values ? MEASUREMENTS.filter((key) => typeof values[key] === 'number') : [];
  // This size has no measurements (it had no stock when the product was saved).
  if (!values || shown.length === 0) {
    return null;
  }

  return (
    <View style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <View style={styles.header}>
        <Ionicons name="resize-outline" size={18} color={colors.tint} />
        <Text style={[styles.title, { color: colors.text }]}>
          {t('measurements')} · {sizeLabel}
        </Text>
        <Text style={[styles.unit, { color: colors.muted }]}>{t('centimetres')}</Text>
      </View>
      <View style={styles.tiles}>
        {shown.map((key) => (
          <View key={key} style={[styles.tile, { backgroundColor: colors.surface }]}>
            <Text style={[styles.value, { color: colors.text }]}>{values[key]}</Text>
            <Text numberOfLines={1} style={[styles.tileLabel, { color: colors.muted }]}>
              {t(LABELS[key])}
            </Text>
          </View>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  hint: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    paddingVertical: 12,
    paddingHorizontal: 14,
    borderRadius: 16,
  },
  hintText: {
    flex: 1,
    fontSize: 14,
  },
  card: {
    gap: 12,
    padding: 14,
    borderRadius: 20,
    borderWidth: StyleSheet.hairlineWidth,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  title: {
    flex: 1,
    fontSize: 16,
    fontWeight: '700',
  },
  unit: {
    fontSize: 13,
    fontWeight: '600',
  },
  tiles: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  tile: {
    flexGrow: 1,
    flexBasis: '30%',
    minWidth: 90,
    alignItems: 'center',
    gap: 2,
    paddingVertical: 12,
    paddingHorizontal: 8,
    borderRadius: 14,
  },
  value: {
    fontSize: 20,
    fontWeight: '800',
  },
  tileLabel: {
    fontSize: 12,
  },
});
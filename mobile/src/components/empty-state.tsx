import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';

type Props = {
  icon: ComponentProps<typeof Ionicons>['name'];
  title: string;
  hint: string;
};

// The big icon with a short message shown when a list has nothing in it.
export default function EmptyState({ icon, title, hint }: Props) {
  const { colors } = useSettings();

  return (
    <View style={styles.empty}>
      <Ionicons name={icon} size={52} color={colors.muted} />
      <Text style={[styles.title, { color: colors.text }]}>{title}</Text>
      <Text style={[styles.hint, { color: colors.muted }]}>{hint}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  empty: {
    alignItems: 'center',
    gap: 8,
    paddingHorizontal: 32,
    paddingTop: 56,
  },
  title: {
    fontSize: 19,
    fontWeight: '700',
    textAlign: 'center',
  },
  hint: {
    fontSize: 15,
    textAlign: 'center',
  },
});
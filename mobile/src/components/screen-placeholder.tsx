import { Link, type Href } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';

type Props = {
  title: string;
  links?: { label: string; href: Href }[];
};

export default function ScreenPlaceholder({ title, links = [] }: Props) {
  const { colors } = useSettings();

  return (
    <View style={[styles.container, { backgroundColor: colors.background }]}>
      <Text style={[styles.title, { color: colors.text }]}>{title}</Text>
      {links.map((link) => (
        <Link key={link.label} href={link.href} style={[styles.link, { color: colors.tint }]}>
          {link.label}
        </Link>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 16,
    padding: 24,
  },
  title: {
    fontSize: 24,
    fontWeight: '600',
  },
  link: {
    fontSize: 16,
  },
});
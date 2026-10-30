import { Link, type Href } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';

type Props = {
  title: string;
  links?: { label: string; href: Href }[];
};

export default function ScreenPlaceholder({ title, links = [] }: Props) {
  return (
    <View style={styles.container}>
      <Text style={styles.title}>{title}</Text>
      {links.map((link) => (
        <Link key={link.label} href={link.href} style={styles.link}>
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
    color: '#208AEF',
  },
});
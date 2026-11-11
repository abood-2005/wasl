import Ionicons from '@expo/vector-icons/Ionicons';
import { router, Stack } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';

// Shown for an address the app has no page for (an old or mistyped link), instead of Expo's own
// "Unmatched Route" screen.
export default function NotFoundScreen() {
  const { colors, t } = useSettings();

  return (
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      <Stack.Screen options={{ title: '' }} />
      <Ionicons name="compass-outline" size={56} color={colors.muted} />
      <Text style={[styles.title, { color: colors.text }]}>{t('notFoundTitle')}</Text>
      <Text style={[styles.hint, { color: colors.muted }]}>{t('notFoundHint')}</Text>
      <Pressable
        onPress={() => router.replace('/')}
        accessibilityRole="button"
        style={[styles.button, { backgroundColor: colors.tint }]}>
        <Text style={styles.buttonText}>{t('goHome')}</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
    padding: 32,
  },
  title: {
    fontSize: 20,
    fontWeight: '700',
    textAlign: 'center',
  },
  hint: {
    fontSize: 15,
    textAlign: 'center',
  },
  button: {
    alignSelf: 'stretch',
    alignItems: 'center',
    justifyContent: 'center',
    height: 54,
    marginTop: 16,
    borderRadius: 27,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
});

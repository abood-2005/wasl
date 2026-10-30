import Ionicons from '@expo/vector-icons/Ionicons';
import { useNetInfo } from '@react-native-community/netinfo';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useSettings } from '@/settings/settings-context';

type Props = {
  onRetry: () => void;
  // Fills the whole page and centers the message (for pages with nothing else to show).
  fill?: boolean;
};

// Shown instead of a page or list that could not load: says whether the phone is offline
// or the server had a problem, with a Try again button.
export default function ErrorState({ onRetry, fill = false }: Props) {
  const { colors, t } = useSettings();
  const { isConnected } = useNetInfo();
  const offline = isConnected === false;

  return (
    <View style={[styles.box, fill && styles.fill, fill && { backgroundColor: colors.background }]}>
      <Ionicons name={offline ? 'cloud-offline-outline' : 'alert-circle-outline'} size={52} color={colors.muted} />
      <Text style={[styles.title, { color: colors.text }]}>{offline ? t('offlineTitle') : t('errorTitle')}</Text>
      <Text style={[styles.hint, { color: colors.muted }]}>{offline ? t('offlineHint') : t('errorHint')}</Text>
      <Pressable onPress={onRetry} style={[styles.button, { backgroundColor: colors.tint }]}>
        <Ionicons name="refresh" size={18} color="#FFFFFF" />
        <Text style={styles.buttonText}>{t('tryAgain')}</Text>
      </Pressable>
    </View>
  );
}

// The small line under a list when loading the next page failed.
export function LoadMoreError({ onRetry }: { onRetry: () => void }) {
  const { colors, t } = useSettings();

  return (
    <Pressable onPress={onRetry} hitSlop={8} style={styles.more}>
      <Text style={[styles.moreText, { color: colors.muted }]}>{t('loadMoreFailed')}</Text>
      <Text style={[styles.moreText, styles.moreLink, { color: colors.tint }]}>{t('tryAgain')}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  box: {
    alignItems: 'center',
    gap: 8,
    paddingHorizontal: 32,
    paddingTop: 56,
  },
  fill: {
    flex: 1,
    justifyContent: 'center',
    paddingTop: 0,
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
  button: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginTop: 12,
    borderRadius: 24,
    paddingHorizontal: 22,
    paddingVertical: 12,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
  more: {
    flexDirection: 'row',
    justifyContent: 'center',
    gap: 6,
    marginVertical: 18,
  },
  moreText: {
    fontSize: 14,
  },
  moreLink: {
    fontWeight: '700',
  },
});
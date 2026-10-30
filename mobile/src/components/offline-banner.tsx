import Ionicons from '@expo/vector-icons/Ionicons';
import { useNetInfo } from '@react-native-community/netinfo';
import { StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useSettings } from '@/settings/settings-context';

// A small red pill at the top of every page while the phone has no internet.
// It goes away by itself when the connection comes back.
export default function OfflineBanner() {
  const { colors, t } = useSettings();
  const insets = useSafeAreaInsets();
  const { isConnected } = useNetInfo();

  // null means "not known yet" (right after the app opens), so only a clear "no" shows the pill.
  if (isConnected !== false) {
    return null;
  }

  return (
    <View style={[styles.wrapper, { top: insets.top + 6 }]}>
      <View style={[styles.pill, { backgroundColor: colors.danger }]}>
        <Ionicons name="cloud-offline-outline" size={16} color="#FFFFFF" />
        <Text style={styles.text}>{t('offlineTitle')}</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrapper: {
    position: 'absolute',
    left: 0,
    right: 0,
    alignItems: 'center',
    pointerEvents: 'none',
  },
  pill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    borderRadius: 16,
    paddingHorizontal: 14,
    paddingVertical: 7,
  },
  text: {
    color: '#FFFFFF',
    fontSize: 13,
    fontWeight: '700',
  },
});
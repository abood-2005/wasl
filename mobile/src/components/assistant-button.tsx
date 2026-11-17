import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { Pressable, StyleSheet } from 'react-native';

import { tourTarget } from '@/components/first-tour';
import { useAboveTabBar } from '@/components/floating-tab-bar';
import { useAssistantOn } from '@/data/assistant-api';
import { useSettings } from '@/settings/settings-context';
import { tapFeedback } from '@/utils/haptics';

// The round sparkle button floating above the tab bar on Home and Search: opens the shopping
// assistant. Hidden while the API has the assistant switched off.
export default function AssistantButton() {
  const { colors, t } = useSettings();
  const on = useAssistantOn();
  const bottom = useAboveTabBar();

  if (!on) return null;

  return (
    <Pressable
      ref={tourTarget('assistant')}
      onPress={() => {
        tapFeedback();
        router.push('/assistant');
      }}
      accessibilityRole="button"
      accessibilityLabel={t('assistantOpen')}
      style={[styles.button, { bottom, backgroundColor: colors.tint }]}>
      <Ionicons name="sparkles" size={24} color="#FFFFFF" />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    position: 'absolute',
    end: 16,
    alignItems: 'center',
    justifyContent: 'center',
    width: 56,
    height: 56,
    borderRadius: 28,
    boxShadow: '0px 6px 20px rgba(0, 0, 0, 0.18)',
  },
});

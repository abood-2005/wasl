import { Tabs } from 'expo-router/js-tabs';

import FloatingTabBar from '@/components/floating-tab-bar';
import { useSettings } from '@/settings/settings-context';

// Every tab draws its own big title, so the bar at the top is hidden.
export default function TabsLayout() {
  const { t } = useSettings();

  return (
    <Tabs tabBar={(props) => <FloatingTabBar {...props} />} screenOptions={{ headerShown: false }}>
      <Tabs.Screen name="index" options={{ title: t('tabHome') }} />
      <Tabs.Screen name="search" options={{ title: t('tabSearch') }} />
      <Tabs.Screen name="favorites" options={{ title: t('tabFavorites') }} />
      <Tabs.Screen name="profile" options={{ title: t('tabProfile') }} />
    </Tabs>
  );
}
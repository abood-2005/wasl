import Ionicons from '@expo/vector-icons/Ionicons';
import { Tabs } from 'expo-router/js-tabs';
import type { ComponentProps } from 'react';
import type { ColorValue } from 'react-native';

import { useSettings } from '@/settings/settings-context';

type IconName = ComponentProps<typeof Ionicons>['name'];

function tabIcon(name: IconName) {
  return ({ color, size }: { color: ColorValue; size: number }) => (
    <Ionicons name={name} color={color as string} size={size} />
  );
}

export default function TabsLayout() {
  const { colors, t } = useSettings();

  return (
    <Tabs screenOptions={{ tabBarActiveTintColor: colors.tint, tabBarInactiveTintColor: colors.muted }}>
      <Tabs.Screen name="index" options={{ title: t('tabHome'), tabBarIcon: tabIcon('home-outline') }} />
      <Tabs.Screen name="search" options={{ title: t('tabSearch'), tabBarIcon: tabIcon('search-outline') }} />
      <Tabs.Screen name="favorites" options={{ title: t('tabFavorites'), tabBarIcon: tabIcon('heart-outline') }} />
      <Tabs.Screen name="profile" options={{ title: t('tabProfile'), tabBarIcon: tabIcon('person-outline') }} />
    </Tabs>
  );
}
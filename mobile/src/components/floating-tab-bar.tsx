import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import type { BottomTabBarProps } from 'expo-router/js-tabs';
import type { ComponentProps } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useSettings } from '@/settings/settings-context';

type IconName = ComponentProps<typeof Ionicons>['name'];

const ICONS: Record<string, { on: IconName; off: IconName }> = {
  index: { on: 'home', off: 'home-outline' },
  search: { on: 'search', off: 'search-outline' },
  favorites: { on: 'heart', off: 'heart-outline' },
  profile: { on: 'person', off: 'person-outline' },
};

const BAR_HEIGHT = 64;
const SHADOW = '0px 6px 20px rgba(0, 0, 0, 0.12)';

function bottomGap(insetBottom: number) {
  return Math.max(insetBottom, 12);
}

// Room to leave under a tab's content so the floating bar doesn't cover it.
export function useTabBarSpace() {
  const insets = useSafeAreaInsets();
  return BAR_HEIGHT + bottomGap(insets.bottom) + 24;
}

export default function FloatingTabBar({ state, descriptors, emitter, navigateToTab }: BottomTabBarProps) {
  const { colors, t } = useSettings();
  const insets = useSafeAreaInsets();

  return (
    <View style={[styles.wrapper, { bottom: bottomGap(insets.bottom) }]}>
      <View style={[styles.pill, { backgroundColor: colors.card, borderColor: colors.border }]}>
        {state.routes.map((route, index) => {
          const focused = index === state.index;
          const icons = ICONS[route.name] ?? { on: 'ellipse', off: 'ellipse-outline' };

          function onPress() {
            const event = emitter.emit({ type: 'tabPress', target: route.key, canPreventDefault: true });
            if (!focused && !event.defaultPrevented) {
              navigateToTab(route.key);
            }
          }

          return (
            <Pressable
              key={route.key}
              onPress={onPress}
              accessibilityRole="tab"
              accessibilityState={{ selected: focused }}
              accessibilityLabel={descriptors[route.key].options.title}
              style={[styles.tab, focused && { backgroundColor: colors.surface }]}>
              <Ionicons name={focused ? icons.on : icons.off} size={24} color={focused ? colors.text : colors.muted} />
            </Pressable>
          );
        })}
      </View>

      <Pressable
        onPress={() => router.push('/cart')}
        accessibilityLabel={t('cart')}
        style={[styles.round, { backgroundColor: colors.card, borderColor: colors.border }]}>
        <Ionicons name="cart-outline" size={24} color={colors.text} />
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  wrapper: {
    position: 'absolute',
    left: 0,
    right: 0,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 12,
    pointerEvents: 'box-none',
  },
  pill: {
    flexDirection: 'row',
    gap: 4,
    height: BAR_HEIGHT,
    padding: 6,
    borderRadius: BAR_HEIGHT / 2,
    borderWidth: StyleSheet.hairlineWidth,
    boxShadow: SHADOW,
  },
  tab: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 60,
    borderRadius: 26,
  },
  round: {
    alignItems: 'center',
    justifyContent: 'center',
    width: BAR_HEIGHT,
    height: BAR_HEIGHT,
    borderRadius: BAR_HEIGHT / 2,
    borderWidth: StyleSheet.hairlineWidth,
    boxShadow: SHADOW,
  },
});
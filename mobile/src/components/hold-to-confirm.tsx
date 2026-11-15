import Ionicons from '@expo/vector-icons/Ionicons';
import * as Haptics from 'expo-haptics';
import { useEffect, useRef, useState, type ComponentProps } from 'react';
import { Animated, Easing, Pressable, StyleSheet, Text, View, type StyleProp, type ViewStyle } from 'react-native';

import { useSettings } from '@/settings/settings-context';

// A button that must be held down to confirm, for deleting things, after the "hold to confirm"
// button by dqnamo (a website component), redrawn for the app. While held, red fills it from the
// start side; let go early and it empties again. Screen readers confirm with a normal double tap.
type Props = {
  label: string;
  icon?: ComponentProps<typeof Ionicons>['name'];
  onConfirm: () => void;
  // How long to hold, in milliseconds.
  duration?: number;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
};

const EASE_OUT = Easing.bezier(0.23, 1, 0.32, 1);

export default function HoldToConfirm({
  label,
  icon = 'trash-outline',
  onConfirm,
  duration = 1600,
  disabled,
  style,
}: Props) {
  const { colors, t } = useSettings();
  const [fill] = useState(() => new Animated.Value(0));
  const [width, setWidth] = useState(0);
  const holding = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const confirm = useRef(onConfirm);
  useEffect(() => {
    confirm.current = onConfirm;
  }, [onConfirm]);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  function start() {
    if (disabled || holding.current) return;
    holding.current = true;
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
    Animated.timing(fill, { toValue: 1, duration, easing: Easing.linear, useNativeDriver: false }).start();
    timer.current = setTimeout(finish, duration);
  }

  function finish() {
    if (!holding.current) return;
    holding.current = false;
    timer.current = null;
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
    confirm.current();
    fill.setValue(0);
  }

  function cancel() {
    if (!holding.current) return;
    holding.current = false;
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    fill.stopAnimation();
    Animated.timing(fill, { toValue: 0, duration: 180, easing: EASE_OUT, useNativeDriver: false }).start();
  }

  const content = (color: string) => (
    <>
      <Ionicons name={icon} size={18} color={color} />
      <Text numberOfLines={1} style={[styles.label, { color }]}>
        {label}
      </Text>
    </>
  );

  return (
    <Pressable
      onPressIn={start}
      onPressOut={cancel}
      disabled={disabled}
      onLayout={(event) => setWidth(event.nativeEvent.layout.width)}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint={t('holdToConfirmHint')}
      accessibilityActions={[{ name: 'activate' }]}
      onAccessibilityAction={() => confirm.current()}
      style={[styles.button, { borderColor: colors.danger, opacity: disabled ? 0.5 : 1 }, style]}>
      <View style={styles.row}>{content(colors.danger)}</View>
      <Animated.View
        pointerEvents="none"
        style={[
          styles.fill,
          { backgroundColor: colors.danger, width: fill.interpolate({ inputRange: [0, 1], outputRange: [0, width] }) },
        ]}>
        <View style={[styles.row, styles.fillRow, { width }]}>{content('#FFFFFF')}</View>
      </Animated.View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    minHeight: 44,
    justifyContent: 'center',
    overflow: 'hidden',
    borderWidth: 1.5,
    borderRadius: 14,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingHorizontal: 14,
  },
  fill: {
    position: 'absolute',
    top: 0,
    bottom: 0,
    start: 0,
    overflow: 'hidden',
  },
  fillRow: {
    position: 'absolute',
    top: 0,
    bottom: 0,
    start: 0,
  },
  label: {
    fontSize: 15,
    fontWeight: '700',
  },
});
